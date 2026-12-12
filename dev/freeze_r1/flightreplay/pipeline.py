"""End-to-end pipeline: video (or strips) -> telemetry.csv, telemetry.json, chart.png."""
import json
import re
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from .charts import proof_chart
from .glyphs import read_strips
from .physics import (apply_boostback, MECO_FALLBACK_LIMIT_S, STACK_KEEP_S, clean_track, derived, events,
                      fill_altitude_model, find_meco, ground_track)
from .readings import assemble
from .timebase import add_mission_time, fit_offset
from .vehicles import FAMILY_TRACKS, build_tracks, detect_family

TOOL = "flightreplay 0.1.0"
DROP_CLOCK_MISMATCH = True   # drop strips whose clock disagrees with the time base (replays)
SITES = {"slc4e": ("SLC-4E, Vandenberg", 34.632, -120.611),
         "slc40": ("SLC-40, Cape Canaveral", 28.5619, -80.5772),
         "lc39a": ("LC-39A, Kennedy", 28.6082, -80.6041),
         "starbase": ("Starbase Pad, Texas", 25.9960, -97.1550)}
ASSUMPTIONS = [
    "Overlay speed is treated as Earth-relative speed magnitude in km/h; overlay altitude in km.",
    "Dynamic pressure uses US Standard Atmosphere 1976 density (zero above 86 km) and no wind.",
    "accel_g is the kinematic along-track acceleration d(speed)/dt (Savitzky-Golay, 7 s window).",
    "proper_g = accel_g + (g_local/g0)*sin(gamma), g_local = g0*(R/(R+h))^2: the acceleration an "
    "accelerometer would read along the velocity vector; lateral components are not observable.",
    "gamma (flight path angle) = asin((dh/dt)/v) from smoothed altitude rate; set to 90 deg below "
    "180 km/h in the first 60 s; undefined at very low speed later.",
    "Model fill: dh/dt = v sin(gamma), v = overlay speed (Earth-relative, km/h), gamma a smooth "
    "quadratic in time matched to the measured flight path angle before and after the gap and to "
    "the altitude readings at both ends. Not a measurement. Used for altitude gaps longer than "
    "5 s (alt_status 'model'); if gamma after the gap is not measurable, gamma is linear in "
    "time; trailing gaps hold gamma for at most 30 s.",
    "Inside a modelled altitude gap, speed holes of at most 30 s each and 40 percent in total "
    "are bridged linearly for the integration only (fills[].speed_interp_s); the speed column "
    "itself is not filled.",
    "Downrange integrates horizontal speed sqrt(v^2 - (dh/dt)^2) projected to the surface, "
    "spherical Earth R = 6371 km.",
    "Ground track is a great circle from the launch site along a fixed initial azimuth (no "
    "steering, no Earth rotation correction); approximate only.",
    "Gaps up to 5 s in speed or altitude are PCHIP-interpolated (status 'filled').",
    "Cleaning assumes no real along-track acceleration above 6 g and no altitude rate above the "
    "speed: readings are accepted only if consistent with the last accepted reading (tolerance "
    "growing with the time gap), must agree with a local quadratic fitted to neighbours within "
    "6 s (speed 40 km/h or 0.5 percent, altitude 0.4 km or 0.6 percent, plus 3 robust sigma, "
    "x3 near acceleration kinks), and frozen readouts are rejected. Rejects have status "
    "'dropped'.",
    "Before a vehicle has its own readout its track holds the combined-stack readings "
    "(source_slot 'stack'). The Starship booster and Falcon stage 2 tracks keep them only up to "
    "MECO + 3 s; the Starship ship and Falcon stage 1 tracks keep them throughout.",
    "MECO is the first sustained drop of first-stage proper_g from above 1.2 to below 0.6 at or "
    "after T+90 s, so later burn cutoffs (boostback, entry) are not taken for MECO.",
    "Starship hot staging is the time the ship proper_g recovers above 0.6 after booster MECO. "
    "Falcon stage_sep is the overlay switch to the stage 2 view, not the physical separation; "
    "ses1 is the first sustained stage 2 proper_g above 0.6 after MECO + 3 s.",
    "SECO needs at least 5 s below 0.25 g after the last sustained thrust, or at least 3 s if "
    "the data ends there. Max Q uses only samples whose speed and altitude are read or filled.",
    "Boostback (director addition): the overlay gives only the speed magnitude, so downrange keeps "
    "growing through a boostback. A first stage burn of more than 1 g in magnitude starting 5 to "
    "120 s after MECO is taken as a boostback, and the horizontal speed is integrated with a "
    "negative sign after the speed minimum inside it. If the burn is hidden in a readout gap "
    "(Starship), the reversal is assumed linear across the gap. Approximate.",
]
_NUM_COLS = (("speed_kmh", 1), ("alt_km", 2), ("accel_g", 3), ("proper_g", 3), ("g_overlay", 3),
             ("gamma_deg", 2), ("q_kpa", 2), ("downrange_km", 2), ("lat", 5), ("lon", 5))


def probe_size(video):
    """(width, height) of the first video stream via ffprobe."""
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(video)],
                       capture_output=True, text=True)
    m = re.search(r"(\d+)x(\d+)", p.stdout)
    if p.returncode != 0 or not m:
        raise RuntimeError(f"ffprobe failed for {video}: {p.stderr.strip() or p.stdout.strip()}")
    return int(m.group(1)), int(m.group(2))


def make_strips(video, strips_dir, t0=None, t1=None):
    """Extract the bottom 19.4 percent of each frame at 1 fps as NNNNN.png
    (NNNNN = video second). Returns the number of strips written."""
    w, h = probe_size(video)
    ch = round(h * 210 / 1080)
    t0 = int(t0 or 0)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(t0)]
    if t1 is not None:
        if int(t1) <= t0:
            raise ValueError("t1 must be greater than t0")
        cmd += ["-t", str(int(t1) - t0)]
    Path(strips_dir).mkdir(parents=True, exist_ok=True)
    cmd += ["-i", str(video), "-vf", f"fps=1,crop={w}:{ch}:0:{h - ch}",
            "-start_number", str(t0), str(Path(strips_dir) / "%05d.png")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd)}\n{p.stderr.strip()}")
    return len(list(Path(strips_dir).glob("*.png")))


def resolve_site(site):
    """Site dict {name, lat, lon} from a SITES key or a 'lat,lon' string; None passes through."""
    if site is None:
        return None
    key = str(site).strip().lower()
    if key in SITES:
        name, lat, lon = SITES[key]
        return {"name": name, "lat": lat, "lon": lon}
    try:
        lat, lon = (float(x) for x in key.split(","))
    except ValueError:
        raise ValueError(f"site must be one of {sorted(SITES)} or 'lat,lon', got {site!r}") from None
    return {"name": f"{lat:.4f},{lon:.4f}", "lat": lat, "lon": lon}


def _num_list(s, nd):
    x = pd.to_numeric(s, errors="coerce").to_numpy(float)
    return [round(float(a), nd) if np.isfinite(a) else None for a in x]


def _vehicle_json(d):
    v = {"t": [int(a) for a in d["mt"]]}
    for col, nd in _NUM_COLS[:2]:
        v[col] = _num_list(d[col], nd)
    v["alt_status"] = [str(a) for a in d["alt_status"]]
    v["speed_status"] = [str(a) for a in d["speed_status"]]
    for col, nd in _NUM_COLS[2:]:
        v[col] = _num_list(d[col], nd)
    return v


def _is_stack(tr):
    if "source_slot" not in tr:
        return np.zeros(len(tr), bool)
    return (tr["source_slot"] == "stack").to_numpy(bool)


def _subset(tr, mask):
    out = tr[mask].reset_index(drop=True)
    out.attrs = dict(tr.attrs)
    return out


def _process(tr, kind):
    """clean -> altitude model fill -> derived for one raw track. Returns (df, fills)."""
    d, fl = fill_altitude_model(clean_track(tr, kind))
    return derived(d), fl


def detect_stack_meco(raw, fam):
    """MECO mission second from the first-stage raw track, or None.

    Starship: only the combined-stack rows of the booster track are used (after
    hot staging those rows are the ship, so the booster readout that appears
    later cannot fake a speed drop). Falcon: the whole stage1 track."""
    first = FAMILY_TRACKS[fam][0]
    tr = raw.get(first)
    if tr is None or tr.empty:
        return None
    st = _is_stack(tr)
    det_raw = _subset(tr, st) if st.any() else tr
    sep = tr.attrs.get("stage_sep")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        det, _ = _process(det_raw, first)
    return find_meco(det, sep + 10 if sep is not None else MECO_FALLBACK_LIMIT_S)


def process_tracks(raw, fam, site_d=None, az=None):
    """Clean, fill and derive all raw tracks of one flight.

    Detects MECO on the stack readings first, then removes copied stack rows
    later than MECO + STACK_KEEP_S from the track that only borrows them
    (Starship booster, Falcon stage2). Returns (vehicles, fills, info)."""
    first, second = FAMILY_TRACKS[fam]
    trim_name = first if fam == "starship" else second
    meco_t = detect_stack_meco(raw, fam)
    info = {"meco_t": meco_t, "stack_trim_track": trim_name, "stack_rows_removed": 0,
            "clean_stats": {}}
    vehicles, fills, sep = {}, [], None
    for vname, tr in raw.items():
        sep = tr.attrs.get("stage_sep", sep)
        if vname == trim_name:
            st = _is_stack(tr)
            if st.any() and meco_t is None:
                warnings.warn(f"MECO not found; track '{vname}' keeps all copied stack rows")
            elif st.any():
                cut = st & (tr["mt"].to_numpy() > meco_t + STACK_KEEP_S)
                info["stack_rows_removed"] = int(cut.sum())
                tr = _subset(tr, ~cut)
        if tr.empty:
            warnings.warn(f"track '{vname}' has no readings; skipped")
            continue
        tr.attrs["meco_t"] = meco_t
        d, fl = _process(tr, vname)
        if vname == first:
            d = apply_boostback(d, meco_t)
            info.setdefault("boostback", {})[vname] = d.attrs.get("boostback")
        if site_d is not None and az is not None:
            d["lat"], d["lon"] = ground_track(d["downrange_km"].to_numpy(float),
                                              site_d["lat"], site_d["lon"], az)
        else:
            d["lat"], d["lon"] = np.nan, np.nan
        fills += [{"vehicle": vname, **f} for f in fl]
        info["clean_stats"][vname] = d.attrs.get("clean_stats")
        vehicles[vname] = d
    info["stage_sep_s"] = sep
    return vehicles, fills, info


def read_glyphs_csv(path):
    """Load a glyphs.csv written by run() with the same dtypes read_strips returns."""
    return pd.read_csv(path, dtype={"text": "string", "kind": "string"})


def run(video=None, strips_dir=None, *, out_dir, t0=None, t1=None, family="auto", name=None,
        title=None, site=None, azimuth=None, keep_strips=False, glyphs_csv=None):
    """Run the full pipeline and return the telemetry.json dict.

    Give exactly one of video, strips_dir or glyphs_csv (a glyphs.csv written by an
    earlier run: the per-strip glyph readings, which reproduce every later step
    without the footage). t0/t1 are video seconds (whole video
    if None; with strips_dir they filter strips by time). Writes telemetry.csv,
    telemetry.json and chart.png, plus readings.csv and debug.json, into out_dir."""
    if sum(x is not None for x in (video, strips_dir, glyphs_csv)) != 1:
        raise ValueError("give exactly one of video, strips_dir or glyphs_csv")
    if family not in ("auto", "falcon", "starship"):
        raise ValueError("family must be 'auto', 'falcon' or 'starship'")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    site_d = resolve_site(site)
    az = float(azimuth) if azimuth is not None else None
    src = video if video is not None else (strips_dir if strips_dir is not None else glyphs_csv)
    name = name or (Path(src).stem if video is not None or glyphs_csv is not None else Path(src).name)
    title = title or name
    tmp = None
    try:
        if glyphs_csv is not None:
            groups = read_glyphs_csv(glyphs_csv)
            n_strips = int(groups["t"].nunique()) if len(groups) else 0
        elif video is not None:
            tmp = Path(tempfile.mkdtemp(prefix="strips_", dir=out))
            make_strips(video, tmp, t0, t1)
            bar_dir = tmp
        else:
            bar_dir = Path(strips_dir)
        if glyphs_csv is None:
            n_strips = len(list(bar_dir.glob("*.png")))
            groups = read_strips(str(bar_dir))
    finally:
        if tmp is not None and not keep_strips:
            shutil.rmtree(tmp, ignore_errors=True)
    if groups is None or len(groups) == 0:
        raise RuntimeError(f"no glyph groups read from {n_strips} strips")
    if glyphs_csv is None:
        groups.to_csv(out / "glyphs.csv", index=False)
    readings = assemble(groups)
    if t0 is not None:
        readings = readings[readings["t"] >= int(t0)]
    if t1 is not None:
        readings = readings[readings["t"] <= int(t1)]
    offset, tb = fit_offset(readings)
    r = add_mission_time(readings, offset)
    r.to_csv(out / "readings.csv", index=False)
    flight = r[r["mt"] >= 0]
    n_mismatch = int((~flight["clock_ok"]).sum())
    if DROP_CLOCK_MISMATCH:
        flight = flight[flight["clock_ok"]]
    fam = detect_family(flight) if family == "auto" else family
    raw = build_tracks(flight, fam)

    vehicles, fills, info = process_tracks(raw, fam, site_d, az)
    if not vehicles:
        raise RuntimeError("no vehicle track could be built from the readings")
    ev = events(vehicles, fam)
    for vname, bb in (info.get("boostback") or {}).items():
        if bb and bb.get("kind") == "burn":
            d = vehicles[vname]
            for key, label, t in (("boostback_start", "Boostback start", bb["t_start"]),
                                  ("boostback_end", "Boostback end", bb["t_end"])):
                row = d[d["mt"] == t]
                val = float(row["speed_kmh"].iloc[0]) if len(row) and np.isfinite(row["speed_kmh"].iloc[0]) else None
                ev.append({"key": key, "label": label, "t": int(t), "value": val, "vehicle": vname,
                           "method": "sustained proper_g above 1.0 g between MECO + 5 s and MECO + 120 s; value km/h"})
    ev.sort(key=lambda e: e["t"])

    csv = pd.concat([d.assign(vehicle=v) for v, d in vehicles.items()], ignore_index=True)
    csv = csv.rename(columns={"mt": "t"})
    csv[["vehicle"] + [c for c in csv.columns if c != "vehicle"]].to_csv(out / "telemetry.csv",
                                                                         index=False)
    proof_chart(vehicles, ev, title, out / "chart.png")
    doc = {"schema": "flightreplay/1",
           "meta": {"name": name, "title": title, "family": fam, "site": site_d,
                    "azimuth_deg": az, "clock_offset_s": round(float(offset), 2),
                    "n_strips": int(n_strips), "assumptions": list(ASSUMPTIONS), "tool": TOOL},
           "events": ev,
           "vehicles": {v: _vehicle_json(d) for v, d in vehicles.items()},
           "fills": fills}
    with open(out / "telemetry.json", "w", encoding="ascii") as f:
        json.dump(doc, f, allow_nan=False)
    debug = {"timebase": tb, "family": fam, "family_requested": family,
             "stage_sep_s": info["stage_sep_s"], "meco_s": info["meco_t"],
             "stack_trim_track": info["stack_trim_track"],
             "stack_rows_removed": info["stack_rows_removed"],
             "n_strips": int(n_strips), "n_strips_with_groups": int(len(readings)),
             "n_flight_strips_used": int(len(flight)), "n_clock_mismatch": n_mismatch,
             "clock_mismatch_dropped": DROP_CLOCK_MISMATCH,
             "raw_track_rows": {v: int(len(t)) for v, t in raw.items()},
             "clean_stats": info["clean_stats"], "boostback": info.get("boostback")}
    with open(out / "debug.json", "w", encoding="ascii") as f:
        json.dump(debug, f, indent=2)
    return doc

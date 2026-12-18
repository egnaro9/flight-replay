"""End-to-end pipeline: video (or strips) -> telemetry.csv, telemetry.json, chart.png."""
import json
import math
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
from .gate import gate
from .physics import (apply_boostback, MAXQ_GAP_S, MAXQ_MARGIN_S, MECO_FALLBACK_LIMIT_S, STACK_KEEP_S,
                      clean_track, derived, events, fill_altitude_model, meco_walk, ground_track,
                      boostback_decided, usable, frozen_of, MECO_MIN_S, STILL_S, STILL_V_KMH, mark_frozen)
from .readings import assemble
from .timebase import BRACKET_S, REPLAY_MIN_N, SWITCH_COST, TREND_WINDOW_S, add_mission_time, apply_segments, fit_offset, fit_segments
from .vehicles import (FAMILY_TRACKS, ambiguous_left_frames, build_tracks, detect_family,
                       family_warnings, swapped_frames)

TOOL = "flightreplay 0.1.0"

# round 20 (R19-5): what each event rests on. "inferred" events are engine transitions detected
# from proper g derived from the overlay speed (and altitude); nothing measures an engine.
ENGINE_KEYS = ("meco", "ses1", "seco", "boostback_start", "boostback_end")
BASIS_INFERRED = "inferred from overlay speed (proper g from read speed and altitude), not engine telemetry"
BASIS = {"liftoff": "mission clock", "max_q": "derived from overlay speed and altitude (USSA76)",
         "peak_speed": "read from the overlay", "apogee": "read from the overlay"}


def event_basis(key, family):
    if key in ENGINE_KEYS or (key == "stage_sep" and family == "starship"):
        return BASIS_INFERRED
    if key == "stage_sep":
        return "overlay switch to the stage 2 view"
    return BASIS.get(key)
DROP_CLOCK_MISMATCH = True   # drop strips that cannot be placed on the time base
ALWAYS_DROPPED = ("replay", "clockless_jump", "clock_ambiguous")   # never used, whatever DROP_CLOCK_MISMATCH says (p12a)
G_STATUS_MIN, G_STATUS_MAX = -2.0, 10.0
MIN_EVENT_STRIPS = 30   # fewer in-flight strips on the time base: no events, high severity
SITES = {"slc4e": ("SLC-4E, Vandenberg", 34.632, -120.611),
         "slc40": ("SLC-40, Cape Canaveral", 28.5619, -80.5772),
         "lc39a": ("LC-39A, Kennedy", 28.6082, -80.6041),
         "starbase": ("Starbase Pad, Texas", 25.9960, -97.1550)}
ASSUMPTIONS = [
    "Overlay speed is treated as Earth-relative speed magnitude in km/h; overlay altitude in km.",
    "Time base: mission time = video time - offset, with one offset per segment. The segments "
    "are one global path chosen by dynamic programming over all clocked strips: it maximises "
    f"the number of strips whose clock agrees with the path minus {SWITCH_COST} per offset change, "
    "with mission time strictly increasing. An offset change is a stream gap or stall (warning). "
    "Clocked strips off the path are not used: a block of at least "
    f"{REPLAY_MIN_N} that repeats mission time already on the path is a replay (high severity), "
    "smaller blocks are clock glitches. A strip with an unreadable clock is used only if "
    f"on-path clocks lie within {BRACKET_S} s before and after it, and every such run, of any "
    "length, must continue the gauge trend (speed and altitude, fitted on clocked strips within "
    f"{TREND_WINDOW_S:.0f} s) on both sides and inside the run; across an overlay layout change a "
    "speed may continue in the other speed slot. Runs that do not are not used (clockless_jump; "
    "high severity when they hold 5 or more coherent speeds, a hidden-clock replay).",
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
    "downrange_km, lat and lon are always derived, never read from the overlay. track_status is "
    "'derived' normally, 'interpolated' where the speed or altitude at that sample is not "
    "evidence (frozen, offset, recovering, dropped or missing) and the integration bridges it "
    "(round 22), and 'model' on spans where they depend on a modelled altitude "
    "(alt_status 'model') or on an assumed boostback reversal (from boostback start to end, "
    "for both the detected burn and the readout-gap case). Values after such a span carry its "
    "accumulated error.",
    "g_status: 'read' where the overlay G value is finite and within -2 to 10 g, 'dropped' where "
    "a value outside that range was removed, 'absent' where the overlay shows no G value.",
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
    "the data ends there.",
    "Max Q: dynamic pressure is flat near its peak (within 1 percent for 2 to 9 s) and its "
    "argmax sits on the 11 km kink of the standard atmosphere, so the argmax time is "
    "ill-defined. The Max Q time is the midpoint of the contiguous window around the peak where "
    "q is at least 99 percent of the peak (event field 'window'); the value is the peak q. Only "
    "samples whose speed and altitude are read or filled are used. Max Q is reported only when "
    f"such samples reach at least {MAXQ_MARGIN_S} s before and after that window with no gap "
    f"longer than {MAXQ_GAP_S} s between consecutive samples; otherwise it is omitted with a "
    f"warning. No events at all are reported when fewer than {MIN_EVENT_STRIPS} in-flight "
    "strips are on the time base (high severity).",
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


def _locate_video_overlay(video, t0=None, t1=None, n_samples=5):
    """Sample up to n_samples full frames from video and run the whole-frame overlay locator."""
    import cv2
    from .locator import locate_overlay_video
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
                       capture_output=True, text=True)
    dur = float(p.stdout.strip().splitlines()[0]) if p.returncode == 0 and p.stdout.strip() else 0.0
    start = float(t0 or 0)
    end = float(t1) if t1 is not None else max(start + 1.0, dur)
    span = max(1.0, end - start)
    ts = [start + span * (i + 0.5) / n_samples for i in range(max(1, n_samples))]
    frames = []
    with tempfile.TemporaryDirectory(prefix="locate_") as td:
        for i, sec in enumerate(ts):
            fp = Path(td) / f"f{i}.png"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                            "-ss", f"{sec:.2f}", "-i", str(video), "-frames:v", "1", str(fp)],
                           capture_output=True, text=True)
            if fp.is_file():
                img = cv2.imread(str(fp), cv2.IMREAD_COLOR)
                if img is not None:
                    frames.append(img)
    if not frames:
        raise RuntimeError(f"could not sample frames from {video} for overlay location")
    return locate_overlay_video(frames)


def make_strips(video, strips_dir, t0=None, t1=None, crop_bbox=None):
    """Extract the bottom 19.4 percent of each frame (or crop_bbox = (x, y, w, h))
    at 1 fps as NNNNN.png (NNNNN = video second). Returns the number of strips written."""
    w, h = probe_size(video)
    if crop_bbox is not None:
        cx, cy, cw, ch = (int(v) for v in crop_bbox)
    else:
        cx, cw = 0, w
        ch = round(h * 210 / 1080)
        cy = h - ch
    t0 = int(t0 or 0)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", str(t0)]
    if t1 is not None:
        if int(t1) <= t0:
            raise ValueError("t1 must be greater than t0")
        cmd += ["-t", str(int(t1) - t0)]
    Path(strips_dir).mkdir(parents=True, exist_ok=True)
    cmd += ["-i", str(video), "-vf", f"fps=1,crop={cw}:{ch}:{cx}:{cy}",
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
    if not (math.isfinite(lat) and math.isfinite(lon) and -90.0 <= lat <= 90.0
            and -180.0 <= lon <= 180.0):
        raise ValueError(f"site 'lat,lon' needs finite lat in [-90, 90] and lon in [-180, 180], "
                         f"got {site!r}")
    return {"name": f"{lat:.4f},{lon:.4f}", "lat": lat, "lon": lon}


def _num_list(s, nd):
    x = pd.to_numeric(s, errors="coerce").to_numpy(float)
    # round 23: + 0.0 turns -0.0 into 0.0; the sign of a zero depends on the processor's SIMD path
    return [round(float(a), nd) + 0.0 if np.isfinite(a) else None for a in x]


# round 23: telemetry.csv is written with fixed decimals (four more than telemetry.json, 9 for other
# float columns) and without negative zeros. Unrounded, its last digits came from the processor's
# SIMD and BLAS code paths, so a regeneration on GitHub's runners differed from the committed file.
CSV_DECIMALS = {c: nd + 4 for c, nd in _NUM_COLS}
CSV_DEFAULT_DECIMALS = 9


def csv_frame(df):
    """Copy of df with float columns rounded for telemetry.csv."""
    out = df.copy()
    for c in out.columns:
        if pd.api.types.is_float_dtype(out[c]):
            out[c] = out[c].round(CSV_DECIMALS.get(c, CSV_DEFAULT_DECIMALS)) + 0.0
    return out


def _vehicle_json(d):
    v = {"t": [int(a) for a in d["mt"]]}
    for col, nd in _NUM_COLS[:2]:
        v[col] = _num_list(d[col], nd)
    v["alt_status"] = [str(a) for a in d["alt_status"]]
    v["speed_status"] = [str(a) for a in d["speed_status"]]
    for col, nd in _NUM_COLS[2:]:
        v[col] = _num_list(d[col], nd)
    for col in ("g_status", "track_status"):
        if col in d:
            v[col] = [str(a) for a in d[col]]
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
    """clean -> altitude model fill -> frozen marks -> derived for one raw track. Returns (df, fills)."""
    d, fl = fill_altitude_model(clean_track(tr, kind))
    return derived(mark_frozen(d)), fl


def add_g_status(d):
    """Add g_status next to g_overlay (in place): read, dropped (value outside
    -2..10 g, g_overlay set to NaN) or absent. Returns d."""
    if "g_overlay" not in d:
        d["g_overlay"] = np.nan
    g = pd.to_numeric(d["g_overlay"], errors="coerce").to_numpy(float)
    fin = np.isfinite(g)
    with np.errstate(invalid="ignore"):
        good = fin & (g >= G_STATUS_MIN) & (g <= G_STATUS_MAX)
    d["g_overlay"] = np.where(good, g, np.nan)
    st = np.where(good, "read", np.where(fin, "dropped", "absent")).astype(object)
    if "g_status" in d:
        d["g_status"] = st
    else:
        d.insert(list(d.columns).index("g_overlay") + 1, "g_status", st)
    return d


def add_track_status(d, boostback=None):
    """Add track_status for downrange_km, lat and lon (in place): 'model' where the
    altitude is modelled or inside the assumed boostback reversal; 'interpolated'
    (round 22) where downrange has a value but the speed or altitude at that sample is
    not evidence (frozen, offset, recovering, dropped or missing), so the integration
    bridged it; else 'derived'."""
    from .physics import EXCLUDED_STATUS
    st = np.full(len(d), "derived", object)
    gap = np.zeros(len(d), bool)
    for col, stc in (("speed_kmh", "speed_status"), ("alt_km", "alt_status")):
        if col in d:
            x = d[col].to_numpy(float)
            bad = ~np.isfinite(x)
            if stc in d:
                bad |= np.isin(d[stc].to_numpy(object).astype(str), EXCLUDED_STATUS)
            gap |= bad
    if "downrange_km" in d:
        gap &= np.isfinite(d["downrange_km"].to_numpy(float))
    st[gap] = "interpolated"
    if "alt_status" in d:
        st[d["alt_status"].to_numpy(object).astype(str) == "model"] = "model"
    if boostback:
        mt = d["mt"].to_numpy(float)
        st[(mt >= boostback["t_start"]) & (mt <= boostback["t_end"])] = "model"
    d["track_status"] = st
    return d


def detect_stack_meco(raw, fam, taint=()):
    """MECO walk on the first-stage raw track: dict(t, reason, last_thrust_t); t is None
    when the walk could not decide (round 7: no fallback to another candidate).

    Starship: only the combined-stack rows of the booster track are used (after
    hot staging those rows are the ship, so the booster readout that appears
    later cannot fake a speed drop). Falcon: the whole stage1 track."""
    first = FAMILY_TRACKS[fam][0]
    tr = raw.get(first)
    if tr is None or tr.empty:
        return {"t": None, "reason": "no first-stage readings", "last_thrust_t": None}
    st = _is_stack(tr)
    det_raw = _subset(tr, st) if st.any() else tr
    sep = tr.attrs.get("stage_sep")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        det, _ = _process(det_raw, first)
    return meco_walk(det, sep + 10 if sep is not None else MECO_FALLBACK_LIMIT_S, taint)


def process_tracks(raw, fam, site_d=None, az=None, taint=()):
    """Clean, fill and derive all raw tracks of one flight.

    Detects MECO on the stack readings first, then removes copied stack rows
    later than MECO + STACK_KEEP_S from the track that only borrows them
    (Starship booster, Falcon stage2). If MECO is undecided (a gap or an uncertain
    sample before the cutoff), copied stack rows are kept only up to the last sample
    that was still under thrust (director code, round 7): later stack rows may belong to
    the other stage. info["meco_reason"] then says why. Returns (vehicles, fills, info)."""
    first, second = FAMILY_TRACKS[fam]
    trim_name = first if fam == "starship" else second
    mw = detect_stack_meco(raw, fam, taint)
    meco_t = mw["t"]
    info = {"meco_t": meco_t, "meco_reason": mw["reason"], "stack_trim_track": trim_name,
            "stack_rows_removed": 0, "clean_stats": {}}
    if meco_t is not None:
        keep_to = meco_t + STACK_KEEP_S
    elif mw["last_thrust_t"] is not None:
        keep_to = mw["last_thrust_t"]
    else:
        keep_to = MECO_MIN_S
    vehicles, fills, sep = {}, [], None
    for vname, tr in raw.items():
        sep = tr.attrs.get("stage_sep", sep)
        if vname == trim_name:
            st = _is_stack(tr)
            if st.any():
                cut = st & (tr["mt"].to_numpy() > keep_to)
                info["stack_rows_removed"] = int(cut.sum())
                info["stack_keep_to"] = keep_to
                tr = _subset(tr, ~cut)
        if tr.empty:
            warnings.warn(f"track '{vname}' has no readings; skipped")
            continue
        tr.attrs["meco_t"] = meco_t
        tr.attrs["meco_reason"] = mw["reason"]
        d, fl = _process(tr, vname)
        add_g_status(d)
        bb = None
        if vname == first:
            d = apply_boostback(d, meco_t)
            bb = d.attrs.get("boostback")
            if bb and bb.get("kind") == "burn":   # round 7: no gap from MECO + 5 s to the burn end
                mt_ok = d["mt"].to_numpy(float)[usable(d, taint)]
                why = boostback_decided(mt_ok, np.ones(len(mt_ok), bool), meco_t, bb["t_end"])
                if why is not None:
                    bb = dict(bb, undecided=why)
                    d.attrs["boostback"] = bb
            info.setdefault("boostback", {})[vname] = bb
        if site_d is not None and az is not None:
            d["lat"], d["lon"] = ground_track(d["downrange_km"].to_numpy(float),
                                              site_d["lat"], site_d["lon"], az)
        else:
            d["lat"], d["lon"] = np.nan, np.nan
        add_track_status(d, bb)
        fills += [{"vehicle": vname, **f} for f in fl]
        info["clean_stats"][vname] = d.attrs.get("clean_stats")
        vehicles[vname] = d
    info["stage_sep_s"] = sep
    return vehicles, fills, info


def read_glyphs_csv(path):
    """Load a glyphs.csv written by run() with the same dtypes read_strips returns."""
    return pd.read_csv(path, dtype={"text": "string", "kind": "string"})


def _reason_counts(frame):
    return {str(k): int(v) for k, v in frame["tb_reason"].value_counts().items()}


def run(video=None, strips_dir=None, *, out_dir, t0=None, t1=None, family="auto", name=None,
        title=None, site=None, azimuth=None, keep_strips=False, glyphs_csv=None,
        locate_overlay=False, pixel_freeze=False, pass2_recovery=False,
        clock_check=False, secondary_readings=None,
        gcat_check=False, gcat_path=None, launch_tag=None, launch_utc=None,
        faa_records=None, faa_license=None):
    """Run the full pipeline and return the telemetry.json dict.

    Give exactly one of video, strips_dir or glyphs_csv (a glyphs.csv written by an
    earlier run: the per-strip glyph readings, which reproduce every later step
    without the footage). t0/t1 are video seconds (whole video
    if None; with strips_dir they filter strips by time). Writes telemetry.csv,
    telemetry.json and chart.png, plus readings.csv and debug.json, into out_dir.
    doc["warnings"] and doc["meta"]["timebase"]["severity"] report data problems."""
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
    bar_dir = None
    locator_res = None
    pass2_res = None
    pf_res = None
    cc_res = None
    ds_res = None
    try:
        if glyphs_csv is not None:
            groups = read_glyphs_csv(glyphs_csv)
            n_strips = int(groups["t"].nunique()) if len(groups) else 0
        elif video is not None:
            tmp = Path(tempfile.mkdtemp(prefix="strips_", dir=out))
            crop_bbox = None
            if locate_overlay:
                locator_res = _locate_video_overlay(video, t0=t0, t1=t1)
                crop_bbox = locator_res.strip_bbox
            make_strips(video, tmp, t0, t1, crop_bbox=crop_bbox)
            bar_dir = tmp
        else:
            bar_dir = Path(strips_dir)
        if glyphs_csv is None:
            n_strips = len(list(bar_dir.glob("*.png")))
            groups = read_strips(str(bar_dir))
        if groups is None or len(groups) == 0:
            raise RuntimeError(f"no glyph groups read from {n_strips} strips")
        if glyphs_csv is None:
            groups.to_csv(out / "glyphs.csv", index=False)
        readings = assemble(groups)
        if t0 is not None:
            readings = readings[readings["t"] >= int(t0)]
        if t1 is not None:
            readings = readings[readings["t"] <= int(t1)]
        if pass2_recovery and bar_dir is not None:
            from .pass2 import recover_transition_frames
            readings, pass2_res = recover_transition_frames(readings, str(bar_dir))
        segments, tb = fit_segments(readings)
        offset = segments[0]["offset"]
        r = apply_segments(readings, segments)
        if pixel_freeze and bar_dir is not None:
            from .pixel_freeze import detect_pixel_freeze
            pf_res = detect_pixel_freeze(str(bar_dir), r)
    finally:
        if tmp is not None and not keep_strips:
            shutil.rmtree(tmp, ignore_errors=True)
    if clock_check:
        from .clock_check import audit_mission_clock
        cc_res = audit_mission_clock(r)
        if not cc_res.frame_flags.empty:
            r = r.merge(
                cc_res.frame_flags[["t", "clock_distrust", "clock_reasons"]],
                on="t", how="left",
            )
            r["clock_distrust"] = r["clock_distrust"].fillna(False)
            r["clock_reasons"] = r["clock_reasons"].fillna("")
    pass2_taint_mt = set()
    if pass2_res is not None and pass2_res.recoveries:
        rec_t = pass2_res.recovered_times()
        rec_mt = r.loc[r["t"].isin(rec_t), "mt"].to_numpy(float)
        pass2_taint_mt.update(int(round(x)) for x in rec_mt if np.isfinite(x))
    if secondary_readings is not None:
        from .dual_stream import cross_check_streams
        ds_res = cross_check_streams(r, secondary_readings)
        r = ds_res.merged
    r.to_csv(out / "readings.csv", index=False)
    flight = r[r["mt"] >= 0]
    n_mismatch = int((~flight["clock_ok"]).sum())
    reason_counts = {"all_strips": _reason_counts(r), "in_flight": _reason_counts(flight)}
    if DROP_CLOCK_MISMATCH:
        flight = flight[flight["clock_ok"]]
    else:
        flight = flight[~flight["tb_reason"].isin(ALWAYS_DROPPED)]
    fam = detect_family(flight) if family == "auto" else family
    warns, severity = list(tb["warnings"]), tb["severity"]
    fam_warns = family_warnings(fam, readings=flight) if family != "auto" else []
    raw = build_tracks(flight, fam)
    # director glue (round 7): frames whose readings went to no stage, or were reassigned, are
    # tainted; no event within the support window of a tainted second is reported as exact
    taint = set()
    if pass2_taint_mt:
        taint.update(pass2_taint_mt)
    if cc_res is not None and cc_res.n_distrusted > 0:
        taint.update(cc_res.distrusted_mission_times())
        warns.extend(cc_res.warnings)
        if severity == "ok":
            severity = "warn"
    if ds_res is not None:
        taint.update(ds_res.tainted_mission_times())
        if ds_res.warnings:
            warns.extend(ds_res.warnings)
            if severity == "ok":
                severity = "warn"
    unassigned = set()
    for tr in raw.values():
        at = getattr(tr, "attrs", {}) or {}
        taint.update(int(x) for x in (at.get("tainted_t") or []))
        unassigned.update(int(a) for a, _b in (at.get("unassigned") or []))
    if unassigned:
        us = sorted(unassigned)
        warns.append(f"{len(us)} frames with readings given to no stage (stage identity uncertain or "
                     f"physically implausible for every stage; first T+{us[0]}, last T+{us[-1]}); not used")
        if severity == "ok":
            severity = "warn"
    dual = sorted({int(x) for tr in raw.values() for x in ((getattr(tr, "attrs", {}) or {}).get("dual_speed_t") or [])})
    dual_after = sorted({int(x) for tr in raw.values()
                         for x in ((getattr(tr, "attrs", {}) or {}).get("dual_after_sep_t") or [])})
    if dual:
        gap = max(float((getattr(tr, "attrs", {}) or {}).get("dual_speed_gap") or 0.0) for tr in raw.values())
        warns.append(f"{len(dual)} frames around separation (T+{dual[0]} to T+{dual[-1]}) show an integer speed on both "
                     f"sides (stage 1 or stack, and stage 2), up to {gap:.0f} km/h apart; a swap of the two speeds there "
                     f"cannot be detected (each continues its own history) and would put one stage's speeds, up to that "
                     f"much different, on the other"
                     + (f"; {len(dual_after)} of them are at or after separation, so stage separation and SES-1 "
                        f"are not reported" if dual_after else ""))
        if severity == "ok":
            severity = "warn"
    n_ambiguous = ambiguous_left_frames(raw)
    n_swapped = swapped_frames(raw)
    if n_swapped:
        warns.append(f"{n_swapped} frames after separation show the stages on swapped sides; "
                     "assigned by continuity")
        if severity == "ok":
            severity = "warn"
    if n_ambiguous:
        warns.append(f"{n_ambiguous} frames after separation show one gauge pair that matches "
                     "neither stage or both; not used")
        if severity == "ok":
            severity = "warn"

    vehicles, fills, info = process_tracks(raw, fam, site_d, az, taint)
    if info["meco_t"] is None:
        msg = f"MECO not decided ({info['meco_reason']})"
        if info.get("stack_keep_to") is not None:
            msg += (f"; copied stack rows kept on the {info['stack_trim_track']} only up to "
                    f"T+{int(info['stack_keep_to'])}, the last sample seen under thrust "
                    "(T+90 if none)")
        warns.append(msg)
        if severity == "ok":
            severity = "warn"
    if not vehicles:
        raise RuntimeError("no vehicle track could be built from the readings")
    if pf_res is not None and pf_res.any_frozen:
        from .pixel_freeze import apply_pixel_freeze
        for vname, d in vehicles.items():
            before_f = frozen_of(d).copy()
            apply_pixel_freeze(d, pf_res)
            if not np.array_equal(before_f, frozen_of(d)):
                vehicles[vname] = derived(d)
        warns.extend(pf_res.warnings)
        if severity == "ok":
            severity = "warn"
    for vname, d in vehicles.items():           # round 9: frozen or flickering overlay (implausibly still)
        st = frozen_of(d)
        if st.any():
            mts = d["mt"].to_numpy(float)[st]
            warns.append(f"{vname}: {int(st.sum())} samples (T+{mts.min():g} to T+{mts.max():g}) are implausibly "
                         f"still (speed within {STILL_V_KMH:g} km/h for {STILL_S} s or more that the data after it do not "
                         "continue or the altitude change does not fit; a flat run of speed (fitted slope within 0.25 g, "
                         f"flicker of any amplitude up to 50 km/h about it) for {STILL_S} s or more that is not followed by "
                         "read data continuing physically (it ends at a gap, an overlay switch, a catch-up jump or the "
                         "end of data) and whose altitude does not confirm a coast; or an altitude that stops while the stage "
                         "was climbing or falling fast): they cannot be told apart from a frozen or flickering overlay (a real "
                         "coast or apogee plateau followed by a dropout or the end of data looks the same). They are "
                         "marked 'frozen' in telemetry.csv and not used for any event, detector, Max Q or derived value")
            if severity == "ok":
                severity = "warn"
    for vname, d in vehicles.items():           # round 13 (R13-3): unexplained speed steps
        st = d["speed_status"].to_numpy(object).astype(str) == "offset" if "speed_status" in d else np.zeros(0, bool)
        if st.any():
            mts = d["mt"].to_numpy(float)[st]
            warns.append(f"{vname}: {int(st.sum())} speed samples (T+{mts.min():g} to T+{mts.max():g}) follow a step "
                         "that the acceleration trend of the read speeds on both sides cannot explain (a display offset "
                         "or misread that persists); until a step undoes it they are marked 'offset' in telemetry.csv and "
                         "not used for any event, detector, Max Q or derived value")
            if severity == "ok":
                severity = "warn"
    for vname, d in vehicles.items():           # round 14 (R14-4): recovery after a frozen run
        st = d["speed_status"].to_numpy(object).astype(str) == "recovering" if "speed_status" in d else np.zeros(0, bool)
        if st.any():
            mts = d["mt"].to_numpy(float)[st]
            warns.append(f"{vname}: {int(st.sum())} speed samples (T+{mts.min():g} to T+{mts.max():g}) follow a frozen "
                         "run before the data rejoin a trajectory that continues it (a catch-up of the display, not "
                         "the vehicle); they are marked 'recovering' in telemetry.csv and not used for any event, "
                         "detector, Max Q or derived value")
            if severity == "ok":
                severity = "warn"
    fam_warns += family_warnings(fam, tracks=vehicles, meco_t=info["meco_t"])
    if fam_warns:
        warns += fam_warns
        severity = "high"
    # strips placed on the time base at mission time >= 0; too few cannot support any event
    n_inflight = int(r.loc[r["mt"] >= 0, "clock_ok"].astype(bool).sum())
    events_ok = n_inflight >= MIN_EVENT_STRIPS
    ev_notes = []
    undecided = {}
    ev = events(vehicles, fam, notes=ev_notes, taint=taint, undecided=undecided) if events_ok else []
    if not events_ok:
        warns.append(f"only {n_inflight} in-flight strips on the time base; no events reported")
        severity = "high"
    elif ev_notes:
        warns += ev_notes
        if severity == "ok":
            severity = "warn"
    ev_withheld_pre = []
    for vname, bb in (info.get("boostback") or {}).items():
        if events_ok and bb and bb.get("kind") == "burn" and bb.get("undecided"):
            for key in ("boostback_start", "boostback_end"):
                ev_withheld_pre.append({"key": key, "label": key.replace("_", " ").capitalize(),
                                        "t": None, "vehicle": vname,
                                        "reason": "boostback not decided: " + bb["undecided"]})
        elif events_ok and bb and bb.get("kind") == "burn":
            d = vehicles[vname]
            for key, label, t in (("boostback_start", "Boostback start", bb["t_start"]),
                                  ("boostback_end", "Boostback end", bb["t_end"])):
                row = d[d["mt"] == t]
                val = float(row["speed_kmh"].iloc[0]) if len(row) and np.isfinite(row["speed_kmh"].iloc[0]) else None
                ev.append({"key": key, "label": label, "t": int(t), "value": val, "vehicle": vname,
                           "method": "sustained proper_g above 1.0 g between MECO + 5 s and MECO + 120 s; value km/h"})
    ev.sort(key=lambda e: e["t"])
    # round 7: one gate (gate.gate) for every event: read samples of its own signal and stage
    # around it, no tainted frame, dependencies, physical order; extremes that fail become
    # "at least" bounds from read samples
    if events_ok:
        meco_kept = any(e["key"] == "meco" for e in ev)
        for k in ("stage_sep", "ses1"):
            if not meco_kept and k not in undecided:
                undecided[k] = "needs MECO, which is not reported"
        # round 9 (F4): frames at or after separation with an unverifiable pairing (see the dual
        # warning) can themselves be what confirms separation; both events are withheld
        if dual_after:
            why = (f"frames at or after separation (T+{dual_after[0]} to T+{dual_after[-1]}) show an "
                   "integer speed on both sides and an altitude on one; a swap of the two gauge "
                   "pairs there cannot be ruled out")
            ev = [e for e in ev if e["key"] not in ("stage_sep", "ses1")]
            for k in ("stage_sep", "ses1"):
                undecided[k] = why
        skip = {"max_q"} if any(n.startswith("Max Q not reported") for n in ev_notes) else set()
        ev, ev_withheld = gate(ev, vehicles, fam, taint=taint, undecided=undecided,
                               skip_missing=skip)
        ev_withheld = ev_withheld_pre + ev_withheld
        ev_withheld += unlisted_extremes(ev, ev_withheld, vehicles)
    else:
        ev_withheld = []
    severity = withheld_warnings(ev_withheld, warns, severity)
    # round 20 (R19-5): engine transitions are found from proper g computed from the read overlay
    # speed and altitude; they are inferences about the engines, not engine telemetry
    for e in ev + ev_withheld:
        b = event_basis(e["key"], fam)
        if b:
            e["basis"] = b

    csv = pd.concat([d.assign(vehicle=v) for v, d in vehicles.items()], ignore_index=True)
    csv = csv.rename(columns={"mt": "t"})
    csv = csv_frame(csv[["vehicle"] + [c for c in csv.columns if c != "vehicle"]])
    csv.to_csv(out / "telemetry.csv", index=False)
    # draw the chart from the rounded values that telemetry.csv holds, so anyone can redraw it from the file
    drawn = {v: g.drop(columns="vehicle").rename(columns={"t": "mt"}).reset_index(drop=True)
             for v, g in csv.groupby("vehicle", sort=False)}
    proof_chart(drawn, ev, title, out / "chart.png")
    timebase_meta = {"segments": [{**s, "offset": round(float(s["offset"]), 2)} for s in segments],
                     "warnings": list(tb["warnings"]), "severity": severity}
    doc = {"schema": "flightreplay/1",
           "meta": {"name": name, "title": title, "family": fam, "site": site_d,
                    "azimuth_deg": az, "clock_offset_s": round(float(offset), 2),
                    "n_strips": int(n_strips), "timebase": timebase_meta,
                    "assumptions": list(ASSUMPTIONS), "tool": TOOL},
           "warnings": warns,
           "events": ev,
           "events_withheld": ev_withheld,
           "vehicles": {v: _vehicle_json(d) for v, d in vehicles.items()},
           "fills": fills}
    from . import anomaly as _anomaly
    _anomaly.attach(doc, name, warns=warns)
    ext_res = None
    if gcat_check or gcat_path is not None or faa_records is not None:
        from .external_records import AMBIGUOUS, MISMATCH, cross_check_external_records
        ext_res = cross_check_external_records(
            doc,
            enable_gcat=bool(gcat_check),
            gcat_path=gcat_path,
            launch_tag=launch_tag,
            launch_utc=launch_utc,
            faa_records_path=faa_records,
            faa_license=faa_license,
        )
        if ext_res.warnings:
            warns.extend(ext_res.warnings)
        # Keep doc["meta"]["timebase"]["severity"] strictly from core pipeline (external records never alter core telemetry metadata).
    doc["warnings"] = warns
    # round 19 (R18 N2): insights built from an earlier telemetry.json no longer describe this one
    stale = out / "insights.json"
    if stale.exists():
        stale.unlink()
    with open(out / "telemetry.json", "w", encoding="ascii") as f:
        json.dump(doc, f, allow_nan=False)
    debug = {"timebase": tb, "timebase_segments": segments,
             "timebase_reason_counts": reason_counts,
             "warnings": warns, "severity": severity, "family_warnings": fam_warns,
             "family": fam, "family_requested": family,
             "stage_sep_s": info["stage_sep_s"], "meco_s": info["meco_t"],
             "stack_trim_track": info["stack_trim_track"],
             "stack_rows_removed": info["stack_rows_removed"],
             "n_strips": int(n_strips), "n_strips_with_groups": int(len(readings)),
             "n_flight_strips_used": int(len(flight)), "n_clock_mismatch": n_mismatch,
             "clock_mismatch_dropped": DROP_CLOCK_MISMATCH,
             "raw_track_rows": {v: int(len(t)) for v, t in raw.items()},
             "clean_stats": info["clean_stats"], "boostback": info.get("boostback"),
             "falcon_ambiguous_left_frames": int(n_ambiguous),
             "falcon_swapped_frames": int(n_swapped)}
    if locator_res is not None:
        debug["overlay_locator"] = locator_res.to_dict()
    if pass2_res is not None:
        debug["pass2_recovery"] = pass2_res.to_debug_dict()
    if pf_res is not None:
        debug["pixel_freeze"] = pf_res.to_debug_dict()
    if cc_res is not None:
        debug["clock_check"] = cc_res.to_debug_dict()
    if ds_res is not None:
        debug["dual_stream"] = ds_res.to_debug_dict()
    if ext_res is not None:
        debug["external_records"] = ext_res.to_dict()
    with open(out / "debug.json", "w", encoding="ascii") as f:
        json.dump(debug, f, indent=2)
    return doc


def unlisted_extremes(ev, ev_withheld, vehicles):
    """Round 10 (O4, general): every track with read speeds has a peak speed and every track
    with read altitudes an apogee, either among the events or listed as withheld; an extreme the
    detector could not place (too few readings, or the data end before it) is listed here
    instead of vanishing from both."""
    have = {(e["key"], e.get("vehicle")) for e in list(ev) + list(ev_withheld)}
    out = []
    for vname, d in vehicles.items():
        for key, col, word, label in (("peak_speed", "speed_kmh", "speed", "Peak speed"),
                                      ("apogee", "alt_km", "altitude", "Apogee")):
            stc = "speed_status" if col == "speed_kmh" else "alt_status"
            if (key, vname) in have or col not in d or stc not in d:
                continue
            read = (d[stc].to_numpy(object).astype(str) == "read") & np.isfinite(d[col].to_numpy(float))
            if not read.any():
                continue
            out.append({"key": key, "label": f"{label} ({vname})", "t": None, "vehicle": vname,
                        "reason": f"no {word} maximum could be placed in the data (too few readings, "
                                  "or the data end before the value falls away from its largest reading)"})
    return out


def withheld_warnings(ev_withheld, warns, severity):
    """Append one warning per withheld or bounded event; raise severity ok to warn if any.
    Director glue (round 6), split out of run so it can be tested on its own."""
    for w in ev_withheld:
        if w.get("hot_staging"):
            warns.append(f"{w['label']} reported only as a lower bound, at or after T+{w['t']} s and "
                         f"at least the value given: {w['reason']}")
        elif w.get("bound"):
            warns.append(f"{w['label']} reported only as a lower bound: {w['reason']}; the true "
                         "maximum and its time may lie in the missing data")
        else:
            warns.append(f"{w['label']} not reported: {w['reason']}; the true event may lie in "
                         "the missing data")
    if ev_withheld and severity == "ok":
        severity = "warn"
    return severity

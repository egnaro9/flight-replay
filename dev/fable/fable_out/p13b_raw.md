=== FILE: flightreplay/vehicles.py ===
```python
"""Vehicle family detection and per-vehicle raw tracks from overlay slot readings.

Input is the readings frame from readings.assemble() after timebase.add_mission_time().
Each track has columns mt, speed_kmh, alt_km, g_overlay, source_slot and carries
df.attrs["stage_sep"] (mission second of the overlay switch to two vehicles, or None).

source_slot "stack" marks rows copied from the combined-vehicle readout into a
track before that vehicle has its own readout. The pipeline keeps such rows in
the booster (Starship) and stage2 (Falcon) tracks only up to MECO + 3 s.

Falcon tracks also carry df.attrs["left_ambiguous"]: the number of frames after
separation whose single (left) gauge pair matched neither stage or both and was
not used. Read it with ambiguous_left_frames(tracks).
"""
import re

import numpy as np
import pandas as pd

FAMILY_TRACKS = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}
FIRST_STAGE_MAX_KMH = {"starship": 10000.0, "falcon": 12000.0}   # family sanity check
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
STAGE1_MAX_KMH = 12000   # Falcon: a left speed above this after separation is never stage 1
CONFIRM_WINDOW_S = 5     # separation condition must recur within this many seconds
STACK_SLOT = "stack"     # source_slot value of copied combined-vehicle rows
# Falcon, left pair without a right pair after separation: fit against each stage's history
LEFT_FIT_ABS_KMH = 30.0  # speed tolerance, absolute part
LEFT_FIT_JITTER_S = 1.0  # timing jitter: tolerance grows by this many seconds of the rate
LEFT_FIT_REL = 0.005     # tolerance part relative to the predicted value (speed and altitude)
LEFT_FIT_ABS_KM = 0.3    # altitude tolerance, absolute part
LEFT_HIST_N = 6          # at most this many recent readings of a stage are used
LEFT_HIST_S = 20         # only readings within this many seconds before the frame are used
POST_MECO_RISE_KMH = 3000.0   # Falcon stage 1 speed may not rise this far above its MECO speed
POST_MECO_SKIP_S = 20    # the rise is looked for later than MECO + this many seconds
POST_MECO_PEAK_S = 200   # without a MECO time: stage 1 peak speed up to this second is MECO
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_INT_RE = re.compile(r"\d+")


def parse_number(s):
    """Float from a digit string like '1234' or '12.3'; NaN for anything else."""
    if isinstance(s, bool):
        return np.nan
    if isinstance(s, (int, float, np.integer, np.floating)):
        x = float(s)
        return x if np.isfinite(x) else np.nan
    if isinstance(s, str) and _NUM_RE.fullmatch(s.strip()):
        return float(s.strip())
    return np.nan


def _is_int(s):
    if isinstance(s, str):
        return bool(_INT_RE.fullmatch(s.strip()))
    return isinstance(s, (int, np.integer)) and not isinstance(s, bool)


def _nums(d, col):
    return np.array([parse_number(x) for x in d[col]], float)


def _prep(r):
    if "mt" not in r:
        raise ValueError("readings have no 'mt' column; run timebase.add_mission_time first")
    d = r[r["mt"] >= 0].sort_values("mt", kind="stable")
    return d.drop_duplicates("mt", keep="first").reset_index(drop=True)


def _first_confirmed(mt, cond):
    """First mt where cond holds and holds again within CONFIRM_WINDOW_S seconds."""
    idx = np.flatnonzero(cond)
    for a, b in zip(idx[:-1], idx[1:]):
        if mt[b] - mt[a] <= CONFIRM_WINDOW_S:
            return int(mt[a])
    return None


def _frame(mt, speed, alt, g, slot, sep):
    df = pd.DataFrame({"mt": mt, "speed_kmh": speed, "alt_km": alt, "g_overlay": g,
                       "source_slot": slot})
    keep = df[["speed_kmh", "alt_km", "g_overlay"]].notna().any(axis=1)
    df = df[keep].drop_duplicates("mt", keep="first").reset_index(drop=True)
    df.attrs["stage_sep"] = sep
    return df


def detect_family(r):
    """'starship' or 'falcon' from the first 60 s after liftoff (needs column mt)."""
    w = r[(r["mt"] >= 0) & (r["mt"] <= 60)]
    l1, l2, r1, r2 = (_nums(w, s) for s in ("L1", "L2", "R1", "R2"))
    n_star = int((np.isfinite(r1) & np.isfinite(r2) & ~np.isfinite(l1)).sum())
    n_falc = int((np.isfinite(l1) & np.isfinite(l2)).sum())
    if n_star == 0 and n_falc == 0:
        raise ValueError("cannot detect vehicle family: no gauge readings in T+0..60 s; "
                         "pass family explicitly")
    return "starship" if n_star > n_falc else "falcon"


def post_meco_rise(track, meco_t=None):
    """Rise in km/h of a first stage track above its speed at MECO, or None.

    The maximum speed later than MECO + POST_MECO_SKIP_S is compared with the speed
    at MECO. meco_t defaults to track.attrs["meco_t"]; if that is missing too, the
    time of the peak speed up to POST_MECO_PEAK_S is taken as MECO."""
    if track is None or "mt" not in track or "speed_kmh" not in track:
        return None
    mt = pd.to_numeric(track["mt"], errors="coerce").to_numpy(float)
    v = pd.to_numeric(track["speed_kmh"], errors="coerce").to_numpy(float)
    fin = np.isfinite(mt) & np.isfinite(v)
    if not fin.any():
        return None
    mt, v = mt[fin], v[fin]
    order = np.argsort(mt, kind="stable")
    mt, v = mt[order], v[order]
    if meco_t is None:
        meco_t = getattr(track, "attrs", {}).get("meco_t")
    if meco_t is None:
        early = mt <= POST_MECO_PEAK_S
        if not early.any():
            return None
        meco_t = mt[early][int(np.argmax(v[early]))]
    meco_t = float(meco_t)
    late = mt > meco_t + POST_MECO_SKIP_S
    if not late.any():
        return None
    v0 = float(np.interp(meco_t, mt, v))
    return float(v[late].max() - v0)


def family_warnings(family, readings=None, tracks=None, meco_t=None):
    """Plain-English warnings when the family or the track assignment looks wrong.

    readings (optional, with mt): the overlay layout is compared with the family.
    tracks (optional, dict of cleaned tracks): the first-stage peak speed is checked
    against FIRST_STAGE_MAX_KMH and, for Falcon, the stage 1 speed after MECO is
    checked against its speed at MECO (POST_MECO_RISE_KMH; meco_t as in
    post_meco_rise). Any warning returned means severity "high"."""
    out = []
    if readings is not None:
        try:
            seen = detect_family(readings)
        except (ValueError, KeyError):
            seen = None
        if seen is not None and seen != family:
            out.append(f"family '{family}' requested but the overlay layout looks like "
                       f"{seen.capitalize()}")
    first = FAMILY_TRACKS[family][0]
    d = (tracks or {}).get(first)
    if d is not None and "speed_kmh" in d:
        v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
        lim = FIRST_STAGE_MAX_KMH[family]
        if np.isfinite(v).any() and float(np.nanmax(v)) > lim:
            out.append(f"{family.capitalize()} {first} track reaches {float(np.nanmax(v)):.0f} "
                       f"km/h, above the {lim:.0f} km/h expected for a first stage; the "
                       "vehicle family or the track assignment is probably wrong")
        if family == "falcon":
            rise = post_meco_rise(d, meco_t)
            if rise is not None and rise > POST_MECO_RISE_KMH:
                out.append(f"stage 1 speed rises by {rise:.0f} km/h after MECO; the stage "
                           "assignment is probably wrong")
    return out


def ambiguous_left_frames(tracks):
    """Number of Falcon frames after separation whose single gauge pair matched
    neither stage or both and was not used (0 for Starship or when there are none)."""
    n = 0
    for d in (tracks or {}).values():
        n = max(n, int(getattr(d, "attrs", {}).get("left_ambiguous", 0) or 0))
    return n


def _predict(ts, vals, t):
    """(value, rate per second) predicted at mission time t from the last up to
    LEFT_HIST_N readings within LEFT_HIST_S seconds before t; None without any.
    Linear fit with at least 2 readings, else the last value with rate 0."""
    xs, ys = [], []
    for k in range(len(ts) - 1, -1, -1):
        if ts[k] < t - LEFT_HIST_S or len(xs) >= LEFT_HIST_N:
            break
        if ts[k] < t:
            xs.append(float(ts[k] - t))
            ys.append(float(vals[k]))
    if not xs:
        return None
    if len(xs) == 1:
        return ys[0], 0.0
    x, y = np.array(xs), np.array(ys)
    xm, ym = x.mean(), y.mean()
    rate = float(((x - xm) * (y - ym)).sum() / ((x - xm) ** 2).sum())
    return float(ym - rate * xm), rate


def _fits(hist_v, hist_h, t, v, h):
    """True if the pair (v km/h, h km; either may be NaN) continues a stage's history."""
    used = False
    if np.isfinite(v):
        p = _predict(hist_v[0], hist_v[1], t)
        if p is None:
            return False
        tol = LEFT_FIT_ABS_KMH + LEFT_FIT_JITTER_S * abs(p[1]) + LEFT_FIT_REL * abs(p[0])
        if abs(v - p[0]) > tol:
            return False
        used = True
    if np.isfinite(h):
        p = _predict(hist_h[0], hist_h[1], t)
        if p is not None:
            tol = LEFT_FIT_ABS_KM + LEFT_FIT_JITTER_S * abs(p[1]) + LEFT_FIT_REL * abs(p[0])
            if abs(h - p[0]) > tol:
                return False
            used = True
    return used


def _left_owner(hist, t, v, h):
    """1 or 2: the stage a left-only pair belongs to; 0: ambiguous (both or neither)."""
    if np.isfinite(v) and v > STAGE1_MAX_KMH:
        return 2                                  # never a first stage speed
    f1 = _fits(hist[(1, "v")], hist[(1, "h")], t, v, h)
    f2 = _fits(hist[(2, "v")], hist[(2, "h")], t, v, h)
    if f1 != f2:
        return 1 if f1 else 2
    return 0


def _falcon(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    sep = _first_confirmed(mt, r1_int & r2_pres & ~cin)
    after = (mt >= sep) if sep is not None else np.zeros(len(d), bool)
    n = len(d)
    nan = np.full(n, np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10. Before separation it belongs to the stack
    # (both tracks); after separation a non-integer R1 is the stage 2 G, never a speed.
    with np.errstate(invalid="ignore"):
        r1_g = stack & ~r1_int & np.isfinite(r1) & (r1 < 10)
    g = np.where(r1_g & ~after, r1, nan)
    g2 = np.where(r1_g, r1, nan)
    r1_speed = np.where(r1_int, r1, nan)
    # after separation, a left pair with no right stage 2 speed or altitude is given
    # to the stage whose own recent readings it continues (see _left_owner); a pair
    # that continues both or neither is not used. Frames are walked in mission time
    # order so that every assigned frame extends the history of its stage.
    cand = (after & ~cin & ~r1_int & ~np.isfinite(r2)
            & (np.isfinite(l1) | np.isfinite(l2)))
    v1, h1, v2, h2 = (np.full(n, np.nan) for _ in range(4))
    slot2 = np.full(n, STACK_SLOT, object)
    own2 = np.zeros(n, bool)
    hist = {(s, q): ([], []) for s in (1, 2) for q in ("v", "h")}
    n_amb = 0
    for i in range(n):
        t = int(mt[i])
        to1 = to2 = False
        if cin[i]:
            if after[i]:                          # cinematic view: stage 2 speed L1, altitude R1
                v2[i], h2[i], slot2[i], to2 = l1[i], r1[i], "cinema", True
        elif not after[i]:                        # combined stack on the left pair
            v1[i], h1[i], to1 = l1[i], l2[i], True
            v2[i], h2[i] = l1[i], l2[i]
        elif cand[i]:
            slot2[i] = "R"
            who = _left_owner(hist, t, l1[i], l2[i])
            if who == 1:
                v1[i], h1[i], to1 = l1[i], l2[i], True
            elif who == 2:
                v2[i], h2[i], slot2[i], to2 = l1[i], l2[i], "L", True
            else:
                n_amb += 1
        else:                                     # stage 1 left, stage 2 right
            v1[i], h1[i], to1 = l1[i], l2[i], True
            v2[i], h2[i], slot2[i], to2 = r1_speed[i], r2[i], "R", True
        if to1:
            for q, x in (("v", v1[i]), ("h", h1[i])):
                if np.isfinite(x):
                    hist[(1, q)][0].append(t)
                    hist[(1, q)][1].append(float(x))
        if to2:
            own2[i] = bool(np.isfinite(v2[i]) or np.isfinite(h2[i]))
            for q, x in (("v", v2[i]), ("h", h2[i])):
                if np.isfinite(x):
                    hist[(2, q)][0].append(t)
                    hist[(2, q)][1].append(float(x))
    s1 = _frame(mt, v1, h1, g, np.full(n, "L", object), sep)
    out = {"stage1": s1}
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
    for df in out.values():
        df.attrs["left_ambiguous"] = int(n_amb)
    return out


def _starship(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    last_ship = np.nan
    for i in range(n):
        if sep is None or mt[i] < sep:            # layout (a): stack on R1/R2
            if rn[i] or np.isfinite(r2[i]):
                bv[i] = sv[i] = r1[i]
                bh[i] = sh[i] = r2[i]
                bs[i] = ss[i] = STACK_SLOT
                if rn[i]:
                    last_ship = r1[i]
        elif rn[i]:                               # layout (b): ship speed on R1, booster on L
            sv[i], ss[i], last_ship = r1[i], "R", r1[i]
            if ln[i] or np.isfinite(l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
        elif ln[i]:                               # layout (c) or R1 unread: continuity test
            if np.isfinite(last_ship) and abs(l1[i] - last_ship) <= SHIP_CONTINUITY * last_ship:
                sv[i], sh[i], ss[i], last_ship = l1[i], l2[i], "L", l1[i]
            else:
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
    nan = np.full(n, np.nan)
    return {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}


def build_tracks(r, family):
    """Dict of raw tracks: Falcon -> stage1 and (only if stage 2 has own readings)
    stage2; Starship -> booster, ship.

    Rows copied from the combined-vehicle readout carry source_slot "stack"
    (Falcon stage2 before the overlay switch; Starship booster and ship before
    the booster readout appears). Falcon: after separation a left pair shown
    without a right pair goes to the stage whose own recent readings it continues
    (stage2 rows of this kind carry source_slot "L"); a left speed above
    STAGE1_MAX_KMH is always stage 2; a pair that continues both stages or neither
    is not used and is counted (ambiguous_left_frames).
    Only mt >= 0 is used; duplicate mt keep the first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)
```

=== EDIT: flightreplay/cli.py ===
```
<<<<<<< OLD
def _bundle(outs, dest):
    """Copy the telemetry.json of each run into dest and write index.json.
    Returns 0, or 2 (nothing written) when a run directory does not exist."""
=======
def _read_meta(src):
    """(meta, None) from a telemetry.json, or (None, short reason) if it is not one."""
    try:
        with open(src, encoding="utf-8") as f:
            doc = json.load(f)
    except (ValueError, OSError) as e:
        return None, f"not valid JSON: {str(e)[:80]}"
    if not isinstance(doc, dict):
        return None, "top level is not an object"
    meta = doc.get("meta")
    if not isinstance(meta, dict):
        return None, "no meta object"
    for key in ("name", "title", "family"):
        if key not in meta:
            return None, f"meta has no {key}"
    return meta, None


def _bundle(outs, dest):
    """Copy the telemetry.json of each run into dest and write index.json.
    Returns 0, or 2 (nothing written) when a run directory does not exist or a
    telemetry.json is malformed."""
>>>>>>> NEW
```

=== EDIT: flightreplay/cli.py ===
```
<<<<<<< OLD
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for o in outs:
        src = _telemetry_path(o)
        with open(src, encoding="utf-8") as f:
            meta = json.load(f)["meta"]
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
=======
    metas = []
    for o in outs:
        src = _telemetry_path(o)
        meta, reason = _read_meta(src)
        if meta is None:
            print(f"error: {src}: not a flightreplay telemetry.json ({reason})", file=sys.stderr)
            return 2
        metas.append((src, meta))
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for src, meta in metas:
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
>>>>>>> NEW
```

=== EDIT: flightreplay/physics.py ===
```
<<<<<<< OLD
    if m.any():
        i, a, b = _peak_window(q, m)
        t_mid = int(np.floor(0.5 * (mt[a] + mt[b]) + 0.5))
=======
    fin_q = np.flatnonzero(np.isfinite(q))
    i, a, b = _peak_window(q, m) if m.any() else (None, None, None)
    # a window that touches the first q sample of the track may be cut off by the
    # start of the data (the true peak may lie before it): no max_q event then
    if i is not None and a > fin_q[0]:
        t_mid = int(np.floor(0.5 * (mt[a] + mt[b]) + 0.5))
>>>>>>> NEW
```

=== EDIT: flightreplay/physics.py ===
```
<<<<<<< OLD
                   "the window, not the value at the midpoint)")
=======
                   "the window, not the value at the midpoint); not reported when the "
                   "window touches the first q sample of the track, because the peak may "
                   "then lie before the data")
>>>>>>> NEW
```

=== EDIT: flightreplay/pipeline.py ===
```
<<<<<<< OLD
from .vehicles import FAMILY_TRACKS, build_tracks, detect_family, family_warnings
=======
from .vehicles import (FAMILY_TRACKS, ambiguous_left_frames, build_tracks, detect_family,
                       family_warnings)
>>>>>>> NEW
```

=== EDIT: flightreplay/pipeline.py ===
```
<<<<<<< OLD
    raw = build_tracks(flight, fam)
=======
    raw = build_tracks(flight, fam)
    n_ambiguous = ambiguous_left_frames(raw)
    if n_ambiguous:
        warns.append(f"{n_ambiguous} frames after separation show one gauge pair that matches "
                     "neither stage or both; not used")
        if severity == "ok":
            severity = "warn"
>>>>>>> NEW
```

=== EDIT: flightreplay/pipeline.py ===
```
<<<<<<< OLD
    fam_warns += family_warnings(fam, tracks=vehicles)
=======
    fam_warns += family_warnings(fam, tracks=vehicles, meco_t=info["meco_t"])
>>>>>>> NEW
```

=== EDIT: flightreplay/pipeline.py ===
```
<<<<<<< OLD
             "clean_stats": info["clean_stats"], "boostback": info.get("boostback")}
=======
             "clean_stats": info["clean_stats"], "boostback": info.get("boostback"),
             "falcon_ambiguous_left_frames": int(n_ambiguous)}
>>>>>>> NEW
```

=== FILE: tests/test_round3_rest.py ===
```python
"""Round 3 tests (rest): Falcon stage assignment from each stage's own history,
the post-MECO rise check, bundle input errors and the Max Q start-of-data rule.
No footage needed."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, physics, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
AMBIGUOUS_TEXT = "show one gauge pair that matches neither stage or both; not used"


# ---------------------------------------------------------------- helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _debug(out):
    return json.loads(_find(out, "debug.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    t = pd.to_numeric(g["t"]).to_numpy(float)
    cx = pd.to_numeric(g["cx"], errors="coerce").to_numpy(float)
    return g, t, cx


def _write(g, path):
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _s2left(lo, hi, path):
    """Stage 2 shown alone on the left for video t lo..hi; booster telemetry dropped."""
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy() & (t >= lo) & (t <= hi)
    drop = gauge & (cx < 0.3)
    move = gauge & (cx > 0.7)
    assert drop.any() and move.any()
    g.loc[move, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[move]]
    return _write(g[~drop], path)


def _veh(tel, vehicle):
    return tel[tel["vehicle"] == vehicle].set_index("t")


def _wrong(tel, base, vehicle):
    """Number of read or filled speed and altitude values of one vehicle that differ
    from the base run by more than max(1 percent, 1 km/h or 0.1 km)."""
    a, b = _veh(tel, vehicle), _veh(base, vehicle)
    n = 0
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        ok = a[st].isin(["read", "filled"]) & a[col].notna()
        common = a.index[ok].intersection(b.index)
        x = a.loc[common, col].to_numpy(float)
        y = b.loc[common, col].to_numpy(float)
        fin = np.isfinite(y)
        tol = np.maximum(0.01 * np.abs(y[fin]), floor)
        n += int((np.abs(x[fin] - y[fin]) > tol).sum())
    return n


def _boostback_keys(doc):
    return {e["key"] for e in doc["events"] if e["key"].startswith("boostback")}


def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _falcon_rows():
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    rows += [_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                  R1=str(5000 + 100 * (mt - 100)), R2=str(mt - 50)) for mt in range(100, 150)]
    return rows                                  # separation at 100, last stage 2 speed 9900


def _falcon(extra):
    return vehicles.build_tracks(pd.DataFrame(_falcon_rows() + extra), "falcon")


def _hist_rows(v1, h1, rate1=0, v2=9000, h2=150.0, patch=None):
    """Separation at 100; for mt 100..149 stage 1 (left) has speed v1 + rate1 * (mt - 150)
    and altitude h1, stage 2 (right) has constant speed v2 and altitude h2. patch
    replaces single left speeds: {mt: text}."""
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    for mt in range(100, 150):
        s = str(v1 + rate1 * (mt - 150))
        rows.append(_row(mt, L1=(patch or {}).get(mt, s), L2="%.1f" % h1,
                         R1=str(v2), R2="%.1f" % h2))
    return rows


def _build(rows):
    return vehicles.build_tracks(pd.DataFrame(rows), "falcon")


def _mts(tr, name):
    return tr[name]["mt"].tolist() if name in tr else []


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r3_base"))
    assert rc == 0
    return _tel(out), _doc(out)


@pytest.fixture(scope="module", params=[(1000, 1049), (930, 1289)], ids=["50s", "360s"])
def s2left_run(request, tmp_path_factory):
    d = tmp_path_factory.mktemp("r3_s2left")
    lo, hi = request.param
    csv = _s2left(lo, hi, d / "s2left.glyphs.csv")
    rc, out = _run(csv, d / "out")
    return (lo, hi), rc, out


@pytest.fixture(scope="module")
def rblank_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r3_rblank")
    g, t, cx = _glyphs()
    drop = (g["kind"] == "gauge").to_numpy() & (cx > 0.7) & (t >= 930) & (t <= 939)
    assert drop.any()
    csv = _write(g[~drop], d / "rblank.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def ng25_run(tmp_path_factory):
    return _run(GLYPHS / "ng25.glyphs.csv", tmp_path_factory.mktemp("r3_ng25"),
                site="slc40", azimuth="44", name="ng25")


# ---------------------------------------------------------------- FIX 1: pipeline

def test_s2left_stage2_alone_on_left_never_reaches_stage1(s2left_run, base_run):
    (lo, hi), rc, out = s2left_run
    base, base_doc = base_run
    assert rc in (0, 3)
    tel, doc = _tel(out), _doc(out)
    assert _wrong(tel, base, "stage1") == 0
    s1 = _veh(tel, "stage1")
    late = s1[(s1.index > 200) & s1["speed_status"].isin(["read", "filled"])]
    assert not (late["speed_kmh"] > 9000).any()
    assert _boostback_keys(doc) <= _boostback_keys(base_doc)
    n_amb = _debug(out)["falcon_ambiguous_left_frames"]
    if n_amb:
        assert any(w.startswith(f"{n_amb} frames after separation") and AMBIGUOUS_TEXT in w
                   for w in doc["warnings"])
    else:
        assert not any(AMBIGUOUS_TEXT in w for w in doc["warnings"])


def test_s2left_50_s_span_is_followed_on_stage2(s2left_run, base_run):
    (lo, hi), rc, out = s2left_run
    if (lo, hi) != (1000, 1049):
        pytest.skip("only the 50 s case")
    base, _ = base_run
    s2, b2 = _veh(_tel(out), "stage2"), _veh(base, "stage2")
    n = 0
    for t in range(250, 286):
        if t not in b2.index or b2.loc[t, "speed_status"] != "read":
            continue
        n += 1
        assert t in s2.index
        assert s2.loc[t, "speed_status"] == "read"
        assert s2.loc[t, "speed_kmh"] == pytest.approx(b2.loc[t, "speed_kmh"], rel=0.01)
    assert n >= 30


def test_rblank_left_pair_stays_on_stage1(rblank_run, base_run):
    rc, out = rblank_run
    assert rc == 0
    tel = _tel(out)
    base, _ = base_run
    s1, b1 = _veh(tel, "stage1"), _veh(base, "stage1")
    for t in range(171, 181):
        assert s1.loc[t, "speed_status"] == "read"
        assert s1.loc[t, "speed_kmh"] == pytest.approx(b1.loc[t, "speed_kmh"], rel=0.01)
    s2 = _veh(tel, "stage2")
    s2 = s2[(s2.index >= 171) & (s2.index <= 180)]
    assert not (s2["speed_status"] == "read").any()
    assert not (s2["alt_status"] == "read").any()


def test_ng25_regression(ng25_run):
    rc, out = ng25_run
    assert rc == 0
    assert any(e["key"] == "seco" for e in _doc(out)["events"])
    s1 = _veh(_tel(out), "stage1")
    assert float(s1["speed_kmh"].max()) < 9000


# ---------------------------------------------------------------- FIX 1: units

def test_left_fit_constants():
    assert vehicles.LEFT_FIT_ABS_KMH == 30
    assert vehicles.LEFT_FIT_JITTER_S == 1.0
    assert vehicles.LEFT_FIT_REL == 0.005
    assert vehicles.LEFT_FIT_ABS_KM == 0.3
    assert vehicles.LEFT_HIST_N == 6
    assert vehicles.LEFT_HIST_S == 20
    assert vehicles.POST_MECO_RISE_KMH == 3000
    assert vehicles.STAGE1_MAX_KMH == 12000


def test_left_pair_continuing_stage2_goes_to_stage2():
    tr = _falcon([_row(150, L1="10000", L2="100"), _row(151, L1="10100", L2="101")])
    for mt, v, h in ((150, 10000.0, 100.0), (151, 10100.0, 101.0)):
        r = _at(tr["stage2"], mt)
        assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", v, h)
    assert tr["stage1"]["mt"].max() == 149
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_continuing_stage1_goes_to_stage1():
    tr = _falcon([_row(150, L1="4000", L2="60.0"), _row(151, L1="3980", L2="60.2")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4000.0
    assert _at(tr["stage1"], 151)["speed_kmh"] == 3980.0
    assert tr["stage2"]["mt"].max() == 149
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_matching_both_stages_goes_to_neither():
    rows = _hist_rows(4000, 60.0, v2=4020, h2=60.2) + [_row(150, L1="4010", L2="60.1")]
    tr = _build(rows)
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1


def test_left_pair_matching_neither_stage_goes_to_neither():
    tr = _falcon([_row(150, L1="7000", L2="80.0")])
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1


@pytest.mark.parametrize("v1,rate1,dv,dh,fits", [
    (2000, 0, 39, 0.0, True), (2000, 0, 41, 0.0, False),      # 30 + 0.005 * 2000 = 40
    (4000, 0, 49, 0.0, True), (4000, 0, 51, 0.0, False),      # 30 + 0.005 * 4000 = 50
    (4000, -20, 69, 0.0, True), (4000, -20, 71, 0.0, False),  # plus 1.0 s * 20 km/h per s
    (4000, 0, 0, 0.3, True), (4000, 0, 0, 0.5, False)])       # 0.3 + 0.005 * 20 km = 0.4
def test_left_fit_tolerances(v1, rate1, dv, dh, fits):
    rows = _hist_rows(v1, 20.0, rate1) + [_row(150, L1=str(v1 + dv), L2="%.1f" % (20.0 + dh))]
    tr = _build(rows)
    assert 150 not in _mts(tr, "stage2")
    assert (150 in _mts(tr, "stage1")) == fits
    assert vehicles.ambiguous_left_frames(tr) == (0 if fits else 1)
    if fits:
        assert _at(tr["stage1"], 150)["speed_kmh"] == float(v1 + dv)


@pytest.mark.parametrize("mt,fits", [(169, True), (170, False)])
def test_left_history_window_is_20_s(mt, fits):
    tr = _build(_hist_rows(4000, 60.0) + [_row(mt, L1="4000", L2="60.0")])
    assert (mt in _mts(tr, "stage1")) == fits
    assert mt not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == (0 if fits else 1)


def test_left_history_uses_last_6_readings():
    # stage 1 reads 4700 at mt 144 and 4000 otherwise. A fit over exactly the last 6
    # readings (144..149) predicts 3767 at mt 150 with a tolerance of 149 km/h; over 5
    # readings it predicts 4000 (tolerance 50), over 7 it predicts 3900 (tolerance 100).
    rows = _hist_rows(4000, 60.0, patch={144: "4700"}) + [_row(150, L1="3767", L2="60.0")]
    tr = _build(rows)
    assert _at(tr["stage1"], 150)["speed_kmh"] == 3767.0
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_above_stage1_max_is_stage2_without_history():
    tr = _build(_hist_rows(4000, 60.0) + [_row(300, L1="26000", L2="200")])
    r = _at(tr["stage2"], 300)
    assert (r["source_slot"], r["speed_kmh"]) == ("L", 26000.0)
    assert 300 not in _mts(tr, "stage1")
    assert vehicles.ambiguous_left_frames(tr) == 0


def _post_meco_track(rise):
    mt = np.arange(0, 401)
    v = np.interp(mt, [0, 150, 250, 400], [0.0, 8000.0, 6000.0, 8000.0 + rise])
    return pd.DataFrame({"mt": mt, "speed_kmh": v})


@pytest.mark.parametrize("meco_t", [None, 150])
def test_post_meco_rise_check(meco_t):
    w = vehicles.family_warnings("falcon", tracks={"stage1": _post_meco_track(3500.0)},
                                 meco_t=meco_t)
    assert len(w) == 1
    assert "stage 1 speed rises by 3500 km/h after MECO" in w[0]
    assert "stage assignment is probably wrong" in w[0]
    assert vehicles.family_warnings("falcon", tracks={"stage1": _post_meco_track(2500.0)},
                                    meco_t=meco_t) == []


def test_post_meco_rise_check_is_falcon_only():
    w = vehicles.family_warnings("starship", tracks={"booster": _post_meco_track(1500.0)})
    assert w == []


# ---------------------------------------------------------------- FIX 2: bundle

@pytest.mark.parametrize("text", ["not json", '{"meta": {}}', '{"events": []}', "[1, 2]"])
def test_bundle_malformed_telemetry_returns_2(tmp_path, capsys, text):
    run = tmp_path / "run"
    run.mkdir()
    (run / "telemetry.json").write_text(text, encoding="utf-8")
    dest = tmp_path / "dest"
    rc = cli.main(["bundle", str(run), "-o", str(dest)])
    err = capsys.readouterr().err
    assert rc == 2
    assert err.startswith("error: ")
    assert str(run / "telemetry.json") in err
    assert "not a flightreplay telemetry.json (" in err
    assert "Traceback" not in err
    assert not dest.exists()


def test_bundle_good_then_malformed_writes_nothing(tmp_path, capsys):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    (good / "telemetry.json").write_text(
        json.dumps({"meta": {"name": "a", "title": "A", "family": "falcon"}}), encoding="utf-8")
    (bad / "telemetry.json").write_text("not json", encoding="utf-8")
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(good), str(bad), "-o", str(dest)]) == 2
    assert "not a flightreplay telemetry.json" in capsys.readouterr().err
    assert not dest.exists()
    assert cli.main(["bundle", str(good), "-o", str(dest)]) == 0
    assert (dest / "a.json").is_file() and (dest / "index.json").is_file()


# ---------------------------------------------------------------- FIX 3: Max Q

def _q_track(q):
    mt = np.arange(80, 80 + len(q))
    return pd.DataFrame({"mt": mt, "speed_kmh": 3000.0 + 10.0 * (mt - 80),
                         "alt_km": 20.0 + 0.2 * (mt - 80), "q_kpa": np.asarray(q, float),
                         "proper_g": 1.0, "accel_g": 0.5,
                         "speed_status": "read", "alt_status": "read"})


def test_max_q_not_emitted_when_window_touches_start_of_data():
    ev = physics.events({"stage1": _q_track(np.linspace(30.0, 1.0, 121))}, "falcon")
    assert not any(e["key"] == "max_q" for e in ev)


def test_max_q_emitted_when_peak_is_inside_the_data():
    q = 30.0 - 0.02 * (np.arange(121) - 30.0) ** 2
    ev = physics.events({"stage1": _q_track(q)}, "falcon")
    e = next(e for e in ev if e["key"] == "max_q")
    assert e["window"][0] > 80 and e["window"][0] <= 110 <= e["window"][1]
    assert "first q sample" in e["method"]


def test_f9b_base_run_still_has_max_q(base_run):
    _, doc = base_run
    assert any(e["key"] == "max_q" and e["value"] is not None for e in doc["events"])
```

=== REPLACE TEST: tests/test_round1.py::test_falcon_left_only_pair_below_12000_after_separation_stays_stage1 ===
Why: this test asserted the old cutoff; a left pair that continues stage 2's history (9900 km/h at T+149) is now stage 2 even below 12000 km/h.
```python
def test_falcon_left_only_pair_below_12000_after_separation_stays_stage1():
    # round 3 (R3-1): the 12000 km/h cutoff is gone; this pair continues the stage 2
    # history, so it is stage 2 (name kept so the replacement is one for one)
    tr = _falcon([_row(150, L1="10000", L2="101"), _row(151, L1="10100", L2="102")])
    assert _at(tr["stage2"], 150)["speed_kmh"] == 10000.0
    r = _at(tr["stage2"], 151)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 10100.0, 102.0)
    assert tr["stage1"]["mt"].max() == 149
```

=== REPLACE TEST: tests/test_round1.py::test_falcon_g_on_r1_after_separation_is_not_stage2_speed ===
Why: the old left pair (3000 km/h against a stage 1 history at about 4000) now matches neither stage and is not used; the G-in-R1 rule is unchanged, so the left pair is made to continue stage 1.
```python
def test_falcon_g_on_r1_after_separation_is_not_stage2_speed():
    tr = _falcon([_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                       R1="4.0") for mt in range(150, 155)])
    s2 = tr["stage2"]
    assert not (s2["speed_kmh"] == 4.0).any()
    r = _at(s2, 152)
    assert np.isnan(r["speed_kmh"]) and r["g_overlay"] == 4.0
    assert _at(tr["stage1"], 152)["speed_kmh"] == 3960.0
    assert np.isnan(_at(tr["stage1"], 152)["g_overlay"])
```

NOTES
1. Nothing here was run: I had no glyph data or interpreter, so the f9b and NG-25 pipeline tests in particular are unverified. `test_stage1_max_constant` and `test_falcon_slow_left_only_pair_after_separation_stays_stage1` should pass unchanged.
2. A left-only speed above `STAGE1_MAX_KMH` goes straight to stage 2 with no history fit. I read "can never be stage 1" this way because the NG-25 case and `test_falcon_left_only_pair_at_26000_goes_to_stage2` (9900 to 26150 km/h in one second) need it. A misread above 12000 therefore lands in stage 2 and is left to cleaning.
3. Stage 2's history holds only its own readings after the overlay switch (right pair, cinema, assigned left pairs), not the copied stack rows. Stage 1's history includes the stack rows.
4. Risk from the "no recent history cannot fit" rule: if a stage's readout is absent for more than 20 s and comes back alone on the left below 12000 km/h, those frames stay unused until a right pair returns. They are counted and warned. In the (930, 1289) case this may mean a long unused span rather than a followed stage 2; the test accepts either.
5. A left pair with altitude but no speed is fitted on altitude alone. Just after separation that usually matches both stages, so it is not used.
6. The ambiguous count is `vehicles.ambiguous_left_frames(tracks)`, read from `attrs["left_ambiguous"]` on the raw tracks. The pipeline adds the warning, raises severity from ok to warn only, and writes `falcon_ambiguous_left_frames` to `debug.json`, which the tests read.
7. `family_warnings` gains an optional `meco_t`, which the pipeline now passes. Without it, it uses the track's `attrs["meco_t"]`, then the stage 1 peak in the first 200 s. If the pipeline's MECO is itself wrong (the early-drop fallback), this check can fire on a good flight.
8. `_bundle` now validates every input before creating the destination and requires `meta.name`, `meta.title` and `meta.family`. The two `physics.py` OLD blocks come from the excerpt only, so please confirm they are unique in the full file. I did not add the Max Q rule to `ASSUMPTIONS` in `pipeline.py`.
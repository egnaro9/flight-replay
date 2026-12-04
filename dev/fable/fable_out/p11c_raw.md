=== FILE: flightreplay/vehicles.py ===
```python
"""Vehicle family detection and per-vehicle raw tracks from overlay slot readings.

Input is the readings frame from readings.assemble() after timebase.add_mission_time().
Each track has columns mt, speed_kmh, alt_km, g_overlay, source_slot and carries
df.attrs["stage_sep"] (mission second of the overlay switch to two vehicles, or None).

source_slot "stack" marks rows copied from the combined-vehicle readout into a
track before that vehicle has its own readout. The pipeline keeps such rows in
the booster (Starship) and stage2 (Falcon) tracks only up to MECO + 3 s.
"""
import re

import numpy as np
import pandas as pd

FAMILY_TRACKS = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}
FIRST_STAGE_MAX_KMH = {"starship": 10000.0, "falcon": 12000.0}   # family sanity check
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
STAGE1_MAX_KMH = 12000   # Falcon: a left speed above this after separation is stage 2
CONFIRM_WINDOW_S = 5     # separation condition must recur within this many seconds
STACK_SLOT = "stack"     # source_slot value of copied combined-vehicle rows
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


def family_warnings(family, readings=None, tracks=None):
    """Plain-English warnings when the family looks wrong.

    readings (optional, with mt): the overlay layout is compared with the family.
    tracks (optional, dict of cleaned tracks): the first-stage peak speed is checked
    against FIRST_STAGE_MAX_KMH. Any warning returned means severity "high"."""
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
    return out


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
    r1_g = stack & ~r1_int & np.isfinite(r1) & (r1 < 10)
    g = np.where(r1_g & ~after, r1, nan)
    g2 = np.where(r1_g, r1, nan)
    # after separation: a left pair is stage 2 (alone on the left, for example after
    # SECO) when the right pair shows no stage 2 speed or altitude and the left speed
    # is above STAGE1_MAX_KMH or continues the last stage 2 speed
    left2 = np.zeros(n, bool)
    last2 = np.nan
    for i in np.flatnonzero(after):
        if cin[i]:
            if np.isfinite(l1[i]):
                last2 = l1[i]
        elif r1_int[i]:
            last2 = r1[i]
        elif np.isfinite(l1[i]) and not np.isfinite(r2[i]):
            near = np.isfinite(last2) and abs(l1[i] - last2) <= SHIP_CONTINUITY * last2
            if l1[i] > STAGE1_MAX_KMH or near:
                left2[i] = True
                last2 = l1[i]
    s1m = stack & ~left2
    s1 = _frame(mt, np.where(s1m, l1, nan), np.where(s1m, l2, nan), g,
                np.full(n, "L", object), sep)
    out = {"stage1": s1}
    c2, r2m = cin & after, stack & after & ~left2
    r1_speed = np.where(r1_int, r1, nan)
    v2 = np.where(c2 | left2, l1, np.where(r2m, r1_speed, np.where(stack, l1, nan)))
    h2 = np.where(c2, r1, np.where(left2, l2, np.where(r2m, r2, np.where(stack, l2, nan))))
    slot2 = np.where(c2, "cinema",
                     np.where(left2, "L", np.where(r2m, "R", STACK_SLOT))).astype(object)
    own2 = (c2 | r2m | left2) & (np.isfinite(v2) | np.isfinite(h2))
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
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
    the booster readout appears). Falcon stage2 rows read from the left pair after
    separation carry source_slot "L". Only mt >= 0 is used; duplicate mt keep the
    first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)
```

=== FILE: flightreplay/timebase.py ===
```python
"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds. fit_segments / apply_segments give a piecewise time
base (one offset per segment) that survives stream stalls and flags replays.
"""
import numpy as np
import pandas as pd

TOL_S = 1.5
BRACKET_S = 300    # director edit (was 10): a clockless strip is used when consistent clocks of the same segment lie on both sides within 300 s; a stall in between would have changed the offset
REPLAY_OVERLAP_S = 0     # any mission time overlap with an earlier segment is a replay (director edit, was 5)
UNUSABLE_FRAC = 0.10
UNBRACKETED_RUN_WARN = 10   # warn for every run of at least this many consecutive unbracketed strips
REASONS = ("ok", "clock_mismatch", "unbracketed", "replay")


def _t_and_clock(readings):
    t = pd.to_numeric(readings["t"], errors="coerce").to_numpy(float)
    ca = pd.to_numeric(readings["clock_abs"], errors="coerce").to_numpy(float)
    return t, ca


def fit_offset(readings):
    """Return (offset, info) with mission_time = video_t - offset.

    Candidates t - clock_abs (assuming T+) are binned at 1 s; the mode is refined
    by the median of candidates within TOL_S of it. Countdown strips satisfy
    t + clock_abs ~ offset and are only counted (info["n_minus"]).
    """
    t, ca = _t_and_clock(readings)
    m = np.isfinite(t) & np.isfinite(ca)
    if not m.any():
        raise ValueError("no readable mission clock in any strip; cannot fit the time base")
    cand = t[m] - ca[m]
    vals, counts = np.unique(np.floor(cand + 0.5).astype(int), return_counts=True)
    k = int(np.argmax(counts))
    mode = float(vals[k])
    offset = float(np.median(cand[np.abs(cand - mode) <= TOL_S]))
    info = {
        "offset": offset,
        "mode": mode,
        "mode_count": int(counts[k]),
        "n_clock": int(m.sum()),
        "n_plus": int((np.abs(cand - offset) <= TOL_S).sum()),
        "n_minus": int((np.abs(t[m] + ca[m] - offset) <= TOL_S).sum()),
        "n_strips": int(len(readings)),
    }
    info["n_disagree"] = max(info["n_clock"] - info["n_plus"] - info["n_minus"], 0)
    return offset, info


def add_mission_time(readings, offset):
    """Copy of readings with mt = round(t - offset) (int, liftoff = 0) and clock_ok
    (unsigned clock within TOL_S of |t - offset|, or clock missing)."""
    r = readings.copy()
    t, ca = _t_and_clock(r)
    r["mt"] = np.round(t - offset).astype(int)
    r["clock_ok"] = ~np.isfinite(ca) | (np.abs(np.abs(t - offset) - ca) <= TOL_S)
    return r


# ---------------------------------------------------------------- piecewise time base

def _mode_offset(cand, tol):
    """fit_offset logic on a set of candidates: 1 s mode refined by the median near it."""
    vals, counts = np.unique(np.floor(cand + 0.5).astype(int), return_counts=True)
    mode = float(vals[int(np.argmax(counts))])
    return float(np.median(cand[np.abs(cand - mode) <= tol]))


def _consistent(t, ca, off, tol):
    """Unsigned clock agrees with |t - off| (T+ and countdown strips alike)."""
    with np.errstate(invalid="ignore"):
        return np.isfinite(ca) & (np.abs(np.abs(t - off) - ca) <= tol)


def _seg_index(t, segments):
    bounds = np.array([s["t0"] for s in segments[1:]], float)
    idx = np.searchsorted(bounds, t, side="right")
    return idx, np.array([s["offset"] for s in segments], float)[idx]


def _classify(t, ca, segments, tol, bracket_s):
    """(offset per strip, reason per strip) for the given segments."""
    idx, off = _seg_index(t, segments)
    has = np.isfinite(ca)
    cons = _consistent(t, ca, off, tol)
    reason = np.where(has & ~cons, "clock_mismatch", "ok").astype(object)
    for k, s in enumerate(segments):
        in_k = idx == k
        sub = np.flatnonzero(in_k & ~has)
        tc, x = np.sort(t[in_k & cons]), t[sub]
        br = np.zeros(len(x), bool)
        if len(tc) and len(x):
            i = np.searchsorted(tc, x)
            with np.errstate(invalid="ignore"):
                before = (i > 0) & (x - tc[np.maximum(i - 1, 0)] <= bracket_s)
                after = (i < len(tc)) & (tc[np.minimum(i, len(tc) - 1)] - x <= bracket_s)
            br = before & after
        reason[sub[~br]] = "unbracketed"
        if s.get("replay"):
            reason[in_k] = "replay"
    return off, reason


def _unbracketed_runs(t, reason):
    """(n, t_first, t_last) for every run of consecutive unbracketed strips, in
    video time order."""
    order = np.argsort(t, kind="stable")
    unb = np.array([x == "unbracketed" for x in reason[order]], bool)
    edges = np.flatnonzero(np.diff(np.r_[False, unb, False]))
    return [(int(b - a), float(t[order[a]]), float(t[order[b - 1]]))
            for a, b in zip(edges[::2], edges[1::2])]


def fit_segments(readings, tol=TOL_S, min_run=5):
    """Piecewise time base. Returns (segments, info).

    Each segment is {"t0", "t1", "offset", "n_clock", "n_mismatch"} plus "mt0", "mt1"
    (mission time range of its consistent clock readings) and "replay". A new segment
    needs min_run consecutive clock readings agreeing on a different offset; isolated
    disagreeing readings stay in the current segment as mismatches."""
    t, ca = _t_and_clock(readings)
    m = np.isfinite(t) & np.isfinite(ca)
    if not m.any():
        raise ValueError("no readable mission clock in any strip; cannot fit the time base")
    order = np.argsort(t[m], kind="stable")
    tc, cc = t[m][order], ca[m][order]
    cand = tc - cc
    cur, starts, offs, pend = None, [], [], []
    for k in range(len(tc)):
        if cur is not None and abs(abs(tc[k] - cur) - cc[k]) <= tol:
            pend = []                                  # agrees with the current segment
            continue
        if pend and abs(cand[k] - float(np.median(cand[pend]))) <= tol:
            pend.append(k)
        else:
            pend = [k]
        if len(pend) < min_run:
            continue
        new = _mode_offset(cand[pend], tol)
        if cur is not None and abs(new - cur) <= tol:
            continue
        starts.append(float(tc[pend[0]]))
        offs.append(new)
        cur, pend = new, []
    fallback = cur is None
    if fallback:                                       # no consistent run: global mode
        starts, offs = [float(tc[0])], [_mode_offset(cand, tol)]

    segs = [{"t0": s, "offset": float(o)} for s, o in zip(starts, offs)]
    idx, off = _seg_index(t, segs)
    has, cons = np.isfinite(ca), _consistent(t, ca, off, tol)
    for k, s in enumerate(segs):
        in_k = (idx == k) & np.isfinite(t)
        tk, mk = t[in_k], np.round(t[in_k & cons] - s["offset"])
        s.update({"t0": float(tk.min()), "t1": float(tk.max()),
                  "n_clock": int((in_k & has).sum()),
                  "n_mismatch": int((in_k & has & ~cons).sum()),
                  "mt0": int(mk.min()) if len(mk) else None,
                  "mt1": int(mk.max()) if len(mk) else None})
        s["replay"] = bool(s["mt0"] is not None and any(
            e["mt0"] is not None
            and min(s["mt1"], e["mt1"]) - max(s["mt0"], e["mt0"]) > REPLAY_OVERLAP_S
            for e in segs[:k]))
    segs[0]["t0"] = float(np.nanmin(t))

    _, reason = _classify(t, ca, segs, tol, BRACKET_S)
    counts = {k: int((reason == k).sum()) for k in REASONS}
    n = int(len(t))
    warns = []
    for a, b in zip(segs[:-1], segs[1:]):
        warns.append(f"stream gap or stall: mission clock offset changed by "
                     f"{b['offset'] - a['offset']:+.0f} s at video t {b['t0']:.0f}")
    for s in segs:
        if s["replay"]:
            warns.append(f"replay: video t {s['t0']:.0f} to {s['t1']:.0f} repeats mission time "
                         f"{s['mt0']} to {s['mt1']} s already covered earlier; "
                         "these strips are not used")
    bad = counts["clock_mismatch"] + counts["unbracketed"]
    if n and bad / n > UNUSABLE_FRAC:
        warns.append(f"{bad} of {n} strips ({100.0 * bad / n:.0f} percent) have a mission clock "
                     "that disagrees with the time base or is unreadable without consistent "
                     "readings close by; they are not used")
    for n_run, ta, tb_ in _unbracketed_runs(t, reason):
        if n_run >= UNBRACKETED_RUN_WARN:
            warns.append(f"{n_run} strips at video t {ta:.0f} to {tb_:.0f} have no readable "
                         "clock and no consistent clock after them; not used (for example a "
                         "replay with the clock hidden)")
    if fallback:
        warns.append(f"no readable clock run: fewer than {min_run} consecutive agreeing mission "
                     "clock readings; the time base uses the most common offset only")
    n_noclock = int((~has).sum())
    if n and n_noclock / n > 0.5:
        warns.append(f"no readable clock in {n_noclock} of {n} strips")
    with np.errstate(invalid="ignore"):
        fl = np.round(t - off) >= 0
    frac_fl = float((reason[fl] != "ok").mean()) if fl.any() else 0.0
    high = frac_fl > UNUSABLE_FRAC or any(s["replay"] for s in segs)
    if frac_fl > UNUSABLE_FRAC:
        warns.append(f"{100.0 * frac_fl:.0f} percent of in-flight strips cannot be placed on "
                     "the time base and are not used")
    info = {"offset": segs[0]["offset"], "n_strips": n, "n_clock": int(m.sum()),
            "n_segments": len(segs), "fallback_mode": bool(fallback), "reason_counts": counts,
            "in_flight_unusable_frac": round(frac_fl, 4), "warnings": warns,
            "severity": "high" if high else ("warn" if warns else "ok")}
    return segs, info


def apply_segments(readings, segments, bracket_s=BRACKET_S):
    """Copy of readings with mt (int), clock_ok (bool) and tb_reason: "ok",
    "clock_mismatch", "unbracketed" or "replay". clock_ok is True only for "ok"."""
    if not segments:
        raise ValueError("no time base segments; cannot assign mission time")
    r = readings.copy()
    t, ca = _t_and_clock(r)
    off, reason = _classify(t, ca, list(segments), TOL_S, bracket_s)
    r["mt"] = np.round(t - off).astype(int)
    r["clock_ok"] = np.array([x == "ok" for x in reason], bool)
    r["tb_reason"] = [str(x) for x in reason]
    return r
```

=== FILE: tests/test_round1.py ===
```python
"""Round 1 tests: constants pinned through behaviour, time base cases, pipeline
outputs, CLI exit codes and the Falcon layout fix. No footage needed."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import glyphs, physics, readings, timebase, vehicles

ROOT = Path(__file__).resolve().parents[1]
F9B = ROOT / "data" / "glyphs" / "f9b.glyphs.csv"


# ---------------------------------------------------------------- helpers

def _raw(mt, v, h=100.0):
    mt = np.asarray(mt, int)
    alt = np.broadcast_to(np.asarray(h, float), mt.shape).copy()
    return pd.DataFrame({"mt": mt, "speed_kmh": np.asarray(v, float), "alt_km": alt,
                         "g_overlay": np.nan, "source_slot": "L"})


def _status(out, col, ts):
    return out.loc[out["mt"].isin(list(ts)), col].tolist()


def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _pg(values):
    pg = np.asarray(values, float)
    return pd.DataFrame({"mt": np.arange(len(pg)), "proper_g": pg})


# ---------------------------------------------------------------- 1. GATE_JITTER_S

def test_gate_drops_jump_of_7p9_g_across_an_8_s_gap():
    # With 1 s of jitter a 1 s step passes up to 12 g, so the jump sits behind an 8 s gap:
    # 2230 km/h in 8 s is 7.9 g, above 6 g * (8 + 1) / 8 but below 6 g * (8 + 5) / 8.
    mt = np.arange(200, 321)
    v = 5000.0 + 10.0 * (mt - 200)
    v[(mt > 250) & (mt < 258)] = np.nan
    v[mt == 258], v[mt == 259] = 7730.0, 7740.0
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", [258, 259]) == ["dropped"] * 2
    assert _status(out, "speed_status", range(260, 264)) == ["read"] * 4
    assert out.attrs["clean_stats"]["speed"]["gate"] == 2


def test_gate_keeps_stale_frame_at_3_g():
    mt = np.arange(300, 361)
    v = 24000.0 + 106.0 * (mt - 300)             # 3 g
    v[mt == 330] = v[mt == 329]                  # stale frame: 1 s timing slip, then catch-up
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert set(out["speed_status"]) == {"read"}
    assert out.attrs["clean_stats"]["speed"]["gate"] == 0


# ---------------------------------------------------------------- 2. MIN_SCORE

@pytest.fixture(scope="module")
def lib():
    return glyphs.load_lib(glyphs.DEFAULT_LIB)


def _unit(v):
    v = np.asarray(v, float) - np.mean(v)
    return v / np.linalg.norm(v)


def test_mix_of_two_templates_is_unread(lib):
    vec = np.asarray(lib[0], float)
    best = None
    for i in range(len(vec) - 1):
        m = vec[i] + vec[i + 1:]
        with np.errstate(all="ignore"):
            m = m / np.linalg.norm(m, axis=1, keepdims=True)
            top = np.nan_to_num((m @ vec.T).max(axis=1), nan=9.0)
        j = int(np.argmin(np.abs(top - 0.665)))
        if best is None or abs(top[j] - 0.665) < abs(best[0] - 0.665):
            best = (float(top[j]), m[j])
    assert best is not None and 0.55 < best[0] < 0.78
    char, score = glyphs.classify(best[1].astype(np.float32), lib)
    assert 0.55 < score < 0.78
    assert char == "?" and not char.isdigit()


def test_real_template_with_small_noise_is_read(lib):
    rng = np.random.default_rng(1)
    v = _unit(np.asarray(lib[0][0], float) + rng.normal(0.0, 0.01, lib[0].shape[1]))
    char, score = glyphs.classify(v.astype(np.float32), lib)
    assert score > 0.85
    assert char == lib[1][0]


@pytest.mark.parametrize("s,read", [(0.79, False), (0.81, True)])
def test_score_threshold_is_0p80(lib, s, read):
    vec = np.asarray(lib[0], float)
    r = np.random.default_rng(2).normal(size=vec.shape[1])
    r -= vec.T @ np.linalg.lstsq(vec.T, r, rcond=None)[0]     # orthogonal to every template
    assert np.linalg.norm(r) > 1e-3
    v = s * vec[0] + np.sqrt(1.0 - s * s) * r / np.linalg.norm(r)
    char, score = glyphs.classify(v, lib)
    assert score == pytest.approx(s, abs=1e-3)
    assert (char == lib[1][0]) if read else (char == "?")


# ---------------------------------------------------------------- 3. ISLAND_MAX_N

def test_short_wrong_island_after_gap_is_undone():
    mt = np.arange(200, 341)
    v = 5000.0 + 10.0 * (mt - 200)
    v[(mt > 250) & (mt < 275)] = np.nan
    island = (mt >= 275) & (mt <= 282)           # 8 self-consistent readings, 4500 km/h high
    v[island] += 4500.0
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", range(275, 283)) == ["dropped"] * 8
    assert set(_status(out, "speed_status", range(283, 341))) == {"read"}
    assert out.attrs["clean_stats"]["speed"]["gate"] == 8


# ---------------------------------------------------------------- 4. SHIP_CONTINUITY

def _starship_rows():
    rows = [_row(mt, R1=str(100 * mt), R2="%.1f" % (0.5 * mt)) for mt in range(0, 60)]
    rows += [_row(mt, L1=str(6000 - 50 * (mt - 60)), L2="%.1f" % (30 - 0.1 * (mt - 60)),
                  R1=str(100 * mt)) for mt in range(60, 100)]
    rows += [_row(mt, L1=str(100 * mt), L2=str(mt)) for mt in range(100, 120)]
    return rows                                  # last ship speed 11900 km/h


def test_starship_left_reading_20_percent_off_goes_to_booster():
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="9520", L2="20.0")])
    tr = vehicles.build_tracks(df, "starship")
    assert 120 not in tr["ship"]["mt"].tolist()
    r = _at(tr["booster"], 120)
    assert (r["source_slot"], r["speed_kmh"]) == ("L", 9520.0)


def test_starship_left_reading_5_percent_off_stays_with_ship():
    df = pd.DataFrame(_starship_rows() + [_row(120, L1="11305", L2="121")])
    tr = vehicles.build_tracks(df, "starship")
    assert 120 not in tr["booster"]["mt"].tolist()
    assert _at(tr["ship"], 120)["speed_kmh"] == 11305.0


# ---------------------------------------------------------------- 5. BINS R1 edge

def _g(t, cx, text):
    return dict(t=t, kind="gauge", cx=cx, cy=0.61, text=text, value=float(text),
                min_score=0.97, n_glyphs=3, x=0, y=0, w=10, h=28)


@pytest.mark.parametrize("cx,in_r1", [(0.79, True), (0.86, True), (0.775, False)])
def test_r1_slot_edges(cx, in_r1):
    out = readings.assemble(pd.DataFrame([_g(10, 0.07, "1234"), _g(10, cx, "1.5")]))
    row = out.iloc[0]
    assert row["L1"] == "1234"
    assert bool(row["R1_present"]) == in_r1
    assert (row["R1"] == "1.5") if in_r1 else pd.isna(row["R1"])


# ---------------------------------------------------------------- 6. MECO_MIN_S

def test_meco_ignores_throttle_bucket_at_t70():
    pg = np.full(201, 2.0)
    pg[70:77] = 0.4                              # sustained drop before T+90
    pg[151:] = 0.0                               # real cutoff
    assert physics.find_meco(_pg(pg)) == 150


def test_meco_falls_back_to_early_drop_when_no_later_one():
    pg = np.full(201, 2.0)
    pg[70:] = 0.4
    assert physics.find_meco(_pg(pg)) == 69


# ---------------------------------------------------------------- 7. SUSTAIN_S

def test_meco_ignores_dip_after_short_thrust_spike():
    # 1.0 g, a 2 s spike to 1.5 g, a 3 s dip at T+120, recovery, real cutoff at T+150.
    # The thrust before the dip is not sustained above 1.2 g over SUSTAIN_S.
    pg = np.full(201, 1.0)
    pg[118:120] = 1.5
    pg[120:123] = 0.3
    pg[123:151] = 2.0
    pg[151:] = 0.0
    assert physics.find_meco(_pg(pg)) == 150


# ---------------------------------------------------------------- 8. range limits

@pytest.mark.parametrize("plateau,expected", [(30000.0, "read"), (40000.0, "dropped")])
def test_speed_range_limit(plateau, expected):
    mt = np.arange(200, 401)
    v = np.minimum(20000.0 + 200.0 * (mt - 200), plateau)     # smooth ramp, long plateau
    out = physics.clean_track(_raw(mt, v), "stage1")
    assert _status(out, "speed_status", [230, 350]) == ["read", expected]


@pytest.mark.parametrize("plateau,expected", [(440.0, "read"), (600.0, "dropped")])
def test_altitude_range_limit(plateau, expected):
    mt = np.arange(200, 401)
    h = np.minimum(300.0 + 5.0 * (mt - 200), plateau)
    out = physics.clean_track(_raw(mt, np.full(len(mt), 25000.0), h), "stage1")
    assert _status(out, "alt_status", [220, 350]) == ["read", expected]


# ---------------------------------------------------------------- 9. time base

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t), "clock_abs": np.asarray(ca, float)})


def _base():
    t = np.arange(100, 400)                      # offset 100, mission time 0..299
    return t, (t - 100).astype(float)


def test_stall_gives_two_segments_and_continuous_mission_time():
    t, ca = _base()
    df = _clock(np.where(t > 250, t + 20, t), ca)
    segs, info = timebase.fit_segments(df)
    assert info["n_segments"] == 2
    assert [s["offset"] for s in segs] == [100.0, 120.0]
    assert any("stall" in w for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    assert r["mt"].tolist() == list(range(300))
    assert r["clock_ok"].all() and set(r["tb_reason"]) == {"ok"}


def test_clockless_tail_is_unbracketed_and_warned():
    t, ca = _base()
    df = _clock(np.r_[t, np.arange(400, 430)], np.r_[ca, np.full(30, np.nan)])
    segs, info = timebase.fit_segments(df)
    assert info["reason_counts"]["unbracketed"] == 30
    assert info["severity"] in ("warn", "high")
    assert any("30 strips at video t 400 to 429 have no readable clock and no consistent "
               "clock after them; not used" in w for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    tail = r[r["t"] >= 400]
    assert set(tail["tb_reason"]) == {"unbracketed"} and not tail["clock_ok"].any()
    assert r.loc[r["t"] < 400, "clock_ok"].all()


def test_nine_clockless_strips_give_no_run_warning():
    t, ca = _base()
    df = _clock(np.r_[t, np.arange(400, 409)], np.r_[ca, np.full(9, np.nan)])
    _, info = timebase.fit_segments(df)
    assert info["reason_counts"]["unbracketed"] == 9
    assert not any("no readable clock and no consistent" in w for w in info["warnings"])


def test_block_of_8_repeated_mission_times_is_replay_high():
    t, ca = _base()
    blk = (t >= 200) & (t < 208)
    ca[blk] = np.arange(50, 58)                  # clock shows T+50..57 again
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    assert info["severity"] == "high"
    assert any(w.startswith("replay") for w in info["warnings"])
    r = timebase.apply_segments(df, segs)
    assert set(r.loc[blk, "tb_reason"]) == {"replay"} and not r.loc[blk, "clock_ok"].any()
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}
    assert r.loc[~blk, "mt"].tolist() == (t[~blk] - 100).tolist()


def test_isolated_clock_misreads_stay_in_segment():
    t, ca = _base()
    bad = np.isin(t, (150, 180, 210))
    ca[bad] = 9999.0
    df = _clock(t, ca)
    segs, info = timebase.fit_segments(df)
    assert info["n_segments"] == 1 and info["reason_counts"]["clock_mismatch"] == 3
    r = timebase.apply_segments(df, segs)
    assert set(r.loc[bad, "tb_reason"]) == {"clock_mismatch"}
    assert set(r.loc[~bad, "tb_reason"]) == {"ok"}
    assert r["mt"].tolist() == list(range(300))


# ---------------------------------------------------------------- 10, 11. pipeline and CLI

def _cli(csv, out, *extra):
    files = [ROOT / "flightreplay" / n for n in ("cli.py", "__main__.py")]
    src = "".join(p.read_text(encoding="utf-8") for p in files if p.exists())
    flag = next((f for f in ("--out-dir", "--out_dir", "--out", "-o")
                 if f'"{f}"' in src or f"'{f}'" in src), None)
    mod = "flightreplay" if files[1].exists() else "flightreplay.cli"
    cmd = [sys.executable, "-m", mod, "from-glyphs", str(csv)]
    cmd += ([flag, str(out)] if flag else [str(out)]) + list(extra)
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)


@pytest.fixture(scope="module")
def f9b_run(tmp_path_factory):
    out = tmp_path_factory.mktemp("f9b")
    return _cli(F9B, out), out


@pytest.fixture(scope="module")
def f9b_csv(f9b_run):
    return pd.read_csv(next(f9b_run[1].rglob("telemetry.csv")))


def test_cli_from_glyphs_f9b_exits_0(f9b_run):
    assert f9b_run[0].returncode == 0, f9b_run[0].stderr


def test_telemetry_csv_g_status(f9b_csv):
    assert set(f9b_csv["g_status"]) <= {"read", "dropped", "absent"}


def test_telemetry_csv_track_status(f9b_csv):
    assert set(f9b_csv["track_status"]) <= {"derived", "model"}
    assert (f9b_csv.loc[f9b_csv["alt_status"] == "model", "track_status"] == "model").all()


def test_max_q_event_has_window(f9b_run):
    doc = json.loads(next(f9b_run[1].rglob("telemetry.json")).read_text(encoding="ascii"))
    e = next(e for e in doc["events"] if e["key"] == "max_q")
    a, b = e["window"]
    assert a <= e["t"] <= b


@pytest.mark.parametrize("site", ["999,-999", "nan,nan"])
def test_cli_bad_site_exits_2(tmp_path, site):
    p = _cli(F9B, tmp_path, "--site=" + site)
    assert p.returncode == 2
    assert "flightreplay: error:" in p.stderr and "Traceback" not in p.stderr


def test_cli_missing_column_exits_2(tmp_path):
    bad = tmp_path / "bad.glyphs.csv"
    pd.read_csv(F9B, nrows=500, dtype=str).drop(columns=["cx"]).to_csv(bad, index=False)
    p = _cli(bad, tmp_path / "o")
    assert p.returncode == 2
    assert "Traceback" not in p.stderr


def test_cli_wrong_family_exits_3_with_family_warning(tmp_path):
    p = _cli(F9B, tmp_path, "--family", "starship")
    text = p.stdout + p.stderr + "".join(f.read_text(encoding="ascii")
                                         for f in tmp_path.rglob("telemetry.json"))
    assert p.returncode == 3
    assert "looks like Falcon" in text


# ---------------------------------------------------------------- 12. FIX 1 (Falcon)

def _falcon_rows():
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    rows += [_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                  R1=str(5000 + 100 * (mt - 100)), R2=str(mt - 50)) for mt in range(100, 150)]
    return rows                                  # separation at 100, last stage 2 speed 9900


def _falcon(extra):
    return vehicles.build_tracks(pd.DataFrame(_falcon_rows() + extra), "falcon")


def test_stage1_max_constant():
    assert vehicles.STAGE1_MAX_KMH == 12000


def test_falcon_g_on_r1_after_separation_is_not_stage2_speed():
    tr = _falcon([_row(mt, L1="3000", L2="60.0", R1="4.0") for mt in range(150, 155)])
    s2 = tr["stage2"]
    assert not (s2["speed_kmh"] == 4.0).any()
    r = _at(s2, 152)
    assert np.isnan(r["speed_kmh"]) and r["g_overlay"] == 4.0
    assert _at(tr["stage1"], 152)["speed_kmh"] == 3000.0
    assert np.isnan(_at(tr["stage1"], 152)["g_overlay"])


def test_falcon_left_only_pair_at_26000_goes_to_stage2():
    tr = _falcon([_row(mt, L1=str(26000 + mt), L2="200", R1="0.0") for mt in range(150, 155)])
    r = _at(tr["stage2"], 152)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 26152.0, 200.0)
    assert r["g_overlay"] == 0.0
    assert tr["stage1"]["mt"].max() == 149
    assert tr["stage1"]["speed_kmh"].max() < vehicles.STAGE1_MAX_KMH


def test_falcon_left_only_pair_continuing_stage2_speed_goes_to_stage2():
    tr = _falcon([_row(150, L1="10000", L2="101"), _row(151, L1="10100", L2="102")])
    assert _at(tr["stage2"], 151)["source_slot"] == "L"
    assert _at(tr["stage2"], 151)["speed_kmh"] == 10100.0
    assert tr["stage1"]["mt"].max() == 149


def test_falcon_slow_left_only_pair_after_separation_stays_stage1():
    tr = _falcon([_row(150, L1="4000", L2="60.0")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4000.0
    assert 150 not in tr["stage2"]["mt"].tolist()
```

Notes
1. Nothing here was executed: I had no interpreter, footage data or `templates.npz`, so the tests were checked by hand against the attached sources only. Please run the suite and the mutants once.
2. The CLI source was not attached. `_cli` assumes `python -m flightreplay from-glyphs <csv> <out flag> <dir>` and takes the out flag from `cli.py` or `__main__.py` (`--out-dir`, `--out` or `-o`, else positional). Adjust this one helper if the CLI differs.
3. Test 7 differs from the brief. With steady 2 g before a 3 s dip at T+120, the current code returns MECO at 119, not 150, because `SUSTAIN_S` only checks the thrust before the drop. The test therefore uses 1.0 g with a 2 s spike before the dip; this passes now and fails with `SUSTAIN_S` = 2. Whether the plain-dip case should give 150 is your call and would need a physics.py change.
4. Test 1 puts the jump behind an 8 s gap, because with 1 s of jitter a 1 s step passes the gate up to 12 g. It asserts the gate drop count and that the four readings after the jump stay read.
5. FIX 1b is narrower than the brief: the left pair goes to stage 2 only when the same frame has no integer R1 and no R2 value. Without this, stage 1 readings just after separation (within 6 percent of stage 2) would move to stage 2 and break the existing tests.
6. FIX 1a: a post-separation G-only frame yields a stage 2 row with `g_overlay` only (`source_slot` "R"); stage 1 `g_overlay` is unchanged (before separation only).
7. Runtime risk: the suite runs the f9b pipeline twice through the CLI (exit 0 and exit 3). If that exceeds 20 s, the exit 3 run is the one to trim.
8. The mixed-template glyph test searches the real library for a pair scoring 0.55 to 0.78 and fails if none exists. The 0.79 / 0.81 threshold test does not depend on that.
9. FIX 2 adds one new constant, `UNBRACKETED_RUN_WARN = 10`; no existing constant was changed.
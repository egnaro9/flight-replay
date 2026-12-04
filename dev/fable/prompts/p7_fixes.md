You are the code writer for the open-source Python package `flightreplay` (source of the three modules you will change is below). I am the director: I ran your p6 pipeline on six real launches and verified the output against independent truth. Below are the defects I found, with evidence, and the exact behaviour I want. Return COMPLETE replacement files for `flightreplay/vehicles.py`, `flightreplay/physics.py` and `flightreplay/pipeline.py`, each as a block that starts with a line `=== FILE: flightreplay/<name>.py ===` followed by a ```python fenced block. Keep every public function name and signature that already exists (other code imports them: clean_track, fill_altitude_model, derived, ground_track, events, rho_ussa76, runs, build_tracks, detect_family, parse_number, FAMILY_TRACKS, TRACK_KINDS, process/run functions in pipeline). You may add functions and constants. ASCII only, no em or en dashes in code or comments. After the files, give at most 15 lines of notes on design choices and thresholds.

DEFECTS AND REQUIRED FIXES

1. Cleaning lets runs of junk through (physics.clean_track).
   Evidence: NROL-136 stage 1, T+121..131 s: during a camera cutaway the speed slot read 5, 17, 4, 8, 522, 32 km/h while the true speed was about 5000 km/h. Each junk value is consistent with its junk neighbours, so the both-neighbours 6 g test keeps them. Result: Max Q 313.5 kPa at T+2:01 and MECO at T+3:23 (both wrong; true MECO about T+2:2x, and this was an RTLS flight so stage 1 speed falls after about T+2:15 during boostback, which is real and must be kept).
   Evidence 2: Starship Flight 15 ship altitude 78.0 km misread as 76.0 at T+4:37 passed cleaning.
   Mutation testing (planted misreads in real tracks) shows the current cleaning catches 68.5 percent of material misreads. Misses: junk runs (89/286 caught), stuck values for 6 s (0/211), single glyph swaps 8->6, 6->8, 5->6 (about 60 percent caught), clock repeat or skip (previous or next second's value, 0/127).
   Required:
   a) Forward-gated continuity. Find a trusted anchor run (the longest run of at least 5 consecutive readings that are mutually consistent under the 6 g speed limit and the altitude rate limit, preferring the earliest such run if it is within 30 s of the first reading). Walk forward and backward from it: accept a reading only if it is consistent with the last ACCEPTED reading, with a tolerance that grows with the time gap (speed: A_MAX_G * G0 * dt plus display rounding; altitude: the existing too_steep logic generalised to the last accepted reading). Re-anchor only when at least REANCHOR_N (choose, about 8) consecutive rejected readings are mutually consistent AND none of the accepted readings in the following 10 s would be consistent with the old chain, so a genuine long-gap recovery works but a 6 to 10 s junk run is rejected. Keep the existing neighbour, range and early monotonic filters too.
   b) Leave-one-out local fit residual filter, applied after gating, separately to speed and altitude: for each accepted reading, fit a quadratic in time to the other accepted readings within +-6 s (need at least 5 of them, on both sides at least 2), and flag the reading if the residual exceeds a tolerance. Speed tolerance: max(40 km/h, 0.5 percent of value) plus 3 times the robust residual scale of that window; altitude: max(0.4 km, 0.6 percent) plus 3 times the robust scale. Do not flag across a known kink: allow a larger tolerance (x3) within 4 s of a detected sharp change in acceleration that is supported by at least 3 consecutive readings on each side (MECO, staging, engine relight, boostback). Iterate at most 3 times, removing only the worst flagged reading per window per pass, so one bad reading does not take good neighbours out.
   c) Stuck-run detector: a run of at least 3 identical consecutive readings is flagged (all but its first sample) when the readings bracketing the run imply a mean rate whose total change across the run exceeds 2 display steps and also exceeds the speed or altitude tolerance from b). Coast phases with truly constant values must not be flagged.
   d) Statuses stay: read, filled, dropped, missing. Gating/residual/stuck rejects become "dropped" and may be PCHIP-filled as before when the gap is at most MAX_GAP_S.
   e) Never let the cleaning flag more than 2 percent of readings in a track whose readings are all correct: I will measure this on six verified tracks; false drops reduce coverage.

2. Track assignment (vehicles.py and pipeline.py).
   a) Starship: before the booster's own readout appears (about T+3:10) the overlay still shows the stack on R1/R2, and after hot staging (about T+2:40) those R values are the ship. The booster track currently copies them until T+3:10, producing a false speed drop, an acceleration spike of about -28 g at T+3:10 and "Hot staging" at T+3:10. Fix: mark copied stack rows with source_slot "stack". In the pipeline, detect MECO on the stack portion (the first-stage track), then keep "stack" rows in the booster track only up to MECO + 3 s; after that the booster has NaN until its own readings. The ship keeps the stack rows (they are the ship once it is the upper part of the stack).
   b) Falcon: when stage 2 has no own readings (USSF-627 never showed stage 2), there must be no stage2 track at all. When stage 2 has own readings, the stage2 track keeps copied "stack" rows only up to MECO + 3 s, then its own readings. Stage 1 keeps the stack rows (they are stage 1 physics until MECO and stage 1 itself after).
   c) Events: MECO from the first-stage track proper acceleration as now. Starship "Hot staging": the time after MECO when the ship (stack/ship track) proper acceleration recovers above 0.6 g sustained for SUSTAIN_S, method "ship acceleration recovery after booster MECO". Falcon: report "stage_sep" only as the overlay switch time with method "overlay switch to stage 2 view (not the physical separation)", and add a new event "ses1" (second stage engine start) as the first time after MECO + 3 s that the stage 2 proper acceleration exceeds 0.6 g sustained, if stage 2 data exists. Keep the old event keys (max_q, meco, stage_sep, seco, plus anything existing) so the viewer works.
   d) SECO: currently requires SECO_QUIET_S = 15 s of quiet after cutoff, so it is missed when the webcast data ends a few seconds after SECO (Starlink 15-18 and Starlink 2023 data ends about 5 to 10 s after SECO). Relax: quiet run of at least 5 s, or quiet until end of data if at least 3 s; keep the rule that SECO is the last sustained drop from high to low acceleration after SECO_AFTER_S.
   e) Max Q: compute only where both speed and altitude have status read or filled (not model, not dropped, not missing) and q is finite; report the method string accordingly.

3. Altitude model fill (physics.fill_altitude_model).
   Evidence: Starship Flight 14 ship altitude is missing for 295 s after the booster flight ends (the overlay has no ship altitude in layout b). The linear-gamma bridge overshoots to about 180 km and then descends to the 155 km anchor at T+6:50, which is not what the flight did.
   Required: when a gamma estimate gamma_b after the gap exists (linear fit of altitude over the first GAMMA_WIN_S seconds after the gap, the mirror of _gamma_before), use a quadratic gamma(t) that matches gamma_a at the start, gamma_b at the end AND the altitude integral (solve the one free curvature parameter with brentq; if no root, fall back to the current linear-gamma solve). Keep alt_status "model" for filled samples and record kind "bridge_quadratic" or "bridge_linear", gamma_a_deg, gamma_b_deg, gamma_mid_deg, speed_interp_s in fills. Add the stated assumption text in the docstring: "Model fill: dh/dt = v sin(gamma), v = overlay speed (Earth-relative, km/h), gamma a smooth quadratic in time matched to the measured flight path angle before and after the gap and to the altitude readings at both ends. Not a measurement."
   Also: Starship Flight 15 gap T+348..366 s was skipped because speed was missing for part of it; if the speed holes in a gap are each at most MAX_SPEED_HOLE_S and total at most 40 percent, bridge speed linearly for integration only and count speed_interp_s.

4. Keep everything else working: telemetry.csv / telemetry.json schema (add columns, never remove), chart, debug.json. Add a field "assumptions" entries for any new assumption.

DATA FACTS (verified): mission time mt in integer seconds from liftoff; overlay speed is Earth-relative km/h (reads 0 at liftoff); overlay G-FORCE is proper acceleration (median abs difference 0.07 g to dv/dt + g sin(gamma)); Starship MECO about T+2:20, hot staging about T+2:25 to 2:40; Falcon MECO about T+2:28 to 2:30; Falcon SECO about T+8:40 to 8:50.

CURRENT SOURCE FOLLOWS.

=== FILE: flightreplay/vehicles.py ===
```python
"""Vehicle family detection and per-vehicle raw tracks from overlay slot readings.

Input is the readings frame from readings.assemble() after timebase.add_mission_time().
Each track has columns mt, speed_kmh, alt_km, g_overlay, source_slot and carries
df.attrs["stage_sep"] (mission second of separation, or None).
"""
import re

import numpy as np
import pandas as pd

FAMILY_TRACKS = {"falcon": ("stage1", "stage2"), "starship": ("booster", "ship")}
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
CONFIRM_WINDOW_S = 5     # separation condition must recur within this many seconds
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


def _falcon(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    sep = _first_confirmed(mt, r1_int & r2_pres & ~cin)
    after = (mt >= sep) if sep is not None else np.zeros(len(d), bool)
    nan = np.full(len(d), np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10, only before separation
    g = np.where(stack & ~after & ~r1_int & np.isfinite(r1) & (r1 < 10), r1, nan)
    s1 = _frame(mt, np.where(stack, l1, nan), np.where(stack, l2, nan), g,
                np.full(len(d), "L", object), sep)
    c2, r2m = cin & after, stack & after
    v2 = np.where(c2, l1, np.where(r2m, r1, np.where(stack, l1, nan)))
    h2 = np.where(c2, r1, np.where(r2m, r2, np.where(stack, l2, nan)))
    slot2 = np.where(c2, "cinema", np.where(r2m, "R", "L")).astype(object)
    return {"stage1": s1, "stage2": _frame(mt, v2, h2, g, slot2, sep)}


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
                bs[i] = ss[i] = "R"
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
    """Dict of raw tracks: Falcon -> stage1, stage2; Starship -> booster, ship.

    Before separation both tracks hold the same stack readings. Only mt >= 0 is
    used; duplicate mt keep the first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)

```

=== FILE: flightreplay/physics.py ===
```python
"""Physics: track cleaning, altitude model fill, derived quantities, ground track, events.

All tracks are on a 1 s mission-time grid (column mt). Speeds are km/h as shown on
the overlay (taken as Earth-relative), altitudes km.
"""
import warnings

import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
from scipy.signal import savgol_filter

from .vehicles import FAMILY_TRACKS

G0 = 9.80665
R_SPHERE = 6371.0
A_MAX_G, V_MAX_KMH, H_MAX_KM = 6.0, 32000.0, 450.0
MAX_GAP_S, SG_WIN, SG_POLY = 5, 7, 2
ALT_RATE_WIN = 21        # Savitzky-Golay window (s) for the altitude rate
GAMMA_SMOOTH_S = 9       # centred rolling mean on gamma
GAMMA_WIN_S = 10         # window before an altitude gap used to estimate gamma_a
EXTRAP_MAX_S = 30        # cap for constant-gamma extrapolation without right anchor
V_MIN_KMS = 0.05         # below this speed gamma is undefined (vertical near liftoff)
MAX_SPEED_HOLE_S, MAX_SPEED_HOLE_FRAC = 30, 0.2
MECO_HI, MECO_LO, MECO_WITHIN_S, MECO_FALLBACK_LIMIT_S = 1.2, 0.6, 5, 400
SECO_AFTER_S, SECO_HI, SECO_LO, SECO_QUIET_S, SECO_LAG_S = 300, 0.6, 0.25, 15, 10
SUSTAIN_S = 5
TRACK_KINDS = ("stage1", "stage2", "booster", "ship")

# US Standard Atmosphere 1976, geopotential layers up to 86 km geometric
R_USSA, GMR, R_AIR = 6356.766, 34.163195, 287.053
_HB = np.array([0.0, 11.0, 20.0, 32.0, 47.0, 51.0, 71.0, 84.852])
_LR = np.array([-6.5, 0.0, 1.0, 2.8, 0.0, -2.8, -2.0])


def _layer_bases():
    T, P = [288.15], [101325.0]
    for i in range(7):
        dh, L = _HB[i + 1] - _HB[i], _LR[i]
        Tn = T[i] + L * dh
        P.append(P[i] * (np.exp(-GMR * dh / T[i]) if L == 0 else (T[i] / Tn) ** (GMR / L)))
        T.append(Tn)
    return np.array(T), np.array(P)


_TB, _PB = _layer_bases()


def rho_ussa76(alt_km):
    """Air density in kg/m^3 at geometric altitude (km); 0 above 86 km."""
    z = np.clip(np.asarray(alt_km, float), 0.0, None)
    h = R_USSA * z / (R_USSA + z)
    i = np.clip(np.searchsorted(_HB, h, side="right") - 1, 0, 6)
    dh, L = h - _HB[i], _LR[i]
    T = _TB[i] + L * dh
    with np.errstate(all="ignore"):
        p = np.where(L == 0, _PB[i] * np.exp(-GMR * dh / _TB[i]),
                     _PB[i] * (T / _TB[i]) ** (-GMR / np.where(L == 0, 1.0, L)))
        rho = p / (R_AIR * T)
    return np.where(np.isnan(z), np.nan, np.where(z > 86.0, 0.0, rho))


def runs(mask):
    """List of (i, j) half-open index ranges of contiguous True runs."""
    edges = np.flatnonzero(np.diff(np.r_[False, np.asarray(mask, bool), False]))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _neighbour_outliers(ok, viol):
    """Drop samples that violate viol(a, b) against BOTH nearest valid neighbours,
    iterating until stable. An end sample is dropped only if its sole neighbour
    is itself consistent with the next valid sample."""
    ok = ok.copy()
    while True:
        idx = np.flatnonzero(ok)
        if len(idx) < 3:
            return ok
        bad = np.array([viol(a, b) for a, b in zip(idx[:-1], idx[1:])], bool)
        flag = np.zeros(len(idx), bool)
        flag[1:-1] = bad[:-1] & bad[1:]
        flag[0] = bad[0] and not bad[1]
        flag[-1] = bad[-1] and not bad[-2]
        if not flag.any():
            return ok
        ok[idx[flag]] = False


def _mono_keep(y, rel, abs_tol):
    """Keep-mask of the longest non-decreasing chain (within tolerance), so a
    single high misread is removed instead of the good samples after it."""
    n = len(y)
    if n < 2:
        return np.ones(n, bool)
    best, prev = np.ones(n, int), np.full(n, -1)
    for i in range(1, n):
        cand = np.flatnonzero(y[i] >= y[:i] * (1.0 - rel) - abs_tol)
        if len(cand):
            j = cand[np.argmax(best[cand])]
            best[i], prev[i] = best[j] + 1, j
    keep = np.zeros(n, bool)
    i = n - 1 - int(np.argmax(best[::-1]))
    while i >= 0:
        keep[i] = True
        i = prev[i]
    return keep


def _fill(c, y, ok):
    """PCHIP-fill interior runs of at most MAX_GAP_S invalid samples."""
    out = np.where(ok, y, np.nan)
    status = np.where(ok, "read", np.where(np.isfinite(y), "dropped", "missing")).astype(object)
    idx = np.flatnonzero(ok)
    if len(idx) >= 2:
        f = PchipInterpolator(c[idx], y[idx])
        for a, b in zip(idx[:-1], idx[1:]):
            if 1 < b - a <= MAX_GAP_S + 1:
                out[a + 1:b] = f(c[a + 1:b])
                status[a + 1:b] = "filled"
    return out, status


def _sg_rate(y, win, shrink=False):
    """Savitzky-Golay first derivative (per second) over each contiguous finite run.
    Runs shorter than win use np.gradient, or a shrunken odd window if shrink."""
    d = np.full(len(y), np.nan)
    for i, j in runs(np.isfinite(y)):
        n = j - i
        w = win if n >= win else ((n if n % 2 else n - 1) if shrink else 0)
        if w >= 5:
            d[i:j] = savgol_filter(y[i:j], w, SG_POLY, deriv=1, delta=1.0)
        elif n >= 2:
            d[i:j] = np.gradient(y[i:j])
    return d


def _alt_step(a, b):
    """Display resolution (km) shared by two altitude readings."""
    for s in (1.0, 0.1):
        if all(abs(x / s - round(x / s)) < 1e-6 for x in (a, b)):
            return s
    return 0.0


def clean_track(df, track_kind):
    """Clean one raw track (columns mt, speed_kmh, alt_km, g_overlay, source_slot).

    Speed: range, 6 g against both neighbours, early-ascent monotonicity.
    Altitude: range, vertical rate against speed, early monotonicity.
    Gaps up to MAX_GAP_S are PCHIP-filled. Status values: read, filled, dropped, missing.
    """
    if track_kind not in TRACK_KINDS:
        raise ValueError(f"track_kind must be one of {TRACK_KINDS}")
    d = df.dropna(subset=["mt"]).copy()
    if d.empty:
        raise ValueError(f"track '{track_kind}' has no rows")
    d["mt"] = d["mt"].round().astype(int)
    d = d.drop_duplicates("mt", keep="first").set_index("mt").sort_index()
    d = d.reindex(np.arange(d.index.min(), d.index.max() + 1))
    c = d.index.to_numpy(float)
    rv = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    rh = pd.to_numeric(d["alt_km"], errors="coerce").to_numpy(float)
    n, early = len(d), c[0] <= 30          # early-ascent filters need the liftoff phase
    t_asc = max(c[0], 0.0)

    ms = rv / 3.6
    ok = np.isfinite(rv) & (rv >= 0) & (rv <= V_MAX_KMH)
    ok = _neighbour_outliers(ok, lambda a, b: abs(ms[b] - ms[a]) / (c[b] - c[a]) > A_MAX_G * G0)
    if early:
        w = np.flatnonzero(ok & (c <= t_asc + 120))
        ok[w[~_mono_keep(rv[w], 0.015, 0.0)]] = False
    v, vs = _fill(c, rv, ok)
    vk = v / 3600.0

    def too_steep(a, b):
        span = vk[a:b + 1]
        if np.isnan(span).any():
            return False
        lim = 1.05 * span.max() * (c[b] - c[a]) + 0.2 + _alt_step(rh[a], rh[b])
        return abs(rh[b] - rh[a]) > lim

    ok = np.isfinite(rh) & (rh >= 0) & (rh <= H_MAX_KM)
    ok = _neighbour_outliers(ok, too_steep)
    if early:
        w = np.flatnonzero(ok & (c <= t_asc + 90))
        ok[w[~_mono_keep(rh[w], 0.0, 0.15)]] = False
    h, hs = _fill(c, rh, ok)

    g = np.full(n, np.nan)
    if track_kind in ("stage1", "stage2") and "g_overlay" in d:
        g = pd.to_numeric(d["g_overlay"], errors="coerce").to_numpy(float)
        g = np.where((g >= 0) & (g < 10), g, np.nan)
    slot = d["source_slot"].to_numpy(object) if "source_slot" in d else np.full(n, None, object)
    out = pd.DataFrame({"mt": d.index.to_numpy(int), "speed_kmh_raw": rv, "alt_km_raw": rh,
                        "speed_kmh": v, "alt_km": h, "speed_status": vs, "alt_status": hs,
                        "g_overlay": g, "source_slot": slot})
    out.attrs = dict(df.attrs)
    return out


def _gamma_before(c, h, v, a):
    """Flight path angle (rad) from a linear fit of altitude over the GAMMA_WIN_S
    seconds ending at index a: sin gamma = (dh/dt) / v. NaN if not estimable."""
    idx = np.arange(max(a - GAMMA_WIN_S, 0), a + 1)
    idx = idx[np.isfinite(h[idx]) & np.isfinite(v[idx])]
    if len(idx) < 3:
        return np.nan
    vm = v[idx].mean() / 3600.0
    if vm < 0.01:
        return np.nan
    slope = np.polyfit(c[idx] - c[a], h[idx], 1)[0]
    return float(np.arcsin(np.clip(slope / vm, -1.0, 1.0)))


def _speed_through(seg):
    """Speed (km/s) over a gap for integration. Short interior holes are linearly
    interpolated. Returns (array, n_interpolated) or (None, 0) if not usable."""
    fin = np.isfinite(seg)
    if fin.all():
        return seg / 3600.0, 0
    holes = runs(~fin)
    if (not fin[0] or not fin[-1] or (~fin).sum() > MAX_SPEED_HOLE_FRAC * len(seg)
            or max(j - i for i, j in holes) > MAX_SPEED_HOLE_S):
        return None, 0
    x = np.arange(len(seg), dtype=float)
    return np.interp(x, x[fin], seg[fin]) / 3600.0, int((~fin).sum())


def _climb(vk, gam):
    """Cumulative altitude change (km) of dh/dt = v sin(gamma) on a 1 s grid."""
    rate = vk * np.sin(gam)
    return np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]


def _root(f):
    for lo, hi in ((-30.0, 60.0), (-89.0, 89.0)):
        if f(lo) * f(hi) <= 0:
            return float(brentq(f, lo, hi))
    return None


def fill_altitude_model(df):
    """Fill altitude gaps longer than MAX_GAP_S by integrating dh/dt = v sin(gamma).

    Bridged gaps: gamma linear in time from gamma_a (before the gap) to gamma_b,
    solved so the integral reaches the right anchor. Trailing gaps: constant
    gamma_a for at most EXTRAP_MAX_S. Filled samples get alt_status "model".
    Returns (df, fills) with fills = [{t_a, t_b, gamma_a_deg, gamma_b_deg, kind,
    speed_interp_s}]. Gaps that cannot be filled raise a warning and stay NaN."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    c = out["mt"].to_numpy(float)
    h = out["alt_km"].to_numpy(float).copy()
    v = out["speed_kmh"].to_numpy(float)
    status = out["alt_status"].to_numpy(object).copy()
    n, fills = len(out), []
    for i, j in runs(~np.isfinite(h)):
        a, b = i - 1, j
        if a < 0:
            continue
        ga = _gamma_before(c, h, v, a)
        if b >= n:                                   # no right anchor: extrapolate
            seg = v[a:min(n, a + EXTRAP_MAX_S + 1)]
            m = len(seg) if np.isfinite(seg).all() else int(np.argmin(np.isfinite(seg)))
            if not np.isfinite(ga) or m < 2:
                continue
            h[a + 1:a + m] = h[a] + _climb(seg[:m] / 3600.0, np.full(m, ga))[1:]
            status[a + 1:a + m] = "model"
            fills.append({"t_a": int(c[a]), "t_b": int(c[a + m - 1]), "kind": "extrapolation",
                          "gamma_a_deg": round(float(np.degrees(ga)), 3),
                          "gamma_b_deg": round(float(np.degrees(ga)), 3), "speed_interp_s": 0})
            continue
        if j - i <= MAX_GAP_S:
            continue
        vk, n_interp = _speed_through(v[a:b + 1])
        if vk is None:
            warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: speed missing")
            continue
        tau = (c[a:b + 1] - c[a]) / (c[b] - c[a])
        target = h[b] - h[a]
        if np.isfinite(ga):
            def profile(gb_deg):
                return ga + (np.radians(gb_deg) - ga) * tau
        else:                                        # no gamma_a estimate: constant gamma
            def profile(gb_deg):
                return np.full(len(tau), np.radians(gb_deg))
        gb = _root(lambda x: float(_climb(vk, profile(x))[-1] - target))
        if gb is None:
            warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: no gamma_b root")
            continue
        h[a + 1:b] = h[a] + _climb(vk, profile(gb))[1:-1]
        status[a + 1:b] = "model"
        fills.append({"t_a": int(c[a]), "t_b": int(c[b]), "kind": "bridge",
                      "gamma_a_deg": round(float(np.degrees(ga)) if np.isfinite(ga) else gb, 3),
                      "gamma_b_deg": round(gb, 3), "speed_interp_s": n_interp})
    out["alt_km"], out["alt_status"] = h, status
    return out, fills


def derived(df):
    """Add accel_g, gamma_deg, proper_g, q_kpa, downrange_km to a cleaned track.

    accel_g is the along-track kinematic acceleration dv/dt. proper_g adds the
    gravity component along the velocity vector: accel_g + (g_local/g0) sin(gamma),
    which is what an accelerometer aligned with the velocity would read."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    mt = out["mt"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    h = out["alt_km"].to_numpy(float)
    vk = v / 3600.0
    acc = _sg_rate(v / 3.6, SG_WIN) / G0
    hd = _sg_rate(h, ALT_RATE_WIN, shrink=True)                      # km/s
    with np.errstate(all="ignore"):
        sin_g = np.where(vk >= V_MIN_KMS, hd / vk, np.nan)
    gam = np.degrees(np.arcsin(np.clip(sin_g, -1.0, 1.0)))
    gam[(vk < V_MIN_KMS) & (mt <= 60)] = 90.0                        # vertical off the pad
    sm = pd.Series(gam).rolling(GAMMA_SMOOTH_S, center=True, min_periods=1).mean().to_numpy()
    gam = np.clip(np.where(np.isfinite(gam), sm, np.nan), -90.0, 90.0)
    g_rel = (R_SPHERE / (R_SPHERE + h)) ** 2
    out["accel_g"] = acc
    out["gamma_deg"] = gam
    out["proper_g"] = acc + g_rel * np.sin(np.radians(gam))
    out["q_kpa"] = 0.5 * rho_ussa76(h) * (v / 3.6) ** 2 / 1000.0
    # downrange: horizontal speed projected to the surface, integrated in time
    fin = np.isfinite(h)
    hf = np.interp(mt, mt[fin], h[fin]) if fin.any() else np.zeros(len(h))
    hd0 = np.where(np.isfinite(hd), hd, 0.0)
    vh = np.sqrt(np.maximum(vk ** 2 - hd0 ** 2, 0.0)) * R_SPHERE / (R_SPHERE + hf)
    dr, fv = np.full(len(v), np.nan), np.isfinite(vh)
    if fv.sum() >= 2:
        i0, i1 = np.flatnonzero(fv)[[0, -1]]
        vhi = np.interp(mt[i0:i1 + 1], mt[fv], vh[fv])
        dr[i0:i1 + 1] = np.r_[0.0, np.cumsum(0.5 * (vhi[1:] + vhi[:-1]))]
    out["downrange_km"] = dr
    return out


def ground_track(downrange_km, lat0, lon0, azimuth_deg):
    """Great-circle destination on a sphere (R = 6371 km) for each downrange
    distance along a fixed initial azimuth. Returns (lat, lon) arrays in degrees."""
    d = np.asarray(downrange_km, float) / R_SPHERE
    p1, l1, th = np.radians(lat0), np.radians(lon0), np.radians(azimuth_deg)
    sin_p2 = np.clip(np.sin(p1) * np.cos(d) + np.cos(p1) * np.sin(d) * np.cos(th), -1.0, 1.0)
    l2 = l1 + np.arctan2(np.sin(th) * np.sin(d) * np.cos(p1), np.cos(d) - np.sin(p1) * sin_p2)
    return np.degrees(np.arcsin(sin_p2)), (np.degrees(l2) + 180.0) % 360.0 - 180.0


def _col(d, name):
    if name not in d:
        return np.full(len(d), np.nan)
    return pd.to_numeric(d[name], errors="coerce").to_numpy(float)


def _at(d, name, t):
    y = _col(d, name)[d["mt"].to_numpy() == t]
    return float(y[0]) if len(y) and np.isfinite(y[0]) else None


def _event(key, label, t, value, vehicle, method, nd=2):
    val = None if value is None or not np.isfinite(value) else round(float(value), nd)
    return {"key": key, "label": label, "t": int(t), "value": val, "vehicle": vehicle,
            "method": method}


def _sustained(pg, i, level):
    w = pg[max(i - SUSTAIN_S, 0):i + 1]
    return bool(np.isfinite(w).any() and np.nanmedian(w) > level)


def _find_meco(mt, pg, limit):
    for i in np.flatnonzero((mt <= limit) & (pg > MECO_HI))[::-1]:
        if np.any(pg[i + 1:i + 1 + MECO_WITHIN_S] < MECO_LO) and _sustained(pg, i, MECO_HI):
            return int(i)
    return None


def _find_seco(mt, pg):
    for i in np.flatnonzero((mt > SECO_AFTER_S) & (pg > SECO_HI))[::-1]:
        if not _sustained(pg, i, SECO_HI):
            continue
        for j in range(i + 1, i + 1 + SECO_LAG_S):
            w = pg[j:j + SECO_QUIET_S]
            if (len(w) == SECO_QUIET_S and w[0] < SECO_LO and not np.any(w >= SECO_LO)
                    and np.isfinite(w).sum() >= 10):
                return int(i)
    return None


def events(tracks, family):
    """Flight events from derived tracks: list of {key, label, t, value, vehicle, method}.

    value: max_q in kPa; meco, stage_sep, seco, peak_speed in km/h; apogee in km.
    Only events actually found are returned, sorted by t."""
    first, second = FAMILY_TRACKS[family]
    lead = first if first in tracks else next(iter(tracks), None)
    if lead is None:
        return []
    sep = next((d.attrs.get("stage_sep") for d in tracks.values()
                if d.attrs.get("stage_sep") is not None), None)
    ev = [_event("liftoff", "Liftoff", 0, None, lead, "mission clock zero from timebase fit")]
    d = tracks[lead]
    mt, q = _col(d, "mt"), _col(d, "q_kpa")
    m = (mt >= 0) & (mt <= 150) & np.isfinite(q)
    if m.any():
        i = np.flatnonzero(m)[np.argmax(q[m])]
        ev.append(_event("max_q", "Max Q", mt[i], q[i], lead,
                         "peak q_kpa in T+0..150 s (USSA76, no wind); value kPa"))
    if first in tracks:
        d = tracks[first]
        mt, pg = _col(d, "mt"), _col(d, "proper_g")
        i = _find_meco(mt, pg, sep + 10 if sep is not None else MECO_FALLBACK_LIMIT_S)
        if i is not None:
            ev.append(_event("meco", "MECO", mt[i], _col(d, "speed_kmh")[i], first,
                             "last proper_g > 1.2 followed within 5 s by < 0.6; value km/h", 1))
    if sep is not None:
        ev.append(_event("stage_sep", "Hot staging" if family == "starship" else "Stage separation",
                         sep, _at(tracks[lead], "speed_kmh", sep), second if second in tracks else lead,
                         "first overlay readings of the second vehicle; value km/h", 1))
    if second in tracks:
        d = tracks[second]
        mt, pg = _col(d, "mt"), _col(d, "proper_g")
        i = _find_seco(mt, pg)
        if i is not None:
            ev.append(_event("seco", "SECO", mt[i], _col(d, "speed_kmh")[i], second,
                             "last proper_g > 0.6 after T+300 s followed by 15 s < 0.25; value km/h", 1))
    for name, d in tracks.items():
        mt, v, h = _col(d, "mt"), _col(d, "speed_kmh"), _col(d, "alt_km")
        if np.isfinite(v).any():
            i = int(np.nanargmax(v))
            ev.append(_event("peak_speed", f"Peak speed ({name})", mt[i], v[i], name,
                             "maximum cleaned speed; value km/h", 1))
        fin = np.flatnonzero(np.isfinite(h))
        if len(fin) > 12:
            hmax = np.nanmax(h)
            i = int(np.median(np.flatnonzero(h == hmax)))
            if fin[0] + 5 < i < fin[-1] - 5 and h[fin[-1]] <= hmax - 1.0:
                st = d["alt_status"].to_numpy()[i] if "alt_status" in d else "read"
                ev.append(_event("apogee", f"Apogee ({name})", mt[i], hmax, name,
                                 f"altitude maximum inside data (alt_status {st}); value km"))
    return sorted(ev, key=lambda e: e["t"])

```

=== FILE: flightreplay/pipeline.py ===
```python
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
from .physics import clean_track, derived, events, fill_altitude_model, ground_track
from .readings import assemble
from .timebase import add_mission_time, fit_offset
from .vehicles import build_tracks, detect_family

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
    "Altitude gaps longer than 5 s are modelled by integrating dh/dt = v*sin(gamma) with gamma "
    "linear in time between the gap edges (alt_status 'model'); trailing gaps hold gamma for at "
    "most 30 s.",
    "Downrange integrates horizontal speed sqrt(v^2 - (dh/dt)^2) projected to the surface, "
    "spherical Earth R = 6371 km.",
    "Ground track is a great circle from the launch site along a fixed initial azimuth (no "
    "steering, no Earth rotation correction); approximate only.",
    "Gaps up to 5 s in speed or altitude are PCHIP-interpolated (status 'filled').",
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


def run(video=None, strips_dir=None, *, out_dir, t0=None, t1=None, family="auto", name=None,
        title=None, site=None, azimuth=None, keep_strips=False):
    """Run the full pipeline and return the telemetry.json dict.

    Give exactly one of video or strips_dir. t0/t1 are video seconds (whole video
    if None; with strips_dir they filter strips by time). Writes telemetry.csv,
    telemetry.json and chart.png, plus readings.csv and debug.json, into out_dir."""
    if (video is None) == (strips_dir is None):
        raise ValueError("give exactly one of video or strips_dir")
    if family not in ("auto", "falcon", "starship"):
        raise ValueError("family must be 'auto', 'falcon' or 'starship'")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    site_d = resolve_site(site)
    az = float(azimuth) if azimuth is not None else None
    name = name or (Path(video).stem if video is not None else Path(strips_dir).name)
    title = title or name
    tmp = None
    try:
        if video is not None:
            tmp = Path(tempfile.mkdtemp(prefix="strips_", dir=out))
            make_strips(video, tmp, t0, t1)
            bar_dir = tmp
        else:
            bar_dir = Path(strips_dir)
        n_strips = len(list(bar_dir.glob("*.png")))
        groups = read_strips(str(bar_dir))
    finally:
        if tmp is not None and not keep_strips:
            shutil.rmtree(tmp, ignore_errors=True)
    if groups is None or len(groups) == 0:
        raise RuntimeError(f"no glyph groups read from {n_strips} strips")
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

    vehicles, fills, sep = {}, [], None
    for vname, tr in raw.items():
        sep = tr.attrs.get("stage_sep", sep)
        if tr.empty:
            warnings.warn(f"track '{vname}' has no readings; skipped")
            continue
        d, fl = fill_altitude_model(clean_track(tr, vname))
        d = derived(d)
        if site_d is not None and az is not None:
            d["lat"], d["lon"] = ground_track(d["downrange_km"].to_numpy(float),
                                              site_d["lat"], site_d["lon"], az)
        else:
            d["lat"], d["lon"] = np.nan, np.nan
        fills += [{"vehicle": vname, **f} for f in fl]
        vehicles[vname] = d
    if not vehicles:
        raise RuntimeError("no vehicle track could be built from the readings")
    ev = events(vehicles, fam)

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
    debug = {"timebase": tb, "family": fam, "family_requested": family, "stage_sep_s": sep,
             "n_strips": int(n_strips), "n_strips_with_groups": int(len(readings)),
             "n_flight_strips_used": int(len(flight)), "n_clock_mismatch": n_mismatch,
             "clock_mismatch_dropped": DROP_CLOCK_MISMATCH,
             "raw_track_rows": {v: int(len(t)) for v, t in raw.items()}}
    with open(out / "debug.json", "w", encoding="ascii") as f:
        json.dump(debug, f, indent=2)
    return doc

```

=== FILE: flightreplay/readings.py ===
```python
"""Assemble per-strip gauge readings from glyph groups (director glue code, Grok Bot).

Slots: L1, L2 (left gauge pair), R1, R2 (right gauge pair), by position as a fraction of strip width.
'cinema' is True for the centred end-of-webcast layout (one number left of centre, one right)."""
import re
import numpy as np
import pandas as pd

BINS = {"L1": (0.04, 0.115), "L2": (0.12, 0.205), "R1": (0.78, 0.875), "R2": (0.88, 0.96)}


def _clock_abs(x):
    if not isinstance(x, str) or not re.fullmatch(r"\d{6}", x):
        return np.nan
    return int(x[:2]) * 3600 + int(x[2:4]) * 60 + int(x[4:])


def assemble(groups):
    """groups: DataFrame (or CSV path) from glyphs.read_strips. One row per strip time t."""
    d = pd.read_csv(groups, dtype={"text": str}) if isinstance(groups, str) else groups.copy()
    d["text"] = d["text"].map(lambda s: s if isinstance(s, str) and s != "None" else None)
    d["value"] = pd.to_numeric(d["value"], errors="coerce")
    rows = []
    for t, g in d.groupby("t"):
        r = {"t": int(t), "clock_txt": None, "clock_signed": np.nan, "cinema": False}
        c = g[g.kind == "clock"]
        if len(c):
            r["clock_txt"] = c.iloc[0].text
            r["clock_signed"] = c.iloc[0].value
        gg = g[(g.kind == "gauge") & (g.cy > 0.5) & (g.cy < 0.75)].sort_values("cx")
        for f in BINS:
            r[f] = None; r[f + "_present"] = False; r[f + "_score"] = np.nan
        used = set()
        for f, (lo, hi) in BINS.items():
            sel = gg[(gg.cx >= lo) & (gg.cx < hi)]
            if len(sel):
                sel = sel.assign(_ok=sel.text.notna().astype(int)).sort_values(["_ok", "n_glyphs"], ascending=False)
                row = sel.iloc[0]; used.add(sel.index[0])
                r[f] = row.text
                r[f + "_present"] = True; r[f + "_score"] = row.min_score
        left_over = gg[~gg.index.isin(used) & gg.text.notna()]
        if not any(r[f + "_present"] for f in BINS) and len(left_over):
            lo_ = left_over[left_over.cx < 0.5]; ro_ = left_over[left_over.cx >= 0.5]
            if len(lo_) and len(ro_):
                r["cinema"] = True
            if len(lo_): r["L1"] = lo_.iloc[0].text; r["L1_present"] = True; r["L1_score"] = lo_.iloc[0].min_score
            if len(ro_): r["R1"] = ro_.iloc[0].text; r["R1_present"] = True; r["R1_score"] = ro_.iloc[0].min_score
        rows.append(r)
    r = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)
    r["clock_abs"] = r.clock_txt.map(_clock_abs)
    return r

```

=== FILE: flightreplay/timebase.py ===
```python
"""Time base: map video seconds to mission seconds using the on-screen mission clock.

Mission time = video_t - offset. The clock sign glyph is rarely read, so the fit
uses the unsigned clock (clock_abs) and a mode search that is robust to misreads,
countdown strips and holds.
"""
import numpy as np
import pandas as pd

TOL_S = 1.5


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

```

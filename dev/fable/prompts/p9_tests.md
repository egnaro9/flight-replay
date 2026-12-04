You are the code writer for the open-source Python package `flightreplay` (turns SpaceX webcast overlays into telemetry). I am the director; I run everything you write. Write a pytest test suite for the package. Full sources of the modules under test follow. Return files as blocks starting with a line `=== FILE: tests/<name>.py ===` followed by one ```python fenced block, plus `tests/conftest.py` if useful. After the files, at most 10 lines of notes. ASCII only, no em or en dashes anywhere.

RULES
- Tests must be deterministic, offline, fast (whole suite under 60 s on 8 cores), and must not need any webcast footage or images from footage. Use synthetic data built in the tests.
- Every test must be able to fail: assert specific values with tight but justified tolerances; never assert only "no exception" except in a dedicated smoke test that also checks outputs. No `assert True`, no skipped tests, no try/except that swallows failures.
- Use only pytest, numpy, pandas, scipy, opencv-python (cv2), matplotlib (Agg). No network.
- Tests for these areas (about 45 to 70 tests total, parametrize where natural):
  1. physics.rho_ussa76 against USSA76 table values (0 km 1.2250, 11 km 0.36392, 20 km 0.088910, 32 km 0.013225, 50 km 0.0010269, 80 km 1.846e-5 kg/m^3; rel tol 0.5 percent), 0 above 86 km, NaN in -> NaN out.
  2. physics.runs.
  3. physics.clean_track on a synthetic realistic ascent (speed v(t) and altitude h(t) of a 2-stage-like profile at 1 s, rounded like the overlay: speed integer km/h, altitude 0.1 km below 100 km and integer km above): (a) a clean track has zero dropped readings and every read value unchanged; (b) planted single misreads are flagged (digit swap 8->6 in altitude near 78 km, dropped last digit in speed, decimal shift, extra digit); (c) a 6 s junk run of small values in the middle of a 5000 km/h ascent is fully dropped; (d) a 6 s stuck speed during powered ascent is dropped except its first sample; (e) a genuine constant-speed coast of 20 s is NOT dropped; (f) gaps up to 5 s are filled with status filled and values within 1 percent of truth; (g) status vocabulary.
  4. physics.fill_altitude_model: synthetic climb with a 60 s altitude gap and full speed: the modelled altitude stays within 3 km of truth and has status "model"; fills record kind and gamma values; a gap with no speed is left NaN with a warning (pytest.warns).
  5. physics.derived: proper_g of a vehicle in vertical climb at constant speed is about 1 g; accel_g of a constant 2 g speed ramp is 2 within 0.05; q_kpa matches 0.5 rho v^2; downrange of horizontal flight at constant speed equals speed * time scaled by R/(R+h).
  6. physics.ground_track: zero distance returns the site; 1 degree of arc (111.19 km) due north increases latitude by 1 degree; due east from the equator increases longitude by distance/R in degrees.
  7. physics.events on synthetic tracks: MECO found at the planted cutoff within 2 s; SECO found when data ends 4 s after cutoff; Max Q within 2 s of the true peak of the synthetic q.
  8. physics.apply_boostback: a synthetic first stage that decelerates through a minimum speed during a burn between MECO+10 and MECO+60 returns towards the start (final downrange smaller than the maximum, and attrs["boostback"] set); a track without such a burn is unchanged.
  9. vehicles: detect_family and build_tracks on synthetic readings frames for the Falcon layout (L1/L2 stage 1, then R1 integer + R2 for stage 2, plus centred "cinema" rows) and the Starship layout (R1/R2 stack, then L = booster + R1 = ship speed, then L only = ship), checking source_slot "stack" marking and values.
  10. timebase: fit_offset recovers a known offset from synthetic clock readings with a few wrong clock reads and replays; add_mission_time.
  11. readings.assemble on a synthetic glyph-group frame: slots L1, L2, R1, R2 by position, clock parsing, cinema flag.
  12. glyphs: load the packaged templates (glyphs.DEFAULT_LIB): every template vector classifies as its own label with score about 1; a template plus small noise still classifies correctly; a random vector returns "?". Render a synthetic overlay strip image from the templates (reshape each 480-vector to 24x20, rescale to 0..255, upscale) placed where segment() expects gauge numbers and the clock (read segment() to choose positions; if that is not feasible for the gauge layout, at least test normalise() round trip and read_group()), then check read results.
  13. pipeline: run(glyphs_csv=...) end to end on a synthetic glyphs.csv you construct (a Falcon-like flight from T-10 to T+200 with clock groups and gauge groups), checking telemetry.csv/json are written, schema "flightreplay/1", JSON has no NaN, events contain liftoff and max_q.
  14. Golden regression on real derived data that IS in the repo (no footage): data/glyphs/<n>.glyphs.csv are the glyph readings of real webcasts, and data/golden/<n>.events.json hold the reviewed events (key, t, value, vehicle) plus clock_offset_s. For n in f9b, ss15, nrol run the pipeline from the glyphs CSV with the parameters in data/launches.json (keys title, site, azimuth) into tmp_path and assert identical event keys and times, values within 0.1 percent, and the same clock offset. Paths relative to the repo root (tests/..).
  15. cli: main(["bundle", ...]) writes index.json and copies files; main(["from-glyphs", csv, "-o", dir, ...]) returns 0.
  16. Repository hygiene: no file tracked under viewer/, data/, flightreplay/, tests/, README.md contains an em dash (U+2014) or en dash (U+2013); no video or image files from footage under data/ (no .mp4 .mkv .webm .png .jpg files); every viewer/data/*.json has schema "flightreplay/1" and parses with allow_nan=False semantics (no NaN/Infinity tokens).

SOURCES FOLLOW.

=== SOURCE: flightreplay/physics.py ===
```python
"""Physics: track cleaning, altitude model fill, derived quantities, ground track, events.

All tracks are on a 1 s mission-time grid (column mt). Speeds are km/h as shown on
the overlay (taken as Earth-relative), altitudes km.
"""
import warnings

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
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
GAMMA_WIN_S = 10         # window before/after an altitude gap used to estimate gamma
EXTRAP_MAX_S = 30        # cap for constant-gamma extrapolation without right anchor
V_MIN_KMS = 0.05         # below this speed gamma is undefined (vertical near liftoff)
MAX_SPEED_HOLE_S, MAX_SPEED_HOLE_FRAC = 30, 0.4
MECO_HI, MECO_LO, MECO_WITHIN_S, MECO_FALLBACK_LIMIT_S = 1.2, 0.6, 5, 400
MECO_MIN_S = 90          # the first sustained drop at or after this time is MECO
SECO_AFTER_S, SECO_HI, SECO_LO, SECO_QUIET_S, SECO_LAG_S = 300, 0.6, 0.25, 5, 10
SECO_QUIET_END_S = 3     # quiet run may be this short if it lasts to the end of data
SUSTAIN_S = 5
RECOVER_G = 0.6          # proper g level for hot staging / second stage engine start
HOT_STAGE_WITHIN_S = 60  # hot staging is searched this long after MECO
STACK_KEEP_S = 3         # copied stack rows are kept up to MECO + this
TRACK_KINDS = ("stage1", "stage2", "booster", "ship")

# cleaning: forward-gated continuity
ANCHOR_MIN_N, ANCHOR_EARLY_S = 5, 30
REANCHOR_N, REANCHOR_AHEAD_S = 8, 10
ISLAND_MAX_N = 15        # short segment accepted after a gap is undone on re-anchor
V_ROUND_MS = 1.0 / 3.6   # display rounding of speed (1 km/h) in m/s
# cleaning: leave-one-out local fit
LOO_WIN_S, LOO_MIN_N, LOO_SIDE_N, LOO_PASSES = 6, 5, 2, 3
V_TOL_KMH, V_TOL_REL = 40.0, 0.005
H_TOL_KM, H_TOL_REL = 0.4, 0.006
KINK_G, KINK_PAD_S, KINK_TOL_X = 1.0, 4, 3.0
STUCK_N = 3
GATE_JITTER_S = 1.0     # gate allows one second of frame-timing jitter (stale restream frames)

# US Standard Atmosphere 1976, geopotential layers up to 86 km geometric
R_USSA, GMR, R_AIR = 6356.766, 34.163195, 287.053
_HB = np.array([0.0, 11.0, 20.0, 32.0, 47.0, 51.0, 71.0, 84.852])
_LR = np.array([-6.5, 0.0, 1.0, 2.8, 0.0, -2.8, -2.0])
_HALF_PI = np.pi / 2.0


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


def _alt_step(*vals):
    """Display resolution (km) shared by the given finite altitude readings."""
    for s in (1.0, 0.1):
        if all(abs(x / s - round(x / s)) < 1e-6 for x in vals):
            return s
    return 0.0


def _speed_step(*vals):
    return 1.0


# ---------------------------------------------------------------- cleaning

def _anchor_run(c, idx, cons):
    """Inclusive positions (i, j) in idx of the trusted anchor run, or None.
    A run is a chain of readings at most MAX_GAP_S apart, each consistent with
    the next. The earliest run wins if it starts within ANCHOR_EARLY_S of the
    first reading, otherwise the longest."""
    if len(idx) < ANCHOR_MIN_N:
        return None
    link = np.array([(c[b] - c[a] <= MAX_GAP_S) and cons(a, b)
                     for a, b in zip(idx[:-1], idx[1:])], bool)
    cand = [(i, j) for i, j in runs(link) if j - i + 1 >= ANCHOR_MIN_N]
    if not cand:
        return None
    i, j = cand[0]
    if c[idx[i]] - c[idx[0]] <= ANCHOR_EARLY_S:
        return i, j
    return max(cand, key=lambda r: r[1] - r[0])


def _walk(c, order, start, cons, keep):
    """Walk away from the anchor through 'order' (grid indices in walking order).
    A reading is accepted only if consistent with the last accepted one. The
    chain re-anchors on REANCHOR_N consecutive mutually consistent rejects when
    no reading in the following REANCHOR_AHEAD_S would fit the old chain."""
    order = [int(k) for k in order]
    last, seg, protected, pend = int(start), [], True, []
    for pos, k in enumerate(order):
        if cons(last, k):
            if abs(c[k] - c[last]) > MAX_GAP_S:
                seg, protected = [], False
            keep[k] = True
            seg.append(k)
            last, pend = k, []
            continue
        pend = pend + [k] if (pend and cons(pend[-1], k)) else [k]
        if len(pend) < REANCHOR_N:
            continue
        fits_old = False
        for m in order[pos + 1:]:
            if abs(c[m] - c[k]) > REANCHOR_AHEAD_S:
                break
            if cons(last, m):
                fits_old = True
                break
        if fits_old:
            continue
        if not protected and 0 < len(seg) < ISLAND_MAX_N:
            keep[np.array(seg, int)] = False       # short island accepted across a gap
        keep[np.array(pend, int)] = True
        seg, protected, last, pend = list(pend), False, k, []


def _gate(c, ok, cons):
    """Forward-gated continuity from a trusted anchor run. Returns a keep-mask;
    unchanged ok if no anchor run exists."""
    idx = np.flatnonzero(ok)
    anc = _anchor_run(c, idx, cons)
    if anc is None:
        return ok.copy()
    i, j = anc
    keep = np.zeros(len(ok), bool)
    keep[idx[i:j + 1]] = True
    _walk(c, idx[j + 1:], idx[j], cons, keep)
    _walk(c, idx[:i][::-1], idx[i], cons, keep)
    return keep


def _stuck(c, y, ok, step_fn, abs_tol, rel_tol, cons=None):
    """Flag all but the first sample of a run of at least STUCK_N identical
    consecutive readings when the bracketing readings imply a change across the
    run above 2 display steps and above the tolerance. With cons, the reading
    before the run must be consistent with the run start (pre-gate use)."""
    ok = ok.copy()
    idx = np.flatnonzero(ok)
    if len(idx) < STUCK_N + 2:
        return ok
    vals = y[idx]
    same = np.r_[False, (vals[1:] == vals[:-1]) & (np.diff(c[idx]) <= MAX_GAP_S)]
    for i, j in runs(same):
        a, b = i - 1, j - 1                        # first and last position of the run
        if b - a + 1 < STUCK_N or a == 0 or b == len(idx) - 1:
            continue
        p, q = idx[a - 1], idx[b + 1]
        if cons is not None and not cons(p, idx[a]):
            continue
        rate = (y[q] - y[p]) / (c[q] - c[p])
        change = abs(rate) * (c[idx[b]] - c[idx[a]])
        step = step_fn(y[p], vals[a], y[q]) or 0.1
        if change > 2.0 * step and change > max(abs_tol, rel_tol * abs(vals[a])):
            ok[idx[a + 1:b + 1]] = False
    return ok


def _kink_mask(c, y, ok, thresh):
    """True within KINK_PAD_S of a sharp slope change: median of the 3 one-second
    differences before a sample versus after it differ by more than thresh.
    Needs 3 consecutive accepted readings on each side; robust to one misread."""
    n = len(c)
    mask = np.zeros(n, bool)
    if n < 7:
        return mask
    d = np.diff(np.where(ok, y, np.nan))
    win = sliding_window_view(d, 3)
    fin = np.isfinite(win).all(axis=1)
    med = np.where(fin, np.median(np.where(np.isfinite(win), win, 0.0), axis=1), np.nan)
    with np.errstate(invalid="ignore"):
        hit = np.flatnonzero(np.abs(med[3:] - med[:-3]) > thresh) + 3
    for i in hit:
        mask[max(i - KINK_PAD_S, 0):i + KINK_PAD_S + 1] = True
    return mask


def _loo_filter(c, y, ok, abs_tol, rel_tol, step_fn, kink):
    """Leave-one-out quadratic fit residual filter. Each accepted reading is
    compared with a quadratic fitted to the other accepted readings within
    LOO_WIN_S. Only the worst flagged reading per window is removed per pass."""
    ok = ok.copy()
    for _ in range(LOO_PASSES):
        idx = np.flatnonzero(ok)
        if len(idx) < LOO_MIN_N + 1:
            break
        t, yy = c[idx], y[idx]
        lo = np.searchsorted(t, t - LOO_WIN_S, side="left")
        hi = np.searchsorted(t, t + LOO_WIN_S, side="right")
        score = np.zeros(len(idx))
        for p in range(len(idx)):
            a, b = int(lo[p]), int(hi[p])
            if p - a < LOO_SIDE_N or b - p - 1 < LOO_SIDE_N or b - a - 1 < LOO_MIN_N:
                continue
            sel = np.r_[a:p, p + 1:b]
            x, w = t[sel] - t[p], yy[sel]
            coef = np.polyfit(x, w, 2)
            scale = 1.4826 * float(np.median(np.abs(w - np.polyval(coef, x))))
            tol = max(abs_tol, rel_tol * abs(yy[p])) + 3.0 * scale
            tol = max(tol, 1.05 * step_fn(yy[p], *w))   # one display step is never a misread
            if kink[idx[p]]:
                tol *= KINK_TOL_X
            score[p] = abs(yy[p] - coef[2]) / tol
        flag = np.flatnonzero(score > 1.0)
        if not len(flag):
            break
        drop = [idx[p] for p in flag if score[p] >= score[lo[p]:hi[p]].max()]
        ok[np.array(drop, int)] = False
    return ok


def _clean_channel(c, y, ok, cons, mono, step_fn, abs_tol, rel_tol, kink, kink_thresh=None, gate_cons=None):
    """Full cleaning chain for one channel. mono = (t_until, rel, abs) or None.
    Returns (keep-mask, kink mask, stats)."""
    stats = {"valid": int(ok.sum())}
    cur = _neighbour_outliers(ok, lambda a, b: not cons(a, b))
    stats["neighbour"] = int(ok.sum() - cur.sum())
    n_prev = int(cur.sum())
    if mono is not None:
        w = np.flatnonzero(cur & (c <= mono[0]))
        cur[w[~_mono_keep(y[w], mono[1], mono[2])]] = False
    stats["monotonic"] = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _stuck(c, y, cur, step_fn, abs_tol, rel_tol, cons)
    n_stuck = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _gate(c, cur, gate_cons or cons)
    stats["gate"] = n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    cur = _stuck(c, y, cur, step_fn, abs_tol, rel_tol)
    stats["stuck"] = n_stuck + n_prev - int(cur.sum())
    n_prev = int(cur.sum())
    if kink is None:
        kink = _kink_mask(c, y, cur, kink_thresh)
    cur = _loo_filter(c, y, cur, abs_tol, rel_tol, step_fn, kink)
    stats["residual"] = n_prev - int(cur.sum())
    stats["kept"] = int(cur.sum())
    return cur, kink, stats


def clean_track(df, track_kind):
    """Clean one raw track (columns mt, speed_kmh, alt_km, g_overlay, source_slot).

    Per channel: range; consistency against both neighbours (speed 6 g, altitude
    vertical rate against speed); early-ascent monotonicity; stuck-run detector;
    forward-gated continuity from a trusted anchor run; leave-one-out local
    quadratic residual filter (tolerance widened near acceleration kinks).
    Gaps up to MAX_GAP_S are PCHIP-filled. Status values: read, filled, dropped,
    missing. Per-filter drop counts are stored in attrs["clean_stats"].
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

    def v_cons(a, b):
        return abs(ms[b] - ms[a]) <= A_MAX_G * G0 * abs(c[b] - c[a]) + V_ROUND_MS

    def v_gate(a, b):
        # Director change: real stale or repeated restream frames shift a reading by one
        # second, which made correct booster entry-burn readings (about 6 g) fail a strict
        # 6 g gate on the 2023 webcast. The gate tolerates one second of timing jitter.
        return abs(ms[b] - ms[a]) <= A_MAX_G * G0 * (abs(c[b] - c[a]) + GATE_JITTER_S) + V_ROUND_MS

    ok = np.isfinite(rv) & (rv >= 0) & (rv <= V_MAX_KMH)
    ok, kink, st_v = _clean_channel(c, rv, ok, v_cons,
                                    (t_asc + 120, 0.015, 0.0) if early else None,
                                    _speed_step, V_TOL_KMH, V_TOL_REL, None,
                                    KINK_G * G0 * 3.6, gate_cons=v_gate)
    v, vs = _fill(c, rv, ok)
    vk = v / 3600.0

    def h_cons(a, b):
        if a > b:
            a, b = b, a
        span = vk[a:b + 1]
        fin = np.isfinite(span)
        if not fin.any():
            return True
        dt = c[b] - c[a]
        vmax = span[fin].max()
        if not fin.all():                  # speed may have grown inside the hole
            vmax += A_MAX_G * G0 * dt / 1000.0
        lim = 1.05 * vmax * dt + 0.2 + _alt_step(rh[a], rh[b])
        return abs(rh[b] - rh[a]) <= lim

    ok = np.isfinite(rh) & (rh >= 0) & (rh <= H_MAX_KM)
    ok, _, st_h = _clean_channel(c, rh, ok, h_cons,
                                 (t_asc + 90, 0.0, 0.15) if early else None,
                                 _alt_step, H_TOL_KM, H_TOL_REL, kink)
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
    out.attrs["clean_stats"] = {"speed": st_v, "alt": st_h}
    return out


# ---------------------------------------------------------------- altitude model

def _gamma_fit(c, h, v, idx, ref):
    idx = idx[np.isfinite(h[idx]) & np.isfinite(v[idx])]
    if len(idx) < 3:
        return np.nan
    vm = v[idx].mean() / 3600.0
    if vm < 0.01:
        return np.nan
    slope = np.polyfit(c[idx] - c[ref], h[idx], 1)[0]
    return float(np.arcsin(np.clip(slope / vm, -1.0, 1.0)))


def _gamma_before(c, h, v, a):
    """Flight path angle (rad) from a linear fit of altitude over the GAMMA_WIN_S
    seconds ending at index a: sin gamma = (dh/dt) / v. NaN if not estimable."""
    return _gamma_fit(c, h, v, np.arange(max(a - GAMMA_WIN_S, 0), a + 1), a)


def _gamma_after(c, h, v, b):
    """Mirror of _gamma_before over the GAMMA_WIN_S seconds starting at index b."""
    return _gamma_fit(c, h, v, np.arange(b, min(b + GAMMA_WIN_S, len(h) - 1) + 1), b)


def _speed_through(seg):
    """Speed (km/s) over a gap for integration only. Holes of at most
    MAX_SPEED_HOLE_S each and MAX_SPEED_HOLE_FRAC in total are linearly
    interpolated (held flat at the ends). Returns (array, n_interpolated) or
    (None, 0) if not usable."""
    fin = np.isfinite(seg)
    if fin.all():
        return seg / 3600.0, 0
    if fin.sum() < 2:
        return None, 0
    holes = runs(~fin)
    if ((~fin).sum() > MAX_SPEED_HOLE_FRAC * len(seg)
            or max(j - i for i, j in holes) > MAX_SPEED_HOLE_S):
        return None, 0
    x = np.arange(len(seg), dtype=float)
    return np.interp(x, x[fin], seg[fin]) / 3600.0, int((~fin).sum())


def _climb(vk, gam):
    """Cumulative altitude change (km) of dh/dt = v sin(gamma) on a 1 s grid."""
    rate = vk * np.sin(gam)
    return np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]


def _root(f, brackets=((-30.0, 60.0), (-89.0, 89.0))):
    for lo, hi in brackets:
        if f(lo) * f(hi) <= 0:
            return float(brentq(f, lo, hi))
    return None


def fill_altitude_model(df):
    """Fill altitude gaps longer than MAX_GAP_S by integrating dh/dt = v sin(gamma).

    Model fill: dh/dt = v sin(gamma), v = overlay speed (Earth-relative, km/h), gamma a smooth quadratic in time matched to the measured flight path angle before and after the gap and to the altitude readings at both ends. Not a measurement.

    Bridged gaps: gamma(tau) = gamma_a + (gamma_b - gamma_a) tau + k tau (1 - tau)
    with gamma_a, gamma_b from linear altitude fits over GAMMA_WIN_S before and
    after the gap and the curvature k solved so the integral reaches the right
    anchor (kind "bridge_quadratic"). If gamma_b is not estimable or no root
    exists, gamma is linear in time with gamma_b solved (kind "bridge_linear").
    Speed holes inside a gap (each at most MAX_SPEED_HOLE_S, total at most 40
    percent) are bridged linearly for the integration only. Trailing gaps:
    constant gamma_a for at most EXTRAP_MAX_S (kind "extrapolation"). Filled
    samples get alt_status "model". Returns (df, fills) with fills = [{t_a, t_b,
    kind, gamma_a_deg, gamma_b_deg, gamma_mid_deg, speed_interp_s}]. Gaps that
    cannot be filled raise a warning and stay NaN."""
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
            ga_deg = round(float(np.degrees(ga)), 3)
            fills.append({"t_a": int(c[a]), "t_b": int(c[a + m - 1]), "kind": "extrapolation",
                          "gamma_a_deg": ga_deg, "gamma_b_deg": ga_deg,
                          "gamma_mid_deg": ga_deg, "speed_interp_s": 0})
            continue
        if j - i <= MAX_GAP_S:
            continue
        vk, n_interp = _speed_through(v[a:b + 1])
        if vk is None:
            warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: speed missing")
            continue
        tau = (c[a:b + 1] - c[a]) / (c[b] - c[a])
        target = h[b] - h[a]
        gb_m = _gamma_after(c, h, v, b)
        kind, gam = None, None
        if np.isfinite(ga) and np.isfinite(gb_m):
            def quad(k_deg):
                g = ga + (gb_m - ga) * tau + np.radians(k_deg) * tau * (1.0 - tau)
                return np.clip(g, -_HALF_PI, _HALF_PI)
            k = _root(lambda x: float(_climb(vk, quad(x))[-1] - target),
                      ((-45.0, 45.0), (-180.0, 180.0), (-400.0, 400.0)))
            if k is not None:
                kind, gam = "bridge_quadratic", quad(k)
        if kind is None:
            if np.isfinite(ga):
                def profile(gb_deg):
                    return ga + (np.radians(gb_deg) - ga) * tau
            else:                                    # no gamma_a estimate: constant gamma
                def profile(gb_deg):
                    return np.full(len(tau), np.radians(gb_deg))
            gb = _root(lambda x: float(_climb(vk, profile(x))[-1] - target))
            if gb is None:
                warnings.warn(f"altitude gap T+{int(c[a])}..{int(c[b])} s not filled: "
                              "no gamma root")
                continue
            kind, gam = "bridge_linear", profile(gb)
        h[a + 1:b] = h[a] + _climb(vk, gam)[1:-1]
        status[a + 1:b] = "model"
        fills.append({"t_a": int(c[a]), "t_b": int(c[b]), "kind": kind,
                      "gamma_a_deg": round(float(np.degrees(gam[0])), 3),
                      "gamma_b_deg": round(float(np.degrees(gam[-1])), 3),
                      "gamma_mid_deg": round(float(np.degrees(np.interp(0.5, tau, gam))), 3),
                      "speed_interp_s": n_interp})
    out["alt_km"], out["alt_status"] = h, status
    return out, fills


# ---------------------------------------------------------------- derived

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


BOOST_G, BOOST_MIN_S, BOOST_AFTER_S, BOOST_WITHIN_S, BOOST_MERGE_S = 1.0, 5, 5, 120, 8


def apply_boostback(df, meco_t):
    """Signed downrange for a first stage that flies a boostback burn (director code).

    The overlay shows only the speed magnitude, so downrange_km integrates |v_h| and keeps
    growing during and after a boostback. A boostback is a sustained burn (proper_g above
    BOOST_G in magnitude for at least BOOST_MIN_S s; it is negative while the burn still opposes the velocity) starting between MECO + 5 s and MECO + 120 s. During
    it the horizontal velocity reverses; the reversal is taken at the speed minimum inside the
    burn, after which the horizontal speed is integrated with a negative sign (towards the
    launch site). Adds attrs["boostback"] = {t_start, t_end, t_flip} or None. Approximate: the
    real reversal is when the horizontal component, not the magnitude, passes through zero."""
    out = df.copy()
    out.attrs = dict(df.attrs)
    out.attrs["boostback"] = None
    if meco_t is None or "proper_g" not in out:
        return out
    mt = out["mt"].to_numpy(float)
    pg = out["proper_g"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    win = (mt >= meco_t + BOOST_AFTER_S) & (mt <= meco_t + BOOST_WITHIN_S)
    burn = win & np.nan_to_num(np.abs(pg) > BOOST_G)   # thrust opposes velocity first, so |proper_g|
    merged = []
    for a, b in runs(burn):              # proper_g passes through zero at the reversal: merge
        if merged and a - merged[-1][1] <= BOOST_MERGE_S:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    rr = [(i, j) for i, j in merged if j - i >= BOOST_MIN_S]
    if not rr:
        return _boostback_in_gap(out, meco_t)
    i, j = rr[0]
    seg = np.where(np.isfinite(v[i:j]), v[i:j], np.inf)
    if not np.isfinite(seg).any():
        return out
    k = i + int(np.argmin(seg))
    dr = out["downrange_km"].to_numpy(float)
    step = np.r_[0.0, np.diff(dr)]
    step[k + 1:] *= -1.0
    fin = np.isfinite(dr)
    signed = np.full(len(dr), np.nan)
    signed[fin] = np.cumsum(np.where(np.isfinite(step), step, 0.0))[fin] + (dr[fin][0] if fin.any() else 0.0)
    out["downrange_km"] = signed
    out.attrs["boostback"] = {"t_start": int(mt[i]), "t_end": int(mt[j - 1]), "t_flip": int(mt[k]), "kind": "burn"}
    return out


def _boostback_in_gap(out, meco_t):
    """Boostback hidden in a readout gap (Starship: the booster readout appears only after the
    boostback). If the speed is missing for at least 20 s starting within 10 s after MECO + 3 s
    and the speed after the gap is below 60 percent of the speed before it, the horizontal
    velocity is assumed to reverse linearly inside the gap: its integrand goes from +v_h before
    to -v_h after, and stays negative afterwards. Marked attrs["boostback"]["kind"] = "gap"."""
    mt = out["mt"].to_numpy(float)
    v = out["speed_kmh"].to_numpy(float)
    dr = out["downrange_km"].to_numpy(float)
    for i, j in runs(~np.isfinite(v)):
        if i == 0 or j >= len(v) or not (meco_t <= mt[i] <= meco_t + 13) or j - i < 20:
            continue
        if not v[j] < 0.6 * v[i - 1]:
            continue
        step = np.r_[0.0, np.diff(dr)]
        sa = step[i - 1] if i >= 2 else 0.0
        sb = step[j + 1] if j + 1 < len(step) else sa
        n = j - i + 1
        step[i:j + 1] = sa + (-abs(sb) - sa) * (np.arange(1, n + 1) / n)
        step[j + 1:] = -np.abs(step[j + 1:])
        fin = np.isfinite(dr)
        signed = np.cumsum(np.where(np.isfinite(step), step, 0.0)) + (dr[fin][0] if fin.any() else 0.0)
        out["downrange_km"] = np.where(fin, signed, np.nan)
        out.attrs["boostback"] = {"t_start": int(mt[i]), "t_end": int(mt[j]), "t_flip": int(mt[i] + n // 2), "kind": "gap"}
        return out
    return out


def ground_track(downrange_km, lat0, lon0, azimuth_deg):
    """Great-circle destination on a sphere (R = 6371 km) for each downrange
    distance along a fixed initial azimuth. Returns (lat, lon) arrays in degrees."""
    d = np.asarray(downrange_km, float) / R_SPHERE
    p1, l1, th = np.radians(lat0), np.radians(lon0), np.radians(azimuth_deg)
    sin_p2 = np.clip(np.sin(p1) * np.cos(d) + np.cos(p1) * np.sin(d) * np.cos(th), -1.0, 1.0)
    l2 = l1 + np.arctan2(np.sin(th) * np.sin(d) * np.cos(p1), np.cos(d) - np.sin(p1) * sin_p2)
    return np.degrees(np.arcsin(sin_p2)), (np.degrees(l2) + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------- events

def _col(d, name):
    if name not in d:
        return np.full(len(d), np.nan)
    return pd.to_numeric(d[name], errors="coerce").to_numpy(float)


def _at(d, name, t):
    y = _col(d, name)[d["mt"].to_numpy() == t]
    return float(y[0]) if len(y) and np.isfinite(y[0]) else None


def _status_ok(d, name):
    """True where the status column is read or filled (all True if absent)."""
    if name not in d:
        return np.ones(len(d), bool)
    return np.isin(d[name].to_numpy(object).astype(str), ("read", "filled"))


def _event(key, label, t, value, vehicle, method, nd=2):
    val = None if value is None or not np.isfinite(value) else round(float(value), nd)
    return {"key": key, "label": label, "t": int(t), "value": val, "vehicle": vehicle,
            "method": method}


def _sustained(pg, i, level):
    w = pg[max(i - SUSTAIN_S, 0):i + 1]
    return bool(np.isfinite(w).any() and np.nanmedian(w) > level)


def _find_meco(mt, pg, limit):
    """Index of MECO: last sample above MECO_HI of the first sustained drop
    (sustained > MECO_HI, then < MECO_LO within MECO_WITHIN_S) at or after
    MECO_MIN_S; if there is none that late, of the last such drop. Later drops
    (boostback or entry burn cutoff) are therefore not taken for MECO."""
    with np.errstate(invalid="ignore"):
        cand = [int(i) for i in np.flatnonzero((mt <= limit) & (pg > MECO_HI))
                if np.any(pg[i + 1:i + 1 + MECO_WITHIN_S] < MECO_LO)
                and _sustained(pg, i, MECO_HI)]
        if not cand:
            return None
        late = [i for i in cand if mt[i] >= MECO_MIN_S]
        if not late:
            return cand[-1]
        i = late[0]
        j = i + 1 + int(np.argmax(pg[i + 1:i + 1 + MECO_WITHIN_S] < MECO_LO))
        hi = np.flatnonzero(pg[i:j] > MECO_HI)
    return int(i + hi[-1]) if len(hi) else i


def find_meco(d, limit=None):
    """Mission second of MECO from the proper_g of a derived track, or None."""
    mt, pg = _col(d, "mt"), _col(d, "proper_g")
    i = _find_meco(mt, pg, MECO_FALLBACK_LIMIT_S if limit is None else limit)
    return None if i is None else int(mt[i])


def _find_seco(mt, pg):
    """Index of the last sustained sample above SECO_HI after SECO_AFTER_S that
    is followed within SECO_LAG_S by a quiet run (< SECO_LO) of SECO_QUIET_S, or
    of at least SECO_QUIET_END_S if the quiet lasts to the end of data."""
    fin = np.flatnonzero(np.isfinite(pg))
    if not len(fin):
        return None
    end = int(fin[-1]) + 1
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero((mt > SECO_AFTER_S) & (pg > SECO_HI))[::-1]:
            if not _sustained(pg, i, SECO_HI):
                continue
            for j in range(i + 1, min(i + 1 + SECO_LAG_S, end)):
                w = pg[j:min(j + SECO_QUIET_S, end)]
                if not (w[0] < SECO_LO) or np.any(w >= SECO_LO):
                    continue
                if len(w) == SECO_QUIET_S and np.isfinite(w).sum() >= SECO_QUIET_S - 1:
                    return int(i)
                if SECO_QUIET_END_S <= len(w) < SECO_QUIET_S and np.isfinite(w).all():
                    return int(i)
    return None


def _first_recovery(mt, pg, t0, need_dip, within=None):
    """Index of the first sample after t0 with proper g above RECOVER_G that
    stays above it for SUSTAIN_S. With need_dip the search starts only after a
    sample below RECOVER_G has been seen."""
    sel = mt > t0
    if within is not None:
        sel &= mt <= t0 + within
    armed = not need_dip
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero(sel):
            if not armed:
                armed = bool(pg[i] < RECOVER_G)
                continue
            if pg[i] > RECOVER_G:
                w = pg[i:i + SUSTAIN_S]
                if np.isfinite(w).sum() >= SUSTAIN_S - 1 and not np.any(w <= RECOVER_G):
                    return int(i)
    return None


def events(tracks, family):
    """Flight events from derived tracks: list of {key, label, t, value, vehicle, method}.

    value: max_q in kPa; meco, stage_sep, ses1, seco, peak_speed in km/h; apogee
    in km. A MECO time in attrs["meco_t"] of the first-stage track (set by the
    pipeline from the untrimmed stack readings) takes precedence over detection.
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
    m = ((mt >= 0) & (mt <= 150) & np.isfinite(q)
         & _status_ok(d, "speed_status") & _status_ok(d, "alt_status"))
    if m.any():
        i = np.flatnonzero(m)[np.argmax(q[m])]
        ev.append(_event("max_q", "Max Q", mt[i], q[i], lead,
                         "peak q_kpa in T+0..150 s where speed and altitude are both read or "
                         "filled (USSA76, no wind); value kPa"))
    meco_t = None
    if first in tracks:
        d = tracks[first]
        meco_t = d.attrs.get("meco_t")
        if meco_t is None:
            meco_t = find_meco(d, sep + 10 if sep is not None else None)
        if meco_t is not None:
            ev.append(_event("meco", "MECO", meco_t, _at(d, "speed_kmh", meco_t), first,
                             "first sustained proper_g > 1.2 followed within 5 s by < 0.6 at or "
                             "after T+90 s (last sample above 1.2); value km/h", 1))
    if family == "starship":
        if meco_t is not None and second in tracks:
            d = tracks[second]
            mt, pg = _col(d, "mt"), _col(d, "proper_g")
            i = _first_recovery(mt, pg, meco_t, True, HOT_STAGE_WITHIN_S)
            if i is not None:
                ev.append(_event("stage_sep", "Hot staging", mt[i], _col(d, "speed_kmh")[i],
                                 second, "ship acceleration recovery after booster MECO", 1))
    else:
        if sep is not None:
            ev.append(_event("stage_sep", "Stage separation (overlay switch)", sep,
                             _at(tracks[lead], "speed_kmh", sep),
                             second if second in tracks else lead,
                             "overlay switch to stage 2 view (not the physical separation)", 1))
        if meco_t is not None and second in tracks:
            d = tracks[second]
            mt, pg = _col(d, "mt"), _col(d, "proper_g")
            i = _first_recovery(mt, pg, meco_t + STACK_KEEP_S, False)
            if i is not None:
                method = ("first stage 2 proper_g > 0.6 sustained 5 s after MECO + 3 s; "
                          "value km/h")
                if i == 0 or not np.isfinite(pg[i - 1]):
                    method += "; stage 2 data starts here, ignition may be earlier"
                ev.append(_event("ses1", "SES-1", mt[i], _col(d, "speed_kmh")[i], second,
                                 method, 1))
    if second in tracks:
        d = tracks[second]
        mt, pg = _col(d, "mt"), _col(d, "proper_g")
        i = _find_seco(mt, pg)
        if i is not None:
            ev.append(_event("seco", "SECO", mt[i], _col(d, "speed_kmh")[i], second,
                             "last sustained proper_g > 0.6 after T+300 s followed by at least "
                             "5 s < 0.25 (or at least 3 s to end of data); value km/h", 1))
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

=== SOURCE: flightreplay/vehicles.py ===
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
SHIP_CONTINUITY = 0.06   # Starship layout (c): L reading is the ship if within 6 percent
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
    out = {"stage1": s1}
    c2, r2m = cin & after, stack & after
    v2 = np.where(c2, l1, np.where(r2m, r1, np.where(stack, l1, nan)))
    h2 = np.where(c2, r1, np.where(r2m, r2, np.where(stack, l2, nan)))
    slot2 = np.where(c2, "cinema", np.where(r2m, "R", STACK_SLOT)).astype(object)
    own2 = (c2 | r2m) & (np.isfinite(v2) | np.isfinite(h2))
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g, slot2, sep)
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
    the booster readout appears). Only mt >= 0 is used; duplicate mt keep the
    first strip."""
    if family not in FAMILY_TRACKS:
        raise ValueError("family must be 'falcon' or 'starship'")
    d = _prep(r)
    return _falcon(d) if family == "falcon" else _starship(d)

```

=== SOURCE: flightreplay/readings.py ===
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

=== SOURCE: flightreplay/timebase.py ===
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

=== SOURCE: flightreplay/glyphs.py ===
```python
"""glyphex.py - glyph segmentation and template matching for telemetry overlay strips."""
import argparse
import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

GH, GW = 24, 20          # normalised glyph size (rows, cols) -> 480-vector
RELAX_SCORE, RELAX_MARGIN = 0.60, 0.12
MIN_SCORE = 0.80
CLUSTER_THR = 0.92
WORKERS = 8
_LIB = None              # (vec, lab) in worker processes


def _unit(v):
    v = np.asarray(v, np.float32).ravel().copy()
    v -= v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else v * 0


def normalise(src, box):
    """Crop box from masked gray, resize to height 24, pad to width 20, zero-mean unit-norm."""
    x, y, w, h = box
    crop = src[y:y + h, x:x + w]
    nw = int(min(GW, max(1, round(w * GH / max(h, 1)))))
    interp = cv2.INTER_AREA if h > GH else cv2.INTER_LINEAR
    small = cv2.resize(crop, (nw, GH), interpolation=interp)
    out = np.zeros((GH, GW), np.float32)
    o = (GW - nw) // 2
    out[:, o:o + nw] = small
    return _unit(out)


def _sign(stats, first, s):
    """Find '+' or '-' left of the first clock digit. Returns +1, -1 or None."""
    x0, y0, _, h0 = first
    best = None
    for x, y, w, h, _a in stats[1:].tolist():
        if x + w > x0 - 2 or x < x0 - 80 * s or y < y0 - 2 or y + h > y0 + h0 + 2:
            continue
        if not (6 * s <= w <= 22 * s):
            continue
        if 9 * s <= h <= 20 * s:
            cand = (x, 1)
        elif 2 * s <= h <= 7 * s and w >= 1.5 * h:
            cand = (x, -1)
        else:
            continue
        if best is None or cand[0] > best[0]:
            best = cand
    return best[1] if best else None


def _digit_like(w, h, a, s):
    """Same digit-box test the original segment() used."""
    return (h > 0 and 20 * s - 1 <= h <= 40 * s + 1 and
            0.15 <= w / float(h) <= 0.9 and a >= 0.2 * w * h)


def _hysteresis_mask(gray, tophat, s):
    """Strict seed mask grown into weak (antialiased) pixels, with conservative fallbacks.

    A weak component is accepted only if it holds a strict seed, is not larger
    than 1.6x the max digit box, is digit-shaped, and does not extend any
    strict digit inside it by more than a few px (which would mean it swallowed
    a neighbouring digit or a decimal dot). Everything else keeps its strict
    pixels only, so dots, signs and cloud regions behave exactly as before.
    """
    strict = (gray >= 200) & (tophat >= 40)
    weak = (gray >= 130) & (tophat >= 25)
    strict_u8 = strict.astype(np.uint8)
    n_s, lab_s, st_s, _c = cv2.connectedComponentsWithStats(strict_u8, connectivity=8)
    if n_s <= 1:
        return strict_u8
    n_w, lab_w, st_w, _c = cv2.connectedComponentsWithStats(weak.astype(np.uint8), connectivity=8)
    pairs = np.unique(np.stack([lab_w[strict], lab_s[strict]], axis=1), axis=0)
    inside = {}
    for wl, sl in pairs.tolist():
        inside.setdefault(wl, []).append(sl)
    max_h = 40 * s + 1
    max_w = 0.9 * max_h
    grow = max(2, int(round(3 * s)))
    keep = np.zeros(n_w, dtype=bool)
    for wl, sls in inside.items():
        if wl == 0:
            continue
        x, y, w, h, a = st_w[wl].tolist()
        if w > 1.6 * max_w or h > 1.6 * max_h:
            continue                          # merged with a large bright region
        if not _digit_like(w, h, a, s):
            continue
        ok = True
        for sl in sls:
            sx, sy, sw, sh, sa = st_s[sl].tolist()
            if _digit_like(sw, sh, sa, s):
                if (sx - x > grow or sy - y > grow or
                        (x + w) - (sx + sw) > grow or (y + h) - (sy + sh) > grow):
                    ok = False                # swallowed a neighbour digit or a dot
                    break
        keep[wl] = ok
    return (strict | keep[lab_w]).astype(np.uint8)


def _merge_fragments(comps, s):
    """Merge vertically adjacent fragments (x overlap >= 60 percent of the narrower one)
    when the union box still fits the digit height and width limits."""
    min_h = 20 * s - 1
    max_h = 40 * s + 1
    max_w = 0.9 * max_h
    vtol = max(2.0, 3 * s)
    fixed = [c for c in comps if c[2] > max_w or c[3] > max_h]
    cand = [list(c) for c in comps if not (c[2] > max_w or c[3] > max_h)]
    if len(cand) > 400:                       # very noisy strip: skip merging
        return [tuple(c) for c in comps]
    changed = True
    while changed:
        changed = False
        n = len(cand)
        for i in range(n):
            a = cand[i]
            for j in range(i + 1, n):
                b = cand[j]
                if _digit_like(a[2], a[3], a[4], s) and _digit_like(b[2], b[3], b[4], s):
                    continue
                ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
                if ox < 0.6 * min(a[2], b[2]):
                    continue
                vgap = max(a[1], b[1]) - min(a[1] + a[3], b[1] + b[3])
                if vgap > vtol:
                    continue
                ux = min(a[0], b[0])
                uy = min(a[1], b[1])
                uw = max(a[0] + a[2], b[0] + b[2]) - ux
                uh = max(a[1] + a[3], b[1] + b[3]) - uy
                if uh > max_h or uw > 0.9 * max(uh, min_h):
                    continue
                cand[i] = [ux, uy, uw, uh, a[4] + b[4]]
                del cand[j]
                changed = True
                break
            if changed:
                break
    return [tuple(c) for c in cand] + [tuple(c) for c in fixed]


def segment(bar_bgr):
    """Return list of groups (dicts) sorted by x: kind, boxes, dots, vecs, sign, cx, cy, bbox.

    Groups with a digit box touching the strip edge are dropped (so the field
    reads as missing/None downstream instead of a truncated number).
    """
    gray = cv2.cvtColor(bar_bgr, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    s = W / 1920.0
    k = int(round(13 * s)) | 1
    kern = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kern)   # local contrast: kills clouds
    strong = _hysteresis_mask(gray, tophat, s) > 0

    # Weak-pixel growth done here, because on s < 1 strips the helper returns
    # only the strong (~200+) pixels. Weak = at least 40 % of the typical
    # strong level, within r px of a strong pixel (r never rounds to zero),
    # and 8-connected to a strong pixel.
    mask = strong
    if strong.any():
        level = float(np.median(tophat[strong]))
        low = max(30.0, 0.40 * level)
        r = max(2, int(np.ceil(4 * s)))
        near = cv2.dilate(strong.astype(np.uint8),
                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        weak = (((tophat >= low) & (near > 0)) | strong).astype(np.uint8)
        _nw, wlab = cv2.connectedComponents(weak, connectivity=8)
        keep = np.unique(wlab[strong])
        mask = np.isin(wlab, keep[keep > 0])
    mask = mask.astype(np.uint8)

    src = gray.astype(np.float32) * mask
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    tol = max(2.0, 3 * s)
    comps = _merge_fragments([tuple(r) for r in stats[1:].tolist()], s)
    digits, smalls = [], []
    for x, y, w, h, a in comps:
        if _digit_like(w, h, a, s):
            digits.append((x, y, w, h))
        elif max(w, h) <= 6 * s + 1 and min(w, h) >= 2:
            smalls.append((x, y, w, h))
    digits.sort()
    chains = []
    for d in digits:
        for g in chains:
            p = g[-1]
            gap = d[0] - (p[0] + p[2])
            if gap < -2 or abs((d[1] + d[3]) - (p[1] + p[3])) > tol:
                continue
            if abs(d[3] - p[3]) > max(3.0, 4 * s):
                continue
            between = any(m[0] >= p[0] + p[2] - 1 and m[0] + m[2] <= d[0] + 1 and
                          m[1] >= p[1] and m[1] + m[3] <= p[1] + p[3] + tol for m in smalls)
            if gap <= (30 * s if between else 14 * s):
                g.append(d)
                break
        else:
            chains.append([d])
    out = []
    for g in chains:
        if any(d[0] <= 0 or d[1] <= 0 or d[0] + d[2] >= W or d[1] + d[3] >= H for d in g):
            continue                          # glyph clipped by the strip edge: unreliable
        hmed = float(np.median([d[3] for d in g]))
        base = float(np.median([d[1] + d[3] for d in g]))
        top = min(d[1] for d in g)
        glyphs = [(d, False) for d in g]
        sign = None
        if hmed >= 30.5 * s:
            if len(g) != 6:
                continue                      # clock-height clutter such as the 'T'
            kind = "clock"
            sign = _sign(stats, g[0], s)
        else:
            kind = "gauge"
            for m in smalls:                  # decimal dots: on baseline, in a gap between digits
                if m[0] < g[0][0] + g[0][2] - 1 or m[0] + m[2] > g[-1][0] + 1:
                    continue
                if abs(m[1] + m[3] - base) > tol:
                    continue
                if not all(m[0] >= d[0] + d[2] - 1 or m[0] + m[2] <= d[0] + 1 for d in g):
                    continue
                xa, xb = max(0, m[0] - 2), min(W, m[0] + m[2] + 2)
                hh = int(round(base)) - top
                if hh > 0:                    # context box: full digit height so the dot sits low
                    glyphs.append(((xa, top, xb - xa, hh), True))
            glyphs.sort()
        boxes = [b for b, _ in glyphs]
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        out.append(dict(kind=kind, boxes=boxes, dots=[f for _, f in glyphs],
                        vecs=[normalise(src, b) for b in boxes], sign=sign,
                        cx=(x0 + x1) / 2.0 / W, cy=(y0 + y1) / 2.0 / H,
                        bbox=(x0, y0, x1 - x0, y1 - y0)))
    out.sort(key=lambda g: g["bbox"][0])
    return out


def load_lib(path):
    z = np.load(path, allow_pickle=False)
    vec = np.stack([_unit(v) for v in z["vec"]]).astype(np.float32)
    return vec, [str(c) for c in z["lab"]]


def classify(v, lib):
    """Best normalised correlation against the library. Returns (char, score).
    Director edit: also accept a weaker match (>= RELAX_SCORE) when it beats the best
    template of any OTHER character by at least RELAX_MARGIN."""
    vec, lab = lib
    sc = vec @ v
    i = int(sc.argmax())
    score = float(sc[i])
    if score >= MIN_SCORE:
        return lab[i], score
    other = sc[lab != lab[i]]
    margin = score - float(other.max()) if len(other) else 1.0
    if score >= RELAX_SCORE and margin >= RELAX_MARGIN:
        return lab[i], score
    return "?", score


def read_group(g, lib):
    """Return (text or None, value or None, min_score)."""
    chars, scores = [], []
    for v, is_dot in zip(g["vecs"], g["dots"]):
        c, sc = classify(v, lib)
        if (is_dot and c != ".") or (not is_dot and not c.isdigit()):
            c = "?"
        chars.append(c)
        scores.append(sc)
    min_score = min(scores) if scores else 0.0
    if "?" in chars:
        return None, None, min_score
    text = "".join(chars)
    if g["kind"] == "clock":
        secs = int(text[0:2]) * 3600 + int(text[2:4]) * 60 + int(text[4:6])
        value = None if g["sign"] is None else float(g["sign"] * secs)
        return text, value, min_score
    try:
        return text, float(text), min_score
    except ValueError:                        # e.g. two dots
        return None, None, min_score


def list_strips(bar_dir):
    names = [f for f in os.listdir(bar_dir)
             if f.lower().endswith(".png") and os.path.splitext(f)[0].isdigit()]
    names.sort(key=lambda f: int(os.path.splitext(f)[0]))
    return [os.path.join(bar_dir, f) for f in names]


def _init(lib_path):
    global _LIB
    cv2.setNumThreads(1)
    if lib_path:
        _LIB = load_lib(lib_path)


def _boot_one(path):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        return np.zeros((0, GH * GW), np.float32)
    vecs = [v for g in segment(img) for v in g["vecs"] if float(np.abs(v).sum()) > 0]
    return np.stack(vecs) if vecs else np.zeros((0, GH * GW), np.float32)


def _extract_one(path):
    t = int(os.path.splitext(os.path.basename(path))[0])
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    rows = []
    if img is None:
        return rows
    for g in segment(img):
        text, value, ms = read_group(g, _LIB)
        x, y, w, h = g["bbox"]
        rows.append([t, g["kind"], "%.4f" % g["cx"], "%.4f" % g["cy"],
                     "None" if text is None else text,
                     "None" if value is None else repr(value),
                     "%.3f" % ms, len(g["boxes"]), x, y, w, h])
    return rows


def cluster(vecs, thr=CLUSTER_THR):
    """Greedy clustering with running means. Returns (means, counts), largest first."""
    means = np.zeros((0, GH * GW), np.float32)
    sums, cnt = [], []
    for v in vecs:
        if sums:
            c = means @ v
            i = int(c.argmax())
            if c[i] > thr:
                sums[i] += v
                cnt[i] += 1
                means[i] = _unit(sums[i])
                continue
        sums.append(v.astype(np.float32).copy())
        cnt.append(1)
        means = np.vstack([means, v[None].astype(np.float32)])
    order = np.argsort(-np.asarray(cnt, np.int64), kind="stable")
    return means[order], np.asarray(cnt, np.int64)[order]


def make_sheet(means, cnt, path, limit=80, cols=10):
    n = min(limit, len(means))
    cw, ch, z = 90, 130, 3
    rows = max(1, (n + cols - 1) // cols)
    sheet = np.full((rows * ch, cols * cw, 3), 40, np.uint8)
    for i in range(n):
        m = means[i].reshape(GH, GW)
        m = (m - m.min()) / max(float(m.max() - m.min()), 1e-6) * 255.0
        tile = cv2.resize(m.astype(np.uint8), (GW * z, GH * z), interpolation=cv2.INTER_NEAREST)
        ox, oy = (i % cols) * cw, (i // cols) * ch
        sheet[oy + 26:oy + 26 + GH * z, ox + 15:ox + 15 + GW * z] = tile[:, :, None]
        cv2.putText(sheet, str(i), (ox + 15, oy + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (0, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(sheet, "n=%d" % cnt[i], (ox + 8, oy + 120), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                    (0, 255, 0), 1, cv2.LINE_AA)
    cv2.imwrite(path, sheet)


def cmd_bootstrap(args):
    paths = []
    for d in args.bar_dirs:
        paths.extend(list_strips(d)[::max(1, args.every)])
    os.makedirs(args.out, exist_ok=True)
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(None,)) as ex:
        parts = list(ex.map(_boot_one, paths, chunksize=8))
    vecs = np.concatenate(parts) if parts else np.zeros((0, GH * GW), np.float32)
    means, cnt = cluster(vecs)
    np.savez(os.path.join(args.out, "clusters.npz"), vec=means, cnt=cnt)
    make_sheet(means, cnt, os.path.join(args.out, "sheet.png"))
    print("strips=%d glyphs=%d clusters=%d (sheet shows top %d)"
          % (len(paths), len(vecs), len(means), min(80, len(means))))


def cmd_build(args):
    z = np.load(os.path.join(args.boot, "clusters.npz"))
    with open(os.path.join(args.boot, "labels.json"), "r", encoding="utf-8") as f:
        labels = json.load(f)
    vec, lab = [], []
    for key, ch in labels.items():
        i = int(key)
        if ch == "x" or not (0 <= i < len(z["vec"])):
            continue
        if not (len(ch) == 1 and (ch.isdigit() or ch == ".")):
            raise SystemExit("bad label %r for cluster %s" % (ch, key))
        vec.append(z["vec"][i])
        lab.append(ch)
    if not vec:
        raise SystemExit("no usable labels")
    np.savez(args.out, vec=np.stack(vec).astype(np.float32), lab=np.array(lab))
    print("library: %d templates, chars=%s" % (len(lab), "".join(sorted(set(lab)))))


def cmd_extract(args):
    paths = list_strips(args.bar_dir)
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(args.lib,)) as ex:
        results = list(ex.map(_extract_one, paths, chunksize=16))
    n = 0
    with open(args.out_csv, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["t", "kind", "cx", "cy", "text", "value", "min_score", "n_glyphs",
                     "x", "y", "w", "h"])
        for rows in results:                  # already ordered by t, then by x
            wr.writerows(rows)
            n += len(rows)
    print("strips=%d rows=%d -> %s" % (len(paths), n, args.out_csv))


def main():
    ap = argparse.ArgumentParser(description="glyph segmentation and template matching")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("bar_dirs", nargs="+")
    b.add_argument("--every", type=int, default=3)
    b.add_argument("--out", default="boot/")
    b.set_defaults(fn=cmd_bootstrap)
    u = sub.add_parser("build")
    u.add_argument("boot")
    u.add_argument("--out", default="lib.npz")
    u.set_defaults(fn=cmd_build)
    e = sub.add_parser("extract")
    e.add_argument("bar_dir")
    e.add_argument("out_csv")
    e.add_argument("--lib", default="lib.npz")
    e.set_defaults(fn=cmd_extract)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()


# ---- director glue (Grok Bot): library API used by the pipeline ----
COLUMNS = ["t", "kind", "cx", "cy", "text", "value", "min_score", "n_glyphs", "x", "y", "w", "h"]
DEFAULT_LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates.npz")


def read_strips(bar_dir, lib_path=DEFAULT_LIB, workers=WORKERS):
    """Read every strip in bar_dir. Returns a pandas DataFrame with COLUMNS (text/value None if unreadable)."""
    import pandas as pd
    paths = list_strips(bar_dir)
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(lib_path,)) as ex:
        results = list(ex.map(_extract_one, paths, chunksize=16))
    rows = [r for rs in results for r in rs]
    d = pd.DataFrame(rows, columns=COLUMNS)
    for c in ("cx", "cy", "min_score"):
        d[c] = d[c].astype(float)
    d["text"] = d["text"].map(lambda s: None if s == "None" else s)
    d["value"] = d["value"].map(lambda s: None if s == "None" else float(s))
    return d

```

=== SOURCE: flightreplay/pipeline.py ===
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

```

=== SOURCE: flightreplay/cli.py ===
```python
"""Command line interface: flightreplay extract | from-strips | bundle."""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from .charts import fmt_t
from .pipeline import SITES, run


def _add_common(p):
    p.add_argument("-o", "--out", required=True, help="output directory")
    p.add_argument("--t0", type=int, default=None, help="first video second to use")
    p.add_argument("--t1", type=int, default=None, help="last video second to use")
    p.add_argument("--family", choices=("auto", "falcon", "starship"), default="auto")
    p.add_argument("--name", default=None, help="short identifier (default: input name)")
    p.add_argument("--title", default=None, help="chart and viewer title")
    p.add_argument("--site", default=None,
                   help=f"launch site: one of {', '.join(sorted(SITES))} or lat,lon")
    p.add_argument("--azimuth", type=float, default=None, help="launch azimuth in degrees")
    p.add_argument("--keep-strips", action="store_true", help="keep the temporary strip images")


def _summary(doc):
    m = doc["meta"]
    print(f"{m['title']} [{m['family']}]  clock offset {m['clock_offset_s']} s, "
          f"{m['n_strips']} strips")
    for name, v in doc["vehicles"].items():
        sp = [(x, t) for x, t in zip(v["speed_kmh"], v["t"]) if x is not None]
        al = [x for x in v["alt_km"] if x is not None]
        n_model = sum(1 for s in v["alt_status"] if s == "model")
        line = f"  {name}: {len(v['t'])} s"
        if sp:
            x, t = max(sp)
            line += f", peak speed {x:.0f} km/h at {fmt_t(t)}"
        if al:
            line += f", peak altitude {max(al):.1f} km"
        if n_model:
            line += f", {n_model} s of modelled altitude"
        print(line)
    mq = next((e for e in doc["events"] if e["key"] == "max_q"), None)
    if mq and mq["value"] is not None:
        print(f"  Max Q: {mq['value']:.1f} kPa at {fmt_t(mq['t'])}")
    print("  Events:")
    for e in doc["events"]:
        val = "" if e["value"] is None else f"{e['value']:.1f}"
        print(f"    {fmt_t(e['t']):>9}  {e['label']:<24} {val:>10}  {e['vehicle']}")


def _bundle(outs, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for o in outs:
        src = Path(o)
        src = src / "telemetry.json" if src.is_dir() else src
        with open(src, encoding="utf-8") as f:
            meta = json.load(f)["meta"]
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
        if any(e["file"] == fname for e in index):
            print(f"warning: duplicate name {meta['name']!r}; {src} overwrites the earlier one",
                  file=sys.stderr)
            index = [e for e in index if e["file"] != fname]
        shutil.copyfile(src, dest / fname)
        index.append({"name": meta["name"], "title": meta["title"], "family": meta["family"],
                      "file": fname})
    with open(dest / "index.json", "w", encoding="ascii") as f:
        json.dump(index, f, indent=2)
    print(f"bundled {len(index)} flight(s) into {dest}")


def main(argv=None):
    """Entry point for the flightreplay command."""
    ap = argparse.ArgumentParser(prog="flightreplay",
                                 description="Telemetry from SpaceX webcast overlays.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="video file to telemetry")
    p.add_argument("video")
    _add_common(p)
    p = sub.add_parser("from-strips", help="directory of strip images to telemetry")
    p.add_argument("strips_dir")
    _add_common(p)
    p = sub.add_parser("from-glyphs", help="glyphs.csv from an earlier run to telemetry (no footage needed)")
    p.add_argument("glyphs_csv")
    _add_common(p)
    p = sub.add_parser("bundle", help="collect telemetry.json files for the viewer")
    p.add_argument("outs", nargs="+", help="output directories (or telemetry.json paths)")
    p.add_argument("-o", "--out", required=True, help="viewer data directory")
    a = ap.parse_args(argv)
    if a.cmd == "bundle":
        _bundle(a.outs, a.out)
        return 0
    doc = run(video=a.video if a.cmd == "extract" else None,
              glyphs_csv=a.glyphs_csv if a.cmd == "from-glyphs" else None,
              strips_dir=a.strips_dir if a.cmd == "from-strips" else None,
              out_dir=a.out, t0=a.t0, t1=a.t1, family=a.family, name=a.name, title=a.title,
              site=a.site, azimuth=a.azimuth, keep_strips=a.keep_strips)
    _summary(doc)
    print(f"wrote {Path(a.out) / 'telemetry.json'}, telemetry.csv, chart.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())

```

=== SOURCE: data/launches.json ===
```json
{
 "_note": "Webcast sources (not redistributed). Strips were cut at 1 fps from the given video section; mission time comes from the overlay clock. Site and azimuth feed only the approximate ground track.",
 "f9a":   {"title": "Falcon 9 USSF-627 (Nov 11 2026)", "url": "https://www.youtube.com/watch?v=1jhH0mR5ICA", "site": "slc4e", "azimuth": 180, "azimuth_note": "assumed due south", "spacex_mission": "ussf627"},
 "f9b":   {"title": "Falcon 9 Starlink 15-18 (Oct 30 2026)", "url": "https://www.youtube.com/watch?v=OVOVtaf15eY", "site": "slc4e", "azimuth": 155.4, "azimuth_note": "from the published 70.0 deg inclination", "spacex_mission": "sl-15-18"},
 "nrol":  {"title": "Falcon 9 NROL-136 (Nov 22 2026)", "url": "https://www.youtube.com/watch?v=CjN4lPx7mD8", "site": "slc4e", "azimuth": 180, "azimuth_note": "assumed due south", "spacex_mission": "nrol136"},
 "old23": {"title": "Falcon 9 Starlink 6-13 (Sep 1 2023, older overlay)", "url": "https://www.youtube.com/watch?v=iFY7mtzsNKo", "site": "slc40", "azimuth": 56.4, "azimuth_note": "from the published 43.0 deg inclination, northeast branch", "spacex_mission": "sl-6-13"},
 "ss14":  {"title": "Starship Flight 14 (Sep 28 2026)", "url": "https://www.youtube.com/watch?v=bEQPaCNdD68", "site": "starbase", "azimuth": 97, "azimuth_note": "assumed", "spacex_mission": "starship-flight-14"},
 "ss15":  {"title": "Starship Flight 15 (Nov 13 2026)", "url": "https://www.youtube.com/watch?v=yJl5iujO76g", "site": "starbase", "azimuth": 97, "azimuth_note": "assumed", "spacex_mission": "starship-flight-15"}
}

```

Head of data/glyphs/f9b.glyphs.csv:
```
t,kind,cx,cy,text,value,min_score,n_glyphs,x,y,w,h
737,clock,0.5055,0.6071,000021,,0.973,6,868,110,205,35
744,gauge,0.3893,0.1143,,,0.36,1,743,14,9,20
752,gauge,0.0706,0.6119,0,0.0,0.985,1,126,115,19,27
755,gauge,0.8313,0.6143,1.0,1.0,0.968,3,1570,115,52,28
759,gauge,0.8313,0.6143,1.0,1.0,0.979,3,1570,115,52,28
763,gauge,0.432,0.6095,,,0.588,1,821,117,17,22
766,gauge,0.4987,0.219,,,0.156,1,946,32,23,28
771,gauge,0.1573,0.6119,0.2,0.2,0.986,3,275,115,54,27
776,gauge,0.0703,0.6143,212,212.0,0.989,3,103,115,64,28
781,gauge,0.0703,0.6143,302,302.0,0.969,3,103,115,64,28
786,gauge,0.0706,0.6119,400,400.0,0.97,3,103,115,65,27
790,gauge,0.8313,0.6143,1.6,1.6,0.982,3,1570,115,52,28
794,gauge,0.8313,0.6119,1.7,1.7,0.985,3,1570,115,52,27
798,gauge,0.8313,0.6143,1.7,1.7,0.97,3,1570,115,52,28
802,gauge,0.8313,0.6143,1.8,1.8,0.988,3,1570,115,52,28
807,clock,0.5057,0.6095,000048,,0.961,6,868,110,206,36
812,clock,0.5055,0.6095,000053,,0.981,6,868,110,205,36
817,clock,0.5055,0.6095,000058,,0.969,6,868,110,205,36
821,gauge,0.8313,0.6143,1.8,1.8,0.99,3,1570,115,52,28
```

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

from . import numeric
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
GATE_JITTER_S = 1.0     # gate allows one second of frame-timing jitter on every step (about 12 g on a 1 s step)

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
            d[i:j] = numeric.savgol_rate(y[i:j], w, SG_POLY, delta=1.0)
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
            coef = numeric.polyfit(x, w, 2)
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
    forward-gated continuity from a trusted anchor run (speed 6 g over dt plus one
    second of timing jitter, about 12 g on a 1 s step); leave-one-out
    local quadratic residual filter (tolerance widened near acceleration kinks).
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
        # 6 g gate on the 2023 webcast. The gate tolerates one second of timing jitter on every
        # step (round 2 director decision): restricting it to exactly repeated frames was tried
        # and failed on the 2023 webcast, whose lagging frames are not exact repeats. So a 1 s
        # step is effectively gated at about 12 g; this is documented in the README.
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
    slope = numeric.polyfit(c[idx] - c[ref], h[idx], 1)[0]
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
    v = out["speed_kmh"].to_numpy(float).copy()
    h = out["alt_km"].to_numpy(float).copy()
    # round 9: a frozen speed or altitude is not a measurement; nothing is derived from it
    for c, x in (("speed_status", v), ("alt_status", h)):
        if c in out:
            x[np.isin(out[c].to_numpy(object).astype(str), EXCLUDED_STATUS)] = np.nan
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


def _read_ok(d, name):
    """True where the status column is read (all True if absent)."""
    if name not in d:
        return np.ones(len(d), bool)
    return d[name].to_numpy(object).astype(str) == "read"


MAXQ_FILL_NOTE_S = 2  # round 15: filled samples this close to the peak window are noted (see events)
MAXQ_MARGIN_S = 10   # usable q samples must reach this far before and after the peak window
MAXQ_GAP_S = 2       # longest allowed step between consecutive usable q samples in that span
MAXQ_RULE = (f"also not reported unless usable q samples reach at least {MAXQ_MARGIN_S} s "
             "before the window start and after the window end with no gap longer than "
             f"{MAXQ_GAP_S} s between consecutive usable samples in that span, because the "
             "true peak may then lie in the missing data")


def maxq_coverage(tu, ta, tb):
    """None if the usable q sample times tu cover the peak window ta..tb well enough
    to trust it, else a short reason. Needs a sample at or before ta - MAXQ_MARGIN_S,
    one at or after tb + MAXQ_MARGIN_S, and no step longer than MAXQ_GAP_S between
    consecutive samples from the first of these to the second."""
    tu = np.asarray(tu, float)
    tu = np.unique(tu[np.isfinite(tu)])
    win = f"T+{ta:.0f}..{tb:.0f}"
    if not len(tu):
        return "no usable dynamic pressure samples"
    lo, hi = ta - MAXQ_MARGIN_S, tb + MAXQ_MARGIN_S
    if tu[0] > lo:
        return (f"usable data starts only {ta - tu[0]:.0f} s before the peak window ({win}); "
                f"{MAXQ_MARGIN_S} s are required, the true peak may lie before the data")
    if tu[-1] < hi:
        return (f"usable data ends only {tu[-1] - tb:.0f} s after the peak window ({win}); "
                f"{MAXQ_MARGIN_S} s are required, the true peak may lie after the data")
    s = tu[(tu >= tu[tu <= lo][-1]) & (tu <= tu[tu >= hi][0])]
    step = np.diff(s)
    if len(step) and step.max() > MAXQ_GAP_S:
        k = int(np.argmax(step))
        return (f"gap of {step[k]:.0f} s without usable samples (T+{s[k]:.0f}..{s[k + 1]:.0f}) "
                f"within {MAXQ_MARGIN_S} s of the peak window ({win}); the true peak may lie "
                "in the gap")
    return None


def _maxq_reason(mt, usable, fin_q, i, a, b):
    """None if the Max Q window a..b (peak index i) may be reported, else the reason."""
    if i is None:
        return "no usable dynamic pressure samples in T+0..150 s"
    ta, tb = float(mt[a]), float(mt[b])
    if a <= fin_q[0]:
        return (f"the peak window (T+{ta:.0f}..{tb:.0f}) starts at the first dynamic pressure "
                "sample; the true peak may lie before the data")
    return maxq_coverage(mt[usable], ta, tb)


# event support (coverage of each event by read samples) is in support.py since round 6


def _event(key, label, t, value, vehicle, method, nd=2):
    val = None if value is None or not np.isfinite(value) else round(float(value), nd)
    return {"key": key, "label": label, "t": int(t), "value": val, "vehicle": vehicle,
            "method": method}


def _sustained(pg, i, level, pr=None):
    """Median proper g over the SUSTAIN_S s before i above level. Round 12 (R12-2): with pr
    (step_proper_g), the same must hold for the step-robust proper g where it is known, so a
    powered phase is real only if the raw speed steps show it: a single in-limit step is spread
    by the SG_WIN smoothing over several samples of smoothed proper g, but it is one step, and
    the median step over the window does not see it."""
    w = pg[max(i - SUSTAIN_S, 0):i + 1]
    if not (np.isfinite(w).any() and np.nanmedian(w) > level):
        return False
    if pr is not None:
        r = pr[max(i - SUSTAIN_S, 0):i + 1]
        if np.isfinite(r).any() and not np.nanmedian(r) > level:
            return False
    return True


def step_proper_g(d):
    """Round 12 (R12-2): proper g from the median raw speed step: for each row, the median rate of
    the steps between consecutive READ speeds (at most GAP_S s apart) whose midpoints lie within
    SUPPORT_V_S s of it (at least 3 steps, else NaN), plus g sin(gamma). Robust to a single step,
    which the least squares smoothing spreads over SG_WIN samples."""
    n = 0 if d is None else len(d)
    out = np.full(n, np.nan)
    if n == 0 or "speed_status" not in d or "gamma_deg" not in d:
        return out
    mt, v = _col(d, "mt"), _col(d, "speed_kmh")
    gam = _col(d, "gamma_deg")
    k = np.flatnonzero((d["speed_status"].to_numpy(object).astype(str) == "read") & np.isfinite(v)
                       & np.isfinite(mt))
    if k.size < 4:
        return out
    a, b = k[:-1], k[1:]
    dt = mt[b] - mt[a]
    good = (dt > 0) & (dt <= GAP_S)
    mid = ((mt[a] + mt[b]) / 2.0)[good]
    rate = ((v[b] - v[a]) / np.where(dt > 0, dt, 1.0))[good]           # km/h per s
    for i in range(n):
        if not (np.isfinite(mt[i]) and np.isfinite(gam[i])):
            continue
        m = np.abs(mid - mt[i]) <= SUPPORT_V_S
        if m.sum() >= 3:
            out[i] = (float(np.median(rate[m])) / 3.6 + G0 * np.sin(np.radians(gam[i]))) / G0
    return out


# ---- round 9: implausible stillness (frozen or flickering overlay). Replaces the round 8
# exact-repeat rule (STALE_S = 10 s was longer than the 5 s SECO quiet window). Fable p20a,
# accepted as written; mark_frozen / frozen_of and their use are director glue.
STILL_S = 5          # s: shortest quiet span any detector uses (the SECO quiet window)
STILL_GAP_S = 2      # s: consecutive read samples further apart do not continue a run
STILL_V_KMH = 2.0    # km/h: one display step plus one step of flicker
A_V_KMS2 = 6 * 9.80665 / 1000.0   # km/s^2: 6 g, above any stage acceleration
GROUND_ALT_KM = 0.1   # km: a stage at rest on a pad or landing zone (the nrol booster after landing reads 0.1 km)
SLOPE_WIN_S = 6.0    # s: span used for the altitude rate before / after an altitude-still run
_EPS = 1e-9          # float tolerance on the altitude comparison (0.1 km steps are inexact)


def alt_step(hs):
    """Display step of a set of finite altitude readings: 1.0 if every value is an integer
    (within 1e-6), else 0.1. Empty input: 0.1."""
    hs = np.asarray(hs, dtype=float).ravel()
    hs = hs[np.isfinite(hs)]
    if hs.size == 0:
        return 0.1
    if np.all(np.abs(hs - np.round(hs)) <= 1e-6):
        return 1.0
    return 0.1


def _still_runs(t, x, tol):
    """Greedy still windows over considered samples (t ascending, x finite).
    Returns list of (first, last) positions (inclusive) into t/x."""
    runs = []
    m = len(t)
    p = 0
    while p < m:
        last = p
        lo = hi = x[p]
        while last + 1 < m:
            nxt = last + 1
            if t[nxt] - t[last] > STILL_GAP_S:
                break
            nlo = min(lo, x[nxt])
            nhi = max(hi, x[nxt])
            if nhi - nlo > tol:
                break
            lo, hi = nlo, nhi
            last = nxt
        if t[last] - t[p] >= STILL_S:
            runs.append((p, last))
            p = last + 1
        else:
            p += 1
    return runs


def _slope(t, x):
    """Least squares slope, or None if fewer than 2 samples with distinct t."""
    if len(t) < 2:
        return None
    dt = t - np.mean(t)
    den = float(np.sum(dt * dt))
    if not den > 0.0:
        return None
    return float(np.sum(dt * (x - np.mean(x))) / den)


RESUME_V_KMH = 2 * (STILL_V_KMH + 1)   # km/h: largest step out of a still run that a coast allows


def _resumes(tv, vv, b, mt, h, h_ok):
    """Director edit to p20a (round 9): a run with no altitude update is still genuine when the
    data continue right after it without a jump (a coast at the top of an arc or near circular
    orbit, at display resolution). A frozen display either ends the data (a frozen tail) or
    resumes with the change it hid (at least 21 km/h per second of a powered stage), so it
    does not continue: the next read speed must follow within STILL_GAP_S s and within
    RESUME_V_KMH of the run's last value, and the next read altitude (if any, within
    STILL_GAP_S s) within two display steps of the last one in the run."""
    c = b + 1
    if c >= len(tv) or tv[c] - tv[b] > STILL_GAP_S or abs(vv[c] - vv[b]) > RESUME_V_KMH:
        return False
    before = h_ok & (mt <= tv[b])
    after = h_ok & (mt > tv[b]) & (mt <= tv[b] + STILL_GAP_S)
    if before.any() and after.any():
        h0, h1 = h[np.flatnonzero(before)[-1]], h[np.flatnonzero(after)[0]]
        if abs(h1 - h0) > 2 * alt_step([h0, h1]) + 1e-9:
            return False
    return True


# ---- round 11: one rule for the freeze / flicker / creep class (R11-1, R11-1b, R11-5) ----
# A transition event is exact only when it is resolved on both sides by genuine read data. A
# run of read speeds that looks like a coast (a flat run) is evidence of a cutoff only when its
# far end is followed by read data that continue physically. Flat is decided by a least squares
# fit over the run, not by step size, so flicker of any amplitude around a flat mean counts.
FLAT_RATE_KMHS = SECO_LO * G0 * 3.6   # km/h per s: |fitted slope| below the SECO cutoff level
#                                       (0.25 g, about 8.8 km/h per s): no detector can tell such a
#                                       run from a coast, so it is treated as one
FLAT_RES_KMH = 50.0                   # km/h: largest residual about the fit (design choice: far
#                                       above any display flicker seen, far below the change one
#                                       second of a powered stage makes over a run)


def _fit(t, x):
    """(slope, max |residual|) of a least squares line through (t, x); (None, None) if fewer
    than 2 distinct t."""
    r = _slope(t, x)
    if r is None:
        return None, None
    res = x - (np.mean(x) + r * (t - np.mean(t)))
    return r, float(np.max(np.abs(res)))


def _is_flat(t, x):
    r, e = _fit(t, x)
    return r is not None and abs(r) <= FLAT_RATE_KMHS and e <= FLAT_RES_KMH


def _flat_runs(t, x, slot=None):
    """Round 12 (R12-1, exact): every maximal flat run of consecutive read speeds (steps of at
    most STILL_GAP_S s, one overlay slot), as (first, last) positions. Every window of STILL_S
    s or more is tested with _is_flat (not grown from a prefix, so flicker of any amplitude up to
    FLAT_RES_KMH is found wherever it starts); for each start the farthest flat end is kept, and
    windows that share a sample are merged."""
    m = len(t)
    t = np.asarray(t, float)
    x = np.asarray(x, float)
    seg = np.zeros(m, int)
    for k in range(1, m):
        brk = t[k] - t[k - 1] > STILL_GAP_S or (slot is not None and slot[k] != slot[k - 1])
        seg[k] = seg[k - 1] + (1 if brk else 0)
    iv = []
    for p in range(m):
        e = p
        while e + 1 < m and seg[e + 1] == seg[p]:
            e += 1
        if t[e] - t[p] < STILL_S:
            continue
        tt, xx = t[p:e + 1], x[p:e + 1]
        dt = tt - tt[0]
        # necessary condition: all values within the line +- FLAT_RES_KMH
        rng = np.maximum.accumulate(xx) - np.minimum.accumulate(xx)
        ok = rng <= FLAT_RATE_KMHS * dt + 2 * FLAT_RES_KMH + 1e-9
        L = int(np.flatnonzero(~ok)[0]) if (~ok).any() else len(xx)
        if L < 2 or dt[L - 1] < STILL_S:
            continue
        tt, xx, dt = tt[:L], xx[:L], dt[:L]
        nn = np.arange(1, L + 1, dtype=float)
        st, sx = np.cumsum(dt), np.cumsum(xx)
        stt, stx = np.cumsum(dt * dt), np.cumsum(dt * xx)
        mt_, mx_ = st / nn, sx / nn
        den = stt - nn * mt_ * mt_
        with np.errstate(invalid="ignore", divide="ignore"):
            slope = np.where(den > 0, (stx - nn * mt_ * mx_) / np.where(den > 0, den, 1.0), np.nan)
        cand = np.flatnonzero((dt >= STILL_S) & (np.abs(slope) <= FLAT_RATE_KMHS))
        best = None
        for q in cand[::-1]:
            res = xx[:q + 1] - (mx_[q] + slope[q] * (dt[:q + 1] - mt_[q]))
            if np.max(np.abs(res)) <= FLAT_RES_KMH:
                best = int(q)
                break
        if best is not None:
            iv.append((p, p + best))
    out = []
    for a, b in iv:                       # starts ascending: merge windows that share a sample
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _powered_through(t, x, a, b, slot=None):
    """Round 12 (R12-4): True if the read speeds just before the flat run a..b and just after it
    (least squares over SLOPE_WIN_S s, at least 3 samples on each side, same overlay slot) both
    change faster than FLAT_RATE_KMHS in the same direction: the run sits in powered (or steadily
    braking) flight, where a genuine flat phase must leave no hidden velocity (_continuous)."""
    def side(m):
        k = np.flatnonzero(m)
        if k.size < 3:
            return None
        return _slope(t[k], x[k])
    sl = np.ones(len(t), bool) if slot is None else (slot == slot[a])
    r_in = side(sl & (t >= t[a] - SLOPE_WIN_S) & (t < t[a]))
    sl = np.ones(len(t), bool) if slot is None else (slot == slot[b])
    r_out = side(sl & (t > t[b]) & (t <= t[b] + SLOPE_WIN_S))
    if r_in is None or r_out is None:
        return False
    return bool((r_in > FLAT_RATE_KMHS and r_out > FLAT_RATE_KMHS)
                or (r_in < -FLAT_RATE_KMHS and r_out < -FLAT_RATE_KMHS))


CONT_SKIP_S = 2.0     # s: samples this close after a flat run are skipped by _continuous (a
#                      display that resumes may ramp to the true value over a second or two)


CONT_MAX_S = 24.0      # s: latest start of the reference window after a flat run (round 13: a
                       # catch-up ramp of up to 20 s plus CONT_SKIP_S, rounded up to whole seconds)



def _reference(t, x, a, b, slot=None):
    """Round 13 (R13-2) reference scan, factored out in round 14 (R14-4): the reference window
    after the flat or still run a..b (see _continuous). Returns (kind, ref, s_ref, c): kind
    "short" (fewer than 3 samples from CONT_SKIP_S s on: nothing to judge), "none" (every window
    that can be compared is a catch-up ramp: no reference), or "ok" with ref = (slope,
    back-extrapolated level at t[b], start offset s_ref in s after t[b]); c is the last index of
    the contiguous same-slot data after the run."""
    n = len(t)
    sl = np.ones(n, bool) if slot is None else (slot == slot[b])
    # contiguous read data after the run on the same slot
    c = b
    while c + 1 < n and sl[c + 1] and t[c + 1] - t[c] <= STILL_GAP_S:
        c += 1
    t_end = t[c] if c > b else t[b]
    # direction the speed moved in before the run (powered or braking)
    k0 = np.flatnonzero(sl & (t >= t[a] - SLOPE_WIN_S) & (t < t[a]))
    r_in = _slope(t[k0], x[k0]) if k0.size >= 3 else None
    sgn = 1.0 if (r_in is None or r_in >= 0) else -1.0

    def win(s):
        k = np.flatnonzero(sl & (np.arange(n) > b) & (np.arange(n) <= c)
                           & (t >= t[b] + s) & (t <= t[b] + s + SLOPE_WIN_S))
        if k.size < 3 or t[k[-1]] - t[k[0]] < SLOPE_WIN_S - 1e-9:
            return None
        r = _slope(t[k], x[k])
        if r is None:
            return None
        return r, float(np.mean(x[k]) + r * (t[b] - np.mean(t[k]))), s

    first = win(CONT_SKIP_S)
    if first is None:
        # fewer than SLOPE_WIN_S s of data from CONT_SKIP_S s on: the round 12 short window
        k = np.flatnonzero(sl & (np.arange(n) > b) & (np.arange(n) <= c) & (t >= t[b] + CONT_SKIP_S))
        if k.size < 3:
            return "short", None, None, c
        r = _slope(t[k], x[k])
        if r is None:
            return "short", None, None, c
        first = (r, float(np.mean(x[k]) + r * (t[b] - np.mean(t[k]))), CONT_SKIP_S)
        ref = first
    else:
        ws = [first]
        s = CONT_SKIP_S + 1.0
        while s <= CONT_MAX_S:
            w = win(s)
            if w is None:
                break
            ws.append(w)
            s += 1.0
        ref = None
        if len(ws) == 1:
            ref = ws[0]
        else:
            for q in range(len(ws) - 1):
                later = min(sgn * w[0] for w in ws[q + 1:])
                if sgn * ws[q][0] <= later + FLAT_RATE_KMHS:
                    ref = ws[q]
                    break
        if ref is None:
            return "none", None, None, c
    return "ok", ref, ref[2], c


def _continuous(t, x, a, b, slot=None):
    """Round 12 (R12-4, trajectory continuity), round 13 (R13-2, reference beyond any catch-up
    ramp): a genuine flat phase leaves no hidden velocity behind it. Reference: a least squares
    line through SLOPE_WIN_S s of read speeds after the run (same overlay slot, contiguous read
    data at steps of at most STILL_GAP_S s, at least 3 samples), extrapolated back to the run's
    last time; it must land within FLAT_RES_KMH of the run's own fitted level there. A freeze
    hides the change the vehicle made meanwhile, so the trajectory after it sits off the flat
    level by about the hidden change, whether the display resumes with a jump or a ramp.
    Round 13: a smooth catch-up ramp points back to the frozen level, so the reference window is
    the first one, starting CONT_SKIP_S s after the run and moving on in 1 s steps up to
    CONT_MAX_S s, that is not a catch-up ramp. A window is a catch-up ramp when its slope is
    steeper, in the direction the speed moved before the run, than the slope of some later window
    (up to CONT_MAX_S s) by more than FLAT_RATE_KMHS (the 0.25 g flat-rate limit): the display
    is still catching up with the vehicle. If every window that can be compared is a ramp (the catch-up
    runs into a gap, an overlay switch or the end of the data), the run is not continuous (fail
    closed). True (nothing to judge here) when fewer than 3 samples follow 2 s after the run;
    the exit is then judged by _resolved."""
    kind, ref, s_ref, c = _reference(t, x, a, b, slot)
    if kind == "short":
        return True
    if kind == "none":
        return False
    n = len(t)
    back = ref[1]
    # the run's level at its end: its own line over its last STILL_S s (robust to flicker; a
    # merged run can be long and slowly curving, so its whole-run line is not its end level)
    e = np.flatnonzero((np.arange(n) >= a) & (np.arange(n) <= b) & (t >= t[b] - STILL_S))
    re = _slope(t[e], x[e])
    level = float(np.mean(x[e]) + (re or 0.0) * (t[b] - np.mean(t[e])))
    return abs(back - level) <= FLAT_RES_KMH


def _resolved(t, x, a, b, slot=None):
    """Round 11: True if the flat run a..b is followed by read data that continue physically:
    the next three read samples follow at steps of at most STILL_GAP_S s on the same overlay
    slot (no gap, no overlay switch, no data end), and the step out of the run is no catch-up
    jump: its rate lies within RESUME_V_KMH km/h per s of the range spanned by the run's fitted
    rate and the median rate of the steps after it (a genuine change of rate passes through
    intermediate rates; a frozen display that resumes shows the hidden change in one step)."""
    if b + 3 > len(t) - 1:
        return False
    for k in range(b + 1, b + 4):
        if t[k] - t[k - 1] > STILL_GAP_S or (slot is not None and slot[k] != slot[b]):
            return False
    r0 = (x[b + 1] - x[b]) / (t[b + 1] - t[b])
    rf = float(np.median([(x[k] - x[k - 1]) / (t[k] - t[k - 1]) for k in (b + 2, b + 3)]))
    rl = _slope(t[a:b + 1], x[a:b + 1])
    lo, hi = min(rl, rf) - RESUME_V_KMH, max(rl, rf) + RESUME_V_KMH
    return bool(lo <= r0 <= hi)


def _coast_confirmed(t0, t1, mean_v, slope_v, mt, h, h_ok):
    """Round 11 (physics): a flat run whose read altitude changes by at least two display steps
    and whose speed changes as a coast must (proper acceleration dv/dt + g dh/dt / v within
    SECO_LO g of zero) is a confirmed coast even if its far edge is unresolved: a frozen
    display freezes the altitude too. A coast that climbs or falls must change speed; a stage
    with zero acceleration over many seconds and no altitude change is not confirmed."""
    m = h_ok & (mt >= t0) & (mt <= t1)
    if m.sum() < 2:
        return False
    hs, ts = h[m], mt[m]
    if float(np.max(hs) - np.min(hs)) < 2 * alt_step(hs) - 1e-9:
        return False
    dh = _slope(ts, hs)
    if dh is None or not mean_v > 0:
        return False
    a_p = slope_v / 3.6 + G0 * dh * 1000.0 / (mean_v / 3.6)     # m/s^2
    return abs(a_p) <= SECO_LO * G0


def still_mask(mt, v, h, vread, hread, slot=None):
    """mt float seconds ascending; v km/h; h km (NaN allowed); vread, hread: the speed /
    altitude of the sample was READ. Returns (v_frozen, h_frozen). A: a run of read speeds
    within STILL_V_KMH for STILL_S s or more is frozen (all but its first sample) when no
    altitude shows a genuine update (fewer than 2 read altitudes, or none changes; both
    channels are then frozen) and the data do not continue right after it (_resumes) or when the altitude changes by more than a coast at that
    speed allows (speed frozen only). A vehicle on the ground is exempt. B: a run of exactly
    unchanged read altitudes for STILL_S s or more is frozen (all but its first sample) when
    the vertical rate just before or after it is too large to stop within STILL_S s at 6 g.
    C (round 11, replaces the round 10 step rule): a flat run of read speeds (_flat_runs: a
    least squares fit with |slope| <= FLAT_RATE_KMHS and residuals <= FLAT_RES_KMH, STILL_S s
    or more) is frozen (speed, all but its first sample) unless its far end is resolved by read
    data that continue physically (_resolved) or its own read altitude confirms a coast
    (_coast_confirmed). slot: optional overlay slot per sample; a slot change ends a run and
    leaves it unresolved."""
    mt = np.asarray(mt, dtype=float)
    v = np.asarray(v, dtype=float)
    h = np.asarray(h, dtype=float)
    vread = np.asarray(vread, dtype=bool)
    hread = np.asarray(hread, dtype=bool)
    slot = None if slot is None else np.asarray(slot, dtype=object).astype(str)
    n = len(mt)
    v_frozen = np.zeros(n, dtype=bool)
    h_frozen = np.zeros(n, dtype=bool)

    tfin = np.isfinite(mt)
    h_ok = hread & tfin & np.isfinite(h)
    v_ok = vread & tfin & np.isfinite(v)

    # ---- A. speed-still runs ----
    vi = np.nonzero(v_ok)[0]
    if vi.size:
        tv = mt[vi]
        vv = v[vi]
        for a, b in _still_runs(tv, vv, STILL_V_KMH):
            run = vi[a:b + 1]
            t0, t1 = tv[a], tv[b]
            rv = vv[a:b + 1]
            in_closed = h_ok & (mt >= t0) & (mt <= t1)
            hs = h[in_closed]
            if np.max(np.abs(rv)) <= STILL_V_KMH and (hs.size == 0 or np.all(hs <= GROUND_ALT_KM)):
                continue
            flat = hs.size < 2 or np.max(hs) == np.min(hs)
            if not flat:
                dh = float(np.max(hs) - np.min(hs))
                allow = (float(np.mean(rv)) / 3.6) * ((STILL_V_KMH + 1) / 3.6) / G0 / 1000.0 \
                    + alt_step(hs)
                if dh > allow + _EPS:
                    v_frozen[run[1:]] = True
                    continue
            # director edit: a consistent altitude step does not prove the speed live (a stage
            # near orbit under thrust gains about one altitude step in 5 s); every still run
            # must also be continued by the data right after it (_resumes)
            if not _resumes(tv, vv, b, mt, h, h_ok):
                v_frozen[run[1:]] = True
                if flat:
                    h_frozen[h_ok & (mt > t0) & (mt <= t1)] = True
        # ---- C. (round 11) unresolved flat runs ----
        for a, b in _flat_runs(tv, vv, None if slot is None else slot[vi]):
            hg = h[h_ok & (mt >= tv[a]) & (mt <= tv[b])]
            if np.max(np.abs(vv[a:b + 1])) <= STILL_V_KMH or (hg.size and np.all(hg <= GROUND_ALT_KM)):
                continue                                    # at rest on (or landing on) the ground
            if abs(vv[b]) <= STILL_V_KMH and hg.size and hg[-1] <= GROUND_ALT_KM:
                continue                                    # round 12: a run that ends at rest on the ground (a landing)
            sv = None if slot is None else slot[vi]
            if _resolved(tv, vv, a, b, sv) and (not _powered_through(tv, vv, a, b, sv)
                                                or _continuous(tv, vv, a, b, sv)):
                continue
            # round 12: judged on the later half of the run (the half that holds the unresolved
            # edge), since a merged exact window can start inside genuine climbing data
            e = a + int(np.searchsorted(tv[a:b + 1], 0.5 * (tv[a] + tv[b])))
            if _coast_confirmed(tv[e], tv[b], float(np.mean(vv[e:b + 1])),
                                _slope(tv[e:b + 1], vv[e:b + 1]), mt, h, h_ok):
                continue
            v_frozen[vi[a + 1:b + 1]] = True

    # ---- B. altitude-still runs ----
    hi = np.nonzero(h_ok)[0]
    if hi.size:
        th = mt[hi]
        hh = h[hi]
        for a, b in _still_runs(th, hh, 0.0):
            run = hi[a:b + 1]
            rh = hh[a:b + 1]
            if np.max(rh) <= GROUND_ALT_KM:
                continue
            step = alt_step(rh)
            ta, tb = th[a], th[b]
            m_in = (th >= ta - SLOPE_WIN_S) & (th <= ta)
            m_out = (th >= tb) & (th <= tb + SLOPE_WIN_S)
            r_in = _slope(th[m_in], hh[m_in])
            r_out = _slope(th[m_out], hh[m_out])
            limit = step / STILL_S + A_V_KMS2 * STILL_S / 2.0
            if any(r is not None and abs(r) > limit for r in (r_in, r_out)):
                h_frozen[run[1:]] = True

    return v_frozen, h_frozen


# ---- round 13 (R13-3): multi-frame speed offsets. A sample-to-sample step of read speed that
# the local acceleration trend cannot explain is a display discontinuity (a digit misread that
# persists, a temporary bump, an overlay offset). The trend is robust: the median step rate of up
# to STEP_TREND_N read steps on each side (same overlay slot, steps of at most STILL_GAP_S s),
# at least 2 on each side. A step is a discontinuity when it leaves the band spanned by the two
# trends (a genuine change of rate, such as MECO, passes through intermediate rates) by more than
# the frame-timing allowance: GATE_JITTER_S at each end of the step at the faster trend (each of
# the two restream frames can lag by up to a second, so a 1 s step may hold up to 3 s of change)
# plus RESUME_V_KMH (display step and flicker). The samples from a discontinuity up to the step that undoes it (a later discontinuity
# of the opposite sign on the same slot) or, if none does, to the end of that contiguous read
# data are not evidence: speed_status 'offset', excluded like frozen samples.
STEP_TREND_N = 3
# round 15 (cold critic C0-F3): the junction across a hole is judged like any other step, with the
# trends taken from the steps on both sides of it (a step across a hole of g s covers g s of
# motion, so the band and the allowance scale with dt as for any step). A hole longer than
# STEP_GAP_MAX_S, the window W within which the gate judges every event, ends the contiguous data
# as before; the offset persists past it by the existing rule.
STEP_GAP_MAX_S = 10


def step_mask(mt, v, vread, slot=None):
    """Round 13 (R13-3): bool array, True for read speed samples after an unexplained step (see
    above) until the step that undoes it or the end of the contiguous read data."""
    mt = np.asarray(mt, float)
    v = np.asarray(v, float)
    out = np.zeros(len(mt), bool)
    idx = np.flatnonzero(np.asarray(vread, bool) & np.isfinite(v))
    if idx.size < 2 * STEP_TREND_N + 1:
        return out
    # contiguous same-slot segments of read samples
    segs, cur = [], [idx[0]]
    for p, q in zip(idx[:-1], idx[1:]):
        if mt[q] - mt[p] > STEP_GAP_MAX_S or (slot is not None and slot[q] != slot[p]):
            segs.append(cur)
            cur = []
        cur.append(q)
    segs.append(cur)
    for sg in segs:
        sg = np.asarray(sg)
        if sg.size < 5:
            continue
        tt, xx = mt[sg], v[sg]
        dt = np.diff(tt)
        dv = np.diff(xx)
        rate = dv / dt
        isgap = dt > STILL_GAP_S                     # round 15: a short hole is a step too
        ng = np.flatnonzero(~isgap)                  # steps that carry a trend
        flags = []                                   # (step index k: between sg[k] and sg[k+1], sign)
        for k in range(len(dv)):
            j = int(np.searchsorted(ng, k))
            bef = rate[ng[max(0, j - STEP_TREND_N):j]]
            j2 = j + 1 if (j < len(ng) and ng[j] == k) else j
            aft = rate[ng[j2:j2 + STEP_TREND_N]]
            if bef.size < 2 or aft.size < 2:
                continue
            rb, ra = float(np.median(bef)), float(np.median(aft))
            lo, hi = min(rb, ra), max(rb, ra)
            allow = max(abs(rb), abs(ra)) * 2 * GATE_JITTER_S + RESUME_V_KMH
            if dv[k] > hi * dt[k] + allow:
                flags.append((k, 1))
            elif dv[k] < lo * dt[k] - allow:
                flags.append((k, -1))
        q = 0
        while q < len(flags):
            k, sgn = flags[q]
            end = len(sg)                           # exclusive
            for k2, s2 in flags[q + 1:]:
                if s2 == -sgn:
                    end = k2 + 1
                    break
            out[sg[k + 1:end]] = True
            if end == len(sg):
                # not undone in this contiguous data: the offset may persist across a gap, so
                # every later read sample on the same slot is not evidence either
                later = idx[mt[idx] > mt[sg[-1]]]
                if slot is not None:
                    later = later[slot[later] == slot[sg[-1]]]
                out[later] = True
            q2 = q + 1
            while q2 < len(flags) and flags[q2][0] < end - 1:
                q2 += 1
            if q2 < len(flags) and flags[q2][0] == end - 1:
                q2 += 1                              # the undoing step itself
            q = q2
    return out


# ---- round 14 (R14-4): recovery after a frozen run. A held display that resumes with a smooth
# catch-up shows a ramp that is no trajectory of the vehicle (a 26 km/h per s catch-up reads as a
# 0.7 g burn). The R13-2 reference scan (_reference) finds where the data rejoin a trajectory
# consistent with continuation: the first window after the run that is not a catch-up ramp. The
# read speeds between the end of the frozen run and the start of that window are recovery, not
# evidence: speed_status 'recovering', excluded like frozen samples. When no window qualifies
# (the catch-up runs into a gap, an overlay switch or the end of the data), every read sample of
# that contiguous data after the run is recovering (fail closed). When the first window already
# qualifies (no ramp to skip) or too few samples follow, nothing is marked.
EXCLUDED_STATUS = ("frozen", "offset", "recovering")


def recovery_mask(mt, v, vread, vfrozen, slot=None):
    """Round 14 (R14-4): bool array, True for the read speed samples after a frozen run up to the
    reference window that the data rejoin (see above). vread: the speed was READ before the
    frozen marks; vfrozen: still_mask's speed marks."""
    mt = np.asarray(mt, float)
    v = np.asarray(v, float)
    vfrozen = np.asarray(vfrozen, bool)
    out = np.zeros(len(mt), bool)
    vi = np.flatnonzero(np.asarray(vread, bool) & np.isfinite(v) & np.isfinite(mt))
    if vi.size < 3:
        return out
    tv, vv, fz = mt[vi], v[vi], vfrozen[vi]
    sv = None if slot is None else np.asarray(slot, dtype=object).astype(str)[vi]
    p = 0
    while p < len(vi):
        if not fz[p]:
            p += 1
            continue
        q = p
        while q + 1 < len(vi) and fz[q + 1]:
            q += 1
        a, b = max(p - 1, 0), q                     # the run starts one sample before its marks
        kind, ref, s_ref, c = _reference(tv, vv, a, b, sv)
        if kind == "none":
            hi = tv[c] + 1e-9
        elif kind == "ok" and s_ref > CONT_SKIP_S:
            hi = tv[b] + s_ref - 1e-9
        else:
            hi = None
        if hi is not None:
            pos = np.arange(b + 1, c + 1)
            pos = pos[(tv[pos] <= hi) & ~fz[pos]]
            out[vi[pos]] = True
        p = q + 1
    return out


def mark_frozen(d):
    """Director glue (round 9): run still_mask on the READ samples of a cleaned track and
    mark the implausibly still ones with status 'frozen' (speed and/or altitude). Frozen
    samples keep their value in telemetry.csv but are not read evidence: derived() leaves
    their acceleration, gamma, proper_g and q empty, so no detector, Max Q, end rule or
    window rule uses them, and downrange is not integrated over them. Returns d."""
    if d is None or len(d) == 0 or "speed_kmh" not in d or "speed_status" not in d:
        return d
    vread = d["speed_status"].to_numpy(object).astype(str) == "read"
    hread = (d["alt_status"].to_numpy(object).astype(str) == "read") if "alt_status" in d \
        else np.zeros(len(d), bool)
    h = _col(d, "alt_km") if "alt_km" in d else np.full(len(d), np.nan)
    slot = d["source_slot"].to_numpy(object) if "source_slot" in d else None
    vf, hf = still_mask(_col(d, "mt"), _col(d, "speed_kmh"), h, vread, hread, slot)
    if vf.any():
        d.loc[vf, "speed_status"] = "frozen"
    if hf.any():
        d.loc[hf, "alt_status"] = "frozen"
    # round 14 (R14-4): recovery after a frozen run
    rc = recovery_mask(_col(d, "mt"), _col(d, "speed_kmh"), vread, vf, slot)
    if rc.any():
        d.loc[rc, "speed_status"] = "recovering"
    # round 13 (R13-3): unexplained speed steps among the samples still read
    vread2 = d["speed_status"].to_numpy(object).astype(str) == "read"
    of = step_mask(_col(d, "mt"), _col(d, "speed_kmh"), vread2, slot)
    if of.any():
        d.loc[of, "speed_status"] = "offset"
    return d


def frozen_of(d):
    """Bool array over the rows of a track: speed or altitude marked 'frozen' (round 9)."""
    out = np.zeros(0 if d is None else len(d), bool)
    for c in ("speed_status", "alt_status"):
        if d is not None and c in d:
            out = out | (d[c].to_numpy(object).astype(str) == "frozen")
    return out



# ---- round 10 (director, N1): derived values are evidence only where their smoothing windows
# are fully covered by genuine read samples. accel_g uses a Savitzky-Golay window of SG_WIN s on
# the speed; gamma (and so proper_g and its gravity term) a window of ALT_RATE_WIN s on the
# altitude, then a centred mean over GAMMA_SMOOTH_S s. Near a gap, a frozen run or the end of the
# data those windows are one-sided fits (ng25 stage 2 T+519: -0.79 g where the speed steps give
# +0.17 g). A still run at the very end of the data, however short, cannot be told from a few
# copied strips (the still rule needs STILL_S s), so it is not genuine for this purpose.
SUPPORT_V_S = SG_WIN // 2                                  # 3 s each side
SUPPORT_H_S = ALT_RATE_WIN // 2 + GAMMA_SMOOTH_S // 2      # 14 s each side


def _covered(tg, t, half):
    """True if the genuine sample times tg (sorted) cover [t - half, t + half] with steps of at
    most GAP_S and reach within 1 s of both ends."""
    w = tg[(tg >= t - half - 1e-9) & (tg <= t + half + 1e-9)]
    if w.size == 0 or w[0] - (t - half) > 1.0 + 1e-9 or (t + half) - w[-1] > 1.0 + 1e-9:
        return False
    return bool(w.size == 1 or np.max(np.diff(w)) <= GAP_S)


def trailing_still(d):
    """Bool mask: the read speeds that end the data and stay within STILL_V_KMH of each other
    (at least two samples, steps of at most STILL_GAP_S), and every sample from the first of
    them on. Empty if the last read speeds change."""
    n = 0 if d is None else len(d)
    out = np.zeros(n, bool)
    if n == 0 or "speed_kmh" not in d or "speed_status" not in d:
        return out
    mt, v = _col(d, "mt"), _col(d, "speed_kmh")
    idx = np.flatnonzero((d["speed_status"].to_numpy(object).astype(str) == "read") & np.isfinite(v))
    if idx.size < 2:
        return out
    k = idx.size - 1
    lo = hi = v[idx[k]]
    while k > 0:
        a = idx[k - 1]
        if mt[idx[k]] - mt[a] > STILL_GAP_S or max(hi, v[a]) - min(lo, v[a]) > STILL_V_KMH:
            break
        lo, hi = min(lo, v[a]), max(hi, v[a])
        k -= 1
    if k == idx.size - 1:
        return out
    out[mt >= mt[idx[k]]] = True
    return out


def supported(d, alt=True):
    """Bool mask over the rows of a derived track (round 10): proper_g finite and its windows
    (speed +/- SUPPORT_V_S s, altitude +/- SUPPORT_H_S s) fully covered by genuine samples:
    speed READ, altitude read or model-filled, neither frozen, outside a trailing still run."""
    n = 0 if d is None else len(d)
    if n == 0 or "proper_g" not in d:
        return np.zeros(n, bool)
    mt = _col(d, "mt")
    tail = trailing_still(d)
    vs = d["speed_status"].to_numpy(object).astype(str) if "speed_status" in d else np.full(n, "")
    hs = d["alt_status"].to_numpy(object).astype(str) if "alt_status" in d else np.full(n, "")
    vg = (vs == "read") & np.isfinite(_col(d, "speed_kmh")) & ~tail
    hg = np.isin(hs, ("read", "filled")) & np.isfinite(_col(d, "alt_km")) & ~tail
    tv, th = np.sort(mt[vg]), np.sort(mt[hg])
    ok = vg & np.isfinite(_col(d, "proper_g"))
    for i in np.flatnonzero(ok):
        ok[i] = _covered(tv, mt[i], SUPPORT_V_S) and (not alt or _covered(th, mt[i], SUPPORT_H_S))
    return ok

def _detector_support(d):
    """The detectors' support mask (round 10): the speed window only (accel, the part of proper
    g that changes at a cutoff; the altitude enters through the slowly varying gravity term,
    and requiring its 14 s window withheld every Starship booster MECO, where the overlay drops
    the altitude from T+139). None for a frame without speed columns (proper-g-only unit
    fixtures): there is no read-speed information to judge support from."""
    if "speed_kmh" not in d or "speed_status" not in d:
        return None
    return supported(d, alt=False)


def usable(d, taint=()):
    """Samples a detector may decide from (director code, round 7): speed READ from the
    overlay, proper_g finite, and the frame not tainted (stage identity uncertain)."""
    mt = _col(d, "mt")
    ok = np.isfinite(_col(d, "proper_g"))
    if "speed_kmh" in d:
        ok &= np.isfinite(_col(d, "speed_kmh"))
    if "speed_status" in d:
        ok &= d["speed_status"].to_numpy(object).astype(str) == "read"
    if len(taint):
        ok &= ~np.isin(np.round(mt), np.asarray(sorted(taint), float))
    return ok


def _deciding(fn, pg, i):
    """Indices (into the walker's arrays) of the samples a walker's decision at i rests on
    (round 10): the event sample and the sample(s) that confirm it."""
    n = len(pg)
    if fn is walk_recovery:
        return list(range(i, min(i + SUSTAIN_S, n)))
    lo = MECO_LO if fn is walk_meco else SECO_LO
    j = next((k for k in range(i + 1, n) if pg[k] < lo), None)
    return [i] if j is None else [i, j]


def on_usable(fn, mt, pg, ok, *args, sup=None, pr=None):
    """Run a walker on the usable samples only (director code). An unusable sample is a
    missing sample: the walker stops only where consecutive usable samples are more than
    GAP_S apart, the same continuity rule the gate uses. The returned index refers to the
    full arrays again.

    Round 10 (N1, edge-local): with sup (the `supported` mask), the decision is withheld when
    any deciding sample (`_deciding`) has a smoothing window that is not fully covered by
    genuine read data, that is it touches a gap, a frozen run or the end of the data, where
    accel and proper g are one-sided fits. Away from such edges every sample is supported and
    nothing changes."""
    idx = np.flatnonzero(ok)
    kw = {} if pr is None else {"pr": pr[idx]}
    w = fn(mt[idx], pg[idx], np.ones(len(idx), bool), *args, **kw)
    if isinstance(w, dict) and w.get("i") is not None:
        if sup is not None:
            bad = [int(idx[k]) for k in _deciding(fn, pg[idx], w["i"]) if not sup[idx[k]]]
            if bad:
                w["i"] = None
                w["reason"] = ("deciding sample(s) at T+%s have smoothing windows not covered by "
                               "genuine read data (gap, frozen run or end of data nearby), so "
                               "their proper g is a one-sided fit"
                               % ", ".join("%g" % mt[k] for k in bad))
                return w
        w["i"] = int(idx[w["i"]])
    return w


def meco_walk(d, limit=None, taint=()):
    """walk_meco on a derived track: dict(t, reason, last_thrust_t) (t None if undecided)."""
    mt, pg = _col(d, "mt"), _col(d, "proper_g")
    w = on_usable(walk_meco, mt, pg, usable(d, taint), MECO_FALLBACK_LIMIT_S if limit is None else limit,
                  pr=step_proper_g(d),
                  sup=_detector_support(d))
    w["t"] = None if w["i"] is None else int(mt[w["i"]])
    return w


def find_meco(d, limit=None, taint=()):
    """Mission second of MECO from the proper_g of a derived track, or None (undecided)."""
    return meco_walk(d, limit, taint)["t"]


# ---- round 7 walkers (Fable p18a): decide only from usable samples, never fall back

GAP_S = 2


def _gap_reason(mt, ok, k):
    """Text naming the gap around index k: from the last ok sample before k to
    the next ok sample at or after k (k itself when the gap is a time step)."""
    before = np.flatnonzero(ok[:k])
    after = k + np.flatnonzero(ok[k:])
    a = "%g" % mt[before[-1]] if len(before) else "start"
    b = "%g" % mt[after[0]] if len(after) else "end"
    return "gap or unusable sample at T+%s..%s s" % (a, b)


def _broken(mt, ok, k):
    """True if sample k is not ok or lies more than GAP_S after sample k - 1."""
    return bool(not ok[k] or (k > 0 and mt[k] - mt[k - 1] > GAP_S))


def walk_meco(mt, pg, ok, limit, pr=None):
    """Walk forward from MECO_MIN_S to limit and return the first thrust cutoff
    (sustained > MECO_HI, then < MECO_LO within MECO_WITHIN_S) as
    dict(i, reason, last_thrust_t). Stops undecided at the first gap or
    unusable sample; never falls back to another candidate."""
    res = dict(i=None, reason=None, last_thrust_t=None)
    n = len(mt)
    late = np.flatnonzero(mt >= MECO_MIN_S)
    if not len(late) or mt[late[0]] > limit:
        res["reason"] = "no usable data after T+%g s" % MECO_MIN_S
        return res
    start = int(late[0])
    if mt[start] - MECO_MIN_S > GAP_S:  # the cutoff could hide before the first sample
        res["reason"] = _gap_reason(mt, ok, start)
        return res
    i = start
    while i < n and mt[i] <= limit:
        if not ok[i] or (i > start and mt[i] - mt[i - 1] > GAP_S):
            res["reason"] = _gap_reason(mt, ok, i)
            return res
        if pg[i] > MECO_HI and _sustained(pg, i, MECO_HI, pr):
            res["last_thrust_t"] = float(mt[i])
            j = i + 1
            while j < n and mt[j] <= mt[i] + MECO_WITHIN_S:
                if _broken(mt, ok, j):
                    res["reason"] = _gap_reason(mt, ok, j)
                    return res
                if pg[j] < MECO_LO:
                    hi = np.flatnonzero(pg[i:j] > MECO_HI)
                    res["i"] = int(i + hi[-1])
                    return res
                j += 1
        i += 1
    res["reason"] = "no thrust cutoff found up to T+%g s" % limit
    return res


def walk_recovery(mt, pg, ok, t0, need_dip, within=None):
    """First sample after t0 with proper g above RECOVER_G that stays above it
    for SUSTAIN_S samples (with need_dip only after a sample below RECOVER_G),
    as dict(i, reason). Undecided at the first gap or unusable sample."""
    n = len(mt)
    sel = mt > t0
    if within is not None:
        sel &= mt <= t0 + within
    idx = np.flatnonzero(sel)
    if not len(idx):
        return dict(i=None, reason="no usable data after T+%g s" % t0)
    first = int(idx[0])
    if mt[first] - t0 > GAP_S:
        return dict(i=None, reason="no usable data from T+%g to T+%g s" % (t0, mt[first]))
    armed = not need_dip
    for i in map(int, idx):
        if not ok[i] or (i > first and mt[i] - mt[i - 1] > GAP_S):
            return dict(i=None, reason=_gap_reason(mt, ok, i))
        if not armed:
            armed = bool(pg[i] < RECOVER_G)
            continue
        if not pg[i] > RECOVER_G:
            continue
        held = True
        for k in range(i + 1, i + SUSTAIN_S):
            if k >= n:  # data ends before the recovery can be confirmed
                held = False
                break
            if _broken(mt, ok, k):
                return dict(i=None, reason=_gap_reason(mt, ok, k))
            if pg[k] <= RECOVER_G:
                held = False
                break
        if held:
            return dict(i=i, reason=None)
    return dict(i=None, reason="no recovery found")


def _seco_candidate(mt, p, pr=None):
    """Candidate index as in the old _find_seco, on proper g masked to ok samples."""
    fin = np.flatnonzero(np.isfinite(p))
    if not len(fin):
        return None
    end = int(fin[-1]) + 1
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero((mt > SECO_AFTER_S) & (p > SECO_HI))[::-1]:
            if not _sustained(p, i, SECO_HI, pr):
                continue
            for j in range(i + 1, min(i + 1 + SECO_LAG_S, end)):
                w = p[j:min(j + SECO_QUIET_S, end)]
                if not (w[0] < SECO_LO) or np.any(w >= SECO_LO):
                    continue
                if len(w) == SECO_QUIET_S and np.isfinite(w).sum() >= SECO_QUIET_S - 1:
                    return int(i)
                if SECO_QUIET_END_S <= len(w) < SECO_QUIET_S and np.isfinite(w).all():
                    return int(i)
    return None


def walk_seco(mt, pg, ok, pr=None):
    """SECO candidate found from the end using ok samples only, as
    dict(i, reason). Undecided if any sample from the candidate to the end of
    the track is unusable or follows a gap (a later burn could hide there)."""
    i = _seco_candidate(mt, np.where(ok, pg, np.nan), pr)
    if i is None:
        return dict(i=None, reason="no SECO candidate found")
    for k in range(i + 1, len(mt)):
        if _broken(mt, ok, k):
            return dict(i=None, reason=_gap_reason(mt, ok, k))
    return dict(i=i, reason=None)


def boostback_decided(mt, ok, meco_t, t_end):
    """None if the boostback window (meco_t + BOOST_AFTER_S .. t_end + SUSTAIN_S)
    is covered by ok samples without gaps, else the reason naming the gap."""
    a = meco_t + BOOST_AFTER_S
    idx = np.flatnonzero((mt >= a) & (mt <= t_end + SUSTAIN_S))
    if not len(idx):
        return "no usable data from T+%g to T+%g s" % (a, t_end + SUSTAIN_S)
    first = int(idx[0])
    if mt[first] - a > GAP_S:
        return _gap_reason(mt, ok, first)
    for k in map(int, idx):
        if not ok[k] or (k > first and mt[k] - mt[k - 1] > GAP_S):
            return _gap_reason(mt, ok, k)
    return None


def _peak_window(q, m, frac=0.99):
    """(i_peak, a, b): argmax of q over mask m and the inclusive index range of the
    contiguous masked window around it where q >= frac * peak."""
    i = int(np.flatnonzero(m)[np.argmax(q[m])])
    thr = frac * q[i]
    a = b = i
    while a > 0 and m[a - 1] and q[a - 1] >= thr:
        a -= 1
    while b < len(q) - 1 and m[b + 1] and q[b + 1] >= thr:
        b += 1
    return i, a, b


def events(tracks, family, notes=None, taint=(), undecided=None):
    """Flight events from derived tracks: list of {key, label, t, value, vehicle, method}.

    value: max_q in kPa; meco, stage_sep, ses1, seco, peak_speed in km/h; apogee
    in km. max_q also has "window": [t_start, t_end], the contiguous run of usable
    samples around the peak where q is within 1 percent of the peak (a sample within
    1 percent beyond a dip below 99 percent is outside it); its t is the window midpoint and its value is the maximum
    of q inside the window ("value_is": "window maximum"), which need not occur at
    t. A MECO time in attrs["meco_t"] of the first-stage track (set by the pipeline
    from the untrimmed stack readings) takes precedence over detection. Only events
    actually found are returned, sorted by t. max_q is omitted when the q samples
    do not cover the peak window (see maxq_coverage); if notes is a list, a
    "Max Q not reported: <reason>" string is appended to it in that case."""
    first, second = FAMILY_TRACKS[family]
    und = undecided if undecided is not None else {}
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
    fin_q = np.flatnonzero(np.isfinite(q))
    i, a, b = _peak_window(q, m) if m.any() else (None, None, None)
    # a window that touches the first q sample, sits within MAXQ_MARGIN_S of either
    # end of the usable data, or has a gap longer than MAXQ_GAP_S nearby may hide
    # the true peak: no max_q event then, and the reason goes to notes
    q_ok = np.asarray(np.isfinite(q) & _status_ok(d, "speed_status")
                      & _status_ok(d, "alt_status"), bool)
    why = _maxq_reason(mt, q_ok, fin_q, i, a, b)
    if why is not None and notes is not None:
        notes.append("Max Q not reported: " + why)
    if why is None and notes is not None:
        # round 15 (cold critic C0-F2): interpolated samples count as usable (README), so a
        # hole of up to the fill limit at the peak is bridged; say so, with the possible shift
        near = (mt >= mt[a] - MAXQ_FILL_NOTE_S) & (mt <= mt[b] + MAXQ_FILL_NOTE_S)
        nf = int((near & ~(_read_ok(d, "speed_status") & _read_ok(d, "alt_status"))
                  & np.isfinite(q)).sum())
        if nf:
            notes.append("Max Q uses %d interpolated (filled or modelled) speed or altitude sample%s "
                         "at or within %d s of its peak window (T+%d..%d); the value can be off by "
                         "about 2 percent" % (nf, "" if nf == 1 else "s", MAXQ_FILL_NOTE_S,
                                              int(mt[a]), int(mt[b])))
    if why is None:
        t_mid = int(np.floor(0.5 * (mt[a] + mt[b]) + 0.5))
        e = _event("max_q", "Max Q (window midpoint)", t_mid, q[i], lead,
                   "midpoint (rounded half up to a whole second) of the contiguous window "
                   "around the q_kpa peak where q is at "
                   "least 99 percent of the peak, in T+0..150 s where speed and altitude are "
                   "both read or filled (USSA76, no wind); q is flat near its peak so the "
                   "argmax time is ill-defined; value is the peak in kPa (the maximum inside "
                   "the window, not the value at the midpoint); not reported when the "
                   "window touches the first q sample of the track, because the peak may "
                   "then lie before the data; " + MAXQ_RULE)
        e["value_is"] = "window maximum"
        e["window"] = [int(mt[a]), int(mt[b])]
        ev.append(e)
    meco_t = None
    if first in tracks:
        d = tracks[first]
        meco_t = d.attrs.get("meco_t")
        if meco_t is None and "meco_reason" in d.attrs:   # the pipeline walked it: no re-detection
            und["meco"] = d.attrs["meco_reason"]
        elif meco_t is None:
            w = meco_walk(d, sep + 10 if sep is not None else None, taint)
            meco_t = w["t"]
            if meco_t is None:
                und["meco"] = w["reason"]
        if meco_t is not None:
            ev.append(_event("meco", "MECO", meco_t, _at(d, "speed_kmh", meco_t), first,
                             "first sustained proper_g > 1.2 followed within 5 s by < 0.6 at or "
                             "after T+90 s (last sample above 1.2); value km/h", 1))
    if family == "starship":
        if meco_t is not None and second in tracks:
            d = tracks[second]
            mt, pg = _col(d, "mt"), _col(d, "proper_g")
            w = on_usable(walk_recovery, mt, pg, usable(d, taint), meco_t, True, HOT_STAGE_WITHIN_S,
                          sup=_detector_support(d))
            i = w["i"]
            if i is None:
                und["stage_sep"] = w["reason"]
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
            w = on_usable(walk_recovery, mt, pg, usable(d, taint), meco_t + STACK_KEEP_S, False,
                          sup=_detector_support(d))
            i = w["i"]
            if i is None:
                und["ses1"] = w["reason"]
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
        pr = step_proper_g(d)
        w = on_usable(walk_seco, mt, pg, usable(d, taint), sup=_detector_support(d), pr=pr)
        i = w["i"]
        if i is None:
            und["seco"] = w["reason"]
            # director edit: say when a cutoff is visible only with unusable samples
            fin = np.isfinite(pg)
            w_all = on_usable(walk_seco, mt, pg, fin, pr=pr) if fin.any() else {"i": None}
            if w["reason"] == "no SECO candidate found" and w_all.get("i") is not None:
                und["seco"] = (f"the cutoff near T+{int(mt[w_all['i']])} is seen only in samples "
                               "that are not read, are frozen (implausibly still) or are of uncertain stage identity")
        if i is not None:
            ev.append(_event("seco", "SECO", mt[i], _col(d, "speed_kmh")[i], second,
                             "last sustained proper_g > 0.6 after T+300 s followed by at least "
                             "5 s < 0.25 (or at least 3 s to end of data); value km/h", 1))
    for name, d in tracks.items():
        mt, v, h = _col(d, "mt"), _col(d, "speed_kmh").copy(), _col(d, "alt_km").copy()
        # round 10 (O3): frozen samples are not read evidence, so no extreme is placed on one
        for c, x in (("speed_status", v), ("alt_status", h)):
            if c in d:
                x[np.isin(d[c].to_numpy(object).astype(str), EXCLUDED_STATUS)] = np.nan
        if np.isfinite(v).any():
            i = int(np.nanargmax(v))
            ev.append(_event("peak_speed", f"Peak speed ({name})", mt[i], v[i], name,
                             "maximum cleaned speed; value km/h", 1))
        fin = np.flatnonzero(np.isfinite(h))
        if len(fin) > 12:
            hmax = np.nanmax(h)
            i = int(np.median(np.flatnonzero(h == hmax)))
            st = d["alt_status"].to_numpy()[i] if "alt_status" in d else "read"
            if fin[0] + 5 < i < fin[-1] - 5 and h[fin[-1]] <= hmax - 1.0:
                ev.append(_event("apogee", f"Apogee ({name})", mt[i], hmax, name,
                                 f"altitude maximum inside data (alt_status {st}); value km"))
            elif i > fin[0] + 5:
                # round 10 (O4): the data end before the altitude falls away from its maximum;
                # the largest value is still an event, and the gate's end rule makes it an at
                # least bound (listed), instead of the apogee vanishing from the output
                ev.append(_event("apogee", f"Apogee ({name})", mt[i], hmax, name,
                                 f"largest altitude, at or near the end of data (alt_status {st}); value km"))
    return sorted(ev, key=lambda e: e["t"])

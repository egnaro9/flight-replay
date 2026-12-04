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


EVENT_MARGIN_S = 10   # peak speed / apogee: own-track usable data must reach this far on both sides
EVENT_EDGE_S = 2      # transition events (MECO, SECO, separation, SES-1, boostback): stream data this far on both sides
EVENT_GAP_S = 2       # longest allowed step between consecutive usable samples in that span
TRANSITION_KEYS = ("meco", "seco", "stage_sep", "ses1", "boostback_start", "boostback_end")
EXTREME_EDGE_FRAC = 0.05   # a gap whose edge value is within 5 percent of a reported maximum may hide the true maximum


def _coverage_reason(times, t, before=EVENT_MARGIN_S, after=EVENT_MARGIN_S):
    """Return None if times cover t with margin and no gaps, else a reason string."""
    times = np.asarray(times, dtype=float)
    if times.size == 0:
        return "no usable data"
    lo = t - before
    hi = t + after
    margin = max(before, after)
    first = times[0]
    last = times[-1]
    if last < hi:
        if last < t:
            return "data ends %d s before the event" % int(round(t - last))
        return "data ends %d s after the event" % int(round(last - t))
    if first > lo:
        if first > t:
            return "data starts %d s after the event" % int(round(first - t))
        return "data starts %d s before the event" % int(round(t - first))
    i0 = int(np.searchsorted(times, lo, side="right")) - 1
    i1 = int(np.searchsorted(times, hi, side="left"))
    span = times[i0:i1 + 1]
    steps = np.diff(span)
    bad = np.nonzero(steps > EVENT_GAP_S)[0]
    if bad.size:
        j = int(bad[0])
        a = span[j]
        b = span[j + 1]
        return "gap of %d s without data (T+%d..%d) within %d s of the event" % (
            int(round(b - a)), int(round(a)), int(round(b)), margin)
    return None


def event_coverage(events, tracks):
    """Split events into (kept, withheld) based on data coverage around each event."""
    stream_parts = []
    for d in tracks.values():
        if d is None or len(d) == 0:
            continue
        mt = _col(d, "mt")
        sp = _col(d, "speed_kmh")
        al = _col(d, "alt_km")
        ok = (np.isfinite(sp) & _status_ok(d, "speed_status")) | (np.isfinite(al) & _status_ok(d, "alt_status"))
        ok = ok & np.isfinite(mt)
        stream_parts.append(mt[ok])
    if stream_parts:
        stream = np.unique(np.concatenate(stream_parts))
    else:
        stream = np.array([], dtype=float)

    quantities = {"peak_speed": ("speed_kmh", "speed_status"), "apogee": ("alt_km", "alt_status")}
    seco_after = {}
    for ev in events:
        if ev.get("key") == "seco" and ev.get("t") is not None:
            r = _coverage_reason(stream, float(ev["t"]), EVENT_EDGE_S, EVENT_EDGE_S)
            if r is None:
                seco_after[ev.get("vehicle")] = float(ev["t"])
    kept = []
    withheld = []
    for ev in events:
        key = ev.get("key")
        if key in ("liftoff", "max_q"):
            kept.append(ev)
            continue
        t = ev.get("t")
        reason = None
        try:
            t = float(t)
            if not np.isfinite(t):
                reason = "event time unknown"
        except (TypeError, ValueError):
            reason = "event time unknown"
        if reason is None and key in TRANSITION_KEYS:
            reason = _coverage_reason(stream, t, EVENT_EDGE_S, EVENT_EDGE_S)
        if reason is None and key in quantities:
            col, status = quantities[key]
            d = tracks.get(ev.get("vehicle"))
            if d is None or len(d) == 0:
                reason = "own track: no usable data"
            else:
                mt = _col(d, "mt")
                v = _col(d, col)
                ok = np.isfinite(v) & _status_ok(d, status) & np.isfinite(mt)
                tm = mt[ok]
                vals = v[ok]
                order = np.argsort(tm, kind="stable")
                tm = tm[order]
                vals = vals[order]
                after = EVENT_MARGIN_S
                if key == "peak_speed" and ev.get("vehicle") in seco_after:
                    # speed after a confirmed cutoff on this vehicle is a coast: no data needed after
                    if seco_after[ev.get("vehicle")] <= t:
                        after = 0
                r = _coverage_reason(tm, t, EVENT_MARGIN_S, after)
                if r is not None:
                    reason = "own track: " + r
                else:
                    try:
                        value = float(ev.get("value"))
                    except (TypeError, ValueError):
                        value = float("nan")
                    if np.isfinite(value):
                        thresh = (1.0 - EXTREME_EDGE_FRAC) * value
                        steps = np.diff(tm)
                        for j in np.nonzero(steps > EVENT_GAP_S)[0]:
                            j = int(j)
                            if vals[j] >= thresh or vals[j + 1] >= thresh:
                                reason = ("gap of %d s (T+%d..%d) next to values within 5 percent "
                                          "of the maximum; the true maximum may lie in the gap") % (
                                    int(round(tm[j + 1] - tm[j])), int(round(tm[j])),
                                    int(round(tm[j + 1])))
                                break
        if reason is None:
            kept.append(ev)
        elif key in quantities and ev.get("value") is not None:
            # an extreme next to missing data: keep it only as a lower bound, never as exact
            b = dict(ev)
            b["bound"] = "lower"
            b["label"] = "%s, at least" % ev.get("label")
            b["bound_reason"] = reason
            b["method"] = (ev.get("method") or "") + ("; LOWER BOUND: largest value in the data, "
                           "the true maximum and its time may lie in missing data (%s)" % reason)
            kept.append(b)
            withheld.append({"key": key, "label": ev.get("label"), "t": ev.get("t"),
                             "vehicle": ev.get("vehicle"), "reason": reason, "bound": "lower"})
        else:
            withheld.append({
                "key": key,
                "label": ev.get("label"),
                "t": ev.get("t"),
                "vehicle": ev.get("vehicle"),
                "reason": reason,
            })
    return kept, withheld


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


def events(tracks, family, notes=None):
    """Flight events from derived tracks: list of {key, label, t, value, vehicle, method}.

    value: max_q in kPa; meco, stage_sep, ses1, seco, peak_speed in km/h; apogee
    in km. max_q also has "window": [t_start, t_end], the span where q is within 1
    percent of the peak; its t is the window midpoint and its value is the maximum
    of q inside the window ("value_is": "window maximum"), which need not occur at
    t. A MECO time in attrs["meco_t"] of the first-stage track (set by the pipeline
    from the untrimmed stack readings) takes precedence over detection. Only events
    actually found are returned, sorted by t. max_q is omitted when the q samples
    do not cover the peak window (see maxq_coverage); if notes is a list, a
    "Max Q not reported: <reason>" string is appended to it in that case."""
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
    fin_q = np.flatnonzero(np.isfinite(q))
    i, a, b = _peak_window(q, m) if m.any() else (None, None, None)
    # a window that touches the first q sample, sits within MAXQ_MARGIN_S of either
    # end of the usable data, or has a gap longer than MAXQ_GAP_S nearby may hide
    # the true peak: no max_q event then, and the reason goes to notes
    usable = np.asarray(np.isfinite(q) & _status_ok(d, "speed_status")
                        & _status_ok(d, "alt_status"), bool)
    why = _maxq_reason(mt, usable, fin_q, i, a, b)
    if why is not None and notes is not None:
        notes.append("Max Q not reported: " + why)
    if why is None:
        t_mid = int(np.floor(0.5 * (mt[a] + mt[b]) + 0.5))
        e = _event("max_q", "Max Q (window midpoint)", t_mid, q[i], lead,
                   "midpoint of the contiguous window around the q_kpa peak where q is at "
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

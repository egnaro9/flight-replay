```python
import numpy as np

STILL_S = 5          # s: shortest quiet span any detector uses (the SECO quiet window)
STILL_GAP_S = 2      # s: consecutive read samples further apart do not continue a run
STILL_V_KMH = 2.0    # km/h: one display step plus one step of flicker
A_V_KMS2 = 6 * 9.80665 / 1000.0   # km/s^2: 6 g, above any stage acceleration
GROUND_ALT_KM = 0.05
G0 = 9.80665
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


def still_mask(mt, v, h, vread, hread):
    mt = np.asarray(mt, dtype=float)
    v = np.asarray(v, dtype=float)
    h = np.asarray(h, dtype=float)
    vread = np.asarray(vread, dtype=bool)
    hread = np.asarray(hread, dtype=bool)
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
            if hs.size < 2 or np.max(hs) == np.min(hs):
                v_frozen[run[1:]] = True
                h_frozen[h_ok & (mt > t0) & (mt <= t1)] = True
            else:
                dh = float(np.max(hs) - np.min(hs))
                allow = (float(np.mean(rv)) / 3.6) * ((STILL_V_KMH + 1) / 3.6) / G0 / 1000.0 \
                    + alt_step(hs)
                if dh > allow + _EPS:
                    v_frozen[run[1:]] = True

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
```
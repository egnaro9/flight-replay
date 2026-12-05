```python
import numpy as np

STALE_S = 10      # s: a run of identical (speed, altitude) readings at least this long is stale
STALE_GAP_S = 2   # s: consecutive read samples further apart than this do not continue a run
GROUND_ALT_KM = 0.05  # km: v == 0 at or below this altitude is a vehicle standing on the ground


def stale_mask(mt, v, h, read):
    """Return a bool array, True for stale (frozen-overlay) samples.

    Only read samples with finite mt and finite v are considered, in time order.
    Two consecutive such samples a, b are a repeat if mt[b] - mt[a] <= STALE_GAP_S,
    v[a] == v[b], and the altitudes are equal when both are finite. A maximal chain
    of repeats is a run; if it lasts >= STALE_S, every sample but the first is stale,
    unless the run is a vehicle on the ground (v == 0 and h non-finite or <= 0.05).
    """
    mt = np.asarray(mt, dtype=float)
    v = np.asarray(v, dtype=float)
    h = np.asarray(h, dtype=float)
    read = np.asarray(read).astype(bool)

    n = mt.shape[0]
    stale = np.zeros(n, dtype=bool)

    idx = np.flatnonzero(read & np.isfinite(mt) & np.isfinite(v))
    if idx.size < 2:
        return stale
    # mt is ascending already; the stable sort only guards the time order.
    idx = idx[np.argsort(mt[idx], kind="stable")]

    a = idx[:-1]
    b = idx[1:]
    ha = h[a]
    hb = h[b]
    both_finite = np.isfinite(ha) & np.isfinite(hb)
    with np.errstate(invalid="ignore"):
        alt_equal = ~both_finite | (ha == hb)
        repeat = ((mt[b] - mt[a]) <= STALE_GAP_S) & (v[a] == v[b]) & alt_equal

    m = idx.size
    start = 0
    while start < m - 1:
        if not repeat[start]:
            start += 1
            continue
        end = start
        while end < m - 1 and repeat[end]:
            end += 1
        run = idx[start:end + 1]
        if mt[run[-1]] - mt[run[0]] >= STALE_S:
            hr = h[run]
            with np.errstate(invalid="ignore"):
                on_ground = (v[run[0]] == 0) and bool(
                    np.all(~np.isfinite(hr) | (hr <= GROUND_ALT_KM))
                )
            if not on_ground:
                stale[run[1:]] = True
        start = end

    return stale
```
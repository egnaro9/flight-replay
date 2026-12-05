```python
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


def walk_meco(mt, pg, ok, limit):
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
        if pg[i] > MECO_HI and _sustained(pg, i, MECO_HI):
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


def _seco_candidate(mt, p):
    """Candidate index as in the old _find_seco, on proper g masked to ok samples."""
    fin = np.flatnonzero(np.isfinite(p))
    if not len(fin):
        return None
    end = int(fin[-1]) + 1
    with np.errstate(invalid="ignore"):
        for i in np.flatnonzero((mt > SECO_AFTER_S) & (p > SECO_HI))[::-1]:
            if not _sustained(p, i, SECO_HI):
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


def walk_seco(mt, pg, ok):
    """SECO candidate found from the end using ok samples only, as
    dict(i, reason). Undecided if any sample from the candidate to the end of
    the track is unusable or follows a gap (a later burn could hide there)."""
    i = _seco_candidate(mt, np.where(ok, pg, np.nan))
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
```
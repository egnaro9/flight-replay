```python
A_MAX_KMH_S = 212.0   # 6 g: no stage changes speed faster (km/h per s)
JITTER_S = 1.0        # frame timing jitter allowance (s), as in the cleaning gate
H_TOL_KM = 0.1        # altitude display resolution (km)


def plausible(prev, t, v, h):
    """True if the sample (t, v km/h, h km) can physically follow prev.

    prev is None or (t0, v0, h0), the stage's last ACCEPTED sample (v0/h0 may be
    NaN). The speed may change by at most A_MAX_KMH_S per second and the altitude
    by at most the larger finite speed (of v, v0) times the elapsed time plus the
    display resolution; JITTER_S is added to the elapsed time. A test whose
    values are missing is skipped."""
    if prev is None:
        return True
    t0, v0, h0 = prev
    dt = float(t - t0) + JITTER_S
    if np.isfinite(v) and np.isfinite(v0):
        if abs(v - v0) > A_MAX_KMH_S * dt:
            return False
    if np.isfinite(h) and np.isfinite(h0):
        vs = [float(x) for x in (v, v0) if np.isfinite(x)]
        if vs and abs(h - h0) > max(vs) / 3600.0 * dt + H_TOL_KM:
            return False
    return True


def _new_state():
    """Accepted-sample state of a stage: last finite speed and last finite
    altitude, each as (t, value) or None."""
    return {"v": None, "h": None}


def _accept(state, t, v, h):
    """Record an accepted sample; finite speed and altitude are kept separately."""
    if np.isfinite(v):
        state["v"] = (t, float(v))
    if np.isfinite(h):
        state["h"] = (t, float(h))


def _ok(state, t, v, h):
    """plausible() of (t, v, h) against a stage's accepted-sample state. The speed
    is tested against the last finite speed (with its own time), the altitude
    against the last finite altitude (with its own time), using the larger finite
    of v and the last finite speed as the climb/descent bound."""
    sv, sh = state["v"], state["h"]
    if sv is not None and np.isfinite(v):
        if not plausible((sv[0], sv[1], np.nan), t, v, np.nan):
            return False
    if sh is not None and np.isfinite(h):
        vs = [float(x) for x in (v, sv[1] if sv is not None else np.nan) if np.isfinite(x)]
        vmax = max(vs) if vs else np.nan
        if not plausible((sh[0], vmax, sh[1]), t, np.nan, h):
            return False
    return True


def _recent(hist, key, t):
    """True if the stage `key` has an accepted reading within LEFT_HIST_S before t."""
    for q in ("v", "h"):
        ts = hist[(key, q)][0]
        for k in range(len(ts) - 1, -1, -1):
            if ts[k] < t:
                if ts[k] >= t - LEFT_HIST_S:
                    return True
                break
    return False


def _falcon(d):
    """Falcon overlay rows -> {"stage1": track, "stage2": track (if it has own readings)}.

    Every sample given to a stage continues that stage's own history and passes
    plausible(); uncertain samples go to no stage and their second is tainted."""
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    cin = d["cinema"].to_numpy(bool)
    r1_int = np.array([_is_int(x) for x in d["R1"]], bool)
    l1_int = np.array([_is_int(x) for x in d["L1"]], bool)
    r2_pres = d["R2_present"].to_numpy(bool)
    n = len(d)
    # Separation candidates: the right pair shows an integer speed with an altitude
    # and the left pair is absent or a plausible stack/stage 1 pair with an integer
    # L1. An overlay L/R swap before separation (G on the left) is no candidate.
    cand = np.zeros(n, bool)
    st = _new_state()
    for i in range(n):
        if cin[i]:
            continue
        left_ok = True
        if np.isfinite(l1[i]) or np.isfinite(l2[i]):
            left_ok = bool(l1_int[i]) and _ok(st, int(mt[i]), l1[i], l2[i])
            if left_ok:
                _accept(st, int(mt[i]), l1[i], l2[i])
        cand[i] = bool(r1_int[i] and r2_pres[i] and left_ok)
    sep = _first_confirmed(mt, cand)
    after = (mt >= sep) if sep is not None else np.zeros(n, bool)
    nan = np.full(n, np.nan)
    stack = ~cin
    # overlay G: one decimal, below 10. Before separation it belongs to the stack
    # (both tracks); after separation a non-integer R1 is the stage 2 G, never a speed.
    with np.errstate(invalid="ignore"):
        r1_g = stack & ~r1_int & np.isfinite(r1) & (r1 < 10)
    g = np.where(r1_g & ~after, r1, nan)
    g2 = np.where(r1_g, r1, nan)
    r1_speed = np.where(r1_int, r1, nan)
    # After separation every gauge pair is assigned by continuity with the stages'
    # own recent readings (see _left_owner, _right_owner, _pair_layout) and must
    # then pass plausible() against the last accepted sample of its stage. Frames
    # are walked in mission time order so that every assigned pair extends the
    # history of its stage. History keys: 1 = stage 1 (stack, then own), 2 = stage 2
    # own readings only (used for left-only pairs), 3 = stage 2 including the stack
    # readings before separation (used when a right pair is shown).
    v1, h1, v2, h2 = (np.full(n, np.nan) for _ in range(4))
    slot1 = np.full(n, "L", object)
    slot2 = np.full(n, STACK_SLOT, object)
    own2 = np.zeros(n, bool)
    hist = {(s, q): ([], []) for s in (1, 2, 3) for q in ("v", "h")}
    st1, st2 = _new_state(), _new_state()         # st2 includes the stack copies
    n_amb = n_swap = 0
    tainted = set()
    unassigned = []
    own1_t = None                                 # last own stage 1 reading after separation
    for i in range(n):
        t = int(mt[i])
        to1 = to2 = False
        if cin[i]:
            if after[i]:                          # cinematic view: stage 2 speed L1, altitude R1
                if np.isfinite(l1[i]) or np.isfinite(r1[i]):
                    if _ok(st2, t, l1[i], r1[i]):
                        v2[i], h2[i], slot2[i], to2 = l1[i], r1[i], "cinema", True
                    else:
                        n_amb += 1
                        tainted.add(t)
                        unassigned.append((t, t))
                else:
                    slot2[i] = "cinema"
        elif not after[i]:                        # combined stack on the left pair
            lp = bool(np.isfinite(l1[i]) or np.isfinite(l2[i]))
            if lp and l1_int[i] and _ok(st1, t, l1[i], l2[i]):
                v1[i], h1[i], to1 = l1[i], l2[i], True
                v2[i], h2[i] = l1[i], l2[i]
                _push(hist, 3, t, l1[i], l2[i])
                _accept(st2, t, l1[i], l2[i])
            else:                                 # frame gives nothing to either stage
                g[i] = np.nan
                g2[i] = np.nan
                if lp or np.isfinite(r1[i]) or np.isfinite(r2[i]):
                    tainted.add(t)
                    unassigned.append((t, t))
        else:
            slot2[i] = "R"
            vr, hr = r1_speed[i], r2[i]
            lp = bool(np.isfinite(l1[i]) or np.isfinite(l2[i]))
            rp = bool(np.isfinite(vr) or np.isfinite(hr))
            lt = rt = 0
            unused = False
            if lp and not rp:
                lt = _left_owner(hist, t, l1[i], l2[i])
                unused = lt == 0
            elif rp and not lp:
                recent = own1_t is not None and own1_t >= t - LEFT_HIST_S
                rt = _right_owner(hist, t, vr, hr, recent)
                unused = rt == 0
                n_swap += int(rt == 1)
            elif lp and rp:
                never1 = bool(np.isfinite(l1[i]) and l1[i] > STAGE1_MAX_KMH)
                a1 = _state(hist[(1, "v")], hist[(1, "h")], t, l1[i], l2[i])
                a2 = _state(hist[(3, "v")], hist[(3, "h")], t, l1[i], l2[i])
                b1 = _state(hist[(1, "v")], hist[(1, "h")], t, vr, hr)
                b2 = _state(hist[(3, "v")], hist[(3, "h")], t, vr, hr)
                lt, rt = _pair_layout(a1, a2, b1, b2, never1)
                unused = lt == 0 or rt == 0
                n_swap += int(lt == 2 or rt == 1)
            swapped = lt == 2 or rt == 1
            # physical plausibility against the receiving stage's last accepted sample
            if lt == 1 and not _ok(st1, t, l1[i], l2[i]):
                lt, unused = 0, True
            elif lt == 2 and not _ok(st2, t, l1[i], l2[i]):
                lt, unused = 0, True
            if rt == 1 and not _ok(st1, t, vr, hr):
                rt, unused = 0, True
            elif rt == 2 and not _ok(st2, t, vr, hr):
                rt, unused = 0, True
            n_amb += int(unused)
            if unused:
                unassigned.append((t, t))
            if unused or swapped:
                tainted.add(t)
            if lt == 1:
                v1[i], h1[i], to1 = l1[i], l2[i], True
            elif lt == 2:
                v2[i], h2[i], slot2[i], to2 = l1[i], l2[i], "L", True
            if rt == 1:
                v1[i], h1[i], slot1[i], to1 = vr, hr, "R", True
            elif rt == 2:
                v2[i], h2[i], slot2[i], to2 = vr, hr, "R", True
        if to1:
            _push(hist, 1, t, v1[i], h1[i])
            _accept(st1, t, v1[i], h1[i])
            if after[i] and (np.isfinite(v1[i]) or np.isfinite(h1[i])):
                own1_t = t
        if to2:
            own2[i] = bool(np.isfinite(v2[i]) or np.isfinite(h2[i]))
            _push(hist, 2, t, v2[i], h2[i])
            _push(hist, 3, t, v2[i], h2[i])
            _accept(st2, t, v2[i], h2[i])
    s1 = _frame(mt, v1, h1, g, slot1, sep)
    out = {"stage1": s1}
    if own2.any():                                # no own stage 2 readings: no stage2 track
        out["stage2"] = _frame(mt, v2, h2, g2, slot2, sep)
    for df in out.values():
        df.attrs["stage_sep"] = sep
        df.attrs["left_ambiguous"] = int(n_amb)
        df.attrs["swapped"] = int(n_swap)
        df.attrs["tainted_t"] = sorted(int(x) for x in tainted)
        df.attrs["unassigned"] = sorted(set(unassigned))
    return out


def _starship(d):
    """Starship overlay rows -> {"booster": track, "ship": track}.

    Before separation the right pair is the combined stack (ship, plus a copy for
    the booster). From separation on R1 is the ship speed and a simultaneous left
    pair the booster; a left pair alone goes to the one stage whose recent history
    it fits. Every assigned sample must pass plausible() against the last accepted
    sample of its stage; anything else goes to no stage and its second is tainted."""
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    B, S = 1, 2                                   # history keys: booster, ship
    hist = {(s, q): ([], []) for s in (B, S) for q in ("v", "h")}
    stb, sts = _new_state(), _new_state()
    tainted = set()
    unassigned = []

    def drop(t):
        tainted.add(t)
        unassigned.append((t, t))

    for i in range(n):
        t = int(mt[i])
        l2n, r2n = bool(np.isfinite(l2[i])), bool(np.isfinite(r2[i]))
        if sep is None or t < sep:                # combined stack on R1/R2
            if rn[i] or r2n:
                if _ok(sts, t, r1[i], r2[i]):
                    sv[i], sh[i], ss[i] = r1[i], r2[i], STACK_SLOT
                    bv[i], bh[i], bs[i] = r1[i], r2[i], STACK_SLOT
                    for key, st in ((S, sts), (B, stb)):
                        _accept(st, t, r1[i], r2[i])
                        _push(hist, key, t, r1[i], r2[i])
                else:
                    drop(t)
            elif ln[i] or l2n:                    # left readings before separation: no owner
                drop(t)
        elif rn[i]:                               # ship speed on R1, booster on the left
            bad = False
            if _ok(sts, t, r1[i], np.nan):
                sv[i], ss[i] = r1[i], "R"
                _accept(sts, t, r1[i], np.nan)
                _push(hist, S, t, r1[i], np.nan)
            else:
                bad = True
            if ln[i] or l2n:
                if _ok(stb, t, l1[i], l2[i]):
                    bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
                    _accept(stb, t, l1[i], l2[i])
                    _push(hist, B, t, l1[i], l2[i])
                else:
                    bad = True
            if bad:
                drop(t)
        elif ln[i]:                               # left pair alone: owner by history fit
            owner = 0
            if _recent(hist, B, t) and _recent(hist, S, t):
                fb = _fits(hist[(B, "v")], hist[(B, "h")], t, l1[i], l2[i])
                fs = _fits(hist[(S, "v")], hist[(S, "h")], t, l1[i], l2[i])
                if fb and not fs:
                    owner = B
                elif fs and not fb:
                    owner = S
            if owner == B and _ok(stb, t, l1[i], l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
                _accept(stb, t, l1[i], l2[i])
                _push(hist, B, t, l1[i], l2[i])
            elif owner == S and _ok(sts, t, l1[i], l2[i]):
                sv[i], sh[i], ss[i] = l1[i], l2[i], "L"
                _accept(sts, t, l1[i], l2[i])
                _push(hist, S, t, l1[i], l2[i])
            else:                                 # stage identity uncertain: assign to neither
                drop(t)
        elif l2n or r2n:                          # lone altitude without a speed: no owner
            drop(t)
    nan = np.full(n, np.nan)
    result = {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}
    for df in result.values():
        df.attrs["stage_sep"] = sep
        df.attrs["left_ambiguous"] = 0
        df.attrs["swapped"] = 0
        df.attrs["tainted_t"] = sorted(int(x) for x in tainted)
        df.attrs["unassigned"] = sorted(set(unassigned))
    return result
```
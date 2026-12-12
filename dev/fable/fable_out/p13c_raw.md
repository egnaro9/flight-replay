=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
    for s in GAUGE_SLOTS:
        any_val |= np.isfinite(g[s][0])
    is_ok = np.array([x == "ok" for x in reason], bool)
=======
    # layout of a strip: cinema flag plus the set of slots holding a finite value
    lay = cin.astype(np.int64) * 16
    for bit, s in enumerate(GAUGE_SLOTS):
        any_val |= np.isfinite(g[s][0])
        lay = lay + np.isfinite(g[s][0]).astype(np.int64) * (1 << bit)
    is_ok = np.array([x == "ok" for x in reason], bool)
>>>>>>> NEW
=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
            pool = pool[anchor[pool] & (cin[pool] == cin[e]) & (idx[pool] == idx[e])
                        & (t[pool] != t[e])]
            ncmp = nbad = 0
            for s in GAUGE_SLOTS:
                val, isint = g[s]
                p = pool[comp[s][pool]][:TREND_N]
                f = _trend(mt[p] - mt[e], val[p])
                if f is None:
                    continue
                seed.setdefault(s, f[1])
                if not comp[s][e]:
                    continue
                ncmp += 1
                if abs(val[e] - f[0]) > _tol(s, f[1], f[0], isint[e]):
                    nbad += 1
            res[name] = (ncmp, nbad)
=======
            pool = pool[anchor[pool] & (idx[pool] == idx[e]) & (t[pool] != t[e])]
            ref = pool[any_val[pool]][:1]      # nearest anchor showing any value
            strict = (not any_val[e]) or len(ref) == 0 or lay[ref[0]] == lay[e]
            ncmp = nbad = 0
            if strict:
                # same layout: every comparable slot must continue its own trend
                pool = pool[cin[pool] == cin[e]]
                for s in GAUGE_SLOTS:
                    val, isint = g[s]
                    p = pool[comp[s][pool]][:TREND_N]
                    f = _trend(mt[p] - mt[e], val[p])
                    if f is None:
                        continue
                    seed.setdefault(s, f[1])
                    if not comp[s][e]:
                        continue
                    ncmp += 1
                    if abs(val[e] - f[0]) > _tol(s, f[1], f[0], isint[e]):
                        nbad += 1
            else:
                # the overlay switched layout: compare by quantity, not by slot
                pool = pool[lay[pool] == lay[ref[0]]]
                fits = {}
                for s in GAUGE_SLOTS:
                    p = pool[comp[s][pool]][:TREND_N]
                    f = _trend(mt[p] - mt[e], g[s][0][p])
                    if f is not None:
                        fits[s] = f
                nhit, spd_cmp, spd_hit = 0, False, False
                for s in GAUGE_SLOTS:
                    if not comp[s][e]:
                        continue
                    val, isint = g[s]
                    group = SPEED_SLOTS if s in SPEED_SLOTS else ALT_SLOTS
                    cands = [fits[q] for q in group if q in fits]
                    if not cands:
                        continue           # no same-quantity trend: not compared
                    ncmp += 1
                    hit = [f for f in cands
                           if abs(val[e] - f[0]) <= _tol(s, f[1], f[0], isint[e])]
                    if hit:
                        nhit += 1
                        seed.setdefault(s, hit[0][1])
                    if s in SPEED_SLOTS:
                        spd_cmp = True
                        spd_hit = spd_hit or bool(hit)
                if ncmp and (nhit == 0 or (spd_cmp and not spd_hit)):
                    nbad = 1
            res[name] = (ncmp, nbad)
>>>>>>> NEW
=== EDIT: flightreplay/timebase.py ===
<<<<<<< OLD
        cuts, last, rate = [], {}, dict(seed)
        for j, i in enumerate(run.tolist()):
            bad = False
            for s in GAUGE_SLOTS:
                if not comp[s][i]:
                    continue
                val, isint = g[s]
                p = last.get(s)
                if p is not None:
=======
        cuts, last, rate, plast = [], {}, dict(seed), None
        for j, i in enumerate(run.tolist()):
            bad = False
            switched = plast is not None and any_val[i] and lay[i] != lay[plast]
            if switched:
                # layout change inside the run: a value may continue in another
                # slot of the same quantity; a slot that changed vehicle is not
                # a break as long as the speed (or anything, without speed) continues
                new_rate, n_c, n_h, spd_cmp, spd_hit = {}, 0, 0, False, False
                for s in GAUGE_SLOTS:
                    if not comp[s][i]:
                        continue
                    val, isint = g[s]
                    group = SPEED_SLOTS if s in SPEED_SLOTS else ALT_SLOTS
                    compared, step = False, None
                    for q in group:
                        p, r = last.get(q), rate.get(q)
                        if p is None or r is None:
                            continue
                        dt = float(t[i] - t[p])
                        if not (0.0 < dt <= TREND_WINDOW_S):
                            continue
                        compared = True
                        pv = float(g[q][0][p])
                        pred = pv + r * dt
                        if abs(val[i] - pred) <= _tol(s, r, pred, isint[i]):
                            step = float(val[i] - pv) / dt
                            break
                    new_rate[s] = step
                    if compared:
                        n_c += 1
                        n_h += step is not None
                        if s in SPEED_SLOTS:
                            spd_cmp = True
                            spd_hit = spd_hit or step is not None
                for s, r in new_rate.items():
                    rate[s] = r
                    last[s] = i
                bad = n_c > 0 and (n_h == 0 or (spd_cmp and not spd_hit))
            if any_val[i]:
                plast = i
            for s in GAUGE_SLOTS:
                if switched or not comp[s][i]:
                    continue
                val, isint = g[s]
                p = last.get(s)
                if p is not None:
>>>>>>> NEW
=== APPEND TEST: tests/test_round3_timebase.py ===


# ---------------------------------------------------------------- layout change (ss14)

def _layout_switch_case(shift=0, switch_at=150, a=150, b=156):
    """Speed 100 km/h/s. Before mission second switch_at: R1 = speed, L2 = "0.0",
    L1 blank. From switch_at on: L1 = speed, L2 = "150", R1/R2 blank. Mission
    seconds a..b have no clock; shift is added to the new-layout speeds in the run."""
    df = _gf()
    m = _hide(df, a, b)
    old = (df["t"] - 100 < switch_at).to_numpy()
    df.loc[old, "R1"] = df.loc[old, "L1"]
    df.loc[old, "L1"] = None
    df.loc[old, "L2"] = "0.0"
    df.loc[~old, "L2"] = "150"
    if shift:
        _bump(df, m & ~old, "L1", shift)
    r, info = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return r, info, m, old


def test_layout_change_at_run_edge_speed_continues_in_other_slot():
    r, info, m, _ = _layout_switch_case()
    assert int(m.sum()) == 7
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    assert info["reason_counts"]["clockless_jump"] == 0
    assert info["severity"] != "high"


def test_layout_change_at_run_edge_speed_off_is_a_jump():
    r, info, m, _ = _layout_switch_case(shift=2000)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert info["severity"] == "high"


def test_layout_change_inside_the_run():
    r, _, m, old = _layout_switch_case(switch_at=152)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}
    r, _, m, old = _layout_switch_case(shift=2000, switch_at=152)
    assert set(r.loc[m & ~old, "tb_reason"]) == {"clockless_jump"}
    assert set(r.loc[m & old, "tb_reason"]) == {"ok"}


def test_same_layout_hidden_clock_replay_is_still_rejected():
    # same layout on both sides, values 15 s old (1500 km/h low): strict rule unchanged
    reasons, info = _speed_case(lambda m: 100 * m, -1500)
    assert reasons == {"clockless_jump"}
    assert info["severity"] == "high"

Notes:
1. I have not run this, neither the new tests nor the existing suite; please run both before merging.
2. A side uses the strict per-slot rule when the run edge has the same layout as the nearest anchor that shows any value (or the edge is blank), and that path is the old code unchanged. Only a differing layout switches to compare-by-quantity.
3. If the first run strip (519 in ss14) shows only the new altitude and no readable speed, the before side still fails under the rule as specified. I assumed 519 carries the ship speed in L1; please check on ss14.
4. Inside the run, a layout change (including a cinema flag change) is now judged the same way as at the edge. It is a break only if nothing matches, or a comparable speed continues in no speed slot. Previously a cinema change just reset the rate, so short cinematic runs with a different vehicle's speed can now be cut.
5. A single slot dropout also counts as a layout change. Speed is still checked there, but an altitude mismatch alone is forgiven when the speed matches.
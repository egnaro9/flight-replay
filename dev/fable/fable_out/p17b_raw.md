=== REPLACE FUNCTION: flightreplay/vehicles.py _starship ===
STACK_HOLE_S = 2
SHIP_RATE_KMH_S = 212.0
BOOSTER_MAX_KMH = 9000


def _starship(d):
    mt = d["mt"].to_numpy(int)
    l1, l2, r1, r2 = (_nums(d, s) for s in ("L1", "L2", "R1", "R2"))
    ln, rn = np.isfinite(l1), np.isfinite(r1)
    sep = _first_confirmed(mt, ln & rn)
    n = len(d)
    bv, bh, sv, sh = (np.full(n, np.nan) for _ in range(4))
    bs, ss = np.full(n, None, object), np.full(n, None, object)
    unassigned = []

    # Defect 1: find the last hole in the stack readings before sep. With no
    # confirmed sep, every row is treated as pre-sep and the rule still applies.
    pre = np.ones(n, bool) if sep is None else (mt < sep)
    r_present = rn | np.isfinite(r2)
    pt = mt[pre & r_present]
    ship_only_from = None
    if len(pt) > 1:
        holes = np.nonzero((np.diff(pt) - 1) > STACK_HOLE_S)[0]
        if len(holes):
            ship_only_from = int(pt[holes[-1] + 1])
            unassigned.append((ship_only_from, int(pt[-1])))

    last_ship = np.nan
    last_ship_t = 0
    for i in range(n):
        if sep is None or mt[i] < sep:            # layout (a): stack on R1/R2
            if rn[i] or np.isfinite(r2[i]):
                sv[i] = r1[i]
                sh[i] = r2[i]
                ss[i] = STACK_SLOT
                if ship_only_from is None or mt[i] < ship_only_from:
                    bv[i] = r1[i]
                    bh[i] = r2[i]
                    bs[i] = STACK_SLOT
                if rn[i]:
                    last_ship, last_ship_t = r1[i], mt[i]
        elif rn[i]:                               # layout (b): ship speed on R1, booster on L
            sv[i], ss[i], last_ship, last_ship_t = r1[i], "R", r1[i], mt[i]
            if ln[i] or np.isfinite(l2[i]):
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
        elif ln[i]:                               # layout (c) or R1 unread: continuity test
            is_ship = False
            if np.isfinite(last_ship):
                tol = SHIP_CONTINUITY * last_ship + SHIP_RATE_KMH_S * (mt[i] - last_ship_t)
                is_ship = abs(l1[i] - last_ship) <= tol
            if is_ship:
                sv[i], sh[i], ss[i], last_ship, last_ship_t = l1[i], l2[i], "L", l1[i], mt[i]
            elif l1[i] > BOOSTER_MAX_KMH:         # stage identity uncertain: assign to neither
                unassigned.append((int(mt[i]), int(mt[i])))
            else:
                bv[i], bh[i], bs[i] = l1[i], l2[i], "L"
    nan = np.full(n, np.nan)
    result = {"booster": _frame(mt, bv, bh, nan, bs, sep), "ship": _frame(mt, sv, sh, nan, ss, sep)}
    result["booster"].attrs["unassigned"] = sorted(unassigned)
    return result
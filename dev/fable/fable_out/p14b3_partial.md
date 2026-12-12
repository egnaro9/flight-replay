def test_post_meco_rise_flags_a_rise_starting_30_s_after_meco():
    # kills q31: with POST_MECO_SKIP_S = 200 no sample is late enough and None comes back
    meco_t = 150.0
    mt = np.arange(0, 301, dtype=float)
    v = np.empty_like(mt)
    up = mt <= 150
    flat = (mt > 150) & (mt <= 180)
    rise = (mt > 180) & (mt <= 210)
    fall = mt > 210
    v[up] = 8000.0 * mt[up] / 150.0
    v[flat] = 8000.0
    v[rise] = 8000.0 + 3500.0 * (mt[rise] - 180.0) / 30.0
    v[fall] = 11500.0 - 9500.0 * (mt[fall] - 210.0) / 90.0
    track = pd.DataFrame({"mt": mt, "speed_kmh": v})
    got = vehicles.post_meco_rise(track, meco_t=meco_t)
    assert got is not None
    assert got == pytest.approx(3500.0)
    assert got > vehicles.POST_MECO_RISE_KMH


def test_left_only_pair_above_stage1_max_goes_to_stage2_despite_stage1_continuity():
    # kills p17: with STAGE1_MAX_KMH = 20000 the pair continues stage 1 and is given to it
    rows = [_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5") for mt in range(100)]
    for mt in range(100, 150):
        v1 = int(round(5000 + 9990 * (mt - 100) / 49))
        rows.append(_row(mt, L1=str(v1), L2="60.0", R1="20000", R2="150.0"))
    rows.append(_row(150, L1="15000", L2="60.0"))
    tr = _build(rows)
    assert 15000 > vehicles.STAGE1_MAX_KMH
    assert 150 not in _mts(tr, "stage1")
    assert 150 in _mts(tr, "stage2")
    assert _at(tr["stage2"], 150)["speed_kmh"] == 15000.0
    if "stage1" in tr and len(tr["stage1"]):
        late = tr["stage1"][tr["stage1"]["mt"] >= 150]
        assert not (late["speed_kmh"] > vehicles.STAGE1_MAX_KMH).any()


# q34 already covered
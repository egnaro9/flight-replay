def _run_reasons(df, m):
    r, _ = _fit(df)
    return set(r.loc[m, "tb_reason"])


def test_q06_noisy_anchors_do_not_flag_a_correct_clockless_run():
    def speed(m):
        return 100 * m + (25 if m % 2 == 0 else -25)

    ok, _ = _speed_case(speed, 0)
    assert ok == {"ok"}
    bad, _ = _speed_case(speed, 400)
    assert bad == {"clockless_jump"}


def _blank_edge_case(shift):
    df = _gf(speed=lambda m: 100 * m)
    m = _hide(df, 150, 159)
    mt = (df["t"] - 100).to_numpy()
    blank = ((mt >= 142) & (mt <= 149)) | ((mt >= 160) & (mt <= 167))
    df.loc[blank, "L1"] = None
    df.loc[blank, "L2"] = None
    if shift:
        _bump(df, m, "L1", shift)
    return _run_reasons(df, m)


def test_q07_anchors_beyond_blank_gauge_gap_are_still_used():
    assert _blank_edge_case(0) == {"ok"}
    assert _blank_edge_case(2000) == {"clockless_jump"}


def _int_alt_case(shift):
    df = _gf(n=100, alt=lambda m: 10 + 0.2 * m)
    mt = (df["t"] - 100).to_numpy()
    df["L2"] = [str(int(10 + 0.2 * x)) for x in mt]
    m = _hide(df, 30, 39)
    df.loc[m, "L1"] = None
    if shift:
        _bump(df, m, "L2", shift, "%d")
    r, _ = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"])


def test_q13_whole_km_altitude_jump_of_5_km_is_caught():
    assert _int_alt_case(0) == {"ok"}
    assert _int_alt_case(5) == {"clockless_jump"}


def _layout_change_case(speed_shift):
    df = _gf(speed=lambda m: 100 * m, alt=lambda m: 0.5 * m)
    m = _hide(df, 150, 159)
    if speed_shift:
        _bump(df, m, "L1", speed_shift)
    df.loc[m, "R1"] = df.loc[m, "L1"]
    df.loc[m, "R2"] = df.loc[m, "L2"]
    r, _ = _fit(df)
    assert set(r.loc[~m, "tb_reason"]) == {"ok"}
    return set(r.loc[m, "tb_reason"])


def test_q17_layout_change_with_wrong_speed_but_matching_altitude_is_a_jump():
    assert _layout_change_case(0) == {"ok"}
    assert _layout_change_case(3000) == {"clockless_jump"}


def test_q22_end_block_overlapping_covered_span_by_10_s_is_a_replay():
    # block at video t 400..434 with offset 110 claims mission 290..324,
    # which overlaps the covered span 0..299 by about 10 s
    r, info, blk = _with_end_block(35, 110)
    assert set(r.loc[blk, "tb_reason"]) == {"replay"}
    assert set(r.loc[~blk, "tb_reason"]) == {"ok"}


# q23: no test written, and this is an argument from the excerpt only, since
# nothing was run. An offset whose support does not exceed SWITCH_COST can
# explain at most SWITCH_COST strips, while moving the labelling path onto it
# costs at least one switch (two when it is not at the end of the video). The
# path can therefore never strictly gain by visiting such an offset, so keeping
# it as a candidate should not change the chosen segments, reasons or warnings.
# The fallback branch (nothing above the cost, keep the best supported offset)
# also matches what the path search would settle on when all candidates are
# kept. A difference could only come from an exact tie between switching and
# staying, and the excerpt does not show how such ties are broken, so I cannot
# construct a reliable behavioural test for this mutant.
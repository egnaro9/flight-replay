"""Round 15 tests (cold critic 1 on RC 2044018): C0-F3 offset after a short hole, C1-TB-2 clockless
strips with no trend, console summary peak, C0-F2 Max Q fill note, anomaly warning text and status.
Written from the report text; the real-flight repros are rerun by the gate, not here."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flightreplay import anomaly, cli, physics, timebase
from test_round3_timebase import _fit, _gf, _hide


# ---- C0-F3: a step right after a short hole is judged like any other step

def _ramp(hole):
    t = np.arange(60.0)
    v = 6000 + 75 * t
    keep = np.ones(60, bool)
    keep[30:30 + hole] = False
    return t[keep], v[keep], keep


def test_offset_right_after_a_3_s_hole_is_flagged():
    t, v, keep = _ramp(3)
    i = int(np.searchsorted(t, 33))
    v = v.copy()
    v[i:] += 200                                   # +200 km/h from the first sample after the hole
    m = physics.step_mask(t, v, np.ones(len(t), bool))
    assert m[i:].all() and not m[:i].any()


def test_offset_right_after_a_9_s_hole_is_flagged_and_a_clean_hole_is_not():
    t, v, keep = _ramp(9)
    i = int(np.searchsorted(t, 39))
    w = v.copy()
    w[i:] += 200
    m = physics.step_mask(t, w, np.ones(len(t), bool))
    assert m[i:].all() and not m[:i].any()
    assert not physics.step_mask(t, v, np.ones(len(t), bool)).any()
    t3, v3, _ = _ramp(3)
    assert not physics.step_mask(t3, v3, np.ones(len(t3), bool)).any()


def test_offset_after_a_hole_longer_than_10_s_is_not_judged_a_known_limit():
    t, v, keep = _ramp(12)
    i = int(np.searchsorted(t, 42))
    v = v.copy()
    v[i:] += 200
    assert not physics.step_mask(t, v, np.ones(len(t), bool)).any()


def test_a_genuine_cutoff_inside_a_short_hole_is_not_an_offset():
    t = np.arange(60.0)
    v = np.where(t <= 31, 6000 + 105 * t, 6000 + 105 * 31 - 15 * (t - 31))   # MECO at T+31
    keep = (t < 31) | (t > 33)                                                # 2 s hole at the cutoff
    assert not physics.step_mask(t[keep], v[keep], np.ones(int(keep.sum()), bool)).any()


# ---- C1-TB-2: clockless strips that cannot be compared with any trend are not placed

def _dark_around(df, a, b, margin=30):
    lo = ((df["t"] - 100 >= a - margin) & (df["t"] - 100 < a)).to_numpy()
    hi = ((df["t"] - 100 > b) & (df["t"] - 100 <= b + margin)).to_numpy()
    df.loc[lo | hi, "L1"] = None                  # clocked strips beside the run show no gauge


def test_three_clockless_strips_with_stale_gauges_and_no_trend_are_not_placed():
    df = _gf()
    m = _hide(df, 150, 152)
    df.loc[m, "L1"] = [str(int(100 * (x - 15))) for x in (150, 151, 152)]   # 15 s stale replay
    _dark_around(df, 150, 152)
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"clockless_jump"}
    assert not r.loc[m, "clock_ok"].any()


def test_clockless_strips_that_show_nothing_comparable_still_pass_up_to_three():
    df = _gf()
    m = _hide(df, 150, 152)
    df.loc[m, "L1"] = None
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}


def test_clockless_strips_that_continue_the_trend_are_still_placed():
    df = _gf()
    m = _hide(df, 150, 152)
    r, info = _fit(df)
    assert set(r.loc[m, "tb_reason"]) == {"ok"}


# ---- console summary peak counts read samples only

def test_summary_peak_ignores_frozen_and_offset_samples(capsys):
    doc = {"meta": {"title": "x", "family": "falcon", "clock_offset_s": 0, "n_strips": 5},
           "vehicles": {"stage1": {"t": [0, 1, 2, 3, 4], "speed_kmh": [100.0, 200.0, 900.0, 300.0, 400.0],
                                   "speed_status": ["read", "read", "frozen", "offset", "read"],
                                   "alt_km": [1.0, 2.0, 9.0, 3.0, 4.0],
                                   "alt_status": ["read", "read", "model", "read", "read"]}},
           "events": [], "warnings": []}
    cli._summary(doc)
    out = capsys.readouterr().out
    assert "peak speed 400 km/h" in out and "peak altitude 4.0 km" in out
    assert "900" not in out


# ---- C0-F2: a hole filled at the Max Q peak is noted

def _qtrack(filled=()):
    from test_round4_rest import _track
    d = _track()
    d.loc[d["mt"].isin(list(filled)), "speed_status"] = "filled"
    return d


def test_filled_samples_at_the_max_q_peak_are_noted():
    notes = []
    ev = physics.events({"stage1": _qtrack(range(68, 73))}, "falcon", notes=notes)
    assert [e for e in ev if e["key"] == "max_q"]            # still reported (bridged hole)
    assert len(notes) == 1 and notes[0].startswith("Max Q uses 5 interpolated")
    assert "about 2 percent" in notes[0]


def test_filled_altitude_at_the_max_q_peak_is_noted_too():
    from test_round4_rest import _track
    d = _track()
    d.loc[d["mt"].isin([70, 71]), "alt_status"] = "filled"
    notes = []
    physics.events({"stage1": d}, "falcon", notes=notes)
    assert len(notes) == 1 and notes[0].startswith("Max Q uses 2 interpolated")


def test_filled_samples_far_from_the_peak_and_read_samples_give_no_note():
    for filled in ((), (30, 31), (110, 111)):
        notes = []
        physics.events({"stage1": _qtrack(filled)}, "falcon", notes=notes)
        assert notes == []
    notes = []
    physics.events({"stage1": _qtrack([77])}, "falcon", notes=notes)   # 2 s after the window end
    assert len(notes) == 1 and notes[0].startswith("Max Q uses 1 interpolated (filled or modelled) speed or altitude sample at")
    notes = []
    physics.events({"stage1": _qtrack([78])}, "falcon", notes=notes)   # 3 s after: outside
    assert notes == []


# ---- anomaly: low confidence label and status

def test_low_confidence_flag_warning_is_labelled():
    flag = {"kind": "event", "flight": "ss14", "key": "stage_sep", "vehicle": "ship", "t": 149,
            "baseline_median": 145.5, "baseline_spread": 1.0, "threshold": 3.0, "deviation": 3.5,
            "baseline_names": ["ss13", "ss15"], "baseline_times": [145, 146], "n": 2,
            "floor_bound": True, "confidence": "low"}
    assert "[low confidence: baseline of 2 flights, threshold at the floor]" in anomaly.flag_warning(flag)
    flag2 = dict(flag, confidence="normal", n=6, floor_bound=False)
    assert "low confidence" not in anomaly.flag_warning(flag2)
    prof = dict(flag, kind="profile", confidence="low", floor_bound=False, quantity="speed_kmh",
                t0=100, t1=110, at_t=105, max_abs_deviation=94.5, value=1.0, baseline_median=2.0)
    assert anomaly.flag_warning(prof).endswith("[low confidence: baseline of 2 flights]")


# ---- found by search against mutants i03 and i05 (a hole step must not carry a trend, and the
# trend after a hole step starts at the first read step after it). Synthetic ramps with a
# 1 to 5 s hole; the expected marks are those of the committed step_mask.
_NO_FALSE_OFFSET_T = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49]
_NO_FALSE_OFFSET_V = [4999, 5106, 5207, 5315, 5422, 5528, 5629, 5738, 5843, 5943, 6047, 6156, 6262, 6367, 6472, 6577, 6681, 6786, 6893, 6996, 7099, 7208, 7311, 7417, 7521, 7626, 7731, 7837, 7832, 8132, 8135, 8137, 8137, 8138, 8134, 8134, 8133, 8132, 8135, 8138, 8133, 8132, 8134, 8134, 8138]
_REAL_OFFSET_T = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49]
_REAL_OFFSET_V = [5000, 5039, 5083, 5118, 5157, 5203, 5238, 5281, 5323, 5357, 5400, 5441, 5481, 5519, 5562, 5598, 5640, 5641, 5638, 5637, 5638, 5640, 5640, 5643, 5638, 5640, 5643, 5637, 5640, 5638, 5642, 5639, 5642, 5639, 5637, 5638, 5639, 5637, 5639, 5642, 5639, 5642, 5637, 5643, 5641, 5638, 5638, 5640]


def test_a_hole_step_is_not_part_of_the_trend_so_no_false_offset():
    t, v = np.array(_NO_FALSE_OFFSET_T, float), np.array(_NO_FALSE_OFFSET_V, float)
    assert not physics.step_mask(t, v, np.ones(len(t), bool)).any()


def test_the_trend_after_a_hole_step_starts_at_the_first_read_step_after_it():
    t, v = np.array(_REAL_OFFSET_T, float), np.array(_REAL_OFFSET_V, float)
    assert physics.step_mask(t, v, np.ones(len(t), bool)).sum() == 24


def test_a_clockless_run_with_nothing_comparable_longer_than_3_strips_is_rejected():
    for last, expected in ((152, "ok"), (153, "clockless_jump")):
        df = _gf()
        m = _hide(df, 150, last)
        df.loc[m, "L1"] = "4.0"                     # a g reading in the speed slot: not comparable
        r, info = _fit(df)
        assert set(r.loc[m, "tb_reason"]) == {expected}


def test_the_gate_applies_the_excluded_value_rule_to_an_extreme():
    from flightreplay import gate
    from test_round14 import _peak_track
    v = np.r_[7000 + 10 * np.arange(50.0), 7490 - 5 * np.arange(50.0)]
    v[80:81] = 7480.0
    d = _peak_track(["read"] * 80 + ["offset"] * 1 + ["read"] * 19, v)
    d["alt_km"] = 0.2                               # a low end of data: no unpowered fall to add speed
    times, vals = gate.read_series(d, "speed_kmh")
    ev = {"key": "peak_speed", "vehicle": "stage1", "t": 49, "value": 7490.0}
    r = gate._extreme_reason(ev, d, set(), [], times, vals, float(vals.max()))
    assert r and "7480" in r and "offset" in r

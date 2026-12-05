"""Round 8 tests (director-written, Grok Bot, from the rule): stale readings, the pre-separation
two-speed warning, and behaviour tests for gate rules the red team found unpinned (mutants g12,
g13, g16, g17, g22, g25 of the red team's round 8 list)."""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from flightreplay import gate, physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = lambda a, b: list(range(a, b + 1))  # noqa: E731


def _track(ts, speed, alt=None, g=None, status="read"):
    ts = list(ts)
    n = len(ts)
    return pd.DataFrame({
        "mt": np.asarray(ts, float), "speed_kmh": np.asarray(speed, float),
        "alt_km": np.asarray(alt if alt is not None else [10.0] * n, float),
        "speed_status": [status] * n, "alt_status": [status] * n,
        "proper_g": np.asarray(g if g is not None else [0.0] * n, float),
        "source_slot": ["L"] * n})


def _ev(key, t, value=None, vehicle="stage1", **kw):
    return {"key": key, "t": t, "value": value, "vehicle": vehicle, "label": key, "method": "m", **kw}


def _gate(events, tracks, family="falcon", **kw):
    kept, wh = gate.gate(events, tracks, family, **kw)
    return {e["key"]: e for e in kept}, {w["key"]: w for w in wh}


# ---------------------------------------------------------------- stale readings (finding 1)

def _mask(mt, v, h=None, read=None):
    mt = np.asarray(mt, float)
    v = np.asarray(v, float)
    h = np.full(len(mt), 50.0) if h is None else np.asarray(h, float)
    read = np.ones(len(mt), bool) if read is None else np.asarray(read, bool)
    return physics.stale_mask(mt, v, h, read)


def test_constants_of_the_stale_rule():
    assert physics.STALE_S == 10 and physics.STALE_GAP_S == physics.GAP_S == 2


def test_ten_seconds_of_identical_speed_and_altitude_are_stale_except_the_first_sample():
    ts = R(0, 10)                                     # 11 samples, 10 s
    m = _mask(ts, [5000.0] * 11)
    assert not m[0] and m[1:].all()
    m = _mask(R(0, 9), [5000.0] * 10)                 # 9 s: a real stage near an apogee can do this
    assert not m.any()


def test_a_changing_speed_or_altitude_breaks_the_run():
    v = [5000.0] * 6 + [5001.0] + [5001.0] * 5
    assert not _mask(R(0, 11), v).any()               # 5 s and 5 s
    h = [50.0] * 6 + [50.1] * 6
    assert not _mask(R(0, 11), [5000.0] * 12, h).any()
    h = [50.0] * 12                                   # speed alone repeating with a changing altitude
    h[5] = 49.9
    assert not _mask(R(0, 11), [5000.0] * 12, h).any()


def test_a_missing_altitude_counts_as_equal_and_a_gap_breaks_the_run():
    h = [50.0] * 12
    h[4] = np.nan
    assert _mask(R(0, 11), [5000.0] * 12, h)[1:].all()
    ts = R(0, 5) + R(8, 14)                           # 3 s step: not continuous
    assert not _mask(ts, [5000.0] * len(ts)).any()
    ts = R(0, 4) + R(6, 12)                           # 2 s step: continuous (one missing strip)
    assert _mask(ts, [5000.0] * len(ts))[1:].all()


def test_only_read_samples_are_considered_and_a_vehicle_on_the_ground_is_exempt():
    read = [True] * 12
    read[3] = False                                   # a non-read sample is never stale itself
    m = _mask(R(0, 11), [5000.0] * 12, read=read)
    assert not m[3] and m[1:3].all() and m[4:].all()
    assert not _mask(R(0, 30), [0.0] * 31, [0.0] * 31).any()          # standing on the pad
    assert _mask(R(0, 30), [0.0] * 31, [2.0] * 31)[1:].all()          # speed 0 at altitude is not


def test_stale_samples_are_not_usable_and_do_not_support_an_event():
    ts = R(0, 300)
    v = [1000.0 + t if t < 200 else 1200.0 for t in ts]            # frozen from T+200 on
    h = [10.0 + 0.1 * t if t < 200 else 30.0 for t in ts]
    d = _track(ts, v, alt=h, g=[1.0] * 301)
    ok = physics.usable(d)
    assert ok[:201].all() and not ok[201:].any()       # the first frozen sample is fresh
    st = physics.stale_of(d)
    assert st[201:].all() and not st[:201].any()
    kept, wh = _gate([_ev("meco", 150, 1150.0)], {"stage1": d})
    assert "meco" in kept
    kept, wh = _gate([_ev("meco", 250, 1200.0)], {"stage1": d})
    assert "meco" not in kept and wh["meco"]["reason"] == "data ends 50 s before the event"


def _frozen_apogee_track():
    ts = R(0, 300)
    v = [1000.0 + t if t <= 210 else 1210.0 for t in ts]
    h = [50.0 + 0.1 * t if t <= 200 else (70.0 - 0.2 * (t - 200) if t <= 210 else 68.0) for t in ts]
    g = [2.0 if t <= 210 else 0.0 for t in ts]
    return _track(ts, v, alt=h, g=g)


def test_the_end_rule_uses_the_proper_g_of_the_last_fresh_sample():
    d = _frozen_apogee_track()
    assert gate._last_proper_g(d) == 2.0        # the frozen tail (proper_g 0) is ignored
    kept, wh = _gate([_ev("apogee", 200, 70.0, "stage2")], {"stage2": d})
    assert kept["apogee"]["bound"] == "lower"
    assert "under thrust" in wh["apogee"]["reason"]


@pytest.fixture(scope="module")
def rt8(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt8")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt8", "--out", str(out), "--jobs", "2"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    docs = {k: json.load(open(next((out / k).rglob("telemetry.json")))) for k in res}
    return res, docs


def test_frozen_tail_does_not_invent_an_exact_seco_or_apogee(rt8):
    res, docs = rt8
    r = res["old23__long__frozen_tail900"]
    assert r["clean"] and r["rc"] == 0, r["events"]
    d = docs["old23__long__frozen_tail900"]
    assert not any(e["key"] == "seco" for e in d["events"])
    assert any(w["key"] == "seco" for w in d["events_withheld"])
    assert any("repeat the previous speed and altitude unchanged for 10 s or more" in w for w in d["warnings"])


def test_post_separation_speed_swap_is_flagged_by_a_warning_and_bounded(rt8):
    # finding 2: not detectable by continuity (the swapped values are inside the fit tolerance),
    # so the exposure is warned and the error bounded by the 6 g misread size
    res, docs = rt8
    r = res["f9b__stage_sep_stage2__spdswap_a-4"]
    assert r["events"] == [] and r["samples"]["CROSS_STAGE"] == 0
    assert r["samples"]["WRONG_SAMPLE"] <= 2
    for v, t, col, x, y in r["samples"]["examples"]:
        assert abs(x - y) / y < 0.016              # 1.2 and 1.5 percent in this repro
    d = docs["f9b__stage_sep_stage2__spdswap_a-4"]
    assert any(w.startswith("11 frames before separation (T+154 to T+164) show an integer speed on both sides")
               for w in d["warnings"])


# ---------------------------------------------------------------- gate rules the red team found unpinned

def _ramp(ts, **kw):
    return _track(ts, [1000.0 + t for t in ts], alt=[0.01 * t for t in ts], **kw)


def _peaked(n, peak_t, peak_v=1100.0):
    """Speed rising to peak_v at peak_t then falling 1 km/h per s, altitude 0, unpowered."""
    ts = R(0, n)
    v = [peak_v - (peak_t - t) if t <= peak_t else peak_v - (t - peak_t) for t in ts]
    return _track(ts, v, alt=[0.0] * len(ts), g=[0.0] * len(ts))


def test_max_q_with_a_tainted_second_in_its_window_is_withheld():                 # g12
    tr = {"stage1": _ramp(R(0, 300))}
    kept, wh = _gate([_ev("max_q", 70, 1070.0)], tr, taint={75})
    assert "max_q" not in kept and "Max-Q window" in wh["max_q"]["reason"]
    kept, wh = _gate([_ev("max_q", 70, 1070.0)], tr, taint={90})
    assert "max_q" in kept


def test_falcon_separation_is_supported_by_stage_2_reads_whatever_the_event_vehicle():  # g13
    s1 = _ramp(R(0, 300))
    hole = R(0, 100) + R(140, 300)                                    # stage 2: 40 s hole around T+120
    ev = [_ev("meco", 100, 1100.0), _ev("stage_sep", 120, 2000.0, "stage1")]
    kept, wh = _gate(ev, {"stage1": s1, "stage2": _ramp(hole)})
    assert "meco" in kept and "stage_sep" not in kept
    assert "gap of 40 s" in wh["stage_sep"]["reason"]
    kept, wh = _gate(ev, {"stage1": s1, "stage2": _ramp(R(0, 300))})
    assert "stage_sep" in kept


def test_orphaned_dependents_are_withheld_after_an_order_violation():             # g16
    tr = {"stage1": _ramp(R(0, 400)), "stage2": _ramp(R(0, 400))}
    # Max Q after MECO is not physical: both are withheld, and the separation then needs a MECO
    kept, wh = _gate([_ev("max_q", 200, 1.0), _ev("meco", 150, 1150.0),
                      _ev("stage_sep", 170, 1170.0, "stage2")], tr)
    assert "order not physical" in wh["max_q"]["reason"] and "order not physical" in wh["meco"]["reason"]
    assert "stage_sep" not in kept
    assert wh["stage_sep"]["reason"] == "needs MECO, which is not reported"


def test_events_in_the_same_second_are_not_in_physical_order():                   # g17
    tr = {"stage1": _ramp(R(0, 400)), "stage2": _ramp(R(0, 400))}
    kept, wh = _gate([_ev("meco", 150, 1150.0), _ev("stage_sep", 150, 1150.0, "stage2")], tr)
    assert "meco" not in kept and "stage_sep" not in kept
    assert "order not physical" in wh["meco"]["reason"]
    kept, wh = _gate([_ev("meco", 150, 1150.0), _ev("stage_sep", 151, 1151.0, "stage2")], tr)
    assert "meco" in kept and "stage_sep" in kept


def test_a_seco_after_the_peak_does_not_waive_the_data_after_it():                 # g22
    tr = {"stage2": _peaked(109, 100)}
    # SECO at T+95, before the peak: nothing more is needed after the peak
    kept, wh = _gate([_ev("seco", 95, 1095.0, "stage2"), _ev("peak_speed", 100, 1100.0, "stage2")], tr)
    assert "seco" in kept and "bound" not in kept["peak_speed"]
    # SECO at T+104, after the peak: the peak still needs 10 s of read data after it
    kept, wh = _gate([_ev("seco", 104, 1096.0, "stage2"), _ev("peak_speed", 100, 1100.0, "stage2")], tr)
    assert "seco" in kept
    assert kept["peak_speed"]["bound"] == "lower" and "data ends 9 s after" in wh["peak_speed"]["reason"]


def test_a_tainted_second_next_to_an_extreme_makes_it_a_bound():                  # g25
    tr = {"stage1": _peaked(300, 150)}
    kept, wh = _gate([_ev("peak_speed", 150, 1100.0)], tr)
    assert "bound" not in kept["peak_speed"]
    kept, wh = _gate([_ev("peak_speed", 150, 1100.0)], tr, taint={155})
    assert kept["peak_speed"]["bound"] == "lower"
    assert "uncertain stage identity" in wh["peak_speed"]["reason"]


def test_anomaly_loo_artifact_matches_the_readme():
    """The committed leave-one-out file is the one the README quotes (round 8: it was stale)."""
    loo = json.load(open(os.path.join(ROOT, "validation", "results", "anomaly_loo.json")))
    readme = open(os.path.join(ROOT, "README.md")).read()
    n, f = loo["event_compared"], loo["event_false_flags"]
    assert (n, f) == (20, 2)
    assert "makes %d event comparisons" % n in readme and "raises %d false flags" % f in readme
    flagged = {(k, e["key"], e["vehicle"]) for k, v in loo["flights"].items() for e in v["event_flags"]}
    assert flagged == {("ng25", "meco", "stage1"), ("u432", "peak_speed", "stage1")}

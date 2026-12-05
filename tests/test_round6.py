"""Round 6 tests: principle A (support.event_support), principle B (Starship stage identity
across a hole at staging), the pipeline glue, and anomaly rules D and F6-5."""
import numpy as np
import pandas as pd
import pytest

from flightreplay import anomaly, pipeline, support, vehicles


# ---------------------------------------------------------------- helpers

def _track(ts, speed, g=None, status="read", alt=None, slot="L"):
    ts = list(ts)
    n = len(ts)
    st = status if isinstance(status, list) else [status] * n
    return pd.DataFrame({
        "mt": np.asarray(ts, float),
        "speed_kmh": np.asarray(speed, float),
        "alt_km": np.asarray(alt if alt is not None else [100.0] * n, float),
        "speed_status": st, "alt_status": st,
        "proper_g": np.asarray(g if g is not None else [1.0] * n, float),
        "source_slot": [slot] * n,
    })


def _ev(key, t, value=None, vehicle="stage1", label=None):
    return {"key": key, "t": t, "value": value, "vehicle": vehicle,
            "label": label or key.upper(), "method": "m"}


def _support(events, tracks, slot_times=None):
    kept, withheld = support.event_support(events, tracks, slot_times)
    return {e["key"]: e for e in kept}, {w["key"]: w for w in withheld}


def _rng(a, b):
    return list(range(a, b + 1))


# ---------------------------------------------------------------- transitions

def test_transition_with_read_data_on_both_sides_is_kept():
    tr = {"stage1": _track(_rng(0, 200), [1000.0] * 201)}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert "seco" in kept and not wh


def test_transition_with_gap_just_before_is_withheld():
    ts = _rng(0, 96) + _rng(100, 200)            # step 96 -> 100 ends at the event
    tr = {"stage1": _track(ts, [1000.0] * len(ts))}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert "seco" not in kept
    assert wh["seco"]["reason"].startswith("gap of 4 s without read data (T+96..100)")


def test_transition_gap_of_three_seconds_inside_window_is_withheld():
    ts = _rng(0, 99) + _rng(102, 200)
    tr = {"stage1": _track(ts, [1000.0] * len(ts))}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert "seco" in wh and "seco" not in kept


def test_transition_two_second_steps_are_allowed():
    ts = list(range(0, 201, 2))
    tr = {"stage1": _track(ts, [1000.0] * len(ts))}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert "seco" in kept


def test_transition_data_starting_one_second_before_is_withheld():
    tr = {"stage1": _track(_rng(99, 200), [1000.0] * 102)}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert wh["seco"]["reason"] == "data starts 1 s before the event"


def test_transition_data_ending_one_second_after_is_withheld():
    tr = {"stage1": _track(_rng(0, 101), [1000.0] * 102)}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert wh["seco"]["reason"] == "data ends 1 s after the event"


def test_filled_or_modelled_samples_do_not_support():
    ts = _rng(0, 200)
    st = ["read" if not (95 <= t <= 105) else "filled" for t in ts]
    tr = {"stage1": _track(ts, [1000.0] * len(ts), status=st)}
    kept, wh = _support([_ev("seco", 100, 1000.0)], tr)
    assert "seco" in wh


def test_stage_sep_is_a_transition_and_slot_presence_bridges_support():
    ts = _rng(0, 96) + _rng(100, 200)
    tr = {"stage2": _track(ts, [1000.0] * len(ts))}
    ev = [_ev("stage_sep", 100, None, vehicle="stage2")]
    kept, wh = _support(ev, tr)
    assert "stage_sep" in wh
    kept, wh = _support(ev, tr, {"stage2": np.arange(90, 110, dtype=float)})
    assert "stage_sep" in kept


def test_liftoff_and_max_q_are_not_checked():
    tr = {"stage1": _track(_rng(50, 60), [1.0] * 11)}
    kept, wh = _support([_ev("liftoff", 0), _ev("max_q", 55, 30.0)], tr)
    assert set(kept) == {"liftoff", "max_q"} and not wh


def test_meco_with_thrust_ending_in_an_earlier_hole_is_withheld():
    # proper g 2 before the hole T+120..130, 0.2 after: the cutoff lies in the hole even
    # though a MECO is reported later (at T+140) with data on both sides
    ts = _rng(80, 120) + _rng(130, 200)
    g = [2.0 if t <= 120 else 0.2 for t in ts]
    tr = {"stage1": _track(ts, [5000.0] * len(ts), g=g)}
    kept, wh = _support([_ev("meco", 140, 5000.0)], tr)
    assert "meco" not in kept
    assert wh["meco"]["reason"].startswith("thrust ends in a gap of 10 s (T+120..130)")


def test_ses1_with_ignition_in_a_hole_after_meco_is_withheld():
    ts1 = _rng(80, 200)
    g1 = [2.0 if t <= 150 else 0.1 for t in ts1]
    ts2 = _rng(80, 152) + _rng(165, 300)
    g2 = [2.0 if t <= 150 else (0.1 if t <= 152 else 0.8) for t in ts2]
    tr = {"stage1": _track(ts1, [7000.0] * len(ts1), g=g1),
          "stage2": _track(ts2, [7000.0] * len(ts2), g=g2)}
    ev = [_ev("meco", 150, 7000.0), _ev("ses1", 170, 7000.0, vehicle="stage2")]
    kept, wh = _support(ev, tr)
    assert "meco" in kept
    assert wh["ses1"]["reason"].startswith("thrust resumes in a gap of 13 s (T+152..165)")


# ---------------------------------------------------------------- extremes

def _peak_track(hole=None, edge=990.0, end=200):
    ts = [t for t in _rng(0, end) if not (hole and hole[0] < t < hole[1])]
    v = [1000.0 if t == 100 else (edge if hole and t in hole else 500.0) for t in ts]
    return _track(ts, v)


def test_exact_peak_with_full_window_is_kept_exact():
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)], {"stage1": _peak_track()})
    assert "bound" not in kept["peak_speed"] and not wh


def test_peak_near_data_start_becomes_an_at_least_bound():
    ts = _rng(95, 200)
    v = [1000.0 if t == 100 else 500.0 for t in ts]
    kept, wh = _support([_ev("peak_speed", 100, 1000.0, label="Peak speed")],
                        {"stage1": _track(ts, v)})
    b = kept["peak_speed"]
    assert b["bound"] == "lower"
    assert b["label"] == "Peak speed, at least"
    assert b["value"] == 1000.0 and b["t"] == 100
    assert "LOWER BOUND" in b["method"]
    assert wh["peak_speed"]["bound"] == "lower"
    assert wh["peak_speed"]["reason"] == "data starts 5 s before the event"


def test_peak_hole_that_could_hide_more_gives_a_bound():
    tr = {"stage1": _peak_track(hole=(20, 30), edge=990.0)}
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)], tr)
    assert kept["peak_speed"]["bound"] == "lower"
    assert "could hide a larger value" in wh["peak_speed"]["reason"]


def test_peak_hole_with_low_edges_cannot_hide_more_and_stays_exact():
    # (200 + 200 + 212 * 4) / 2 = 624 < 1000
    tr = {"stage1": _peak_track(hole=(20, 24), edge=200.0)}
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)], tr)
    assert "bound" not in kept["peak_speed"] and not wh


def test_peak_hole_reach_uses_the_six_g_rate():
    # (900 + 900 + 212 * 1.5 ... ) edges 900, 3 s hole: (1800 + 636) / 2 = 1218 > 1000
    tr = {"stage1": _peak_track(hole=(20, 23), edge=900.0)}
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)], tr)
    assert kept["peak_speed"]["bound"] == "lower"
    # edges 600: (1200 + 636) / 2 = 918 < 1000, exact
    tr = {"stage1": _peak_track(hole=(20, 23), edge=600.0)}
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)], tr)
    assert "bound" not in kept["peak_speed"]


def test_reported_value_that_is_not_the_read_maximum_is_a_bound():
    ts = _rng(0, 200)
    v = [1000.0 if t == 100 else 500.0 for t in ts]
    kept, wh = _support([_ev("peak_speed", 100, 1100.0)], {"stage1": _track(ts, v)})
    assert kept["peak_speed"]["value"] == 1000.0
    assert wh["peak_speed"]["reason"] == "reported value is not a read sample"


def test_modelled_maximum_never_feeds_a_bound():
    ts = _rng(0, 200)
    v = [1200.0 if 140 <= t <= 160 else (1000.0 if t == 100 else 500.0) for t in ts]
    st = ["model" if 140 <= t <= 160 else "read" for t in ts]
    kept, wh = _support([_ev("apogee", 150, 1200.0)],
                        {"stage1": _track(ts, [1.0] * len(ts), status=st, alt=v)})
    assert kept["apogee"]["value"] == 1000.0 and kept["apogee"]["bound"] == "lower"


def test_extreme_without_read_samples_is_withheld():
    ts = _rng(0, 200)
    kept, wh = _support([_ev("peak_speed", 100, 1000.0)],
                        {"stage1": _track(ts, [1000.0] * len(ts), status="model")})
    assert "peak_speed" not in kept
    assert wh["peak_speed"]["reason"] == "no read samples" and "bound" not in wh["peak_speed"]


def test_peak_at_end_of_data_without_seco_is_a_bound():
    ts = _rng(0, 104)
    v = [float(t) for t in ts]
    kept, wh = _support([_ev("peak_speed", 104, 104.0)], {"stage1": _track(ts, v)})
    assert kept["peak_speed"]["bound"] == "lower"
    assert wh["peak_speed"]["reason"] == "data ends 0 s after the event"


def test_peak_after_a_supported_seco_needs_no_data_after():
    ts = _rng(0, 104)
    v = [float(t) for t in ts]
    # SECO at T+103 is not supported (data ends 1 s after): no coast waiver, peak is a bound
    kept, wh = _support([_ev("seco", 103, 103.0), _ev("peak_speed", 104, 104.0)],
                        {"stage1": _track(ts, v)})
    assert "seco" in wh and kept["peak_speed"]["bound"] == "lower"
    # SECO at T+100 is supported: the coast after it needs no data, peak at T+104 is exact
    kept, wh = _support([_ev("seco", 100, 100.0), _ev("peak_speed", 104, 104.0)],
                        {"stage1": _track(ts, v)})
    assert "seco" in kept and "bound" not in kept["peak_speed"] and not wh
    # a SECO after the peak gives no waiver
    kept, wh = _support([_ev("seco", 102, 102.0), _ev("peak_speed", 101, 101.0)],
                        {"stage1": _track(ts, [min(float(t), 101.0) for t in ts])})
    assert kept["peak_speed"]["bound"] == "lower"


def test_plateau_maximum_is_exact_at_any_sample_holding_it():
    ts = _rng(0, 200)
    alt = [150.0 if 95 <= t <= 105 else 100.0 for t in ts]
    kept, wh = _support([_ev("apogee", 100, 150.0)],
                        {"stage1": _track(ts, [1000.0] * len(ts), alt=alt)})
    assert "bound" not in kept["apogee"] and not wh


# ---------------------------------------------------------------- pipeline glue

def test_withheld_events_warn_and_raise_severity():
    warns = []
    sev = pipeline.withheld_warnings(
        [{"label": "SES-1", "reason": "r1"},
         {"label": "Peak speed", "reason": "r2", "bound": "lower"}], warns, "ok")
    assert sev == "warn"
    assert warns[0].startswith("SES-1 not reported: r1")
    assert warns[1].startswith("Peak speed reported only as a lower bound: r2")
    assert pipeline.withheld_warnings([], [], "ok") == "ok"
    assert pipeline.withheld_warnings([{"label": "x", "reason": "r"}], [], "high") == "high"


def test_slot_times_exclude_frames_whose_pairs_were_not_used():
    r = pd.DataFrame({"mt": [10.0, 11.0, 12.0], "clock_ok": [True] * 3,
                      "R1_present": [True] * 3, "R2_present": [False] * 3})
    tr = _track([10, 11, 12], [1.0] * 3, slot="R")
    assert pipeline._slot_times(r, {"stage2": tr})["stage2"].tolist() == [10.0, 11.0, 12.0]
    tr.attrs["unused_t"] = [11]
    assert pipeline._slot_times(r, {"stage2": tr})["stage2"].tolist() == [10.0, 12.0]


# ---------------------------------------------------------------- principle B (Starship)

def _row(mt, L1=None, L2=None, R1=None, R2=None):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=False)


def _stack(t0, t1):
    return [_row(t, R1=str(1000 + 40 * t), R2=str(round(0.5 * t, 1))) for t in range(t0, t1 + 1)]


def _ship_after(t0, t1):
    return [_row(t, L1=str(5000 + 40 * (t - 140)), L2="70") for t in range(t0, t1 + 1)]


def test_stack_rows_after_a_hole_before_separation_go_to_the_ship_only():
    # stack readings T+100..120, hole T+121..129, stack again T+130..140, then two vehicles
    rows = _stack(100, 120) + _stack(130, 140) + _ship_after(141, 160)
    tr = vehicles.build_tracks(pd.DataFrame(rows), "starship")
    b = tr["booster"]
    have = b.loc[b["speed_kmh"].notna(), "mt"].tolist()
    assert not any(130 <= t <= 140 for t in have)
    assert any(a <= 130 and 140 <= z for a, z in b.attrs["unassigned"])
    assert all(t in tr["ship"]["mt"].tolist() for t in range(130, 141))


def test_stack_rows_with_one_second_steps_stay_with_both():
    rows = _stack(100, 140) + _ship_after(141, 160)
    tr = vehicles.build_tracks(pd.DataFrame(rows), "starship")
    b = tr["booster"]
    have = b.loc[b["speed_kmh"].notna(), "mt"].tolist()
    assert all(t in have for t in range(100, 141))
    assert not b.attrs["unassigned"]


# ---------------------------------------------------------------- anomaly (D, F6-5)

def _doc(family, events, vehs=None, name="x"):
    return {"meta": {"name": name, "family": family}, "events": events, "vehicles": vehs or {}}


def _e(key, t, vehicle="ship", **kw):
    d = {"key": key, "t": t, "vehicle": vehicle}
    d.update(kw)
    return d


def test_uninformative_event_threshold_is_reported():
    # median 430, spread 50, threshold 3 * 50 = 150 s > 120 s
    th = anomaly.fit_thresholds({"a": _doc("starship", [_e("seco", 380)], name="a"),
                                 "b": _doc("starship", [_e("seco", 480)], name="b")})
    res = anomaly.assess(_doc("starship", [_e("seco", 430)]), "x", th)
    assert [u["key"] for u in res["uninformative"]] == ["seco"]
    th2 = anomaly.fit_thresholds({"a": _doc("starship", [_e("seco", 400)], name="a"),
                                  "b": _doc("starship", [_e("seco", 420)], name="b")})
    assert anomaly.assess(_doc("starship", [_e("seco", 410)]), "x", th2)["uninformative"] == []


def test_floor_bound_flag_is_low_confidence_even_with_many_baselines():
    docs = {n: _doc("starship", [_e("seco", 500)], name=n) for n in "abcd"}
    th = anomaly.fit_thresholds(docs)
    res = anomaly.assess(_doc("starship", [_e("seco", 510)]), "x", th)
    f = [x for x in res["flags"] if x.get("key") == "seco"][0]
    assert f["floor_bound"] is True and f["confidence"] == "low" and f["n"] == 4
    docs = {n: _doc("starship", [_e("seco", t)], name=n) for n, t in zip("abcd", (496, 498, 502, 504))}
    res = anomaly.assess(_doc("starship", [_e("seco", 530)]), "x", anomaly.fit_thresholds(docs))
    f = [x for x in res["flags"] if x.get("key") == "seco"][0]
    assert f["floor_bound"] is False and f["confidence"] == "normal"


def _flat(name, n_t=61, speed=1000.0):
    ts = list(range(n_t))
    return _doc("starship", [], {"ship": {"t": ts, "speed_kmh": [speed] * n_t, "alt_km": [10.0] * n_t,
                                          "speed_status": ["read"] * n_t,
                                          "alt_status": ["read"] * n_t}}, name=name)


def test_profile_flag_confidence_depends_on_baseline_count():
    two = anomaly.fit_thresholds({"a": _flat("a"), "b": _flat("b")})
    f = [x for x in anomaly.assess(_flat("x", speed=5000.0), "x", two)["flags"]
         if x["kind"] == "profile"]
    assert f and all(x["confidence"] == "low" for x in f)
    three = anomaly.fit_thresholds({"a": _flat("a"), "b": _flat("b"), "c": _flat("c")})
    f = [x for x in anomaly.assess(_flat("x", speed=5000.0), "x", three)["flags"]
         if x["kind"] == "profile"]
    assert f and all(x["confidence"] == "normal" for x in f)


def test_attach_status_incomplete_when_only_incomplete_items(tmp_path):
    import json
    th = anomaly.fit_thresholds({"a": _doc("starship", [_e("seco", 500)], name="a"),
                                 "b": _doc("starship", [_e("seco", 502)], name="b")})
    p = tmp_path / "th.json"
    p.write_text(json.dumps(th))
    doc = _doc("starship", [_e("seco", 501, bound="lower")])
    res = anomaly.attach(doc, "x", path=p, expected_sha256=None)
    assert res["flags"] == []
    assert res["status"] == "incomplete"
    doc = _doc("starship", [_e("seco", 501)])
    assert anomaly.attach(doc, "x", path=p, expected_sha256=None)["status"] == "ok"


def test_bound_and_withheld_events_are_never_flagged():
    th = anomaly.fit_thresholds({"a": _doc("starship", [_e("apogee", 400)], name="a"),
                                 "b": _doc("starship", [_e("apogee", 402)], name="b")})
    res = anomaly.assess(_doc("starship", [_e("apogee", 900, bound="lower")]), "x", th)
    assert res["flags"] == []
    assert "bound_only" in [i["status"] for i in res["incomplete"]]


def test_ship_altitude_band_seconds_fitted_on_modelled_data_are_not_compared():
    lo, hi = anomaly.MODELLED_BAND_SECONDS[("starship", "ship", "alt_km")]
    assert (lo, hi) == (139, 424)
    ts = list(range(100, 461))

    def d(name, bump=0.0):
        alt = [10.0 + (bump if lo <= t <= hi else 0.0) for t in ts]
        return _doc("starship", [], {"ship": {"t": ts, "speed_kmh": [1000.0] * len(ts),
                                              "alt_km": alt, "speed_status": ["read"] * len(ts),
                                              "alt_status": ["read"] * len(ts)}}, name=name)
    th = anomaly.fit_thresholds({"a": d("a"), "b": d("b")})
    res = anomaly.assess(d("x", bump=50.0), "x", th)
    assert not [f for f in res["flags"] if f.get("quantity") == "alt_km"]
    st = [i for i in res["incomplete"] if i.get("status") == "band_modelled"]
    assert st and st[0]["t0"] == 139 and st[0]["t1"] == 424 and st[0]["quantity"] == "alt_km"
    # outside the modelled seconds the band is still compared
    ts_out = [t for t in ts if t < lo or t > hi]
    alt = [10.0 + (50.0 if t > hi else 0.0) for t in ts]
    x = _doc("starship", [], {"ship": {"t": ts, "speed_kmh": [1000.0] * len(ts), "alt_km": alt,
                                       "speed_status": ["read"] * len(ts),
                                       "alt_status": ["read"] * len(ts)}}, name="x")
    assert [f for f in anomaly.assess(x, "x", th)["flags"] if f.get("quantity") == "alt_km"]
    assert ts_out


def test_bound_time_is_the_time_of_the_read_maximum_when_the_event_time_is_unsupported():
    ts = _rng(0, 200)
    v = [1000.0 if t == 60 else 500.0 for t in ts]
    kept, wh = _support([_ev("peak_speed", 100, 1100.0)], {"stage1": _track(ts, v)})
    assert kept["peak_speed"]["bound"] == "lower"
    assert kept["peak_speed"]["t"] == 60 and kept["peak_speed"]["value"] == 1000.0

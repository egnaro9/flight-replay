"""Round 6 tests: the pipeline glue and anomaly rules D and F6-5 (the principle A and B tests
were replaced in round 7, see test_round7.py)."""
import numpy as np
import pandas as pd
import pytest

from flightreplay import anomaly, gate, pipeline, vehicles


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


def _support(events, tracks):
    """gate.gate on the given events only (expected-but-missing entries are dropped)."""
    keys = {e["key"] for e in events}
    kept, withheld = gate.gate(events, tracks, "falcon")
    return ({e["key"]: e for e in kept}, {w["key"]: w for w in withheld if w["key"] in keys})


def _rng(a, b):
    return list(range(a, b + 1))


# Round 7: the support.event_support tests (11 transition and 11 extreme tests) were removed
# with support.py; the same rules, now one gate (gate.gate), are tested in test_round7.py.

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


# Round 7: _slot_times (slot presence as support) and the Starship STACK_HOLE_S rule are
# gone. Slot presence is never support (test_round7), and booster stack copies are kept only up
# to MECO + 3 s, or to the last sample under thrust when MECO is undecided (pipeline).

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

"""Anomaly flags: thresholds from normal flights only. ss14 is held out and is
not loaded or assessed in this file."""
import json
from pathlib import Path

import pytest

from flightreplay import anomaly

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
NORMALS = ("f9a", "f9b", "nrol", "old23", "ng25", "u432", "ss13", "ss15")
HOLDOUT = ("ss14",)


def _ev(key, t, vehicle):
    return {"key": key, "t": t, "vehicle": vehicle}


def _doc(family, events, vehicles=None, name="x"):
    return {"meta": {"name": name, "family": family}, "events": events,
            "vehicles": vehicles or {}}


def _veh(ts, speed, alt, vehicle="ship"):
    return {vehicle: {"t": list(ts), "speed_kmh": list(speed), "alt_km": list(alt),
                      "speed_status": ["read"] * len(ts),
                      "alt_status": ["read"] * len(ts)}}


def test_fit_refuses_a_held_out_name():
    docs = {"ss14": _doc("starship", []), "ss13": _doc("starship", [])}
    with pytest.raises(ValueError, match="ss14"):
        anomaly.fit_thresholds(docs, holdout=HOLDOUT)


def test_event_flag_and_leave_one_out_with_synthetic_starships():
    # three normal-like flights: SECO 488, 490, 491. spread from all three is
    # 2 s, T = 3 * 2 = 6. A fourth flight at 491 is inside; one at 500 is not.
    a = _doc("starship", [_ev("seco", 488, "ship")], name="a")
    b = _doc("starship", [_ev("seco", 490, "ship")], name="b")
    c = _doc("starship", [_ev("seco", 491, "ship")], name="c")
    th = anomaly.fit_thresholds({"a": a, "b": b, "c": c}, holdout=HOLDOUT)
    st = th["families"]["starship"]["event_stats"]["seco|ship"]
    assert st["median"] == 490
    assert st["spread"] == 2
    assert st["threshold"] == 6
    inside = _doc("starship", [_ev("seco", 491, "ship")], name="d")
    r = anomaly.assess(inside, "d", th)
    assert r["flags"] == []
    far = _doc("starship", [_ev("seco", 500, "ship")], name="e")
    r = anomaly.assess(far, "e", th)
    assert len(r["flags"]) == 1
    f = r["flags"][0]
    assert f["key"] == "seco" and f["vehicle"] == "ship"
    assert f["t"] == 500 and f["baseline_median"] == 490
    assert f["deviation"] == 10 and f["threshold"] == 6
    assert set(f["baseline_names"]) == {"a", "b", "c"}
    loo = anomaly.leave_one_out({"a": a, "b": b, "c": c}, holdout=HOLDOUT)
    assert all(not v["flags"] for v in loo.values())


def test_fail_closed_without_two_baselines():
    one = _doc("starship", [_ev("seco", 488, "ship")], name="a")
    th = anomaly.fit_thresholds({"a": one}, holdout=HOLDOUT)
    flight = _doc("starship", [_ev("seco", 600, "ship")], name="b")
    r = anomaly.assess(flight, "b", th)
    assert r["flags"] == []
    inc = [i for i in r["incomplete"] if i.get("key") == "seco"]
    assert len(inc) == 1 and inc[0]["status"] == "no_baseline"
    assert r["ok"] is False


def test_profile_run_and_coverage_gap():
    ts = list(range(0, 30))
    def ship(speed):
        return _veh(ts, speed, [1.0] * 30, "ship")
    base_v = [100.0 + t for t in ts]
    a = _doc("starship", [], ship(base_v), "a")
    b = _doc("starship", [], ship([v + 1 for v in base_v]), "b")
    # flight follows the baselines then jumps by 2000 km/h for 8 s, and has a 12 s hole
    v = list(base_v)
    for t in range(10, 18):
        v[t] = base_v[t] + 2000
    # hole at 20..31 is after data ends... put a hole in the middle after the jump
    ts2 = [t for t in ts if not (20 <= t <= 31)]  # 20-29 gone (10 s)
    v2 = [v[t] for t in ts2]
    alt2 = [1.0] * len(ts2)
    flight = _doc("starship", [], _veh(ts2, v2, alt2, "ship"), "f")
    th = anomaly.fit_thresholds({"a": a, "b": b}, holdout=HOLDOUT)
    r = anomaly.assess(flight, "f", th)
    kinds = {(f["kind"], f.get("quantity"), f.get("t0"), f.get("t1")) for f in r["flags"]}
    assert ("profile", "speed_kmh", 10, 17) in kinds
    gaps = [i for i in r["incomplete"] if i["status"] == "coverage_gap"]
    assert any(i["t0"] == 20 and i["t1"] == 29 and i["quantity"] == "speed_kmh" for i in gaps)


def test_falcon_profiles_are_not_compared():
    ts = list(range(0, 20))
    def stg(speed, name):
        return _doc("falcon", [], _veh(ts, speed, [1.0] * 20, "stage1"), name)
    a = stg([100] * 20, "a")
    b = stg([101] * 20, "b")
    far = stg([5000] * 20, "c")
    th = anomaly.fit_thresholds({"a": a, "b": b}, holdout=HOLDOUT)
    assert th["families"]["falcon"]["profile_bands"] == {}
    r = anomaly.assess(far, "c", th)
    assert all(f["kind"] != "profile" for f in r["flags"])


@pytest.fixture(scope="module")
def normal_docs():
    return {n: anomaly.load_doc(RUNS / n) for n in NORMALS}


@pytest.fixture(scope="module")
def frozen(normal_docs):
    return anomaly.fit_thresholds(normal_docs, holdout=HOLDOUT)


def test_normals_have_no_flags_against_the_frozen_thresholds(normal_docs, frozen):
    for n, doc in normal_docs.items():
        r = anomaly.assess(doc, n, frozen)
        assert r["flags"] == [], n


def test_frozen_threshold_other_flight_median_check_in_sample(normal_docs, frozen):
    # NOT leave-one-out: T is the frozen threshold, fit on all normals including the
    # flight under test (in sample). Only the median is recomputed on the other flights.
    # The true leave-one-out (refit T) is scripts/anomaly_loo.py and has false flags.
    for name, doc in normal_docs.items():
        fam = anomaly._family(doc)
        stats = frozen["families"][fam]["event_stats"]
        ev = anomaly.event_index(doc.get("events"))
        for (key, veh), t in ev.items():
            if key not in anomaly.COMPARE_KEYS:
                continue
            st = stats.get(anomaly._ekey(key, veh))
            if not st or st["n"] < 2:
                continue
            peers = [ti for n, ti in zip(st["names"], st["times"]) if n != name]
            if len(peers) < 2:
                continue
            from statistics import median
            m = median(peers)
            assert abs(t - m) <= st["threshold"], (name, key, veh, t, m, st["threshold"])


def test_fitter_script_refuses_to_include_ss14(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "fit_anomaly_thresholds", ROOT / "scripts" / "fit_anomaly_thresholds.py")
    fit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fit)
    assert "ss14" in fit.HOLDOUT and "ss14" not in fit.NORMALS
    out = tmp_path / "th.json"
    rc = fit.main(["--runs", str(RUNS), "-o", str(out)])
    assert rc == 0
    th = json.loads(out.read_text(encoding="utf-8"))
    assert "ss14" not in th["baseline_names"]
    assert all("ss14" not in fam["baseline_names"]
               for fam in th["families"].values())


FROZEN_SHA = "aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192"


def test_frozen_file_hash_has_not_changed():
    path = ROOT / "data" / "anomaly_thresholds.json"
    assert anomaly.sha256_file(path) == FROZEN_SHA
    th = anomaly.load_thresholds(path)
    assert "ss14" not in th["baseline_names"]


def test_flight14_seco_is_flagged_against_the_frozen_thresholds():
    # assessed only after the freeze commit (76424d5); the frozen file was not edited
    path = ROOT / "data" / "anomaly_thresholds.json"
    assert anomaly.sha256_file(path) == FROZEN_SHA
    r = anomaly.assess(anomaly.load_doc(RUNS / "ss14"), "ss14",
                       anomaly.load_thresholds(path))
    hit = [f for f in r["flags"] if f["kind"] == "event" and f["key"] == "seco"
           and f["vehicle"] == "ship"]
    assert len(hit) == 1
    f = hit[0]
    assert f["t"] == 506
    assert f["baseline_median"] == 489.5
    assert f["deviation"] == 16.5
    assert f["threshold"] == 4.5
    assert f["baseline_names"] == ["ss13", "ss15"]
    assert "anomaly: seco (ship) at T+8:26" in anomaly.flag_warning(f)


def test_pipeline_source_calls_attach():
    src = (ROOT / "flightreplay" / "pipeline.py").read_text(encoding="utf-8")
    assert "_anomaly.attach(doc, name, warns=warns)" in src


# Director-written (Grok Bot), round 5 (F5-2): the true leave-one-out refits T on the
# other normals. It is documented in README and BUILD_LOG with these counts.
def test_true_leave_one_out_counts_on_normals(normal_docs):
    res = anomaly.leave_one_out(normal_docs, holdout=HOLDOUT)
    compared = {n: r["n_event_compared"] for n, r in res.items()}
    flags = {n: sorted((f["key"], f["vehicle"]) for f in r["flags"] if f["kind"] == "event")
             for n, r in res.items()}
    for n, r in res.items():
        for f in r["flags"]:
            assert n not in f["baseline_names"]
    assert compared["ss13"] == 0 and compared["ss15"] == 0   # Starship: no out-of-sample check
    # round 10 (N4, rule 7f): f9a, old23 and u432 stage 1 peak speed are at least bounds (a read
    # value within 2 percent far from the maximum), so they are not compared: 20 -> 17, and the
    # u432 peak false flag goes with it
    assert sum(compared.values()) == 17   # 20 in rounds 7 to 10 before rule 7f; 30 before round 6, 23 before round 7: round 7 also withholds nrol MECO and boostback (gap T+120..132)
    # Round 7: ng25 MECO (T+2:17, 12.5 s before the other flights, threshold 4.5 s) and u432
    # peak speed (+220 s: its data ends late in the coast) are flagged; both are false flags on
    # real flights, reported in README. f9b stage 2 peak is a bound and no longer flagged.
    assert flags == {"f9a": [], "f9b": [], "nrol": [], "old23": [],
                     "ng25": [("meco", "stage1")],
                     "u432": [], "ss13": [], "ss15": []}


# Director-written (Grok Bot), round 5: kill mutants a07 (assess accepts n=1 stats) and
# a16 (family with one baseline flight accepted) with hand-made thresholds.
def _hand_thresholds(baseline_names, n, threshold):
    return {"constants": {}, "families": {"starship": {
        "baseline_names": list(baseline_names),
        "event_stats": {anomaly._ekey("seco", "ship"): {
            "n": n, "median": 490.0, "spread": 1.0, "threshold": threshold,
            "names": list(baseline_names), "times": [490.0] * n}},
        "profile_bands": {}}}}


def test_event_stat_with_one_baseline_is_not_compared_even_with_a_threshold():
    doc = _doc("starship", [_ev("seco", 600, "ship")])
    r = anomaly.assess(doc, "x", _hand_thresholds(["a", "b"], 1, 3.0))
    assert r["flags"] == []
    assert [i["status"] for i in r["incomplete"]] == ["no_baseline"]


def test_family_with_one_baseline_flight_is_incomplete():
    doc = _doc("starship", [_ev("seco", 600, "ship")])
    r = anomaly.assess(doc, "x", _hand_thresholds(["a"], 2, 3.0))
    assert any(i["kind"] == "family" and i["status"] == "no_baseline" for i in r["incomplete"])
    assert r["ok"] is False

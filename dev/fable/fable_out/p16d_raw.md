=== FILE: tests/test_anomaly_r5.py ===
from flightreplay import anomaly


def _ev(key, t, vehicle):
    return {"key": key, "t": t, "vehicle": vehicle}


def _doc(family, events, vehicles=None, name="x"):
    return {
        "meta": {"name": name, "family": family},
        "events": events,
        "vehicles": vehicles or {},
    }


def _veh(ts, speed, alt, vehicle="ship", sst=None, ast=None):
    ts = list(ts)
    return {
        vehicle: {
            "t": ts,
            "speed_kmh": list(speed),
            "alt_km": list(alt),
            "speed_status": sst or ["read"] * len(ts),
            "alt_status": ast or ["read"] * len(ts),
        }
    }


def _seco_docs(times, names="abc"):
    return {
        n: _doc("starship", [_ev("seco", t, "ship")], name=n)
        for n, t in zip(names, times)
    }


def _flat_doc(name, lo=0, hi=60, speed=1000.0, alt=10.0):
    ts = list(range(lo, hi + 1))
    return _doc(
        "starship", [], _veh(ts, [speed] * len(ts), [alt] * len(ts)), name=name
    )


def _flat_baselines(hi=60):
    return {"a": _flat_doc("a", hi=hi), "b": _flat_doc("b", hi=hi)}


def _bump_flight(start, length, delta, hi=60):
    ts = list(range(0, hi + 1))
    speed = [1000.0 + (delta if start <= t < start + length else 0.0) for t in ts]
    return _doc("starship", [], _veh(ts, speed, [10.0] * len(ts)))


def _seco_flags(res):
    return [f for f in res["flags"] if f.get("key") == "seco"]


def _statuses(res):
    return [i.get("status") for i in res["incomplete"]]


def test_early_cutoff_flagged():
    th = anomaly.fit_thresholds(_seco_docs([488, 490, 491]))
    st = th["families"]["starship"]["event_stats"]["seco|ship"]
    assert st["n"] == 3
    assert st["median"] == 490
    assert st["threshold"] == 6
    res = anomaly.assess(_doc("starship", [_ev("seco", 480, "ship")]), "x", th)
    flags = _seco_flags(res)
    assert len(flags) == 1
    assert flags[0]["deviation"] < 0
    assert res["ok"] is False


def test_single_baseline_no_threshold_no_flag():
    th = anomaly.fit_thresholds(_seco_docs([488], names="a"))
    stats = th["families"]["starship"].get("event_stats", {}).get("seco|ship")
    if stats is not None:
        assert stats["threshold"] is None
        assert stats["n"] == 1
    res = anomaly.assess(_doc("starship", [_ev("seco", 600, "ship")]), "x", th)
    assert res["flags"] == []
    assert "no_baseline" in _statuses(res)
    assert res["ok"] is False


def test_negative_times_ignored_in_profiles():
    ts = list(range(-5, 41))
    docs = {}
    for n in ("a", "b"):
        speed = [1e6 if t < 0 else 1000.0 for t in ts]
        alt = [1e6 if t < 0 else 10.0 for t in ts]
        docs[n] = _doc("starship", [], _veh(ts, speed, alt), name=n)
    th = anomaly.fit_thresholds(docs)
    bands = th["families"]["starship"]["profile_bands"]["ship"]["speed_kmh"]["bands"]
    assert len(bands) > 0
    assert all(b["t"] >= 0 for b in bands)
    assert all(b["median"] == 1000.0 for b in bands)
    assert all(b["threshold"] == 90 for b in bands)


def test_model_samples_not_used():
    ts = list(range(0, 41))
    a = _flat_doc("a", hi=40)
    sst = ["model" if 10 <= t <= 20 else "read" for t in ts]
    speed = [9999.0 if 10 <= t <= 20 else 1000.0 for t in ts]
    b = _doc("starship", [], _veh(ts, speed, [10.0] * len(ts), sst=sst), name="b")
    th = anomaly.fit_thresholds({"a": a, "b": b})
    bands = th["families"]["starship"]["profile_bands"]["ship"]["speed_kmh"]["bands"]
    at15 = [r for r in bands if r["t"] == 15]
    assert all(r["median"] == 1000.0 and r["n"] == 1 for r in at15)
    assert all(r["median"] != 9999.0 for r in bands)

    th2 = anomaly.fit_thresholds({"a": a, "c": _flat_doc("c", hi=40)})
    flight = _doc(
        "starship",
        [],
        _veh(
            ts,
            [123456.0] * len(ts),
            [5000.0] * len(ts),
            sst=["model"] * len(ts),
            ast=["model"] * len(ts),
        ),
    )
    res = anomaly.assess(flight, "x", th2)
    assert res["flags"] == []
    assert "low_coverage" in _statuses(res)


def test_first_duplicate_event_wins():
    th = anomaly.fit_thresholds(_seco_docs([488, 490, 491]))
    flight = _doc(
        "starship", [_ev("seco", 488, "ship"), _ev("seco", 600, "ship")]
    )
    res = anomaly.assess(flight, "x", th)
    assert res["flags"] == []
    assert res["n_event_compared"] == 1


def test_short_run_not_flagged_long_run_flagged():
    th = anomaly.fit_thresholds(_flat_baselines())
    short = anomaly.assess(_bump_flight(20, 3, 500.0), "x", th)
    assert short["flags"] == []
    long = anomaly.assess(_bump_flight(20, 6, 500.0), "x", th)
    assert len(long["flags"]) >= 1
    assert long["ok"] is False


def test_just_outside_one_threshold_flagged():
    th = anomaly.fit_thresholds(_flat_baselines())
    bands = th["families"]["starship"]["profile_bands"]["ship"]["speed_kmh"]["bands"]
    assert all(b["threshold"] == 90 for b in bands)
    res = anomaly.assess(_bump_flight(20, 10, 120.0), "x", th)
    assert len(res["flags"]) >= 1
    inside = anomaly.assess(_bump_flight(20, 10, 60.0), "x", th)
    assert inside["flags"] == []


def test_leave_one_out_excludes_self():
    docs = _seco_docs([488, 490, 520])
    out = anomaly.leave_one_out(docs)
    assert set(out) == {"a", "b", "c"}
    flags = _seco_flags(out["c"])
    assert len(flags) == 1
    assert abs(flags[0]["deviation"] - 31) < 1e-9
    assert "c" not in flags[0]["baseline_names"]
    assert set(flags[0]["baseline_names"]) == {"a", "b"}
    assert _seco_flags(out["a"]) == []


def test_not_in_flight():
    th = anomaly.fit_thresholds(_seco_docs([488, 490], names="ab"))
    res = anomaly.assess(_doc("starship", []), "x", th)
    assert res["ok"] is False
    assert res["flags"] == []
    hits = [i for i in res["incomplete"] if i.get("status") == "not_in_flight"]
    assert len(hits) == 1
    assert hits[0]["key"] == "seco"


def test_low_coverage():
    th = anomaly.fit_thresholds(_flat_baselines(hi=89))
    ts = [t for t in range(0, 90) if t % 9 < 4]
    flight = _doc("starship", [], _veh(ts, [1000.0] * len(ts), [10.0] * len(ts)))
    res = anomaly.assess(flight, "x", th)
    hits = [i for i in res["incomplete"] if i.get("status") == "low_coverage"]
    assert any("ship" in str(i) and "speed_kmh" in str(i) for i in hits)
    assert res["flags"] == []
    assert res["ok"] is False


def test_bound_only():
    th = anomaly.fit_thresholds(_seco_docs([488, 490, 491]))
    ev = _ev("seco", 600, "ship")
    ev["bound"] = "lower"
    res = anomaly.assess(_doc("starship", [ev]), "x", th)
    assert res["flags"] == []
    assert "bound_only" in _statuses(res)
    assert res["n_event_compared"] == 0


def test_attach_missing_file(tmp_path):
    path = str(tmp_path / "none.json")
    doc = _doc("starship", [_ev("seco", 600, "ship")])
    warns = []
    res = anomaly.attach(doc, "x", path=path, warns=warns)
    assert res["status"] == "unavailable"
    assert res["flags"] == []
    assert doc["anomalies"]["status"] == "unavailable"
    assert "no_thresholds" in _statuses(res)
    hits = [w for w in warns if w.startswith("anomaly flags unavailable:")]
    assert len(hits) == 1
    assert "none.json" in hits[0]


def test_attach_truncated_file(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text('{"families": {"starship": {"event_st')
    doc = _doc("starship", [_ev("seco", 600, "ship")])
    warns = []
    res = anomaly.attach(doc, "x", path=str(p), warns=warns, expected_sha256=None)
    assert res["status"] == "unavailable"
    assert res["flags"] == []
    assert "thresholds_unreadable" in _statuses(res)
    hits = [w for w in warns if w.startswith("anomaly flags unavailable:")]
    assert len(hits) == 1


def test_attach_hash_mismatch_then_match(tmp_path):
    th = anomaly.fit_thresholds(_seco_docs([488, 490, 491]))
    path = str(tmp_path / "th.json")
    anomaly.save_thresholds(path, th)

    doc = _doc("starship", [_ev("seco", 600, "ship")])
    warns = []
    res = anomaly.attach(doc, "x", path=path, warns=warns)
    assert res["status"] == "unavailable"
    assert "thresholds_mismatch" in _statuses(res)
    assert res["flags"] == []
    assert any(w.startswith("anomaly flags unavailable:") for w in warns)

    doc2 = _doc("starship", [_ev("seco", 600, "ship")])
    warns2 = []
    res2 = anomaly.attach(
        doc2, "x", path=path, warns=warns2,
        expected_sha256=anomaly.sha256_file(path),
    )
    assert res2["status"] == "flagged"
    assert doc2["anomalies"]["status"] == "flagged"
    flags = _seco_flags(res2)
    assert len(flags) == 1
    assert flags[0]["confidence"] == "normal"
    assert any(w.startswith("anomaly: seco") for w in warns2)
    assert not any(w.startswith("anomaly flags unavailable:") for w in warns2)


def test_low_confidence_with_two_baselines():
    th = anomaly.fit_thresholds(_seco_docs([488, 491], names="ab"))
    res = anomaly.assess(_doc("starship", [_ev("seco", 506, "ship")]), "x", th)
    flags = _seco_flags(res)
    assert len(flags) == 1
    assert flags[0]["confidence"] == "low"
    assert flags[0]["n"] == 2


def test_real_frozen_file_through_attach():
    doc = _doc("starship", [])
    warns = []
    res = anomaly.attach(doc, "x", warns=warns)
    assert res["status"] != "unavailable"
    assert not any(w.startswith("anomaly flags unavailable:") for w in warns)
    assert "not_in_flight" in _statuses(res)
    assert res["flags"] == []
    assert any(w.startswith("anomaly check not assessed:") for w in warns)
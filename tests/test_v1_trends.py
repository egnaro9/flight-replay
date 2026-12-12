import json
from pathlib import Path

from flightreplay.insights import build, trends

REPO = Path(__file__).resolve().parents[1]


def ev(key, t, value=None, vehicle="stage1", bound=None):
    e = {"key": key, "label": key, "t": t, "value": value, "vehicle": vehicle}
    if bound is not None:
        e["bound"] = bound
    return e


def mk(root, name, events, family="F9", withheld=None, title=None):
    d = root / "runs" / name
    d.mkdir(parents=True)
    doc = {"meta": {"name": name, "family": family, "title": title or name},
           "vehicles": {}, "events": events, "events_withheld": withheld or []}
    (d / "telemetry.json").write_text(json.dumps(doc), encoding="utf-8")
    return d


def run(root, name):
    d = root / "runs" / name
    doc = json.loads((d / "telemetry.json").read_text(encoding="utf-8"))
    ctx = {"run_dir": d, "root": root, "name": name, "own_names": [name],
           "family": doc["meta"].get("family")}
    return trends.section(doc, ctx)


def item(sec, key, vehicle="stage1"):
    hits = [i for i in sec["items"] if i["key"] == key and i["vehicle"] == vehicle]
    assert len(hits) == 1
    return hits[0]


def corpus(root):
    mk(root, "a", [ev("meco", 150.0, 8000.0)])
    mk(root, "b", [ev("meco", 152.0, 8100.0)])
    mk(root, "c", [ev("meco", 156.0, 8300.0)])


def test_constants_pinned():
    assert trends.SECTION_NAME == "trends"
    assert trends.SOURCE == "runs/*/telemetry.json events"
    assert trends.SOURCE_THIS == "telemetry.json events"
    assert trends.LAUNCHES_REL == "data/launches.json"
    assert trends.KEYS == ("meco", "stage_sep", "max_q", "seco", "peak_speed", "apogee", "boostback_end")
    assert trends.MIN_EXACT == 2
    assert trends.ROUND_DIGITS == 3
    assert trends.TAG_EXACT == "exact"
    assert trends.TAG_BOUND == "lower bound"
    assert trends.TAG_WITHHELD == "withheld"
    assert trends.STATUS_ASSESSED == "assessed"
    assert trends.STATUS_TOO_FEW == "not assessed: fewer than 2 exact flights"
    assert trends.STATUS_NO_FAMILY == "not assessed: family unknown"
    assert trends.ORDER_DATE == "launch date"
    assert trends.ORDER_NAME == "name"
    assert trends.ID_FIELDS == ("name", "id", "run", "slug")
    assert trends.DATE_FIELDS == ("date", "launch_date", "date_utc", "net")
    assert len(trends.MONTHS) == 12 and trends.MONTHS[0] == "january" and trends.MONTHS[11] == "december"


def test_registry_appended_and_existing_kept():
    names = [n for n, _ in build.SECTIONS]
    assert names[0] == "events"
    assert names[-1] == "trends"
    assert len(names) == len(set(names)) and len(names) >= 6
    assert dict(build.SECTIONS)["trends"] is trends.section


def test_stats_delta_rank(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0)])
    sec = run(tmp_path, "me")
    assert sec["status"] == "assessed" and sec["source"] == trends.SOURCE
    it = item(sec, "meco")
    assert it["status"] == "assessed" and it["source"] == trends.SOURCE
    assert [f["flight"] for f in it["flights"]] == ["a", "b", "c"]
    assert all(f["tag"] == "exact" for f in it["flights"])
    assert it["t"] == {"n": 3, "median": 152.0, "min": 150.0, "max": 156.0,
                       "delta_to_median": 3.0, "rank": 3, "rank_of": 4,
                       "this_status": "assessed", "status": "assessed", "source": trends.SOURCE}
    assert it["value"]["median"] == 8100.0 and it["value"]["delta_to_median"] == 0.0
    assert it["value"]["rank"] == 2 and it["value"]["rank_of"] == 4
    assert it["this"]["tag"] == "exact" and it["this"]["status"] == "assessed"
    assert it["this"]["source"] == trends.SOURCE_THIS


def test_own_run_and_other_family_excluded(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "heavy", [ev("meco", 999.0, 1.0)], family="FH")
    mk(tmp_path, "nofam", [ev("meco", 998.0, 1.0)], family=None)
    mk(tmp_path, "me", [ev("meco", 1.0, 1.0)])
    it = item(run(tmp_path, "me"), "meco")
    assert [f["flight"] for f in it["flights"]] == ["a", "b", "c"]
    assert it["t"]["max"] == 156.0 and it["t"]["min"] == 150.0


def test_bounds_listed_never_in_stats(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "d", [ev("meco", 10.0, 5.0, bound="lower")])
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0)])
    it = item(run(tmp_path, "me"), "meco")
    assert it["bounds"] == [{"flight": "d", "t": 10.0, "value": 5.0, "tag": "lower bound"}]
    assert it["t"]["n"] == 3 and it["t"]["min"] == 150.0
    assert it["value"]["n"] == 3 and it["value"]["min"] == 8000.0
    assert "d" not in [f["flight"] for f in it["flights"]]


def test_fewer_than_two_exact_not_assessed(tmp_path):
    mk(tmp_path, "a", [ev("meco", 150.0, 8000.0)])
    mk(tmp_path, "b", [ev("meco", 152.0, 8100.0, bound="lower")])
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0)])
    sec = run(tmp_path, "me")
    it = item(sec, "meco")
    assert it["status"] == "not assessed: fewer than 2 exact flights"
    assert it["t"]["n"] == 1
    for k in ("median", "min", "max", "delta_to_median", "rank", "rank_of"):
        assert it["t"][k] is None and it["value"][k] is None
    assert sec["status"] == "not assessed: fewer than 2 exact flights"


def test_exactly_two_exact_is_assessed(tmp_path):
    mk(tmp_path, "a", [ev("meco", 150.0)])
    mk(tmp_path, "b", [ev("meco", 152.0)])
    mk(tmp_path, "me", [ev("meco", 155.0)])
    it = item(run(tmp_path, "me"), "meco")
    assert it["t"]["status"] == "assessed" and it["t"]["median"] == 151.0
    assert it["value"]["status"] == "not assessed: fewer than 2 exact flights"
    assert it["value"]["n"] == 0


def test_this_flight_bound_withheld(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0, bound="lower")])
    it = item(run(tmp_path, "me"), "meco")
    assert it["this"]["tag"] == "lower bound"
    assert it["this"]["status"].startswith("withheld: ")
    assert it["t"]["median"] == 152.0
    assert it["t"]["delta_to_median"] is None and it["t"]["rank"] is None
    assert it["t"]["this_status"].startswith("withheld: ")
    assert it["value"]["delta_to_median"] is None and it["value"]["rank"] is None


def test_this_flight_absent_and_withheld_reason(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [])
    it = item(run(tmp_path, "me"), "meco")
    assert it["this"]["status"] == "not assessed: event absent in this flight"
    assert it["t"]["delta_to_median"] is None
    mk(tmp_path, "me2", [], withheld=[{"key": "meco", "vehicle": "stage1", "reason": "overlay frozen"}])
    it = item(run(tmp_path, "me2"), "meco")
    assert it["this"]["status"] == "withheld: overlay frozen" and it["this"]["tag"] == "withheld"
    assert it["t"]["rank"] is None


def test_unrecognised_bound_and_missing_time_never_used(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "d", [ev("meco", 1.0, 1.0, bound="upper")])
    mk(tmp_path, "e", [ev("meco", None, 1.0)])
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0, bound="upper")])
    it = item(run(tmp_path, "me"), "meco")
    assert it["t"]["n"] == 3 and it["t"]["min"] == 150.0
    assert sorted(x["flight"] for x in it["excluded"]) == ["d", "e"]
    assert all(x["status"].startswith("withheld: ") for x in it["excluded"])
    assert it["this"]["tag"] == "withheld" and it["t"]["delta_to_median"] is None


def test_duplicate_events_excluded(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "d", [ev("meco", 1.0, 1.0), ev("meco", 2.0, 2.0)])
    mk(tmp_path, "me", [ev("meco", 155.0), ev("meco", 156.0)])
    it = item(run(tmp_path, "me"), "meco")
    assert it["t"]["n"] == 3 and it["t"]["min"] == 150.0
    assert [x["flight"] for x in it["excluded"]] == ["d"]
    assert it["this"]["status"] == "withheld: more than one event with this key and vehicle"
    assert it["t"]["delta_to_median"] is None


def test_unreadable_run_warned(tmp_path):
    corpus(tmp_path)
    bad = tmp_path / "runs" / "bad"
    bad.mkdir()
    (bad / "telemetry.json").write_text("{not json", encoding="utf-8")
    mk(tmp_path, "me", [ev("meco", 155.0)])
    sec = run(tmp_path, "me")
    assert [w["flight"] for w in sec["warnings"]] == ["bad"]
    assert sec["warnings"][0]["status"].startswith("withheld: telemetry.json unreadable")
    assert item(sec, "meco")["t"]["n"] == 3


def test_family_unknown_and_no_corpus(tmp_path):
    mk(tmp_path, "me", [ev("meco", 155.0)], family=None)
    sec = run(tmp_path, "me")
    assert sec["status"] == "not assessed: family unknown" and sec["items"] == []
    mk(tmp_path, "solo", [ev("meco", 155.0)], family="X")
    sec = run(tmp_path, "solo")
    assert sec["status"] == "not assessed: no other flights of family X under runs/"
    assert item(sec, "meco")["status"] == "not assessed: fewer than 2 exact flights"


def test_rank_ties_and_rounding_and_vehicles(tmp_path):
    mk(tmp_path, "a", [ev("apogee", 1.23456, 100.0, vehicle="stage2"), ev("meco", 5.0)])
    mk(tmp_path, "b", [ev("apogee", 2.0, 100.0, vehicle="stage2")])
    mk(tmp_path, "me", [ev("apogee", 2.0, 100.0, vehicle="stage2")])
    sec = run(tmp_path, "me")
    assert [(i["key"], i["vehicle"]) for i in sec["items"]] == [("meco", "stage1"), ("apogee", "stage2")]
    it = item(sec, "apogee", "stage2")
    assert it["flights"][0]["t"] == 1.235 and it["t"]["min"] == 1.235
    assert it["t"]["median"] == 1.617
    assert it["t"]["rank"] == 2 and it["value"]["rank"] == 1
    assert item(sec, "meco")["status"] == "not assessed: fewer than 2 exact flights"


def test_keys_outside_list_ignored(tmp_path):
    mk(tmp_path, "a", [ev("liftoff", 0.0)])
    mk(tmp_path, "b", [ev("liftoff", 0.0)])
    mk(tmp_path, "me", [ev("liftoff", 0.0)])
    assert run(tmp_path, "me")["items"] == []


def test_order_by_launch_date(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [ev("meco", 155.0)])
    (tmp_path / "data").mkdir()
    launches = [{"name": "a", "title": "Mission A, March 3, 2024"},
                {"name": "b", "title": "Mission B 2023-01-05"},
                {"name": "c", "title": "Mission C 14 Feb 2024"}]
    (tmp_path / "data" / "launches.json").write_text(json.dumps(launches), encoding="utf-8")
    sec = run(tmp_path, "me")
    assert sec["order"] == "launch date"
    assert [f["flight"] for f in sec["flights"]] == ["b", "c", "a"]
    assert [f["launch_date"] for f in sec["flights"]] == ["2023-01-05", "2024-02-14", "2024-03-03"]
    assert [f["flight"] for f in item(sec, "meco")["flights"]] == ["b", "c", "a"]


def test_order_falls_back_to_name(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [ev("meco", 155.0)])
    sec = run(tmp_path, "me")
    assert sec["order"] == "name" and "unreadable" in sec["order_note"]
    (tmp_path / "data").mkdir()
    launches = [{"name": "a", "title": "Mission A, March 3, 2024"},
                {"name": "b", "title": "Mission B 2023-01-05"},
                {"name": "c", "title": "Mission C, date unknown"}]
    (tmp_path / "data" / "launches.json").write_text(json.dumps(launches), encoding="utf-8")
    sec = run(tmp_path, "me")
    assert sec["order"] == "name"
    assert sec["order_note"] == "no parseable launch date for: c"
    assert [f["flight"] for f in sec["flights"]] == ["a", "b", "c"]
    assert all(f["launch_date"] is None for f in sec["flights"])


def test_parse_date_fail_closed():
    assert trends.parse_date("Starlink, March 3, 2024") == "2024-03-03"
    assert trends.parse_date("x 2024-02-30") is None
    assert trends.parse_date("2024-01-01 and 2024-01-02") is None
    assert trends.parse_date("no date here") is None
    assert trends.parse_date(None) is None
    assert trends.parse_date("Foo 31, 2024") is None


def test_deterministic_and_serialisable(tmp_path):
    corpus(tmp_path)
    mk(tmp_path, "me", [ev("meco", 155.0, 8100.0)])
    a = json.dumps(run(tmp_path, "me"), sort_keys=True, allow_nan=False)
    b = json.dumps(run(tmp_path, "me"), sort_keys=True, allow_nan=False)
    assert a == b
    assert a.encode("ascii")


def test_build_leaves_committed_telemetry_unchanged():
    paths = sorted((REPO / "runs").glob("*/telemetry.json"))
    assert paths, "no committed runs found"
    before = {p: p.read_bytes() for p in paths}
    for p in paths[:2]:
        one = build.build(p.parent, root=REPO)
        two = build.build(p.parent, root=REPO)
        assert json.dumps(one, sort_keys=True) == json.dumps(two, sort_keys=True)
        sec = one["trends"]
        assert sec["source"] == trends.SOURCE
        assert isinstance(sec["status"], str) and sec["status"]
        assert p.parent.name not in [f["flight"] for f in sec["flights"]]
        for it in sec["items"]:
            assert it["key"] in trends.KEYS
            assert it["source"] == trends.SOURCE
            assert it["status"] in (trends.STATUS_ASSESSED, trends.STATUS_TOO_FEW)
            assert all(f["tag"] == "exact" for f in it["flights"])
            assert all(b["tag"] == "lower bound" for b in it["bounds"])
            assert it["t"]["n"] == len(it["flights"])
    for p in paths:
        assert p.read_bytes() == before[p]

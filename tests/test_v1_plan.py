"""Tests for flightreplay/insights/plan.py (section "plan_vs_actual")."""
import importlib.util
import json
from pathlib import Path

import pytest

from flightreplay.insights import build, plan

REPO = Path(__file__).resolve().parents[1]

TIMELINE = [
    {"time": "00:01:08", "description": "Max Q (moment of peak mechanical stress on the rocket)"},
    {"time": "00:02:26", "description": "1st stage main engine cutoff (MECO)"},
    {"time": "00:02:29", "description": "1st and 2nd stages separate"},
    {"time": "00:02:36", "description": "2nd stage engine starts (SES-1)"},
    {"time": "00:02:58", "description": "Fairing separation"},
    {"time": "00:08:39", "description": "2nd stage engine cutoff (SECO-1)"},
    {"time": "00:53:07", "description": "2nd stage engine starts (SES-2)"},
    {"time": "00:53:08", "description": "2nd stage engine cutoff (SECO-2)"},
]
PLAN = {"page": "p", "retrieved": "2026-12-04", "disclaimer": "All Times Approximate",
        "timeline": TIMELINE}


def ev(key, t, vehicle="stage1", **kw):
    d = {"key": key, "label": key, "t": t, "value": None, "vehicle": vehicle}
    d.update(kw)
    return d


def make_ctx(tmp_path, plan_doc=PLAN, name="x", family="falcon", raw=None):
    d = tmp_path / "crosscheck" / "spacex"
    d.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (d / "x.json").write_text(raw, encoding="utf-8")
    elif plan_doc is not None:
        (d / "x.json").write_text(json.dumps(plan_doc), encoding="utf-8")
    return {"root": tmp_path, "run_dir": tmp_path / "runs" / name, "name": name,
            "own_names": [name], "family": family}


def run(tmp_path, events=(), withheld=(), **kw):
    doc = {"meta": {"name": "x"}, "events": list(events), "events_withheld": list(withheld)}
    return plan.section(doc, make_ctx(tmp_path, **kw))


def by_event(out):
    return {r["event"]: r for r in out["rows"]}


def test_constants_pinned():
    assert plan.SECTION_NAME == "plan_vs_actual"
    assert plan.PLAN_DIR_REL == "crosscheck/spacex"
    assert plan.ROUND_DIGITS == 3
    assert plan.NAME_RE == r"^[A-Za-z0-9_-]+$"
    assert plan.HMS_RE == r"^(\d+):(\d{1,2}):(\d{1,2})$"
    assert (plan.TAG_EXACT, plan.TAG_BOUND, plan.TAG_WITHHELD) == ("exact", "lower bound", "withheld")
    assert (plan.TAG_EXACT, plan.TAG_BOUND, plan.TAG_WITHHELD) == (
        build.TAG_EXACT, build.TAG_BOUND, build.TAG_WITHHELD)
    assert plan.STATUS_ASSESSED == "assessed"
    assert plan.STATUS_NO_PLAN == "not assessed: no published timeline"
    assert plan.STATUS_BOUND == "not assessed: event is a bound"
    assert plan.STATUS_WITHHELD_PREFIX == "not assessed: withheld: "
    assert plan.STATUS_BAD_PLANNED_T == "not assessed: planned time unparseable"
    assert plan.STATUS_NO_FAMILY == "not assessed: family unknown, timeline cannot be mapped"
    assert plan.STATUS_BAD_NAME == "not assessed: run name is not a safe file name"
    assert plan.STATUS_NO_TIMELINE == "not assessed: published timeline file has no timeline list"
    assert plan.STATUS_NO_MAPPED == "not assessed: no mapped events in published timeline"
    assert plan.STATUS_UNREADABLE_PREFIX == "not assessed: published timeline unreadable"
    assert plan.KNOWN_FAMILIES == ("falcon", "starship")
    assert plan.EVENT_ORDER == ("max_q", "meco", "stage_sep", "ses1",
                                "boostback_start", "boostback_end", "seco")
    assert plan.SES1_METHOD_MARK == "ignition may be earlier"
    assert plan.FALCON_STAGE_SEP_NOTE == ("flightreplay value is the overlay switch to the "
                                          "stage 2 view, which comes after separation")
    assert plan.MAP == [
        (r"^Max Q", "max_q", ("falcon", "starship")),
        (r"MECO", "meco", ("falcon", "starship")),
        (r"Hot-staging", "stage_sep", ("starship",)),
        (r"1st (and|&) 2nd stages? separate", "stage_sep", ("falcon",)),
        (r"SES-1", "ses1", ("falcon",)),
        (r"[Bb]oostback burn (begins|start)", "boostback_start", ("falcon", "starship")),
        (r"[Bb]oostback burn (ends|shutdown)", "boostback_end", ("falcon", "starship")),
        (r"SECO-1|^Starship engine cutoff", "seco", ("falcon", "starship")),
    ]


def test_copy_matches_timeline_check():
    path = REPO / "crosscheck" / "timeline_check.py"
    if not path.is_file():
        pytest.skip("crosscheck/timeline_check.py not present")
    spec = importlib.util.spec_from_file_location("_timeline_check_for_test", path)
    tc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tc)
    assert [tuple(m) for m in tc.MAP] == plan.MAP
    for s in ("00:01:08", "00:53:07", "01:01:59", "0:0:0"):
        assert plan.parse_hms(s) == tc.hms(s)
    assert plan.FALCON_STAGE_SEP_NOTE == tc.note("x", "stage_sep", {"t": 1}, "falcon")
    assert plan.SES1_BOUND_NOTE == tc.note("x", "ses1", {"method": plan.SES1_METHOD_MARK}, "falcon")


def test_parse_hms():
    assert plan.parse_hms("00:02:26") == 146
    assert plan.parse_hms("01:01:59") == 3719
    for bad in (None, 146, "", "2:26", "00:61:00", "00:00:60", "-00:00:10", "a:b:c", "00:02:26.5"):
        assert plan.parse_hms(bad) is None


def test_registered_in_build():
    assert ("plan_vs_actual", plan.section) in build.SECTIONS
    assert build.SECTIONS[0][0] == "events"
    assert len([n for n, _ in build.SECTIONS if n == "plan_vs_actual"]) == 1


def test_exact_offsets_and_source(tmp_path):
    out = run(tmp_path, events=[
        ev("max_q", 70), ev("meco", 147.12345), ev("stage_sep", 155, "stage2"),
        ev("ses1", 150, "stage2"), ev("seco", 519, "stage2")])
    assert out["status"] == "assessed"
    assert out["source"] == ("crosscheck/spacex/x.json (retrieved 2026-12-04; "
                             "SpaceX disclaimer: All Times Approximate)")
    assert [r["event"] for r in out["rows"]] == ["max_q", "meco", "stage_sep", "ses1", "seco"]
    rows = by_event(out)
    assert rows["max_q"]["planned_t"] == 68 and rows["max_q"]["offset_s"] == 2.0
    assert rows["meco"]["planned_t"] == 146
    assert rows["meco"]["actual_t"] == 147.123 and rows["meco"]["offset_s"] == 1.123
    assert rows["ses1"]["offset_s"] == -6.0
    assert rows["seco"]["planned_t"] == 519 and rows["seco"]["offset_s"] == 0.0
    assert rows["seco"]["planned_text"] == "2nd stage engine cutoff (SECO-1)"
    for r in out["rows"]:
        assert r["status"] == "assessed"
        assert r["actual_tag"] == ("window midpoint" if r["event"] == "max_q" else "exact")
        assert plan.PLAN_NOTE in r["note"]
        assert "crosscheck/spacex/x.json" in r["source"] and "telemetry.json" in r["source"]
        assert set(r) == {"event", "vehicle", "actual_t", "actual_tag", "actual_window",
                          "planned_t", "planned_text", "offset_s", "offset_window_s",
                          "status", "note", "source"}
    json.dumps(out, allow_nan=False)


def test_falcon_stage_sep_note(tmp_path):
    rows = by_event(run(tmp_path, events=[ev("stage_sep", 155, "stage2"), ev("meco", 146)]))
    assert plan.FALCON_STAGE_SEP_NOTE in rows["stage_sep"]["note"]
    assert rows["stage_sep"]["planned_t"] == 149 and rows["stage_sep"]["offset_s"] == 6.0
    assert plan.FALCON_STAGE_SEP_NOTE not in rows["meco"]["note"]


def test_starship_mapping(tmp_path):
    p = dict(PLAN, timeline=[
        {"time": "00:02:41", "description": "Hot-staging (Starship Raptor ignition and stage separation)"},
        {"time": "00:02:29", "description": "1st and 2nd stages separate"},
        {"time": "00:08:11", "description": "Starship engine cutoff"}])
    out = run(tmp_path, events=[ev("stage_sep", 162, "ship"), ev("seco", 500, "ship")],
              plan_doc=p, family="starship")
    rows = by_event(out)
    assert rows["stage_sep"]["planned_t"] == 161 and rows["stage_sep"]["offset_s"] == 1.0
    assert plan.FALCON_STAGE_SEP_NOTE not in rows["stage_sep"]["note"]
    assert rows["seco"]["planned_t"] == 491 and rows["seco"]["offset_s"] == 9.0


def test_lower_bound_gives_no_offset(tmp_path):
    out = run(tmp_path, events=[ev("meco", 150, bound="lower")],
              withheld=[{"key": "meco", "vehicle": "stage1", "reason": "readout frozen"}])
    r = by_event(out)["meco"]
    assert r["actual_tag"] == "lower bound" and r["actual_t"] == 150.0
    assert r["offset_s"] is None
    assert r["status"] == "not assessed: event is a bound"
    assert "readout frozen" in r["note"]


def test_ses1_upper_bound_method_gives_no_offset(tmp_path):
    out = run(tmp_path, events=[ev("ses1", 160, "stage2",
                                   method="overlay switch; ignition may be earlier")])
    r = by_event(out)["ses1"]
    assert r["offset_s"] is None and r["status"] == "not assessed: event is a bound"
    assert r["note"] == plan.SES1_BOUND_NOTE


def test_withheld_event(tmp_path):
    out = run(tmp_path, withheld=[{"key": "seco", "vehicle": "stage2", "reason": "webcast ends early"}])
    r = by_event(out)["seco"]
    assert r["actual_tag"] == "withheld" and r["actual_t"] is None and r["offset_s"] is None
    assert r["vehicle"] == "stage2"
    assert r["status"] == "not assessed: withheld: webcast ends early"


def test_missing_event_is_withheld(tmp_path):
    r = by_event(run(tmp_path))["meco"]
    assert r["actual_tag"] == "withheld" and r["offset_s"] is None and r["vehicle"] is None
    assert r["status"] == "not assessed: withheld: event not present in telemetry.json"


@pytest.mark.parametrize("t", [None, "146", float("nan"), True])
def test_event_time_missing(tmp_path, t):
    r = by_event(run(tmp_path, events=[ev("meco", t)]))["meco"]
    assert r["actual_tag"] == "withheld" and r["actual_t"] is None and r["offset_s"] is None
    assert r["status"] == "not assessed: withheld: event time missing in telemetry.json"


def test_unrecognised_bound(tmp_path):
    r = by_event(run(tmp_path, events=[ev("meco", 146, bound="upper")]))["meco"]
    assert r["actual_tag"] == "withheld" and r["actual_t"] is None and r["offset_s"] is None
    assert r["status"] == "not assessed: withheld: unrecognised bound type 'upper'"


def test_duplicate_event_is_withheld(tmp_path):
    r = by_event(run(tmp_path, events=[ev("meco", 146), ev("meco", 150)]))["meco"]
    assert r["actual_tag"] == "withheld" and r["offset_s"] is None
    assert r["status"] == "not assessed: withheld: duplicate event entries in telemetry.json"


def test_unparseable_planned_time(tmp_path):
    p = dict(PLAN, timeline=[{"time": "T+2:26", "description": "MECO"},
                             {"time": "00:02:30", "description": "MECO again"}])
    out = run(tmp_path, events=[ev("meco", 146)], plan_doc=p)
    r = by_event(out)["meco"]
    assert r["planned_t"] is None and r["offset_s"] is None
    assert r["planned_text"] == "MECO"
    assert r["status"] == "not assessed: planned time unparseable"


def test_no_plan_file(tmp_path):
    out = run(tmp_path, events=[ev("meco", 146)], plan_doc=None)
    assert out["status"] == "not assessed: no published timeline"
    assert out["rows"] == []
    assert out["source"] == "crosscheck/spacex/x.json (not found)"


def test_unreadable_plan_file(tmp_path):
    out = run(tmp_path, events=[ev("meco", 146)], raw="{not json")
    assert out["status"].startswith("not assessed: published timeline unreadable (")
    assert out["rows"] == []


@pytest.mark.parametrize("raw", ["[]", "{}", '{"timeline": "x"}'])
def test_plan_without_timeline_list(tmp_path, raw):
    out = run(tmp_path, events=[ev("meco", 146)], raw=raw)
    assert out["status"] == "not assessed: published timeline file has no timeline list"
    assert out["rows"] == []


def test_no_mapped_events(tmp_path):
    p = dict(PLAN, timeline=[{"time": "00:02:58", "description": "Fairing separation"}, "junk"])
    out = run(tmp_path, events=[ev("meco", 146)], plan_doc=p)
    assert out["status"] == "not assessed: no mapped events in published timeline"
    assert out["rows"] == []


@pytest.mark.parametrize("family", [None, "electron"])
def test_unknown_family(tmp_path, family):
    out = run(tmp_path, events=[ev("meco", 146)], family=family)
    assert out["status"] == "not assessed: family unknown, timeline cannot be mapped"
    assert out["rows"] == []


def test_unsafe_name_is_not_looked_up(tmp_path):
    out = run(tmp_path, events=[ev("meco", 146)], name="../x")
    assert out["status"] == "not assessed: run name is not a safe file name"
    assert out["rows"] == []


def test_missing_retrieved_and_disclaimer_are_stated(tmp_path):
    out = run(tmp_path, events=[ev("meco", 146)], plan_doc={"timeline": TIMELINE})
    assert out["source"] == ("crosscheck/spacex/x.json (retrieved date not recorded; "
                             "disclaimer not recorded)")


def test_deterministic(tmp_path):
    events = [ev("meco", 147.5), ev("seco", 520, "stage2")]
    a = json.dumps(run(tmp_path, events=events), sort_keys=True)
    b = json.dumps(run(tmp_path, events=events), sort_keys=True)
    assert a == b


def _committed_runs():
    return sorted(p.parent for p in (REPO / "runs").glob("*/telemetry.json"))


def test_committed_runs_invariants_and_bytes_unchanged():
    runs = _committed_runs()
    if not runs:
        pytest.skip("no committed runs")
    for run_dir in runs:
        path = run_dir / "telemetry.json"
        before = path.read_bytes()
        out = build.build(run_dir)
        again = build.build(run_dir)
        assert path.read_bytes() == before
        assert json.dumps(out, sort_keys=True) == json.dumps(again, sort_keys=True)
        sec = out["plan_vs_actual"]
        assert isinstance(sec["status"], str) and isinstance(sec["source"], str)
        if sec["status"] != "assessed":
            assert sec["rows"] == []
        for r in sec["rows"]:
            assert isinstance(r["status"], str) and isinstance(r["source"], str)
            assert r["actual_tag"] in ("exact", "window midpoint", "lower bound", "withheld")
            if r["offset_s"] is not None:
                assert r["actual_tag"] in ("exact", "window midpoint") and r["status"] == "assessed"
                if r["event"] == "max_q":
                    assert r["actual_tag"] == "window midpoint"
                assert r["offset_s"] == pytest.approx(r["actual_t"] - r["planned_t"], abs=2e-3)
            else:
                assert r["status"].startswith("not assessed: ")
            if r["actual_tag"] == "withheld":
                assert r["actual_t"] is None
                assert r["status"].startswith("not assessed: withheld: ")


def test_committed_f9b_plan():
    run_dir = REPO / "runs" / "f9b"
    if not (run_dir / "telemetry.json").is_file() or not (REPO / "crosscheck/spacex/f9b.json").is_file():
        pytest.skip("runs/f9b or its published timeline not present")
    sec = build.build(run_dir)["plan_vs_actual"]
    assert sec["status"] == "assessed"
    assert "crosscheck/spacex/f9b.json" in sec["source"]
    assert "2026-12-04" in sec["source"] and "All Times Approximate" in sec["source"]
    planned = {r["event"]: r["planned_t"] for r in sec["rows"]}
    assert planned == {"max_q": 68, "meco": 146, "stage_sep": 149, "ses1": 156, "seco": 519}

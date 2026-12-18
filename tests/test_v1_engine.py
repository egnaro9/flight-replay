import json
from pathlib import Path

import pytest

from flightreplay.insights import build, engine

ROOT = Path(__file__).resolve().parents[1]
GAP = "not assessed: data gap or excluded samples in window"


def veh(gfun, n=200):
    t = [float(i) for i in range(n)]
    return {"t": t, "proper_g": [gfun(x) for x in t], "speed_status": ["read"] * n, "g_status": ["read"] * n}


def ramp(dip=0.3, rec=True):
    return lambda x: 1.2 + 0.004 * x - (dip if (55 <= x < 70 or (not rec and x >= 55)) else 0.0)


def f9(dip=0.3, rec=True, lvl=0.91, back=400):
    s2 = lambda x: lvl if 300 <= x < back else 1.0
    # round 24 (R23 L4): an upper track is assessed only after separation (before it, it holds the stack)
    sep = {"key": "stage_sep", "vehicle": "stage2", "t": 160.0, "bound": None}
    return {"vehicles": {"stage1": veh(ramp(dip, rec)), "stage2": veh(s2, 400)}, "events": [sep], "events_withheld": []}


def starship(after=1.0, **meco):
    ship = lambda x: 2.0 if x < 160 else (0.1 if x < 165 else after)
    ev = dict({"key": "meco", "vehicle": "booster", "t": 162.0, "bound": None}, **meco)
    return {"vehicles": {"booster": veh(lambda x: 2.0), "ship": veh(ship)}, "events": [ev], "events_withheld": []}


def sec(doc):
    return engine.section(doc, {})


def cands(doc, v="stage2"):
    return [i for i in sec(doc)["engine_out_candidates"] if i["vehicle"] == v][0]


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def test_constants_pinned():
    e = engine
    assert (e.SECTION_NAME, e.BUCKET_T0, e.BUCKET_T1, e.SMOOTH_S) == ("engine_inferred", 30.0, 100.0, 5.0)
    assert (e.BUCKET_PRIOR_S, e.BUCKET_DROP_G, e.BUCKET_RECOVER_G, e.BUCKET_RECOVER_S) == (15.0, 0.15, 0.1, 25.0)
    assert (e.MIN_RANGE_G, e.RANGE_SIGMA, e.HOT_G, e.HOT_WINDOW_S, e.HOT_RANGE_S) == (0.05, 2.0, 0.3, 20.0, 1.0)
    assert (e.THRUST_G, e.EO_DROP_FRAC, e.EO_STEP_S, e.EO_PERSIST_S, e.EO_GUARD_S) == (0.5, 0.08, 3.0, 10.0, 5.0)
    assert (e.MAX_GAP_S, e.MIN_SAMPLES, e.ROUND_DIGITS, e.CERTAINTY) == (2.0, 5, 3, "inferred")
    assert e.SUMMARY == "inferred from overlay speed; not engine telemetry"
    assert e.GAP_REASON == GAP and e.EO_LABEL == "possible engine-out or throttle change"
    assert e.BUCKET_VEHICLES == ("stage1", "booster") and e.GUARD_KEYS == ("meco", "seco", "stage_sep")
    assert build.SECTIONS[-1] == (engine.SECTION_NAME, engine.section) and len(build.SECTIONS) == 7
    src = (ROOT / "flightreplay/insights/engine.py").read_text(encoding="utf-8")
    assert src.isascii() and len(src.splitlines()) < 300


def test_bucket_detected_and_shape():
    out = sec(f9())
    b = out["throttle_bucket"]
    assert out["summary"] == engine.SUMMARY and b["status"] == "assessed" and b["detected"] is True
    assert 50 <= b["t_start"] <= 55 and 55 <= b["t_min"] <= 58 and b["t_end"] == 70.0
    assert b["depth_g"] == pytest.approx(0.28, abs=0.02) and b["range_g"] == 0.05 and b["range_t_s"] == 2.5
    for d in walk(out):
        if "status" in d:
            assert d["status"].split(":")[0] in ("assessed", "not assessed", "withheld")
            assert isinstance(d["source"], str) and d["certainty"] == "inferred"
        assert all(round(v, 3) == v for v in d.values() if isinstance(v, float))
    assert json.dumps(out, sort_keys=True, allow_nan=False) == json.dumps(sec(f9()), sort_keys=True)


@pytest.mark.parametrize("dip,found", [(0.16, False), (0.18, True)])
def test_bucket_drop_threshold(dip, found):
    b = sec(f9(dip=dip))["throttle_bucket"]
    assert b["status"] == "assessed" and b["detected"] is found
    assert (b["depth_g"] is not None) is found


def test_bucket_no_recovery_withheld():
    b = sec(f9(rec=False))["throttle_bucket"]
    assert b["status"].startswith("withheld: ") and b["detected"] is None and b["depth_g"] is None


@pytest.mark.parametrize("field,value", [("speed_status", "filled"), ("speed_status", None),
                                         ("g_status", "model"), ("proper_g", None)])
def test_bucket_unusable_sample_in_window(field, value):
    doc = f9()
    doc["vehicles"]["stage1"][field][60] = value
    b = sec(doc)["throttle_bucket"]
    assert b["status"] == GAP and b["detected"] is None and b["t_min"] is None
    doc = f9()
    doc["vehicles"]["stage1"][field][120] = value
    assert sec(doc)["throttle_bucket"]["detected"] is True


def test_bucket_time_gap_and_missing_vehicle():
    doc = f9()
    for k in doc["vehicles"]["stage1"]:
        del doc["vehicles"]["stage1"][k][60:65]
    assert sec(doc)["throttle_bucket"]["status"] == GAP
    del doc["vehicles"]["stage1"]
    assert sec(doc)["throttle_bucket"]["status"] == "not assessed: no stage1 or booster vehicle"
    assert sec({})["engine_out_candidates"][0]["status"].startswith("not assessed: ")


def test_hot_staging_assessed():
    h = sec(starship())["hot_staging"]
    assert h["status"] == "assessed" and h["certainty"] == "inferred"
    assert (h["ship_ignition_t"], h["booster_meco_t"], h["difference_s"], h["range_s"]) == (165.0, 162.0, 3.0, 1.0)


def test_hot_staging_fail_closed():
    assert sec(starship(bound="lower"))["hot_staging"]["status"] == (
        "not assessed: booster MECO is a lower bound (T+162), not an exact time")
    # round 19 (R18 N9): the pipeline also lists a lower bound in events_withheld (as on ss15);
    # that is still a bound, not a withheld or missing event
    doc = starship(bound="lower")
    doc["events_withheld"] = [{"key": "meco", "vehicle": "booster", "t": 162, "bound": "lower", "reason": "x"}]
    assert sec(doc)["hot_staging"]["status"] == (
        "not assessed: booster MECO is a lower bound (T+162), not an exact time")
    doc = starship()
    doc["events_withheld"] = [{"key": "meco", "vehicle": "booster", "reason": "x"}]
    assert sec(doc)["hot_staging"]["status"] == "not assessed: booster MECO withheld or missing"
    doc = starship()
    doc["events"] = []
    assert sec(doc)["hot_staging"]["status"] == "not assessed: booster MECO withheld or missing"
    assert sec(f9())["hot_staging"]["status"].startswith("not assessed: not a starship run")
    doc = starship()
    doc["vehicles"]["ship"]["speed_status"][150] = "frozen"
    h = sec(doc)["hot_staging"]
    assert h["status"] == GAP and h["ship_ignition_t"] is None and h["difference_s"] is None
    assert sec(starship(after=0.3))["hot_staging"]["status"].startswith("withheld: ")
    assert sec(starship(after=0.31))["hot_staging"]["status"] == "assessed"


def test_engine_out_candidate_and_thresholds():
    item = cands(f9(lvl=0.91))
    assert item["status"] == "assessed" and len(item["candidates"]) == 1
    c = item["candidates"][0]
    assert c["label"] == "possible engine-out or throttle change" and c["certainty"] == "inferred"
    assert c["t_window"] == [297.0, 300.0] and c["drop_frac"] == 0.09 and c["range_g"] >= 0.05
    assert c["status"] == "assessed" and "proper_g" in c["source"] and c["basis"]
    assert cands(f9(lvl=0.93))["candidates"] == []           # below EO_DROP_FRAC
    assert cands(f9(lvl=0.91, back=308))["candidates"] == []  # does not persist 10 s
    assert cands(f9(lvl=0.4))["candidates"] == []            # thrust lost, not an engine-out


def test_engine_out_guards_and_gaps(monkeypatch):
    doc = f9()
    doc["events"].append({"key": "seco_1", "vehicle": "stage2", "t": 304.0, "bound": "lower"})
    assert cands(doc)["candidates"] == []
    doc = f9()
    doc["events_withheld"] = [{"key": "stage_sep", "vehicle": "stage1", "reason": "x"}]
    assert "stage_sep" in cands(doc)["warnings"][0]
    doc = f9()
    doc["vehicles"]["stage2"]["speed_status"][305] = "filled"
    item = cands(doc)
    assert item["candidates"] == [] and len(item["assessed_spans"]) == 2
    doc["vehicles"]["stage2"]["speed_status"] = ["filled"] * 400
    assert cands(doc)["status"] == GAP and cands(doc)["candidates"] == []
    assert cands(f9(), "stage1")["candidates"] == []          # bucket window excluded
    monkeypatch.setattr(engine, "BUCKET_DROP_G", 9.0)
    assert len(cands(f9(), "stage1")["candidates"]) == 1


def test_build_leaves_telemetry_bytes_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "SECTIONS", [(engine.SECTION_NAME, engine.section)])
    p = tmp_path / "telemetry.json"
    p.write_text(json.dumps(dict(f9(), meta={"name": "syn"})), encoding="ascii")
    before = p.read_bytes()
    out = build.build(tmp_path, root=tmp_path)
    assert p.read_bytes() == before and out["engine_inferred"]["throttle_bucket"]["detected"] is True
    assert build.write(tmp_path, root=tmp_path).read_bytes() == build.write(tmp_path, root=tmp_path).read_bytes()


def test_build_committed_run_unchanged_and_deterministic():
    paths = sorted(ROOT.glob("runs/*/telemetry.json"))[:1]
    if not paths:
        pytest.skip("no committed runs")
    before = paths[0].read_bytes()
    a, b = build.build(paths[0].parent), build.build(paths[0].parent)
    assert paths[0].read_bytes() == before
    assert json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)
    assert a["engine_inferred"]["summary"] == engine.SUMMARY
    for d in walk(a["engine_inferred"]):
        if "status" in d:
            assert d["status"].split(":")[0] in ("assessed", "not assessed", "withheld") and d["source"]

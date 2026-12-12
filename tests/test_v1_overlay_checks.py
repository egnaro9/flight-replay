import copy
import json
from pathlib import Path

import pytest

from flightreplay.insights import build as B
from flightreplay.insights import overlay_checks as oc

REPO = Path(__file__).resolve().parents[1]


def veh(n=30, speed=3600.0, alt=50.0):
    return {
        "t": [float(i) for i in range(n)],
        "speed_kmh": [speed] * n, "alt_km": [alt] * n, "proper_g": [1.0] * n,
        "speed_status": ["read"] * n, "alt_status": ["read"] * n, "g_status": ["read"] * n,
    }


def run(v):
    return oc.section({"vehicles": {"s1": v}}, {})["vehicles"]["s1"]


def flags(v, kind):
    return [f for f in run(v)["flags"] if f["kind"] == kind]


def test_constants_pinned():
    assert oc.SECTION_NAME == "overlay_checks"
    assert oc.SPIKE_KMH == 150.0
    assert oc.SPIKE_RATE_S == 2.0
    assert oc.SPIKE_WINDOW_S == 3.0
    assert oc.SPIKE_NEIGHBOURS == 2
    assert oc.VRATE_TOL == 0.05
    assert oc.ALT_STEP_KM == 1.0
    assert oc.ALT_STEP_LOW_KM == 0.1
    assert oc.ALT_WHOLE_KM_ABOVE == 100.0
    assert oc.A_MAX_G == 6.0
    assert oc.G0 == 9.80665
    assert oc.SPEED_ROUND_KMH == 1.0
    assert oc.MAX_DT_S == 2.0
    assert oc.G_MIN_N == 5
    assert oc.G_TOL == 0.5
    assert oc.ROUND_DIGITS == 3
    assert oc.READ == "read"
    assert oc.GLITCH_STATUSES == ("frozen", "offset", "recovering")
    assert oc.NOTE == "flags only; values are unchanged"
    assert oc.ASSESSED == "assessed"
    assert sorted(oc.KINDS) == list(oc.KINDS) and len(oc.KINDS) == 5
    assert [k for k, _ in oc.CHECKS] == [
        "frozen_or_glitch_span", "spike", "vertical_rate_exceeds_speed",
        "implied_accel", "overlay_g_mismatch"]


def test_registered_after_existing_sections():
    names = [n for n, _ in B.SECTIONS]
    assert names[0] == "events"
    assert ("overlay_checks", oc.section) in B.SECTIONS


def test_clean_vehicle_has_no_flags_and_g_not_assessed():
    r = run(veh())
    assert r["flags"] == []
    assert r["status"] == "assessed"
    for k in ("frozen_or_glitch_span", "spike", "vertical_rate_exceeds_speed", "implied_accel"):
        assert r["checks"][k]["status"] == "assessed"
        assert r["checks"][k]["n_evaluated"] > 0
    assert r["checks"]["overlay_g_mismatch"]["status"] == "not assessed: g_overlay absent"


def test_frozen_span_summarised_once():
    v = veh()
    v["speed_status"][5:8] = ["frozen", "frozen", "recovering"]
    v["alt_status"][20] = "offset"
    fs = flags(v, "frozen_or_glitch_span")
    assert [(f["t0"], f["t1"], f["severity"]) for f in fs] == [(5.0, 7.0, "info"), (20.0, 20.0, "info")]
    assert "frozen x2" in fs[0]["detail"] and "recovering x1" in fs[0]["detail"]
    assert "speed_status" in fs[0]["source"] and "alt_status" in fs[1]["source"]
    assert all(f["status"] == "assessed" for f in fs)


def test_spike_threshold_is_strict_at_150():
    v = veh()
    v["speed_kmh"][10] = 3600.0 + 151.0
    fs = flags(v, "spike")
    assert len(fs) == 1 and fs[0]["t0"] == 10.0 and fs[0]["severity"] == "warn"
    assert "3751.0" in fs[0]["detail"] and "3600.0" in fs[0]["detail"]
    v["speed_kmh"][10] = 3600.0 + 150.0
    assert flags(v, "spike") == []


def test_spike_allows_local_rate():
    v = veh()
    v["speed_kmh"] = [1000.0 + 100.0 * i for i in range(30)]
    assert flags(v, "spike") == []
    v["speed_kmh"][10] += 340.0   # tolerance is 150 + 2 * 100 = 350
    assert flags(v, "spike") == []
    v["speed_kmh"][10] += 20.0
    assert len(flags(v, "spike")) == 1


def test_spike_withheld_when_neighbours_disagree():
    v = veh()
    v["speed_kmh"][10] = 4600.0
    v["speed_kmh"][11] = 4600.0
    assert flags(v, "spike") == []
    assert len(flags(v, "implied_accel")) == 2


def test_spike_needs_read_neighbours_within_window():
    v = veh()
    v["speed_kmh"][10] = 4600.0
    v["speed_status"][8] = "filled"
    v["speed_status"][9] = "filled"
    assert flags(v, "spike") == []
    v2 = veh()
    v2["speed_kmh"][10] = 4600.0
    v2["speed_status"][10] = "filled"
    assert run(v2)["flags"] == []


def test_vertical_rate_below_100_km():
    v = veh()
    for i in range(10, 30):
        v["alt_km"][i] = 51.2      # limit is 1.05 + 0.1 = 1.15 km/s
    fs = flags(v, "vertical_rate_exceeds_speed")
    assert len(fs) == 1 and (fs[0]["t0"], fs[0]["t1"]) == (9.0, 10.0)
    for i in range(10, 30):
        v["alt_km"][i] = 51.1
    assert flags(v, "vertical_rate_exceeds_speed") == []


def test_vertical_rate_above_100_km_uses_1_km_step():
    v = veh(alt=150.0)
    for i in range(10, 30):
        v["alt_km"][i] = 152.0     # limit is 1.05 + 1.0 = 2.05 km/s
    assert flags(v, "vertical_rate_exceeds_speed") == []
    for i in range(10, 30):
        v["alt_km"][i] = 153.0
    assert len(flags(v, "vertical_rate_exceeds_speed")) == 1


def test_vertical_rate_needs_read_speed_and_close_samples():
    v = veh()
    for i in range(10, 30):
        v["alt_km"][i] = 60.0
    v["speed_status"] = ["filled"] * 30
    r = run(v)
    assert [f for f in r["flags"] if f["kind"] == "vertical_rate_exceeds_speed"] == []
    assert r["checks"]["vertical_rate_exceeds_speed"]["status"].startswith("not assessed: ")
    assert r["checks"]["spike"]["status"].startswith("not assessed: ")
    v = veh()
    for i in range(10, 30):
        v["alt_km"][i] = 60.0
    v["alt_status"][10] = "model"
    v["alt_status"][11] = "model"   # read gap is 3 s, beyond MAX_DT_S
    assert flags(v, "vertical_rate_exceeds_speed") == []


def test_implied_accel_threshold():
    v = veh()
    for i in range(10, 30):
        v["speed_kmh"][i] = 3600.0 + 214.0   # limit 6 g * 35.304 + 2 = 213.82
    fs = flags(v, "implied_accel")
    assert len(fs) == 1 and (fs[0]["t0"], fs[0]["t1"]) == (9.0, 10.0)
    for i in range(10, 30):
        v["speed_kmh"][i] = 3600.0 + 213.0
    assert flags(v, "implied_accel") == []


def test_implied_accel_skips_gaps_over_2_s():
    v = veh()
    for i in range(10, 30):
        v["speed_kmh"][i] = 5000.0
    v["speed_status"][10] = "dropped"
    v["speed_status"][11] = "dropped"
    assert flags(v, "implied_accel") == []


def test_g_mismatch_needs_5_consecutive_and_more_than_tol():
    v = veh()
    v["g_overlay"] = [1.0] * 30
    for i in range(10, 15):
        v["g_overlay"][i] = 1.6
    fs = flags(v, "overlay_g_mismatch")
    assert len(fs) == 1 and (fs[0]["t0"], fs[0]["t1"]) == (10.0, 14.0)
    assert run(v)["checks"]["overlay_g_mismatch"]["status"] == "assessed"
    v["g_overlay"][14] = 1.0
    assert flags(v, "overlay_g_mismatch") == []
    v["g_overlay"] = [1.5] * 30
    assert flags(v, "overlay_g_mismatch") == []


def test_g_mismatch_fail_closed_paths():
    v = veh()
    v["g_overlay"] = None
    assert run(v)["checks"]["overlay_g_mismatch"]["status"] == "not assessed: g_overlay absent"
    v["g_overlay"] = [2.0] * 30
    v["g_overlay"][12] = None
    v["g_overlay"][18] = None
    v["g_overlay"][24] = None
    assert len(flags(v, "overlay_g_mismatch")) == 4   # 0-11, 13-17, 19-23, 25-29
    v["g_overlay"] = [2.0] * 30
    v["g_status"] = ["filled"] * 30
    r = run(v)
    assert r["flags"] == []
    assert r["checks"]["overlay_g_mismatch"]["status"].startswith("not assessed: ")
    v["g_status"] = ["read"] * 29
    assert "length differs" in run(v)["checks"]["overlay_g_mismatch"]["status"]


def test_g_mismatch_split_runs_counted():
    v = veh()
    v["g_overlay"] = [2.0] * 30
    v["g_overlay"][12] = None
    v["g_overlay"][18] = None
    v["g_overlay"][24] = None
    spans = [(f["t0"], f["t1"]) for f in flags(v, "overlay_g_mismatch")]
    assert spans == [(0.0, 11.0), (13.0, 17.0), (19.0, 23.0), (25.0, 29.0)][:len(spans)]
    assert (13.0, 17.0) in spans and (0.0, 11.0) in spans


def test_length_mismatch_not_assessed():
    v = veh()
    v["speed_kmh"] = v["speed_kmh"][:-1]
    r = run(v)
    for k in ("spike", "implied_accel", "vertical_rate_exceeds_speed"):
        assert r["checks"][k]["status"] == "not assessed: speed_kmh length differs from t"
        assert r["checks"][k]["n_flags"] == 0
    del v["alt_status"]
    r = run(v)
    assert r["checks"]["frozen_or_glitch_span"]["status"] == "not assessed: alt_status missing"


def test_bad_time_axis_not_assessed():
    v = veh()
    v["speed_kmh"][10] = 9000.0
    v["t"][5] = 3.0
    r = run(v)
    assert r["status"] == "not assessed: t is not strictly increasing"
    assert r["flags"] == []
    assert all(c["status"] == r["status"] for c in r["checks"].values())
    v["t"][5] = None
    assert run(v)["status"] == "not assessed: t has non-finite values"
    assert run("junk")["status"] == "withheld: vehicle entry is not an object"


def test_no_vehicles_not_assessed():
    for doc in ({}, {"vehicles": {}}, {"vehicles": []}):
        s = oc.section(doc, {})
        assert s["status"] == "not assessed: no vehicles in telemetry.json"
        assert s["summary"]["n_flags"] == 0
        assert s["summary"]["note"] == "flags only; values are unchanged"


def test_summary_and_no_mutation():
    v = veh()
    v["speed_kmh"][10] = 4600.0
    v["speed_status"][20] = "frozen"
    doc = {"vehicles": {"s1": v, "s2": veh()}}
    before = copy.deepcopy(doc)
    s = oc.section(doc, {})
    assert doc == before
    assert s["summary"]["by_kind"] == {
        "frozen_or_glitch_span": 1, "implied_accel": 2, "overlay_g_mismatch": 0,
        "spike": 1, "vertical_rate_exceeds_speed": 0}
    assert s["summary"]["n_flags"] == 4
    assert s["summary"]["status"] == "assessed" and s["summary"]["source"]
    for res in s["vehicles"].values():
        for f in res["flags"]:
            assert set(f) == {"kind", "t0", "t1", "detail", "severity", "status", "source"}
            assert f["severity"] in ("info", "warn")
    assert oc.section(doc, {}) == s


def _check_build(run_dir, root):
    path = Path(run_dir) / "telemetry.json"
    raw = path.read_bytes()
    a = B.build(run_dir, root=root)
    b = B.build(run_dir, root=root)
    assert path.read_bytes() == raw
    ja = json.dumps(a, sort_keys=True, allow_nan=False)
    assert ja == json.dumps(b, sort_keys=True, allow_nan=False)
    sec = a["overlay_checks"]
    assert sec["summary"]["note"] == "flags only; values are unchanged"
    assert sec["summary"]["n_flags"] == sum(sec["summary"]["by_kind"].values())
    assert "events" in a
    return sec


def test_build_leaves_telemetry_bytes_unchanged_synthetic(tmp_path):
    v = veh()
    v["speed_kmh"][10] = 4600.0
    run_dir = tmp_path / "runs" / "synthetic"
    run_dir.mkdir(parents=True)
    doc = {"meta": {"name": "synthetic"}, "vehicles": {"s1": v}, "events": [], "events_withheld": []}
    (run_dir / "telemetry.json").write_text(json.dumps(doc), encoding="utf-8")
    sec = _check_build(run_dir, tmp_path)
    assert sec["summary"]["by_kind"]["spike"] == 1
    out = B.write(run_dir, root=tmp_path).read_bytes()
    assert B.write(run_dir, root=tmp_path).read_bytes() == out
    assert json.loads((run_dir / "telemetry.json").read_text(encoding="utf-8")) == doc


def test_committed_runs_build_and_are_untouched():
    paths = sorted((REPO / "runs").glob("*/telemetry.json"))
    if not paths:
        pytest.skip("no committed runs")
    for p in paths:
        sec = _check_build(p.parent, REPO)
        for res in sec["vehicles"].values():
            assert res["status"] and res["source"]
            for c in res["checks"].values():
                assert c["status"] == "assessed" or c["status"].startswith(("not assessed: ", "withheld: "))
            for f in res["flags"]:
                assert f["status"] == "assessed" and f["source"]

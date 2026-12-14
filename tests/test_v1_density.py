"""Tests for flightreplay.insights.density (section "density")."""
import copy
import json
import math
from pathlib import Path

import pytest

from flightreplay.insights import build as build_mod
from flightreplay.insights import density as d

REPO = Path(__file__).resolve().parents[1]
RHO0 = 100000.0 / (287.05 * 273.15)   # isothermal 0 C synthetic sounding, 1000 hPa
SCALE_H_M = 8000.0


def make_sounding(top_m=20000, offset=3.0, step=500, dwpt=None):
    levels = [[1000.0 * math.exp(-h / SCALE_H_M), float(h), 0.0, dwpt]
              for h in range(0, int(top_m) + 1, step)]
    return {"columns": list(d.COLUMNS), "levels": levels, "offset_h": offset,
            "station_id": "99999", "station": "TST Test", "sounding_utc": "2030-01-01 00:00",
            "launch_utc": "2030-01-01 03:00:00", "source": "synthetic", "run": "syn"}


def make_doc():
    t = [float(i) for i in range(121)]
    n = len(t)
    return {
        "meta": {"name": "syn"},
        "vehicles": {"ship": {
            "t": t,
            "speed_kmh": [30.0 * x for x in t],
            "alt_km": [0.002 * x * x for x in t],
            "speed_status": ["read"] * n,
            "alt_status": ["read"] * n,
        }},
        "events": [{"key": "max_q", "label": "Max Q", "t": 62.0, "value": 60.0,
                    "vehicle": "ship", "bound": None}],
        "events_withheld": [],
    }


def expected_q(t):
    return 0.5 * RHO0 * math.exp(-0.002 * t * t / 8.0) * (30.0 * t / 3.6) ** 2 / 1000.0


def run(tmp_path, doc=None, sounding="default"):
    root = tmp_path / "repo"
    (root / "data" / "soundings").mkdir(parents=True, exist_ok=True)
    if sounding == "default":
        sounding = make_sounding()
    if sounding is not None:
        (root / "data" / "soundings" / "syn.json").write_text(json.dumps(sounding), encoding="utf-8")
    ctx = {"run_dir": root / "runs" / "syn", "root": root, "name": "syn", "family": None}
    return d.section(doc if doc is not None else make_doc(), ctx)


def test_constants_pinned():
    assert d.SECTION_NAME == "density"
    assert d.RD == 287.05
    assert d.EPSILON == 0.622
    assert d.MAX_OFFSET_H == 6.0 and d.NEAR_OFFSET_H == 3.0
    assert d.MIN_TOP_KM == 15.0
    assert d.MAX_BOTTOM_KM == 1.0
    assert d.MAX_LEVEL_GAP_KM == 2.0
    assert d.MIN_LEVELS == 10
    assert d.RATIO_ALTS_KM == (5.0, 10.0, 12.0)
    assert d.USABLE_STATUS == ("read", "filled")
    assert d.EVIDENCE_STATUS == "read"
    assert d.MIN_SAMPLES == 3
    assert d.MAX_GAP_S == 5.0
    assert d.MAXQ_KEY == "maxq"
    assert d.ROUND_DIGITS == 3
    assert d.SOUNDINGS_REL == "data/soundings"
    assert d.COLUMNS == ("pres_hpa", "hght_m", "temp_c", "dwpt_c")
    assert d.FALLBACK == "USSA76 fallback: "
    assert (density_section_name := dict(build_mod.SECTIONS).get("density")) is d.section
    assert density_section_name is not None


def test_level_rho_dry_and_moist():
    dry = d.level_rho(1000.0, 20.0, None)
    assert dry == pytest.approx(100000.0 / (287.05 * 293.15), rel=1e-12)
    moist = d.level_rho(1000.0, 20.0, 20.0)
    assert 0.985 * dry < moist < 0.995 * dry


def test_profile_matches_levels_and_is_continuous():
    prof, reason = d.parse_profile(make_sounding())
    assert reason == "" and prof is not None
    for h_km in (0.0, 5.0, 7.75, 20.0):
        rho, part = d.rho_at(prof, h_km)
        assert part == "sounding"
        assert rho == pytest.approx(RHO0 * math.exp(-h_km / 8.0), rel=1e-9)
    below, _ = d.rho_at(prof, 20.0)
    above, part = d.rho_at(prof, 20.0 + 1e-9)
    assert part == "USSA76 scaled above 20 km"
    assert above == pytest.approx(below, rel=1e-6)
    far, _ = d.rho_at(prof, 30.0)
    assert far == pytest.approx(d._ussa(30.0) * prof["scale_top"], rel=1e-12)


def test_assessed_synthetic(tmp_path):
    out = run(tmp_path)
    assert out["status"] == "assessed"
    assert out["density_source"] == "sounding 99999 TST Test 2030-01-01 00:00 (3 h from launch)"
    assert out["source"] == "data/soundings/syn.json"
    assert "wind is ignored" in out["note"]
    assert out["profile"]["above_top"] == "USSA76 scaled above 20 km"
    assert [r["alt_km"] for r in out["ratios"]] == [5.0, 10.0, 12.0]
    for r in out["ratios"]:
        assert r["status"] == "assessed" and r["source"]
        want = RHO0 * math.exp(-r["alt_km"] / 8.0) / d._ussa(r["alt_km"])
        assert r["ratio"] == round(want, 3)
    v = out["vehicles"][0]
    assert v["vehicle"] == "ship" and v["status"] == "assessed"
    mq = v["max_q_sounding"]
    assert mq["status"] == "assessed"
    assert mq["t"] == 63.0
    assert mq["q_kpa"] == round(expected_q(63.0), 3)
    assert mq["alt_km"] == 7.938
    assert mq["evidence"] == "read" and mq["samples_filled"] == 0
    assert mq["density_part"] == "sounding"
    tel = v["max_q_telemetry"]
    assert tel["status"] == "assessed" and tel["t"] == 62.0 and tel["q_kpa"] == 60.0
    cmp_ = v["comparison"]
    assert cmp_["status"] == "assessed"
    assert cmp_["t_delta_s"] == 1.0
    # round 19 (R18 N3): the Max Q time is a window of samples within 1 percent of the peak
    peak = expected_q(63.0)
    inside = [float(t) for t in range(121) if expected_q(float(t)) >= 0.99 * peak]
    assert mq["t_window"] == [min(inside), max(inside)] and min(inside) < 63.0 < max(inside)
    assert inside == [float(t) for t in range(int(min(inside)), int(max(inside)) + 1)]
    assert cmp_["t_delta_range_s"] == [min(inside) - 62.0, max(inside) - 62.0]
    assert cmp_["q_delta_kpa"] == round(mq["q_kpa"] - 60.0, 3)
    assert cmp_["q_ratio_sounding_over_telemetry"] == round(mq["q_kpa"] / 60.0, 3)
    assert v["ratio_at_max_q"]["status"] == "assessed"
    assert v["ratio_at_max_q"]["alt_km"] == 7.938


def test_small_serialisable_deterministic(tmp_path):
    a = run(tmp_path)
    b = run(tmp_path)
    ta = json.dumps(a, sort_keys=True, allow_nan=False)
    assert ta == json.dumps(b, sort_keys=True, allow_nan=False)
    assert len(ta) < 20000
    assert all(ord(c) < 128 for c in ta)

    def walk(o):
        if isinstance(o, dict):
            if "status" in o:
                assert isinstance(o["status"], str) and isinstance(o.get("source"), str)
                assert o["status"] == "assessed" or o["status"].startswith(("not assessed: ", "withheld: "))
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            assert len(o) <= 10
            for x in o:
                walk(x)
        elif isinstance(o, float):
            assert o == round(o, 3)
    walk(a)


def assert_fallback(out, fragment):
    assert out["density_source"].startswith("USSA76 fallback: ")
    assert fragment in out["density_source"]
    assert out["status"].startswith("not assessed: ")
    assert out["profile"] is None
    for r in out["ratios"]:
        assert r["ratio"] is None and r["status"].startswith("not assessed: ")
    for v in out["vehicles"]:
        assert v["max_q_sounding"]["q_kpa"] is None
        assert v["max_q_sounding"]["status"].startswith("not assessed: ")
        assert v["comparison"]["status"].startswith("not assessed: ")
        assert v["comparison"]["q_delta_kpa"] is None
        assert v["ratio_at_max_q"]["ratio"] is None


def test_fallback_no_file(tmp_path):
    assert_fallback(run(tmp_path, sounding=None), "no sounding file")


def test_fallback_offset_boundary(tmp_path):
    assert run(tmp_path, sounding=make_sounding(offset=6.0))["status"] == "assessed"
    assert run(tmp_path, sounding=make_sounding(offset=-6.0))["status"] == "assessed"
    assert_fallback(run(tmp_path, sounding=make_sounding(offset=6.01)), "more than 6 h")
    assert_fallback(run(tmp_path, sounding=make_sounding(offset=-6.01)), "more than 6 h")
    assert_fallback(run(tmp_path, sounding=make_sounding(offset=11.6)), "more than 6 h")   # R16-2 nrol
    s = make_sounding()
    s["offset_h"] = None
    assert_fallback(run(tmp_path, sounding=s), "offset_h missing")


def test_fallback_top_boundary(tmp_path):
    assert run(tmp_path, sounding=make_sounding(top_m=15000))["status"] == "assessed"
    assert_fallback(run(tmp_path, sounding=make_sounding(top_m=14500)), "below 15 km")


def test_fallback_bad_levels(tmp_path):
    s = make_sounding()
    s["levels"][5], s["levels"][6] = s["levels"][6], s["levels"][5]
    assert_fallback(run(tmp_path, sounding=s), "not strictly increasing")
    s = make_sounding()
    del s["levels"][10:15]          # 4.5 km to 7.5 km: 3 km gap
    assert_fallback(run(tmp_path, sounding=s), "gap between levels")
    s = make_sounding()
    del s["levels"][10:13]          # 4.5 km to 6.5 km: 2 km gap, allowed
    assert run(tmp_path, sounding=s)["status"] == "assessed"
    s = make_sounding()
    s["levels"] = s["levels"][3:]   # bottom at 1.5 km
    assert_fallback(run(tmp_path, sounding=s), "lowest level")
    s = make_sounding()
    s["columns"] = ["pres_hpa", "hght_m", "temp_c"]
    assert_fallback(run(tmp_path, sounding=s), "columns missing")
    s = make_sounding()
    s["levels"] = s["levels"][:9]
    assert_fallback(run(tmp_path, sounding=s), "fewer than 10")
    assert_fallback(run(tmp_path, sounding=[1, 2]), "not an object")


def test_null_temperature_levels_skipped_and_counted(tmp_path):
    s = make_sounding()
    s["levels"][7][2] = None
    out = run(tmp_path, sounding=s)
    assert out["status"] == "assessed"
    assert out["profile"]["levels_skipped"] == 1
    assert out["profile"]["levels_dry"] == out["profile"]["levels_used"]


def test_maxq_withheld_in_telemetry(tmp_path):
    doc = make_doc()
    doc["events"] = []
    doc["events_withheld"] = [{"key": "max_q", "vehicle": "ship", "reason": "overlay frozen"}]
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"] == "assessed"
    assert v["max_q_telemetry"]["status"] == "withheld: overlay frozen"
    assert v["max_q_telemetry"]["q_kpa"] is None
    assert v["comparison"]["status"].startswith("not assessed: telemetry Max Q withheld")
    assert v["comparison"]["q_ratio_sounding_over_telemetry"] is None


def test_maxq_bound_or_missing_in_telemetry(tmp_path):
    doc = make_doc()
    doc["events"][0]["bound"] = "lower"
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_telemetry"]["status"].startswith("withheld: ")
    assert v["max_q_telemetry"]["q_kpa"] is None
    assert v["comparison"]["status"].startswith("not assessed: ")
    doc = make_doc()
    doc["events"] = []
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_telemetry"]["status"].startswith("not assessed: no Max Q event")
    assert v["comparison"]["status"].startswith("not assessed: ")
    doc = make_doc()
    doc["events"][0]["vehicle"] = "booster"
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["comparison"]["status"].startswith("not assessed: ")
    doc = make_doc()
    doc["events"].append(copy.deepcopy(doc["events"][0]))
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_telemetry"]["status"].startswith("withheld: more than one")


def test_only_read_or_filled_samples_used(tmp_path):
    for bad in ("model", "frozen", "offset", "recovering", "dropped", None):
        doc = make_doc()
        doc["vehicles"]["ship"]["speed_status"] = [bad] * 121
        v = run(tmp_path, doc=doc)["vehicles"][0]
        assert v["max_q_sounding"]["status"].startswith("not assessed: fewer than 3")
        assert v["max_q_sounding"]["q_kpa"] is None
        assert v["comparison"]["status"].startswith("not assessed: ")
        assert v["ratio_at_max_q"]["status"].startswith("not assessed: ")


def test_filled_peak_is_labelled(tmp_path):
    doc = make_doc()
    doc["vehicles"]["ship"]["alt_status"][63] = "filled"
    mq = run(tmp_path, doc=doc)["vehicles"][0]["max_q_sounding"]
    assert mq["status"] == "assessed" and mq["t"] == 63.0
    assert mq["evidence"] == d.EVIDENCE_FILLED
    assert mq["alt_status"] == "filled" and mq["speed_status"] == "read"
    assert mq["samples_filled"] == 1


def test_gap_next_to_peak_withheld(tmp_path):
    doc = make_doc()
    for i in range(64, 68):                 # 63 to 68: 5 s gap, allowed
        doc["vehicles"]["ship"]["speed_status"][i] = "dropped"
    mq = run(tmp_path, doc=doc)["vehicles"][0]["max_q_sounding"]
    assert mq["status"] == "assessed" and mq["t"] == 63.0
    doc["vehicles"]["ship"]["speed_status"][68] = "dropped"   # 63 to 69: 6 s gap
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"].startswith("withheld: gap larger than 5 s")
    assert v["max_q_sounding"]["q_kpa"] is None and v["max_q_sounding"]["t"] is None
    assert v["comparison"]["status"].startswith("not assessed: ")


def test_peak_at_edge_withheld(tmp_path):
    doc = make_doc()
    veh = doc["vehicles"]["ship"]
    for k in list(veh):
        veh[k] = veh[k][70:]
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"].startswith("withheld: sounding q peak is at the edge")
    assert v["max_q_sounding"]["q_kpa"] is None
    assert v["status"].startswith("withheld: ")


def test_descent_not_searched(tmp_path):
    doc = make_doc()
    veh = doc["vehicles"]["ship"]
    for i in range(1, 60):                  # fast, low descent after the apex
        veh["t"].append(120.0 + i)
        veh["alt_km"].append(28.8 - 0.45 * i)
        veh["speed_kmh"].append(6000.0)
        veh["speed_status"].append("read")
        veh["alt_status"].append("read")
    mq = run(tmp_path, doc=doc)["vehicles"][0]["max_q_sounding"]
    assert mq["status"] == "assessed" and mq["t"] == 63.0
    assert mq["samples_used"] == 121


def test_bad_track_arrays_withheld(tmp_path):
    doc = make_doc()
    doc["vehicles"]["ship"]["alt_km"].pop()
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"].startswith("withheld: track arrays")
    doc = make_doc()
    del doc["vehicles"]["ship"]["speed_status"]
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"].startswith("withheld: track arrays")
    doc = make_doc()
    doc["vehicles"]["ship"]["t"][50] = 49.0
    v = run(tmp_path, doc=doc)["vehicles"][0]
    assert v["max_q_sounding"]["status"].startswith("withheld: sample times")


def test_committed_ss14_is_beyond_the_frozen_offset_and_falls_back():
    path = REPO / "data" / "soundings" / "ss14.json"
    if not path.is_file():
        pytest.skip("data/soundings/ss14.json not committed")
    out = d.section({}, {"run_dir": REPO / "runs" / "ss14", "root": REPO, "name": "ss14"})
    # round 19 (R18 N5): a closer 12Z sounding is listed as not used, so the selection is not verified
    assert out["status"].startswith("not assessed: USSA76 fallback: selection rule not verified")
    assert "2026-09-28 12:00" in out["status"]
    assert out["sounding_offset_h"] is None


def test_committed_nrol_uses_the_sounding_closest_to_launch():
    # R16-2: the 12Z sounding 0.4 h before launch, not the 00Z one 11.6 h after
    path = REPO / "data" / "soundings" / "nrol.json"
    if not path.is_file():
        pytest.skip("data/soundings/nrol.json not committed")
    out = d.section({}, {"run_dir": REPO / "runs" / "nrol", "root": REPO, "name": "nrol"})
    assert out["status"] == "assessed" and out["sounding_offset_h"] == -0.4
    assert out["offset_class"] == "near"
    assert "2026-11-22 12:00" in out["density_source"]


def test_build_leaves_telemetry_unchanged():
    runs = sorted(p.parent for p in (REPO / "runs").glob("*/telemetry.json"))
    if not runs:
        pytest.skip("no committed runs")
    pick = [r for r in runs if r.name == "ss14"] or runs[:1]
    run_dir = pick[0]
    path = run_dir / "telemetry.json"
    before = path.read_bytes()
    out1 = build_mod.build(run_dir)
    out2 = build_mod.build(run_dir)
    assert path.read_bytes() == before
    assert "density" in out1
    sec = out1["density"]
    assert isinstance(sec["density_source"], str) and sec["density_source"]
    assert sec["status"] == "assessed" or sec["status"].startswith("not assessed: ")
    t1 = json.dumps(out1, sort_keys=True, allow_nan=False)
    assert t1 == json.dumps(out2, sort_keys=True, allow_nan=False)
    assert len(json.dumps(sec)) < 20000
    for v in sec["vehicles"]:
        for k in ("max_q_sounding", "max_q_telemetry", "comparison", "ratio_at_max_q"):
            assert isinstance(v[k]["status"], str) and isinstance(v[k]["source"], str)


def test_offset_is_carried_and_classed(tmp_path):
    near = run(tmp_path, sounding=make_sounding(offset=-3.0))
    far = run(tmp_path, sounding=make_sounding(offset=3.01))
    assert (near["sounding_offset_h"], near["offset_class"]) == (-3.0, "near")
    assert (far["sounding_offset_h"], far["offset_class"]) == (3.01, "far")
    assert "several percent" in far["offset_caution"] and "few percent" in near["offset_caution"]
    fb = run(tmp_path, sounding=make_sounding(offset=7.0))
    assert fb["sounding_offset_h"] is None and fb["offset_class"] is None and fb["offset_caution"] is None


# ---- round 17 -------------------------------------------------------------------------

def test_offset_message_shows_enough_decimals(tmp_path):
    out = run(tmp_path, sounding=make_sounding(offset=6.0001))
    assert out["status"].startswith("not assessed: USSA76 fallback: sounding is 6.0001 h from launch")
    assert "more than 6 h" in out["status"]
    assert d._fmt(6.0001) == "6.0001" and d._fmt(6.0) == "6" and d._fmt(-0.0) == "0"
    assert d._fmt(11.18) == "11.18" and d._fmt(1 / 3) == "0.333333"
    assert run(tmp_path, sounding=make_sounding(offset=6.0))["status"] == "assessed"


def test_ratio_uncertainty_is_stated_as_not_quantified(tmp_path):
    for off in (1.0, 5.0):
        out = run(tmp_path, sounding=make_sounding(offset=off))
        assert out["ratio_uncertainty"] == d.RATIO_UNCERTAINTY
        assert out["ratio_uncertainty"].startswith("not quantified")
        assert "about 4 percent" in out["ratio_uncertainty"] and "no bound is given" in out["ratio_uncertainty"]
        assert "not in this repository" in out["ratio_uncertainty"]
    assert "ratio_uncertainty" in run(tmp_path, sounding=make_sounding(offset=9.0))


def test_committed_sounding_files_follow_the_stated_selection_rule():
    """Checkable from the data files alone: offset = sounding minus launch, 00Z or 12Z, and the
    closest synoptic time when within the frozen limit; beyond it the section falls back."""
    import datetime as dt
    from flightreplay.insights import orbit
    files = sorted((REPO / "data" / "soundings").glob("*.json"))
    if not files:
        pytest.skip("no soundings committed")
    rows, err = orbit.load_truth(REPO)
    assert err == ""
    fmt = "%Y-%m-%d %H:%M:%S"
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        launch = dt.datetime.strptime(doc["launch_utc"], fmt)
        snd = dt.datetime.strptime(doc["sounding_utc"], "%Y-%m-%d %H:%M")
        assert doc["run"] == f.stem
        assert snd.hour in (0, 12) and snd.minute == 0
        assert doc["offset_h"] == pytest.approx((snd - launch).total_seconds() / 3600.0, abs=0.006)
        day = launch.replace(hour=0, minute=0, second=0)
        nearest = min((day + dt.timedelta(hours=h) for h in (-12, 0, 12, 24)),
                      key=lambda c: abs((c - launch).total_seconds()))
        # round 19 (R18 N5): the nearest rule is checked for every file, whatever its offset.
        # A file whose sounding is not the nearest synoptic time must list every closer one under
        # closer_candidates_not_used, and the density section must then refuse it.
        closer = sorted(c for c in (day + dt.timedelta(hours=h) for h in (-12, 0, 12, 24))
                        if abs((c - launch).total_seconds()) < abs((snd - launch).total_seconds()))
        listed = sorted(dt.datetime.strptime(c["sounding_utc"], "%Y-%m-%d %H:%M")
                        for c in doc.get("closer_candidates_not_used", []))
        assert listed == closer, f.name
        if closer:
            prof, why = d.parse_profile(doc)
            assert prof is None and why.startswith("selection rule not verified"), f.name
        else:
            assert snd == nearest, f.name           # closest synoptic time, never a farther one
        assert abs(doc["offset_h"]) <= 13.0
        tag = orbit.RUN_TAG.get(f.stem)
        if tag in rows:
            g = dt.datetime.strptime(" ".join(rows[tag][0]["Launch_Date"].split()), "%Y %b %d %H%M:%S")
            assert g == launch, f.name              # launch_utc is the GCAT Launch_Date
        assert "weather.uwyo.edu" in doc["source"]


def test_selection_script_is_shipped_and_states_the_rule():
    text = (REPO / "scripts" / "fetch_soundings.py").read_text(encoding="utf-8")
    assert "Selection rule" in text and "closest to the launch first" in text
    assert "6 h" in text and "OUT = str(Path(__file__)" in text
    assert "/workspace" not in text


def test_a_closer_unused_sounding_is_refused_even_within_the_offset_limit():
    """Round 19 (R18 N5): fail closed when the selection cannot be shown to follow the rule."""
    doc = {"columns": list(d.COLUMNS), "levels": [], "offset_h": 4.0,
           "closer_candidates_not_used": [{"sounding_utc": "2026-01-01 12:00", "offset_h": -1.0}]}
    prof, why = d.parse_profile(doc)
    assert prof is None and "selection rule not verified" in why and "2026-01-01 12:00" in why


def test_peak_window_reaching_the_edge_is_withheld(tmp_path):
    """Round 19 (R18 N3): the peak sample is inside, but the 1 percent window runs to the edge."""
    peak = expected_q(63.0)
    inside = [t for t in range(121) if expected_q(float(t)) >= 0.99 * peak]
    doc = make_doc()
    veh = doc["vehicles"]["ship"]
    for k in list(veh):
        veh[k] = veh[k][min(inside) + 1:]
    mq = run(tmp_path, doc=doc)["vehicles"][0]["max_q_sounding"]
    assert mq["status"].startswith("withheld: q within 1 percent of its peak reaches the edge")
    assert mq["t"] is None and mq["t_window"] is None

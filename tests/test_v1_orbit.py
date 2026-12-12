"""Tests for flightreplay.insights.orbit (section "orbit_truth")."""
import copy
import json
import math
from pathlib import Path

import pytest

from flightreplay.insights import build
from flightreplay.insights import orbit

REPO = Path(__file__).resolve().parents[1]
LAT, INC, ALT, TS = 30.0, 53.0, 250.0, 500
HEADER = "#Launch_Tag\tLaunch_Date\tMission\tPerigee\tApogee\tApoflag\tInc\n"


def circular_speed_kmh():
    r = orbit.r_local(LAT) + ALT
    vc = math.sqrt(398600.4418 / r)
    sa = math.cos(math.radians(INC)) / math.cos(math.radians(LAT))
    u = 7.2921159e-5 * r * math.cos(math.radians(LAT))
    return math.sqrt(vc * vc - 2 * u * vc * sa + u * u) * 3600.0


def make_doc():
    t = list(range(TS - 20, TS + 21))
    n = len(t)
    return {
        "meta": {"name": "f9b", "family": "falcon9"},
        "vehicles": {"stage2": {
            "t": t, "speed_kmh": [circular_speed_kmh()] * n, "alt_km": [ALT] * n,
            "lat": [LAT] * n, "lon": [0.0] * n,
            "speed_status": ["read"] * n, "alt_status": ["read"] * n,
        }},
        "events": [{"key": "seco", "label": "SECO", "t": float(TS), "value": None,
                    "vehicle": "stage2", "bound": None}],
        "events_withheld": [],
    }


def make_root(tmp_path, perigee="    240", apogee="    250", inc=" 53.0 ", flag=" ",
              tag="2026-246 "):
    d = tmp_path / "data" / "orbit"
    d.mkdir(parents=True, exist_ok=True)
    (d / "gcat_launch_rows.tsv").write_text(
        HEADER + "\t".join([tag, "2026 Oct 31 0404:34", "Starlink Group 15-18",
                            perigee, apogee, flag, inc]) + "\n", encoding="utf-8")
    return tmp_path


def ctx_for(root, name="f9b"):
    return {"run_dir": Path(root) / "runs" / name, "root": Path(root), "name": name,
            "own_names": [name], "family": "falcon9"}


def run(tmp_path, doc=None, name="f9b", **kw):
    return orbit.section(doc if doc is not None else make_doc(),
                         ctx_for(make_root(tmp_path, **kw), name))


def assert_not_assessed(out, fragment):
    assert out["status"].startswith("not assessed: ")
    assert fragment in out["status"]
    assert out["verdict"] is None
    assert out["derived"]["apogee_km"] is None and out["derived"]["perigee_km"] is None
    assert out["difference"]["apogee_km"] is None
    assert out["implied_speed"]["delta_kmh"] is None
    assert out["sensitivity"]["apogee_km"]["per_10_kmh"] is None
    for k in orbit.ITEMS:
        assert isinstance(out[k]["status"], str) and out[k]["status"] != "assessed" or k in ("published", "state")
        assert isinstance(out[k]["source"], str) and out[k]["source"]


def test_constants_pinned():
    assert orbit.SECTION_NAME == "orbit_truth"
    assert orbit.TRUTH_REL == "data/orbit/gcat_launch_rows.tsv"
    assert orbit.MU == 398600.4418
    assert orbit.OMEGA == 7.2921159e-5
    assert orbit.RE_EQ == 6378.137
    assert orbit.RE_POLAR == 6356.752
    assert orbit.APOGEE_TOL_KM == 25.0
    assert orbit.READ_WINDOW_S == 2.0
    assert orbit.GAMMA_WINDOW_S == 5.0
    assert orbit.GAMMA_MIN_SAMPLES == 3
    assert orbit.SENS_SPEED_KMH == 10.0
    assert orbit.SENS_ALT_KM == 1.0
    assert orbit.SENS_GAMMA_DEG == 0.1
    assert orbit.ROUND_DIGITS == 3
    assert orbit.STATUS_READ == "read"
    assert orbit.SECO_KEY == "seco"
    assert orbit.SECO_VEHICLES == ("stage2", "ship")
    assert orbit.ASSESSED == "assessed"
    assert orbit.NOT_ASSESSED == "not assessed: "
    assert orbit.WITHHELD == "withheld: "
    assert orbit.VERDICT_OK == "consistent"
    assert orbit.VERDICT_BAD == "inconsistent"
    assert orbit.FLAG_TRANSATMOSPHERIC == "transatmospheric insertion"
    assert orbit.REQUIRED_COLUMNS == ("Launch_Tag", "Launch_Date", "Mission",
                                      "Perigee", "Apogee", "Inc")
    assert "CelesTrak unreachable" in orbit.TRUTH_SOURCE
    assert "Space-Track needs an account" in orbit.TRUTH_SOURCE


def test_run_tag_pinned():
    assert orbit.RUN_TAG == {
        "ss13": "2026-U04", "ss14": "2026-225", "ss15": "2026-256",
        "f9b": "2026-246", "u432": "2026-251", "f9a": "2026-255",
        "nrol": "2026-262", "ng25": "2026-271", "old23": "2023-131",
    }


def test_registry_appended():
    names = [n for n, _ in build.SECTIONS]
    assert names[0] == "events"
    assert names.count("orbit_truth") == 1
    assert dict(build.SECTIONS)["orbit_truth"] is orbit.section
    assert len(names) >= 4


def test_physics_r_local_and_round_trip():
    assert orbit.r_local(0.0) == pytest.approx(6378.137, abs=1e-9)
    assert orbit.r_local(90.0) == pytest.approx(6356.752, abs=1e-9)
    hp, ha = orbit.derive(27000.0, 200.0, 0.4, 25.0, 53.0)
    assert ha > hp
    back = orbit.implied_speed_kmh(hp, ha, 200.0, 25.0, 53.0)
    assert back == pytest.approx(27000.0, abs=0.01)
    assert orbit.derive(27000.0, 200.0, 0.0, 60.0, 53.0) is None
    assert orbit.derive(60000.0, 200.0, 0.0, 25.0, 53.0) is None
    assert orbit.implied_speed_kmh(300.0, 300.0, 200.0, 25.0, 53.0) is None


def test_verdict_boundary():
    assert orbit.verdict(25.0) == "consistent"
    assert orbit.verdict(-25.0) == "consistent"
    assert orbit.verdict(25.001) == "inconsistent"
    assert orbit.verdict(-25.001) == "inconsistent"


def test_synthetic_assessed_consistent(tmp_path):
    out = run(tmp_path)
    expect = orbit.r_local(LAT) + ALT - 6378.137
    assert out["status"] == "assessed"
    assert out["launch_tag"] == "2026-246" and out["vehicle"] == "stage2"
    assert out["state"]["seco_t"] == 500.0 and out["state"]["alt_km"] == 250.0
    assert out["state"]["gamma_deg"] == 0.0 and out["state"]["n_alt_samples"] == 11
    assert out["derived"]["apogee_km"] == pytest.approx(expect, abs=0.5)
    assert out["derived"]["perigee_km"] == pytest.approx(expect, abs=0.5)
    assert out["difference"]["apogee_km"] == pytest.approx(expect - 250.0, abs=0.5)
    assert out["verdict"] == "consistent"
    assert out["published"] == {
        "status": "assessed", "source": orbit.TRUTH_SOURCE, "perigee_km": 240.0,
        "apogee_km": 250.0, "inc_deg": 53.0, "mission": "Starlink Group 15-18",
        "launch_date": "2026 Oct 31 0404:34"}
    assert out["implied_speed"]["status"] == "assessed"
    assert abs(out["implied_speed"]["delta_kmh"]) < 30.0
    sens = out["sensitivity"]
    assert sens["status"] == "assessed"
    assert 5.0 < sens["apogee_km"]["per_10_kmh"] < 15.0   # about 4 a dv / v for a near circular orbit
    assert sens["apogee_km"]["per_1_km_alt"] > 0.0
    assert sens["apogee_km"]["per_0p1_deg_gamma"] > 0.0
    assert orbit.NOTE_LATER_BURN in out["notes"]
    assert out["flags"] == []
    for k in orbit.ITEMS:
        assert out[k]["status"] == "assessed" and out[k]["source"]


def test_synthetic_inconsistent_and_implied_withheld(tmp_path):
    out = run(tmp_path, perigee="300", apogee="300", flag="?")
    assert out["status"] == "assessed"
    assert out["verdict"] == "inconsistent"
    assert out["difference"]["apogee_km"] < -25.0
    assert out["implied_speed"]["status"].startswith("withheld: ")
    assert out["implied_speed"]["delta_kmh"] is None
    assert out["flags"] == [orbit.FLAG_UNCERTAIN]


def test_transatmospheric_still_compared(tmp_path):
    out = run(tmp_path, perigee="    -40")
    assert out["status"] == "assessed"
    assert out["flags"] == ["transatmospheric insertion"]
    assert out["verdict"] in ("consistent", "inconsistent")
    assert out["difference"]["perigee_km"] > 200.0


def test_ship_vehicle_used(tmp_path):
    doc = make_doc()
    doc["vehicles"]["ship"] = doc["vehicles"].pop("stage2")
    doc["events"][0]["vehicle"] = "ship"
    out = orbit.section(doc, ctx_for(make_root(tmp_path, tag="2026-225"), "ss14"))
    assert out["status"] == "assessed" and out["vehicle"] == "ship"
    assert orbit.NOTE_LATER_BURN not in out["notes"]


def test_fail_seco_withheld(tmp_path):
    doc = make_doc()
    doc["events"] = []
    doc["events_withheld"] = [{"key": "seco", "vehicle": "stage2", "reason": "still run"}]
    assert_not_assessed(run(tmp_path, doc), "SECO withheld (still run)")


def test_fail_seco_bound(tmp_path):
    doc = make_doc()
    doc["events"][0]["bound"] = "lower"
    assert_not_assessed(run(tmp_path, doc), "SECO is a bound")


def test_fail_seco_missing_or_ambiguous(tmp_path):
    doc = make_doc()
    doc["events"] = []
    assert_not_assessed(run(tmp_path, doc), "no SECO event")
    doc = make_doc()
    doc["events"].append(copy.deepcopy(doc["events"][0]))
    assert_not_assessed(run(tmp_path, doc), "more than one SECO")
    doc = make_doc()
    doc["events_withheld"] = [{"key": "seco", "vehicle": "stage2", "reason": "x"}]
    assert_not_assessed(run(tmp_path, doc), "both as an event and as withheld")
    doc = make_doc()
    doc["events"][0]["t"] = None
    assert_not_assessed(run(tmp_path, doc), "SECO time missing")


def test_read_window_speed(tmp_path):
    for off, ok in ((2, True), (-2, True), (3, False)):
        doc = make_doc()
        v = doc["vehicles"]["stage2"]
        v["speed_status"] = ["read" if t == TS + off else "filled" for t in v["t"]]
        out = run(tmp_path, doc)
        if ok:
            assert out["status"] == "assessed"
            assert out["state"]["speed_sample_t"] == float(TS + off)
        else:
            assert_not_assessed(out, "no read speed sample within 2 s")


def test_filled_samples_are_not_evidence(tmp_path):
    for status in ("filled", "model", "frozen", "offset", "recovering", "dropped", None):
        doc = make_doc()
        v = doc["vehicles"]["stage2"]
        v["speed_status"] = [status] * len(v["t"])
        assert_not_assessed(run(tmp_path, doc), "no read speed sample")


def test_read_window_altitude(tmp_path):
    doc = make_doc()
    v = doc["vehicles"]["stage2"]
    v["alt_status"] = ["read" if abs(t - TS) >= 3 else "filled" for t in v["t"]]
    assert_not_assessed(run(tmp_path, doc), "no read altitude sample within 2 s")


def test_gamma_window_and_min_samples(tmp_path):
    def with_alt_reads(times):
        doc = make_doc()
        v = doc["vehicles"]["stage2"]
        v["alt_status"] = ["read" if t in times else "frozen" for t in v["t"]]
        return run(tmp_path, doc)
    out = with_alt_reads({TS - 5, TS, TS + 5})
    assert out["status"] == "assessed" and out["state"]["n_alt_samples"] == 3
    assert_not_assessed(with_alt_reads({TS - 6, TS, TS + 6}), "fewer than 3 read altitude")
    assert_not_assessed(with_alt_reads({TS - 5, TS}), "fewer than 3 read altitude")


def test_gamma_from_altitude_slope(tmp_path):
    doc = make_doc()
    v = doc["vehicles"]["stage2"]
    v["alt_km"] = [ALT + 0.05 * (t - TS) for t in v["t"]]
    out = run(tmp_path, doc)
    expect = math.degrees(math.asin(0.05 / (circular_speed_kmh() / 3600.0)))
    assert out["state"]["gamma_deg"] == pytest.approx(expect, abs=0.001)
    assert out["state"]["alt_km"] == pytest.approx(ALT, abs=0.001)
    assert out["derived"]["apogee_km"] > out["derived"]["perigee_km"] + 10.0


def test_fail_latitude_missing_or_above_inclination(tmp_path):
    doc = make_doc()
    doc["vehicles"]["stage2"]["lat"] = [None] * len(doc["vehicles"]["stage2"]["t"])
    assert_not_assessed(run(tmp_path, doc), "no latitude")
    doc = make_doc()
    doc["vehicles"]["stage2"]["lat"] = [60.0] * len(doc["vehicles"]["stage2"]["t"])
    assert_not_assessed(run(tmp_path, doc), "no bound orbit")


def test_fail_published_unknown(tmp_path):
    out = run(tmp_path, perigee="      -", apogee="      -")
    assert_not_assessed(out, "published perigee or apogee unknown")
    assert out["published"]["status"].startswith("withheld: ")
    out = run(tmp_path, apogee="-")
    assert_not_assessed(out, "published perigee or apogee unknown")
    out = run(tmp_path, inc="-")
    assert_not_assessed(out, "published inclination unknown")
    assert out["published"]["perigee_km"] == 240.0
    out = run(tmp_path, perigee="260", apogee="250")
    assert_not_assessed(out, "apogee below perigee")


def test_fail_truth_file_and_tag(tmp_path):
    out = orbit.section(make_doc(), ctx_for(tmp_path))
    assert_not_assessed(out, "unreadable")
    assert_not_assessed(run(tmp_path, tag="2026-999"), "found 0 times")
    root = make_root(tmp_path)
    p = root / "data" / "orbit" / "gcat_launch_rows.tsv"
    lines = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join(lines + [lines[1]]) + "\n", encoding="utf-8")
    assert_not_assessed(orbit.section(make_doc(), ctx_for(root)), "found 2 times")
    p.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    assert_not_assessed(orbit.section(make_doc(), ctx_for(root)), "no header")
    p.write_text("#Launch_Tag\tMission\n2026-246\tx\n", encoding="utf-8")
    assert_not_assessed(orbit.section(make_doc(), ctx_for(root)), "lacks a required column")


def test_fail_unmapped_run(tmp_path):
    out = run(tmp_path, name="mystery")
    assert_not_assessed(out, "not mapped")
    assert out["launch_tag"] is None


def test_fail_vehicle_arrays(tmp_path):
    doc = make_doc()
    doc["vehicles"] = {}
    assert_not_assessed(run(tmp_path, doc), "no samples for vehicle stage2")
    doc = make_doc()
    doc["vehicles"]["stage2"]["speed_status"] = ["read"]
    assert_not_assessed(run(tmp_path, doc), "unequal length")


def test_json_serialisable_deterministic_rounded(tmp_path):
    a = json.dumps(run(tmp_path), sort_keys=True, allow_nan=False)
    b = json.dumps(run(tmp_path), sort_keys=True, allow_nan=False)
    assert a == b and a.isascii()

    def walk(o):
        if isinstance(o, dict):
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, float):
            assert round(o, 3) == o
    walk(json.loads(a))


def test_build_leaves_synthetic_telemetry_unchanged(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    run_dir = root / "runs" / "f9b"
    run_dir.mkdir(parents=True)
    path = run_dir / "telemetry.json"
    path.write_text(json.dumps(make_doc()), encoding="utf-8")
    before = path.read_bytes()
    monkeypatch.setattr(build, "SECTIONS", [("orbit_truth", orbit.section)])
    one = build.build(run_dir, root=root)
    two = build.build(run_dir, root=root)
    assert path.read_bytes() == before
    assert one == two
    assert one["orbit_truth"]["status"] == "assessed"
    assert one["orbit_truth"]["verdict"] == "consistent"


def test_committed_truth_file():
    rows, err = orbit.load_truth(REPO)
    assert err == ""
    for tag in orbit.RUN_TAG.values():
        assert len(rows.get(tag, [])) == 1, tag
    f9b = rows["2026-246"][0]
    assert (f9b["Perigee"], f9b["Apogee"], f9b["Inc"]) == ("135", "271", "70.0")
    assert rows["2023-131"][0]["Perigee"] == "-"
    assert rows["2026-251"][0]["Apoflag"] == "?"


def test_committed_runs_read_only_and_well_formed():
    found = 0
    for name in sorted(orbit.RUN_TAG):
        run_dir = REPO / "runs" / name
        path = run_dir / "telemetry.json"
        if not path.is_file():
            continue
        found += 1
        before = path.read_bytes()
        one = build.build(run_dir, root=REPO)
        two = build.build(run_dir, root=REPO)
        assert path.read_bytes() == before
        sec = one["orbit_truth"]
        assert json.dumps(sec, sort_keys=True) == json.dumps(two["orbit_truth"], sort_keys=True)
        assert sec["status"] == "assessed" or sec["status"].startswith("not assessed: ")
        assert sec["launch_tag"] == orbit.RUN_TAG[name]
        if sec["status"] == "assessed":
            assert sec["verdict"] == orbit.verdict(sec["difference"]["apogee_km"])
        else:
            assert sec["verdict"] is None and sec["derived"]["apogee_km"] is None
        if name == "old23":
            assert sec["status"].startswith("not assessed: ")
    if not found:
        pytest.skip("no committed runs present")

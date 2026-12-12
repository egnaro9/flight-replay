"""Tests for flightreplay.insights.orbit (section "orbit_truth")."""
import copy
import itertools
import json
import math
from pathlib import Path

import pytest

from flightreplay.insights import build
from flightreplay.insights import orbit

REPO = Path(__file__).resolve().parents[1]
LAT, INC, ALT, TS = 30.0, 53.0, 250.0, 500
SS_LAT, SS_INC, SS_ALT, SS_SPEED = 24.0, 26.5, 148.0, 26500.0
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


def make_ss13(alt=SS_ALT, slope=0.0, speed=SS_SPEED):
    """ss13-like: 11 altitude samples within 5 s of SECO, ship vehicle."""
    t = list(range(TS - 5, TS + 6))
    n = len(t)
    return {
        "meta": {"name": "ss13", "family": "starship"},
        "vehicles": {"ship": {
            "t": t, "speed_kmh": [speed] * n,
            "alt_km": [alt + slope * (x - TS) for x in t],
            "lat": [SS_LAT] * n, "lon": [0.0] * n,
            "speed_status": ["read"] * n, "alt_status": ["read"] * n,
        }},
        "events": [{"key": "seco", "label": "SECO", "t": float(TS), "value": None,
                    "vehicle": "ship", "bound": None}],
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


def run_ss13(tmp_path, doc=None, perigee="30", apogee="195"):
    root = make_root(tmp_path, perigee=perigee, apogee=apogee, inc="26.5", tag="2026-U04")
    return orbit.section(doc if doc is not None else make_ss13(), ctx_for(root, "ss13"))


def brute(speed, alt, slope, lat, inc):
    """Independent recomputation for 11 samples at -5..5 s: (grid results, corner results)."""
    half = 0.5 if alt >= 100.0 else 0.05
    dslope = half * 30.0 / 110.0
    v = speed / 3600.0
    g_lo = math.degrees(math.asin((slope - dslope) / v))
    g_hi = math.degrees(math.asin((slope + dslope) / v))
    g_0 = math.degrees(math.asin(slope / v))
    gs = [g_lo + (g_hi - g_lo) * k / 20.0 for k in range(21)] + [g_0, g_hi]
    alts = (alt - half, alt, alt + half)
    speeds = (speed - 0.5, speed, speed + 0.5)
    grid = [orbit.derive(s, a, g, lat, inc)
            for g, a, s in itertools.product(gs, alts, speeds)]
    corners = [orbit.derive(s, a, g, lat, inc)
               for g, a, s in itertools.product((g_lo, g_hi), (alts[0], alts[2]),
                                                (speeds[0], speeds[2]))]
    assert all(x is not None for x in grid + corners)
    return grid, corners, (g_lo, g_hi)


def assert_not_assessed(out, fragment):
    assert out["status"].startswith("not assessed: ")
    assert fragment in out["status"]
    assert out["verdict"] is None
    assert out["apogee_range_km"] is None
    assert out["derived"]["apogee_km"] is None and out["derived"]["perigee_km"] is None
    assert out["difference"]["apogee_km"] is None
    assert out["implied_speed"]["delta_kmh"] is None
    assert out["implied_speed"]["overlay_range_kmh"] is None
    assert out["implied_speed"]["delta_range_kmh"] is None
    unc = out["uncertainty"]
    for k in ("gamma_deg", "alt_km", "speed_kmh", "apogee_km", "perigee_km", "apogee_diff_km"):
        assert unc[k] is None
    assert all(x is None for x in unc["contributions"].values())
    assert len(unc["contributions"]) == 3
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
    assert orbit.READ_WINDOW_S == 2.0
    assert orbit.GAMMA_WINDOW_S == 5.0
    assert orbit.GAMMA_MIN_SAMPLES == 3
    assert orbit.GAMMA_GRID_N == 21
    assert orbit.PUBLISHED_ROUND_KM == 0.5
    assert orbit.ROUND_DIGITS == 3
    assert orbit.STATUS_READ == "read"
    assert orbit.SECO_KEY == "seco"
    assert orbit.SECO_VEHICLES == ("stage2", "ship")
    assert orbit.ASSESSED == "assessed"
    assert orbit.NOT_ASSESSED == "not assessed: "
    assert orbit.WITHHELD == "withheld: "
    assert orbit.VERDICT_OK == "not contradicted"
    assert orbit.VERDICT_BAD == "inconsistent"
    assert orbit.VERDICT_UNDET == "not determinable"
    assert orbit.REASON_GAMMA_UNBOUNDED == "gamma range not bounded"
    assert orbit.REASON_GRID_UNBOUND == ("some states inside the display uncertainty "
                                         "have no bound orbit")
    assert orbit.FLAG_TRANSATMOSPHERIC == "transatmospheric insertion"
    assert orbit.NOTE_LATITUDE == ("latitude comes from the approximate ground track "
                                   "and is not propagated into the range")
    assert orbit.ITEMS == ("published", "state", "derived", "difference",
                           "implied_speed", "uncertainty")
    assert orbit.REQUIRED_COLUMNS == ("Launch_Tag", "Launch_Date", "Mission",
                                      "Perigee", "Apogee", "Inc")
    assert "CelesTrak unreachable" in orbit.TRUTH_SOURCE
    assert "Space-Track needs an account" in orbit.TRUTH_SOURCE
    assert "no tolerance is applied" in orbit.VERDICT_BASIS
    assert "weaker than agreement" in orbit.VERDICT_BASIS
    assert "display" in orbit.VERDICT_BASIS and "published apogee" in orbit.VERDICT_BASIS


def test_quantization_constants_pinned():
    assert orbit.ALT_STEP_HI_KM == 1.0
    assert orbit.ALT_STEP_LO_KM == 0.1
    assert orbit.ALT_STEP_SWITCH_KM == 100.0
    assert orbit.SPEED_STEP_KMH == 1.0
    assert orbit.alt_step(100.0) == 1.0
    assert orbit.alt_step(99.999) == 0.1
    assert orbit.alt_step(148.0) == 1.0
    assert orbit.alt_step(0.0) == 0.1


def test_removed_api_is_gone(tmp_path):
    for name in ("APOGEE_TOL_KM", "SENS_SPEED_KMH", "SENS_ALT_KM", "SENS_GAMMA_DEG", "verdict"):
        assert not hasattr(orbit, name), name
    out = run(tmp_path)
    assert "sensitivity" not in out
    assert "apogee_tol_km" not in out
    assert "sensitivity" not in orbit.ITEMS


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


def test_range_verdict_boundary_no_tolerance():
    assert orbit.range_verdict(75.0, 50.0, 100.0) == "not contradicted"
    assert orbit.range_verdict(100.5, 50.0, 100.0) == "not contradicted"
    assert orbit.range_verdict(100.501, 50.0, 100.0) == "inconsistent"
    assert orbit.range_verdict(49.5, 50.0, 100.0) == "not contradicted"
    assert orbit.range_verdict(49.499, 50.0, 100.0) == "inconsistent"
    assert orbit.range_verdict(125.0, 50.0, 100.0) == "inconsistent"
    assert orbit.range_verdict(26.0, 50.0, 100.0) == "inconsistent"


def test_slope_halfwidth_and_gamma_range():
    times = [float(x) for x in range(-5, 6)]
    assert orbit.slope_halfwidth(times, [148.0] * 11) == pytest.approx(0.5 * 30.0 / 110.0, abs=1e-12)
    assert orbit.slope_halfwidth(times, [99.0] * 11) == pytest.approx(0.05 * 30.0 / 110.0, abs=1e-12)
    # step per sample from its own altitude
    assert orbit.slope_halfwidth([-1.0, 0.0, 1.0], [99.9, 100.0, 100.1]) == pytest.approx(
        (0.05 + 0.0 + 0.5) / 2.0, abs=1e-12)
    # shifted times give the same result (tbar removed)
    assert orbit.slope_halfwidth([9.0, 10.0, 11.0], [99.9, 100.0, 100.1]) == pytest.approx(
        0.275, abs=1e-12)
    assert orbit.slope_halfwidth([1.0, 1.0, 1.0], [150.0] * 3) is None
    lo, hi, ok = orbit.gamma_range(0.0, 0.5 * 30.0 / 110.0, 26500.0)
    assert ok and hi == pytest.approx(1.0615, abs=0.002) and lo == pytest.approx(-hi, abs=1e-12)
    lo, hi, ok = orbit.gamma_range(0.0, 0.5, 1500.0)
    assert not ok and (lo, hi) == (-90.0, 90.0)
    lo, hi, ok = orbit.gamma_range(0.3, 0.2, 1500.0)
    assert not ok and hi == 90.0 and -90.0 < lo < 90.0


def test_gamma_grid_contains_ends_and_fitted():
    g = orbit.gamma_grid(-1.0, 1.0, 0.123)
    assert g == sorted(g)
    assert g[0] == -1.0 and g[-1] == 1.0 and 0.123 in g
    assert len(g) == 22
    assert len(orbit.gamma_grid(-1.0, 1.0, 0.0)) == 21


def test_synthetic_assessed_not_contradicted(tmp_path):
    out = run(tmp_path)
    expect = orbit.r_local(LAT) + ALT - 6378.137
    assert out["status"] == "assessed"
    assert out["launch_tag"] == "2026-246" and out["vehicle"] == "stage2"
    assert out["state"]["seco_t"] == 500.0 and out["state"]["alt_km"] == 250.0
    assert out["state"]["gamma_deg"] == 0.0 and out["state"]["n_alt_samples"] == 11
    assert out["derived"]["apogee_km"] == pytest.approx(expect, abs=0.5)
    assert out["derived"]["perigee_km"] == pytest.approx(expect, abs=0.5)
    assert out["difference"]["apogee_km"] == pytest.approx(expect - 250.0, abs=0.5)
    assert out["verdict"] == "not contradicted"
    assert out["verdict_basis"] == orbit.VERDICT_BASIS
    assert out["published"] == {
        "status": "assessed", "source": orbit.TRUTH_SOURCE, "perigee_km": 240.0,
        "apogee_km": 250.0, "inc_deg": 53.0, "mission": "Starlink Group 15-18",
        "launch_date": "2026 Oct 31 0404:34"}
    imp = out["implied_speed"]
    assert imp["status"] == "assessed"
    assert abs(imp["delta_kmh"]) < 30.0
    speed = circular_speed_kmh()
    assert imp["overlay_range_kmh"] == pytest.approx([speed - 0.5, speed + 0.5], abs=0.002)
    assert imp["delta_range_kmh"] == pytest.approx(
        [imp["delta_kmh"] - 0.5, imp["delta_kmh"] + 0.5], abs=0.002)
    unc = out["uncertainty"]
    assert unc["status"] == "assessed"
    assert unc["alt_km"] == [249.5, 250.5]
    assert unc["speed_kmh"] == pytest.approx([speed - 0.5, speed + 0.5], abs=0.002)
    assert unc["gamma_deg"][0] < 0.0 < unc["gamma_deg"][1]
    assert unc["apogee_km"][0] <= out["derived"]["apogee_km"] <= unc["apogee_km"][1]
    assert unc["perigee_km"][0] <= out["derived"]["perigee_km"] <= unc["perigee_km"][1]
    assert unc["apogee_diff_km"] == pytest.approx(
        [unc["apogee_km"][0] - 250.0, unc["apogee_km"][1] - 250.0], abs=0.002)
    assert out["apogee_range_km"] == pytest.approx(
        unc["apogee_km"][1] - unc["apogee_km"][0], abs=0.002)
    assert sorted(unc["contributions"]) == ["apogee_km_alt_only", "apogee_km_gamma_only",
                                            "apogee_km_speed_only"]
    for pair in unc["contributions"].values():
        assert unc["apogee_km"][0] <= pair[0] <= pair[1] <= unc["apogee_km"][1]
    assert out["notes"] == [orbit.NOTE_NO_CLAIM, orbit.NOTE_LATITUDE, orbit.NOTE_LATER_BURN]
    assert out["flags"] == []
    for k in orbit.ITEMS:
        assert out[k]["status"] == "assessed" and out[k]["source"]


def test_synthetic_inconsistent_and_implied_withheld(tmp_path):
    out = run(tmp_path, perigee="300", apogee="500", flag="?")
    assert out["status"] == "assessed"
    assert out["verdict"] == "inconsistent"
    assert out["uncertainty"]["status"] == "assessed"
    assert out["uncertainty"]["apogee_diff_km"][1] < -0.5
    assert out["implied_speed"]["status"].startswith("withheld: ")
    assert out["implied_speed"]["delta_kmh"] is None
    assert out["implied_speed"]["overlay_range_kmh"] is None
    assert out["implied_speed"]["delta_range_kmh"] is None
    assert out["flags"] == [orbit.FLAG_UNCERTAIN]


def test_transatmospheric_still_compared(tmp_path):
    out = run(tmp_path, perigee="    -40")
    assert out["status"] == "assessed"
    assert out["flags"] == ["transatmospheric insertion"]
    assert out["verdict"] in ("not contradicted", "inconsistent")
    assert out["difference"]["perigee_km"] > 200.0


def test_ship_vehicle_used(tmp_path):
    doc = make_doc()
    doc["vehicles"]["ship"] = doc["vehicles"].pop("stage2")
    doc["events"][0]["vehicle"] = "ship"
    out = orbit.section(doc, ctx_for(make_root(tmp_path, tag="2026-225"), "ss14"))
    assert out["status"] == "assessed" and out["vehicle"] == "ship"
    assert orbit.NOTE_LATER_BURN not in out["notes"]
    assert orbit.NOTE_LATITUDE in out["notes"]


# (a) ss13-like: identical whole km altitudes do not pin gamma to zero
def test_ss13_like_not_contradicted(tmp_path):
    out = run_ss13(tmp_path)
    assert out["status"] == "assessed" and out["vehicle"] == "ship"
    assert out["state"]["n_alt_samples"] == 11
    assert out["state"]["gamma_deg"] == 0.0
    # the single gamma 0 derivation misses the published apogee by about 50 km
    assert -56.0 < out["difference"]["apogee_km"] < -45.0
    unc = out["uncertainty"]
    assert unc["status"] == "assessed"
    assert unc["gamma_deg"][0] == pytest.approx(-1.0615, abs=0.002)
    assert unc["gamma_deg"][1] == pytest.approx(1.0615, abs=0.002)
    assert unc["alt_km"] == [147.5, 148.5]
    assert unc["speed_kmh"] == [26499.5, 26500.5]
    assert unc["apogee_km"][0] < 146.0 and unc["apogee_km"][1] > 195.0
    assert unc["apogee_diff_km"][0] < 0.0 < unc["apogee_diff_km"][1]
    assert out["verdict"] == "not contradicted"


def test_ss13_like_old_single_gamma_verdict_is_gone(tmp_path):
    out = run_ss13(tmp_path)
    # the old rule (|apogee difference| <= 25 km at gamma 0) would have said inconsistent
    assert abs(out["difference"]["apogee_km"]) > 25.0
    assert out["verdict"] != "inconsistent"
    assert "apogee_tol_km" not in out and "sensitivity" not in out


# (b) far outside the range
def test_ss13_like_far_outside_is_inconsistent(tmp_path):
    out = run_ss13(tmp_path, perigee="300", apogee="400")
    assert out["status"] == "assessed"
    assert out["uncertainty"]["status"] == "assessed"
    assert out["uncertainty"]["apogee_km"][1] < 399.5
    assert out["verdict"] == "inconsistent"
    out = run_ss13(tmp_path, perigee="30", apogee="100")
    assert out["uncertainty"]["apogee_km"][0] > 100.5
    assert out["verdict"] == "inconsistent"


# (c) range extremes equal brute force derive()
def test_range_equals_brute_force_symmetric_gamma(tmp_path):
    out = run_ss13(tmp_path)
    grid, corners, (g_lo, g_hi) = brute(SS_SPEED, SS_ALT, 0.0, SS_LAT, SS_INC)
    unc = out["uncertainty"]
    assert unc["gamma_deg"] == pytest.approx([g_lo, g_hi], abs=0.002)
    assert unc["apogee_km"][0] == pytest.approx(min(x[1] for x in grid), abs=0.002)
    assert unc["apogee_km"][1] == pytest.approx(max(x[1] for x in grid), abs=0.002)
    assert unc["perigee_km"][0] == pytest.approx(min(x[0] for x in grid), abs=0.002)
    assert unc["perigee_km"][1] == pytest.approx(max(x[0] for x in grid), abs=0.002)
    # the outer extremes sit at the corners of the uncertainty box
    assert unc["apogee_km"][1] == pytest.approx(max(x[1] for x in corners), abs=0.002)
    assert unc["perigee_km"][0] == pytest.approx(min(x[0] for x in corners), abs=0.002)
    # gamma range spans zero: the lowest apogee is inside, not at a gamma end
    assert unc["apogee_km"][0] < min(x[1] for x in corners) - 10.0


def test_range_equals_brute_force_corners_monotone_case(tmp_path):
    # below 100 km the step is 0.1 km, so a 0.05 km/s climb keeps gamma positive
    out = run_ss13(tmp_path, make_ss13(alt=80.0, slope=0.05))
    grid, corners, (g_lo, g_hi) = brute(SS_SPEED, 80.0, 0.05, SS_LAT, SS_INC)
    unc = out["uncertainty"]
    assert unc["status"] == "assessed"
    assert g_lo > 0.0
    assert unc["gamma_deg"] == pytest.approx([g_lo, g_hi], abs=0.002)
    assert unc["alt_km"] == pytest.approx([79.95, 80.05], abs=0.002)
    assert unc["apogee_km"][0] == pytest.approx(min(x[1] for x in grid), abs=0.002)
    assert unc["apogee_km"][1] == pytest.approx(max(x[1] for x in grid), abs=0.002)
    assert unc["apogee_km"][0] == pytest.approx(min(x[1] for x in corners), abs=0.002)
    assert unc["apogee_km"][1] == pytest.approx(max(x[1] for x in corners), abs=0.002)


def test_contributions_match_single_variable_brute_force(tmp_path):
    out = run_ss13(tmp_path)
    c = out["uncertainty"]["contributions"]
    alt_only = [orbit.derive(SS_SPEED, a, 0.0, SS_LAT, SS_INC)[1] for a in (147.5, 148.0, 148.5)]
    spd_only = [orbit.derive(s, SS_ALT, 0.0, SS_LAT, SS_INC)[1]
                for s in (SS_SPEED - 0.5, SS_SPEED, SS_SPEED + 0.5)]
    assert c["apogee_km_alt_only"] == pytest.approx([min(alt_only), max(alt_only)], abs=0.002)
    assert c["apogee_km_speed_only"] == pytest.approx([min(spd_only), max(spd_only)], abs=0.002)
    g = c["apogee_km_gamma_only"]
    assert g[0] == pytest.approx(out["derived"]["apogee_km"], abs=0.002)
    assert g[1] - g[0] > 50.0
    assert g[1] - g[0] > c["apogee_km_alt_only"][1] - c["apogee_km_alt_only"][0]


# (d) the altitude step switches at 100 km
def test_alt_step_switch_changes_ranges(tmp_path):
    hi = run_ss13(tmp_path, make_ss13(alt=100.0))["uncertainty"]
    lo = run_ss13(tmp_path, make_ss13(alt=99.0))["uncertainty"]
    assert hi["status"] == "assessed" and lo["status"] == "assessed"
    assert hi["alt_km"] == [99.5, 100.5]
    assert lo["alt_km"] == [98.95, 99.05]
    assert hi["gamma_deg"][1] == pytest.approx(1.0615, abs=0.002)
    assert lo["gamma_deg"][1] == pytest.approx(0.10614, abs=0.001)
    assert lo["gamma_deg"][0] == pytest.approx(-0.10614, abs=0.001)
    assert (hi["apogee_km"][1] - hi["apogee_km"][0]) > 5.0 * (lo["apogee_km"][1] - lo["apogee_km"][0])


# (e) the range is far wider than the old linear 0.1 deg step suggested
def test_range_wider_than_linear_sensitivity(tmp_path):
    out = run_ss13(tmp_path)
    base = orbit.derive(SS_SPEED, SS_ALT, 0.0, SS_LAT, SS_INC)[1]
    linear = abs(orbit.derive(SS_SPEED, SS_ALT, 0.1, SS_LAT, SS_INC)[1] - base)
    assert linear < 5.0
    unc = out["uncertainty"]
    width = unc["apogee_km"][1] - unc["apogee_km"][0]
    assert out["apogee_range_km"] == pytest.approx(width, abs=0.002)
    assert width > 10.0 * linear
    assert width > 50.0


# (f) withheld when a grid state has no bound orbit
def test_withheld_when_some_grid_state_unbound(tmp_path):
    lo, hi = 30000.0, 50000.0
    assert orbit.derive(lo, ALT, 0.0, LAT, INC) is not None
    assert orbit.derive(hi, ALT, 0.0, LAT, INC) is None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if orbit.derive(mid, ALT, 0.0, LAT, INC) is None:
            hi = mid
        else:
            lo = mid
    speed = lo - 0.1
    assert orbit.derive(speed, ALT, 0.0, LAT, INC) is not None
    assert orbit.derive(speed + 0.5, ALT, 0.0, LAT, INC) is None
    doc = make_doc()
    v = doc["vehicles"]["stage2"]
    v["speed_kmh"] = [speed] * len(v["t"])
    out = run(tmp_path, doc)
    assert out["status"] == "assessed"
    assert out["derived"]["status"] == "assessed"
    unc = out["uncertainty"]
    assert unc["status"] == ("withheld: some states inside the display uncertainty "
                             "have no bound orbit")
    assert unc["apogee_km"] is None and unc["perigee_km"] is None
    assert unc["apogee_diff_km"] is None
    assert all(x is None for x in unc["contributions"].values())
    assert unc["gamma_deg"] is not None and unc["alt_km"] == [249.5, 250.5]
    assert out["verdict"] == "not determinable"
    assert out["apogee_range_km"] is None


def test_withheld_when_gamma_range_not_bounded(tmp_path):
    doc = make_doc()
    v = doc["vehicles"]["stage2"]
    v["speed_kmh"] = [1500.0] * len(v["t"])
    v["alt_status"] = ["read" if abs(t - TS) <= 1 else "filled" for t in v["t"]]
    assert orbit.derive(1500.0, ALT, 0.0, LAT, INC) is not None
    out = run(tmp_path, doc)
    assert out["status"] == "assessed"
    assert out["state"]["n_alt_samples"] == 3
    unc = out["uncertainty"]
    assert unc["status"] == "withheld: gamma range not bounded"
    assert unc["gamma_deg"] == [-90.0, 90.0]
    assert unc["apogee_km"] is None and unc["apogee_diff_km"] is None
    assert out["verdict"] == "not determinable"
    assert out["apogee_range_km"] is None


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
    # three samples at -5, 0, 5 s: dslope = 0.5 * 10 / 50 = 0.1 km/s
    expect = math.degrees(math.asin(0.1 / (circular_speed_kmh() / 3600.0)))
    assert out["uncertainty"]["gamma_deg"] == pytest.approx([-expect, expect], abs=0.002)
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
    g = out["uncertainty"]["gamma_deg"]
    assert g[0] < out["state"]["gamma_deg"] < g[1]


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
    c = json.dumps(run_ss13(tmp_path), sort_keys=True, allow_nan=False)
    d = json.dumps(run_ss13(tmp_path), sort_keys=True, allow_nan=False)
    assert c == d and c.isascii()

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
    walk(json.loads(c))


def test_no_dashes_in_strings(tmp_path):
    text = json.dumps(run_ss13(tmp_path), sort_keys=True)
    assert "\\u2014" not in text and "\\u2013" not in text
    src = Path(orbit.__file__).read_text(encoding="utf-8")
    assert src.isascii()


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
    assert one["orbit_truth"]["verdict"] == "not contradicted"


def test_committed_truth_file():
    rows, err = orbit.load_truth(REPO)
    assert err == ""
    for tag in orbit.RUN_TAG.values():
        assert len(rows.get(tag, [])) == 1, tag
    f9b = rows["2026-246"][0]
    assert (f9b["Perigee"], f9b["Apogee"], f9b["Inc"]) == ("135", "271", "70.0")
    assert rows["2023-131"][0]["Perigee"] == "-"
    assert rows["2026-251"][0]["Apoflag"] == "?"


def check_committed(sec):
    """Structural checks only: nothing here is tuned to the committed numbers."""
    assert sec["status"] == "assessed" or sec["status"].startswith("not assessed: ")
    assert sec["verdict_basis"] == orbit.VERDICT_BASIS
    unc = sec["uncertainty"]
    if sec["status"] != "assessed":
        assert sec["verdict"] is None and sec["derived"]["apogee_km"] is None
        assert unc["apogee_km"] is None and sec["apogee_range_km"] is None
        return
    if unc["status"] == "assessed":
        assert sec["verdict"] in (orbit.VERDICT_OK, orbit.VERDICT_BAD)
        lo, hi = unc["apogee_diff_km"]
        assert lo - 0.002 <= sec["difference"]["apogee_km"] <= hi + 0.002
        a_lo, a_hi = unc["apogee_km"]
        assert a_lo - 0.002 <= sec["derived"]["apogee_km"] <= a_hi + 0.002
        assert sec["apogee_range_km"] == pytest.approx(a_hi - a_lo, abs=0.002)
    else:
        assert unc["status"].startswith("withheld: ")
        assert sec["verdict"] == orbit.VERDICT_UNDET
        assert unc["apogee_km"] is None and sec["apogee_range_km"] is None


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
        assert sec["launch_tag"] == orbit.RUN_TAG[name]
        check_committed(sec)
        if name == "old23":
            assert sec["status"].startswith("not assessed: ")
    if not found:
        pytest.skip("no committed runs present")


def test_committed_starship_runs_range_contains_base_and_deterministic():
    found = 0
    for name in ("ss13", "ss14", "ss15"):
        path = REPO / "runs" / name / "telemetry.json"
        if not path.is_file():
            continue
        found += 1
        before = path.read_bytes()
        doc = json.loads(before.decode("utf-8"))
        ctx = {"run_dir": path.parent, "root": REPO, "name": name,
               "own_names": [name], "family": "starship"}
        one = orbit.section(doc, ctx)
        two = orbit.section(json.loads(before.decode("utf-8")), ctx)
        assert path.read_bytes() == before
        a = json.dumps(one, sort_keys=True, allow_nan=False)
        assert a == json.dumps(two, sort_keys=True, allow_nan=False)
        assert one["launch_tag"] == orbit.RUN_TAG[name]
        check_committed(one)
    if not found:
        pytest.skip("no committed starship runs present")

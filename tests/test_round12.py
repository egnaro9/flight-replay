"""Round 12 tests (director-written, Grok Bot), synthetic cases written from REPORT_round12.md:
exact flat-run search (R12-1), flat runs in powered flight (R12-4), a single in-limit step does
not make a powered phase (R12-2), the orbit check is not assessed with SECO withheld (R12-3)."""
import json
import os
import sys

import numpy as np
import pytest

from flightreplay import physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGES = {"stage1": 7000.0, "stage2": 26000.0, "ship": 26500.0}


def _flicker(kind, amp, n, rng):
    if kind == "alt":
        return np.array([amp if k % 2 else 0.0 for k in range(n)])
    return rng.uniform(-amp, amp, n)


def _case(where, c, f, rate=120.0, n0=12):
    run = list(c + f)
    if where == "into_gap":
        pre = [c - rate * (n0 - k) for k in range(n0)]
        v = pre + run + [run[-1] + rate * (k + 8) for k in range(n0)]
        sl = slice(n0 + 1, n0 + len(run))
        t = np.arange(len(v), dtype=float)
        t[n0 + len(run):] += 6.0                     # 7 s gap after the run
        return t, np.asarray(v, float), sl
    elif where == "middle":
        # the display resumes with the true value (the speed it hid during the freeze)
        pre = [c - rate * (n0 - k) for k in range(n0)]
        v = pre + run + [c + rate * (len(run) + k) for k in range(n0)]
        sl = slice(n0 + 1, n0 + len(run))
    else:
        pre = [c - rate * (n0 - k) for k in range(n0)]
        v = pre + run
        sl = slice(n0 + 1, n0 + len(run))
    t = np.arange(len(v), dtype=float)
    return t, np.asarray(v, float), sl


@pytest.mark.parametrize("stage", sorted(STAGES))
@pytest.mark.parametrize("where", ["middle", "end", "into_gap"])
@pytest.mark.parametrize("kind", ["alt", "rnd"])
@pytest.mark.parametrize("amp", [10.0, 30.0, 45.0, 50.0])
def test_flicker_of_any_amplitude_up_to_50_is_frozen(stage, where, kind, amp):
    rng = np.random.default_rng(int(amp) * 7 + len(where) + len(stage) + len(kind))
    f = _flicker(kind, amp / 2.0 if kind == "rnd" else amp, 14, rng)   # rnd: +-amp/2, range amp
    t, v, sl = _case(where, STAGES[stage], f)
    n = len(t)
    vf, _ = physics.still_mask(t, v, np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    assert vf[sl].all()


def test_red_team_f9a_flat60_pattern_is_one_flat_run():
    # raw stage 1 speed T+141 to 154 cycles 6936, 6996, 6906, 6966 (max residual 45 km/h)
    x = np.array([6936, 6996, 6906, 6966] * 3 + [6936, 6996], float)
    t = np.arange(len(x), dtype=float)
    assert physics._flat_runs(t, x) == [(0, len(x) - 1)]


def test_flat_runs_are_exact_not_grown_from_a_prefix():
    # the first two samples differ by 60 km/h (no 2-sample prefix is flat), the window is flat
    x = np.array([0.0, 60, 0, 60, 0, 60, 0, 60, 0, 60]) + 5000
    t = np.arange(10.0)
    assert physics._flat_runs(t, x) == [(0, 9)]


def test_overlapping_flat_windows_merge():
    x = np.r_[np.full(8, 5000.0), np.full(8, 5040.0)]
    t = np.arange(16.0)
    assert physics._flat_runs(t, x) == [(0, 15)]


def _smooth_resume(c, rate, n_frozen, ramp, n0=15, n1=15):
    """Powered at `rate`, n_frozen samples held at the last true value, then a linear catch-up
    ramp of `ramp` samples to the true trajectory."""
    t = np.arange(n0 + n_frozen + n1, dtype=float)
    true = c + rate * (t - n0)
    v = true.copy()
    v[n0:n0 + n_frozen] = c
    for k in range(ramp):
        i = n0 + n_frozen + k
        v[i] = c + (true[i] - c) * (k + 1) / (ramp + 1)
    return t, v


@pytest.mark.parametrize("stage,c,rate", [("stage1", 7000.0, 120.0), ("stage2", 26000.0, 110.0),
                                          ("ship", 26000.0, 90.0)])
def test_smooth_resume_grid_freeze_5_to_14_s_ramp_0_to_5_s_is_frozen(stage, c, rate):
    for n_frozen in range(6, 16):                   # 5 to 14 s of held samples
        for ramp in range(0, 6):
            t, v = _smooth_resume(c, rate, n_frozen, ramp)
            n = len(t)
            vf, _ = physics.still_mask(t, v, np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
            assert vf[16:15 + n_frozen].all(), (stage, n_frozen, ramp)


def test_a_freeze_shorter_than_5_s_is_a_listed_limit():
    t, v = _smooth_resume(7000.0, 120.0, 5, 2)        # 4 s held: below STILL_S, not a run
    n = len(t)
    vf, _ = physics.still_mask(t, v, np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    assert not vf.any()


def test_real_ss13_hot_staging_coast_is_continuous():
    # raw ss13 stack speeds T+137 to 158 (runs/ss13, ship track): the flat phase leaves no hidden velocity behind it
    v = np.array([5836, 5873, 5909, 5940, 5961, 5966, 5964, 5962, 5963, 5969, 5980, 5995, 6011, 6028,
                  6046, 6065, 6083, 6102, 6121, 6140, 6159, 6178], float)
    t = np.arange(len(v), dtype=float) + 137
    runs = physics._flat_runs(t, v)
    assert runs
    for a, b in runs:
        assert physics._continuous(t, v, a, b)
    n = len(t)
    vf, _ = physics.still_mask(t, v, np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    assert not vf.any()


def test_continuity_sees_the_hidden_velocity_of_a_smooth_ramp():
    t, v = _smooth_resume(6100.0, 35.0, 12, 3)
    (a, b), = [r for r in physics._flat_runs(t, v) if r[0] <= 15 <= r[1]]
    assert physics._powered_through(t, v, a, b) and not physics._continuous(t, v, a, b)


def test_a_velocity_extremum_is_not_powered_through():
    # ng25 stage 1 near T+195 (raw): a minimum between braking and rising, kept genuine
    v = np.array([2549, 2432, 2318, 2208, 2104, 2007, 1915, 1836, 1770, 1718, 1682, 1664, 1666, 1688,
                  1730, 1787, 1850, 1900, 1928, 1949, 1956, 1949, 1935, 1918, 1901], float)
    t = np.arange(len(v), dtype=float) + 184
    for a, b in physics._flat_runs(t, v):
        assert not physics._powered_through(t, v, a, b)


def test_a_run_that_ends_at_rest_on_the_ground_is_a_landing():
    v = np.array([131.0, 104, 80, 56, 34, 18, 7, 3, 1, 0, 0, 0, 0, 0])
    h = np.array([0.2, 0.1, 0.1, 0.1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    t = np.arange(len(v), dtype=float)
    n = len(t)
    vf, _ = physics.still_mask(t, v, h, np.ones(n, bool), np.ones(n, bool))
    assert not vf.any()


def test_a_single_step_is_not_a_sustained_powered_phase():
    # R12-2: ss15 ship coasting 26499, 26498 then one +131 km/h step to 26629 and coast on;
    # the smoothed proper g reads about 0.8 g over 4 samples, the median step does not
    pg = np.array([0.0, 0.0, 0.0, 0.0, 0.4, 0.67, 0.8, 0.8, 0.67, 0.4, 0.0, 0.0])
    pr = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    assert physics._sustained(pg, 8, 0.6)
    assert not physics._sustained(pg, 8, 0.6, pr)
    assert physics._sustained(pg, 8, 0.6, np.full(12, 0.9))
    assert physics._sustained(pg, 8, 0.6, np.full(12, np.nan))   # unknown: smoothed g decides


def test_step_proper_g_is_the_median_step():
    import pandas as pd
    mt = np.arange(20.0)
    v = np.full(20, 26500.0) - mt
    v[10:] += 131.0
    d = pd.DataFrame({"mt": mt, "speed_kmh": v, "speed_status": ["read"] * 20, "gamma_deg": np.zeros(20)})
    pr = physics.step_proper_g(d)
    assert np.nanmax(np.abs(pr)) < 0.05


def test_orbit_check_is_not_assessed_when_seco_is_withheld():
    doc = json.load(open(os.path.join(ROOT, "crosscheck", "orbit_check.json")))["cases"]["f9b"]
    assert doc["assessed"] is False and doc["status"] == "not assessed (SECO withheld)"
    assert doc["seco_t"] is None and "pre-cutoff, not a validation" in doc["state_source"]
    src = open(os.path.join(ROOT, "crosscheck", "orbit_check.py")).read()
    assert '"frozen"' not in src


# ---- survivors of the first full mutant run (round 12): the farthest flat end, the catch-up
# jump on a run between opposite slopes, and the ground exemption by altitude

def test_flat_run_takes_the_farthest_flat_end_not_the_first():
    # found by random search: the window from the first sample is flat (slope within 0.25 g, residual
    # within 50 km/h) up to the last sample, but not up to the sample before; a search that stops
    # at the first flat end returns (0, 11)
    x = np.array([14, 38, 27, 60, 82, 117, 95, 93, 85, 93, 75, 46, 45], float)
    assert physics._flat_runs(np.arange(len(x), dtype=float), x) == [(0, 12)]


def test_a_catch_up_jump_after_a_held_run_in_powered_flight_is_frozen():
    # found by random search: rising about +11.9 km/h per s, 13 s held with 1 km/h flicker, then
    # the hidden change in one step (+222 km/h) and the normal rising rate; with the jump test
    # (_resolved) off, the held samples are frozen by no other rule
    v = [6000.0, 6012.0, 6024.0, 6036.0, 6048.0, 6060.0, 6072.0, 6083.0, 6095.0, 6107.0]
    v += [6108.0, 6106.0] * 6 + [6108.0]
    v += [6330.0 + 10.0 * k for k in range(11)]
    t = np.arange(len(v), dtype=float)
    n = len(t)
    vf, _ = physics.still_mask(t, np.array(v), np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    # the merged flat window starts at the first sample, so the powered samples before the hold are
    # frozen with it (round 12 wider spans); without the jump test samples 1 to 9 stay read
    assert vf[1:23].all() and not vf[24:].any()


def test_a_slow_vehicle_held_flat_at_the_ground_is_exempt_by_altitude():
    # 30 km/h (above the 2 km/h rest limit) at 0.0 to 0.05 km for 20 s to the data end: a run at the
    # ground, not a frozen display
    t = np.arange(30.0)
    v = 30.0 + 10.0 * (np.arange(30) % 2)           # flicker of 10 km/h: flat for rule C, not still for rule A
    h = np.full(30, 0.03)
    vf, _ = physics.still_mask(t, v, h, np.ones(30, bool), np.ones(30, bool))
    assert not vf.any()
    h2 = np.full(30, 5.0)                          # the same speed at 5 km: unresolved at the data end
    vf2, _ = physics.still_mask(t, v, h2, np.ones(30, bool), np.ones(30, bool))
    assert vf2[1:].all()


@pytest.fixture(scope="module")
def rt12(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt12")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt12", "--out", str(out), "--jobs", "3"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    return {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}


def _ev12(doc, key, veh):
    return [e for e in doc["events"] if e["key"] == key and e.get("vehicle") == veh]


def test_red_team_round12_repros_through_the_pipeline(rt12):
    d = rt12["ss15__peak_ship__rival1.005_L1"]                      # R12-2: one step is no burn
    sc = _ev12(d, "seco", "ship")
    # round 14 (principle A): the +131 km/h step at T+524 is a speed gain on the coast after
    # SECO, so SECO is withheld (it was exact T+491 26508 before round 14)
    assert not sc
    assert any(w["key"] == "seco" and "principle A" in w["reason"] for w in d["events_withheld"])
    d = rt12["f9a__peak_speed_stage1__flat60_two_k14_gap3_a-10"]    # R12-1: exact window search
    assert not _ev12(d, "meco", "stage1")
    d = rt12["ss14__stage_sep_ship__flat3_rnd_k14_smooth3_a-5"]     # R12-4: continuity
    assert not _ev12(d, "meco", "booster") and not _ev12(d, "stage_sep", "ship")


def test_orbit_check_function_marks_withheld_seco_not_assessed():
    sys.path.insert(0, os.path.join(ROOT, "crosscheck"))
    import orbit_check
    f9b = orbit_check.check("f9b", orbit_check.CASES["f9b"])
    assert f9b["assessed"] is False and f9b["status"] == "not assessed (SECO withheld)"


def test_verify_all_does_not_gate_on_a_not_assessed_orbit_check():
    # round 24 (R23 M2): the condition moved into verify_all.orbit_ok; not assessed passes on exit 0
    import importlib.util
    spec = importlib.util.spec_from_file_location("va_r12", os.path.join(ROOT, "scripts", "verify_all.py"))
    va = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(va)
    assert va.orbit_ok(0, {"assessed": False}) == (False, True)
    assert va.orbit_ok(1, {"assessed": False}) == (False, False)
    src = open(os.path.join(ROOT, "scripts", "verify_all.py")).read()
    assert 'orbit check: not assessed (SECO withheld; no orbit claim is made, not a gate failure)", orb_ok' in src


def test_gate_makes_the_peak_a_bound_when_a_near_equal_value_lies_outside_its_window():
    # integration of rule 7f through gate.gate (round 12: the old23 drift repro now gives the gap
    # reason first, so this keeps the rival rule covered): two humps of 9000 and 8900 km/h
    import pandas as pd
    from flightreplay import gate
    ts = np.arange(0.0, 301.0)
    sp = np.interp(ts, [0, 100, 150, 250, 300], [4000, 9000, 5000, 8900, 4000])
    n = len(ts)
    d = pd.DataFrame({"mt": ts, "speed_kmh": sp, "alt_km": 50.0 + 0.0 * ts,
                      "speed_status": ["read"] * n, "alt_status": ["read"] * n,
                      "proper_g": np.full(n, 0.5), "source_slot": ["L"] * n})
    ev = {"key": "peak_speed", "t": 100, "value": 9000.0, "vehicle": "stage1", "label": "p", "method": "m"}
    kept, wh = gate.gate([ev], {"stage1": d}, "falcon")
    w = [x for x in wh if x["key"] == "peak_speed"]
    assert w and w[0].get("bound") == "lower" and "within 2 percent of the maximum" in w[0]["reason"]

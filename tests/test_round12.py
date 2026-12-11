"""Round 12 tests (director-written, Grok Bot), synthetic cases written from REPORT_round12.md:
exact flat-run search (R12-1), flat runs in powered flight (R12-4), a single in-limit step does
not make a powered phase (R12-2), the orbit check is not assessed with SECO withheld (R12-3)."""
import json
import os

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
        pre = [c - rate * (n0 - k) for k in range(n0)]
        v = pre + run + [run[-1] + rate * (k + 1) for k in range(n0)]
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


def test_a_freeze_that_resumes_smoothly_in_powered_flight_is_frozen():
    # R12-4: accelerating at 35 km/h per s before and after a 12 s flat run that resumes
    # without a jump (ss14 flat3_rnd smooth3 class)
    v = [5600.0 + 35 * k for k in range(15)] + [6100.0 + (k % 3) for k in range(12)] \
        + [6102.0 + 35 * (k + 1) for k in range(10)]
    t = np.arange(len(v), dtype=float)
    n = len(t)
    vf, _ = physics.still_mask(t, np.array(v), np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    assert vf[16:27].all()
    assert physics._powered_through(t, np.array(v), 15, 26)


def test_a_flat_run_between_opposite_rates_is_judged_by_its_exit():
    # accelerating into it, decelerating out of it: not powered through; a smooth exit resolves it
    v = [5600.0 + 35 * k for k in range(15)] + [6100.0 + (k % 3) for k in range(12)] \
        + [6100.0 - 20 * (k + 1) for k in range(10)]
    t = np.arange(len(v), dtype=float)
    assert not physics._powered_through(t, np.array(v), 15, 26)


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

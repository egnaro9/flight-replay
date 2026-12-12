"""Round 14 tests (red team on RC 217f85b): R14-4 recovery after a frozen run, R14-1 excluded
samples bound extremes. Repros: tests/fixtures/rt14_repros (three given by the red team); the
rest are synthetic, written from the report text."""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from flightreplay import gate, physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _hold_ramp(k, m, rate=115.0, n_after=40, n_before=20):
    """Powered at `rate` km/h per s; k s held (+-8 flicker); a smooth catch-up of m s to the
    live value; then live data (decelerating at 20 km/h per s after the catch-up ends, not flat)."""
    t = np.arange(float(n_before + k + m + n_after + 1))
    true = 6000 + rate * np.minimum(t, n_before + k + m) - 20.0 * np.maximum(t - (n_before + k + m), 0)
    v = true.copy()
    a = n_before
    lvl = true[a - 1]
    for i in range(k):
        v[a + i] = lvl + (8 if i % 2 else 0)
    e = a + k
    for j in range(m):
        v[e + j] = lvl + (j + 1) / (m + 1) * (true[e + m] - lvl)
    return t, v, a, e


def _marks(t, v):
    n = len(t)
    vread = np.ones(n, bool)
    vf, _ = physics.still_mask(t, v, np.full(n, np.nan), vread, np.zeros(n, bool))
    rc = physics.recovery_mask(t, v, vread, vf)
    return vf, rc


@pytest.mark.parametrize("m", [6, 10, 14, 18, 22])
def test_a_catch_up_after_a_frozen_run_is_recovering_not_evidence(m):
    # R14-4: the catch-up ramp samples are recovery up to the reference window that the data
    # rejoin; none of them is read evidence
    t, v, a, e = _hold_ramp(8, m)
    vf, rc = _marks(t, v)
    assert vf[a + 1:e].all()
    ramp = np.arange(e, e + m)
    assert (vf[ramp] | rc[ramp]).sum() >= m - 2
    assert not (vf | rc)[e + m + 8:].any()                       # the coast after it stays read


def test_no_reference_means_recovering_to_the_end_of_the_contiguous_data():
    # held 10 s, then a catch-up that keeps slowing through every window into the end of the data
    # (the e03 shape of round 13): no reference window, so every read sample after the run is
    # recovering (fail closed)
    v = [6000.0 + 100.0 * k for k in range(10)] + [6900.0] * 10
    v += [6900.0 + 200.0 * s - 6.0 * s * s for s in range(1, 37)]
    t = np.arange(len(v), dtype=float)
    vf, rc = _marks(t, np.array(v))
    assert vf[11:20].all() and (vf | rc)[20:].all() and rc[20:].sum() >= 30


def test_a_jump_resume_marks_no_recovery():
    # a freeze that resumes with one jump rejoins at once: the first window is the reference
    t, v, a, e = _hold_ramp(8, 0)
    vf, rc = _marks(t, v)
    assert vf[a + 1:e].all() and not rc.any()


def test_recovering_samples_are_not_evidence():
    mt = np.arange(60.0)
    v = 5000.0 + 10 * mt
    vs = ["read"] * 40 + ["recovering"] * 20
    d = pd.DataFrame({"mt": mt, "speed_kmh": v, "alt_km": 100 + 0.1 * mt, "speed_status": vs,
                      "alt_status": ["read"] * 60, "proper_g": np.ones(60), "source_slot": ["L"] * 60})
    dd = physics.derived(d)
    assert dd["accel_g"].iloc[45:].isna().all()
    ev = physics.events({"stage2": dd}, "falcon")
    assert [e["t"] for e in ev if e["key"] == "peak_speed"] == [39]
    assert "recovering" in physics.EXCLUDED_STATUS and not physics.usable(dd)[45:].any()


# ---- R14-1: an excluded sample that could exceed the maximum makes it a bound

def _peak_track(vs, v):
    n = len(v)
    mt = np.arange(float(n))
    return pd.DataFrame({"mt": mt, "speed_kmh": np.asarray(v, float), "alt_km": 100 + 0.1 * mt,
                         "speed_status": vs, "alt_status": ["read"] * n, "proper_g": np.zeros(n)})


def test_an_excluded_value_near_the_maximum_makes_the_peak_a_bound():
    v = np.r_[7000 + 10 * np.arange(50.0), 7490 - 5 * np.arange(50.0)]
    v[80:90] = 7480.0                                        # offset span showing near the maximum
    vs = ["read"] * 80 + ["offset"] * 10 + ["read"] * 10
    d = _peak_track(vs, v)
    times, vals = gate.read_series(d, "speed_kmh")
    r = gate._excluded_reason(d, "speed_kmh", times, vals, float(vals.max()), gate.A_MAX_KMH_S, "speed")
    assert r and "7480" in r and "offset" in r


def test_excluded_samples_after_the_last_read_sample_could_hide_a_higher_value():
    v = np.r_[7000 + 10 * np.arange(50.0), 7490 - 5 * np.arange(50.0)]
    vs = ["read"] * 60 + ["frozen"] * 40
    v[60:] = 6000.0                                          # a held low value, far below
    d = _peak_track(vs, v)
    times, vals = gate.read_series(d, "speed_kmh")
    r = gate._excluded_reason(d, "speed_kmh", times, vals, float(vals.max()), gate.A_MAX_KMH_S, "speed")
    assert r and r.startswith("40 frozen speed samples") and "after the last read sample" in r
    # read data to the end: nothing excluded, exact
    d2 = _peak_track(["read"] * 100, np.r_[7000 + 10 * np.arange(50.0), 7490 - 5 * np.arange(50.0)])
    t2, v2 = gate.read_series(d2, "speed_kmh")
    assert gate._excluded_reason(d2, "speed_kmh", t2, v2, float(v2.max()), gate.A_MAX_KMH_S, "speed") is None


def test_a_short_excluded_tail_that_cannot_reach_the_maximum_is_no_bound():
    v = np.r_[7000 + 10 * np.arange(50.0), 7490 - 50 * np.arange(50.0)]
    vs = ["read"] * 98 + ["frozen"] * 2
    d = _peak_track(vs, v)
    times, vals = gate.read_series(d, "speed_kmh")
    assert gate._excluded_reason(d, "speed_kmh", times, vals, float(vals.max()), gate.A_MAX_KMH_S, "speed") is None


# ---- the red team's round 14 repros through the pipeline

@pytest.fixture(scope="module")
def rt14(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt14")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt14", "--out", str(out), "--jobs", "3"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    return {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}


def _ev(doc, key, veh):
    return [e for e in doc["events"] if e["key"] == key and e.get("vehicle") == veh]


def test_r14_4_long_catch_up_at_seco_is_withheld(rt14):
    d = rt14["ss13__seco_ship__longramp_m22_k8_a-6"]
    assert _ev(d, "seco", "ship") == []
    assert any(w["key"] == "seco" and w.get("vehicle") == "ship" for w in d["events_withheld"])
    assert any("marked 'recovering'" in w for w in d["warnings"])


def test_r14_1_lagged_peak_with_an_offset_rival_is_a_bound(rt14):
    d = rt14["u432__meco_stage1__delay4_long_a-40"]
    pk = _ev(d, "peak_speed", "stage1")
    assert pk and pk[0]["bound"] == "lower"
    w = [x for x in d["events_withheld"] if x["key"] == "peak_speed" and x.get("vehicle") == "stage1"]
    # round 15: the 4 s lag after the hole at T+109..111 is now judged as a step (C0-F3), so the
    # samples from T+112 are offset (not evidence) and the peak is the last read value, a lower
    # bound; the round 14 reason (an offset rival of 7960 at T+369) no longer arises on this
    # repro; the rule itself is pinned by the synthetic tests below
    assert pk[0]["t"] == 108 and pk[0]["value"] == 3789.0
    assert w and "data ends" in w[0]["reason"]
    v = d["vehicles"]["stage1"]
    assert all(st == "offset" for t, st in zip(v["t"], v["speed_status"]) if 112 <= t <= 200)


# ---- rule 9 (round 14): a cutoff is exact only if the overlay shows thrust up to it

def _cut_track(v, vs=None):
    n = len(v)
    return pd.DataFrame({"mt": np.arange(float(n)), "speed_kmh": np.asarray(v, float),
                         "speed_status": vs or ["read"] * n})


def test_thrust_floor_constants_are_the_derived_ones():
    assert gate.THRUST_RATE_KMHS == 30.0 and gate.COAST_RATE_KMHS == 13.0
    assert gate.FLOOR_WIN_S == 2 and gate.FLOOR_JITTER_S == 1.0 and gate.FLOOR_ROUND_KMH == 1.0
    assert gate.FLOOR_COAST_SKIP_S == 2 and gate.W == 10


def test_a_held_powered_side_makes_the_cutoff_not_exact():
    # rising 110 km/h per s, held 4 s (+8 flicker) just before the identified MECO at T+30
    v = [5000.0 + 110 * k for k in range(40)]
    for k in range(25, 29):
        v[k] = v[24] + (8 if k % 2 else 0)
    ev = {"key": "seco", "vehicle": "stage2", "t": 30}
    r = gate._thrust_floor_reason(ev, _cut_track(v), "falcon")
    assert r and "powered side" in r
    # the same track without the hold is exact
    v2 = [5000.0 + 110 * k for k in range(40)]
    assert gate._thrust_floor_reason(ev, _cut_track(v2), "falcon") is None


def test_the_powered_floor_at_its_edge():
    # a 2 s window rising exactly 29 km/h (30 km/h per s over 1 s, less 1 km/h) passes, 28 fails
    for rise, ok in ((29.0, True), (28.0, False)):
        v = [5000.0 + 100 * k for k in range(20)] + [6900.0 + rise * 0.5 * k for k in range(1, 3)]
        v += [v[-1] - 1.0 * k for k in range(1, 15)]
        ev = {"key": "seco", "vehicle": "ship", "t": 21}
        assert (gate._thrust_floor_reason(ev, _cut_track(v), "starship") is None) == ok


def test_a_flat_coast_after_a_first_stage_meco_makes_it_not_exact():
    # Falcon stage 1: powered up to T+30, then held 8 s instead of the 15 km/h per s coast
    v = [5000.0 + 110 * k for k in range(31)] + [8300.0] * 8 + [8300.0 - 15 * k for k in range(1, 20)]
    ev = {"key": "meco", "vehicle": "stage1", "t": 30}
    r = gate._thrust_floor_reason(ev, _cut_track(v), "falcon")
    assert r and "coast side" in r
    v2 = [5000.0 + 110 * k for k in range(31)] + [8300.0 - 15 * k for k in range(1, 28)]
    assert gate._thrust_floor_reason(ev, _cut_track(v2), "falcon") is None


def test_no_coast_side_check_for_a_starship_seco():
    # a nearly flat orbital coast after SECO is genuine
    v = [25000.0 + 90 * k for k in range(31)] + [27700.0 - 0.5 * k for k in range(1, 20)]
    ev = {"key": "seco", "vehicle": "ship", "t": 30}
    assert gate._thrust_floor_reason(ev, _cut_track(v), "starship") is None


def test_frozen_samples_count_as_displayed_for_the_floor():
    v = [5000.0 + 110 * k for k in range(40)]
    for k in range(24, 29):
        v[k] = v[23]
    vs = ["read"] * 24 + ["frozen"] * 5 + ["read"] * 11
    ev = {"key": "seco", "vehicle": "stage2", "t": 30}
    assert gate._thrust_floor_reason(ev, _cut_track(v, vs), "falcon")


def test_r14_2_hold_at_meco_is_withheld(rt14):
    d = rt14["f9a__peak_speed_stage1__xtrV_m10_k6_amp8_a-2"]
    assert _ev(d, "meco", "stage1") == []
    w = [x for x in d["events_withheld"] if x["key"] == "meco" and x.get("vehicle") == "stage1"]
    assert w and "rule 9" in w[0]["reason"]

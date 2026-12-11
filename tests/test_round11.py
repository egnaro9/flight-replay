"""Round 11 tests (director-written, Grok Bot): one rule for the freeze, flicker and creep class
(R11-1, R11-1b, R11-5). A flat run of speed (robust fit) is evidence of a cutoff only if read
data that continue physically follow its far end. Repros: tests/fixtures/rt11_repros (the four
given by the red team); the synthetic cases below are written from REPORT_round11.md."""
import json
import os
import sys

import numpy as np
import pytest

from flightreplay import physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _powered_then(flat, after=None, rate=120.0, n0=12, v0=6000.0):
    """n0 s of powered ascent at `rate` km/h per s, then the `flat` values, then `after`."""
    v = [v0 + rate * k for k in range(n0)] + list(flat) + list(after or [])
    t = np.arange(len(v), dtype=float)
    return t, np.asarray(v, float)


def _mask(t, v, h=None, slot=None):
    h = np.full(len(t), np.nan) if h is None else np.asarray(h, float)
    return physics.still_mask(t, v, h, np.ones(len(t), bool), np.isfinite(h), slot)[0]


def _flick(c, amp, n):
    return [c + (amp if k % 2 else 0.0) for k in range(n)]


def test_flat_rate_is_the_seco_cutoff_level():
    assert physics.FLAT_RATE_KMHS == pytest.approx(physics.SECO_LO * physics.G0 * 3.6)
    assert 8.8 < physics.FLAT_RATE_KMHS < 8.9


@pytest.mark.parametrize("amp", [3.0, 7.0, 15.0, 40.0])
def test_flicker_of_any_amplitude_ending_the_data_is_frozen(amp):
    # R11-1b: old23 flick15 alternates 25972/25987 from T+514 to the data end
    t, v = _powered_then(_flick(7440.0, amp, 10))
    vf = _mask(t, v)
    assert vf[13:22].all() and not vf[:13].any()


@pytest.mark.parametrize("amp", [3.0, 7.0, 15.0])
def test_flicker_into_a_gap_is_frozen(amp):
    # R11-1: f9b jit_alt3 7197/7200 from T+143 to 155, then the overlay switch gap to T+162
    t, v = _powered_then(_flick(7197.0, amp, 13), [7867.0 - 13 * k for k in range(6)])
    t[25:] += 6.0                                   # 7 s gap after the flat run
    vf = _mask(t, v)
    assert vf[13:25].all() and not vf[25:].any()


def test_creep_into_missing_data_is_frozen():
    # R11-5: ss15 creepB7, +7 km/h per s from T+486 to 498, then no ship data
    t, v = _powered_then([26156.0 + 7 * k for k in range(13)])
    assert _mask(t, v)[13:25].all()


def test_creep_faster_than_the_cutoff_level_is_not_a_flat_run():
    t, v = _powered_then([26156.0 + 10 * k for k in range(13)])
    assert not _mask(t, v).any()


def test_a_flat_run_ending_at_an_overlay_switch_is_unresolved():
    flat = [7000.0] * 3 + [7001.0] * 3 + [7000.0] * 3
    t, v = _powered_then(flat, [7000.0 - 13 * k for k in range(40)])
    slot = np.array(["L"] * 21 + ["R"] * 40, object)
    assert _mask(t, v, slot=slot)[13:21].all()
    assert not _mask(t, v, slot=slot)[22:].any()


def test_a_flat_run_resolved_by_continuing_data_is_kept():
    # ss13 clean stack after booster MECO: 5961, 5966, 5964, 5962, 5963, 5969, then 5980, 5995,
    # 6011, 6028 (hot staging): the run continues physically
    v = [5909.0, 5940.0, 5961.0, 5966.0, 5964.0, 5962.0, 5963.0, 5969.0, 5980.0, 5995.0, 6011.0, 6028.0, 6046.0]
    v += [6046.0 + 18 * k for k in range(1, 15)]      # hot staging continues (synthetic)
    t = np.arange(len(v), dtype=float)
    assert not _mask(t, np.asarray(v)).any()


def test_a_flat_run_ending_in_a_catch_up_jump_is_frozen():
    # round 10 N3 class: flicker, then the hidden change at once, then the normal rate
    t, v = _powered_then(_flick(7197.0, 3.0, 10), [7700.0, 7713.0, 7726.0, 7739.0], rate=120.0)
    vf = _mask(t, v)
    assert vf[13:22].all() and not vf[22:].any()


def test_resolution_needs_three_samples_after_the_run():
    # an engine lighting after a coast: the next samples rise at the powered rate
    t, v = _powered_then(_flick(7197.0, 3.0, 10), [7320.0, 7440.0])
    assert _mask(t, v)[13:22].all()
    t, v = _powered_then(_flick(7197.0, 3.0, 10), [7320.0, 7440.0, 7560.0])
    assert not _mask(t, v).any()


def test_a_confirmed_coast_is_kept_at_the_data_end():
    # Starship ship after SECO: speed falls about 1 km/h per 10 s while climbing 0.19 km/s
    n = 40
    t = np.arange(n, dtype=float)
    v = 26520.0 - 1.0 * t
    h = np.round(160.0 + 0.19 * t)
    assert not _mask(t, v, h).any()


def test_zero_acceleration_with_a_flat_altitude_is_not_a_confirmed_coast():
    n = 40
    t = np.arange(n, dtype=float)
    v = 26520.0 - 0.1 * t
    assert _mask(t, v, np.full(n, 161.0))[1:].all()


def test_a_coast_that_climbs_needs_the_matching_deceleration():
    # booster-like: climbing 1 km/s at 2 km/s should lose about 17.6 m/s^2; a flat speed is no coast
    t = np.arange(20, dtype=float)
    v = np.full(20, 7200.0) + np.where(t % 2 == 1, 3.0, 0.0)
    h = 50.0 + 1.0 * t
    assert physics._coast_confirmed(0, 19, 7200.0, 0.0, t, h, np.ones(20, bool)) is False
    assert physics._coast_confirmed(0, 19, 26520.0, -0.1, t, np.round(160 + 0.19 * t),
                                    np.ones(20, bool)) is True


def test_a_landing_on_the_ground_is_exempt():
    # f9a stage 1 after landing: 56, 34, 18, 7, 3, 1, 0 ... km/h at 0.0 km to the data end
    v = [56.0, 34.0, 18.0, 7.0, 3.0, 1.0] + [0.0] * 6
    t = np.arange(len(v), dtype=float)
    h = [0.1] + [0.0] * 11
    assert not _mask(t, np.asarray(v), h).any()


def test_fit_and_flat_helpers():
    t = np.arange(6, dtype=float)
    r, e = physics._fit(t, np.array([0.0, 15, 0, 15, 0, 15]))
    assert abs(r) < 3.1 and 7.5 <= e <= 10.0
    assert physics._is_flat(t, np.array([0.0, 15, 0, 15, 0, 15]))
    assert not physics._is_flat(t, np.array([0.0, 120, 0, 120, 0, 120]))   # residual > 50
    assert not physics._is_flat(t, 9.0 * t)
    assert physics._is_flat(t, 8.0 * t)


def test_flat_runs_split_on_a_gap_and_a_slot_change():
    t = np.array([0, 1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15], float)
    x = np.full(len(t), 100.0)
    assert physics._flat_runs(t, x) == [(0, 6), (7, 13)]
    s = np.array(["L"] * 10 + ["R"] * 4, object)
    assert physics._flat_runs(t, x, s) == [(0, 6)]


@pytest.fixture(scope="module")
def rt11(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt11")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt11", "--out", str(out), "--jobs", "4"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    docs = {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}
    return res, docs


def _ev(doc, key, veh):
    return [e for e in doc["events"] if e["key"] == key and e.get("vehicle") == veh]


@pytest.mark.parametrize("rid,key,veh", [("f9b__meco_stage1__jit_alt3_k12_a-6", "meco", "stage1"),
                                         ("f9b__peak_speed_stage1__flick7_k12_a-8", "meco", "stage1"),
                                         ("ss15__peak_speed_ship__creepB7_k12_a-6", "seco", "ship")])
def test_r11_freeze_before_a_transition_withholds_it(rt11, rid, key, veh):
    res, docs = rt11
    d = docs[rid]
    assert not _ev(d, key, veh)
    assert key in {w["key"] for w in d["events_withheld"] if w.get("vehicle") in (veh, None)}
    assert any("implausibly still" in w for w in d["warnings"])


def test_r11_flicker_at_the_data_end_gives_no_seco(rt11):
    res, docs = rt11
    d = docs["old23__peak_speed_stage2__flick15_k12_a-8"]
    assert not _ev(d, "seco", "stage2")
    pk = _ev(d, "peak_speed", "stage2")
    assert pk and pk[0]["bound"] == "lower"
    assert any(w.startswith("stage2: 9 samples (T+515 to T+523) are implausibly still") for w in d["warnings"])


def test_r11_4_orbit_check_nulls_seco_t_when_seco_is_withheld():
    src = open(os.path.join(ROOT, "crosscheck", "orbit_check.py")).read()
    assert '"seco_t": ts if source == "SECO event" else None' in src and '"state_t": ts' in src

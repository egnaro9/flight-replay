"""Round 13 tests (red team on RC 1416506): R13-2 catch-up ramps after a freeze, R13-3 multi-frame
speed offsets, R13-6 orbit check output when not assessed, R13-7 verify lock. Repros:
tests/fixtures/rt13_repros (four given by the red team); the rest are synthetic, written from
the report text."""
import fcntl
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from flightreplay import physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _mask(t, v):
    n = len(t)
    vf, _ = physics.still_mask(t, v, np.full(n, np.nan), np.ones(n, bool), np.zeros(n, bool))
    return vf


# ---- R13-2: freeze followed by a smooth catch-up of any length up to 20 s

@pytest.mark.parametrize("m", [0, 2, 4, 6, 8, 10, 12, 16, 20])
def test_min_r13_2_grid_catch_up_of_any_length_is_frozen(m):
    # the red team's min_r13_2_still_mask.py, extended to 16 and 20 s (powered at 115 km/h per s,
    # 12 s held with +-15 flicker, then a smooth catch-up of m s to the live value)
    t = np.arange(80.0)
    true = 6000 + 115 * t
    v = true.copy()
    a, k = 20, 12
    lvl = true[a - 1]
    for i in range(k):
        v[a + i] = lvl + (30 if i % 2 else 0)
    e = a + k
    if m:
        tgt = true[e + m]
        for j in range(m):
            v[e + j] = lvl + (j + 1) / (m + 1) * (tgt - lvl)
    assert _mask(t, v)[a:e].sum() >= k - 1


@pytest.mark.parametrize("stage,c,rate", [("stage1", 7000.0, 120.0), ("stage2", 26000.0, 110.0),
                                          ("ship", 26000.0, 90.0)])
def test_smooth_resume_grid_catch_up_up_to_20_s_is_frozen(stage, c, rate):
    import test_round12 as T
    for n_frozen in range(6, 16):
        for ramp in range(0, 21):
            t, v = T._smooth_resume(c, rate, n_frozen, ramp, n1=40)
            assert _mask(t, v)[16:15 + n_frozen].all(), (stage, n_frozen, ramp)


def test_a_genuine_coast_then_steady_burn_is_continuous():
    # coast 8 s (losing 4 km/h per s), then a steady burn: every later window points back to the
    # coast's level (an exactly constant speed would be a still run, rule A)
    v = [6000.0 + 100.0 * k for k in range(10)] + [6896.0 - 4.0 * k for k in range(8)]
    v += [6868.0 + 60.0 * k for k in range(1, 40)]
    t = np.arange(len(v), dtype=float)
    assert not _mask(t, np.array(v)).any()


def test_a_catch_up_that_runs_into_the_data_end_is_not_continuous():
    # held 10 s, then a ramp steeper than what follows it, but the data end before the ramp does:
    # no window beyond the ramp, so the run is not continuous (fail closed)
    v = [6000.0 + 100.0 * k for k in range(10)] + [6900.0] * 10
    v += [6900.0 + 150.0 * k for k in range(1, 12)] + [8550.0 + 20.0 * k for k in range(1, 8)]
    t = np.arange(len(v), dtype=float)
    x = np.array(v)
    (a, b), = [r for r in physics._flat_runs(t, x) if r[0] <= 12 <= r[1]]
    assert not physics._continuous(t, x, a, b)


def test_a_catch_up_that_keeps_slowing_through_every_window_is_not_continuous():
    # held 10 s, then a speed that decelerates by 12 km/h per s per s (more than the 8.8 km/h per s
    # flat rate between neighbouring windows) for 36 s: every window that can be compared is
    # steeper than a later one, there is no reference, the run is not continuous (fail closed)
    v = [6000.0 + 100.0 * k for k in range(10)] + [6900.0] * 10
    v += [6900.0 + 200.0 * s - 6.0 * s * s for s in range(1, 37)]
    t = np.arange(len(v), dtype=float)
    x = np.array(v)
    (a, b), = [r for r in physics._flat_runs(t, x) if r[0] <= 12 <= r[1]]
    assert not physics._continuous(t, x, a, b)
    assert _mask(t, x)[a + 1:b + 1].all()


def test_cont_max_bounds_the_scan():
    assert physics.CONT_MAX_S == 24.0 and physics.CONT_SKIP_S == 2.0


# ---- R13-3: multi-frame speed offsets

def test_a_persistent_offset_marks_every_later_sample_on_the_slot():
    t = np.arange(40.0)
    v = 6000 + 105 * t
    v[20:] += 250                                      # one-strip level shift that persists
    m = physics.step_mask(t, v, np.ones(40, bool))
    assert not m[:20].any() and m[20:].all()
    t2 = np.concatenate([t, np.arange(50.0, 60.0)])   # after a gap the offset may persist
    v2 = np.concatenate([v, 6000 + 105 * np.arange(50.0, 60.0) + 250])
    m2 = physics.step_mask(t2, v2, np.ones(len(t2), bool))
    assert m2[20:].all() and not m2[:20].any()


def test_a_temporary_bump_marks_only_the_bump():
    t = np.arange(40.0)
    v = 5000 + 50 * t
    v[20:24] += 130                                    # +130 km/h for 4 strips
    m = physics.step_mask(t, v, np.ones(40, bool))
    assert m[20:24].all() and not m[:20].any() and not m[24:].any()


def test_a_genuine_change_of_rate_and_a_lagged_frame_are_not_offsets():
    t = np.arange(40.0)
    v = np.where(t <= 20, 7000 + 110 * t, 7000 + 110 * 20 - 20 * (t - 20))   # MECO at T+20
    assert not physics.step_mask(t, v, np.ones(40, bool)).any()
    # old23 stage 1 T+429 to 442 (raw): a lagged frame at T+432 and a dropped T+433
    tt = np.array([429, 430, 431, 432, 434, 435, 436, 437, 438, 439, 440, 441, 442], float)
    vv = np.array([3904, 3718, 3561, 3501, 2971, 2801, 2644, 2495, 2360, 2232, 2110, 2002, 1904], float)
    assert not physics.step_mask(tt, vv, np.ones(len(tt), bool)).any()


def test_offset_samples_are_not_evidence():
    import pandas as pd
    t = np.arange(40.0)
    v = 6000 + 105 * t
    v[20:] += 250
    n = len(t)
    d = pd.DataFrame({"mt": t, "speed_kmh": v, "alt_km": 50 + 0.5 * t, "speed_status": ["read"] * n,
                      "alt_status": ["read"] * n, "source_slot": ["L"] * n})
    d = physics.mark_frozen(d)
    assert (d["speed_status"][20:] == "offset").all() and (d["speed_status"][:20] == "read").all()
    dd = physics.derived(d)
    assert not np.isfinite(dd["accel_g"][20:]).any()
    assert not physics.usable(dd)[20:].any()


# ---- red team round 13 repros through the pipeline

@pytest.fixture(scope="module")
def rt13(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt13")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt13", "--out", str(out), "--jobs", "3"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    docs = {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}
    return res, docs


def _ev(doc, key, veh):
    return [e for e in doc["events"] if e["key"] == key and e.get("vehicle") == veh]


def test_r13_2_repros_are_withheld(rt13):
    res, docs = rt13
    d = docs["f9a__meco_stage1__xtrV_m10_k12_amp30_a-6"]
    assert res["f9a__meco_stage1__xtrV_m10_k12_amp30_a-6"]["events"] == []
    assert not _ev(d, "meco", "stage1") and not _ev(d, "boostback_start", "stage1")
    d = docs["ss13__seco_ship__xtrfull_m6_k10_amp30_a-6"]
    assert res["ss13__seco_ship__xtrfull_m6_k10_amp30_a-6"]["events"] == []
    assert not _ev(d, "seco", "ship")


def test_r13_3_step250_is_withheld_with_a_warning(rt13):
    res, docs = rt13
    rid = "f9a__peak_speed_stage1__step250_w1_pre_p_a-15"
    d = docs[rid]
    assert res[rid]["events"] == []
    assert not _ev(d, "meco", "stage1")
    assert any("follow a step that the acceleration trend" in w for w in d["warnings"])


def test_r13_4_booster_freeze_at_staging_is_the_listed_bound(rt13):
    # listed, not detected (README "Timing under missing or repeated frames"): the booster's held
    # strips are given to no stage, so its track ends 3 s after the placed cutoff, as on the real
    # flights; the error stays inside the measured grid bound
    res, docs = rt13
    d = docs["ss14__peak_speed_booster__flat3_two_k8_jump-_a-4"]
    m = _ev(d, "meco", "booster")
    # round 14 (hot staging): a Starship booster MECO is never exact; with no ship ignition
    # identified after it, it is withheld (it was exact T+137 5902 before round 14)
    assert not m
    assert any(w["key"] == "meco" and "no ship ignition" in w["reason"] for w in d["events_withheld"])


# ---- R13-6: orbit check output when not assessed

def test_orbit_check_not_assessed_drops_after_seco_and_error_figures():
    sys.path.insert(0, os.path.join(ROOT, "crosscheck"))
    import orbit_check
    o = orbit_check.check("f9b", orbit_check.CASES["f9b"])
    assert o["assessed"] is False
    assert "speed_after_seco_kmh" not in o and "equivalent_errors" not in o
    assert "apogee_minus_published_km" not in o["hypothesis_earth_relative"]
    assert "apogee_minus_published_km" not in o["hypothesis_inertial"]
    assert o["pre_cutoff_speed_kmh"] > 0


# ---- R13-7: verify_all refuses to run concurrently

def test_verify_all_refuses_while_another_run_holds_the_lock(tmp_path):
    # a private lock file (FLIGHTREPLAY_VERIFY_LOCK), so the test never skips while a real
    # verify_all run holds the default lock
    lock_path = str(tmp_path / "verify_all.lock")
    env = dict(os.environ, FLIGHTREPLAY_VERIFY_LOCK=lock_path)
    with open(lock_path, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "verify_all.py"), "--quick"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60, env=env)
        fcntl.flock(f, fcntl.LOCK_UN)
    assert r.returncode == 2 and "refusing to run concurrently" in r.stdout


def test_seco_ignores_a_single_speed_step_by_the_step_robust_proper_g():
    # R12-2 (d11_seco_pr_off): the SECO walk must pass the step-robust proper g (pr) to the
    # sustained test. Round 12 pinned this through the pipeline on the ss15 rival1.005 repro; since
    # round 13 (R13-3) that repro's +131 km/h step at T+524 is marked offset before the SECO walk,
    # so the pipeline test no longer reaches pr. Here the real ss15 ship track gets one persistent
    # +131 km/h step at T+524 and goes through derived() and events() WITHOUT mark_frozen, so the
    # step stays read and only pr keeps SECO at the true cutoff T+491 26508 (without pr: T+525).
    d = pd.read_csv(os.path.join(ROOT, "runs", "ss15", "telemetry.csv"))
    d = d[d.vehicle == "ship"].reset_index(drop=True).rename(columns={"t": "mt"})
    m = d.mt >= 524
    d.loc[m, "speed_kmh_raw"] = d.loc[m, "speed_kmh_raw"] + 131.0
    d.loc[m, "speed_kmh"] = d.loc[m, "speed_kmh"] + 131.0
    assert (d.loc[m, "speed_status"] == "read").all()   # the step and everything after it are read
    ev = physics.events({"ship": physics.derived(d)}, "starship")
    sc = [(e["t"], e["value"]) for e in ev if e["key"] == "seco"]
    assert sc == [(491, 26508.0)]

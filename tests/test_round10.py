"""Round 10 tests (director-written, Grok Bot): the end rule and the detectors use only derived
values whose smoothing windows are covered by genuine read samples (N1), the frozen warning
wording (O1), extremes never on frozen samples (O3), an apogee cut off by the end of data is
listed (O4). Repros: tests/fixtures/rt10_repros (nine given by the red team, one synthetic)."""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from flightreplay import gate, physics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _track(mt, v, h, pg, vs=None):
    n = len(mt)
    return pd.DataFrame({"mt": np.asarray(mt, float), "speed_kmh": np.asarray(v, float),
                         "alt_km": np.asarray(h, float),
                         "speed_status": vs if vs is not None else ["read"] * n,
                         "alt_status": ["read"] * n, "proper_g": np.asarray(pg, float),
                         "source_slot": ["L"] * n})


def test_support_half_windows_follow_the_smoothing_windows():
    assert physics.SUPPORT_V_S == physics.SG_WIN // 2 == 3
    assert physics.SUPPORT_H_S == physics.ALT_RATE_WIN // 2 + physics.GAMMA_SMOOTH_S // 2 == 14


def test_a_short_still_run_that_ends_the_data_is_not_genuine():
    mt = np.arange(0, 60, dtype=float)
    v = 5000.0 + 100 * mt
    v[-3:] = v[-4]                                   # three copied strips (2 s still run + first)
    d = _track(mt, v, 100 + 0 * mt, np.full(60, 3.6))
    tail = physics.trailing_still(d)
    assert tail[-4:].all() and not tail[:-4].any()
    v2 = 5000.0 + 100 * mt                           # changing to the end: no tail
    assert not physics.trailing_still(_track(mt, v2, 100 + 0 * mt, np.full(60, 3.6))).any()
    v3 = v2.copy()
    v3[-2] = v3[-1] - 3                              # 3 km/h apart: not still
    assert not physics.trailing_still(_track(mt, v3, 100 + 0 * mt, np.full(60, 3.6))).any()


def test_supported_needs_full_windows_of_genuine_samples():
    mt = np.arange(0, 100, dtype=float)
    d = _track(mt, 5000.0 + 10 * mt, 100 + 0.1 * mt, np.ones(100))
    ok = physics.supported(d)
    # windows must reach within 1 s of both ends (one missing strip at the edge is allowed)
    assert not ok[:13].any() and ok[13:87].all() and not ok[87:].any()
    sv = physics.supported(d, alt=False)
    assert not sv[:2].any() and sv[2:98].all() and not sv[98:].any()
    vs = ["read"] * 100
    for i in (50, 51, 52):
        vs[i] = "missing"                            # a 4 s step at T+49..53
    ok = physics.supported(_track(mt, 5000.0 + 10 * mt, 100 + 0.1 * mt, np.ones(100), vs), alt=False)
    assert not ok[48:55].any() and ok[47] and ok[55]
    vs[51] = "read"                                  # steps of 2 s are continuous
    ok = physics.supported(_track(mt, 5000.0 + 10 * mt, 100 + 0.1 * mt, np.ones(100), vs), alt=False)
    assert ok[46:57].sum() == 9 and not ok[50] and not ok[52]


def test_the_end_rule_uses_the_last_supported_sample():
    mt = np.arange(0, 100, dtype=float)
    pg = np.full(100, 3.6)
    pg[-12:] = -1.0                                  # one-sided edge fits at the end
    d = _track(mt, 5000.0 + 10 * mt, 100 + 0.1 * mt, pg)
    t, g = gate._last_supported(d)
    assert t == 86.0 and g == 3.6
    assert gate._last_proper_g(d) == 3.6
    r = gate._end_reason("apogee", d, 200.0, d["speed_kmh"].to_numpy(), d["alt_km"].to_numpy())
    assert r.startswith("stage still under thrust at the last sample whose smoothing windows are covered "
                        "by genuine read data (T+86, 3.60 g)")



def test_extremes_are_never_placed_on_frozen_samples():
    mt = np.arange(0, 60, dtype=float)
    v = np.r_[5000.0 + 10 * mt[:50], [6000.0] * 10]
    vs = ["read"] * 50 + ["frozen"] * 10
    d = physics.derived(_track(mt, v, 100 + 0.1 * mt, np.ones(60), vs))
    ev = physics.events({"stage2": d}, "falcon")
    pk = [e for e in ev if e["key"] == "peak_speed"]
    assert pk and pk[0]["t"] == 49


@pytest.fixture(scope="module")
def rt10(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt10")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt10", "--out", str(out), "--jobs", "4"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    docs = {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}
    return res, docs


@pytest.mark.parametrize("k", [2, 3, 4])
def test_n1_short_frozen_tail_keeps_the_stage2_apogee_a_bound(rt10, k):
    res, docs = rt10
    rid = "old23__tailfreeze_k%d" % k
    assert res[rid]["events"] == []                 # no wrong or invented exact event
    ap = [e for e in docs[rid]["events"] if e["key"] == "apogee" and e["vehicle"] == "stage2"]
    assert ap and ap[0]["bound"] == "lower" and ap[0]["value"] == 161.0
    w = [x for x in docs[rid]["events_withheld"] if x["key"] == "apogee" and x.get("vehicle") == "stage2"]
    assert w and "under thrust" in w[0]["reason"]


def test_o4_an_apogee_cut_off_by_the_end_of_data_is_listed(rt10):
    res, docs = rt10
    d = docs["old23__trunc_t266"]
    assert res["old23__trunc_t266"]["clean"]
    ap = [e for e in d["events"] if e["key"] == "apogee" and e["vehicle"] == "stage2"]
    assert ap and ap[0]["bound"] == "lower"
    assert any(w["key"] == "apogee" and w.get("vehicle") == "stage2" for w in d["events_withheld"])


def test_o1_o3_real_runs_word_the_frozen_warning_and_name_read_samples():
    d = json.load(open(os.path.join(ROOT, "runs", "ng25", "telemetry.json")))
    assert any("cannot be told apart from a frozen or flickering overlay" in w for w in d["warnings"])
    assert not any("not a measurement" in w for w in d["warnings"])
    pk = [w for w in d["events_withheld"] if w["key"] == "peak_speed" and w.get("vehicle") == "stage2"]
    assert pk and "T+521" not in pk[0]["reason"] and pk[0]["t"] == 516   # round 12: T+517 to 525 are frozen, the last read sample is T+516 (26795); round 11 518


# ---- round 10 (5:07 PM brief): edge-local support for the detectors. A walker's decision is
# withheld only when one of its deciding samples (the event sample and the confirming ones) has
# a speed smoothing window that is not covered by genuine read data.

def _seco_arrays():
    mt = np.arange(300.0, 341.0)
    pg = np.where(mt <= 330, 3.0, 0.1)
    return mt, pg


def test_deciding_samples_of_each_walker():
    mt, pg = _seco_arrays()
    assert physics._deciding(physics.walk_seco, pg, 30) == [30, 31]
    pm = np.where(np.arange(41) <= 20, 2.0, 0.3)
    assert physics._deciding(physics.walk_meco, pm, 20) == [20, 21]
    pr = np.where(np.arange(41) >= 10, 1.0, 0.3)
    assert physics._deciding(physics.walk_recovery, pr, 10) == list(range(10, 10 + physics.SUSTAIN_S))
    # SECO confirms below SECO_LO (0.25), MECO below MECO_LO (0.6)
    p = np.array([3.0, 0.5, 0.1])
    assert physics._deciding(physics.walk_seco, p, 0) == [0, 2]
    assert physics._deciding(physics.walk_meco, p, 0) == [0, 1]


def test_supported_deciding_samples_change_nothing():
    mt, pg = _seco_arrays()
    ok = np.ones(len(mt), bool)
    w = physics.on_usable(physics.walk_seco, mt, pg, ok, sup=ok.copy())
    assert w["i"] == 30
    sup = ok.copy()
    sup[:29] = False          # unsupported samples that do not decide the event are irrelevant
    sup[32:] = False
    assert physics.on_usable(physics.walk_seco, mt, pg, ok, sup=sup)["i"] == 30


@pytest.mark.parametrize("k", [30, 31])
def test_an_unsupported_deciding_sample_withholds_the_event(k):
    mt, pg = _seco_arrays()
    ok = np.ones(len(mt), bool)
    sup = ok.copy()
    sup[k] = False
    w = physics.on_usable(physics.walk_seco, mt, pg, ok, sup=sup)
    assert w["i"] is None
    assert "T+%d " % mt[k] in w["reason"] and "one-sided fit" in w["reason"]


def test_an_unsupported_recovery_confirmation_withholds_it():
    mt = np.arange(100.0, 141.0)
    pg = np.where(mt >= 110, 1.0, 0.3)
    ok = np.ones(len(mt), bool)
    assert physics.on_usable(physics.walk_recovery, mt, pg, ok, 100.0, False, sup=ok.copy())["i"] == 10
    sup = ok.copy()
    sup[10 + physics.SUSTAIN_S - 1] = False
    assert physics.on_usable(physics.walk_recovery, mt, pg, ok, 100.0, False, sup=sup)["i"] is None


def test_an_unsupported_meco_confirmation_withholds_it():
    mt = np.arange(90.0, 131.0)
    pg = np.where(mt <= 110, 2.0, 0.3)
    ok = np.ones(len(mt), bool)
    assert physics.on_usable(physics.walk_meco, mt, pg, ok, 400, sup=ok.copy())["i"] == 20
    sup = ok.copy()
    sup[21] = False
    w = physics.on_usable(physics.walk_meco, mt, pg, ok, 400, sup=sup)
    assert w["i"] is None and "T+111" in w["reason"]


def test_a_seco_confirmed_only_by_a_still_run_ending_the_data_is_withheld():
    # f9b pattern: the cutoff's confirming sample lies inside the 4 nearly equal speeds that
    # end the data (cannot be told from copied strips), so SECO is withheld with the reason
    t = np.arange(400.0, 431.0)
    v = 20000.0 + np.where(t <= 425, 130.0 * (t - 400), 130.0 * 25 + np.minimum(t - 425, 2) * 3)
    d = pd.DataFrame({"mt": t, "speed_kmh": v, "speed_status": "read",
                      "alt_km": 138.0, "alt_status": "read",
                      "proper_g": np.where(t <= 425, 3.7, 0.05)})
    sup = physics.supported(d, alt=False)
    assert not sup[t >= 425].any() and sup[(t >= 403) & (t <= 422)].all()
    w = physics.on_usable(physics.walk_seco, t, d["proper_g"].to_numpy(float),
                          np.ones(len(t), bool), sup=sup)
    assert w["i"] is None and "T+425" in w["reason"]


def test_detectors_use_the_speed_window_only():
    src = open(physics.__file__).read()
    assert src.count("sup=_detector_support(d)") == 4
    assert "    return supported(d, alt=False)\n" in src
    assert physics._detector_support(pd.DataFrame({"mt": [0.0], "proper_g": [1.0]})) is None


# ---- red team survivors (5:15 PM): _resumes altitude tolerance, SLOPE_WIN_S, derived()
# blanking a frozen altitude

@pytest.mark.parametrize("jump,ok", [(0.15, True), (0.19, True), (0.25, False)])
def test_resumes_allows_two_altitude_display_steps(jump, ok):
    tv = np.array([0.0, 1.0, 2.0])
    vv = np.array([1000.0, 1000.0, 1001.0])
    h = np.array([100.0, 100.0, 100.0 + jump])
    assert physics._resumes(tv, vv, 1, tv, h, np.ones(3, bool)) is ok


def test_altitude_still_rate_uses_six_seconds_before_the_run():
    # altitude readings 6 and 5 s before a flat run only: the 6 s slope window sees the climb
    # (2 km in 6 s, far above a coast), a shorter window would see no rate at all
    assert physics.SLOPE_WIN_S == 6.0
    mt = np.array([-6.0, -5.0] + list(np.arange(0.0, 11.0)))
    h = np.array([50.3, 50.7] + [52.3] * 11)
    v = np.full(len(mt), np.nan)
    vf, hf = physics.still_mask(mt, v, h, np.zeros(len(mt), bool), np.ones(len(mt), bool))
    assert not vf.any()
    assert hf[3:].all() and not hf[:3].any()


def test_derived_blanks_a_frozen_altitude():
    t = np.arange(100.0, 141.0)
    base = pd.DataFrame({"mt": t, "speed_kmh": 5000.0 + 30.0 * (t - 100), "speed_status": "read",
                         "alt_km": 40.0 + 0.5 * (t - 100), "alt_status": "read"})
    fz = base.copy()
    fz.loc[20, "alt_km"] = 500.0
    fz.loc[20, "alt_status"] = "frozen"
    gone = base.copy()
    gone.loc[20, "alt_km"] = np.nan
    a, b = physics.derived(fz), physics.derived(gone)
    assert np.isnan(a.loc[20, "q_kpa"])
    for c in ("gamma_deg", "proper_g", "q_kpa"):
        assert np.allclose(a[c].to_numpy(float), b[c].to_numpy(float), equal_nan=True)


# ---- V1 (red team, 5:15 PM): verify_all --check rewrote broken_readers.json because the script
# imported the flightreplay installed in the environment (an editable install of another checkout)
# instead of the checkout being verified. Each in-process importer now puts its own root first.

ROOT10 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("rel,cut", [("validation/broken_readers.py", "\nSEED = "),
                                     ("validation/mutation_suite.py", None),
                                     ("scripts/anomaly_loo.py", None)])
def test_scripts_import_this_checkouts_flightreplay(tmp_path, rel, cut):
    import subprocess
    decoy = tmp_path / "flightreplay"
    decoy.mkdir()
    (decoy / "__init__.py").write_text("raise ImportError('decoy flightreplay imported')\n")
    path = os.path.join(ROOT10, rel)
    code = ("import sys, os\n"
            "path = %r\n"
            "src = open(path).read()\n"
            "cut = %r\n"
            "src = src[:src.index(cut)] if cut else src.split('\\nif __name__')[0]\n"
            "g = {'__file__': path, '__name__': 'probe'}\n"
            "exec(compile(src, path, 'exec'), g)\n"
            "import flightreplay\n"
            "print(os.path.realpath(flightreplay.__file__))\n" % (path, cut))
    env = dict(os.environ, PYTHONPATH=str(tmp_path))
    p = subprocess.run([sys.executable, "-c", code], cwd=str(tmp_path), env=env,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-500:]
    assert p.stdout.strip().startswith(os.path.realpath(os.path.join(ROOT10, "flightreplay")))


def test_verify_all_steps_put_the_checkout_first_on_pythonpath():
    src = open(os.path.join(ROOT10, "scripts", "verify_all.py")).read()
    assert "PYTHONPATH=os.pathsep.join([ROOT]" in src and "env=env" in src


def test_covered_rejects_a_step_longer_than_the_gap_limit():
    # mutant n05 (round 10 run 1) survived: a 4 s step inside the window must fail coverage even
    # when samples reach both ends of the window
    tg = np.array([0.0, 1.0, 2.0, 6.0, 7.0, 8.0])
    assert physics._covered(tg, 4.0, 3) is False
    assert physics._covered(np.arange(0.0, 9.0), 4.0, 3) is True
    assert physics._covered(np.array([0.0, 2.0, 4.0, 6.0, 8.0]), 4.0, 3) is True


# ---- round 10 final report (6:03 PM): N3 catch-up rule C, N4 far near-equal maximum, O4 general

def _n3(seq_run, tail_rates=(18.0, 17.0, 19.0, 18.0), resume=170.0):
    """Powered speeds (+35 km/h per s), a slow run, a catch-up step, then the normal rate."""
    v = [5000.0 + 35.0 * k for k in range(10)]
    v += [v[-1] + x for x in seq_run]
    v.append(v[-1] + resume)
    for r in tail_rates:
        v.append(v[-1] + r)
    mt = np.arange(len(v), dtype=float)
    return mt, np.array(v)


@pytest.mark.parametrize("run", [[0, 3, 0, 3, 0, 3, 0, 3, 0, 3, 0, 3],      # flicker +-3 (alt3)
                                 [2.0 * k for k in range(12)]])              # creep +2 per s
def test_n3_flicker_or_creep_ending_in_a_catch_up_is_frozen(run):
    mt, v = _n3(run)
    vf, hf = physics.still_mask(mt, v, np.full(len(mt), np.nan), np.ones(len(mt), bool),
                                np.zeros(len(mt), bool))
    # round 12 (exact window search): the merged flat window starts at index 6, since the last
    # +35 km/h per s samples fit the 0.25 g slope tolerance together with the run, so the frozen
    # span widens 3 samples back into the powered data (fail closed; was index 10)
    assert vf[7:22].all() and not vf[:7].any() and not vf[22:].any()


def test_n3_a_genuine_change_of_rate_is_not_a_catch_up():
    # f9a stage 1 near T+405 (raw): 5326 5332 5336 5339 5340 5339 5335 5329 5320 5307 5289 5268 5240
    # round 11: with the next raw samples (5209 ... 4744 to T+420) the run is followed by data
    # that continue physically; cut at 5240 the data end right after a flat run (unresolved)
    v = np.array([5326, 5332, 5336, 5339, 5340, 5339, 5335, 5329, 5320, 5307, 5289, 5268, 5240,
                  5209, 5168, 5120, 5064, 4999, 4925, 4840, 4744], float)
    mt = np.arange(len(v), dtype=float)
    vf, _ = physics.still_mask(mt, v, np.full(len(v), np.nan), np.ones(len(v), bool), np.zeros(len(v), bool))
    assert not vf.any()


def test_n4_a_near_equal_maximum_far_away_makes_the_peak_a_bound():
    times = np.array([148, 149, 150, 151, 152, 360, 361, 362, 371, 372], float)
    vals = np.array([7980, 7996, 7983, 7900, 7700, 7806, 7900, 7930, 7959, 7941], float)
    r = gate._rival_reason(times, vals, 7996.0, 149.0)
    assert r is not None and "7959" in r and "T+371" in r
    assert gate.RIVAL_REL == 0.02
    # within 2 percent only inside the contiguous window: exact
    assert gate._rival_reason(times[:5], vals[:5], 7996.0, 149.0) is None
    # a value just more than 2 percent below the maximum does not count
    v2 = vals.copy(); v2[5:] = 7996.0 * 0.979
    assert gate._rival_reason(times, v2, 7996.0, 149.0) is None


def test_o4_unlisted_extremes_are_listed():
    from flightreplay import pipeline
    d = pd.DataFrame({"mt": [0.0, 1.0], "speed_kmh": [10.0, 20.0], "speed_status": "read",
                      "alt_km": [1.0, 2.0], "alt_status": "read"})
    out = pipeline.unlisted_extremes([], [], {"stage1": d})
    assert {(o["key"], o["vehicle"]) for o in out} == {("peak_speed", "stage1"), ("apogee", "stage1")}
    assert all(o["t"] is None and "no " in o["reason"] for o in out)
    have = [{"key": "apogee", "vehicle": "stage1"}]
    assert [o["key"] for o in pipeline.unlisted_extremes(have, [], {"stage1": d})] == ["peak_speed"]
    d2 = d.assign(alt_status="missing")
    assert [o["key"] for o in pipeline.unlisted_extremes([], [], {"stage1": d2})] == ["peak_speed"]


def _ev10(doc, key, veh):
    return [e for e in doc["events"] if e["key"] == key and e.get("vehicle") == veh]


@pytest.mark.parametrize("rid", ["ss13__peak_speed_booster__jit_alt3_k12_a-2",
                                 "ss14__peak_speed_booster__jit_creep2_k12_a-4",
                                 "ss14__meco_booster__jit_alt3_k12_a0"])
def test_n3_jitter_and_creep_withhold_booster_meco_and_hot_staging(rt10, rid):
    res, docs = rt10
    d = docs[rid]
    assert res[rid]["events"] == []                 # no wrong exact event
    assert not _ev10(d, "meco", "booster") and not _ev10(d, "stage_sep", "ship")
    wh = {w["key"] for w in d["events_withheld"]}
    assert {"meco", "stage_sep"} <= wh
    assert any("implausibly still" in w for w in d["warnings"])


def test_n4_drift_far_peak_is_a_bound(rt10):
    res, docs = rt10
    d = docs["old23__meco_stage1__drift-1.5_T20_L1"]
    pk = _ev10(d, "peak_speed", "stage1")
    assert pk and pk[0]["bound"] == "lower"
    w = [x for x in d["events_withheld"] if x["key"] == "peak_speed" and x.get("vehicle") == "stage1"]
    # round 12: old23 stage 1 T+392 to 415 is now frozen (exact window search, accepted cost), so
    # the bound reason is the 25 s gap without read speed (T+391..416); before: the far rival
    # round 13 (R13-3): the drift snap-back at T+154 is a step the acceleration trend cannot
    # explain, so stage 1 speeds T+154..504 are offset; the bound reason is now that the read
    # data ends 4 s after the event (peak 7876 at T+149, lower bound)
    assert w and ("within 2 percent of the maximum" in w[0]["reason"]
                  or "data ends 4 s after the event" in w[0]["reason"])


def test_n4_listed_drift_limits_are_measured(rt10):
    # listed (README slow drift): ss14 hot staging +8 s, flagged by the anomaly check
    d = rt10[1]["ss14__stage_sep_ship__drift1.5_T40_R1"]
    # round 11: the ramp ends in a 75 km/h snap-back (6288 at T+154, 6213 at T+155), a jump
    # after a flat run, so MECO and hot staging are withheld (were T+142 and T+157 exact)
    # round 12: the snap-back is no longer withheld; values are back to the listed round 10 drift
    # limit (hot staging +8 s: T+157 6247 against 149 6118 clean; MECO T+142 6149 against 141 6039,
    # +1.8 percent at 1.5 percent drift). FLAGGED in BUILD_LOG round 12 for the project lead.
    hs = _ev10(d, "stage_sep", "ship")
    mc = _ev10(d, "meco", "booster")
    # round 13 (R13-3): the 75 km/h snap-back at T+155 is a step the acceleration trend cannot
    # explain, so ship speeds T+155..196 are offset and hot staging is withheld (was 157 6247)
    assert hs == []
    assert any(w["key"] == "stage_sep" and w.get("vehicle") == "ship" for w in d["events_withheld"])
    assert any("follow a step that the acceleration trend" in w for w in d["warnings"])
    assert mc and (mc[0]["t"], mc[0]["value"]) == (142, 6149.0)
    # round 13 (R13-3): old23 MECO (was T+148 7869, -1.5 percent) is withheld, the read data
    # ends at the offset step T+154
    o23 = rt10[1]["old23__meco_stage1__drift-1.5_T20_L1"]
    assert _ev10(o23, "meco", "stage1") == []
    assert any(w["key"] == "meco" and w.get("vehicle") == "stage1" for w in o23["events_withheld"])


def test_n2_plateau_freeze_is_a_listed_limit(rt10):
    # listed (README apogee time on a flat plateau): time 261 -> 267, value unchanged
    ap = _ev10(rt10[1]["f9b__apogee_stage1__freeze_k11_a-7"], "apogee", "stage1")[0]
    assert (ap["t"], ap["value"], ap.get("bound")) == (267, 114.0, None)


def test_n4_rival_window_stops_where_the_level_falls():
    # contiguous samples (no gap): the window around the maximum ends where values fall below
    # 98 percent; a later near-equal value is a rival (mutant g03)
    times = np.arange(0.0, 31.0)
    vals = np.full(31, 900.0)
    vals[5], vals[25] = 1000.0, 990.0
    assert gate._rival_reason(times, vals, 1000.0, 5.0) is not None


def test_o4_pipeline_lists_unlisted_extremes_after_the_gate():
    from flightreplay import pipeline
    src = open(pipeline.__file__).read()
    gate_at = src.index("ev, ev_withheld = gate(ev, vehicles, fam")
    call_at = src.index("ev_withheld += unlisted_extremes(ev, ev_withheld, vehicles)")
    assert call_at > gate_at

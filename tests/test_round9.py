"""Round 9 tests (director-written, Grok Bot, from the rule and the red team's round 9 report):
implausible stillness (F1, F2, F5), proper_g coverage of transitions (F2 freezeH), the dual-window
pair swap at separation (F4) and the documented drift limit (F3). The repro cases are
tests/fixtures/rt9_repros (six given by the red team, eight synthetic from validation/build_rt9.py)."""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from flightreplay import gate, physics, vehicles

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = lambda a, b: np.arange(a, b + 1, dtype=float)  # noqa: E731



@pytest.fixture(autouse=True)
def _round14_physical_rules_off(monkeypatch):
    """Round 14: these fixtures use constant or slow synthetic speeds to isolate the rule under
    test; the round 14 physical rules (rule 9 thrust floor, principles A and B, the hot staging
    bound) rightly reject such profiles and are tested on their own in test_round14*.py."""
    from flightreplay import gate as _g
    for name in ("_thrust_floor_reason", "_post_rise_reason", "_stall_reason", "_hot_staging"):
        monkeypatch.setattr(_g, name, lambda *a, **k: None)

def _mask(mt, v, h, vread=None, hread=None):
    mt = np.asarray(mt, float)
    n = len(mt)
    vread = np.ones(n, bool) if vread is None else np.asarray(vread, bool)
    hread = np.isfinite(np.asarray(h, float)) if hread is None else np.asarray(hread, bool)
    return physics.still_mask(mt, np.asarray(v, float), np.asarray(h, float), vread, hread)


# ---------------------------------------------------------------- constants (F1 root cause)

def test_the_still_window_is_not_longer_than_any_quiet_window_a_detector_uses():
    # F1: the round 8 threshold (10 s) was longer than the SECO quiet window (5 s), so a 6-9 s
    # frozen tail could confirm an invented SECO
    assert physics.STILL_S <= gate.W_AFTER_SECO <= gate.W
    assert physics.STILL_S == 5 and physics.STILL_GAP_S == gate.GAP_S == 2
    assert physics.STILL_V_KMH == 2.0 and physics.RESUME_V_KMH == 6.0
    assert physics.GROUND_ALT_KM == 0.1


# ---------------------------------------------------------------- A: speed-still runs

def _powered_then(tail_v, tail_h, n_tail=10, after=None):
    """60 s of powered climb (20 km/h per s, 0.5 km per s) then a tail; optional data after."""
    mt = list(R(0, 59))
    v = [5000.0 + 20 * t for t in mt]
    h = [50.0 + 0.5 * t for t in mt]
    for i in range(n_tail):
        mt.append(60.0 + i)
        v.append(tail_v(i))
        h.append(tail_h(i))
    if after:
        for i, (va, ha) in enumerate(after):
            mt.append(60.0 + n_tail + i)
            v.append(va)
            h.append(ha)
    return np.array(mt), np.array(v), np.array(h)


def test_a_frozen_tail_of_five_seconds_is_frozen_except_its_first_sample():
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=6)   # T+60..65: 5 s
    vf, hf = _mask(mt, v, h)
    # round 12 (exact window search): the flat window starts at T+56 (the last +20 km/h per s
    # samples fit the 0.25 g slope tolerance with the frozen tail), so speed T+57 to 60 is frozen
    # too (fail closed); the altitude rule is unchanged
    assert not vf[:57].any() and vf[57:].all()
    assert not hf[:61].any() and hf[61:].all()
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=5)   # 4 s: not a still run
    vf, hf = _mask(mt, v, h)
    # round 12: but T+57 to 64 (the last ramp samples and the 4 s tail) form a 7 s flat window
    # that ends the data, so speed T+58 to 64 is frozen by rule C (fail closed; the altitude is not)
    assert not vf[:58].any() and vf[58:].all() and not hf.any()


def test_a_flicker_of_one_kmh_is_still_and_two_steps_of_one_are_not():
    mt, v, h = _powered_then(lambda i: 6200.0 + (1 if i % 2 else -1), lambda i: 80.0, n_tail=20)
    vf, hf = _mask(mt, v, h)
    assert vf[61:].all() and hf[61:].all()
    mt, v, h = _powered_then(lambda i: 6200.0 + (1 if i % 2 else -2), lambda i: 80.0, n_tail=20)
    vf, _ = _mask(mt, v, h)                     # range 3 km/h: above STILL_V_KMH
    # round 11 (R11-1b): no longer a still run, but a flat run (slope 0) that ends the data with
    # an unchanged altitude, so it is unresolved and frozen by rule C (it was genuine in round 9)
    assert vf[61:].all()


def test_a_still_run_that_resumes_with_a_jump_is_frozen_and_one_that_continues_is_a_coast():
    # resumes with the change it hid (a powered stage gained 200 km/h in 10 s)
    after = [(6400.0 + 20 * i, 85.0 + 0.5 * i) for i in range(10)]
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10, after=after)
    vf, hf = _mask(mt, v, h)
    assert vf[61:70].all() and hf[61:70].all() and not vf[70:].any()
    # continues within RESUME_V_KMH and two altitude steps: a genuine coast (apogee)
    after = [(6203.0 + i, 80.0 - 0.1 * i) for i in range(10)]
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10, after=after)
    h[:60] = 80.0 - 0.02 * (59 - mt[:60])      # arriving at the top of the arc (rule B quiet)
    vf, hf = _mask(mt, v, h)
    assert not vf.any() and not hf.any()
    # a step of 7 km/h out of the run (> RESUME_V_KMH) is a jump
    after = [(6207.0 + i, 80.0) for i in range(10)]
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10, after=after)
    assert _mask(mt, v, h)[0][61:70].all()
    # the next read speed more than STILL_GAP_S later does not continue the run
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10,
                             after=[(6201.0, 80.0)] * 5)
    mt[70:] += 2.0                               # 3 s step
    assert _mask(mt, v, h)[0][61:70].all()
    # an altitude that jumps by more than two display steps on resumption
    # (the speed leaves the run within RESUME_V_KMH, so only the altitude can show the jump)
    after = [(6205.0, 83.0)] + [(6206.0 + i, 83.0 - 0.1 * i) for i in range(9)]
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10, after=after)
    h[:60] = 80.0 - 0.02 * (59 - mt[:60])
    assert _mask(mt, v, h)[0][61:70].all()
    after = [(6205.0, 81.0)] + [(6206.0 + i, 81.0 - 0.1 * i) for i in range(9)]
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10, after=after)
    h[:60] = 80.0 - 0.02 * (59 - mt[:60])
    assert not _mask(mt, v, h)[0].any()          # one step: a continuing coast


def test_a_frozen_speed_with_a_live_altitude_is_frozen_speed_only():
    # freezeV: the altitude keeps climbing 0.5 km/s, far more than a coast at this speed allows
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0 + 0.5 * i, n_tail=15)
    vf, hf = _mask(mt, v, h)
    assert vf[61:].all() and not hf.any()
    # the altitude alone proves it, even when the speed continues smoothly after the run
    # (integer altitudes, so the step out of the run is within two display steps)
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0 + i // 2, n_tail=15,
                             after=[(6203.0 + i, 88.0 + i // 2) for i in range(5)])
    h[:60] = np.floor(h[:60])
    assert physics._resumes(mt[60:], v[60:], 14, mt, h, np.ones(len(mt), bool))
    vf, hf = _mask(mt, v, h)
    # round 11: the 5 samples after the run (+1 km/h per s while climbing 0.5 km/s, then the data
    # end) are a flat run that ends the data and does not fit a coast (a climbing coast loses
    # speed), so they are frozen too; the altitude stays live
    assert vf[61:75].all() and vf[75:].all() and not hf.any()
    # a slow coast whose altitude change fits v * dv / g: genuine by rules A and B; round 11:
    # it is a flat run followed by only 2 samples before the data end, with a one-step altitude
    # change (two are needed to confirm a coast), so it is unresolved and its speed is frozen
    after = [(7003.0, 80.1), (7004.0, 80.1)]
    mt, v, h = _powered_then(lambda i: 7000.0 + (i % 2), lambda i: 80.0 + (0.1 if i > 5 else 0.0),
                             n_tail=15, after=after)
    h[:60] = 80.0 - 0.01 * (59 - mt[:60])
    vf, hf = _mask(mt, v, h)
    assert vf[61:].all() and not hf.any()
    # the same run at the end of the data: a consistent altitude step does not prove the speed
    # live, so the speed is frozen; the altitude, which changed, is not
    vf, hf = _mask(mt[:-2], v[:-2], h[:-2])
    assert vf[61:].all() and not hf.any()


def test_a_stage_at_rest_on_the_ground_is_exempt_but_not_in_the_air():
    mt = R(0, 30)
    vf, hf = _mask(mt, np.zeros(31), np.full(31, 0.1))      # landed booster reads 0.1 km
    assert not vf.any() and not hf.any()
    vf, hf = _mask(mt, np.zeros(31), np.full(31, 2.0))      # speed 0 at 2 km: not physical
    assert vf[1:].all() and hf[1:].all()


def test_a_gap_of_more_than_two_seconds_splits_a_run():
    # two flat pieces of 2 s each, 4 s apart, then the data end: no piece lasts 5 s
    mt = np.r_[R(0, 59), [60.0, 61.0, 62.0, 66.0, 67.0, 68.0]]
    v = np.r_[5000.0 + 20 * R(0, 59), [6200.0] * 6]
    h = np.r_[80.0 - 0.02 * (59 - R(0, 59)), [80.0] * 6]
    vf, hf = _mask(mt, v, h)
    assert not vf.any() and not hf.any()
    mt[63:] -= 2.0                               # 2 s steps: one run of 6 s
    vf, _ = _mask(mt, v, h)
    assert vf[61:].all()


def test_only_read_samples_are_considered():
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=10)
    vread = np.ones(len(mt), bool)
    vread[61:] = False
    vf, _ = _mask(mt, v, h, vread=vread)
    assert not vf.any()


# ---------------------------------------------------------------- B: altitude-still runs

def test_an_altitude_that_stops_while_the_stage_climbs_fast_is_frozen():
    mt = R(0, 40)
    h = np.where(mt <= 20, 100.0 + 0.8 * mt, 116.0)          # 0.8 km/s, then flat 20 s
    v = 2000.0 + 10 * mt                                     # speed live
    vf, hf = _mask(mt, v, h)
    assert hf[21:].all() and not hf[:21].any() and not vf.any()
    h = np.where(mt <= 20, 100.0 + 0.1 * mt, 102.0)          # 0.1 km/s: an apogee can do this
    vf, hf = _mask(mt, v, np.round(h))
    assert not hf.any()


def test_an_altitude_that_comes_down_to_the_ground_and_stays_is_not_frozen():
    # a stage that lands (or hits the water) stops at ground altitude whatever its rate before
    mt = R(0, 40)
    h = np.where(mt <= 20, np.maximum(8.0 - 0.4 * mt, 0.0), 0.0)
    v = np.where(mt <= 20, np.maximum(1440.0 - 72.0 * mt, 0.0), 0.0)
    vf, hf = _mask(mt, v, h)
    assert not hf.any() and not vf.any()


# ---------------------------------------------------------------- glue: status, derived, usable (F5)

def _track(mt, v, h):
    n = len(mt)
    return pd.DataFrame({"mt": mt, "speed_kmh": v, "alt_km": h, "speed_status": ["read"] * n,
                         "alt_status": ["read"] * n, "g_overlay": np.nan, "source_slot": ["L"] * n})


def test_frozen_samples_keep_their_value_but_nothing_is_derived_from_them():
    mt, v, h = _powered_then(lambda i: 6200.0, lambda i: 80.0, n_tail=30)
    d = physics.derived(physics.mark_frozen(_track(mt, v, h)))
    fz = np.arange(len(mt)) >= 61
    # round 12 (exact window search): with a 30 s flat tail the flat window starts at T+52 (the
    # last +20 km/h per s samples fit the 0.25 g slope tolerance), so speed T+53 to 60 is frozen
    # too (fail closed); the altitude from T+61 as before
    fv = np.arange(len(mt)) >= 53
    assert (d["speed_status"][fv] == "frozen").all() and (d["alt_status"][fz] == "frozen").all()
    assert (d["speed_status"][~fv] == "read").all()
    assert (d["speed_kmh"][fz] == 6200.0).all()                     # value kept for the CSV
    for c in ("accel_g", "proper_g", "q_kpa", "gamma_deg"):
        assert not np.isfinite(d[c][fz]).any(), c
    assert not np.isfinite(d["downrange_km"][fz]).any()             # F5: no downrange over a frozen tail
    assert not physics.usable(d)[fz].any()
    assert physics.frozen_of(d)[fv].all() and not physics.frozen_of(d)[~fv].any()
    t, _ = gate.read_series(d, "speed_kmh")
    assert t.max() == 52.0


def test_max_q_does_not_use_frozen_samples():
    # a frozen speed at low altitude would otherwise give a large q
    mt = R(0, 120)
    v = np.where(mt <= 70, 30.0 * mt, 2100.0)
    h = np.where(mt <= 70, 0.2 * mt, 14.0)
    d = physics.derived(physics.mark_frozen(_track(mt, v, h)))
    assert (d["speed_status"][mt > 70] == "frozen").all()
    assert not np.isfinite(d["q_kpa"][mt > 70]).any()


# ---------------------------------------------------------------- gate: proper_g coverage (F2 freezeH)

def _gtrack(ts, pg):
    n = len(ts)
    return pd.DataFrame({"mt": ts, "speed_kmh": 1000.0 + ts, "alt_km": 0.01 * ts,
                         "speed_status": ["read"] * n, "alt_status": ["read"] * n,
                         "proper_g": pg, "source_slot": ["L"] * n})


def test_a_transition_needs_proper_g_around_it_not_only_read_speed():
    ts = R(0, 300)
    pg = np.where((ts > 195) & (ts < 210), np.nan, 1.0)     # altitude dropped T+196..209
    ev = {"key": "boostback_end", "t": 191, "value": 1836.0, "vehicle": "stage1", "label": "b", "method": "m"}
    pre = [dict(ev, key="meco", t=137), dict(ev, key="boostback_start", t=157)]
    kept, wh = gate.gate(pre + [ev], {"stage1": _gtrack(ts, pg)}, "falcon")
    w = {x["key"]: x for x in wh}
    assert "boostback_start" not in w
    assert "boostback_end" in w and "proper g (speed and altitude)" in w["boostback_end"]["reason"]
    kept, wh = gate.gate(pre + [ev], {"stage1": _gtrack(ts, np.ones(301))}, "falcon")
    assert any(k["key"] == "boostback_end" for k in kept)


def test_the_falcon_overlay_switch_does_not_need_proper_g():
    ts = R(0, 300)
    tracks = {"stage1": _gtrack(ts, np.ones(301)), "stage2": _gtrack(ts, np.full(301, np.nan))}
    evs = [{"key": "meco", "t": 150, "value": 1.0, "vehicle": "stage1", "label": "m", "method": "m"},
           {"key": "stage_sep", "t": 160, "value": 1.0, "vehicle": "stage2", "label": "s", "method": "m"}]
    kept, _ = gate.gate(evs, tracks, "falcon")
    assert any(k["key"] == "stage_sep" for k in kept)
    kept, _ = gate.gate(evs, tracks, "starship")
    assert not any(k["key"] == "stage_sep" for k in kept)


# ---------------------------------------------------------------- vehicles: dual frames at separation (F4)

def _readings(rows):
    r = pd.DataFrame(rows, columns=["mt", "L1", "L2", "R1", "R2"])
    r["clock_ok"] = True
    for c in ("L1", "L2", "R1", "R2"):
        r[c + "_present"] = r[c].notna()
    r["cinema"] = False
    return r


def _sep_rows(swap):
    """Stack on the left to T+39; T+40..54 stage 2 speed on R1 without R2 (dual frames, 30 then
    80 km/h apart); from T+55 both pairs complete. swap: T+45..47 the pairs on swapped sides
    (stage 2 speed alone on the left, stage 1 speed and altitude on the right), as in the red
    team's pair swap: the swapped frames supply the missing R2 and confirm separation early."""
    rows = []
    for t in range(0, 40):
        rows.append((t, str(5000 + 20 * t), "%.0f" % (40 + t), None, None))
    for t in range(40, 70):
        s1 = 5800 + 5 * (t - 40)
        s2 = s1 + (30 if t < 42 else 80)
        if t >= 55:
            rows.append((t, str(s1), "%.0f" % (40 + t), str(s2), "%.0f" % (41 + t)))
        elif swap and 45 <= t <= 47:
            rows.append((t, str(s2), None, str(s1), "%.0f" % (40 + t)))
        else:
            rows.append((t, str(s1), "%.0f" % (40 + t), str(s2), None))
    return rows


def test_dual_frames_before_separation_are_listed_with_the_largest_gap():
    raw = vehicles.build_tracks(_readings(_sep_rows(False)), "falcon")
    a = raw["stage1"].attrs
    assert a["stage_sep"] == 55 and a["dual_speed_t"] == list(range(40, 55))
    assert a["dual_speed_gap"] == 80.0                 # max, not min (red team mutant d03)
    assert a["dual_after_sep_t"] == []


def test_cinematic_frames_are_never_dual_frames():
    # in the cinematic view R1 is the altitude, not a second speed: an integer there is no
    # second speed, so such frames are not listed (and do not set the "up to X" figure)
    r = _readings(_sep_rows(False))
    cin = (r["mt"] >= 30) & (r["mt"] < 35)
    r.loc[cin, "R1"] = "70"
    r.loc[cin, "R1_present"] = True
    r.loc[cin, "cinema"] = True
    a = vehicles.build_tracks(r, "falcon")["stage1"].attrs
    assert not set(a["dual_speed_t"]) & set(range(30, 35))
    assert a["dual_speed_gap"] == 80.0


def test_a_pair_swap_that_confirms_separation_gives_nothing_to_either_stage():
    raw = vehicles.build_tracks(_readings(_sep_rows(True)), "falcon")
    a = raw["stage1"].attrs
    assert a["stage_sep"] == 45                        # confirmed by the swapped frames
    assert a["dual_after_sep_t"] == list(range(45, 55))
    assert a["dual_speed_t"] == list(range(40, 55))
    for t in a["dual_after_sep_t"]:
        assert t in a["tainted_t"] and (t, t) in a["unassigned"]
        for tr in raw.values():
            assert not tr.loc[tr["mt"] == t, "speed_kmh"].notna().any()
            assert not tr.loc[tr["mt"] == t, "alt_km"].notna().any()


# ---------------------------------------------------------------- the round 9 repros (all findings)

@pytest.fixture(scope="module")
def rt9(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt9")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--set", "rt9", "--out", str(out), "--jobs", "4"])
    res = {r["id"]: r for r in json.load(open(out / "summary.json"))}
    docs = {k: json.load(open(out / k / "out" / "telemetry.json")) for k in res}
    csvs = {k: pd.read_csv(out / k / "out" / "telemetry.csv") for k in res}
    return res, docs, csvs


F3 = "ss15__peak_speed_booster__drift_R1"


def test_every_round9_repro_is_clean_except_the_listed_drift(rt9):
    res, _, _ = rt9
    assert len(res) == 14
    bad = sorted(k for k, r in res.items() if not r["clean"])
    assert bad == [F3], {k: res[k]["events"] for k in bad}


def test_f1_short_frozen_tail_invents_no_seco_and_apogee_stays_a_bound(rt9):
    _, docs, csvs = rt9
    d = docs["old23__peak_speed_stage2__freeze_k25_a-8"]
    assert not any(e["key"] == "seco" for e in d["events"])
    ap = [e for e in d["events"] if e["key"] == "apogee" and e["vehicle"] == "stage2"]
    assert ap and ap[0]["bound"] == "lower"
    assert any(w.startswith("stage2: 9 samples (T+515 to T+523) are implausibly still") for w in d["warnings"])
    c = csvs["old23__peak_speed_stage2__freeze_k25_a-8"]
    s2 = c[(c.vehicle == "stage2") & (c.t >= 515)]
    assert (s2.speed_status == "frozen").all() and not np.isfinite(s2.downrange_km).any()   # F5


@pytest.mark.parametrize("rid,key,veh", [
    ("ng25__boostback_end_stage1__freeze_k9_a-7", "boostback_end", "stage1"),
    ("ng25__boostback_end_stage1__freezeH_k15_a-8", "boostback_end", "stage1"),
    ("f9a__meco_stage1__flicker_k20_a-7", "meco", "stage1"),
    ("ss15__meco_booster__flicker_k20_a-5", "meco", "booster"),
    ("ss14__seco_ship__freezeV_k15_a-6", "seco", "ship"),
])
def test_f2_near_freezes_withhold_the_event_they_would_move(rt9, rid, key, veh):
    res, docs, _ = rt9
    d = docs[rid]
    assert res[rid]["clean"]
    assert not any(e["key"] == key and e["vehicle"] == veh for e in d["events"])
    assert any(w["key"] == key for w in d["events_withheld"])


def test_f2_flicker_also_withholds_hot_staging(rt9):
    _, docs, _ = rt9
    d = docs["ss15__meco_booster__flicker_k20_a-5"]
    assert not any(e["key"] == "stage_sep" for e in d["events"])


@pytest.mark.parametrize("rid,gap,first,last", [
    ("f9b__dual__pairswap_k3_s154", 120, 154, 164), ("f9b__dual__pairswap_k6_s154", 120, 154, 164),
    ("ng25__dual__pairswap_k3_s141", 107, 141, 151), ("ng25__dual__pairswap_k6_s141", 107, 141, 151),
])
def test_f4_a_pair_swap_at_separation_withholds_separation_and_ses1(rt9, rid, gap, first, last):
    res, docs, _ = rt9
    d = docs[rid]
    assert res[rid]["clean"] and res[rid]["samples"]["CROSS_STAGE"] == 0
    keys = {e["key"] for e in d["events"]}
    assert "stage_sep" not in keys and "ses1" not in keys
    wh = {w["key"]: w["reason"] for w in d["events_withheld"]}
    assert wh["stage_sep"].startswith("frames at or after separation") and wh["ses1"] == wh["stage_sep"]
    w = [x for x in d["warnings"] if "frames around separation" in x]
    assert len(w) == 1 and ("(T+%d to T+%d)" % (first, last)) in w[0]
    assert ("up to %d km/h apart" % gap) in w[0]                    # the bound is pinned (d03)
    assert "are at or after separation, so stage separation and SES-1 are not reported" in w[0]


def test_f3_drift_is_the_documented_limit_and_raises_the_anomaly_flag(rt9):
    # README known limits: a 1.5 % speed drift moved hot staging +5 s and the booster MECO value
    # +1.4 %; listed with its measured size, and the anomaly check flags the timing
    res, docs, _ = rt9
    d = docs[F3]
    ev = {(e["key"], e["vehicle"]): e for e in d["events"]}
    # round 13 (R13-3): the ramp snap-back is a step the acceleration trend cannot explain; ship
    # speeds T+148..189 are offset and hot staging and MECO are withheld (were T+150 and 5924)
    assert ("stage_sep", "ship") not in ev and ("meco", "booster") not in ev
    wk = {(w["key"], w.get("vehicle")) for w in d["events_withheld"]}
    assert ("meco", "booster") in wk
    assert any("follow a step that the acceleration trend" in w for w in d["warnings"])
    assert d["meta"].get("severity", "anomaly") != "ok" or any(w.startswith("anomaly:") for w in d["warnings"])

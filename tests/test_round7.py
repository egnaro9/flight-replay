"""Round 7 tests, written from the rule R* (one gate for every event and every per-stage sample).

1. an event is exact only if READ samples of its own signal and stage straddle it within a fixed
   window; slot presence is never support
2. no frame in the window was reassigned, swapped, dropped or given to no stage (taint)
3. detectors decide between two read samples and never fall back to another candidate
4. stage identity continues the stage's own history and is physically plausible
5. event order must be physical
Failures withhold the event, or give an at-least bound from read samples, with a warning."""
import json
import math
import os

import numpy as np
import pandas as pd
import pytest

from flightreplay import gate, physics, vehicles

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))



@pytest.fixture(autouse=True)
def _round14_physical_rules_off(monkeypatch):
    """Round 14: these fixtures use constant or slow synthetic speeds to isolate the rule under
    test; the round 14 physical rules (rule 9 thrust floor, principles A and B, the hot staging
    bound) rightly reject such profiles and are tested on their own in test_round14*.py."""
    from flightreplay import gate as _g
    for name in ("_thrust_floor_reason", "_post_rise_reason", "_stall_reason", "_hot_staging"):
        monkeypatch.setattr(_g, name, lambda *a, **k: None)

def _default_alt(ts, speed):
    """Round 8: a speed that repeats exactly (with a constant altitude) is a stale overlay, so a
    fixture with flat speeds gets an altitude drift of 1e-6 km per s (0.1 mm/s, no effect on any rule)."""
    flat = any(a == b for a, b in zip(list(speed), list(speed)[1:]))
    return [1e-6 * t for t in ts] if flat else [0.0] * len(ts)


def _track(ts, speed, g=None, status="read", alt=None, slot="L"):
    ts = list(ts)
    n = len(ts)
    st = status if isinstance(status, list) else [status] * n
    return pd.DataFrame({
        "mt": np.asarray(ts, float),
        "speed_kmh": np.asarray(speed, float),
        "alt_km": np.asarray(alt if alt is not None else _default_alt(ts, speed), float),
        "speed_status": st, "alt_status": st,
        "proper_g": np.asarray(g if g is not None else [0.0] * n, float),
        "source_slot": [slot] * n,
    })


def _ev(key, t, value=None, vehicle="stage1", **kw):
    return {"key": key, "t": t, "value": value, "vehicle": vehicle, "label": key, "method": "m", **kw}


def _gate(events, tracks, family="falcon", **kw):
    kept, wh = gate.gate(events, tracks, family, **kw)
    return {e["key"]: e for e in kept}, {w["key"]: w for w in wh}


R = lambda a, b: list(range(a, b + 1))  # noqa: E731


# ---------------------------------------------------------------- constants derived from physics

def test_constants_are_the_documented_physical_limits():
    assert gate.A_MAX_KMH_S == vehicles.A_MAX_KMH_S == 212.0
    assert math.isclose(6 * 9.80665 * 3.6, 211.8, abs_tol=0.05)    # 6 g in km/h per s, rounded up
    assert gate.G_MAX == 9.85 and gate.W == 10 and gate.GAP_S == 2 and gate.W_AFTER_SECO == 5
    assert gate.POWERED_G == physics.RECOVER_G == 0.6
    assert physics.GAP_S == gate.GAP_S


# ---------------------------------------------------------------- rule 3: walkers, no fallback

def _pg_meco(n=200, cut=150):
    pg = np.full(n, 2.0)
    pg[cut + 1:] = 0.0
    return np.arange(n, dtype=float), pg


def test_meco_walk_decides_between_read_samples():
    mt, pg = _pg_meco()
    w = physics.walk_meco(mt, pg, np.ones(len(mt), bool), 400)
    assert w["i"] == 150 and w["reason"] is None and w["last_thrust_t"] <= 150


def test_meco_walk_stops_at_a_gap_before_the_cutoff_and_never_falls_back():
    mt, pg = _pg_meco()
    ok = np.ones(len(mt), bool)
    ok[140:153] = False                       # the cutoff at T+150 lies in a 13 s hole
    w = physics.on_usable(physics.walk_meco, mt, pg, ok, 400)
    assert w["i"] is None and "T+139..153" in w["reason"]
    assert w["last_thrust_t"] == 139          # the last sample still under thrust before the hole


def test_meco_walk_has_no_fallback_to_an_early_drop():
    # a drop before T+90 (a throttle bucket) is no MECO when nothing later is found
    mt = np.arange(200, dtype=float)
    pg = np.full(200, 2.0)
    pg[60:66] = 0.0
    w = physics.walk_meco(mt, pg, np.ones(200, bool), 400)
    assert w["i"] is None and w["reason"].startswith("no thrust cutoff")


def test_single_unusable_sample_is_a_missing_sample_not_a_gap():
    mt, pg = _pg_meco()
    ok = np.ones(len(mt), bool)
    ok[120] = False                           # steps of 2 s between usable samples are continuous
    assert physics.on_usable(physics.walk_meco, mt, pg, ok, 400)["i"] == 150
    ok[121] = False                           # a 3 s step is a gap
    assert physics.on_usable(physics.walk_meco, mt, pg, ok, 400)["i"] is None


def test_recovery_walk_is_undecided_if_data_starts_late():
    mt = np.arange(170, 260, dtype=float)
    pg = np.full(len(mt), 1.0)
    w = physics.walk_recovery(mt, pg, np.ones(len(mt), bool), 153, False)
    assert w["i"] is None and "T+153 to T+170" in w["reason"]
    mt = np.arange(154, 260, dtype=float)
    pg = np.r_[np.zeros(6), np.ones(len(mt) - 6)]
    w = physics.walk_recovery(mt, pg, np.ones(len(mt), bool), 153, False)
    assert w["i"] == 6


def test_seco_walk_is_undecided_when_a_gap_follows_the_cutoff():
    mt = np.arange(250, 420, dtype=float)
    pg = np.where(mt <= 350, 1.0, 0.0)
    ok = np.ones(len(mt), bool)
    assert mt[physics.walk_seco(mt, pg, ok)["i"]] == 350
    ok[(mt > 380) & (mt < 390)] = False       # a later burn could hide here
    w = physics.on_usable(physics.walk_seco, mt, pg, ok)
    assert w["i"] is None and "T+380..390" in w["reason"]


def test_boostback_is_undecided_with_a_gap_inside_its_span():
    mt = np.arange(100, 260, dtype=float)
    assert physics.boostback_decided(mt, np.ones(len(mt), bool), 134, 200) is None
    keep = (mt < 160) | (mt > 170)
    why = physics.boostback_decided(mt[keep], np.ones(keep.sum(), bool), 134, 200)
    assert why is not None and "159" in why


# ---------------------------------------------------------------- rule 4: stage identity

def test_plausible_uses_six_g_and_the_climb_rate_of_the_stage():
    p = vehicles.plausible
    assert p((10, 1000.0, 50.0), 11, 1000.0 + 212.0 * 2, 50.0)
    assert not p((10, 1000.0, 50.0), 11, 1000.0 + 212.0 * 2 + 1, 50.0)
    # altitude: at most max(v)/3600 km per s, plus 1 s jitter and 0.1 km display resolution
    assert p((10, 3600.0, 50.0), 11, 3600.0, 52.05)
    assert not p((10, 3600.0, 50.0), 11, 3600.0, 52.2)
    assert p(None, 5, 1e9, 1e9)


def _falcon_frames(rows):
    d = pd.DataFrame(rows, columns=["mt", "L1", "L2", "R1", "R2"])
    d["clock_ok"] = True
    return d


def _readings(rows):
    r = _falcon_frames(rows)
    for c in ("L1", "L2", "R1", "R2"):
        r[c + "_present"] = r[c].notna()
    r["cinema"] = False
    return r


def test_falcon_pre_separation_swap_does_not_confirm_a_separation():
    rows = []
    for t in range(100, 140):
        v, h = str(5000 + 20 * (t - 100)), "%.1f" % (60 + 0.5 * (t - 100))
        if 120 <= t <= 125:                   # overlay swap: G on the left, stack pair on the right
            rows.append((t, "3.6", None, v, h))
        else:
            rows.append((t, v, h, "3.6", None))
    raw = vehicles.build_tracks(_readings(rows), "falcon")
    s1 = raw["stage1"]
    assert s1.attrs["stage_sep"] is None and "stage2" not in raw
    assert set(range(120, 126)) <= set(s1.attrs["tainted_t"])   # nothing copied, frames tainted
    assert not np.isfinite(s1.loc[s1["mt"].between(120, 125), "speed_kmh"]).any()


def test_starship_left_only_pair_goes_to_the_one_stage_it_continues():
    rows = []
    for t in range(0, 40):                     # stack on the right
        rows.append((t, None, None, str(1000 + 50 * t), "%.1f" % (t * 1.0)))
    for t in range(40, 60):                    # booster on the left, ship on the right
        rows.append((t, str(3000 - 50 * (t - 40)), "%.1f" % 40.0, str(3000 + 50 * (t - 40)), None))
    for t in range(60, 70):                    # right readout lost: left pair alone
        rows.append((t, str(2000 - 50 * (t - 60)), "%.1f" % 40.0, None, None))
    rows.append((70, "9999", "40.0", None, None))   # fits neither stage
    raw = vehicles.build_tracks(_readings(rows), "starship")
    b, s = raw["booster"], raw["ship"]
    assert b.loc[b["mt"].between(60, 69), "speed_kmh"].notna().all()
    assert not s.loc[s["mt"].between(60, 70), "speed_kmh"].notna().any()
    assert not b.loc[b["mt"] == 70, "speed_kmh"].notna().any()
    assert 70 in b.attrs["tainted_t"] and (70, 70) in b.attrs["unassigned"]


def test_booster_does_not_inherit_the_ship_history_before_its_readout_appears():
    rows = [(t, None, None, str(1000 + 50 * t), None) for t in range(0, 50)]
    rows += [(t, "1500", "60.0", str(3500 + 50 * (t - 50)), None) for t in range(50, 60)]
    raw = vehicles.build_tracks(_readings(rows), "starship")
    b = raw["booster"]
    assert b.loc[b["mt"] >= 50, "speed_kmh"].notna().all() and not b.attrs["tainted_t"]


# ---------------------------------------------------------------- rules 1, 2: windows and taint

def test_transition_needs_read_samples_ten_seconds_on_both_sides():
    tr = {"stage1": _track(R(0, 300), [1000.0] * 301)}
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" in kept
    tr = {"stage1": _track(R(0, 91) + R(94, 300), [1000.0] * 299)}   # 3 s step 9 s before
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" not in kept and "gap of 3 s" in wh["meco"]["reason"]
    tr = {"stage1": _track(R(0, 109), [1000.0] * 110)}                # data ends 9 s after
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" not in kept and "data ends 9 s after" in wh["meco"]["reason"]


def test_data_starting_less_than_ten_seconds_before_the_event_withholds_it():
    # rule 1, start side: kills the mutant that only requires data before the event itself
    tr = {"stage1": _track(R(91, 300), [1000.0] * 210)}               # first read sample 9 s before
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" not in kept and "starts only 9 s" in wh["meco"]["reason"]
    tr = {"stage1": _track(R(90, 300), [1000.0] * 211)}               # exactly 10 s: enough
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" in kept
    tr = {"stage1": _track(R(101, 300), [1000.0] * 200)}              # nothing before the event
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" not in kept and "no read" in wh["meco"]["reason"]


def test_filled_samples_and_slot_presence_never_support():
    st = ["read"] * 95 + ["filled"] * 10 + ["read"] * 196
    tr = {"stage1": _track(R(0, 300), [1000.0] * 301, status=st)}
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr)
    assert "meco" not in kept


def test_seco_window_after_is_its_five_second_quiet_span():
    tr = {"stage2": _track(R(0, 305), [1000.0] * 306)}
    kept, _ = _gate([_ev("seco", 300, 1000.0, "stage2")], tr)
    assert "seco" in kept
    kept, wh = _gate([_ev("seco", 301, 1000.0, "stage2")], tr)
    assert "seco" not in kept


def test_a_tainted_frame_in_the_window_withholds_the_event():
    tr = {"stage1": _track(R(0, 300), [1000.0] * 301)}
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr, taint={110})
    assert "meco" in wh and "uncertain stage identity" in wh["meco"]["reason"]
    kept, wh = _gate([_ev("meco", 100, 1000.0)], tr, taint={111})
    assert "meco" in kept


def test_falcon_separation_uses_stage_two_read_data_and_starship_meco_the_ship():
    tr = {"stage1": _track(R(0, 300), [1.0] * 301), "stage2": _track(R(0, 155) + R(166, 300), [1.0] * 291)}
    kept, wh = _gate([_ev("meco", 140, 1.0), _ev("stage_sep", 165, 1.0, "stage2")], tr)
    assert "meco" in kept and "stage_sep" in wh
    tr = {"booster": _track(R(0, 143), [1.0] * 144), "ship": _track(R(0, 300), [1.0] * 301)}
    kept, wh = _gate([_ev("meco", 140, 1.0, "booster")], tr, "starship")
    assert "meco" in kept


# ---------------------------------------------------------------- dependencies, order, expected

def test_dependents_need_a_kept_meco_and_boostback_end_its_start():
    tr = {"stage1": _track(R(0, 135) + R(146, 400), [1.0] * 391),
          "stage2": _track(R(0, 400), [1.0] * 401)}
    ev = [_ev("meco", 140, 1.0), _ev("ses1", 160, 1.0, "stage2"), _ev("boostback_start", 200, 1.0),
          _ev("boostback_end", 240, 1.0)]
    kept, wh = _gate(ev, tr)
    assert set(wh) >= {"meco", "ses1", "boostback_start", "boostback_end"}
    assert "needs MECO" in wh["ses1"]["reason"]


def test_unphysical_order_withholds_both_events():
    tr = {"stage1": _track(R(0, 400), [1.0] * 401), "stage2": _track(R(0, 400), [1.0] * 401)}
    ev = [_ev("meco", 200, 1.0), _ev("ses1", 150, 1.0, "stage2")]
    kept, wh = _gate(ev, tr)
    assert "meco" in wh and "ses1" in wh and "order not physical" in wh["meco"]["reason"]


def test_expected_events_that_were_not_decided_are_listed_with_the_reason():
    tr = {"stage1": _track(R(0, 400), [1.0] * 401), "stage2": _track(R(0, 400), [1.0] * 401)}
    kept, wh = _gate([], tr, undecided={"meco": "gap or unusable sample at T+120..132 s"},
                     skip_missing={"max_q"})
    assert wh["meco"]["reason"].startswith("gap or unusable") and wh["meco"]["t"] is None
    assert {"stage_sep", "ses1", "seco"} <= set(wh) and "max_q" not in wh


# ---------------------------------------------------------------- extremes

def _peak(ts, v, alt=None, g=None):
    return {"stage1": _track(ts, v, alt=alt, g=g)}


def test_peak_hole_reach_uses_six_g():
    ts = R(0, 99) + R(104, 200)                 # 5 s hole
    v = [100.0 + t for t in ts]
    v = [x if t != 150 else 2000.0 for x, t in zip(v, ts)]
    kept, wh = _gate([_ev("peak_speed", 150, 2000.0)], _peak(ts, v))
    assert "bound" not in kept["peak_speed"]     # (199 + 204 + 212 * 5) / 2 = 731.5 <= 2000
    v2 = [x if t != 150 else 700.0 for x, t in zip(v, ts)]
    kept, wh = _gate([_ev("peak_speed", 150, 700.0)], _peak(ts, v2))
    assert kept["peak_speed"]["bound"] == "lower" and "could hide" in wh["peak_speed"]["reason"]


def test_apogee_hole_reach_uses_the_stage_speed_as_climb_rate():
    ts = R(0, 99) + R(130, 300)                 # 31 s hole at 3600 km/h: up to 31 km of climb
    alt = [50.0] * len(ts)
    alt[ts.index(200)] = 60.0
    v = [3600.0 + 1e-3 * t for t in ts]          # round 8: exactly constant readings would be stale
    kept, wh = _gate([_ev("apogee", 200, 60.0)], _peak(ts, v, alt=alt))
    assert kept["apogee"]["bound"] == "lower"    # (50 + 50 + 1 * 31) / 2 = 65.5 > 60
    alt[ts.index(200)] = 66.0
    kept, wh = _gate([_ev("apogee", 200, 66.0)], _peak(ts, v, alt=alt))
    assert "bound" not in kept["apogee"]


def test_peak_speed_end_of_data_energy_rule():
    ts = R(0, 200)
    v = [1000.0] * 201
    v[100] = 2000.0
    # data ends at 1000 km/h: a fall from 11.8 km reaches 3.6 * sqrt(277.8^2 + 2 * 9.85 * 11800)
    # = 2003 km/h > 2000; from 11.7 km only 1997 km/h
    drift = [1e-6 * t for t in ts]               # round 8: exactly constant readings would be stale
    kept, wh = _gate([_ev("peak_speed", 100, 2000.0)], _peak(ts, v, alt=[11.8 + x for x in drift]))
    assert kept["peak_speed"]["bound"] == "lower" and "unpowered fall" in wh["peak_speed"]["reason"]
    kept, wh = _gate([_ev("peak_speed", 100, 2000.0)], _peak(ts, v, alt=[11.7 + x for x in drift]))
    assert "bound" not in kept["peak_speed"]


def test_apogee_at_the_end_of_data_needs_the_last_altitude_one_km_below_it():
    # rule 5, end of data: an apogee is final only if the last read altitude shows descent of at
    # least APOGEE_DROP_KM (1 km, 2 decimals of display rounding plus a margin); kills the
    # mutant that drops the check
    ts = R(0, 200)
    v = [1000.0 + 5.0 * t for t in ts]          # round 10: a nearly constant speed to the end is a trailing still run
    # round 10: at 100 km a last reading of 98.9 km lies within 2 percent of the apogee far from it,
    # which rule 7f (N4) makes a bound on its own; at 40 km, 1 km is more than 2 percent, so the
    # end rule is tested alone
    for last, bound in ((39.5, True), (39.1, True), (38.9, False), (30.0, False)):
        alt = [30.0] * 201
        alt[100] = 40.0
        alt[-1] = last
        kept, wh = _gate([_ev("apogee", 100, 40.0)], _peak(ts, v, alt=alt))
        assert (kept["apogee"].get("bound") == "lower") is bound, last
        if bound:
            assert "below the largest read altitude" in wh["apogee"]["reason"]


def test_extreme_is_a_bound_if_the_stage_is_still_powered_at_the_end():
    ts = R(0, 200)
    v = [1000.0] * 201
    v[100] = 2000.0
    kept, wh = _gate([_ev("peak_speed", 100, 2000.0)], _peak(ts, v, g=[1.0] * 201))
    assert "under thrust" in wh["peak_speed"]["reason"]


def test_bound_value_comes_from_read_samples_only():
    ts = R(0, 200)
    st = ["read"] * 201
    st[150] = "filled"
    v = [1000.0] * 201
    v[150] = 5000.0
    v[120] = 1500.0
    kept, wh = _gate([_ev("peak_speed", 150, 5000.0)], {"stage1": _track(ts, v, status=st)})
    assert kept["peak_speed"]["value"] == 1500.0 and kept["peak_speed"]["bound"] == "lower"


# ---------------------------------------------------------------- end to end on the red team repros

def test_the_19_red_team_repros_are_not_silently_wrong(tmp_path):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    rc = repro7.main(["--out", str(tmp_path), "--jobs", "4"])
    res = json.load(open(tmp_path / "summary.json"))
    assert len(res) == 19 and all(r["clean"] for r in res), [r["id"] for r in res if not r["clean"]]
    assert rc in (0, None)


def test_withheld_events_are_warnings_in_telemetry_json(tmp_path):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--out", str(tmp_path), "--only", "nrol__meco_stage1__swap_k8_o-1", "--jobs", "1"])
    doc = json.load(open(next(tmp_path.rglob("telemetry.json"))))
    assert any(w["key"] == "meco" for w in doc["events_withheld"])
    assert any(w.startswith("MECO not reported") for w in doc["warnings"])


# ---------------------------------------------------------------- extremes, ported from round 6

def test_extreme_without_read_samples_is_withheld():
    tr = {"stage1": _track(R(0, 200), [1.0] * 201, status="model")}
    kept, wh = _gate([_ev("peak_speed", 100, 1.0)], tr)
    assert "peak_speed" not in kept and wh["peak_speed"]["reason"] == "no read samples"


def test_peak_after_a_kept_seco_needs_no_data_after_and_plateaus_are_exact():
    ts = R(0, 104)
    v = [float(t) for t in ts]
    tr = {"stage2": _track(ts, v)}
    kept, wh = _gate([_ev("seco", 99, 99.0, "stage2"), _ev("peak_speed", 104, 104.0, "stage2")], tr)
    assert "seco" in kept and "bound" not in kept["peak_speed"]
    kept, wh = _gate([_ev("seco", 100, 100.0, "stage2"), _ev("peak_speed", 104, 104.0, "stage2")], tr)
    assert "seco" not in kept and kept["peak_speed"]["bound"] == "lower"   # SECO lacks 5 s after
    ts = R(0, 300)
    alt = [100.0 if 140 <= t <= 160 else 50.0 for t in ts]
    kept, wh = _gate([_ev("apogee", 150, 100.0)], {"stage1": _track(ts, [3600.0 + 5.0 * t for t in ts], alt=alt)})  # round 10: not still
    assert "bound" not in kept["apogee"]

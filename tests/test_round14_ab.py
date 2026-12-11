"""Round 14 principles A (no speed gain after a cutoff) and B (recovery after a stall)."""
import numpy as np
import pandas as pd

from flightreplay import gate


def _track(v, h=None, t0=100):
    n = len(v)
    d = pd.DataFrame({"mt": np.arange(t0, t0 + n, dtype=float), "speed_kmh": np.asarray(v, float),
                      "speed_status": ["read"] * n})
    if h is not None:
        d["alt_km"] = np.asarray(h, float)
        d["alt_status"] = ["read"] * n
    return d


def _burn_then(after, rate=40.0, n=30, v0=5000.0):
    return [v0 + rate * i for i in range(n)] + list(after)


def test_constants_follow_the_derivation():
    assert gate.STALL_WIN_S == 2
    assert gate.POST_RISE_KMH == gate.FLOOR_ROUND_KMH + gate.STILL_V_KMH == 3.0


def test_a_withholds_a_rising_coast_after_a_falcon_meco():
    v = _burn_then([6160 - 13 * i for i in range(4)] + [6125 + 12 * i for i in range(10)])
    h = list(np.linspace(40, 80, len(v)))
    ev = {"key": "meco", "vehicle": "stage1", "t": 129}
    r = gate._post_rise_reason(ev, _track(v, h), "falcon")
    assert r is not None and "principle A" in r


def test_a_passes_a_falling_coast_and_flicker_within_tolerance():
    v = _burn_then([6160 - 13 * i + (3 if i % 2 else 0) for i in range(14)])
    h = list(np.linspace(40, 80, len(v)))
    ev = {"key": "meco", "vehicle": "stage1", "t": 129}
    assert gate._post_rise_reason(ev, _track(v, h), "falcon") is None


def test_a_rise_of_four_fails_and_ignores_the_tail_off():
    coast = [6160, 6200, 6150, 6150, 6154]   # +40 at t+1 is tail-off; +4 at t+5 is a rise
    v = _burn_then(coast)
    h = list(np.linspace(40, 80, len(v)))
    ev = {"key": "seco", "vehicle": "ship", "t": 129}
    assert "principle A" in gate._post_rise_reason(ev, _track(v, h), "starship")
    v2 = _burn_then(coast[:4] + [6153])
    assert gate._post_rise_reason(ev, _track(v2, h), "starship") is None


def test_a_stops_at_apogee_and_skips_the_starship_booster():
    coast = [6160 - 5 * i for i in range(6)] + [6140 + 5 * i for i in range(8)]
    v = _burn_then(coast)
    h = list(np.linspace(40, 80, 34)) + list(np.linspace(80, 70, len(v) - 34))
    ev = {"key": "seco", "vehicle": "ship", "t": 129}
    assert gate._post_rise_reason(ev, _track(v, h), "starship") is None   # descending: gain allowed
    hu = list(np.linspace(40, 90, len(v)))
    assert gate._post_rise_reason(ev, _track(v, hu), "starship") is not None
    evb = {"key": "meco", "vehicle": "booster", "t": 129}
    assert gate._post_rise_reason(evb, _track(v, hu), "starship") is None


def test_b_withholds_a_cutoff_after_a_catch_up_at_burn_rate():
    v = [5000 + 40 * i for i in range(20)]                  # burn at 40 km/h per s
    held = v[-1]
    v += [held + (8 if i % 2 else 0) for i in range(4)]     # 4 s hold with flicker
    v += [held + 35 * (i + 1) for i in range(12)]           # catch-up at burn rate, never rejoins
    ev = {"key": "meco", "vehicle": "booster", "t": 100 + len(v) - 1}
    r = gate._stall_reason(ev, _track(v))
    assert r is not None and "principle B" in r and "T+119" in r


def test_b_passes_a_stall_that_rejoins_and_a_slow_liftoff():
    v = [5000 + 40 * i for i in range(20)]
    held = v[-1]
    v += [held] * 3 + [5000 + 40 * i for i in range(23, 40)]   # jump back onto the trend
    ev = {"key": "meco", "vehicle": "stage1", "t": 139}
    assert gate._stall_reason(ev, _track(v)) is None
    slow = [10 * i for i in range(10)] + [100 + 40 * i for i in range(30)]   # liftoff below floor
    assert gate._stall_reason({"key": "meco", "vehicle": "stage1", "t": 139}, _track(slow)) is None


def test_b_counts_frozen_and_recovering_samples_and_the_floor_edge():
    v = [5000 + 40 * i for i in range(20)]
    edge = v + [v[-1] + 29 * (i + 1) for i in range(15)]   # 58 per 2 s: no stall
    assert gate._stall_reason({"key": "seco", "vehicle": "ship", "t": 134}, _track(edge)) is None
    stalled = v + [v[-1] + 14 * (i + 1) for i in range(15)]   # 28 per 2 s: stall, no rejoin
    d = _track(stalled)
    d.loc[d.index[21:30], "speed_status"] = "frozen"
    assert "principle B" in gate._stall_reason({"key": "seco", "vehicle": "ship", "t": 134}, d)


def _ev(key, vehicle, t):
    return {"key": key, "vehicle": vehicle, "t": t}


def test_c_limit_is_the_longest_real_plateau_plus_two():
    assert gate.REAL_PLATEAU_S == 8.0 and gate.PLATEAU_MAX_S == 10.0


def test_c_bounds_a_long_plateau_and_passes_the_limit():
    m = _ev("meco", "booster", 130)
    r = gate._plateau_reason(m, [m, _ev("stage_sep", "ship", 141)], "starship")
    assert "principle C" in r and (r.lo, r.hi) == (130, 141)
    assert gate._plateau_reason(m, [m, _ev("stage_sep", "ship", 140)], "starship") is None


def test_c_withholds_without_ignition_and_skips_other_events():
    m = _ev("meco", "booster", 130)
    r = gate._plateau_reason(m, [m], "starship")
    assert "no ship ignition" in r and not hasattr(r, "lo")
    assert gate._plateau_reason(_ev("meco", "stage1", 130), [], "falcon") is None
    assert gate._plateau_reason(_ev("seco", "ship", 500), [], "starship") is None


def test_c_gate_writes_the_interval(monkeypatch):
    monkeypatch.setattr(gate, "_transition_reason", lambda *a, **k: None)
    wh = []
    gate._gate_transitions([_ev("meco", "booster", 130), _ev("stage_sep", "ship", 145)],
                           {}, "starship", set(), wh)
    e = [w for w in wh if w["key"] == "meco"]
    assert e and e[0].get("bound_interval") == [130, 145] and "principle C" in e[0]["reason"]


def _stack(vals, t0=100):
    import pandas as pd
    n = len(vals)
    return pd.DataFrame({"mt": [float(t0 + i) for i in range(n)], "speed_kmh": [float(x) for x in vals],
                         "speed_status": ["read"] * n})


def test_d_limit_from_the_real_runs():
    assert gate.CONTINUITY_MAX_KMH == 79.0 + 14.0 + 1.0 + 2.0 == 96.0


def _staging(jump):
    burn = [5000 + 35 * i for i in range(30)]                      # T+100..129, MECO T+129
    plateau = [burn[-1] + x for x in (20, 30, 35, 35, 34, 35, 36)]  # T+130..136, ignition T+136
    ship = [plateau[-1] + jump + 16 * (i + 1) for i in range(30)]
    return burn + plateau + ship


def test_d_passes_a_continuous_ramp_and_bounds_a_jumped_one():
    m = {"key": "meco", "vehicle": "booster", "t": 129, "value": 5000 + 35 * 29}
    evs = [m, {"key": "stage_sep", "vehicle": "ship", "t": 136}]
    assert gate._continuity_reason(m, evs, {"ship": _stack(_staging(0))}, "starship") is None
    r = gate._continuity_reason(m, evs, {"ship": _stack(_staging(150))}, "starship")
    assert "principle D" in r and (r.lo, r.hi) == (129, 136)


def test_d_skips_other_events_and_withholds_without_a_reference():
    m = {"key": "meco", "vehicle": "booster", "t": 129, "value": 6015}
    evs = [m, {"key": "stage_sep", "vehicle": "ship", "t": 136}]
    short = _stack(_staging(0)[:39])
    assert "principle D" in gate._continuity_reason(m, evs, {"ship": short}, "starship")
    assert gate._continuity_reason({"key": "meco", "vehicle": "stage1", "t": 129}, evs, {}, "falcon") is None

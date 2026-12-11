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



def _ev(key, vehicle, t, value=None):
    e = {"key": key, "vehicle": vehicle, "t": t, "label": key.upper()}
    if value is not None:
        e["value"] = value
    return e


def test_hot_staging_bounds_a_starship_booster_meco(monkeypatch):
    monkeypatch.setattr(gate, "_transition_reason", lambda *a, **k: None)
    wh = []
    kept = gate._gate_transitions([_ev("meco", "booster", 139, 5909.0), _ev("stage_sep", "ship", 146)],
                                  {}, "starship", set(), wh)
    m = [e for e in kept if e["key"] == "meco"][0]
    assert m["bound"] == "interval" and m["t"] == 139 and m["t_hi"] == 146 and m["value"] == 5909.0
    assert m["bound_reason"] == gate.HOT_STAGING_REASON
    assert "between T+139 and T+146" in m["label"] and "at least 5909" in m["label"]
    w = [x for x in wh if x["key"] == "meco"][0]
    assert w["bound"] == "interval" and w["t_hi"] == 146 and w["reason"] == gate.HOT_STAGING_REASON
    assert any(e["key"] == "stage_sep" for e in kept)       # the dependent event stays


def test_hot_staging_withholds_without_ignition_and_spares_falcon(monkeypatch):
    monkeypatch.setattr(gate, "_transition_reason", lambda *a, **k: None)
    wh = []
    kept = gate._gate_transitions([_ev("meco", "booster", 139, 5909.0),
                                   _ev("stage_sep", "ship", 130)], {}, "starship", set(), wh)
    assert not any(e["key"] == "meco" for e in kept)
    w = [x for x in wh if x["key"] == "meco"][0]
    assert "no ship ignition" in w["reason"] and "bound" not in w
    wh = []
    kept = gate._gate_transitions([_ev("meco", "stage1", 150, 7998.0)], {}, "falcon", set(), wh)
    assert kept[-1] == _ev("meco", "stage1", 150, 7998.0) and not wh


def test_hot_staging_does_not_touch_the_ship_seco(monkeypatch):
    monkeypatch.setattr(gate, "_transition_reason", lambda *a, **k: None)
    assert gate._hot_staging(_ev("seco", "ship", 500), [], "starship") is None
    assert gate._hot_staging(_ev("meco", "booster", 139), [_ev("stage_sep", "ship", 146)],
                             "starship") == ("bound", 146)


def test_b_does_not_judge_a_slow_stretch_before_floor_rate_thrust():
    v = [10 * i for i in range(20)] + [140] * 12
    assert gate._stall_reason({"key": "meco", "vehicle": "stage1", "t": 131}, _track(v)) is None


def test_interval_bound_warning_text():
    from flightreplay.pipeline import withheld_warnings
    warns = []
    sev = withheld_warnings([{"key": "meco", "label": "MECO", "t": 139, "t_hi": 146, "vehicle": "booster",
                              "reason": gate.HOT_STAGING_REASON, "bound": "interval"}], warns, "ok")
    assert sev == "warn"
    assert warns == ["MECO reported only as a bound, between T+139 and T+146 s and at least the value "
                     "given: " + gate.HOT_STAGING_REASON]

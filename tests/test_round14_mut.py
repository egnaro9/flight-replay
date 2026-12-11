"""Round 14: tests that pin rule 9's coast-side scope (mutant h12) and principle B's use by
the gate (mutant h20). Both go through gate._transition_reason, where the gate calls them."""
import numpy as np
import pandas as pd

from flightreplay import gate


def _track(v):
    n = len(v)
    return pd.DataFrame({"mt": np.arange(float(n)), "speed_kmh": np.asarray(v, float),
                         "speed_status": ["read"] * n, "alt_km": np.linspace(10.0, 200.0, n),
                         "alt_status": ["read"] * n, "proper_g": [1.0] * n})


def test_rule9_coast_check_applies_only_to_a_first_stage_meco():
    # h12 makes first_stage always true. The coast check is guarded by key == "meco", so a SECO is
    # never coast-checked either way; what h12 changes is a MECO on a stage that is not a first
    # stage. Powered up to T+30, then a nearly flat stretch after it.
    v = [25000.0 + 90 * k for k in range(31)] + [27700.0 - 0.5 * k for k in range(1, 20)]
    tr = {"stage2": _track(v)}
    r = gate._transition_reason({"key": "meco", "vehicle": "stage2", "t": 30}, tr, "falcon", set())
    assert not (r and "coast side" in r)
    # the same shape on Falcon stage 1 is coast-checked
    r1 = gate._transition_reason({"key": "meco", "vehicle": "stage1", "t": 30},
                                 {"stage1": _track(v)}, "falcon", set())
    assert r1 and "coast side" in r1


def _stall_ship():
    """Burn, a 4 s hold with flicker, a catch-up at burn rate that never rejoins the pre-stall
    trend, then a flat stretch; the SECO candidate sits at the end of the catch-up."""
    v = [5000 + 40 * i for i in range(20)]
    held = v[-1]
    v += [held + (8 if i % 2 else 0) for i in range(4)]
    v += [held + 35 * (i + 1) for i in range(22)]
    v += [v[-1]] * 14
    d = _track(v)
    d["mt"] = d["mt"] + 100.0
    return d, 145.0


def test_principle_b_is_applied_by_the_gate_to_a_ship_seco():
    d, t = _stall_ship()
    r = gate._transition_reason({"key": "seco", "vehicle": "ship", "t": t}, {"ship": d},
                                "starship", set())
    assert r and "principle B" in r

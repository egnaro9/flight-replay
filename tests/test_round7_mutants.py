"""Round 7, director-written (Grok Bot): behaviour tests that kill mutants of the round 7 rule code
(notes: BUILD_LOG round 7). Each test states the rule it pins. Synthetic data only."""
import numpy as np
import pandas as pd

from flightreplay import physics, vehicles


def _row(mt, L1=None, L2=None, R1=None, R2=None):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=False)


def _at(track, mt):
    sel = track[track["mt"] == mt]
    return sel.iloc[0] if len(sel) else None


def _has(track, mt, col="speed_kmh"):
    r = _at(track, mt)
    return r is not None and bool(np.isfinite(r[col]))


# ---------------------------------------------------------------- rule 3: walker start (w02)

def test_meco_walk_is_undecided_if_data_starts_more_than_a_gap_after_t_plus_90():
    pg = lambda mt: np.where(mt <= 150, 2.0, 0.0)             # noqa: E731
    mt = np.arange(92, 220, dtype=float)                      # first sample 2 s after T+90
    w = physics.walk_meco(mt, pg(mt), np.ones(len(mt), bool), 400)
    assert mt[w["i"]] == 150
    mt = np.arange(93, 220, dtype=float)                      # 3 s: a cutoff could hide before it
    w = physics.walk_meco(mt, pg(mt), np.ones(len(mt), bool), 400)
    assert w["i"] is None and "gap" in w["reason"]


# ---------------------------------------------------------------- usable samples (w07, w08)

def _frame():
    return pd.DataFrame({"mt": np.arange(10, dtype=float), "proper_g": np.ones(10),
                         "speed_kmh": np.full(10, 1000.0), "speed_status": ["read"] * 10})


def test_only_read_untainted_finite_samples_are_usable():
    d = _frame()
    assert physics.usable(d).all()
    d.loc[3, "speed_status"] = "filled"
    d.loc[4, "speed_status"] = "model"
    d.loc[5, "proper_g"] = np.nan
    d.loc[6, "speed_kmh"] = np.nan
    ok = physics.usable(d)
    assert [bool(x) for x in ok] == [True, True, True, False, False, False, False, True, True, True]
    ok = physics.usable(_frame(), taint={2, 7})
    assert [i for i in range(10) if not ok[i]] == [2, 7]


# ---------------------------------------------------------------- rule 4: Falcon identity (v05, v06)

def _s1(mt):
    return 5000 - 20 * (mt - 100), 50 + 0.2 * (mt - 100)


def _s2(mt):
    return 5000 + 100 * (mt - 100), float(mt - 50)


def _stack(n):
    return [_row(mt, L1=str(50 * mt), L2="%.1f" % (mt * mt / 200.0), R1="1.5") for mt in range(n)]


def _pair(mt, swapped=False):
    a, b = _s1(mt), _s2(mt)
    if swapped:
        a, b = b, a
    return _row(mt, L1=str(int(a[0])), L2="%.1f" % a[1], R1=str(int(b[0])), R2="%.1f" % b[1])


def test_falcon_swapped_pairs_are_assigned_by_continuity_and_their_second_is_tainted():
    rows = _stack(40) + [_pair(mt) for mt in range(100, 150)] + [_pair(150, swapped=True)]
    tr = vehicles.build_tracks(pd.DataFrame(rows), "falcon")
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4000.0       # continuity, not the side
    assert tr["stage1"].attrs["swapped"] == 1
    assert 150 in tr["stage1"].attrs["tainted_t"]              # rule 2: a swapped frame is tainted
    assert not any(t in tr["stage1"].attrs["tainted_t"] for t in range(100, 150))


def test_falcon_lone_left_pair_that_fits_but_is_not_plausible_goes_to_no_stage():
    # stage 1 has one recent altitude reading (T+148), so its altitude is not used for the fit;
    # an altitude 20 km above it in 2 s at 4000 km/h (at most 3.4 km) is still impossible
    rows = _stack(40)
    for mt in range(100, 150):
        s1, s2 = _s1(mt), _s2(mt)
        rows.append(_row(mt, L1=str(int(s1[0])), L2="%.1f" % s1[1] if mt == 148 else None,
                         R1=str(int(s2[0])), R2="%.1f" % s2[1]))
    rows.append(_row(150, L1="4000", L2="80.0"))
    tr = vehicles.build_tracks(pd.DataFrame(rows), "falcon")
    assert not _has(tr["stage1"], 150) and not _has(tr["stage1"], 150, "alt_km")
    assert 150 in tr["stage1"].attrs["tainted_t"] and (150, 150) in tr["stage1"].attrs["unassigned"]
    rows[-1] = _row(150, L1="4000", L2="60.0")                 # the continuing altitude is kept
    tr = vehicles.build_tracks(pd.DataFrame(rows), "falcon")
    assert _at(tr["stage1"], 150)["alt_km"] == 60.0


# ---------------------------------------------------------------- rule 4: Starship identity (v07 to v09)

def _ship_rows(booster_alt=True):
    rows = [_row(mt, R1=str(100 * mt), R2="%.1f" % (mt * mt / 100.0)) for mt in range(60)]
    rows += [_row(mt, L1=str(6000 + 10 * (mt - 60) - 10), L2="%.1f" % (30 + 0.01 * (mt - 60)),
                  R1=str(6000 + 10 * (mt - 60))) for mt in range(60, 100)]
    return rows                                                # ship 6390 and booster 6380 at T+99


def test_starship_stack_jump_before_separation_goes_to_no_stage():
    rows = _ship_rows()
    rows[30] = _row(30, R1="6000", R2="%.1f" % (900 / 100.0))  # +3100 km/h in 1 s, beyond 6 g
    tr = vehicles.build_tracks(pd.DataFrame(rows), "starship")
    for name in ("ship", "booster"):
        assert not _has(tr[name], 30)
        assert 30 in tr[name].attrs["tainted_t"] and (30, 30) in tr[name].attrs["unassigned"]
    assert _has(tr["ship"], 31)                                # later rows continue as before


def test_starship_booster_pair_that_jumps_beyond_6g_goes_to_no_stage():
    rows = _ship_rows()
    rows[80] = _row(80, L1="9000", L2="30.2", R1=str(6000 + 10 * 20))   # booster +4000 km/h in 1 s
    tr = vehicles.build_tracks(pd.DataFrame(rows), "starship")
    assert not _has(tr["booster"], 80)
    assert 80 in tr["booster"].attrs["tainted_t"]
    assert _has(tr["booster"], 81) and _has(tr["booster"], 79)


def test_starship_lone_left_pair_that_fits_both_stages_goes_to_neither():
    rows = _ship_rows()
    rows.append(_row(100, L1="6385"))                          # 5 km/h from both stages
    rows.append(_row(101, L1="6400", L2=None))
    tr = vehicles.build_tracks(pd.DataFrame(rows), "starship")
    for name in ("ship", "booster"):
        assert not _has(tr[name], 100)
        assert 100 in tr[name].attrs["tainted_t"] and (100, 100) in tr[name].attrs["unassigned"]


# ---------------------------------------------------------------- pipeline wiring (p02 to p06)
# Director-written. Four of the red team repros are run end to end and the telemetry.json text
# that proves each wire (taint into the gate, boostback undecided, dependency reason, warnings).
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPROS = ("ng25__stage_sep_stage2__slotR1_w30_a-11", "f9b__meco_stage1__swap_k3_o0",
          "ss15__sep_Rpair_w8_o0")


@pytest.fixture(scope="module")
def docs(tmp_path_factory):
    out = tmp_path_factory.mktemp("rt7")
    sys.path.insert(0, os.path.join(ROOT, "validation"))
    import repro7
    repro7.main(["--out", str(out), "--only", ",".join(REPROS), "--jobs", "3"])
    return {k: json.load(open(next((out / k).rglob("telemetry.json")))) for k in REPROS}


def _wh(doc):
    return {(w["key"], w.get("vehicle")): w["reason"] for w in doc["events_withheld"]}


def test_tainted_frames_reach_the_gate_and_the_undecided_boostback_is_withheld(docs):
    d = docs["ng25__stage_sep_stage2__slotR1_w30_a-11"]
    wh = _wh(d)
    # p02: taint reaches the gate, so the reason is the uncertain identity, not a read gap
    assert wh[("stage_sep", "stage2")].startswith("readings of uncertain stage identity")
    # p03: the boostback walker could not decide (frames given to no stage), so nothing is reported
    assert not any(e["key"].startswith("boostback") for e in d["events"])
    assert wh[("boostback_start", "stage1")].startswith("boostback not decided")
    assert wh[("boostback_end", "stage1")].startswith("boostback not decided")


def test_dependents_of_an_undecided_meco_give_the_reason_and_the_stack_trim_is_warned(docs):
    d = docs["f9b__meco_stage1__swap_k3_o0"]
    assert _wh(d)[("ses1", "stage2")] == "needs MECO, which is not reported"          # p06
    assert any(w.startswith("MECO not decided") and "copied stack rows kept on the stage2 only up to T+"
               in w for w in d["warnings"])                                             # p04
    assert any(w.startswith("3 frames with readings given to no stage") for w in d["warnings"])  # p05


def test_unassigned_frames_are_warned_in_telemetry_json(docs):
    d = docs["ss15__sep_Rpair_w8_o0"]
    assert any(w.startswith("2 frames with readings given to no stage") and "first T+275" in w
               for w in d["warnings"])                                                  # p05

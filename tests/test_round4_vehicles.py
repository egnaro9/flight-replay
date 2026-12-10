"""Round 4 tests (vehicles): Falcon stage assignment by continuity for every gauge
pair after separation (swapped sides, fail closed), and behaviour tests for the
mutants q31, q34 and p17. No footage needed."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
AMBIGUOUS_TEXT = "show one gauge pair that matches neither stage or both; not used"
SWAP_TEXT = "show the stages on swapped sides; assigned by continuity"


# ---------------------------------------------------------------- helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _debug(out):
    return json.loads(_find(out, "debug.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    t = pd.to_numeric(g["t"]).to_numpy(float)
    cx = pd.to_numeric(g["cx"], errors="coerce").to_numpy(float)
    return g, t, cx


def _write(g, path):
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _veh(tel, vehicle):
    return tel[tel["vehicle"] == vehicle].set_index("t")


def _wrong(tel, base, vehicle):
    """Number of read or filled speed and altitude values of one vehicle that differ
    from the base run by more than max(1 percent, 1 km/h or 0.1 km)."""
    a, b = _veh(tel, vehicle), _veh(base, vehicle)
    n = 0
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        ok = a[st].isin(["read", "filled"]) & a[col].notna()
        common = a.index[ok].intersection(b.index)
        x = a.loc[common, col].to_numpy(float)
        y = b.loc[common, col].to_numpy(float)
        fin = np.isfinite(y)
        tol = np.maximum(0.01 * np.abs(y[fin]), floor)
        n += int((np.abs(x[fin] - y[fin]) > tol).sum())
    return n


def _boostback_keys(doc):
    return {e["key"] for e in doc["events"] if e["key"].startswith("boostback")}


def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def _s1(mt):
    return 5000 - 20 * (mt - 100), 50 + 0.2 * (mt - 100)


def _s2(mt):
    return 5000 + 100 * (mt - 100), float(mt - 50)


def _pair_row(mt, swapped=False, s1=None, s2=None):
    """Frame after separation: stage 1 left and stage 2 right, or swapped."""
    a = s1 if s1 is not None else _s1(mt)
    b = s2 if s2 is not None else _s2(mt)
    if swapped:
        a, b = b, a
    return _row(mt, L1=str(int(a[0])), L2="%.1f" % a[1], R1=str(int(b[0])), R2="%.1f" % b[1])


def _stack(n=100):
    """Stack rows T+0..n-1. Round 7: altitude t^2/200 km (the old 0.5 t km climbed faster than
    the vehicle moved, which the plausibility rule rejects)."""
    return [_row(mt, L1=str(50 * mt), L2="%.1f" % (mt * mt / 200.0), R1="1.5") for mt in range(n)]


def _cont_rows(end=150):
    """Stack up to mt 99, then both stages (continuous with the stack) to end - 1."""
    rows = _stack()
    return rows + [_pair_row(mt) for mt in range(100, end)]


def _build(rows):
    return vehicles.build_tracks(pd.DataFrame(rows), "falcon")


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _mts(tr, name):
    return tr[name]["mt"].tolist() if name in tr else []


def _hist_rows(v1, h1, v2=9000, h2=150.0):
    # round 7: stack to T+39 only, so that the jump to the synthetic stage values at T+100 is
    # within 6 g and the stage climb rate
    rows = _stack(40)
    for mt in range(100, 150):
        rows.append(_row(mt, L1=str(v1), L2="%.1f" % h1, R1=str(v2), R2="%.1f" % h2))
    return rows


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r4_base"))
    assert rc == 0
    return _tel(out), _doc(out)


@pytest.fixture(scope="module")
def swap30_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r4_swap30")
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy() & (t >= 1000) & (t <= 1029)
    left, right = gauge & (cx < 0.3), gauge & (cx > 0.7)
    assert left.any() and right.any()
    g.loc[left, "cx"] = ["%.4f" % round(x + 0.761, 4) for x in cx[left]]
    g.loc[right, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[right]]
    return _run(_write(g, d / "swap30.glyphs.csv"), d / "out")


@pytest.fixture(scope="module")
def bothdrop_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r4_bothdrop")
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy()
    drop = gauge & (t >= 940) & (t <= 975)
    span = gauge & (t >= 976) & (t <= 1005)
    drop_left, move = span & (cx < 0.3), span & (cx > 0.7)
    assert drop.any() and drop_left.any() and move.any()
    g.loc[move, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[move]]
    return _run(_write(g[~(drop | drop_left)], d / "bothdrop.glyphs.csv"), d / "out")


# ---------------------------------------------------------------- F-N1: pipeline

def test_swap30_no_wrong_values_and_warned(swap30_run, base_run):
    rc, out = swap30_run
    base, base_doc = base_run
    assert rc in (0, 3)
    tel, doc = _tel(out), _doc(out)
    assert _wrong(tel, base, "stage1") == 0
    assert _wrong(tel, base, "stage2") == 0
    assert _boostback_keys(doc) <= _boostback_keys(base_doc)
    assert any(SWAP_TEXT in w or AMBIGUOUS_TEXT in w for w in doc["warnings"])
    s1 = _veh(tel, "stage1")
    late = s1[(s1.index >= 241) & (s1.index <= 270)
              & s1["speed_status"].isin(["read", "filled"])]
    assert not (late["speed_kmh"] > 9000).any()


def test_bothdrop_ambiguous_frames_are_warned(bothdrop_run, base_run):
    # kills q34: the ambiguous count must reach doc["warnings"]
    rc, out = bothdrop_run
    base, _ = base_run
    assert rc in (0, 3)
    doc = _doc(out)
    n_amb = _debug(out)["falcon_ambiguous_left_frames"]
    assert n_amb >= 1
    assert any(w.startswith(f"{n_amb} frames after separation") and AMBIGUOUS_TEXT in w
               for w in doc["warnings"])
    assert doc["meta"]["timebase"]["severity"] != "ok"
    assert _wrong(_tel(out), base, "stage1") == 0


def test_ng25_exits_0_and_its_flat_tail_withholds_seco(tmp_path):
    rc, out = _run(GLYPHS / "ng25.glyphs.csv", tmp_path / "ng25", site="slc40",
                   azimuth="44", name="ng25")
    assert rc == 0
    # round 9 (F1): the real SECO is withheld because the 6 samples after it that end the data
    # are flat (a possible frozen tail); see test_round3_rest.test_ng25_regression
    assert any(w["key"] == "seco" for w in _doc(out)["events_withheld"])
    # director test (round 4 regression): the stage 1 re-entry burn and the stage 2 ignition
    # leave the linear fit for a while; those frames must still be used (24 values were lost)
    warn = [w for w in _doc(out)["warnings"] if "frames after separation show one gauge pair" in w]
    assert all(int(w.split()[0]) <= 5 for w in warn)
    assert not any("swapped sides" in w for w in _doc(out)["warnings"])


# ---------------------------------------------------------------- F-N1: units

def test_default_layout_is_followed_without_ambiguity():
    tr = _build(_cont_rows())
    for mt in (100, 103, 120, 149):
        assert _at(tr["stage1"], mt)["speed_kmh"] == float(_s1(mt)[0])
        assert _at(tr["stage2"], mt)["speed_kmh"] == float(_s2(mt)[0])
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_swapped_sides_are_assigned_by_continuity():
    rows = _cont_rows() + [_pair_row(mt, swapped=True) for mt in range(150, 160)]
    rows += [_pair_row(mt) for mt in range(160, 170)]
    tr = _build(rows)
    for mt in range(150, 170):
        a, b = _at(tr["stage1"], mt), _at(tr["stage2"], mt)
        assert (a["speed_kmh"], a["alt_km"]) == pytest.approx(_s1(mt))
        assert (b["speed_kmh"], b["alt_km"]) == pytest.approx(_s2(mt))
        assert a["source_slot"] == ("R" if mt < 160 else "L")
        assert b["source_slot"] == ("L" if mt < 160 else "R")
    assert float(tr["stage1"]["speed_kmh"].max()) <= 5000.0
    assert vehicles.swapped_frames(tr) == 10
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_both_pairs_fitting_the_same_stage_are_not_used():
    v, h = _s2(150)
    row = _row(150, L1=str(v), L2="%.1f" % h, R1=str(v), R2="%.1f" % h)
    tr = _build(_cont_rows() + [row])
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1
    assert vehicles.swapped_frames(tr) == 0


def test_swapped_pair_is_used_and_the_unmatched_pair_is_not():
    v, h = _s2(150)
    tr = _build(_cont_rows() + [_row(150, L1=str(v), L2="%.1f" % h, R1="7000", R2="80.0")])
    r = _at(tr["stage2"], 150)
    assert (r["source_slot"], r["speed_kmh"]) == ("L", float(v))
    assert 150 not in _mts(tr, "stage1")
    assert vehicles.ambiguous_left_frames(tr) == 1
    assert vehicles.swapped_frames(tr) == 1


def test_both_pairs_missing_their_histories_keep_the_usual_layout():
    # director edit (round 4): p14b1 dropped both pairs here, which lost 24 real NG-25 values
    # at the stage 1 re-entry burn and the stage 2 ignition; without evidence for a swap the
    # side convention holds (a swap needs a pair that fits the other stage)
    # round 7: both pairs leave the fit tolerance but stay within 6 g of their stage (the old
    # 7000 / 3000 km/h were jumps of about 3000 km/h in 1 s and are now given to no stage)
    tr = _build(_cont_rows() + [_row(150, L1="4300", L2="60.0", R1="10300", R2="100.0")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4300.0
    assert _at(tr["stage2"], 150)["speed_kmh"] == 10300.0
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_stage1_burn_start_is_kept_when_the_right_pair_confirms_the_layout():
    # stage 1 starts to decelerate by 200 km/h per second: its pair leaves the linear
    # fit, but the right pair still fits stage 2 and nothing fits the swapped layout
    rows = _cont_rows()
    for mt in range(150, 160):
        rows.append(_pair_row(mt, s1=(4000 - 200 * (mt - 149), _s1(mt)[1])))
    tr = _build(rows)
    for mt in range(150, 160):
        assert _at(tr["stage1"], mt)["speed_kmh"] == float(4000 - 200 * (mt - 149))
        assert _at(tr["stage2"], mt)["speed_kmh"] == float(_s2(mt)[0])
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_default_layout_after_a_long_dropout():
    tr = _build(_cont_rows() + [_row(200, L1="2000", L2="70.0", R1="15000", R2="150.0")])
    assert _at(tr["stage1"], 200)["speed_kmh"] == 2000.0
    assert _at(tr["stage2"], 200)["speed_kmh"] == 15000.0
    assert vehicles.ambiguous_left_frames(tr) == 0
    assert vehicles.swapped_frames(tr) == 0


def test_right_only_pair_fitting_stage1_is_not_given_to_stage2():
    # stage 2 has no reading for 27 s; a right-only pair that continues stage 1 must
    # not fall back to the default side
    rows = _cont_rows()
    for mt in range(150, 176):
        v, h = _s1(mt)
        rows.append(_row(mt, L1=str(v), L2="%.1f" % h))
    v, h = _s1(176)
    rows.append(_row(176, R1=str(v), R2="%.1f" % h))
    tr = _build(rows)
    assert _at(tr["stage1"], 176)["speed_kmh"] == float(v)
    assert 176 not in _mts(tr, "stage2")
    assert vehicles.swapped_frames(tr) == 1


def test_left_speed_above_stage1_max_with_right_pair_is_never_stage1():
    v, h = _s2(150)
    tr = _build(_cont_rows() + [_row(150, L1="15000", L2="60.0", R1=str(v), R2="%.1f" % h)])
    assert 150 not in _mts(tr, "stage1")
    assert _at(tr["stage2"], 150)["speed_kmh"] == float(v)
    assert vehicles.ambiguous_left_frames(tr) == 1


def test_post_meco_rise_flags_a_rise_starting_30_s_after_meco():
    # kills q31: with POST_MECO_SKIP_S = 200 no sample is late enough and None comes back
    meco_t = 150.0
    mt = np.arange(0, 301, dtype=float)
    v = np.empty_like(mt)
    up = mt <= 150
    flat = (mt > 150) & (mt <= 180)
    rise = (mt > 180) & (mt <= 210)
    fall = mt > 210
    v[up] = 8000.0 * mt[up] / 150.0
    v[flat] = 8000.0
    v[rise] = 8000.0 + 3500.0 * (mt[rise] - 180.0) / 30.0
    v[fall] = 11500.0 - 9500.0 * (mt[fall] - 210.0) / 90.0
    track = pd.DataFrame({"mt": mt, "speed_kmh": v})
    got = vehicles.post_meco_rise(track, meco_t=meco_t)
    assert got is not None
    assert got == pytest.approx(3500.0)
    assert got > vehicles.POST_MECO_RISE_KMH


def test_left_only_pair_above_stage1_max_goes_to_stage2_despite_stage1_continuity():
    # kills p17: with STAGE1_MAX_KMH = 20000 the pair continues stage 1 and is given to it.
    # Round 7: stage 2 at 15100 km/h (15000 continues it; the old 20000 made 15000 a 6 g
    # violation for stage 2) and the stack ends at T+29 so that the jump at T+100 is possible
    rows = _stack(30)
    for mt in range(100, 150):
        v1 = int(round(5000 + 9990 * (mt - 100) / 49))
        rows.append(_row(mt, L1=str(v1), L2="100.0", R1="15100", R2="100.0"))
    rows.append(_row(150, L1="15000", L2="100.0"))
    tr = _build(rows)
    assert 15000 > vehicles.STAGE1_MAX_KMH
    assert 150 not in _mts(tr, "stage1")
    assert 150 in _mts(tr, "stage2")
    assert _at(tr["stage2"], 150)["speed_kmh"] == 15000.0
    if "stage1" in tr and len(tr["stage1"]):
        late = tr["stage1"][tr["stage1"]["mt"] >= 150]
        assert not (late["speed_kmh"] > vehicles.STAGE1_MAX_KMH).any()





# Director-written (Grok Bot), round 5: kills red team mutant b07. A pair that fits both
# stages carries no layout evidence; the other pair alone then decides the layout.
def test_pair_fitting_both_stages_is_neutral_and_other_pair_decides():
    from flightreplay.vehicles import _pair_layout
    # left fits both stages, right fits only stage 1: swapped layout from the right pair
    assert _pair_layout(1, 1, 1, -1, False) == (2, 1)
    # left fits both, right fits only stage 2: default layout
    assert _pair_layout(1, 1, -1, 1, False) == (1, 2)
    # right fits both, left fits only stage 2: swapped
    assert _pair_layout(-1, 1, 1, 1, False) == (2, 1)

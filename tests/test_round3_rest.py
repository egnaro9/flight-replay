"""Round 3 tests (rest): Falcon stage assignment from each stage's own history,
the post-MECO rise check, bundle input errors and the Max Q start-of-data rule.
No footage needed."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, physics, vehicles

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
AMBIGUOUS_TEXT = "show one gauge pair that matches neither stage or both; not used"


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


def _s2left(lo, hi, path):
    """Stage 2 shown alone on the left for video t lo..hi; booster telemetry dropped."""
    g, t, cx = _glyphs()
    gauge = (g["kind"] == "gauge").to_numpy() & (t >= lo) & (t <= hi)
    drop = gauge & (cx < 0.3)
    move = gauge & (cx > 0.7)
    assert drop.any() and move.any()
    g.loc[move, "cx"] = ["%.4f" % round(x - 0.761, 4) for x in cx[move]]
    return _write(g[~drop], path)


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


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def _stack_rows():
    """Combined stack T+0..39 (round 7: physically possible climb, t^2/200 km at 50 t km/h,
    and a 60 s break before the T+100 layout so that the jump to the synthetic post-separation
    values is within 6 g; the old rows climbed faster than the vehicle moved and jumped by
    4000 km/h in 1 s at separation, which the plausibility rule now rejects)."""
    return [_row(mt, L1=str(50 * mt), L2="%.1f" % (mt * mt / 200.0), R1="1.5") for mt in range(40)]


def _falcon_rows():
    rows = _stack_rows()
    rows += [_row(mt, L1=str(5000 - 20 * (mt - 100)), L2="%.1f" % (50 + 0.2 * (mt - 100)),
                  R1=str(5000 + 100 * (mt - 100)), R2=str(mt - 50)) for mt in range(100, 150)]
    return rows                                  # separation at 100, last stage 2 speed 9900


def _falcon(extra):
    return vehicles.build_tracks(pd.DataFrame(_falcon_rows() + extra), "falcon")


def _hist_rows(v1, h1, rate1=0, v2=9000, h2=150.0, patch=None):
    """Separation at 100; for mt 100..149 stage 1 (left) has speed v1 + rate1 * (mt - 150)
    and altitude h1, stage 2 (right) has constant speed v2 and altitude h2. patch
    replaces single left speeds: {mt: text}."""
    rows = _stack_rows()
    for mt in range(100, 150):
        s = str(v1 + rate1 * (mt - 150))
        rows.append(_row(mt, L1=(patch or {}).get(mt, s), L2="%.1f" % h1,
                         R1=str(v2), R2="%.1f" % h2))
    return rows


def _build(rows):
    return vehicles.build_tracks(pd.DataFrame(rows), "falcon")


def _mts(tr, name):
    return tr[name]["mt"].tolist() if name in tr else []


# ---------------------------------------------------------------- pipeline fixtures

@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r3_base"))
    assert rc == 0
    return _tel(out), _doc(out)


@pytest.fixture(scope="module", params=[(1000, 1049), (930, 1289)], ids=["50s", "360s"])
def s2left_run(request, tmp_path_factory):
    d = tmp_path_factory.mktemp("r3_s2left")
    lo, hi = request.param
    csv = _s2left(lo, hi, d / "s2left.glyphs.csv")
    rc, out = _run(csv, d / "out")
    return (lo, hi), rc, out


@pytest.fixture(scope="module")
def rblank_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("r3_rblank")
    g, t, cx = _glyphs()
    drop = (g["kind"] == "gauge").to_numpy() & (cx > 0.7) & (t >= 930) & (t <= 939)
    assert drop.any()
    csv = _write(g[~drop], d / "rblank.glyphs.csv")
    return _run(csv, d / "out")


@pytest.fixture(scope="module")
def ng25_run(tmp_path_factory):
    return _run(GLYPHS / "ng25.glyphs.csv", tmp_path_factory.mktemp("r3_ng25"),
                site="slc40", azimuth="44", name="ng25")


# ---------------------------------------------------------------- FIX 1: pipeline

def test_s2left_stage2_alone_on_left_never_reaches_stage1(s2left_run, base_run):
    (lo, hi), rc, out = s2left_run
    base, base_doc = base_run
    assert rc in (0, 3)
    tel, doc = _tel(out), _doc(out)
    assert _wrong(tel, base, "stage1") == 0
    s1 = _veh(tel, "stage1")
    late = s1[(s1.index > 200) & s1["speed_status"].isin(["read", "filled"])]
    assert not (late["speed_kmh"] > 9000).any()
    assert _boostback_keys(doc) <= _boostback_keys(base_doc)
    n_amb = _debug(out)["falcon_ambiguous_left_frames"]
    if n_amb:
        assert any(w.startswith(f"{n_amb} frames after separation") and AMBIGUOUS_TEXT in w
                   for w in doc["warnings"])
    else:
        assert not any(AMBIGUOUS_TEXT in w for w in doc["warnings"])


@pytest.mark.parametrize("s2left_run", [(1000, 1049)], indirect=True, ids=["50s"])
def test_s2left_50_s_span_is_followed_on_stage2(s2left_run, base_run):
    (lo, hi), rc, out = s2left_run
    assert (lo, hi) == (1000, 1049)
    base, _ = base_run
    s2, b2 = _veh(_tel(out), "stage2"), _veh(base, "stage2")
    n = 0
    for t in range(250, 286):
        if t not in b2.index or b2.loc[t, "speed_status"] != "read":
            continue
        n += 1
        assert t in s2.index
        assert s2.loc[t, "speed_status"] == "read"
        assert s2.loc[t, "speed_kmh"] == pytest.approx(b2.loc[t, "speed_kmh"], rel=0.01)
    assert n >= 30


def test_rblank_left_pair_stays_on_stage1(rblank_run, base_run):
    rc, out = rblank_run
    assert rc == 0
    tel = _tel(out)
    base, _ = base_run
    s1, b1 = _veh(tel, "stage1"), _veh(base, "stage1")
    for t in range(171, 181):
        assert s1.loc[t, "speed_status"] == "read"
        assert s1.loc[t, "speed_kmh"] == pytest.approx(b1.loc[t, "speed_kmh"], rel=0.01)
    s2 = _veh(tel, "stage2")
    s2 = s2[(s2.index >= 171) & (s2.index <= 180)]
    assert not (s2["speed_status"] == "read").any()
    assert not (s2["alt_status"] == "read").any()


def test_ng25_regression(ng25_run):
    rc, out = ng25_run
    assert rc == 0
    # round 9 (F1): ng25's real SECO (T+518) is followed by 6 flat samples that end the data
    # (T+520 to 525), indistinguishable from a frozen tail, so it is withheld (fail closed)
    assert not any(e["key"] == "seco" for e in _doc(out)["events"])
    assert any(w["key"] == "seco" for w in _doc(out)["events_withheld"])
    assert any(w.startswith("stage2: 6 samples (T+520 to T+525) are implausibly still") for w in _doc(out)["warnings"])
    s1 = _veh(_tel(out), "stage1")
    assert float(s1["speed_kmh"].max()) < 9000


# ---------------------------------------------------------------- FIX 1: units

def test_left_fit_constants():
    assert vehicles.LEFT_FIT_ABS_KMH == 30
    assert vehicles.LEFT_FIT_JITTER_S == 1.0
    assert vehicles.LEFT_FIT_REL == 0.005
    assert vehicles.LEFT_FIT_ABS_KM == 0.3
    assert vehicles.LEFT_HIST_N == 6
    assert vehicles.LEFT_HIST_S == 20
    assert vehicles.POST_MECO_RISE_KMH == 3000
    assert vehicles.STAGE1_MAX_KMH == 12000


def test_left_pair_continuing_stage2_goes_to_stage2():
    tr = _falcon([_row(150, L1="10000", L2="100"), _row(151, L1="10100", L2="101")])
    for mt, v, h in ((150, 10000.0, 100.0), (151, 10100.0, 101.0)):
        r = _at(tr["stage2"], mt)
        assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", v, h)
    assert tr["stage1"]["mt"].max() == 149
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_continuing_stage1_goes_to_stage1():
    tr = _falcon([_row(150, L1="4000", L2="60.0"), _row(151, L1="3980", L2="60.2")])
    assert _at(tr["stage1"], 150)["speed_kmh"] == 4000.0
    assert _at(tr["stage1"], 151)["speed_kmh"] == 3980.0
    assert tr["stage2"]["mt"].max() == 149
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_matching_both_stages_goes_to_neither():
    rows = _hist_rows(4000, 60.0, v2=4020, h2=60.2) + [_row(150, L1="4010", L2="60.1")]
    tr = _build(rows)
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1


def test_left_pair_matching_neither_stage_goes_to_neither():
    tr = _falcon([_row(150, L1="7000", L2="80.0")])
    assert 150 not in _mts(tr, "stage1") and 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 1


@pytest.mark.parametrize("v1,rate1,dv,dh,fits", [
    (2000, 0, 39, 0.0, True), (2000, 0, 41, 0.0, False),      # 30 + 0.005 * 2000 = 40
    (4000, 0, 49, 0.0, True), (4000, 0, 51, 0.0, False),      # 30 + 0.005 * 4000 = 50
    (4000, -20, 69, 0.0, True), (4000, -20, 71, 0.0, False),  # plus 1.0 s * 20 km/h per s
    (4000, 0, 0, 0.3, True), (4000, 0, 0, 0.5, False)])       # 0.3 + 0.005 * 20 km = 0.4
def test_left_fit_tolerances(v1, rate1, dv, dh, fits):
    rows = _hist_rows(v1, 20.0, rate1) + [_row(150, L1=str(v1 + dv), L2="%.1f" % (20.0 + dh))]
    tr = _build(rows)
    assert 150 not in _mts(tr, "stage2")
    assert (150 in _mts(tr, "stage1")) == fits
    assert vehicles.ambiguous_left_frames(tr) == (0 if fits else 1)
    if fits:
        assert _at(tr["stage1"], 150)["speed_kmh"] == float(v1 + dv)


@pytest.mark.parametrize("mt,fits", [(169, True), (170, False)])
def test_left_history_window_is_20_s(mt, fits):
    tr = _build(_hist_rows(4000, 60.0) + [_row(mt, L1="4000", L2="60.0")])
    assert (mt in _mts(tr, "stage1")) == fits
    assert mt not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == (0 if fits else 1)


def test_left_history_uses_last_6_readings():
    # stage 1 reads 4400 at mt 144 and 4000 otherwise (round 7: the old 4700 spike is beyond
    # 6 g and is now rejected). A fit over exactly the last 6 readings (144..149) predicts
    # 3867 at mt 150 with a tolerance of 106 km/h; over 5 readings it predicts 4000
    # (tolerance 50), over 7 it predicts 3943 (tolerance 78): only 6 accept 3800.
    rows = _hist_rows(4000, 60.0, patch={144: "4400"}) + [_row(150, L1="3800", L2="60.0")]
    tr = _build(rows)
    assert _at(tr["stage1"], 150)["speed_kmh"] == 3800.0
    assert vehicles.ambiguous_left_frames(tr) == 0


def test_left_pair_above_stage1_max_is_stage2_without_history():
    tr = _build(_hist_rows(4000, 60.0) + [_row(300, L1="26000", L2="200")])
    r = _at(tr["stage2"], 300)
    assert (r["source_slot"], r["speed_kmh"]) == ("L", 26000.0)
    assert 300 not in _mts(tr, "stage1")
    assert vehicles.ambiguous_left_frames(tr) == 0


def _post_meco_track(rise):
    mt = np.arange(0, 401)
    v = np.interp(mt, [0, 150, 250, 400], [0.0, 8000.0, 6000.0, 8000.0 + rise])
    return pd.DataFrame({"mt": mt, "speed_kmh": v})


@pytest.mark.parametrize("meco_t", [None, 150])
def test_post_meco_rise_check(meco_t):
    w = vehicles.family_warnings("falcon", tracks={"stage1": _post_meco_track(3500.0)},
                                 meco_t=meco_t)
    assert len(w) == 1
    assert "stage 1 speed rises by 3500 km/h after MECO" in w[0]
    assert "stage assignment is probably wrong" in w[0]
    assert vehicles.family_warnings("falcon", tracks={"stage1": _post_meco_track(2500.0)},
                                    meco_t=meco_t) == []


def test_post_meco_rise_check_is_falcon_only():
    w = vehicles.family_warnings("starship", tracks={"booster": _post_meco_track(1500.0)})
    assert w == []


# ---------------------------------------------------------------- FIX 2: bundle

@pytest.mark.parametrize("text", ["not json", '{"meta": {}}', '{"events": []}', "[1, 2]"])
def test_bundle_malformed_telemetry_returns_2(tmp_path, capsys, text):
    run = tmp_path / "run"
    run.mkdir()
    (run / "telemetry.json").write_text(text, encoding="utf-8")
    dest = tmp_path / "dest"
    rc = cli.main(["bundle", str(run), "-o", str(dest)])
    err = capsys.readouterr().err
    assert rc == 2
    assert err.startswith("error: ")
    assert str(run / "telemetry.json") in err
    assert "not a flightreplay telemetry.json (" in err
    assert "Traceback" not in err
    assert not dest.exists()


def test_bundle_good_then_malformed_writes_nothing(tmp_path, capsys):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    (good / "telemetry.json").write_text(
        json.dumps({"meta": {"name": "a", "title": "A", "family": "falcon"}, "vehicles": {}, "events": []}),
        encoding="utf-8")   # round 4: data keys are required
    (bad / "telemetry.json").write_text("not json", encoding="utf-8")
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(good), str(bad), "-o", str(dest)]) == 2
    assert "not a flightreplay telemetry.json" in capsys.readouterr().err
    assert not dest.exists()
    assert cli.main(["bundle", str(good), "-o", str(dest)]) == 0
    assert (dest / "a.json").is_file() and (dest / "index.json").is_file()


# ---------------------------------------------------------------- FIX 3: Max Q

def _q_track(q):
    mt = np.arange(80, 80 + len(q))
    return pd.DataFrame({"mt": mt, "speed_kmh": 3000.0 + 10.0 * (mt - 80),
                         "alt_km": 20.0 + 0.2 * (mt - 80), "q_kpa": np.asarray(q, float),
                         "proper_g": 1.0, "accel_g": 0.5,
                         "speed_status": "read", "alt_status": "read"})


def test_max_q_not_emitted_when_window_touches_start_of_data():
    ev = physics.events({"stage1": _q_track(np.linspace(30.0, 1.0, 121))}, "falcon")
    assert not any(e["key"] == "max_q" for e in ev)


def test_max_q_emitted_when_peak_is_inside_the_data():
    q = 30.0 - 0.02 * (np.arange(121) - 30.0) ** 2
    ev = physics.events({"stage1": _q_track(q)}, "falcon")
    e = next(e for e in ev if e["key"] == "max_q")
    assert e["window"][0] > 80 and e["window"][0] <= 110 <= e["window"][1]
    assert "first q sample" in e["method"]


def test_f9b_base_run_still_has_max_q(base_run):
    _, doc = base_run
    assert any(e["key"] == "max_q" and e["value"] is not None for e in doc["events"])


def test_left_pair_at_10000_continuing_stage1_stays_stage1():
    # director test (round 3, kills mutant v10): a stage 1 speed of 10,000 km/h, below
    # the 12,000 km/h hard limit, is assigned by continuity, not by speed
    # round 7: stage 2 at 12,000 km/h (the old 20,000 was a jump beyond 6 g from the stack)
    rows = _hist_rows(10000, 60.0, v2=12000, h2=150.0) + [_row(150, L1="10000", L2="60.0")]
    tr = _build(rows)
    assert _at(tr["stage1"], 150)["speed_kmh"] == 10000.0
    assert 150 not in _mts(tr, "stage2")
    assert vehicles.ambiguous_left_frames(tr) == 0

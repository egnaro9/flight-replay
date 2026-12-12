import numpy as np
import pandas as pd
import pytest

from flightreplay import readings, timebase, vehicles


# ---------------------------------------------------------------- vehicles

def _row(mt, L1=None, L2=None, R1=None, R2=None, cinema=False):
    return dict(mt=mt, L1=L1, L2=L2, R1=R1, R2=R2, R2_present=R2 is not None, cinema=cinema)


def falcon_frame():
    rows = []
    for mt in range(0, 100):
        # round 7: altitude t^2/200 km climbs at most t/100 km/s, below the speed 50 t km/h
        # (the old 0.5 t km climbed faster than the vehicle moved and is now rejected)
        rows.append(_row(mt, L1=str(50 * mt), L2="%.1f" % (mt * mt / 200.0), R1="1.5"))
    for mt in range(100, 150):
        k = mt - 100
        rows.append(_row(mt, L1=str(5000 - 20 * k), L2="%.1f" % (50 + 0.2 * k),
                         R1=str(5000 + 100 * k), R2=str(50 + k)))
    for mt in range(150, 160):
        k = mt - 150
        rows.append(_row(mt, L1=str(10000 + 100 * k), R1=str(100 + k), cinema=True))
    return pd.DataFrame(rows)


def starship_frame():
    rows = []
    for mt in range(0, 60):
        # round 7: physically possible climb (t^2/100 km, at most t/50 km/s at 100 t km/h)
        rows.append(_row(mt, R1=str(100 * mt), R2="%.1f" % (mt * mt / 100.0)))
    for mt in range(60, 100):
        k = mt - 60
        rows.append(_row(mt, L1=str(6000 - 50 * k), L2="%.1f" % (30 - 0.1 * k), R1=str(100 * mt)))
    for mt in range(100, 120):
        rows.append(_row(mt, L1=str(100 * mt), L2=str(mt)))
    return pd.DataFrame(rows)


def _at(track, mt):
    sel = track[track["mt"] == mt]
    assert len(sel) == 1
    return sel.iloc[0]


def test_detect_family_falcon_and_starship():
    assert vehicles.detect_family(falcon_frame()) == "falcon"
    assert vehicles.detect_family(starship_frame()) == "starship"


def test_detect_family_without_gauges_raises():
    df = pd.DataFrame([_row(mt) for mt in range(0, 30)])
    with pytest.raises(ValueError, match="family"):
        vehicles.detect_family(df)


def test_build_tracks_rejects_bad_family_and_missing_mt():
    with pytest.raises(ValueError):
        vehicles.build_tracks(falcon_frame(), "saturn")
    with pytest.raises(ValueError, match="mt"):
        vehicles.build_tracks(falcon_frame().drop(columns=["mt"]), "falcon")


def test_falcon_stage1_track():
    tr = vehicles.build_tracks(falcon_frame(), "falcon")
    assert set(tr) == {"stage1", "stage2"}
    s1 = tr["stage1"]
    assert s1.attrs["stage_sep"] == 100
    assert s1["mt"].tolist() == list(range(150))
    assert set(s1["source_slot"]) == {"L"}
    assert _at(s1, 10)["speed_kmh"] == 500.0
    assert _at(s1, 10)["alt_km"] == 0.5
    assert _at(s1, 10)["g_overlay"] == 1.5
    assert _at(s1, 120)["speed_kmh"] == 4600.0
    assert _at(s1, 120)["alt_km"] == pytest.approx(54.0)
    assert np.isnan(_at(s1, 120)["g_overlay"])


def test_falcon_stage2_track_slots_and_values():
    s2 = vehicles.build_tracks(falcon_frame(), "falcon")["stage2"]
    assert s2.attrs["stage_sep"] == 100
    assert s2["mt"].tolist() == list(range(160))
    counts = s2["source_slot"].value_counts().to_dict()
    assert counts == {"stack": 100, "R": 50, "cinema": 10}
    a = _at(s2, 50)
    assert (a["source_slot"], a["speed_kmh"], a["alt_km"]) == ("stack", 2500.0, 12.5)
    b = _at(s2, 120)
    assert (b["source_slot"], b["speed_kmh"], b["alt_km"]) == ("R", 7000.0, 70.0)
    c = _at(s2, 155)
    assert (c["source_slot"], c["speed_kmh"], c["alt_km"]) == ("cinema", 10500.0, 105.0)
    assert (s2.loc[s2["mt"] < 100, "source_slot"] == vehicles.STACK_SLOT).all()


def test_falcon_single_integer_r1_is_not_a_separation():
    df = falcon_frame()
    df = df[df["mt"] <= 50].copy()
    i = df.index[df["mt"] == 20][0]
    df.loc[i, "R1"] = "3"
    df.loc[i, "R2"] = "7"
    df.loc[i, "R2_present"] = True
    tr = vehicles.build_tracks(df, "falcon")
    assert set(tr) == {"stage1"}
    assert tr["stage1"].attrs["stage_sep"] is None
    assert np.isnan(_at(tr["stage1"], 20)["g_overlay"])
    assert _at(tr["stage1"], 21)["g_overlay"] == 1.5


def test_build_tracks_ignores_negative_mt_and_keeps_first_duplicate():
    df = falcon_frame()
    df = df[df["mt"] <= 50]
    extra = pd.DataFrame([_row(-5, L1="77", L2="7.0"), _row(10, L1="9999", L2="99.0")])
    s1 = vehicles.build_tracks(pd.concat([df, extra], ignore_index=True), "falcon")["stage1"]
    assert s1["mt"].min() == 0
    assert len(s1) == 51
    assert _at(s1, 10)["speed_kmh"] == 500.0


def test_starship_booster_track():
    tr = vehicles.build_tracks(starship_frame(), "starship")
    assert set(tr) == {"booster", "ship"}
    b = tr["booster"]
    assert b.attrs["stage_sep"] == 60
    assert b["mt"].tolist() == list(range(100))
    assert (b.loc[b["mt"] < 60, "source_slot"] == "stack").all()
    assert (b.loc[b["mt"] >= 60, "source_slot"] == "L").all()
    assert _at(b, 30)["speed_kmh"] == 3000.0
    assert _at(b, 30)["alt_km"] == 9.0
    assert _at(b, 80)["speed_kmh"] == 5000.0
    assert _at(b, 80)["alt_km"] == pytest.approx(28.0)
    assert b["g_overlay"].isna().all()


def test_starship_ship_track():
    s = vehicles.build_tracks(starship_frame(), "starship")["ship"]
    assert s.attrs["stage_sep"] == 60
    assert s["mt"].tolist() == list(range(120))
    counts = s["source_slot"].value_counts().to_dict()
    assert counts == {"stack": 60, "R": 40, "L": 20}
    assert _at(s, 30)["speed_kmh"] == 3000.0 and _at(s, 30)["alt_km"] == 9.0
    assert _at(s, 80)["speed_kmh"] == 8000.0 and np.isnan(_at(s, 80)["alt_km"])
    assert _at(s, 110)["source_slot"] == "L"
    assert _at(s, 110)["speed_kmh"] == 11000.0 and _at(s, 110)["alt_km"] == 110.0


def test_starship_discontinuous_left_reading_goes_to_no_stage():
    # round 7 (rule 4): the reading fits neither the ship nor the booster, whose last own reading
    # is 21 s old, so it is given to no stage and its second is tainted (it used to go to the
    # booster by elimination)
    df = pd.concat([starship_frame(), pd.DataFrame([_row(120, L1="3000", L2="20.0")])],
                   ignore_index=True)
    tr = vehicles.build_tracks(df, "starship")
    assert 120 not in tr["ship"]["mt"].tolist() or np.isnan(_at(tr["ship"], 120)["speed_kmh"])
    assert 120 not in tr["booster"]["mt"].tolist() or np.isnan(_at(tr["booster"], 120)["speed_kmh"])
    assert 120 in tr["booster"].attrs["tainted_t"]


@pytest.mark.parametrize("raw,expected", [
    ("1234", 1234.0), (" 12.3 ", 12.3), (7, 7.0), (2.5, 2.5),
    ("1.2.3", None), ("abc", None), (None, None), (True, None), (float("inf"), None), ("", None),
])
def test_parse_number(raw, expected):
    got = vehicles.parse_number(raw)
    if expected is None:
        assert np.isnan(got)
    else:
        assert got == expected


# ---------------------------------------------------------------- timebase

def _clock_frame(off):
    t = np.arange(off - 150, off + 150)
    ca = np.abs(t - off).astype(float)
    for k in (50, 60, 70):                       # wrong clock reads
        ca[t == off + k] = 9999.0
    rep = (t >= off + 100) & (t < off + 110)     # replay: clock shows T+10..19 again
    ca[rep] = np.arange(10, 20)
    df = pd.DataFrame({"t": t, "clock_abs": ca})
    blank = pd.DataFrame({"t": np.arange(off + 150, off + 155), "clock_abs": np.nan})
    return pd.concat([df, blank], ignore_index=True)


@pytest.mark.parametrize("off", [250, 1234, 4000])
def test_fit_offset_recovers_known_offset(off):
    offset, info = timebase.fit_offset(_clock_frame(off))
    assert offset == float(off)
    assert info["offset"] == float(off)
    assert info["mode"] == float(off)
    assert info["mode_count"] == 137
    assert info["n_plus"] == 137
    assert info["n_minus"] == 151
    assert info["n_clock"] == 300
    assert info["n_strips"] == 305
    assert info["n_disagree"] == 12


def test_fit_offset_fractional_true_offset_within_half_second():
    t = np.arange(251, 400)
    df = pd.DataFrame({"t": t, "clock_abs": np.round(np.abs(t - 250.4))})
    offset, info = timebase.fit_offset(df)
    assert abs(offset - 250.4) <= 0.5
    assert info["n_plus"] == len(t)


def test_fit_offset_without_clock_raises():
    df = pd.DataFrame({"t": [1, 2, 3], "clock_abs": [np.nan, np.nan, np.nan]})
    with pytest.raises(ValueError, match="clock"):
        timebase.fit_offset(df)


@pytest.mark.parametrize("offset", [100.0, 100.3])
def test_add_mission_time(offset):
    df = pd.DataFrame({"t": [90, 100, 105, 110, 120],
                       "clock_abs": [10.0, 0.0, 5.0, np.nan, 77.0]})
    out = timebase.add_mission_time(df, offset)
    assert out["mt"].tolist() == [-10, 0, 5, 10, 20]
    assert out["clock_ok"].tolist() == [True, True, True, True, False]
    assert "mt" not in df.columns
    assert np.issubdtype(out["mt"].dtype, np.integer)


# ---------------------------------------------------------------- readings

def _g(t, kind, cx, cy, text, value=np.nan, score=0.97, n=3):
    return dict(t=t, kind=kind, cx=cx, cy=cy, text=text, value=value, min_score=score,
                n_glyphs=n, x=0, y=0, w=10, h=28)


def _groups():
    rows = [
        _g(10, "clock", 0.5055, 0.61, "000021", 21.0, n=6),
        _g(10, "gauge", 0.0703, 0.614, "1234", 1234.0, score=0.95, n=4),
        _g(10, "gauge", 0.1573, 0.612, "12.3", 12.3),
        _g(10, "gauge", 0.8313, 0.614, "1.5", 1.5),
        _g(10, "gauge", 0.0703, 0.11, "9", 9.0, n=1),            # outside the gauge row
        _g(11, "clock", 0.5055, 0.61, "010203", np.nan, n=6),
        _g(11, "gauge", 0.0703, 0.614, "5000", 5000.0),
        _g(11, "gauge", 0.1573, 0.612, "50.0", 50.0),
        _g(11, "gauge", 0.8313, 0.614, "6000", 6000.0),
        _g(11, "gauge", 0.92, 0.614, "80", 80.0, score=0.9, n=2),
        _g(12, "clock", 0.5055, 0.61, None, np.nan, n=6),
        _g(12, "gauge", 0.40, 0.61, "20000", 20000.0, score=0.93),
        _g(12, "gauge", 0.60, 0.61, "200", 200.0, score=0.94),
        _g(13, "gauge", 0.40, 0.61, "4321", 4321.0),
        _g(14, "clock", 0.5055, 0.61, "12345", np.nan, n=5),
        _g(14, "gauge", 0.06, 0.61, None, np.nan, score=0.3, n=4),
        _g(14, "gauge", 0.08, 0.61, "777", 777.0, score=0.91, n=3),
        _g(15, "gauge", 0.0703, 0.61, "None", np.nan, score=0.2),
    ]
    return pd.DataFrame(rows)


def _r(df, t):
    return df[df["t"] == t].iloc[0]


def test_assemble_one_row_per_strip_sorted():
    out = readings.assemble(_groups())
    assert out["t"].tolist() == [10, 11, 12, 13, 14, 15]
    for col in ("L1", "L2", "R1", "R2", "L1_present", "R2_present", "L1_score", "cinema",
                "clock_txt", "clock_signed", "clock_abs"):
        assert col in out.columns


def test_assemble_slots_by_position():
    out = readings.assemble(_groups())
    a = _r(out, 10)
    assert (a["L1"], a["L2"], a["R1"]) == ("1234", "12.3", "1.5")
    assert pd.isna(a["R2"]) and not bool(a["R2_present"])
    assert bool(a["L1_present"]) and bool(a["L2_present"]) and bool(a["R1_present"])
    assert a["L1_score"] == pytest.approx(0.95)
    assert not bool(a["cinema"])
    b = _r(out, 11)
    assert (b["L1"], b["L2"], b["R1"], b["R2"]) == ("5000", "50.0", "6000", "80")
    assert bool(b["R2_present"]) and b["R2_score"] == pytest.approx(0.9)


def test_assemble_clock_parsing():
    out = readings.assemble(_groups())
    assert _r(out, 10)["clock_txt"] == "000021"
    assert _r(out, 10)["clock_abs"] == 21
    assert _r(out, 10)["clock_signed"] == 21.0
    assert _r(out, 11)["clock_abs"] == 3723
    assert np.isnan(_r(out, 11)["clock_signed"])
    for t in (12, 13, 14):
        assert np.isnan(_r(out, t)["clock_abs"])


def test_assemble_cinema_flag():
    out = readings.assemble(_groups())
    c = _r(out, 12)
    assert bool(c["cinema"])
    assert (c["L1"], c["R1"]) == ("20000", "200")
    assert c["L1_score"] == pytest.approx(0.93) and c["R1_score"] == pytest.approx(0.94)
    d = _r(out, 13)
    assert not bool(d["cinema"])
    assert d["L1"] == "4321" and bool(d["L1_present"]) and not bool(d["R1_present"])
    assert out["cinema"].sum() == 1


def test_assemble_prefers_readable_group_and_keeps_unreadable_as_present():
    out = readings.assemble(_groups())
    e = _r(out, 14)
    assert e["L1"] == "777" and e["L1_score"] == pytest.approx(0.91)
    f = _r(out, 15)
    assert pd.isna(f["L1"]) and bool(f["L1_present"]) and not bool(f["cinema"])


def test_assemble_from_csv_path(tmp_path):
    p = tmp_path / "g.csv"
    _groups().to_csv(p, index=False)
    out = readings.assemble(str(p))
    assert out["t"].tolist() == [10, 11, 12, 13, 14, 15]
    assert _r(out, 10)["clock_txt"] == "000021"
    assert _r(out, 10)["L1"] == "1234"
    assert _r(out, 11)["clock_abs"] == 3723
    assert bool(_r(out, 12)["cinema"])

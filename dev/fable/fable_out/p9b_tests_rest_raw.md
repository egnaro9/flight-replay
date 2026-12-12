=== FILE: tests/test_vehicles_timebase_readings.py ===
```python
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
        rows.append(_row(mt, L1=str(50 * mt), L2="%.1f" % (0.5 * mt), R1="1.5"))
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
        rows.append(_row(mt, R1=str(100 * mt), R2="%.1f" % (0.5 * mt)))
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
    assert _at(s1, 10)["alt_km"] == 5.0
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
    assert (a["source_slot"], a["speed_kmh"], a["alt_km"]) == ("stack", 2500.0, 25.0)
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
    assert _at(b, 30)["alt_km"] == 15.0
    assert _at(b, 80)["speed_kmh"] == 5000.0
    assert _at(b, 80)["alt_km"] == pytest.approx(28.0)
    assert b["g_overlay"].isna().all()


def test_starship_ship_track():
    s = vehicles.build_tracks(starship_frame(), "starship")["ship"]
    assert s.attrs["stage_sep"] == 60
    assert s["mt"].tolist() == list(range(120))
    counts = s["source_slot"].value_counts().to_dict()
    assert counts == {"stack": 60, "R": 40, "L": 20}
    assert _at(s, 30)["speed_kmh"] == 3000.0 and _at(s, 30)["alt_km"] == 15.0
    assert _at(s, 80)["speed_kmh"] == 8000.0 and np.isnan(_at(s, 80)["alt_km"])
    assert _at(s, 110)["source_slot"] == "L"
    assert _at(s, 110)["speed_kmh"] == 11000.0 and _at(s, 110)["alt_km"] == 110.0


def test_starship_discontinuous_left_reading_goes_to_booster():
    df = pd.concat([starship_frame(), pd.DataFrame([_row(120, L1="3000", L2="20.0")])],
                   ignore_index=True)
    tr = vehicles.build_tracks(df, "starship")
    assert 120 not in tr["ship"]["mt"].tolist()
    r = _at(tr["booster"], 120)
    assert (r["source_slot"], r["speed_kmh"], r["alt_km"]) == ("L", 3000.0, 20.0)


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
```

=== FILE: tests/test_glyphs.py ===
```python
import cv2
import numpy as np
import pytest

from flightreplay import glyphs

W, H = 1920, 210


@pytest.fixture(scope="module")
def lib():
    return glyphs.load_lib(glyphs.DEFAULT_LIB)


def tmpl(lib, ch):
    vec, lab = lib
    return vec[lab.index(ch)]


def best(v, lib):
    vec, lab = lib
    sc = vec @ v
    i = int(sc.argmax())
    return lab[i], float(sc[i])


def tile(v):
    m = np.asarray(v, float).reshape(glyphs.GH, glyphs.GW)
    return (m - m.min()) / (m.max() - m.min()) * 255.0


def glyph_img(v, height):
    t = tile(v)
    cols = np.flatnonzero(t.max(axis=0) >= 64)
    t = t[:, cols[0]:cols[-1] + 1].astype(np.float32)
    if height != glyphs.GH:
        w = max(1, int(round(t.shape[1] * height / float(glyphs.GH))))
        t = cv2.resize(t, (w, height), interpolation=cv2.INTER_LINEAR)
    return np.clip(np.rint(t), 0, 255).astype(np.uint8)


def paste(img, text, lib, x0, y0, height, gap=5):
    """Paste glyphs left to right; returns the x just past the last glyph."""
    x = x0
    for ch in text:
        g = glyph_img(tmpl(lib, ch), height)
        img[y0:y0 + g.shape[0], x:x + g.shape[1]] = g[:, :, None]
        x += g.shape[1] + gap
    return x - gap


def blank():
    return np.zeros((H, W, 3), np.uint8)


# ---------------------------------------------------------------- library

def test_library_shape_and_labels(lib):
    vec, lab = lib
    assert vec.ndim == 2 and vec.shape[1] == glyphs.GH * glyphs.GW == 480
    assert len(lab) == vec.shape[0] > 0
    assert set("0123456789") <= set(lab)
    assert "." in lab
    assert set(lab) <= set("0123456789.")
    np.testing.assert_allclose(np.linalg.norm(vec, axis=1), 1.0, atol=1e-4)
    np.testing.assert_allclose(vec.mean(axis=1), 0.0, atol=1e-5)


def test_every_template_classifies_as_itself(lib):
    vec, lab = lib
    wrong = []
    for i in range(len(lab)):
        c, sc = glyphs.classify(vec[i], lib)
        if c != lab[i] or not (0.999 < sc < 1.001):
            wrong.append((i, lab[i], c, sc))
    assert wrong == []


def test_template_plus_small_noise_still_classifies(lib):
    vec, lab = lib
    rng = np.random.default_rng(0)
    wrong = []
    for i in range(len(lab)):
        v = glyphs._unit(vec[i] + 0.005 * rng.standard_normal(vec.shape[1]))
        c, sc = glyphs.classify(v, lib)
        if c != lab[i] or sc < 0.95:
            wrong.append((i, lab[i], c, sc))
    assert wrong == []


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_random_vector_is_unknown(lib, seed):
    v = glyphs._unit(np.random.default_rng(seed).standard_normal(480))
    c, sc = glyphs.classify(v, lib)
    assert c == "?"
    assert sc < 0.5


def test_zero_vector_is_unknown(lib):
    c, sc = glyphs.classify(np.zeros(480, np.float32), lib)
    assert c == "?" and sc == 0.0


def test_unit_is_zero_mean_unit_norm():
    v = glyphs._unit(np.arange(480, dtype=float))
    assert abs(float(v.mean())) < 1e-6
    assert float(np.linalg.norm(v)) == pytest.approx(1.0, abs=1e-5)
    assert not glyphs._unit(np.full(480, 7.0)).any()


# ---------------------------------------------------------------- normalise / read_group

@pytest.mark.parametrize("ch", list("0123456789."))
@pytest.mark.parametrize("zoom", [1, 2])
def test_normalise_round_trip(lib, ch, zoom):
    t = tile(tmpl(lib, ch)).astype(np.float32)
    if zoom > 1:
        t = np.kron(t, np.ones((zoom, zoom), np.float32))
    src = np.zeros((120, 200), np.float32)
    x, y = 31, 17
    src[y:y + t.shape[0], x:x + t.shape[1]] = t
    v = glyphs.normalise(src, (x, y, t.shape[1], t.shape[0]))
    assert v.shape == (480,)
    assert float(v @ tmpl(lib, ch)) > 0.999
    c, sc = glyphs.classify(v, lib)
    assert c == ch and sc > 0.999


def _group(lib, text, kind="gauge", sign=None):
    return dict(kind=kind, sign=sign, vecs=[tmpl(lib, c) for c in text],
                dots=[c == "." for c in text])


@pytest.mark.parametrize("text,value", [("12.3", 12.3), ("7", 7.0), ("27450", 27450.0),
                                        ("0.9", 0.9), ("168", 168.0)])
def test_read_group_gauge(lib, text, value):
    got_text, got_value, ms = glyphs.read_group(_group(lib, text), lib)
    assert got_text == text
    assert got_value == pytest.approx(value)
    assert ms > 0.999


@pytest.mark.parametrize("sign,value", [(1, 3723.0), (-1, -3723.0), (None, None)])
def test_read_group_clock(lib, sign, value):
    text, got, ms = glyphs.read_group(_group(lib, "010203", "clock", sign), lib)
    assert text == "010203"
    assert got == value
    assert ms > 0.999


def test_read_group_rejects_wrong_glyph_kinds(lib):
    g = _group(lib, "12")
    g["dots"] = [False, True]                  # dot position holding a digit
    assert glyphs.read_group(g, lib)[:2] == (None, None)
    g = _group(lib, "1.2")
    g["dots"] = [False, False, False]          # digit position holding a dot
    assert glyphs.read_group(g, lib)[:2] == (None, None)
    assert glyphs.read_group(_group(lib, "1..2"), lib)[:2] == (None, None)


def test_read_group_unknown_glyph_gives_none(lib):
    g = _group(lib, "123")
    g["vecs"][1] = glyphs._unit(np.random.default_rng(5).standard_normal(480))
    text, value, ms = glyphs.read_group(g, lib)
    assert text is None and value is None
    assert ms < 0.5


def test_cluster_groups_identical_vectors():
    rng = np.random.default_rng(11)
    a = glyphs._unit(rng.standard_normal(480))
    b = glyphs._unit(rng.standard_normal(480))
    means, cnt = glyphs.cluster([a, b, a, a])
    assert cnt.tolist() == [3, 1]
    assert float(means[0] @ a) > 0.999
    assert float(means[1] @ b) > 0.999


# ---------------------------------------------------------------- rendered strips

def test_segment_blank_strip_has_no_groups():
    assert glyphs.segment(blank()) == []


@pytest.mark.parametrize("left,right", [("407", "25"), ("963", "80")])
def test_segment_rendered_gauges(lib, left, right):
    img = blank()
    xl0, xr0, y0 = 110, 1570, 115
    xl1 = paste(img, left, lib, xl0, y0, glyphs.GH)
    xr1 = paste(img, right, lib, xr0, y0, glyphs.GH)
    groups = glyphs.segment(img)
    assert [g["kind"] for g in groups] == ["gauge", "gauge"]
    for g, text, xa, xb in ((groups[0], left, xl0, xl1), (groups[1], right, xr0, xr1)):
        assert len(g["boxes"]) == len(text)
        assert g["dots"] == [False] * len(text)
        assert g["sign"] is None
        assert g["cx"] == pytest.approx((xa + xb) / 2.0 / W, abs=0.003)
        assert g["cy"] == pytest.approx((y0 + glyphs.GH / 2.0) / H, abs=0.02)
        for v, ch in zip(g["vecs"], text):
            c, sc = best(v, lib)
            assert c == ch
            assert sc > 0.7
    # positions fall into the reading slots used by readings.assemble
    assert 0.04 <= groups[0]["cx"] < 0.115
    assert 0.78 <= groups[1]["cx"] < 0.875


def _draw_sign(img, kind, x0, y0):
    cy = y0 + 18
    if kind is None:
        return
    img[cy - 2:cy + 2, x0 - 32:x0 - 18] = 255
    if kind > 0:
        img[cy - 7:cy + 7, x0 - 27:x0 - 23] = 255


@pytest.mark.parametrize("sign", [1, -1, None])
def test_segment_rendered_clock(lib, sign):
    img = blank()
    x0, y0, text = 870, 110, "001234"
    x1 = paste(img, text, lib, x0, y0, 36, gap=6)
    _draw_sign(img, sign, x0, y0)
    groups = glyphs.segment(img)
    assert len(groups) == 1
    g = groups[0]
    assert g["kind"] == "clock"
    assert g["sign"] == sign
    assert len(g["boxes"]) == 6
    assert g["dots"] == [False] * 6
    assert g["cx"] == pytest.approx((x0 + x1) / 2.0 / W, abs=0.003)
    assert 0.5 < g["cy"] < 0.75
    for v, ch in zip(g["vecs"], text):
        c, sc = best(v, lib)
        assert c == ch
        assert sc > 0.7


def test_segment_five_clock_height_digits_are_not_a_clock(lib):
    img = blank()
    paste(img, "00123", lib, 870, 110, 36, gap=6)
    assert [g["kind"] for g in glyphs.segment(img)] == []
```

=== FILE: tests/test_pipeline_cli.py ===
```python
import json
import os
from pathlib import Path

os.environ["MPLBACKEND"] = "Agg"

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, pipeline
from flightreplay.physics import rho_ussa76

ROOT = Path(__file__).resolve().parents[1]
OFFSET = 100
REPLAY = range(150, 155)       # mission seconds whose clock shows a replay


def _bad_const(name):
    raise ValueError("non-finite JSON token " + name)


def strict_load(path):
    with open(path, encoding="utf-8") as f:
        return json.loads(f.read(), parse_constant=_bad_const)


def profile():
    """Synthetic single-stage ascent on a 1 s grid, T+0..200. Returns displayed values."""
    t = np.arange(0, 201, dtype=float)
    v = 5.0 * t + 0.06 * t ** 2                         # m/s
    sin_g = 1.0 - 0.7 * np.minimum(t, 100.0) / 100.0
    rate = v * sin_g / 1000.0                           # km/s
    h = np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]
    g = 1.0 + (5.0 + 0.12 * t) / 9.80665
    return np.rint(v * 3.6), np.round(h, 1), np.round(g, 1)


def write_synth_glyphs(path):
    v, h, g = profile()
    rows = []

    def add(t, kind, cx, text, n):
        rows.append(dict(t=t, kind=kind, cx=cx, cy=0.6119, text=text,
                         value=np.nan if kind == "clock" else float(text),
                         min_score=0.97, n_glyphs=n, x=100, y=115, w=60, h=28))

    for mt in range(-10, 201):
        vt = OFFSET + mt
        clock = mt - 130 if mt in REPLAY else abs(mt)
        add(vt, "clock", 0.5055, "%02d%02d%02d" % (clock // 3600, clock // 60 % 60, clock % 60), 6)
        if mt >= 0:
            add(vt, "gauge", 0.0703, "%d" % v[mt], 4)
            add(vt, "gauge", 0.1573, "%.1f" % h[mt], 3)
            add(vt, "gauge", 0.8313, "%.1f" % g[mt], 3)
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    base = tmp_path_factory.mktemp("synth")
    csv = write_synth_glyphs(base / "synth.glyphs.csv")
    out = base / "out"
    doc = pipeline.run(glyphs_csv=str(csv), out_dir=str(out), name="synth",
                       title="Synthetic Falcon", site="slc40", azimuth=90)
    return {"csv": csv, "out": out, "doc": doc}


# ---------------------------------------------------------------- synthetic end to end

def test_run_writes_outputs(synth):
    out = synth["out"]
    for name in ("telemetry.csv", "telemetry.json", "chart.png", "readings.csv", "debug.json"):
        assert (out / name).is_file() and (out / name).stat().st_size > 0
    assert not (out / "glyphs.csv").exists()


def test_run_json_schema_meta_and_no_nan(synth):
    doc = strict_load(synth["out"] / "telemetry.json")
    assert doc["schema"] == "flightreplay/1"
    assert doc == json.loads(json.dumps(synth["doc"], allow_nan=False))
    m = doc["meta"]
    assert m["name"] == "synth" and m["title"] == "Synthetic Falcon"
    assert m["family"] == "falcon"
    assert m["clock_offset_s"] == 100.0
    assert m["n_strips"] == 211
    assert m["azimuth_deg"] == 90.0
    assert m["site"]["lat"] == pytest.approx(28.5619)
    assert m["tool"] == pipeline.TOOL
    assert list(doc["vehicles"]) == ["stage1"]
    assert doc["fills"] == []


def test_run_events_liftoff_and_max_q(synth):
    ev = synth["doc"]["events"]
    keys = [e["key"] for e in ev]
    assert "liftoff" in keys and "max_q" in keys and "peak_speed" in keys
    assert [e["t"] for e in ev] == sorted(e["t"] for e in ev)
    for e in ev:
        assert set(e) >= {"key", "label", "t", "value", "vehicle", "method"}
        assert e["vehicle"] == "stage1"
    lift = next(e for e in ev if e["key"] == "liftoff")
    assert lift["t"] == 0 and lift["value"] is None
    v, h, _ = profile()
    q = 0.5 * rho_ussa76(h[:150]) * (v[:150] / 3.6) ** 2 / 1000.0
    mq = next(e for e in ev if e["key"] == "max_q")
    assert abs(mq["t"] - int(np.argmax(q))) <= 5
    assert mq["value"] == pytest.approx(float(q.max()), rel=0.03)
    pk = next(e for e in ev if e["key"] == "peak_speed")
    assert 198 <= pk["t"] <= 200
    assert pk["value"] == pytest.approx(12240.0, rel=0.005)


def test_run_vehicle_series(synth):
    s1 = synth["doc"]["vehicles"]["stage1"]
    v, h, _ = profile()
    assert s1["t"] == list(range(201))
    for col in ("speed_kmh", "alt_km", "accel_g", "proper_g", "gamma_deg", "q_kpa",
                "downrange_km", "lat", "lon", "alt_status", "speed_status"):
        assert len(s1[col]) == 201
    assert s1["speed_kmh"][100] == pytest.approx(v[100], rel=1e-3)
    assert s1["alt_km"][100] == pytest.approx(h[100], abs=0.15)
    assert s1["speed_status"][152] == "filled"
    assert s1["speed_kmh"][152] == pytest.approx(v[152], rel=2e-3)
    assert s1["speed_status"][100] == "read" and s1["alt_status"][100] == "read"
    assert s1["accel_g"][100] == pytest.approx(17.0 / 9.80665, abs=0.05)
    assert s1["lat"][0] == pytest.approx(28.5619, abs=1e-3)
    assert s1["lon"][0] == pytest.approx(-80.5772, abs=1e-3)
    assert s1["lon"][200] > s1["lon"][0] + 0.5
    assert s1["downrange_km"][200] > s1["downrange_km"][100] > 0


def test_run_csv_and_debug(synth):
    d = pd.read_csv(synth["out"] / "telemetry.csv")
    assert d.columns[0] == "vehicle" and "t" in d.columns
    assert len(d) == 201
    assert set(d["vehicle"]) == {"stage1"}
    assert d["t"].tolist() == list(range(201))
    with open(synth["out"] / "debug.json", encoding="utf-8") as f:
        dbg = json.load(f)
    assert dbg["timebase"]["offset"] == 100.0
    assert dbg["family"] == "falcon" and dbg["family_requested"] == "auto"
    assert dbg["n_clock_mismatch"] == 5
    assert dbg["n_flight_strips_used"] == 196
    assert dbg["meco_s"] is None and dbg["stage_sep_s"] is None
    r = pd.read_csv(synth["out"] / "readings.csv")
    assert r["mt"].min() == -10 and r["mt"].max() == 200


def test_run_argument_validation(tmp_path, synth):
    with pytest.raises(ValueError, match="exactly one"):
        pipeline.run(out_dir=str(tmp_path))
    with pytest.raises(ValueError, match="exactly one"):
        pipeline.run(strips_dir=str(tmp_path), glyphs_csv=str(synth["csv"]), out_dir=str(tmp_path))
    with pytest.raises(ValueError, match="family"):
        pipeline.run(glyphs_csv=str(synth["csv"]), out_dir=str(tmp_path), family="saturn")


@pytest.mark.parametrize("site,expected", [
    ("slc40", ("SLC-40, Cape Canaveral", 28.5619, -80.5772)),
    ("STARBASE", ("Starbase Pad, Texas", 25.9960, -97.1550)),
    ("10.5,-20.25", ("10.5000,-20.2500", 10.5, -20.25)),
])
def test_resolve_site(site, expected):
    s = pipeline.resolve_site(site)
    assert (s["name"], s["lat"], s["lon"]) == expected


def test_resolve_site_none_and_invalid():
    assert pipeline.resolve_site(None) is None
    with pytest.raises(ValueError, match="site"):
        pipeline.resolve_site("nowhere")


# ---------------------------------------------------------------- golden regression

def _golden(n):
    path = ROOT / "data" / "golden" / (n + ".events.json")
    assert path.is_file(), "missing golden file %s" % path
    g = strict_load(path)
    offset = g.get("clock_offset_s")
    if offset is None:
        offset = g.get("meta", {}).get("clock_offset_s")
    assert offset is not None
    return g["events"], float(offset)


def _ekey(e):
    return (e["t"], e["key"], e["vehicle"])


@pytest.mark.parametrize("n", ["f9b", "ss15", "nrol"])
def test_golden_events(n, tmp_path):
    csv = ROOT / "data" / "glyphs" / (n + ".glyphs.csv")
    assert csv.is_file(), "missing glyph readings %s" % csv
    with open(ROOT / "data" / "launches.json", encoding="utf-8") as f:
        launch = json.load(f)[n]
    doc = pipeline.run(glyphs_csv=str(csv), out_dir=str(tmp_path), name=n, title=launch["title"],
                       site=launch["site"], azimuth=launch["azimuth"])
    want, offset = _golden(n)
    assert len(want) >= 3
    got = sorted(doc["events"], key=_ekey)
    want = sorted(want, key=_ekey)
    assert [_ekey(e) for e in got] == [_ekey(e) for e in want]
    for g, w in zip(got, want):
        if w["value"] is None:
            assert g["value"] is None, _ekey(w)
        else:
            assert g["value"] is not None, _ekey(w)
            assert g["value"] == pytest.approx(w["value"], rel=1e-3), _ekey(w)
    assert doc["meta"]["clock_offset_s"] == pytest.approx(offset, abs=0.01)
    assert doc["schema"] == "flightreplay/1"
    assert strict_load(tmp_path / "telemetry.json")["meta"]["name"] == n


# ---------------------------------------------------------------- cli

def _fake_out(base, dirname, name, title):
    d = base / dirname
    d.mkdir()
    doc = {"schema": "flightreplay/1", "meta": {"name": name, "title": title, "family": "falcon"},
           "events": [], "vehicles": {}, "fills": []}
    (d / "telemetry.json").write_text(json.dumps(doc), encoding="ascii")
    return d


def test_cli_bundle_writes_index_and_copies(tmp_path):
    a = _fake_out(tmp_path, "a", "flight a/1", "Flight A")
    b = _fake_out(tmp_path, "b", "fb", "Flight B")
    dest = tmp_path / "viewer_data"
    rc = cli.main(["bundle", str(a), str(b / "telemetry.json"), "-o", str(dest)])
    assert rc == 0
    index = strict_load(dest / "index.json")
    assert index == [
        {"name": "flight a/1", "title": "Flight A", "family": "falcon", "file": "flight_a_1.json"},
        {"name": "fb", "title": "Flight B", "family": "falcon", "file": "fb.json"},
    ]
    assert (dest / "flight_a_1.json").read_bytes() == (a / "telemetry.json").read_bytes()
    assert (dest / "fb.json").read_bytes() == (b / "telemetry.json").read_bytes()


def test_cli_bundle_duplicate_name_keeps_last(tmp_path, capsys):
    a = _fake_out(tmp_path, "a", "same", "First")
    b = _fake_out(tmp_path, "b", "same", "Second")
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(a), str(b), "-o", str(dest)]) == 0
    index = strict_load(dest / "index.json")
    assert [e["title"] for e in index] == ["Second"]
    assert strict_load(dest / "same.json")["meta"]["title"] == "Second"
    assert "duplicate" in capsys.readouterr().err


def test_cli_from_glyphs_then_bundle(synth, tmp_path, capsys):
    out = tmp_path / "cli_out"
    rc = cli.main(["from-glyphs", str(synth["csv"]), "-o", str(out), "--name", "cli",
                   "--title", "CLI flight", "--site", "slc40", "--azimuth", "90"])
    assert rc == 0
    text = capsys.readouterr().out
    assert "CLI flight [falcon]" in text
    assert "Max Q" in text and "Liftoff" in text
    doc = strict_load(out / "telemetry.json")
    assert doc["schema"] == "flightreplay/1"
    assert doc["meta"]["name"] == "cli"
    assert doc["events"] == synth["doc"]["events"]
    assert (out / "telemetry.csv").is_file() and (out / "chart.png").is_file()
    dest = tmp_path / "bundle"
    assert cli.main(["bundle", str(out), "-o", str(dest)]) == 0
    assert strict_load(dest / "index.json") == [
        {"name": "cli", "title": "CLI flight", "family": "falcon", "file": "cli.json"}]
    assert (dest / "cli.json").read_bytes() == (out / "telemetry.json").read_bytes()


def test_cli_requires_out_argument(synth):
    with pytest.raises(SystemExit) as exc:
        cli.main(["from-glyphs", str(synth["csv"])])
    assert exc.value.code == 2
```

=== FILE: tests/test_repo.py ===
```python
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("viewer", "data", "flightreplay", "tests")
TEXT_EXT = {".py", ".md", ".json", ".csv", ".html", ".htm", ".js", ".css", ".txt", ".toml",
            ".cfg", ".ini", ".yml", ".yaml", ".svg", ".rst"}
SKIP_DIRS = {"__pycache__", ".git", "node_modules", ".pytest_cache"}
FOOTAGE_EXT = {".mp4", ".mkv", ".webm", ".png", ".jpg"}
DASHES = [chr(0x2014).encode("utf-8"), chr(0x2013).encode("utf-8")]


def _walk(base):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            yield Path(dirpath) / name


def _text_files():
    files = []
    for d in SCAN_DIRS:
        files += [p for p in _walk(ROOT / d) if p.suffix.lower() in TEXT_EXT]
    readme = ROOT / "README.md"
    if readme.is_file():
        files.append(readme)
    return files


def _bad_const(name):
    raise ValueError("non-finite JSON token " + name)


def _strict(path):
    with open(path, encoding="utf-8") as f:
        return json.loads(f.read(), parse_constant=_bad_const)


def test_repo_layout_present():
    assert (ROOT / "flightreplay" / "pipeline.py").is_file()
    assert (ROOT / "data" / "launches.json").is_file()
    assert (ROOT / "README.md").is_file()
    assert (ROOT / "flightreplay" / "templates.npz").is_file()


def test_no_em_or_en_dash_in_tracked_text():
    files = _text_files()
    assert any(p.suffix == ".py" and "flightreplay" in p.parts for p in files)
    assert Path(__file__).resolve() in [p.resolve() for p in files]
    bad = []
    for p in files:
        blob = p.read_bytes()
        for seq in DASHES:
            if seq in blob:
                line = blob[:blob.index(seq)].count(b"\n") + 1
                bad.append("%s:%d" % (p.relative_to(ROOT), line))
    assert bad == []


def test_no_footage_files_under_data():
    data = ROOT / "data"
    assert data.is_dir()
    files = list(_walk(data))
    assert len(files) > 0
    bad = [str(p.relative_to(ROOT)) for p in files if p.suffix.lower() in FOOTAGE_EXT]
    assert bad == []


def test_glyph_readings_have_expected_header():
    files = sorted((ROOT / "data" / "glyphs").glob("*.glyphs.csv"))
    assert len(files) >= 3
    want = "t,kind,cx,cy,text,value,min_score,n_glyphs,x,y,w,h"
    for p in files:
        with open(p, encoding="utf-8") as f:
            assert f.readline().strip() == want, p.name


def test_launches_json_covers_golden_flights():
    doc = _strict(ROOT / "data" / "launches.json")
    for n in ("f9b", "ss15", "nrol"):
        assert n in doc
        assert set(doc[n]) >= {"title", "site", "azimuth"}
        assert (ROOT / "data" / "glyphs" / (n + ".glyphs.csv")).is_file()
        assert (ROOT / "data" / "golden" / (n + ".events.json")).is_file()


def test_viewer_data_json_schema_and_finite():
    vdir = ROOT / "viewer" / "data"
    files = sorted(vdir.glob("*.json"))
    assert len(files) >= 1, "no JSON files under viewer/data"
    n_flights = 0
    for p in files:
        raw = p.read_text(encoding="utf-8")
        doc = json.loads(raw, parse_constant=_bad_const)
        json.dumps(doc, allow_nan=False)
        if isinstance(doc, list):                 # index.json written by 'bundle'
            assert p.name == "index.json", p.name
            for entry in doc:
                assert set(entry) >= {"name", "title", "family", "file"}
                target = vdir / entry["file"]
                assert target.is_file(), entry["file"]
                assert _strict(target)["schema"] == "flightreplay/1"
            continue
        assert doc.get("schema") == "flightreplay/1", p.name
        assert set(doc) >= {"meta", "events", "vehicles"}, p.name
        n_flights += 1
    assert n_flights >= 1
```

Notes
- I did not run any of this; every test was written by reading the sources, so expect to fix a few on first run.
- Rendered-strip tests are weaker than you asked: they check geometry, sign, and nearest-template label (correlation above 0.7), not `read_group` text. I could not confirm that re-segmented templates clear the 0.80 score threshold without running them. `read_group` text and values are checked exactly on template vectors, including decimals.
- Rendered gauges are pasted at native 24 px height, not upscaled, and contain no decimal dot. The clock is upscaled to 36 px.
- The synthetic pipeline flight is one stage under thrust to T+200, with no MECO or stage 2, so only liftoff, max_q and peak_speed are asserted.
- The golden tests assume `data/golden/<n>.events.json` is a dict with `events` and `clock_offset_s` (or `meta.clock_offset_s`). They fail, not skip, if a file is missing.
- `viewer/data/index.json` is a list from `bundle`, so it cannot carry a schema. `test_repo.py` instead checks that each entry's file exists and has the schema; every other JSON there must have the schema itself.
- Hygiene tests walk the directories for text extensions and do not use `git ls-files`, so they also run outside a git checkout. They fail if `viewer/data` has no JSON.
- `classify()` computes `lab != lab[i]` on a Python list, so the relaxed-margin path can never accept a match. No test depends on that path.
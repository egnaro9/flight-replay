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

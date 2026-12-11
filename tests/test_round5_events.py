from pathlib import Path

import pytest

from test_round4_timebase import _run, _doc, _glyphs, _write, _catchup, _warnings

BASE_CSV = Path(__file__).resolve().parents[1] / "data" / "glyphs" / "f9b.glyphs.csv"


def _events(doc, key, vehicle):
    return [
        e
        for e in doc.get("events", [])
        if e.get("key") == key and e.get("vehicle") == vehicle
    ]


def exact(doc, key, vehicle):
    for e in _events(doc, key, vehicle):
        if "bound" not in e:
            return e
    return None


def _at(ev, t, tol=0.5):
    return abs(float(ev["t"]) - t) <= tol


def _withheld(doc, key):
    return [w for w in doc.get("events_withheld", []) if w.get("key") == key]


def _run_df(df, tmp_path, name):
    csv = _write(df, tmp_path / (name + ".csv"))
    rc, out = _run(csv, tmp_path / (name + "_out"))
    return rc, _doc(out)


@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("base")
    rc, out = _run(BASE_CSV, d / "out")
    return rc, _doc(out)


def _clip67_df():
    g, t = _glyphs()
    return g[t <= 826].copy()


@pytest.fixture(scope="module")
def clip_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("clip67")
    return _run_df(_clip67_df(), d, "clip67")


def test_base_run_exact_events(base_run):
    rc, doc = base_run
    assert rc == 0
    # round 7: stage 2 has no read speed T+153..165, so the overlay switch and SES-1 at T+165
    # have no own data before them and are withheld; stage 2 data ends at 138 km, from where an
    # unpowered fall could exceed the peak, so the peak is an at-least bound
    wh = {w["key"]: w for w in doc["events_withheld"]}
    assert exact(doc, "stage_sep", "stage2") is None and "T+153..165" in wh["stage_sep"]["reason"]
    assert exact(doc, "ses1", "stage2") is None and "ses1" in wh
    # round 10 (N1, edge-local support): f9b SECO is withheld. Raw stage 2 read speeds T+524..530:
    # 27731, 27748, 27754, 27756, 27756, 27757, 27757 (end of data). The cutoff near T+525 is real, but
    # its confirming sample (T+527) starts the 4 nearly equal speeds that end the data, which cannot
    # be told from copied strips (N1), so its accel window is a one-sided fit over them
    assert exact(doc, "seco", "stage2") is None and "no SECO candidate found" in wh["seco"]["reason"]  # round 11: T+526..530 frozen (flat run ends the data)
    pk2 = _events(doc, "peak_speed", "stage2")
    assert pk2 and pk2[0]["bound"] == "lower" and _at(pk2[0], 523)  # round 12: exact window search, raw 27731/27748 at T+524/525 join the flat run that ends the data (frozen T+525..530); round 11 525, earlier 529
    pk1 = _events(doc, "peak_speed", "stage1")
    assert pk1, "stage 1 peak speed should be reported"
    assert float(pk1[0]["value"]) == pytest.approx(8012)


@pytest.mark.parametrize("nb", [12, 16, 18])
def test_catchup_withholds_staging(nb, tmp_path):
    csv = _catchup(nb, tmp_path / ("catchup%d.csv" % nb))
    rc, out = _run(csv, tmp_path / "out")
    doc = _doc(out)
    warns = _warnings(doc)
    for key in ("stage_sep", "ses1"):
        e = exact(doc, key, "stage2")
        assert e is None or _at(e, 165), "%s exact at wrong time" % key
        held = _withheld(doc, key)
        assert held, "%s should be in events_withheld" % key
        assert any(
            "not reported" in w and str(h.get("label", "")) in w
            for w in warns
            for h in held
        ), "missing 'not reported' warning for %s" % key


def test_clip67_stage1_peak_only_lower_bound(clip_run):
    rc, doc = clip_run
    assert exact(doc, "peak_speed", "stage1") is None
    evs = _events(doc, "peak_speed", "stage1")
    if evs:
        assert all(e.get("bound") == "lower" for e in evs)
        assert any("reported only as a lower bound" in w for w in _warnings(doc))


def _plus100(text):
    s = str(text).strip()
    total = int(s[0:2]) * 3600 + int(s[2:4]) * 60 + int(s[4:6]) + 100
    return "%02d%02d%02d" % (total // 3600, (total // 60) % 60, total % 60)


def test_glitchend10_stage2_peak_not_exact(tmp_path):
    g, t = _glyphs()
    g = g.copy()
    mask = (g["kind"] == "clock") & (t >= 1280) & (t <= 1289)
    assert mask.any()
    g.loc[mask, "text"] = [_plus100(x) for x in g.loc[mask, "text"]]
    rc, doc = _run_df(g, tmp_path, "glitchend10")
    e = exact(doc, "peak_speed", "stage2")
    assert e is None or _at(e, 529)
    assert doc["anomalies"]["ok"] is False


def test_cut_no_false_exact_claims(tmp_path):
    g, t = _glyphs()
    keep = ~((t >= 900) & (t <= 929))
    g = g[keep].copy()
    t2 = t[keep]
    g["t"] = [str(round(float(v) - 30, 3)) if v >= 930 else s for v, s in zip(t2, g["t"])]
    rc, doc = _run_df(g, tmp_path, "cut")
    pk = exact(doc, "peak_speed", "stage1")
    assert pk is None or float(pk["value"]) >= 8000
    for veh in ("stage1", "stage2"):
        sep = exact(doc, "stage_sep", veh)
        assert sep is None or _at(sep, 165)


def test_apogee_gap_not_exact(tmp_path):
    g, t = _glyphs()
    cx = g["cx"].astype(float).to_numpy()
    drop = (g["kind"] == "gauge").to_numpy() & (t >= 1015) & (t <= 1069) & (cx < 0.3)
    assert drop.any()
    g = g[~drop].copy()
    rc, doc = _run_df(g, tmp_path, "apogee")
    e = exact(doc, "apogee", "stage1")
    assert e is None or _at(e, 261, tol=2.0)


def test_bound_events_have_withheld_entry(base_run, clip_run):
    for rc, doc in (base_run, clip_run):
        held = {(w.get("key"), w.get("vehicle")) for w in doc.get("events_withheld", [])}
        for e in doc.get("events", []):
            if "bound" in e:
                assert (e["key"], e["vehicle"]) in held, e

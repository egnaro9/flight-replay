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
    # the synthetic stage 1 reaches 12240 km/h, above the Falcon first stage sanity limit, so the
    # run is flagged high severity (exit 3) but still writes its outputs (director edit, round 1)
    assert rc == 3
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

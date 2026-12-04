"""Round 4 regression tests for the time base.
R3-2 short delayed segment after a stall, R3-3 glitch at the end, gauge arbitration.
Pipeline repro cases on f9b glyphs plus clock-only unit tests. No footage."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, pipeline, timebase

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"


# ---------------------------------------------------------------- pipeline helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _find(out, fname):
    return next(Path(out).rglob(fname))


def _doc(out):
    return json.loads(_find(out, "telemetry.json").read_text(encoding="ascii"))


def _tel(out):
    return pd.read_csv(_find(out, "telemetry.csv"))


def _readings(out):
    return pd.read_csv(_find(out, "readings.csv"))


def _events(doc):
    ev = {}
    for e in doc["events"]:
        ev.setdefault(e["key"], e)
    return ev


def _warnings(doc):
    w = doc.get("warnings")
    if w is None:
        w = doc.get("meta", {}).get("warnings", [])
    return [str(x) for x in w]


def _glyphs():
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    return g, pd.to_numeric(g["t"]).to_numpy(float)


def _t_text(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _shift(rows, d):
    rows = rows.copy()
    rows["t"] = [_t_text(float(x) + d) for x in rows["t"]]
    return rows


def _write(parts, path):
    g = pd.concat(parts, ignore_index=True) if isinstance(parts, list) else parts
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _merged(out, base_out):
    a, b = _tel(out), _tel(base_out)
    return b.merge(a, on=["vehicle", "t"], how="left", suffixes=("_b", ""))


def _wrong(out, base_out, tmax=None):
    """(wrong speed values, wrong altitude values) against the base run."""
    m = _merged(out, base_out)
    if tmax is not None:
        m = m[m["t"] <= tmax]
    res = []
    for col, st, floor in (("speed_kmh", "speed_status", 1.0), ("alt_km", "alt_status", 0.1)):
        x = pd.to_numeric(m[col], errors="coerce").to_numpy(float)
        y = pd.to_numeric(m[col + "_b"], errors="coerce").to_numpy(float)
        ok = (m[st].isin(["read", "filled"]) & m[st + "_b"].isin(["read", "filled"])).to_numpy().copy()
        ok &= np.isfinite(x) & np.isfinite(y)
        with np.errstate(invalid="ignore"):
            bad = ok & (np.abs(x - y) > np.maximum(0.01 * np.abs(y), floor))
        res.append(int(bad.sum()))
    return tuple(res)


@pytest.fixture(scope="module")
def base_run(tmp_path_factory):
    rc, out = _run(F9B, tmp_path_factory.mktemp("r4_base"))
    assert rc == 0
    return rc, out


# ---------------------------------------------------------------- repro builders

def _catchup(nb, path):
    g, t = _glyphs()
    head = g[t <= 899]
    last = g[t == 899]
    frozen = [_shift(last, d) for d in range(1, 21)]
    delayed = _shift(g[(t >= 900) & (t <= 899 + nb)], 20)
    tail = g[t >= 920 + nb]
    return _write([head] + frozen + [delayed, tail], path)


def _add_clock(text, delta):
    s = str(text)
    if len(s) != 6 or not s.isdigit():
        return text
    sec = int(s[0:2]) * 3600 + int(s[2:4]) * 60 + int(s[4:6]) + delta
    return "%02d%02d%02d" % (sec // 3600, (sec // 60) % 60, sec % 60)


def _clockedit(lo, hi, delta, path):
    g, t = _glyphs()
    g = g.copy()
    sel = (t >= lo) & (t <= hi) & (g["kind"] == "clock").to_numpy()
    g.loc[sel, "text"] = [_add_clock(x, delta) for x in g.loc[sel, "text"]]
    return _write(g, path)


def _replay29(path):
    g, t = _glyphs()
    head = g[t < 1000]
    rep = _shift(g[(t >= 980) & (t <= 1008)], 20)
    tail = _shift(g[t >= 1000], 29)
    return _write([head, rep, tail], path)


def _strips(out, lo, hi):
    r = _readings(out)
    vt = pd.to_numeric(r["t"]).to_numpy(float)
    sel = r[(vt >= lo) & (vt <= hi)]
    assert len(sel) > 0
    return sel


def _starts(warnings, prefix):
    return [w for w in warnings if w.startswith(prefix)]


def _meco(doc):
    for k, e in _events(doc).items():
        if "meco" in str(k).lower():
            return float(e["t"])
    raise AssertionError("no MECO event")


def _no_late_events(doc):
    assert not [e for e in doc["events"] if float(e["t"]) > 600]


# ---------------------------------------------------------------- pipeline cases

@pytest.mark.parametrize("nb", [12, 16, 18])
def test_catchup_short_delayed_segment(nb, base_run, tmp_path):
    _, base_out = base_run
    csv = _catchup(nb, tmp_path / "catchup.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 0
    sel = _strips(out, 920, 919 + nb)
    if nb == 18:
        # director edit: with 18 strips the global path itself takes the delayed run and
        # the frozen strip at video 900 already holds T+141 at the live offset, so the
        # first delayed strip (video 920, T+141) is not used (lost, never misplaced)
        assert _strips(out, 920, 920)["tb_reason"].tolist() == ["clock_mismatch"]
        sel = _strips(out, 921, 919 + nb)
    assert set(sel["tb_reason"]) == {"ok"}
    vt = pd.to_numeric(sel["t"]).to_numpy(float)
    mt = pd.to_numeric(sel["mt"]).to_numpy(float)
    assert np.allclose(mt, vt - 779)
    assert _wrong(out, base_out) == (0, 0)
    doc = _doc(out)
    assert _meco(doc) == pytest.approx(150, abs=0.5)
    assert _meco(doc) == pytest.approx(_meco(_doc(base_out)))
    w = _warnings(doc)
    assert len(_starts(w, "stream gap or stall")) == 2
    assert not _starts(w, "clock glitch")
    assert not _starts(w, "HIGH")


def test_glitchend10(base_run, tmp_path):
    csv = _clockedit(1280, 1289, 100, tmp_path / "g.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 0
    assert set(_strips(out, 1280, 1289)["tb_reason"]) == {"clock_mismatch"}
    doc = _doc(out)
    assert _starts(_warnings(doc), "clock glitch: video t 1280 to 1289")
    _no_late_events(doc)


def test_glitchend20(base_run, tmp_path):
    csv = _clockedit(1270, 1289, 100, tmp_path / "g.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 3
    assert set(_strips(out, 1272, 1289)["tb_reason"]) == {"clock_ambiguous"}
    doc = _doc(out)
    assert _starts(_warnings(doc), "HIGH: ambiguous clock: video t 1272 to 1289")
    assert doc["meta"]["timebase"]["severity"] == "high"
    _no_late_events(doc)


def test_glitchmid12(base_run, tmp_path):
    _, base_out = base_run
    csv = _clockedit(1000, 1011, 100, tmp_path / "g.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 0
    assert set(_strips(out, 1000, 1011)["tb_reason"]) == {"clock_mismatch"}
    assert _starts(_warnings(_doc(out)), "clock glitch")
    assert _wrong(out, base_out) == (0, 0)


def test_replay29(base_run, tmp_path):
    csv = _replay29(tmp_path / "r.csv")
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 3
    w = _warnings(_doc(out))
    assert _starts(w, "replay: video t 1000 to 1028")
    assert not _starts(w, "clock glitch")
    assert set(_strips(out, 1000, 1028)["tb_reason"]) == {"replay"}


# ---------------------------------------------------------------- clock-only unit tests

def _clock(t, ca):
    return pd.DataFrame({"t": np.asarray(t, float), "clock_abs": np.asarray(ca, float)})


def _fit(df):
    segs, info = timebase.fit_segments(df)
    return timebase.apply_segments(df, segs), info


def _with_end_block(n_block, block_offset):
    """Video t 100..399 at offset 100, then n_block strips whose clock fits block_offset."""
    t = np.arange(100, 400 + n_block)
    ca = np.where(t < 400, t - 100, t - block_offset).astype(float)
    blk = t >= 400
    r, info = _fit(_clock(t, ca))
    return r, info, blk


def _assert_ambiguous(n_block, block_offset):
    r, info, blk = _with_end_block(n_block, block_offset)
    assert info["n_segments"] == 1
    assert info["severity"] == "high"
    assert set(r["tb_reason"][blk]) == {"clock_ambiguous"}
    assert set(r["tb_reason"][~blk]) == {"ok"}
    w = [str(x) for x in info["warnings"]]
    assert len(_starts(w, "HIGH: ambiguous clock")) == 1


@pytest.mark.parametrize("n_block,block_offset", [(10, 50), (6, 50)])
def test_end_block_ambiguous(n_block, block_offset):
    _assert_ambiguous(n_block, block_offset)


def test_end_block_ambiguous_low_switch_cost(monkeypatch):
    monkeypatch.setattr(timebase, "SWITCH_COST", 5)
    _assert_ambiguous(6, 50)


@pytest.mark.parametrize("n_block,block_offset", [(25, 350), (5, 350)])
def test_end_block_covered_time_is_glitch(n_block, block_offset):
    r, info, blk = _with_end_block(n_block, block_offset)
    w = [str(x) for x in info["warnings"]]
    assert _starts(w, "clock glitch")
    assert not _starts(w, "HIGH")
    assert info["severity"] == "warn"
    assert set(r["tb_reason"][blk]) == {"clock_mismatch"}


def test_end_block_tiny_no_warning():
    r, info, blk = _with_end_block(4, 350)
    assert not list(info["warnings"])
    assert info["severity"] == "ok"


def test_reason_registered():
    assert "clock_ambiguous" in timebase.REASONS
    assert "clock_ambiguous" in pipeline.ALWAYS_DROPPED

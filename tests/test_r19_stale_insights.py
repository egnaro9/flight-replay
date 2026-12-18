"""Round 19 fixes for round 18 finding N2: stale insights never reach the viewer."""
import json
import os
from pathlib import Path

os.environ["MPLBACKEND"] = "Agg"

from flightreplay import cli
from flightreplay.insights import build as ib
from test_pipeline_cli import synth  # noqa: F401  (module fixture: a synthetic glyph CSV)

ROOT = Path(__file__).resolve().parents[1]


def _run(tmp_path, synth, name="cli"):
    out = tmp_path / name
    rc = cli.main(["from-glyphs", str(synth["csv"]), "-o", str(out), "--name", name,
                   "--title", "CLI flight", "--site", "slc40", "--azimuth", "90"])
    assert rc in (0, 3)
    return out


def test_insights_record_the_hash_of_their_telemetry(synth, tmp_path):
    out = _run(tmp_path, synth)
    assert cli.main(["insights", str(out)]) == 0
    doc = json.loads((out / "insights.json").read_text())
    assert doc["telemetry_sha256"] == ib.telemetry_sha256(out / "telemetry.json")


def test_rerunning_the_pipeline_removes_the_old_insights(synth, tmp_path):
    out = _run(tmp_path, synth)
    assert cli.main(["insights", str(out)]) == 0
    _run(tmp_path, synth)
    assert not (out / "insights.json").exists()


def test_bundle_leaves_out_stale_insights_and_removes_an_older_copy(synth, tmp_path, capsys):
    out = _run(tmp_path, synth)
    assert cli.main(["insights", str(out)]) == 0
    dest = tmp_path / "viewer_data"
    assert cli.main(["bundle", str(out), "-o", str(dest)]) == 0
    assert (dest / "cli.insights.json").read_bytes() == (out / "insights.json").read_bytes()
    tel = out / "telemetry.json"                   # telemetry changes after the insights were built
    doc = json.loads(tel.read_text())
    doc["meta"]["title"] = "changed"
    tel.write_text(json.dumps(doc))
    capsys.readouterr()
    assert cli.main(["bundle", str(out), "-o", str(dest)]) == 0
    assert not (dest / "cli.insights.json").exists()
    assert "built from a different telemetry.json" in capsys.readouterr().err


def test_bundle_leaves_out_insights_without_a_hash(synth, tmp_path, capsys):
    out = _run(tmp_path, synth)
    assert cli.main(["insights", str(out)]) == 0
    p = out / "insights.json"
    doc = json.loads(p.read_text())
    del doc["telemetry_sha256"]
    p.write_text(json.dumps(doc))
    dest = tmp_path / "d"
    assert cli.main(["bundle", str(out), "-o", str(dest)]) == 0
    assert not (dest / "cli.insights.json").exists()
    assert "no telemetry_sha256" in capsys.readouterr().err


def test_committed_insights_match_their_telemetry():
    pairs = [(p, p.parent / "telemetry.json") for p in sorted((ROOT / "runs").glob("*/insights.json"))]
    data = ROOT / "viewer" / "data"
    pairs += [(p, data / p.name.replace(".insights.json", ".json")) for p in sorted(data.glob("*.insights.json"))]
    assert pairs
    for ins, tel in pairs:
        assert json.loads(ins.read_text())["telemetry_sha256"] == ib.telemetry_sha256(tel), ins


def test_viewer_checks_the_hash_before_showing_insights():
    js = (ROOT / "viewer" / "app.js").read_text()
    # round 25 (critic 2 M2): the rule is events.acceptInsights (tested in test_c2_fixes.py)
    assert "ins = acceptInsights(doc, await sha256Hex('data/' + entry.file));" in js
    evs = (ROOT / "viewer" / "events.js").read_text()
    assert "return doc.telemetry_sha256 === telemetryHex ? doc : null;" in evs

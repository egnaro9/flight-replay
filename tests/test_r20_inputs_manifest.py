"""Round 20 (R19-4): every pipeline input and outside reference file is pinned by sha256."""
import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(root):
    spec = importlib.util.spec_from_file_location("inputs_manifest_t", root / "scripts" / "inputs_manifest.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_committed_inputs_match_the_manifest():
    m = _load(ROOT)
    assert m.diff() == []
    listed = set(m.committed())
    for needed in ("data/orbit/gcat_launch_rows.tsv", "crosscheck/callouts.json",
                   "data/anomaly_thresholds.json", "data/launches.json"):
        assert needed in listed
    for prefix in ("data/soundings/", "crosscheck/spacex/", "data/truth/", "data/glyphs/"):
        assert any(r.startswith(prefix) for r in listed), prefix


def test_an_edited_gcat_row_or_an_added_file_is_caught(tmp_path):
    for rel in ("scripts/inputs_manifest.py",):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    m0 = _load(ROOT)
    for rel in m0.committed():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    shutil.copy(ROOT / m0.MANIFEST, tmp_path / m0.MANIFEST)
    m = _load(tmp_path)
    assert m.diff() == []
    g = tmp_path / "data/orbit/gcat_launch_rows.tsv"
    g.write_text(g.read_text().replace("195", "192", 1))
    (tmp_path / "data/soundings/extra.json").write_text("{}")
    d = dict(m.diff())
    assert d == {"data/orbit/gcat_launch_rows.tsv": "sha256 differs",
                 "data/soundings/extra.json": "not listed"}

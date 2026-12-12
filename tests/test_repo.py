import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("viewer", "data", "flightreplay", "tests", "scripts", "validation", "crosscheck", "docs", ".github", "dev", "runs")
TEXT_EXT = {".py", ".md", ".json", ".csv", ".html", ".htm", ".js", ".css", ".txt", ".toml",
            ".cfg", ".ini", ".yml", ".yaml", ".svg", ".rst"}
SKIP_DIRS = {"__pycache__", ".git", "node_modules", ".pytest_cache", "vendor"}  # vendor: third-party three.js, not ours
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
    for doc in ("README.md", "BUILD_LOG.md", "pyproject.toml"):
        if (ROOT / doc).is_file():
            files.append(ROOT / doc)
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
        if p.name.endswith(".insights.json"):     # optional sidecar copied by 'bundle' (v1 F1)
            assert doc.get("schema") == "flightreplay-insights/1", p.name
            assert (vdir / (p.name[:-len(".insights.json")] + ".json")).is_file(), p.name
            continue
        assert doc.get("schema") == "flightreplay/1", p.name
        assert set(doc) >= {"meta", "events", "vehicles"}, p.name
        n_flights += 1
    assert n_flights >= 1

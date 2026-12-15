"""Round 19 fixes for round 18 finding N1: the verify gate cannot pass while published numbers
or shipped files are false."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import readme_fragments as rf  # noqa: E402


def _verify_all():
    spec = importlib.util.spec_from_file_location("verify_all", ROOT / "scripts" / "verify_all.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_generated_readme_sentence_matches_the_committed_outputs():
    text = (ROOT / "README.md").read_text()
    new, found, unknown = rf.apply(text, ROOT)
    assert not unknown and sorted(set(found)) == sorted(rf.RENDER)
    assert new == text


def test_a_faked_readme_number_is_caught():
    text = (ROOT / "README.md").read_text()
    m = rf.FRAGMENT.search(text, text.index("<!-- gen:orbit_gap -->"))
    faked = text[:m.start(2)] + m.group(2).replace("best joint miss is", "best joint miss is 0.0 and", 1) + text[m.end(2):]
    assert faked != text
    assert rf.apply(faked, ROOT)[0] == text


def test_a_faked_orbit_verdict_changes_the_rendered_sentence(tmp_path):
    """The round 18 tamper: an insights file claims the published pair is reachable."""
    for p in (ROOT / "runs").glob("*/insights.json"):
        d = tmp_path / "runs" / p.parent.name
        d.mkdir(parents=True)
        doc = json.loads(p.read_text())
        if p.parent.name == "ss15":
            doc["orbit_truth"]["joint"]["reachable"] = True
            doc["orbit_truth"]["verdict"] = "not contradicted"
        (d / "insights.json").write_text(json.dumps(doc))
    assert rf.orbit_gap(tmp_path) != rf.orbit_gap(ROOT)
    assert "ss15 the published pair is reachable" in rf.orbit_gap(tmp_path)


def test_tree_compare_flags_any_changed_file_and_only_redraws_of_the_same_chart_data():
    # round 20 (R19-7): a chart is the same when its size and plotted-data hash match and it is not blank
    va = _verify_all()
    chart = "runs/ss15/chart.png"
    state = va.png_state(ROOT / chart)
    assert state is not None and state[1] is not None
    before = {"runs/ss15/insights.json": "a", chart: "x", "README.md": "r"}
    after = {"runs/ss15/insights.json": "b", chart: "y", "README.md": "r", "new.json": "n"}
    diff, png_only = va.compare_trees(before, after, {chart: state})
    assert diff == ["new.json", "runs/ss15/insights.json"] and png_only == [chart]
    diff, png_only = va.compare_trees(before, after, {chart: ((state[0][0] + 1, state[0][1]), state[1])})
    assert chart in diff and png_only == []
    assert va.compare_trees(before, dict(before), {}) == ([], [])
    gone = dict(before)
    del gone["README.md"]
    assert va.compare_trees(before, gone, {})[0] == ["README.md"]


def test_check_mode_requires_a_clean_tree_and_compares_the_tree():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert 'step("check runs on a clean git tree"' in src
    assert 'step("every regenerated file equals the committed file", not diff, detail)' in src
    assert 'step("README generated sentences match the outputs"' in src


def test_ci_runs_the_full_check():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "python scripts/verify_all.py --check" in ci

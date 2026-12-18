"""Round 25 fixes for the round 24 low findings (L1, L2, L4 to L8)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
VIEWER_DATA = sorted(p.name for p in (ROOT / "viewer" / "data").glob("*.json")
                     if "." not in p.stem and p.stem != "index")
README = (ROOT / "README.md").read_text()


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _node(script):
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([NODE, "--input-type=module", "-e", script.replace("@READOUT@", json.dumps(url))],
                       capture_output=True, text=True, timeout=30, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _clock(t):
    s = int(t)
    return "T+%02d:%02d" % (s // 60, s % 60)


def _fmt(t):
    s = int(round(abs(t)))
    return "T+%d:%02d" % (s // 60, s % 60)


# L7: Max Q and plateau apogee times say "about" and why, wherever the viewer prints them ------------

NODE_TIMING = """
import { readFileSync } from 'node:fs';
import { endSummary, endCardText, eventInfo, flagTitle, nextCaption, timingNote } from @READOUT@;
const out = {};
for (const f of %s) {
  const raw = JSON.parse(readFileSync('data/' + f, 'utf8'));
  out[f] = {
    end: endSummary(raw).map((c) => ({ key: c.key, bound: c.bound, t: c.t, window: c.window,
                                       text: endCardText(c, c.vehicle) })),
    events: raw.events.filter((e) => e && typeof e.t === 'number').map((e) => ({
      key: e.key, t: e.t, bound: e.bound == null ? null : e.bound, window: e.window || null,
      info: eventInfo(e, null).lines, title: flagTitle(e), next: nextCaption(e) })),
  };
}
out.notes = [timingNote('max_q', false, [60, 68]), timingNote('max_q', false, null),
             timingNote('apogee', false, null), timingNote('apogee', true, null),
             timingNote('max_q', true, [60, 68]), timingNote('meco', false, null)];
console.log(JSON.stringify(out));
"""


def test_timing_note_rules():
    o = _node(NODE_TIMING % json.dumps(VIEWER_DATA))
    assert o["notes"] == ["q window T+01:00 to T+01:08, biased late", "biased late",
                          "middle of a flat plateau", "", "", ""]


def test_viewer_says_about_for_max_q_and_plateau_apogee_on_every_file():
    o = _node(NODE_TIMING % json.dumps(VIEWER_DATA))
    n_q = n_ap = n_other = 0
    for f in VIEWER_DATA:
        for e in o[f]["events"]:
            approx = e["bound"] is None and e["key"] in ("max_q", "apogee")
            clk = _clock(e["t"])
            if approx:
                note = ("middle of a flat plateau" if e["key"] == "apogee" else
                        "q window %s to %s, biased late" % (_clock(e["window"][0]), _clock(e["window"][1])))
                assert e["next"].endswith("about " + clk), e
                assert ("about " + clk + ", " + note) in e["title"], e
                assert ("time: about %s (%s)" % (_fmt(e["t"]), note)) in e["info"], e
                n_q += e["key"] == "max_q"
                n_ap += e["key"] == "apogee"
            else:
                assert "about" not in e["next"] and "about" not in e["title"], e
                assert not any(x.startswith("time: about") for x in e["info"]), e
                n_other += 1
        for c in o[f]["end"]:
            sub = c["text"]["sub"]
            if c["key"] == "max_q":
                w = c["window"]
                assert sub == "about %s (q window %s to %s, biased late)" % (
                    _clock(c["t"]), _clock(w[0]), _clock(w[1])), (f, sub)
            elif c["key"] == "apogee" and not c["bound"]:
                assert sub.endswith("about %s (middle of a flat plateau)" % _clock(c["t"])), (f, sub)
            else:
                assert "about" not in sub, (f, sub)
    # every Max Q in the demo data has a window; nrol and f9b stage 1 apogees are plateaus
    assert n_q == 3 and n_ap >= 2 and n_other >= 10


def test_max_q_window_in_the_viewer_data_is_the_runs_window():
    for f in VIEWER_DATA:
        raw = json.loads((ROOT / "viewer" / "data" / f).read_text())
        run = json.loads((ROOT / "runs" / f[:-5] / "telemetry.json").read_text())
        mq = [e for e in raw["events"] if e.get("key") == "max_q"]
        rq = [e for e in run["events"] if e.get("key") == "max_q"]
        assert [e["window"] for e in mq] == [e["window"] for e in rq] and mq, f
        for e in mq:
            assert e["window"][0] <= e["t"] <= e["window"][1]


# L2: runs/ holds only what a pipeline run writes ----------------------------------------------------

def _va():
    return _load(ROOT / "scripts" / "verify_all.py", "va_r25")


def test_runs_extra_files():
    va = _va()
    launches = {"ss15", "f9b"}
    ok = ["runs/ss15/" + n for n in va.RUN_FILES] + ["runs/f9b/chart.png", "README.md", "docs/hero.gif"]
    assert va.runs_extra_files(ok, launches) == []
    bad = ["runs/ss15/endcard.png", "runs/ss15/chart_old.png", "runs/xx/chart.png", "runs/ss15/sub/chart.png",
           "runs/note.txt", "runs/ss15/debug.json"]
    assert va.runs_extra_files(ok + bad, launches) == sorted(bad)
    assert va.RUN_FILES == ("chart.png", "glyphs.csv", "insights.json", "readings.csv", "telemetry.csv",
                            "telemetry.json")


def test_committed_runs_hold_only_pipeline_files():
    va = _va()
    tracked = subprocess.run(["git", "ls-files", "runs"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not tracked:
        pytest.skip("not a git checkout")
    launches = {p.name[:-len(".glyphs.csv")] for p in (ROOT / "data" / "glyphs").glob("*.glyphs.csv")}
    assert va.runs_extra_files(tracked, launches) == []
    assert len(tracked) == len(launches) * len(va.RUN_FILES)


# L8: the three checker behaviours the round 24 reviewer's planted bugs showed untested ---------------

def _git_repo(tmp_path):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("runs/*/debug.json\n")
    (tmp_path / "a.txt").write_text("a")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "x"], cwd=tmp_path, check=True, env=env)
    return tmp_path


def test_tree_state_sees_new_untracked_files(tmp_path):
    va = _va()
    root = _git_repo(tmp_path)
    before = va.tree_state(str(root))
    assert set(before) == {".gitignore", "a.txt"}
    (root / "runs" / "ss15").mkdir(parents=True)
    (root / "runs" / "ss15" / "new.csv").write_text("x")          # a new file a regeneration wrote
    (root / "runs" / "ss15" / "debug.json").write_text("{}")      # ignored: not part of the tree
    after = va.tree_state(str(root))
    assert set(after) == {".gitignore", "a.txt", "runs/ss15/new.csv"}
    diff, _ = va.compare_trees(before, after, {})
    assert diff == ["runs/ss15/new.csv"]


def test_restore_charts_puts_the_committed_bytes_back(tmp_path):
    va = _va()
    (tmp_path / "runs" / "a").mkdir(parents=True)
    (tmp_path / "runs" / "a" / "chart.png").write_bytes(b"regenerated")
    (tmp_path / "runs" / "a" / "other.png").write_bytes(b"keep")
    va.restore_charts(str(tmp_path), ["runs/a/chart.png"], {"runs/a/chart.png": b"committed",
                                                              "runs/a/other.png": b"no"})
    assert (tmp_path / "runs" / "a" / "chart.png").read_bytes() == b"committed"
    assert (tmp_path / "runs" / "a" / "other.png").read_bytes() == b"keep"
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    i = src.index('step("every regenerated file equals the committed file", not diff, detail)')
    assert "restore_charts(ROOT, png_only, png_bytes)" in src[i:i + 200]


def test_media_check_covers_svg(tmp_path):
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_r25")
    assert ".svg" in mc.MEDIA_EXT
    (tmp_path / "dev").mkdir()
    (tmp_path / "dev" / "old_figure.svg").write_text("<svg/>")
    (tmp_path / "dev" / "notes.txt").write_text("x")
    assert mc.media_files(str(tmp_path)) == ["dev/old_figure.svg"]


# L1, L4, L5: README sentences say what the outputs show -----------------------------------------------

def test_readme_falcon_peak_speed_check_matches_the_outputs():
    assert "runs list it under `uninformative`" not in README
    assert ("so each run lists it in `incomplete` as `bound_only` and it never reaches the "
            "`uninformative` test (every run's `uninformative` list is empty).") in README
    n = 0
    for p in sorted((ROOT / "runs").glob("*/telemetry.json")):
        a = json.loads(p.read_text())["anomalies"]
        assert a["uninformative"] == [], p
        fam = json.loads((ROOT / "data" / "launches.json").read_text())[p.parent.name]
        if p.parent.name.startswith("ss"):
            continue
        st = [i["status"] for i in a["incomplete"] if i.get("key") == "peak_speed" and i.get("vehicle") == "stage1"]
        assert st == ["bound_only"], (p, st, fam.get("title"))
        n += 1
    assert n == 6


def test_readme_orbit_sentence_matches_orbit_check_json():
    assert "it outputs only the\nlabelled pre-cutoff speed" not in README
    assert "`crosscheck/orbit_check.json` still keeps the pre-cutoff speed and the" in README
    c = json.loads((ROOT / "crosscheck" / "orbit_check.json").read_text())["cases"]["f9b"]
    assert c["assessed"] is False and "not a validation" in c["verdict"]
    for k in ("hypothesis_earth_relative", "hypothesis_inertial", "sensitivity_apogee_km", "pre_cutoff_speed_kmh"):
        assert k in c
    assert "error" not in json.dumps(c).lower()


def test_readme_says_the_mutation_score_is_in_sample():
    i = README.index("<!-- gen:mut_survivors -->")
    assert "This score is in-sample" in README[i:i + 600]

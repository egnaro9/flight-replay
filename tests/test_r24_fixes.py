"""Round 24 fixes for the round 23 findings (M1, M2, L1 to L4)."""
import ast
import hashlib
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


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _va():
    return _load(ROOT / "scripts" / "verify_all.py", "va_r24")


def _node(script):
    """Run a node module script. In CI (where node is installed) a missing node is a failure."""
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([NODE, "--input-type=module", "-e", script.replace("@READOUT@", json.dumps(url))],
                       capture_output=True, text=True, timeout=30, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# M1: the timeline flags and the "NEXT:" caption say lower bound and inferred ----------------------

# The event list is built as viewer/app.js builds it (SHORT labels taken from events.js, round 25), then
# the flag and caption text come from the functions hud.js calls.
NODE_CAPTIONS = """
import { readFileSync } from 'node:fs';
import { flagText, flagTitle, nextCaption } from @READOUT@;
const app = readFileSync('events.js', 'utf8');
const SHORT = eval('(' + app.match(/const SHORT = (\\{[\\s\\S]*?\\});/)[1] + ')');
const out = {};
for (const f of %s) {
  const raw = JSON.parse(readFileSync('data/' + f, 'utf8'));
  const fam = raw.meta.family;
  out[f] = raw.events.filter((e) => e && typeof e.t === 'number').map((e) => {
    const ev = { key: String(e.key || ''), label: String(e.label || e.key || 'Event'), t: e.t,
                 bound: e.bound == null ? null : e.bound, basis: typeof e.basis === 'string' ? e.basis : null };
    ev.title = ev.label.toUpperCase();
    ev.short = SHORT[ev.key] || ev.title.slice(0, 10);
    if (ev.key === 'stage_sep' && fam === 'falcon') { ev.short = 'S2 VIEW'; ev.title = 'STAGE 2 VIEW'; }
    return { key: ev.key, t: ev.t, bound: ev.bound, basis: ev.basis, short: ev.short,
             flag: flagText(ev), title: flagTitle(ev), next: nextCaption(ev) };
  });
}
out.none = [flagText(null), flagTitle(null), nextCaption(null)];
console.log(JSON.stringify(out));
"""


def _clock(t):
    s = int(t)
    return "T+%02d:%02d" % (s // 60, s % 60)


def test_flags_and_next_caption_on_every_viewer_file():
    assert set(VIEWER_DATA) == {"f9b.json", "nrol.json", "ss15.json"}
    out = _node(NODE_CAPTIONS % json.dumps(VIEWER_DATA))
    assert out["none"] == ["", "", ""]
    n_bound = n_inf = 0
    for f in VIEWER_DATA:
        assert out[f], f
        for e in out[f]:
            inf = (e["basis"] or "").startswith("inferred")
            clk = _clock(e["t"])
            if e["bound"] is None:
                # round 25 (R24 L7): Max Q and a plateau apogee are "about" their time
                when = ("about " + clk) if e["key"] in ("max_q", "apogee") else clk
                assert "≥" not in e["flag"]
            elif e["key"] in ("peak_speed", "apogee"):
                when = "lower bound, largest read sample at " + clk
                assert "≥" in e["flag"]
            else:
                when = "at or after " + clk
                assert "≥" in e["flag"]
            assert e["next"] == "NEXT: " + e["short"] + " " + when + (" inferred" if inf else ""), e
            assert ("INFERRED" in e["flag"]) == inf and ("inferred" in e["title"]) == inf
            assert e["flag"].startswith(e["short"]) and when in e["title"]
            n_bound += e["bound"] is not None
            n_inf += inf
    assert n_bound >= 6 and n_inf >= 4
    ss15 = {(e["key"], e["t"]): e for e in out["ss15.json"]}
    # the round 23 reviewer's examples
    assert ss15[("meco", 139)]["next"] == "NEXT: MECO at or after T+02:19 inferred"
    assert ss15[("meco", 139)]["flag"] == "MECO ≥ INFERRED"
    assert ss15[("apogee", 221)]["next"] == "NEXT: APOGEE lower bound, largest read sample at T+03:41"
    assert ss15[("seco", 491)]["next"] == "NEXT: SECO T+08:11 inferred"
    assert ss15[("stage_sep", 145)]["flag"] == "STAGING INFERRED"
    assert ss15[("max_q", 64)]["flag"] == "MAX Q" and ss15[("max_q", 64)]["next"] == "NEXT: MAX Q about T+01:04"
    f9b = {(e["key"], e["t"]): e for e in out["f9b.json"]}
    assert f9b[("peak_speed", 523)]["next"] == "NEXT: V MAX lower bound, largest read sample at T+08:43"


def test_hud_uses_the_qualified_texts():
    hud = (ROOT / "viewer" / "hud.js").read_text()
    assert "import { endCardText, flagText, flagTitle, nextCaption, nowCaption, toastWhen } from './readout.js';" in hud   # round 30 adds two
    assert "s.textContent = flagText(ev);" in hud and "el.title = flagTitle(ev);" in hud
    assert "this._text('capNext', $('cap-next'), next ? nextCaption(next) : '');" in hud
    assert "el.className = 'tl-flag' + (ev.bound != null ? ' bound' : '');" in hud
    assert ".short" not in hud            # no bare event label reaches the timeline or the caption
    css = (ROOT / "viewer" / "style.css").read_text()
    assert ".tl-flag.bound { border-left-style: dashed; }" in css


# M2: every verify_all criterion has a unit test, and main() uses exactly these conditions -----------

def test_accuracy_ok():
    va = _va()
    acc = {"total": {"values": 10, "read_wrong": 0, "filled_wrong": 0}, "skipped_launches": []}
    assert va.accuracy_ok(0, acc) is True
    assert va.accuracy_ok(1, acc) is False
    for k, v in (("values", 0), ("read_wrong", 1), ("filled_wrong", 1)):
        bad = json.loads(json.dumps(acc))
        bad["total"][k] = v
        assert va.accuracy_ok(0, bad) is False, k
    assert va.accuracy_ok(0, dict(acc, skipped_launches=["ss14"])) is False


def test_holdout_timeline_mutation_ok():
    va = _va()
    assert va.holdout_ok(0, {"frozen_sha_ok": True}) is True
    assert va.holdout_ok(0, {"frozen_sha_ok": False}) is False
    assert va.holdout_ok(0, {}) is False and va.holdout_ok(0, None) is False
    assert va.holdout_ok(1, {"frozen_sha_ok": True}) is False
    assert va.timeline_ok(0, [1]) is True and va.timeline_ok(0, []) is False and va.timeline_ok(2, [1]) is False
    mc = {"material_kill_rate": 0.95, "errors": 0, "baseline_failures": 0}
    assert va.mutation_ok(mc) is True
    assert va.mutation_ok(dict(mc, material_kill_rate=0.949)) is False
    assert va.mutation_ok(dict(mc, errors=1)) is False
    assert va.mutation_ok(dict(mc, baseline_failures=1)) is False


def test_orbit_ok():
    va = _va()
    orb = {"hypothesis_earth_relative": {"apogee_minus_published_km": 25}, "hypothesis_inertial": {"perigee_km": -1}}
    assert va.orbit_ok(0, orb) == (True, True)
    assert va.orbit_ok(1, orb) == (True, False)
    assert va.orbit_ok(0, dict(orb, hypothesis_earth_relative={"apogee_minus_published_km": -25.1})) == (True, False)
    assert va.orbit_ok(0, dict(orb, hypothesis_inertial={"perigee_km": 0})) == (True, False)
    assert va.orbit_ok(0, {"assessed": False}) == (False, True)
    assert va.orbit_ok(1, {"assessed": False}) == (False, False)


def test_broken_readers_ok():
    va = _va()
    st = {"detected", "not detected"}
    br = {"control": "c", "members": {"c": {"status": "not detected"}, "a": {"status": "detected"}}}
    assert va.broken_readers_ok(0, br, st) is True
    assert va.broken_readers_ok(1, br, st) is False
    assert va.broken_readers_ok(0, {"control": "c", "members": {"c": {"status": "detected"}, "a": {"status": "detected"}}}, st) is False
    assert va.broken_readers_ok(0, {"control": "c", "members": {"c": {"status": "not detected"}}}, st) is False
    assert va.broken_readers_ok(0, {"control": "c", "members": {"c": {"status": "not detected"}, "a": {"status": "?"}}}, st) is False


def test_pytest_ok():
    va = _va()
    good = "....\n1113 passed in 600.00s (0:10:00)\n"
    assert va.pytest_passed(good) == 1113 and va.pytest_ok(0, good) is True
    assert va.pytest_ok(1, good) is False                                  # the round 23 reviewer's x12
    assert va.pytest_ok(0, "1 failed, 1112 passed in 600s\n") is False
    assert va.pytest_ok(0, "no tests ran in 0.01s\n") is False
    assert va.pytest_ok(0, "1113 passed, 1 error in 600s\n") is False
    assert va.pytest_passed("nothing") == 0


def test_block_and_tool_ok():
    va = _va()
    assert va.block_ok("a", "a") is True and va.block_ok("a", "b") is False   # x03
    assert va.tool_ok(0) is True and va.tool_ok(1) is False and va.tool_ok(2) is False   # x13


# Each step of main() in source order with its pass condition. A one-line edit of any condition
# (the round 23 reviewer's x01, x03, x12, x13) fails here; what each condition means is tested above.
STEPS = [
    ("'check runs on a clean git tree'", "before is not None and dirty == []"),
    ("'one numeric code path (numpy x86-64-v2 baseline, one BLAS thread)'", "not np_probs"),
    ("'inputs and outside reference data match data/INPUTS.sha256 and its pinned hash'", "*inputs_verdict(inputs_manifest)"),
    ("'docs/ media listed in data/MEDIA.json, stale recordings captioned'", "*media_verdict(media_check)"),
    ("'launches with glyph readings found'", "len(todo) > 0"),
    ("f'pipeline {n}'", "rc == 0"),
    ("'runs/*/glyphs.csv equal data/glyphs (the readings each run was made from)'", "not gp"),
    ("'runs/ holds only what the pipeline writes (' + ', '.join(RUN_FILES) + ')'", "not xr"),
    ("'insights sidecars (derived checks, telemetry unchanged)'", "rc == 0"),
    ("'viewer demo data'", "rc == 0"),
    ("'anomaly leave-one-out (scripts/anomaly_loo.py)'", "rc == 0"),
    ("'accuracy: zero read_wrong and zero filled_wrong after cleaning, all sets; independent clock time check ok'", "accuracy_ok(rc, acc)"),
    ("'holdout_r1: frozen hash ok, frozen runs scored, current-code clock time check ok'", "holdout_ok(rc, hold)"),
    ("'timeline check ran'", "timeline_ok(rc, tl)"),
    ("'orbit check: Earth-relative apogee within 25 km of published, inertial suborbital'", "orb_ok"),
    ("'orbit check: not assessed (SECO withheld; no orbit claim is made, not a gate failure)'", "orb_ok"),
    ("f'mutation suite ({which})'", "rc == 0"),
    ("'mutation: current cleaning kills at least 95 percent of material mutants, no grader errors'", "mutation_ok(mc)"),
    ("'broken readers: control not detected, every other member has a status'", "broken_readers_ok(rc, br, BR_STATUS)"),
    ("'pytest'", "pytest_ok(rc, out, a.allow_skips)"),
    ("'README results block matches the regenerated report'", "block_ok(new, readme)"),
    ("'README results block written'", "True"),
    ("'README has the results markers'", "False"),
    ("'README generated sentences match the outputs'", "frag_ok and new == readme"),
    ("'README generated sentences written'", "frag_ok"),
    ("'README hand-written text matches data/README_NUMBERS.lock'", "not lock_problems"),
    ("'readme-test-count'", "tool_ok(rc_rtc)"),
    ("'deadgate (no CI check that cannot fail)'", "tool_ok(rc_dg)"),
    ("'every regenerated file equals the committed file'", "not diff"),
    ("'every regenerated file equals the committed file'", "False"),
]

# the variables in those conditions come from these assignments
ASSIGNED = [
    "gp = run_glyphs_problems(ROOT, todo)",
    "xr = runs_extra_files(cur or {}, set(todo)) if cur is not None else ['git file list not available']",
    "cur = tree_state()",
    "assessed, orb_ok = orbit_ok(rc, orb)",
    "passed = pytest_passed(out)",
    "rc, out, dt = sh([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider'])",
    "rc_rtc, out_rtc, _ = sh([os.path.join(BIN, 'readme-test-count')])",
    "rc_dg, out_dg, _ = sh([os.path.join(BIN, 'deadgate'), '.'])",
    "lock_problems = readme_lock.check(ROOT)",
    "np_probs = numeric_env.problems()",
]


def _main_ast():
    tree = ast.parse((ROOT / "scripts" / "verify_all.py").read_text())
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")


def test_every_step_condition_is_the_tested_one():
    main = _main_ast()
    calls = sorted((c for c in ast.walk(main) if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "step"),
                   key=lambda c: (c.lineno, c.col_offset))
    assert [(ast.unparse(c.args[0]), ast.unparse(c.args[1])) for c in calls] == STEPS
    assigns = {ast.unparse(n) for n in ast.walk(main) if isinstance(n, ast.Assign)}
    for a in ASSIGNED:
        assert a in assigns, a
    # the step that says "written" is only reached in write mode, after the write
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    i = src.index('step("README results block written", True)')
    assert 'open(os.path.join(ROOT, "README.md"), "w").write(new)' in src[i - 200:i]


# L1: runs/<n>/glyphs.csv is checked against data/glyphs ----------------------------------------------

def _glyph_tree(tmp_path, names=("aa", "bb")):
    for n in names:
        (tmp_path / "runs" / n).mkdir(parents=True)
        (tmp_path / "data" / "glyphs").mkdir(parents=True, exist_ok=True)
        (tmp_path / "data" / "glyphs" / f"{n}.glyphs.csv").write_text(f"x\n{n}\n")
        (tmp_path / "runs" / n / "glyphs.csv").write_text(f"x\n{n}\n")
    return tmp_path


def test_run_glyphs_on_the_tree():
    va = _va()
    todo = [p.name.split(".")[0] for p in (ROOT / "data" / "glyphs").glob("*.glyphs.csv")]
    assert len(todo) == 9 and va.run_glyphs_problems(str(ROOT), todo) == []


def test_run_glyphs_catches_a_swapped_copy(tmp_path):
    va = _va()
    root = _glyph_tree(tmp_path)
    assert va.run_glyphs_problems(str(root), ["aa", "bb"]) == []
    shutil.copy(root / "runs" / "aa" / "glyphs.csv", root / "runs" / "bb" / "glyphs.csv")   # the reviewer's T3
    assert va.run_glyphs_problems(str(root), ["aa", "bb"]) == ["runs/bb/glyphs.csv differs from data/glyphs/bb.glyphs.csv"]


def test_run_glyphs_catches_missing_and_orphan_copies(tmp_path):
    va = _va()
    root = _glyph_tree(tmp_path)
    (root / "runs" / "aa" / "glyphs.csv").unlink()
    (root / "runs" / "cc").mkdir()
    (root / "runs" / "cc" / "glyphs.csv").write_text("x\n")
    assert va.run_glyphs_problems(str(root), ["aa", "bb"]) == [
        "runs/aa/glyphs.csv missing", "runs/cc/glyphs.csv has no data/glyphs/cc.glyphs.csv"]


# L2: every image and video outside runs/ is listed; old result figures are gone -----------------------

def _mc(name):
    return _load(ROOT / "scripts" / "media_check.py", name)


def test_media_check_covers_the_whole_tree():
    mc = _mc("mc_r24a")
    assert mc.problems() == []
    files = mc.media_files()
    assert "docs/hero.gif" in files and "dev/gate/boot/sheet.png" in files
    assert not any(f.startswith("runs/") for f in files)
    assert not list((ROOT / "dev" / "gate" / "plots").glob("*.png"))
    listed = json.loads((ROOT / "data" / "MEDIA.json").read_text())
    for k, v in listed.items():
        if not k.startswith("_") and not k.startswith("docs/"):
            assert v["current"] is True and v["what"]
            assert hashlib.sha256((ROOT / k).read_bytes()).hexdigest() == v["sha256"]


def _media_root(tmp_path):
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / "data" / "MEDIA.json", tmp_path / "data" / "MEDIA.json")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    listed = json.loads((ROOT / "data" / "MEDIA.json").read_text())
    for k in listed:
        if not k.startswith("_") and not k.startswith("docs/"):
            (tmp_path / k).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / k, tmp_path / k)
    return tmp_path


def test_media_check_catches_media_outside_docs(tmp_path):
    mc = _mc("mc_r24b")
    root = _media_root(tmp_path)
    assert mc.problems(str(root)) == []
    (root / "dev" / "gate" / "plots").mkdir(parents=True)
    (root / "dev" / "gate" / "plots" / "ss15_proof.png").write_bytes(b"\x89PNG old figure")
    (root / "runs" / "ss15").mkdir(parents=True)
    (root / "runs" / "ss15" / "chart.png").write_bytes(b"\x89PNG generated")     # runs/ is verify_all's
    assert mc.problems(str(root)) == [("dev/gate/plots/ss15_proof.png", "media file outside docs/ and runs/ not listed")]


def test_media_check_outside_docs_must_be_current_with_a_note(tmp_path):
    mc = _mc("mc_r24c")
    root = _media_root(tmp_path)
    m = json.loads((root / "data" / "MEDIA.json").read_text())
    m["dev/gate/boot/sheet.png"]["current"] = False
    m["dev/gate/boot2/sheet.png"]["what"] = " "
    (root / "data" / "MEDIA.json").write_text(json.dumps(m))
    pr = mc.problems(str(root))
    assert ("dev/gate/boot/sheet.png", "not current outside docs/, where no caption is shown: delete it") in pr
    assert ("dev/gate/boot2/sheet.png", 'outside docs/ and listed without a "what" note') in pr
    assert len(pr) == 2


# L3: what "removed" counts is said in the report ------------------------------------------------------

def test_removed_note():
    va = _va()
    rows = [{"status": "frozen", "final": 1.0}] * 3 + [{"status": "recovering", "final": 2.0},
                                                       {"status": "missing", "final": None}]
    note = va.removed_note(rows)
    assert ("4 of the 5 keep a value there under their status (frozen 3, recovering 1) and 1 have none "
            "(missing 1).") in note
    assert note.startswith("Removed counts the values whose final status is neither read nor filled")
    assert "none of the 1 keep a value there and 1 have none (missing 1)." in va.removed_note([{"status": "missing", "final": None}])


def test_removed_note_in_the_report_matches_accuracy_json():
    va = _va()
    acc = json.loads((ROOT / "validation" / "results" / "accuracy.json").read_text())
    note = va.removed_note(acc["removed_rows"]).strip()
    assert len(acc["removed_rows"]) == acc["total"]["removed"]
    assert note in (ROOT / "validation" / "results" / "REPORT.md").read_text()
    assert note in (ROOT / "README.md").read_text()
    assert "removed (any other final status:" in (ROOT / "validation" / "accuracy.py").read_text()


# L4: an upper stage is not "assessed" on the combined stack's samples ------------------------------

def test_engine_upper_stage_stack_phase_only():
    from flightreplay.insights import engine

    def veh(n, ok_from=0, ok_to=None):
        t = [float(i) for i in range(n)]
        st = ["read" if ok_from <= x and (ok_to is None or x <= ok_to) else "missing" for x in t]
        return {"t": t, "proper_g": [1.5] * n, "speed_status": st, "g_status": ["read"] * n}

    def item(doc, v):
        return [i for i in engine.section(doc, {})["engine_out_candidates"] if i["vehicle"] == v][0]

    doc = {"vehicles": {"stage1": veh(200), "stage2": veh(200, 0, 152)},
           "events": [{"key": "meco", "vehicle": "stage1", "t": 150.0}],
           "events_withheld": [{"key": "stage_sep", "vehicle": "stage2", "t": 165.0, "reason": "x"}]}
    s2 = item(doc, "stage2")
    assert s2["status"] == engine.STACK_REASON % 165.0 and s2["assessed_spans"] == []
    assert "T+165 s" in s2["status"]
    assert item(doc, "stage1")["status"] == "assessed"            # the stack phase is stage 1's own thrust
    doc["vehicles"]["stage2"] = veh(400, 0, 399)
    s2 = item(doc, "stage2")
    assert s2["status"] == "assessed" and s2["assessed_spans"][0][0] == 166.0
    doc["events_withheld"] = []                                   # no separation: MECO + 3 s
    assert item(doc, "stage2")["assessed_spans"][0][0] == 154.0
    doc["events"] = []                                            # neither
    assert item(doc, "stage2")["status"] == engine.STACK_UNKNOWN
    assert item(doc, "stage1")["status"] == "assessed"


def test_engine_f9b_stage2_on_the_committed_run():
    ins = json.loads((ROOT / "runs" / "f9b" / "insights.json").read_text())["engine_inferred"]
    s2 = [i for i in ins["engine_out_candidates"] if i["vehicle"] == "stage2"][0]
    assert s2["status"].startswith("not assessed: the only usable samples are combined-stack readings")
    assert s2["assessed_spans"] == []

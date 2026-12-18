"""Round 20 fixes for the round 19 findings (R19-1 lock, R19-2, R19-3, R19-5, R19-6, R19-7, R19-10)."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from flightreplay import pipeline  # noqa: E402
from flightreplay.charts import png_text, DATA_KEY  # noqa: E402
from flightreplay.insights import engine  # noqa: E402

RUNS = sorted(p.parent.name for p in (ROOT / "runs").glob("*/telemetry.json"))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _tel(run):
    return json.loads((ROOT / "runs" / run / "telemetry.json").read_text())


# R19-1: the README's hand-written numbers are locked --------------------------------------------

def _lock_copy(tmp_path):
    rl = _load(ROOT / "scripts" / "readme_lock.py", "readme_lock_t")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / rl.LOCK, tmp_path / rl.LOCK)
    for pat in rl.OUTPUT_GLOBS:
        for p in ROOT.glob(pat):
            rel = p.relative_to(ROOT)
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, tmp_path / rel)
    return rl


def test_readme_matches_its_number_lock():
    rl = _load(ROOT / "scripts" / "readme_lock.py", "readme_lock_t")
    assert rl.check(str(ROOT)) == []


def test_an_edited_hand_written_number_fails_the_lock(tmp_path):
    rl = _lock_copy(tmp_path)
    assert rl.check(str(tmp_path)) == []
    text = (tmp_path / "README.md").read_text()
    i = text.index("**Numbers in this README.**")
    j = text.index("\n\n", i)
    para = text[i:j]
    digit = next(k for k, ch in enumerate(para) if ch.isdigit())
    edited = para[:digit] + str((int(para[digit]) + 1) % 10) + para[digit + 1:]
    (tmp_path / "README.md").write_text(text[:i] + edited + text[j:])
    problems = rl.check(str(tmp_path))
    assert any("changed or new paragraph" in p for p in problems)
    assert any("locked paragraph changed or removed" in p for p in problems)


def test_a_new_paragraph_with_a_number_fails_the_lock(tmp_path):
    rl = _lock_copy(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text(readme.read_text() + "\nThe reader is 99.9 percent accurate.\n")
    assert rl.check(str(tmp_path)) == ["changed or new paragraph: 'The reader is 99.9 percent accurate.'"]


def test_changed_outputs_fail_the_lock_until_it_is_renewed(tmp_path):
    rl = _lock_copy(tmp_path)
    p = tmp_path / "runs" / "ss15" / "insights.json"
    p.write_text(p.read_text() + " ")
    problems = rl.check(str(tmp_path))
    assert len(problems) == 1 and "outputs changed" in problems[0]
    (tmp_path / rl.LOCK).write_text(rl.render(str(tmp_path)))
    assert rl.check(str(tmp_path)) == []


def test_generated_text_is_outside_the_lock(tmp_path):
    rl = _lock_copy(tmp_path)
    readme = tmp_path / "README.md"
    text = readme.read_text()
    m = __import__("readme_fragments").FRAGMENT.search(text, text.index("<!-- gen:test_count -->"))
    readme.write_text(text[:m.start(2)] + "1 test" + text[m.end(2):])
    assert rl.check(str(tmp_path)) == []


def test_verify_all_checks_the_lock_and_never_renews_it():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert 'README hand-written text matches data/README_NUMBERS.lock' in src
    assert "readme_lock.check(ROOT)" in src
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "readme_lock.render" not in code and "README_NUMBERS.lock\", \"w\"" not in code


def test_new_fragments_render_from_the_outputs():
    import readme_fragments as rf
    out = rf.RENDER["holdout_n"](ROOT)
    assert out.endswith(" values") and int(out.split()[0]) > 0
    assert rf.RENDER["model_span_s"](ROOT).endswith(" s")
    loo = json.loads((ROOT / "validation" / "results" / "anomaly_loo.json").read_text())
    n = loo["event_false_flags"]
    assert rf.RENDER["loo_count"](ROOT) == (
        f"{n} false flag{'s' if n != 1 else ''} in {loo['event_compared']} comparisons")


# R19-2: bounds are never compared as exact times --------------------------------------------------

def test_timeline_rows_for_lower_bounds_carry_no_difference():
    rows = json.loads((ROOT / "crosscheck" / "timeline_check.json").read_text())["rows"]
    bound = [r for r in rows if r["derived_bound"]]
    assert {(r["launch"], r["event"]) for r in bound} >= {("ss13", "meco"), ("ss14", "meco"), ("ss15", "meco")}
    for r in bound:
        assert r["derived_minus_spacex_s"] is None and r["derived_minus_callout_s"] is None, r
    for r in rows:
        if r["derived_t"] is not None:
            assert r["derived_basis"] is not None, r


# R19-5: engine events say they are inferred -------------------------------------------------------

@pytest.mark.parametrize("run", RUNS)
def test_every_event_has_a_basis_and_engine_events_are_inferred(run):
    doc = _tel(run)
    for e in doc["events"]:
        assert e.get("basis"), (run, e["key"])
        if e["key"] in pipeline.ENGINE_KEYS:
            assert e["basis"] == pipeline.BASIS_INFERRED, (run, e["key"])


def test_event_basis_rules():
    assert pipeline.event_basis("meco", "falcon9") == pipeline.BASIS_INFERRED
    assert pipeline.event_basis("stage_sep", "starship") == pipeline.BASIS_INFERRED
    assert pipeline.event_basis("stage_sep", "falcon9") != pipeline.BASIS_INFERRED
    assert pipeline.event_basis("apogee", "starship") == "read from the overlay"
    assert "USSA76" in pipeline.event_basis("max_q", "falcon9")


# R19-10: a lower-bound guard event is not reported as lost -----------------------------------------

def test_engine_out_lists_only_guards_withheld_without_a_time():
    doc = {"events": [{"key": "meco", "t": 139.0, "vehicle": "booster", "bound": "lower"}],
           "events_withheld": [{"key": "meco", "t": 139.0}, {"key": "seco", "t": None},
                               {"key": "stage_sep", "t": float("nan")}, {"key": "boostback_start", "t": None}],
           "vehicles": {"booster": {}}}
    items = engine._engine_out(doc, {})
    assert items
    warn = items[0]["warnings"]
    assert sorted(w.rsplit(": ", 1)[1] for w in warn) == ["seco", "stage_sep"]


@pytest.mark.parametrize("run", RUNS)
def test_engine_out_warnings_in_the_outputs(run):
    ins = json.loads((ROOT / "runs" / run / "insights.json").read_text())
    tel = _tel(run)
    timeless = {w["key"] for w in tel.get("events_withheld", [])
                if engine._is_guard(w.get("key")) and not np.isfinite(w["t"] if isinstance(w.get("t"), (int, float)) else np.nan)}
    for item in ins.get("engine_out_candidates", []):
        lost = {w.rsplit(": ", 1)[1] for w in item.get("warnings", []) if "cannot be guarded" in w}
        assert lost == timeless, (run, lost, timeless)


# R19-7: charts carry the hash of what they plot and are not blank ---------------------------------

@pytest.mark.parametrize("run", RUNS)
def test_chart_has_a_data_hash_and_is_not_blank(run):
    va = _load(ROOT / "scripts" / "verify_all.py", "verify_all_t")
    p = ROOT / "runs" / run / "chart.png"
    h = png_text(str(p), DATA_KEY)
    assert h is not None and len(h) == 64 and all(c in "0123456789abcdef" for c in h)
    assert not va.png_blank(str(p))


def test_a_blank_chart_or_a_changed_data_hash_is_a_difference(tmp_path, monkeypatch):
    va = _load(ROOT / "scripts" / "verify_all.py", "verify_all_t")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    blank = tmp_path / "blank.png"
    plt.figure(figsize=(2, 2)).savefig(blank)
    plt.close("all")
    assert va.png_blank(str(blank))
    rel = "runs/ss15/chart.png"
    state = va.png_state(str(ROOT / rel))
    assert state[1] is not None
    before, after = {rel: "a"}, {rel: "b"}
    assert va.compare_trees(before, after, {rel: state}) == ([], [rel])
    assert va.compare_trees(before, after, {rel: (state[0], "0" * 64)})[0] == [rel]
    monkeypatch.setattr(va, "png_blank", lambda path: True)
    assert va.compare_trees(before, after, {rel: state})[0] == [rel]


# R19-6: the leave-one-out run is a verify step ------------------------------------------------------

def test_leave_one_out_is_a_verify_step():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert 'sh([PY, "scripts/anomaly_loo.py"])' in src
    loo = json.loads((ROOT / "validation" / "results" / "anomaly_loo.json").read_text())
    assert loo["event_compared"] > 0 and isinstance(loo["flights_with_false_flags"], list)


# R19-3: the viewer's end card shows bounds, withheld and inferred events as such -------------------

NODE_END = """
import { endSummary } from %s;
const raw = {
  events: [
    { key: 'max_q', t: 62, value: 31.24, vehicle: 'booster', basis: 'derived from overlay speed' },
    { key: 'meco', t: 139, value: 5900, vehicle: 'booster', bound: 'lower', basis: 'inferred from overlay speed' },
    { key: 'peak_speed', t: 141, value: 5950, vehicle: 'booster', bound: 'lower' },
    { key: 'peak_speed', t: 500, value: 26000, vehicle: 'ship', bound: 'lower' },
    { key: 'apogee', t: null, value: 999 },
  ],
  events_withheld: [{ key: 'seco', t: null, reason: 'overlay frozen' }, { key: 'apogee', t: 425 }],
};
console.log(JSON.stringify({ end: endSummary(raw), empty: endSummary(null) }));
"""


def test_end_card_marks_bounds_inferred_and_withheld():
    node = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
    if node is None:
        if __import__("os").environ.get("CI"):  # round 22: in CI the viewer tests must run
            pytest.fail("node not on PATH in CI")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([node, "--input-type=module", "-e", NODE_END % json.dumps(url)],
                       capture_output=True, text=True, timeout=15, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    cells = {c["key"]: c for c in out["end"]}
    assert out["empty"] == []
    assert cells["max_q"]["bound"] is False and cells["max_q"]["inferred"] is False
    assert cells["meco"]["bound"] is True and cells["meco"]["inferred"] is True
    assert cells["peak_speed"]["value"] == 26000 and cells["peak_speed"]["bound"] is True
    assert cells["seco"]["withheld"] is True and cells["seco"]["value"] is None
    assert cells["apogee"]["withheld"] is True and cells["apogee"]["value"] is None


def test_hud_words_for_bounds_and_inferred():
    # round 21 (R20 F3): the words moved to readout.js endCardText, tested in test_r21_fixes.py
    ro = (ROOT / "viewer" / "readout.js").read_text()
    assert "'at or after '" in ro and "'at least '" in ro and "'inferred'" in ro
    assert "endCardText(c, veh)" in (ROOT / "viewer" / "hud.js").read_text()


def test_timeline_check_recomputes_to_the_committed_file():
    tc = _load(ROOT / "crosscheck" / "timeline_check.py", "timeline_check_t")
    doc = json.loads(json.dumps(tc.build()))
    assert doc == json.loads((ROOT / "crosscheck" / "timeline_check.json").read_text())


def test_a_drawn_chart_carries_the_hash_of_its_data(tmp_path):
    import pandas as pd
    from flightreplay.charts import proof_chart, chart_data_sha256
    t = np.arange(0.0, 60.0)
    d = pd.DataFrame({"mt": t, "speed_kmh": 50 * t, "alt_km": 0.2 * t, "alt_status": ["read"] * len(t),
                      "proper_g": 1 + 0.01 * t, "accel_g": 0.01 * t, "q_kpa": np.sin(t / 20) * 30})
    ev = [{"key": "max_q", "label": "Max Q", "t": 31, "value": 30.0, "vehicle": "booster"}]
    out = tmp_path / "chart.png"
    proof_chart({"booster": d}, ev, "test flight", out)
    assert png_text(str(out), DATA_KEY) == chart_data_sha256({"booster": d}, ev, "test flight")
    assert chart_data_sha256({"booster": d}, ev, "other") != chart_data_sha256({"booster": d}, ev, "test flight")


def test_insights_rebuild_to_the_committed_file_with_event_bases():
    from flightreplay.insights import build as ib
    doc = json.loads(json.dumps(ib.build(ROOT / "runs" / "ss15", root=ROOT), sort_keys=True))
    assert doc == json.loads((ROOT / "runs" / "ss15" / "insights.json").read_text())
    events = [e for e in doc["events"] if e["key"] == "meco"]
    assert events and all(e["basis"] == pipeline.BASIS_INFERRED for e in events)


def test_the_lock_step_fails_when_the_lock_has_problems():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert 'step("README hand-written text matches data/README_NUMBERS.lock", not lock_problems,' in src

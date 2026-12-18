"""Round 21 fixes for the round 20 findings (F1 to F9)."""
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

from flightreplay import charts  # noqa: E402
from flightreplay.charts import png_text, DATA_KEY  # noqa: E402

RUNS = sorted(p.parent.name for p in (ROOT / "runs").glob("*/telemetry.json"))
NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _va():
    return _load(ROOT / "scripts" / "verify_all.py", "verify_all_r21")


def _node(script):
    if NODE is None:
        if __import__("os").environ.get("CI"):  # round 22: in CI the viewer tests must run
            pytest.fail("node not on PATH in CI")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([NODE, "--input-type=module", "-e", script.replace("@READOUT@", json.dumps(url))],
                       capture_output=True, text=True, timeout=20, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# F1: the viewer shows only evidence values ----------------------------------------------------------

NODE_SAMPLE = """
import { readFileSync } from 'node:fs';
import { isEvidence, interpAt, evidenceMax, statusKeys } from @READOUT@;
const out = {};
for (const [run, veh, lo, hi] of [['f9b', 'stage2', 524, 530], ['nrol', 'stage1', 375, 395]]) {
  const d = JSON.parse(readFileSync('data/' + run + '.json', 'utf8')).vehicles[veh];
  const rows = [];
  for (let i = 0; i < d.t.length; i++) {
    if (d.t[i] >= lo && d.t[i] <= hi) rows.push({
      t: d.t[i], status: d.speed_status[i], ev: isEvidence(d, 'speed_kmh', i),
      s: interpAt(d, 'speed_kmh', i), s5: interpAt(d, 'speed_kmh', i + 0.5),
      q: interpAt(d, 'q_kpa', i), a: interpAt(d, 'accel_g', i) });
  }
  const m = evidenceMax(d, 'speed_kmh');
  let rawMax = 0; for (const x of d.speed_kmh) if (typeof x === 'number' && x > rawMax) rawMax = x;
  out[run] = { rows, max: m.value, maxStatus: d.speed_status[m.index], rawMax };
}
const syn = { t: [0, 1, 2, 3], speed_kmh: [10, 20, 30, 40], speed_status: ['ok', 'ok', 'frozen', 'ok'],
              alt_km: [1, 2, 3, 4], alt_status: ['ok', 'ok', 'ok', 'offset'] };
out.syn = { mid: interpAt(syn, 'speed_kmh', 0.5), held: interpAt(syn, 'speed_kmh', 1.5),
            frozen: interpAt(syn, 'speed_kmh', 2.2), q: statusKeys(syn, 'q_kpa'),
            altOffset: interpAt(syn, 'alt_km', 3), altHeld: interpAt(syn, 'alt_km', 2.5),
            none: evidenceMax({ t: [0], speed_kmh: [5], speed_status: ['frozen'] }, 'speed_kmh'),
            pg: statusKeys({ g_status: ['ok'] }, 'proper_g'), pgNo: statusKeys({}, 'proper_g'),
            pgFrozen: interpAt({ t: [0, 1], proper_g: [1, 2], g_status: ['ok', 'frozen'], speed_status: ['ok', 'ok'],
                                 alt_status: ['ok', 'ok'] }, 'proper_g', 1),
            pgSpeedFrozen: interpAt({ t: [0, 1], proper_g: [1, 2], g_status: ['read', 'read'],
                                      speed_status: ['ok', 'frozen'], alt_status: ['ok', 'ok'] }, 'proper_g', 1),
            go: statusKeys({}, 'g_overlay') };
console.log(JSON.stringify(out));
"""


def test_viewer_shows_no_frozen_speed_as_a_value():
    out = _node(NODE_SAMPLE)
    for run in ("f9b", "nrol"):
        rows = out[run]["rows"]
        assert rows and all(r["status"] == "frozen" for r in rows), run
        for r in rows:
            assert r["ev"] is False and r["s"] is None and r["s5"] is None
            assert r["q"] is None and r["a"] is None
        assert out[run]["maxStatus"] not in ("frozen", "offset", "recovering", "dropped")
    assert out["f9b"]["rawMax"] >= 27757 > out["f9b"]["max"]


def test_viewer_sampling_holds_and_never_bridges():
    s = _node(NODE_SAMPLE)["syn"]
    assert s["mid"] == 15 and s["held"] == 20 and s["frozen"] is None
    assert s["q"] == ["speed_status", "alt_status"]
    assert s["altOffset"] is None and s["altHeld"] == 3
    assert s["none"] == {"value": 0, "index": -1}
    # round 22 (R21 M2): proper g rests on speed and altitude; the overlay G on its own status
    assert s["pg"] == ["speed_status", "alt_status"] and s["pgNo"] == s["pg"]
    assert s["pgFrozen"] == 2 and s["pgSpeedFrozen"] is None and s["go"] == ["g_status"]


def test_app_and_charts_use_the_evidence_sampling():
    app = (ROOT / "viewer" / "flight.js").read_text()   # round 26: the flight model moved to flight.js
    assert "v.sample = (key, tt) => interpAt(d, key, v.fidx(tt));" in app
    assert "evidenceMax(d, 'speed_kmh')" in app and "evidenceMax(d, 'alt_km')" in app
    assert "evidenceMax(d, 'q_kpa')" in app
    cj = (ROOT / "viewer" / "charts.js").read_text()
    assert "!v.ok(def.key, i)" in cj


def test_chart_series_mask_frozen_samples():
    d = {"speed_kmh": [1.0, 2.0, 3.0], "speed_status": ["ok", "frozen", "ok"],
         "alt_km": [5.0, 6.0, 7.0], "alt_status": ["ok", "ok", "dropped"],
         "q_kpa": [1.0, 1.0, 1.0], "accel_g": [0.1, 0.2, 0.3], "proper_g": [1.0, 1.0, 1.0]}
    assert np.isnan(charts.evidence(d, "speed_kmh")).tolist() == [False, True, False]
    assert np.isnan(charts.evidence(d, "alt_km")).tolist() == [False, False, True]
    assert np.isnan(charts.evidence(d, "q_kpa")).tolist() == [False, True, True]
    assert np.isnan(charts.evidence(d, "accel_g")).tolist() == [False, True, True]
    # round 22 (R21 M2): proper g rests on speed and altitude, whatever the overlay G status says
    assert np.isnan(charts.evidence(d, "proper_g")).tolist() == [False, True, True]
    d["g_status"] = ["frozen", "ok", "ok"]
    assert np.isnan(charts.evidence(d, "proper_g")).tolist() == [False, True, True]


def test_chart_hash_covers_masking_and_event_notes():
    import pandas as pd
    d = pd.DataFrame({"mt": [0.0, 1.0, 2.0], "speed_kmh": [1.0, 2.0, 3.0], "speed_status": ["ok"] * 3,
                      "alt_km": [1.0, 2.0, 3.0], "alt_status": ["ok"] * 3, "proper_g": [1.0] * 3,
                      "accel_g": [0.1] * 3, "q_kpa": [1.0] * 3})
    ev = [{"key": "meco", "vehicle": None, "label": "MECO", "t": 1, "value": None}]
    h0 = charts.chart_data_sha256({"a": d}, ev, "x")
    d2 = d.copy()
    d2.loc[1, "speed_status"] = "frozen"
    assert charts.chart_data_sha256({"a": d2}, ev, "x") != h0
    ev2 = [dict(ev[0], label="MECO!")]
    assert charts.chart_data_sha256({"a": d}, ev2, "x") != h0
    assert charts.event_note(ev[0]) == "MECO " + charts.fmt_t(1)


def test_proof_chart_draws_evidence_only_and_notes_from_event_note(tmp_path, monkeypatch):
    import pandas as pd
    import matplotlib.axes
    drawn, notes = [], []
    real_plot, real_ann = matplotlib.axes.Axes.plot, matplotlib.axes.Axes.annotate

    def plot(self, *a, **k):
        for x in a:
            if hasattr(x, "__len__") and not isinstance(x, str):
                drawn.append(np.asarray(x, dtype=float))
        return real_plot(self, *a, **k)

    def ann(self, text, *a, **k):
        notes.append(text)
        return real_ann(self, text, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "plot", plot)
    monkeypatch.setattr(matplotlib.axes.Axes, "annotate", ann)
    t = np.arange(0.0, 40.0)
    st = ["read"] * 40
    st[20:25] = ["frozen"] * 5
    d = pd.DataFrame({"mt": t, "speed_kmh": np.where(np.arange(40) >= 20, 0, 10 * t), "speed_status": st,
                      "alt_km": 0.2 * t, "alt_status": ["read"] * 40, "proper_g": np.ones(40),
                      "accel_g": np.full(40, 0.5), "q_kpa": np.full(40, 3.0)})
    d.loc[20:24, ["speed_kmh", "accel_g", "q_kpa", "proper_g"]] = 77777.0
    ev = [{"key": "meco", "label": "MECO", "t": 15, "value": None, "vehicle": "booster"}]
    charts.proof_chart({"booster": d}, ev, "t", tmp_path / "c.png")
    assert drawn and not any((x == 77777.0).any() for x in drawn)
    assert charts.event_note(ev[0]) in notes


# F3, F4: the end card's words -----------------------------------------------------------------------

NODE_END = """
import { endCardText, endSummary } from @READOUT@;
const raw = {
  events: [
    { key: 'max_q', t: 62, value: 31.24, vehicle: 'booster', basis: 'derived from overlay speed' },
    { key: 'meco', t: 139, value: 5900, vehicle: 'booster', bound: 'lower', basis: 'inferred from overlay speed' },
    { key: 'peak_speed', t: 523, value: 27731, vehicle: 'stage2', bound: 'lower' },
    { key: 'apogee', t: 3725, value: 210.54, vehicle: 'ship', bound: 'lower' },
  ],
  events_withheld: [{ key: 'seco', t: null, reason: 'overlay frozen' }],
};
const out = {};
for (const c of endSummary(raw)) out[c.key] = endCardText(c, c.vehicle === 'stage2' ? 'Stage 2' : 'Ship');
out.none = endCardText(null, 'Ship');
console.log(JSON.stringify(out));
"""


def test_end_card_text():
    o = _node(NODE_END)
    # round 25 (R24 L7): Max Q is "about" its time and biased late (no window in this event)
    assert o["max_q"] == {"value": "31.2", "unit": "kPa", "sub": "about T+01:02 (biased late)"}
    assert o["peak_speed"] == {"value": "at least 27,731", "unit": "km/h",
                               "sub": "Stage 2 largest read sample at T+08:43"}
    assert o["apogee"] == {"value": "at least 210.5", "unit": "km",
                           "sub": "Ship largest read sample at T+01:02:05"}
    assert o["meco"] == {"value": "at least 5,900", "unit": "km/h", "sub": "at or after T+02:19 inferred"}
    assert o["seco"] == {"value": "withheld", "unit": "", "sub": "not reported, see warnings"}
    assert o["none"] == o["seco"]


def test_hud_takes_the_end_card_words_from_readout():
    hud = (ROOT / "viewer" / "hud.js").read_text()
    assert "import { endCardText, flagText, flagTitle, nextCaption, nowCaption, toastWhen } from './readout.js';" in hud   # round 24; round 30 adds two
    assert "const x = endCardText(c, veh);" in hud
    assert "'at or after '" not in hud


# F2: --check looks at the committed chart pixels ----------------------------------------------------

def _fig(path, draw):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(16, 12), dpi=100)
    draw(fig)
    fig.savefig(path)
    plt.close("all")


def test_a_near_blank_chart_is_blank(tmp_path):
    va = _va()
    p = tmp_path / "near.png"
    _fig(p, lambda f: f.patches.append(__import__("matplotlib").patches.Rectangle(
        (0.1, 0.1), 60 / 1600, 40 / 1200, transform=f.transFigure, figure=f, color="k")))
    assert va.png_blank(str(p))
    assert va.png_blank(np.zeros((0, 0))) and va.png_blank(str(tmp_path / "missing.png"))


@pytest.mark.parametrize("run", RUNS)
def test_committed_charts_are_not_blank_and_match_their_own_state(run):
    va = _va()
    p = str(ROOT / "runs" / run / "chart.png")
    st = va.png_state(p)
    assert st[1] is not None and not va.png_blank(st[2])
    assert va.same_chart(st, st)


def test_another_flights_chart_with_a_copied_hash_is_a_difference():
    va = _va()
    a = va.png_state(str(ROOT / "runs" / "f9b" / "chart.png"))
    b = va.png_state(str(ROOT / "runs" / "old23" / "chart.png"))
    forged = (b[0], a[1], b[2])          # old23's pixels carrying f9b's hash
    assert a[0] == b[0] and not va.same_chart(a, forged)
    assert not va.same_chart(a, (a[0], None, a[2]))
    assert not va.same_chart(None, a)


def test_compare_trees_flags_forged_and_blank_committed_charts(tmp_path, monkeypatch):
    va = _va()
    rel = "runs/f9b/chart.png"
    real = va.png_state(str(ROOT / rel))
    other = va.png_state(str(ROOT / "runs" / "old23" / "chart.png"))
    before, after = {rel: "a"}, {rel: "b"}
    assert va.compare_trees(before, after, {rel: real}) == ([], [rel])
    assert va.compare_trees(before, after, {rel: (real[0], real[1], other[2])})[0] == [rel]
    blank = np.ones_like(real[2])
    assert va.compare_trees(before, after, {rel: (real[0], real[1], blank)})[0] == [rel]
    monkeypatch.setattr(va, "png_blank", lambda x: True)
    assert va.compare_trees({rel: "a"}, {rel: "a"}, {rel: real})[0] == [rel]


def test_the_chart_tolerance_is_below_the_gap_between_flights():
    va = _va()
    states = {r: va.png_state(str(ROOT / "runs" / r / "chart.png")) for r in RUNS}
    gaps = [float(np.abs(va.thumb(states[x][2]) - va.thumb(states[y][2])).mean())
            for i, x in enumerate(RUNS) for y in RUNS[i + 1:] if states[x][2].shape == states[y][2].shape]
    assert gaps and min(gaps) > 2 * va.THUMB_TOL
    for r in RUNS:
        assert va.ink(states[r][2]) > 2 * va.INK_MIN


# F5: every README paragraph is locked ---------------------------------------------------------------

def test_a_digitless_paragraph_edit_fails_the_lock(tmp_path):
    rl = _load(ROOT / "scripts" / "readme_lock.py", "readme_lock_r21")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / rl.LOCK, tmp_path / rl.LOCK)
    for pat in rl.OUTPUT_GLOBS:
        for p in ROOT.glob(pat):
            rel = p.relative_to(ROOT)
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, tmp_path / rel)
    assert rl.check(str(tmp_path)) == []
    txt = (tmp_path / "README.md").read_text()
    old = "The frozen thresholds file is not changed"
    assert old in txt
    (tmp_path / "README.md").write_text(txt.replace(old, "The frozen thresholds file is rewritten", 1))
    assert rl.check(str(tmp_path))
    (tmp_path / "README.md").write_text(txt + "\nA new paragraph without any digits.\n")
    assert rl.check(str(tmp_path))


# F6, F8, F9: README text about bounds and the frozen thresholds -------------------------------------

def test_readme_names_every_lower_bound_event():
    txt = (ROOT / "README.md").read_text()
    assert txt.count("peak speed, apogee and the Starship booster MECO") >= 2


def test_new_fragments_render():
    rf = _load(ROOT / "scripts" / "readme_fragments.py", "readme_fragments_r21")
    fs = rf.frozen_stale(str(ROOT))
    assert "baseline times are events that the current pipeline withholds" in fs
    assert "now a lower bound" in fs
    nc = rf.ng25_frozen_cells(str(ROOT))
    assert "empty" in nc and "frozen" in nc
    tel = json.loads((ROOT / "runs" / "ng25" / "telemetry.json").read_text())
    cg = rf.chart_gap(str(ROOT))
    assert "closest pair" in cg and "percent of pixels" in cg
    for name in ("frozen_stale", "ng25_frozen_cells", "chart_gap"):
        assert name in rf.RENDER
    assert tel


# F7: the orbit check carries no CelesTrak figure ----------------------------------------------------

def test_orbit_check_has_no_celestrak_figure():
    src = (ROOT / "crosscheck" / "orbit_check.py").read_text()
    assert "celestrak_current" not in src
    for p in ROOT.glob("**/orbit_check.json"):
        assert "celestrak" not in p.read_text().lower(), p


def test_no_flag_rests_on_a_stale_frozen_baseline_time():
    """The README says no flag rests on the frozen baseline times that are now withheld or moved."""
    rf = _load(ROOT / "scripts" / "readme_fragments.py", "readme_fragments_r21b")
    gone, moved = rf._frozen_vs_now(str(ROOT))
    stale = {(k, v) for n, k, v, *_ in gone + moved}
    assert stale
    for run in RUNS:
        tel = json.loads((ROOT / "runs" / run / "telemetry.json").read_text())
        for f in tel["anomalies"]["flags"]:
            if f.get("kind") == "event":
                assert (f["key"], f.get("vehicle")) not in stale, (run, f)

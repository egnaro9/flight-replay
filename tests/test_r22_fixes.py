"""Round 22 fixes for the round 21 findings (M1 to M3, L1 to L7)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
# every flight's end card, from the viewer bundles and from each run's telemetry.json (same schema)
VIEWER_FILES = sorted("data/" + p.name for p in (ROOT / "viewer" / "data").glob("*.json")
                      if "." not in p.stem and p.stem != "index")
RUN_FILES = sorted("../runs/%s/telemetry.json" % p.parent.name for p in (ROOT / "runs").glob("*/telemetry.json"))
ALL_FILES = VIEWER_FILES + RUN_FILES


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _node(script):
    """Run a node module script. In CI (where node is installed) a missing node is a failure, not a skip."""
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([NODE, "--input-type=module", "-e", script.replace("@READOUT@", json.dumps(url))],
                       capture_output=True, text=True, timeout=30, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# M3: the end card picks the right event on the committed data -----------------------------------

NODE_END_ALL = """
import { readFileSync } from 'node:fs';
import { endSummary, endCardText } from @READOUT@;
const out = {};
for (const run of %s) {
  const raw = JSON.parse(readFileSync(run, 'utf8'));
  out[run] = endSummary(raw).map((c) => Object.assign({}, c, { text: endCardText(c, c.vehicle) }));
}
console.log(JSON.stringify(out));
"""

PICK = {"max_q": "first", "meco": "first", "seco": "first", "peak_speed": "max", "apogee": "max"}


def _expected(raw):
    """Independent restatement of the end card rule: the first timed event (max_q, meco, seco) or the
    largest (peak speed, apogee), from the gated events; withheld if only withheld."""
    out = {}
    evs = [e for e in raw["events"] if isinstance(e.get("t"), (int, float))
           and isinstance(e.get("value"), (int, float))]
    for key, pick in PICK.items():
        mine = [e for e in evs if e["key"] == key]
        if mine:
            e = max(mine, key=lambda x: x["value"]) if pick == "max" else mine[0]
            out[key] = (e["value"], e["t"], e.get("vehicle"), e.get("bound") == "lower")
        elif any(w.get("key") == key for w in raw.get("events_withheld", [])):
            out[key] = "withheld"
    return out


def test_end_card_on_every_committed_flight():
    out = _node(NODE_END_ALL % json.dumps(ALL_FILES))
    assert set(out) == set(ALL_FILES) and len(VIEWER_FILES) >= 3 and len(RUN_FILES) >= 9
    for run in ALL_FILES:
        raw = json.loads((ROOT / "viewer" / run).read_text())
        want = _expected(raw)
        got = {c["key"]: c for c in out[run]}
        assert set(got) == set(want), run
        for key, w in want.items():
            c = got[key]
            if w == "withheld":
                assert c["withheld"] is True and c["text"]["value"] == "withheld", (run, key)
                continue
            value, t, veh, bound = w
            assert (c["value"], c["t"], c["vehicle"], c["bound"]) == (value, t, veh, bound), (run, key)
            assert c["text"]["value"].startswith("at least ") == bound, (run, key)


def test_end_card_peak_altitude_on_f9b_and_ss15():
    """f9b has an exact stage 1 apogee (114 km) before a higher stage 2 bound; ss15 a booster bound
    before the ship's. The card must show the higher, bounded one."""
    out = _node(NODE_END_ALL % json.dumps(["data/f9b.json", "data/ss15.json"]))
    ap = {run[5:-5]: next(c for c in out[run] if c["key"] == "apogee") for run in out}
    assert ap["f9b"]["vehicle"] == "stage2" and ap["f9b"]["text"]["value"] == "at least 151"
    assert "largest read sample at" in ap["f9b"]["text"]["sub"]
    assert ap["ss15"]["vehicle"] == "ship" and ap["ss15"]["text"]["value"] == "at least 193"


# Reviewer's x08, x09: the results table, rebuilt from the committed results, without running verify_all

def _rebuilt_report():
    import re
    va = _load(ROOT / "scripts" / "verify_all.py", "verify_all_r22")
    cfg = {n: c for n, c in va.load("data/launches.json").items() if not n.startswith("_") and isinstance(c, dict)}
    names = {n: c.get("name") or re.sub(r"\s*\([^()]*\)\s*$", "", c["title"]) for n, c in cfg.items()}
    rep = (ROOT / "validation" / "results" / "REPORT.md").read_text()
    passed = int(re.search(r"Test suite: (\d+) tests", rep).group(1))
    out = va.render(va.load("validation/results/accuracy.json"),
                    va.load("validation/results/holdout_r1.json", optional=True),
                    va.load("crosscheck/timeline_check.json")["rows"],
                    va.load("crosscheck/orbit_check.json")["cases"]["f9b"],
                    va.load("validation/results/mutation_gate.json"),
                    va.load("validation/results/mutation_current.json"),
                    va.load("validation/results/broken_readers.json"), passed, names)
    return va, rep, out


def test_results_report_rebuilds_from_the_committed_results():
    va, rep, out = _rebuilt_report()
    assert out == rep
    readme = (ROOT / "README.md").read_text()
    block = readme[readme.index(va.BEGIN) + len(va.BEGIN):readme.index(va.END)]
    assert block == "\n" + rep


def test_results_table_marks_bounds_and_inferred_events():
    tl = json.loads((ROOT / "crosscheck" / "timeline_check.json").read_text())["rows"]
    n_bound = sum(1 for r in tl if r.get("derived_bound") == "lower" and r.get("derived_t") is not None)
    n_inf = sum(1 for r in tl if str(r.get("derived_basis") or "").startswith("inferred"))
    _, rep, _ = _rebuilt_report()
    assert n_bound > 0 and rep.count("at or after ") >= n_bound
    assert n_inf > 0 and rep.count("| inferred from speed |") == n_inf


# Reviewer's x03: every withheld status is a gap in chart.png

def test_chart_evidence_masks_every_withheld_status():
    from flightreplay import charts
    st = ["read", "frozen", "offset", "recovering", "dropped", "filled", "model"]
    d = {"speed_kmh": [1.0] * 7, "speed_status": st, "alt_km": [1.0] * 7, "alt_status": ["read"] * 7}
    assert np.isnan(charts.evidence(d, "speed_kmh")).tolist() == [False, True, True, True, True, False, False]
    assert set(charts.WITHHELD) == {"frozen", "offset", "recovering", "dropped"}


# L1: a committed chart that draws the frozen samples fails the pixel comparison ----------------

def _tracks(run):
    import pandas as pd
    df = pd.read_csv(ROOT / "runs" / run / "telemetry.csv")
    return {v: g.drop(columns="vehicle").rename(columns={"t": "mt"}).reset_index(drop=True)
            for v, g in df.groupby("vehicle", sort=False)}


@pytest.mark.parametrize("run", ["f9b", "nrol", "old23"])
def test_a_chart_drawing_frozen_samples_fails_the_pixel_check(run, tmp_path, monkeypatch):
    from flightreplay import charts
    va = _load(ROOT / "scripts" / "verify_all.py", "verify_all_r22b")
    tel = json.loads((ROOT / "runs" / run / "telemetry.json").read_text())
    tracks, title = _tracks(run), tel["meta"]["title"]
    committed = va.png_state(str(ROOT / "runs" / run / "chart.png"))
    honest = tmp_path / "honest.png"
    charts.proof_chart(tracks, tel["events"], title, honest)
    assert va.same_chart(committed, va.png_state(str(honest)))
    monkeypatch.setattr(charts, "evidence", lambda d, col: d[col].to_numpy(float))
    raw = tmp_path / "raw.png"
    charts.proof_chart(tracks, tel["events"], title, raw)
    monkeypatch.undo()
    drawn = va.png_state(str(raw))
    assert drawn[1] != committed[1]           # its own label would differ, so a forger copies the label
    forged = (drawn[0], committed[1], drawn[2])
    assert not va.same_chart(committed, forged)


# L2: the README lock keeps paragraph order and duplicates -------------------------------------------

def _lock_tree(tmp_path):
    rl = _load(ROOT / "scripts" / "readme_lock.py", "readme_lock_r22")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / rl.LOCK, tmp_path / rl.LOCK)
    for pat in rl.OUTPUT_GLOBS:
        for p in ROOT.glob(pat):
            rel = p.relative_to(ROOT)
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, tmp_path / rel)
    assert rl.check(str(tmp_path)) == []
    return rl, (tmp_path / "README.md").read_text()


def test_a_moved_caveat_fails_the_lock(tmp_path):
    rl, txt = _lock_tree(tmp_path)
    paras = txt.split("\n\n")
    i = next(k for k, p in enumerate(paras) if "not validated out of sample" in p)
    moved = paras[:i] + paras[i + 1:] + [paras[i]]
    (tmp_path / "README.md").write_text("\n\n".join(moved))
    probs = rl.check(str(tmp_path))
    assert probs and "order or count" in probs[0]


def test_a_removed_duplicate_paragraph_fails_the_lock(tmp_path):
    rl, txt = _lock_tree(tmp_path)
    paras = txt.split("\n\n")
    norm = [" ".join(p.split()) for p in paras]
    dup = next(k for k in range(len(paras)) if norm[k] and norm.index(norm[k]) < k)
    (tmp_path / "README.md").write_text("\n\n".join(paras[:dup] + paras[dup + 1:]))
    assert any("order or count" in p for p in rl.check(str(tmp_path)))


# L5: track_status says "interpolated" where downrange bridges a speed or altitude gap ---------------

def _frame(n=40):
    import pandas as pd
    mt = np.arange(n, dtype=float)
    return pd.DataFrame({"mt": mt, "speed_kmh": 1000.0 + 10 * mt, "alt_km": 0.5 * mt,
                         "speed_status": ["read"] * n, "alt_status": ["read"] * n,
                         "downrange_km": 0.1 * mt})


def test_track_status_marks_bridged_samples_interpolated():
    from flightreplay.pipeline import add_track_status
    d = _frame()
    d.loc[10:14, "speed_status"] = "frozen"           # value kept but not evidence
    d.loc[20:22, "speed_kmh"] = np.nan
    d.loc[20:22, "speed_status"] = "dropped"
    d.loc[25:26, "alt_status"] = "recovering"
    d.loc[30:33, "alt_status"] = "model"                # model wins
    d.loc[30, "speed_status"] = "frozen"
    add_track_status(d, {"t_start": 36, "t_end": 37})
    ts = d["track_status"].tolist()
    assert ts[10:15] == ["interpolated"] * 5
    assert ts[20:23] == ["interpolated"] * 3
    assert ts[25:27] == ["interpolated"] * 2
    assert ts[30:34] == ["model"] * 4 and ts[36:38] == ["model"] * 2
    assert ts[9] == ts[15] == ts[23] == ts[35] == "derived"


def test_track_status_has_no_value_without_downrange():
    from flightreplay.pipeline import add_track_status
    d = _frame()
    d.loc[0:4, "downrange_km"] = np.nan
    d.loc[0:4, "speed_kmh"] = np.nan
    d.loc[0:4, "speed_status"] = "missing"
    add_track_status(d)
    assert set(d["track_status"]) == {"derived"}


@pytest.mark.parametrize("run", sorted(p.parent.name for p in (ROOT / "runs").glob("*/telemetry.csv")))
def test_committed_track_status_is_derived_only_on_evidence(run):
    import pandas as pd
    d = pd.read_csv(ROOT / "runs" / run / "telemetry.csv")
    der = (d["track_status"] == "derived") & d["downrange_km"].notna()   # rows with a track value
    assert d.loc[der, "speed_status"].isin(["read", "filled"]).all()
    assert d.loc[der, "alt_status"].isin(["read", "filled"]).all()
    bad = ~d["speed_status"].isin(["read", "filled"]) & d["downrange_km"].notna()
    assert (d.loc[bad, "track_status"] != "derived").all()


def test_committed_frozen_falcon_spans_are_not_derived():
    import pandas as pd
    n = 0
    for run in ("f9a", "nrol", "old23", "u432"):
        d = pd.read_csv(ROOT / "runs" / run / "telemetry.csv")
        fr = d["speed_status"].isin(["frozen", "recovering"]) & d["downrange_km"].notna()
        n += int(fr.sum())
        assert d.loc[fr, "track_status"].isin(["interpolated", "model"]).all(), run
    assert n > 0


# L6: a second pin on the outside reference data ---------------------------------------------------

def test_inputs_manifest_matches_its_pinned_hash():
    im = _load(ROOT / "scripts" / "inputs_manifest.py", "im_r22")
    assert im.diff() == []
    assert im.pin_problem() is None


def test_a_renewed_manifest_fails_the_pin(tmp_path, monkeypatch):
    im = _load(ROOT / "scripts" / "inputs_manifest.py", "im_r22b")
    (tmp_path / "data").mkdir()
    txt = (ROOT / "data" / "INPUTS.sha256").read_text()
    (tmp_path / "data" / "INPUTS.sha256").write_text(txt + "# renewed\n")   # any change to the manifest
    monkeypatch.setattr(im, "ROOT", str(tmp_path))
    assert im.pin_problem() is not None
    assert im.main([]) == 1


def test_write_does_not_change_the_pin(tmp_path, monkeypatch):
    src = (ROOT / "scripts" / "inputs_manifest.py").read_text()
    assert src.count('PINNED_SHA256 = "') == 1
    im = _load(ROOT / "scripts" / "inputs_manifest.py", "im_r22c")
    assert "PINNED_SHA256" not in __import__("inspect").getsource(im.write)


TIMELINE_TIMES = {
    "f9a": ["00:01:07", "00:02:25", "00:02:29", "00:02:36", "00:02:56", "00:06:03", "00:06:26", "00:08:00", "00:08:22"],
    "f9b": ["00:01:08", "00:02:26", "00:02:29", "00:02:36", "00:02:58", "00:06:01", "00:06:24", "00:07:58", "00:08:20",
            "00:08:39", "00:53:07", "00:53:08", "01:01:59"],
    "ng25": ["00:01:09", "00:02:13", "00:02:17", "00:02:21", "00:02:25", "00:02:30", "00:02:53", "00:03:21", "00:05:50",
             "00:06:07", "00:07:12", "00:07:38", "00:08:33", "00:14:39"],
    "nrol": ["00:01:02", "00:02:10", "00:02:14", "00:02:22", "00:02:27", "00:02:58", "00:03:22", "00:05:54", "00:06:11",
             "00:07:11", "00:07:37"],
    "old23": [],
    "ss13": ["00:00:00", "00:00:58", "00:02:18", "00:02:21", "00:02:25", "00:03:03", "00:06:27", "00:06:53", "00:08:05",
             "00:16:40", "00:27:39", "00:38:58", "00:47:30", "01:02:23", "01:03:01", "01:05:01", "01:05:03", "01:05:12",
             "01:05:19", "01:05:21"],
    "ss14": ["00:00:00", "00:00:58", "00:02:20", "00:02:22", "00:02:27", "00:03:07", "00:06:36", "00:07:01", "00:08:11",
             "00:25:17", "00:25:36", "00:34:07", "01:04:39", "08:52:37", "08:52:48", "09:28:56", "09:47:29", "09:48:07",
             "09:50:11", "09:50:13", "09:50:21", "09:50:28", "09:50:30"],
    "ss15": ["00:00:00", "00:00:58", "00:02:19", "00:02:21", "00:02:26", "00:03:02", "00:06:10", "00:06:35", "00:08:09",
             "00:26:10", "00:26:30", "00:35:01", "01:17:40", "01:27:46", "07:15:35", "20:41:55", "21:35:57", "21:36:07",
             "22:10:46", "22:29:34", "22:30:13", "22:32:16", "22:32:18", "22:32:26", "22:32:33", "22:32:34"],
    "u432": ["00:01:07", "00:02:25", "00:02:28", "00:02:35", "00:02:54", "00:06:06", "00:06:30", "00:08:01", "00:08:23"],
}
# first 16 hex of sha256(json.dumps([descriptions])), so a swapped label is caught too
TIMELINE_DESC = {"f9a": "8adf323e55d4074a", "f9b": "b52f077cf95dd502", "ng25": "3a753cc461843bca",
                 "nrol": "3b7bf71efc24a775", "old23": "4f53cda18c2baa0c", "ss13": "6541a8b77b4094f4",
                 "ss14": "735a31db4da602e6", "ss15": "b3b5914ab279af89", "u432": "8adf323e55d4074a"}
CALLOUT_TIMES = {"f9a": {"max_q": 68.4, "meco": 149.7, "stage_sep": 151.5}, "nrol": {"meco": 134.5, "stage_sep": 141.0},
                 "ss14": {}, "ss15": {"max_q": 63.2, "stage_sep": 151.2}}
GCAT_ROWS = [("2023-131", "-", "-", "-"), ("2026-U04", "8", "195", "26.5"), ("2026-225", "-40", "278", "30.5"),
             ("2026-246", "135", "271", "70.0"), ("2026-251", "300", "300", "70.0"), ("2026-255", "300", "300", "70.0"),
             ("2026-256", "-40", "278", "30.5"), ("2026-262", "-", "-", "-"), ("2026-271", "-", "-", "-")]


def test_archived_timelines_are_pinned():
    import hashlib
    have = {}
    for p in sorted((ROOT / "crosscheck" / "spacex").glob("*.json")):
        tl = json.loads(p.read_text()).get("timeline", [])
        have[p.stem] = [e["time"] for e in tl]
        assert hashlib.sha256(json.dumps([e["description"] for e in tl]).encode()).hexdigest()[:16] == TIMELINE_DESC[p.stem], p.stem
    assert have == TIMELINE_TIMES


def test_caption_callouts_are_pinned():
    c = json.loads((ROOT / "crosscheck" / "callouts.json").read_text())
    assert {f: {k: v["mission_t"] for k, v in ev.items()} for f, ev in c.items() if not f.startswith("_")} == CALLOUT_TIMES


def test_gcat_orbit_rows_are_pinned():
    lines = (ROOT / "data" / "orbit" / "gcat_launch_rows.tsv").read_text().splitlines()
    hdr = lines[0].lstrip("#").split("\t")
    ix = [hdr.index(k) for k in ("Launch_Tag", "Perigee", "Apogee", "Inc")]
    rows = [tuple(r.split("\t")[i].strip() for i in ix) for r in lines[1:] if r and not r.startswith("#")]
    assert rows == GCAT_ROWS


# M1: docs/ media are listed and stale recordings are captioned ------------------------------------

def _media_tree(tmp_path):
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / "data" / "MEDIA.json", tmp_path / "data" / "MEDIA.json")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    # round 24 (R23 L2): media outside docs/ are listed too; copy them so the tree is complete
    for k in json.loads((ROOT / "data" / "MEDIA.json").read_text()):
        if not k.startswith(("_", "docs/")):
            (tmp_path / k).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / k, tmp_path / k)
    return tmp_path


def test_media_check_passes_on_the_tree():
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_r22")
    assert mc.problems() == []
    listed = json.loads((ROOT / "data" / "MEDIA.json").read_text())
    assert all(v.get("current") is True for k, v in listed.items() if k.startswith("docs/"))


def test_media_check_catches_an_unlisted_file(tmp_path):
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_r22b")
    root = _media_tree(tmp_path)
    (root / "docs" / "f9b_seco.jpg").write_bytes(b"\xff\xd8 old screenshot")
    assert ("docs/f9b_seco.jpg", "under docs/ but not listed") in mc.problems(str(root))


def test_media_check_catches_a_missing_caption(tmp_path):
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_r22c")
    root = _media_tree(tmp_path)
    mp = root / "data" / "MEDIA.json"
    listed = json.loads(mp.read_text())
    for k in ("docs/hero.gif", "docs/demo.mp4"):
        listed[k]["current"] = False
    mp.write_text(json.dumps(listed, indent=2))
    pr = mc.problems(str(root))
    assert {p for p, _ in pr} == {"docs/hero.gif", "docs/demo.mp4"}


def test_media_check_catches_a_swapped_recording(tmp_path):
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_r22d")
    root = _media_tree(tmp_path)
    (root / "docs" / "hero.gif").write_bytes(b"GIF89a new")
    assert ("docs/hero.gif", "sha256 differs from the list") in mc.problems(str(root))


# L7: globe labels and toasts say "inferred" for engine events -------------------------------------

NODE_EVT = """
import { readFileSync } from 'node:fs';
import { eventValueText } from @READOUT@;
const out = {};
for (const run of %s) {
  const raw = JSON.parse(readFileSync(run, 'utf8'));
  out[run] = (raw.events || []).map((e) => [e.key, e.basis || '', eventValueText(e)]);
}
out.syn = [eventValueText({ key: 'stage_sep', value: null, basis: 'inferred from overlay speed' }),
           eventValueText({ key: 'meco', value: 7986.4, basis: 'inferred from overlay speed' }),
           eventValueText({ key: 'apogee', value: 151.04, basis: 'read from the overlay' }),
           eventValueText(null)];
console.log(JSON.stringify(out));
"""


def test_event_value_text_says_inferred():
    out = _node(NODE_EVT % json.dumps(ALL_FILES))
    assert out.pop("syn") == ["inferred", "7,986 km/h inferred", "151.0 km", ""]
    n = 0
    for run, evs in out.items():
        for key, basis, text in evs:
            if basis.startswith("inferred"):
                n += 1
                assert text.endswith("inferred"), (run, key, text)
            else:
                assert "inferred" not in text, (run, key, text)
    assert n > 0


def test_globe_labels_and_toasts_use_the_event_value_text():
    app = (ROOT / "viewer" / "flight.js").read_text()   # round 26: buildFlight moved to flight.js
    evs = (ROOT / "viewer" / "events.js").read_text()   # round 25: the event list moved to events.js
    assert "ev.valueText = eventValueText(ev);" in evs and "buildEvents(raw, family, tStart, tEnd)" in app
    assert "function eventValueText" not in app + evs    # one definition, in readout.js
    assert "import { eventValueText } from './readout.js';" in evs.split("\n")[4]
    assert "ev.valueText" in (ROOT / "viewer" / "globe.js").read_text()
    assert "ev.valueText" in (ROOT / "viewer" / "hud.js").read_text()


# round 22 planted bugs that the first test pass missed ------------------------------------------

NODE_END_SYN = """
import { endSummary } from @READOUT@;
const raw = { events: [
  { key: 'seco', t: 900, value: 27000, vehicle: 'stage2', basis: 'inferred from overlay speed' },
  { key: 'seco', t: 520, value: 26000, vehicle: 'stage2', basis: 'inferred from overlay speed' },
  { key: 'max_q', t: 80, value: 30, vehicle: 'stage1' },
  { key: 'max_q', t: 70, value: 31, vehicle: 'stage1' },
  { key: 'apogee', t: 300, value: 120, vehicle: 'stage1' },
  { key: 'apogee', t: 200, value: 150, vehicle: 'stage2', bound: 'lower' } ] };
const out = {};
for (const c of endSummary(raw)) out[c.key] = [c.t, c.value];
console.log(JSON.stringify(out));
"""


def test_end_card_first_events_are_the_earliest_in_time():
    out = _node(NODE_END_SYN)
    assert out["seco"] == [520, 26000] and out["max_q"] == [70, 31]
    assert out["apogee"] == [200, 150]


def test_frozen_runs_split_at_read_stretches(tmp_path):
    rf = _load(ROOT / "scripts" / "readme_fragments.py", "rf_r22")
    (tmp_path / "runs" / "x").mkdir(parents=True)
    st = ["read", "frozen", "frozen", "read", "read", "frozen", "frozen", "frozen", "read", "frozen"]
    rows = ["vehicle,t,speed_status"] + [f"stage1,{100 + i},{s}" for i, s in enumerate(st)] + ["stage2,105,frozen"]
    (tmp_path / "runs" / "x" / "telemetry.csv").write_text("\n".join(rows) + "\n")
    assert rf._frozen_runs(str(tmp_path), "x") == [[101, 102], [105, 107], [109, 109]]


class _FakeIM:
    def __init__(self, md, pin):
        self.md, self.pin = md, pin

    def diff(self):
        return self.md

    def pin_problem(self):
        return self.pin

    def current(self):
        return {"a": "b"}


class _FakeMC:
    def __init__(self, pr):
        self.pr = pr

    def problems(self):
        return self.pr


def test_verify_input_and_media_verdicts():
    va = _load(ROOT / "scripts" / "verify_all.py", "verify_all_r22v")
    assert va.inputs_verdict(_FakeIM([], None))[0] is True
    assert va.inputs_verdict(_FakeIM([("data/x", "sha256 differs")], None))[0] is False
    ok, detail = va.inputs_verdict(_FakeIM([], "data/INPUTS.sha256 has sha256 ..."))
    assert ok is False and "INPUTS.sha256" in detail
    assert va.media_verdict(_FakeMC([]))[0] is True
    ok, detail = va.media_verdict(_FakeMC([("docs/hero.gif", "sha256 differs from the list")]))
    assert ok is False and "docs/hero.gif" in detail


def test_verify_runs_the_input_and_media_steps():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    main = src[src.index("def main("):]
    assert "*inputs_verdict(inputs_manifest))" in main
    assert "*media_verdict(media_check))" in main

"""Fixes for cold critic 4 (M1, M2, L1 to L5).

M1: Flight 14's SECO is inferred from the speed trend; no output calls it a measured cutoff, and
    every anomaly flag on an inferred or derived event says so (warnings and the viewer).
M2: the globe draws an altitude gap as a straight line and dims every sample whose altitude was not
    read or whose altitude or ground track is modelled; the info panel lists those spans.
L1: one baseline flight is not "no baseline flights".
L2: chart labels give the Max Q window and an "about" apogee; overlay G is drawn only where read.
L3: a whole-km altitude reading shows no decimal on the gauge (tests/test_c3_fixes.py gauges).
L4: separation gaps, the booster tail after MECO and the ship fill span agree with the data.
L5: compare_trees reports a changed viewer/data or runs file, and tree_state hashes viewer/data.
"""
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "crosscheck"))

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
VIEWER = ROOT / "viewer"
SHIM = ROOT / "tests" / "viewer_shim"
VIEWER_DATA = sorted(p.stem for p in (VIEWER / "data").glob("*.json")
                     if "." not in p.stem and p.stem != "index")
README = (ROOT / "README.md").read_text()
REPORT = (ROOT / "validation" / "results" / "REPORT.md").read_text()
RUNS = sorted(p.name for p in (ROOT / "runs").iterdir() if (p / "telemetry.json").is_file())


def _raw(n):
    return json.loads((VIEWER / "data" / f"{n}.json").read_text())


def _tel(n):
    return json.loads((ROOT / "runs" / n / "telemetry.json").read_text())


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _clock(t):
    s = int(math.floor(t))
    return f"T+{s // 60:02d}:{s % 60:02d}"


def _node(script, *args, timeout=300):
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    r = subprocess.run([NODE, "--input-type=module", "-e", script, *args], capture_output=True, text=True,
                       timeout=timeout, cwd=str(VIEWER))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


NODE_C4 = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson, flagJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
const doc = installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { Globe } = await import(pathToFileURL(viewer + '/globe.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const { modelMask, bridgeGaps, modelSpans } = await import(pathToFileURL(viewer + '/track.js').href);
const { eventInfo } = await import(pathToFileURL(viewer + '/readout.js').href);
const names = JSON.parse(namesJson), flag = JSON.parse(flagJson);
const out = { flights: {}, bridge: {}, past: {} };
for (const n of names) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  const info = doc.byId['info-body'].innerHTML;
  const layer = doc.createElement('div');
  const g = new Globe(doc.createElement('div'), layer);
  g.setFlight(F);
  const veh = {};
  for (const tv of g.tvs) {
    veh[tv.v.id] = { alt: Array.from(tv.alt), model: Array.from(tv.model), showFrom: tv.v.showFrom,
                     mask: Array.from(modelMask(tv.v.d, tv.v.n)), spans: modelSpans(tv.v) };
  }
  // the same flight with one event flag that carries a basis, as the pipeline now writes it
  const raw2 = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  raw2.anomalies = { status: 'ok', flags: [flag], incomplete: [] };
  const hud2 = new Hud({}, {});
  hud2.setFlight(buildFlight(raw2, { name: n, file: n + '.json' }));
  out.flights[n] = { info, veh, flagInfo: doc.byId['info-body'].innerHTML };
}
const NaNs = [NaN, NaN, 5, NaN, NaN, NaN, 9, NaN];
out.bridge.mixed = Array.from(bridgeGaps(Float32Array.from(NaNs)));
out.bridge.none = Array.from(bridgeGaps(Float32Array.from([NaN, NaN])));
out.bridge.neg = Array.from(bridgeGaps(Float32Array.from([-2, NaN, 4])));
for (const [k, past] of Object.entries({
  one: { status: 'no baseline', n: 1, names: ['ss13'], median_t: null, dropped: [] },
  one_dropped: { status: 'no baseline', n: 1, names: ['ss13'], median_t: null,
                 dropped: [{ name: 'f9a', why: 'now a lower bound (T+9 s)' }] },
  zero: { status: 'no baseline', n: 0, names: [], median_t: null, dropped: [] },
  zero_dropped: { status: 'no baseline', n: 0, names: [], median_t: null,
                  dropped: [{ name: 'ss13', why: 'now a lower bound (T+139 s)' }] },
  three: { status: 'no baseline', n: 3, names: ['a', 'b', 'c'], median_t: null, dropped: [] },
})) {
  out.past[k] = eventInfo({ key: 'seco', t: 500 }, { key: 'seco', past }).lines;
}
console.log(JSON.stringify(out));
"""

FLAG = {"kind": "event", "key": "seco", "vehicle": "ship", "t": 506, "deviation": 16.5,
        "baseline_median": 489.5, "threshold": 4.5, "baseline_names": ["ss13", "ss15"],
        "confidence": "low", "n": 2, "basis": "inferred from speed"}


@pytest.fixture(scope="module")
def c4():
    return _node(NODE_C4, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA), json.dumps(FLAG))


# ---------------------------------------------------------------- M2: the globe's altitude and dimming

def _expected_mask(d):
    n = len(d["t"])
    al, st, ts = d.get("alt_km") or [None] * n, d.get("alt_status") or [None] * n, d.get("track_status") or [None] * n
    return [1 if (st[i] == "model" or ts[i] == "model" or not _num(al[i])) else 0 for i in range(n)]


def _runs(flags, t):
    out = []
    for i, f in enumerate(flags):
        if f:
            if out and out[-1][2] == i - 1:
                out[-1][1], out[-1][2] = t[i], i
            else:
                out.append([t[i], t[i], i])
    return [(a, b) for a, b, _ in out]


def test_model_mask_covers_modelled_altitude_track_and_unread_altitude(c4):
    seen_track_only = 0
    for n in VIEWER_DATA:
        raw = _raw(n)
        for vid, d in raw["vehicles"].items():
            got = c4["flights"][n]["veh"][vid]
            want = _expected_mask(d)
            assert got["mask"] == want, (n, vid)
            assert got["model"] == want, (n, vid)     # the globe uses this mask
            ts = d.get("track_status") or []
            st = d.get("alt_status") or []
            seen_track_only += sum(1 for i in range(len(want))
                                   if ts and ts[i] == "model" and (not st or st[i] != "model"))
    assert seen_track_only >= 40, "ss15 booster boostback: track modelled where altitude is not"


def test_globe_altitude_runs_straight_across_gaps_and_is_never_held(c4):
    gaps = 0
    for n in VIEWER_DATA:
        raw = _raw(n)
        for vid, d in raw["vehicles"].items():
            alt = c4["flights"][n]["veh"][vid]["alt"]
            al = d["alt_km"]
            idx = [i for i, a in enumerate(al) if _num(a)]
            if not idx:
                continue
            first, last = idx[0], idx[-1]
            assert all(a == 0 for a in alt[:first]), (n, vid)
            assert all(abs(a - alt[last]) < 1e-6 for a in alt[last:]), (n, vid)
            for i0, i1 in zip(idx, idx[1:]):
                if i1 - i0 < 2:
                    continue
                gaps += 1
                a, b = alt[i0], alt[i1]
                for k in range(i0 + 1, i1):
                    want = a + (b - a) * (k - i0) / (i1 - i0)
                    assert abs(alt[k] - want) < 1e-3 * max(1.0, abs(want)), (n, vid, k)
                if abs(b - a) > 1:
                    # not held: the drawn altitude moves inside the gap
                    assert abs(alt[i0 + 1] - a) > 1e-3, (n, vid, i0)
    assert gaps >= 4


def test_ss15_booster_boostback_is_dimmed_and_bridged(c4):
    if "ss15" not in VIEWER_DATA:
        pytest.skip("no ss15 viewer file")
    d = _raw("ss15")["vehicles"]["booster"]
    t = d["t"]
    v = c4["flights"]["ss15"]["veh"]["booster"]
    gap = [i for i in range(len(t)) if not _num(d["alt_km"][i]) and 120 <= t[i] <= 200]
    model_track = [i for i in range(len(t)) if (d.get("track_status") or [None] * len(t))[i] == "model"]
    assert gap and model_track
    for i in gap + model_track:
        assert v["model"][i] == 1, t[i]
    i0, i1 = gap[0] - 1, gap[-1] + 1
    assert v["alt"][i0 + (i1 - i0) // 2] > v["alt"][i0] + 5, "the gap is not held at its start altitude"


NODE_WHOLE = r"""
import { register } from 'node:module';
import { pathToFileURL } from 'node:url';
const [shim, viewer] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { wholeKmAt } = await import(pathToFileURL(viewer + '/hud.js').href);
const { makeVehicle } = await import(pathToFileURL(viewer + '/flight.js').href);
const v = makeVehicle('stage1', { t: [0, 1, 2, 3], alt_km: [113, 114, 114.4, null] }, 'first', '#fff');
const out = {};
for (const t of [0, 0.5, 1, 1.5, 2, 2.5, 3, -500, 9]) out[String(t)] = wholeKmAt(v, t);
console.log(JSON.stringify(out));
"""


def test_whole_km_gauge_rule():
    got = _node(NODE_WHOLE, str(SHIM), str(VIEWER))
    # both samples whole km: no decimal; a fractional neighbour or a sample alone that is not whole: decimal
    assert got == {"0": True, "0.5": True, "1": True, "1.5": False, "2": False, "2.5": False,
                   "3": False, "-500": False, "9": False}


def test_bridge_gaps_rule(c4):
    b = c4["bridge"]
    assert b["mixed"] == [0, 0, 5, 6, 7, 8, 9, 9]
    assert b["none"] == [0, 0]
    assert b["neg"] == [0, 2, 4]


def _expected_spans(d, show_from):
    n = len(d["t"])
    m = _expected_mask(d)
    lat, lon = d.get("lat") or [None] * n, d.get("lon") or [None] * n
    drawn = [bool(m[i] and _num(lat[i]) and _num(lon[i]) and d["t"][i] >= show_from - 1e-9) for i in range(n)]
    out = []
    for a, b in _runs(drawn, d["t"]):
        ia, ib = d["t"].index(a), d["t"].index(b)
        why = []
        if any(not _num(d["alt_km"][i]) for i in range(ia, ib + 1)):
            why.append("altitude not read")
        if any((d.get("alt_status") or [None] * n)[i] == "model" for i in range(ia, ib + 1)):
            why.append("altitude modelled")
        if any((d.get("track_status") or [None] * n)[i] == "model" for i in range(ia, ib + 1)):
            why.append("track modelled")
        out.append({"t_a": a, "t_b": b, "why": why})
    return out


def test_info_panel_lists_every_dimmed_span(c4):
    listed = 0
    for n in VIEWER_DATA:
        raw = _raw(n)
        f = c4["flights"][n]
        for vid, d in raw["vehicles"].items():
            v = f["veh"][vid]
            want = _expected_spans(d, v["showFrom"])
            assert v["spans"] == want, (n, vid)
            label = {"stage1": "Booster", "stage2": "Second stage", "booster": "Super Heavy",
                     "ship": "Starship"}.get(vid, vid)
            for s in want:
                li = (f"<li>{label}: {_clock(s['t_a'])} to {_clock(s['t_b'])} ({', '.join(s['why'])})</li>")
                assert li in f["info"], (n, vid, li)
                listed += 1
        assert ("DIMMED ON THE GLOBE" in f["info"]) == any(
            _expected_spans(d, f["veh"][vid]["showFrom"]) for vid, d in raw["vehicles"].items()), n
    assert listed >= 4


def test_ss15_panel_names_the_boostback_span(c4):
    if "ss15" not in VIEWER_DATA:
        pytest.skip("no ss15 viewer file")
    h = c4["flights"]["ss15"]["info"]
    assert "<li>Super Heavy: T+02:20 to T+03:10 (altitude not read, track modelled)</li>" in h


# ---------------------------------------------------------------- L4: the ship fill span in the panel

def test_fill_shows_the_modelled_samples_and_the_read_samples_around_them(c4):
    seen = 0
    for n in VIEWER_DATA:
        raw = _raw(n)
        for f in raw.get("fills") or []:
            d = raw["vehicles"][f["vehicle"]]
            model = [t for t, s in zip(d["t"], d["alt_status"]) if f["t_a"] < t < f["t_b"] and s == "model"]
            label = {"ship": "Starship", "stage2": "Second stage"}.get(f["vehicle"], f["vehicle"])
            li = (f"<li>{label}: {_clock(model[0])} to {_clock(model[-1])}, between the read samples at "
                  f"{_clock(f['t_a'])} and {_clock(f['t_b'])} ({f['kind']})</li>")
            assert li in c4["flights"][n]["info"], li
            seen += 1
            if n == "ss15":
                # the README's generated span is the same run of modelled samples
                m = README.split("<!-- gen:model_span -->", 1)[1].split("<!--", 1)[0]
                a, b = model[0], model[-1]
                assert m == f"{b - a + 1} s (T+{a // 60}:{a % 60:02d} to T+{b // 60}:{b % 60:02d})"
    assert seen >= 1


# ---------------------------------------------------------------- M1: inferred, not measured

def test_basis_tag():
    from flightreplay.anomaly import basis_tag
    assert basis_tag("inferred from overlay speed (proper g ...), not engine telemetry") == "inferred from speed"
    assert basis_tag("derived from overlay speed and altitude (USSA76)") == "derived from speed and altitude"
    assert basis_tag("read from the overlay") is None
    assert basis_tag(None) is None


def test_event_flags_carry_their_basis_in_the_data_and_the_warnings():
    from flightreplay.anomaly import basis_tag
    checked = 0
    for n in RUNS:
        doc = _tel(n)
        basis = {(e["key"], e.get("vehicle")): e.get("basis") for e in doc["events"]}
        for f in (doc.get("anomalies") or {}).get("flags") or []:
            if f["kind"] != "event":
                continue
            assert f.get("basis") == basis_tag(basis[(f["key"], f["vehicle"])]), (n, f["key"])
            head = f"anomaly: {f['key']} ({f['vehicle']}) at "
            line = next(w for w in doc["warnings"] if w.startswith(head))
            if f.get("basis"):
                assert f" ({f['basis']}) is " in line, line
            else:
                assert ") is " not in line.split(" is ", 1)[0][len(head):], line
            checked += 1
    assert checked >= 3


def test_ss14_seco_flag_says_inferred():
    doc = _tel("ss14")
    f = next(x for x in doc["anomalies"]["flags"] if x["kind"] == "event" and x["key"] == "seco")
    assert f["basis"] == "inferred from speed"
    assert any(w.startswith("anomaly: seco (ship) at T+8:26 (inferred from speed) is ") for w in doc["warnings"])


def test_no_output_calls_the_flight_14_cutoff_measured():
    for text in (README, REPORT):
        assert "measured cutoff" not in text
    frag = README.split("<!-- gen:ss14_seco -->", 1)[1].split("<!-- /gen:ss14_seco -->", 1)[0]
    assert "(506 s, inferred from the speed trend, not engine telemetry)" in frag
    assert "so the inferred cutoff is about" in frag
    row = next(line for line in README.splitlines() if line.startswith("| Starship Flight 14 | seco |"))
    assert "Flight 14: inferred cutoff (from the speed trend) is" in row
    assert row in REPORT


def test_timeline_note_follows_the_basis():
    import timeline_check
    p = [491, "x"]
    inf = timeline_check.note("ss14", "seco", {"t": 506, "basis": "inferred from overlay speed"}, "starship", p)
    meas = timeline_check.note("ss14", "seco", {"t": 506, "basis": "read"}, "starship", p)
    assert inf.startswith("Flight 14: inferred cutoff (from the speed trend) is 15 s later")
    assert meas.startswith("Flight 14: measured cutoff is 15 s later")


def test_viewer_flag_line_says_how_the_time_was_obtained(c4):
    for n in VIEWER_DATA:
        h = c4["flights"][n]["flagInfo"]
        assert "<li>seco (ship) at T+506 s (inferred from speed) is +16.5 s from the baseline median" in h, n


def test_viewer_files_carry_the_basis_on_event_flags():
    for n in VIEWER_DATA:
        raw = _raw(n)
        basis = {(e["key"], e.get("vehicle")): e.get("basis") for e in raw["events"]}
        from flightreplay.anomaly import basis_tag
        for f in (raw.get("anomalies") or {}).get("flags") or []:
            if f["kind"] == "event":
                assert f.get("basis") == basis_tag(basis[(f["key"], f["vehicle"])]), (n, f["key"])


# ---------------------------------------------------------------- L1: one baseline flight

def test_one_baseline_flight_is_not_called_none(c4):
    p = c4["past"]
    assert p["one"][-1] == "1 baseline flight (ss13), too few to compare"
    assert p["one_dropped"][-1] == ("1 baseline flight (ss13), too few to compare; 1 baseline flight left out "
                                    "(f9a now a lower bound (T+9 s))")
    assert p["zero"][-1] == "no baseline flights"
    assert p["zero_dropped"][-1] == "no baseline flights: 1 baseline flight left out (ss13 now a lower bound (T+139 s))"
    assert p["three"][-1] == "3 baseline flights (a, b, c), no comparison made"


def test_ss15_has_the_one_baseline_case():
    ins = json.loads((VIEWER / "data" / "ss15.insights.json").read_text())
    ones = [e["key"] for e in ins["events"] if e["past"]["n"] == 1 and e["past"]["median_t"] is None]
    assert {"max_q", "stage_sep", "seco"} <= set(ones)


# ---------------------------------------------------------------- L2: chart labels and overlay G

def test_chart_notes_give_the_window_and_about():
    from flightreplay.charts import event_note
    assert event_note({"key": "max_q", "label": "Max Q (window midpoint)", "t": 71, "window": [70, 71]}) == \
        "Max Q window T+1:10 to 1:11"
    assert event_note({"key": "max_q", "label": "Max Q (window midpoint)", "t": 70, "window": [70, 70]}) == \
        "Max Q window T+1:10"
    assert event_note({"key": "apogee", "label": "Apogee (stage1)", "t": 261, "basis": "read"}) == \
        "Apogee (stage1) about T+4:21"
    assert event_note({"key": "apogee", "label": "Apogee (stage2), at least", "t": 374, "bound": "lower"}) == \
        "Apogee (stage2), at least T+6:14"
    assert event_note({"key": "meco", "label": "MECO", "t": 150, "basis": "inferred from x"}) == "MECO T+2:30 inferred"


def test_no_chart_note_on_a_real_run_gives_an_exact_max_q_or_apogee_time():
    from flightreplay.charts import event_note
    for n in RUNS:
        for e in _tel(n)["events"]:
            s = event_note(e)
            if e["key"] == "max_q" and e.get("window"):
                assert s.startswith("Max Q window "), s
            if e["key"] == "apogee" and not e.get("bound"):
                assert " about T+" in s, s


def test_chart_overlay_g_rests_on_its_status():
    import numpy as np
    import pandas as pd
    from flightreplay.charts import evidence
    d = pd.DataFrame({"g_overlay": [1.0, 2.0, 3.0, 4.0], "g_status": ["read", "dropped", "frozen", "read"]})
    x = evidence(d, "g_overlay")
    assert x[0] == 1.0 and x[3] == 4.0 and np.isnan(x[1]) and np.isnan(x[2])


def test_viewer_chart_dots_check_the_overlay_g_status():
    src = (VIEWER / "charts.js").read_text()
    assert "!isEvidence(v.d, def.dots, i)" in src
    assert "v.d.g_status[i] !== 'read'" in src


# ---------------------------------------------------------------- L4: README spans from the data

def _none_runs(d, col):
    out = []
    for t, x in zip(d["t"], d[col]):
        if x is None:
            if out and t - out[-1][1] <= 1:
                out[-1][1] = t
            else:
                out.append([t, t])
    return out


def test_separation_gaps_in_the_readme_match_the_data():
    parts = []
    for n in ("f9b", "ng25"):
        a, b = _none_runs(_tel(n)["vehicles"]["stage2"], "speed_kmh")[0]
        parts.append(f"T+{a // 60}:{a % 60:02d} to {b // 60}:{b % 60:02d}")
    assert f"<!-- gen:sep_gaps -->{' and '.join(parts)}<!-- /gen:sep_gaps -->" in README
    assert "T+2:33 to 2:45" not in README


def test_booster_tail_after_meco_matches_the_data():
    tails = {}
    for n in ("ss13", "ss14", "ss15"):
        doc = _tel(n)
        meco = next(e for e in doc["events"] + doc["events_withheld"]
                    if e["key"] == "meco" and e.get("vehicle") == "booster")["t"]
        d = doc["vehicles"]["booster"]
        gap = min(t for t, x in zip(d["t"], d["speed_kmh"]) if t > meco and x is None)
        tails[n] = max(t for t, x in zip(d["t"], d["speed_kmh"]) if t < gap and x is not None) - meco
    frag = README.split("<!-- gen:booster_tail -->", 1)[1].split("<!--", 1)[0]
    lo, hi = min(tails.values()), max(tails.values())
    assert frag.startswith(f"{lo} s after MECO" if lo == hi else f"{lo} to {hi} s after MECO")
    assert "3 to 4 s after MECO" not in README


# ---------------------------------------------------------------- L5: compare_trees and tree_state

def test_compare_trees_reports_viewer_data_and_runs():
    import verify_all
    before = {"viewer/data/f9b.json": "a", "viewer/data/ss15.insights.json": "b",
              "runs/f9b/telemetry.json": "c", "README.md": "d"}
    after = dict(before)
    after["viewer/data/f9b.json"] = "a2"
    after["viewer/data/ss15.insights.json"] = "b2"
    after["runs/f9b/telemetry.json"] = "c2"
    diff, png_only = verify_all.compare_trees(before, after, {})
    assert diff == ["runs/f9b/telemetry.json", "viewer/data/f9b.json", "viewer/data/ss15.insights.json"]
    assert png_only == []
    # a file that appears or disappears is a difference too
    diff, _ = verify_all.compare_trees({"README.md": "d"}, {"README.md": "d", "viewer/data/new.json": "x"}, {})
    assert diff == ["viewer/data/new.json"]
    diff, _ = verify_all.compare_trees({"README.md": "d", "runs/x/telemetry.json": "x"}, {"README.md": "d"}, {})
    assert diff == ["runs/x/telemetry.json"]


def test_tree_state_hashes_viewer_data_and_runs(tmp_path):
    # on a fresh git tree, so the test also runs where the checkout itself is not a git tree
    import hashlib
    import verify_all
    if shutil.which("git") is None:
        pytest.skip("git not on PATH")
    files = {"viewer/data/f9b.json": b"{}", "viewer/data/f9b.insights.json": b"[1]",
             "runs/f9b/telemetry.json": b"{\"a\": 1}", "README.md": b"x"}
    for rel, b in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "add", "README.md"], cwd=tmp_path, check=True)
    st = verify_all.tree_state(str(tmp_path))
    assert st == {rel: hashlib.sha256(b).hexdigest() for rel, b in files.items()}


# ---------------------------------------------------------------- the generators themselves

def test_assess_puts_the_basis_on_event_flags():
    from flightreplay import anomaly
    th = json.loads((ROOT / "data" / "anomaly_thresholds.json").read_text())
    r = anomaly.assess(_tel("ss14"), "ss14", th)
    ev = {f["key"]: f for f in r["flags"] if f["kind"] == "event"}
    assert ev["seco"]["basis"] == "inferred from speed"
    assert ev["max_q"]["basis"] == "derived from speed and altitude"
    assert anomaly.flag_warning(ev["seco"]).startswith("anomaly: seco (ship) at T+8:26 (inferred from speed) is +16.5 s")
    assert anomaly.flag_warning(ev["max_q"]).startswith("anomaly: max_q (booster) at T+1:09 (derived from speed and altitude) is")
    read = dict(ev["seco"], basis=None)
    assert anomaly.flag_warning(read).startswith("anomaly: seco (ship) at T+8:26 is +16.5 s")


@pytest.mark.parametrize("name", ["ss14_seco", "sep_gaps", "sep_gaps_s", "booster_tail", "model_span"])
def test_readme_fragment_is_what_the_generator_writes(name):
    import readme_fragments as R
    body = R.RENDER[name](str(ROOT))
    assert f"<!-- gen:{name} -->{body}<!-- /gen:{name} -->" in README


def test_generated_spans_read_as_the_data():
    import readme_fragments as R
    assert R.RENDER["sep_gaps_s"](str(ROOT)) == "T+154 to T+164 and T+141 to T+151"
    assert R.RENDER["sep_gaps"](str(ROOT)) == "T+2:34 to 2:44 and T+2:21 to 2:31"
    assert R.RENDER["booster_tail"](str(ROOT)).startswith("3 s after MECO on every run")
    s = R.RENDER["ss14_seco"](str(ROOT))
    assert "(506 s, inferred from the speed trend, not engine telemetry)" in s
    assert "so the inferred cutoff is about 15 s later" in s

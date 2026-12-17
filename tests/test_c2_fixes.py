"""Fixes for cold critic 2 (M1 to M3, L1 to L3)."""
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

from flightreplay.insights import build as ib  # noqa: E402

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
VIEWER_DATA = sorted(p.stem for p in (ROOT / "viewer" / "data").glob("*.json")
                     if "." not in p.stem and p.stem != "index")
README = (ROOT / "README.md").read_text()
INFERRED = "inferred"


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
    v = ROOT / "viewer"
    s = (script.replace("@EVENTS@", json.dumps((v / "events.js").resolve().as_uri()))
         .replace("@READOUT@", json.dumps((v / "readout.js").resolve().as_uri())))
    r = subprocess.run([NODE, "--input-type=module", "-e", s], capture_output=True, text=True,
                       timeout=30, cwd=str(v))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# M1 and M2: the event list, the panel rows and the insights check, run on every viewer data file ------

NODE_EVENTS = """
import { readFileSync } from 'node:fs';
import { buildEvents, eventItems, acceptInsights } from @EVENTS@;
import { eventInfo } from @READOUT@;
const shas = %s;
const out = {};
for (const n of Object.keys(shas)) {
  const raw = JSON.parse(readFileSync('data/' + n + '.json', 'utf8'));
  const doc = JSON.parse(readFileSync('data/' + n + '.insights.json', 'utf8'));
  const fam = raw.meta.family === 'starship' ? 'starship' : 'falcon';
  const evs = buildEvents(raw, fam, -1e9, 1e9);
  const ins = acceptInsights(doc, shas[n]);
  const items = eventItems(evs, ins, () => '#123456');
  out[n] = {
    events: evs.map((e) => ({ key: e.key, vid: e.vid, t: e.t, bound: e.bound, basis: e.basis, window: e.window })),
    early: buildEvents(raw, fam, -1e9, 5).map((e) => e.key),
    accepted: ins === doc,
    wrong_sha: acceptInsights(doc, '0'.repeat(64)),
    no_sha: acceptInsights(doc, null),
    bad_schema: acceptInsights(Object.assign({}, doc, { schema: 'x' }), shas[n]),
    no_events: acceptInsights(Object.assign({}, doc, { events: null }), shas[n]),
    items: items.map((it) => ({ ev: it.ev, ins_key: it.ins ? it.ins.key : null,
                                ins_vehicle: it.ins ? it.ins.vehicle : null, ins_tag: it.ins ? it.ins.tag : null,
                                color: it.color, lines: eventInfo(it.ev, it.ins).lines })),
  };
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def viewer_events():
    shas = {n: _sha(ROOT / "viewer" / "data" / (n + ".json")) for n in VIEWER_DATA}
    return _node(NODE_EVENTS % json.dumps(shas))


def test_viewer_data_present():
    assert len(VIEWER_DATA) >= 3
    for n in VIEWER_DATA:
        assert (ROOT / "viewer" / "data" / (n + ".insights.json")).is_file()


def test_build_events_keeps_bound_basis_window(viewer_events):
    for n in VIEWER_DATA:
        raw = json.loads((ROOT / "viewer" / "data" / (n + ".json")).read_text())
        exp = sorted((e for e in raw["events"] if isinstance(e.get("t"), (int, float))), key=lambda e: e["t"])
        got = viewer_events[n]["events"]
        assert len(got) == len(exp)
        for g, e in zip(got, exp):
            assert (g["key"], g["vid"], g["t"]) == (e["key"], e.get("vehicle"), e["t"])
            assert g["bound"] == e.get("bound")
            assert g["basis"] == e.get("basis")
            assert g["window"] == (e["window"][:2] if isinstance(e.get("window"), list) else None)
        assert viewer_events[n]["early"] == [e["key"] for e in exp if e["t"] <= 5]


def test_accept_insights(viewer_events):
    for n in VIEWER_DATA:
        r = viewer_events[n]
        assert r["accepted"] is True, n
        assert r["wrong_sha"] is None and r["no_sha"] is None
        assert r["bad_schema"] is None and r["no_events"] is None


def test_event_items_match_key_and_vehicle(viewer_events):
    for n in VIEWER_DATA:
        raw = json.loads((ROOT / "viewer" / "data" / (n + ".json")).read_text())
        ins = json.loads((ROOT / "viewer" / "data" / (n + ".insights.json")).read_text())
        drawn = [it for it in viewer_events[n]["items"] if it["ev"]["t"] is not None]
        assert len(drawn) == len(viewer_events[n]["events"])
        for it, ev in zip(drawn, viewer_events[n]["events"]):
            assert it["ev"]["bound"] == ev["bound"] and it["ev"]["basis"] == ev["basis"]
            assert it["ev"]["window"] == ev["window"] and it["ev"]["vehicle"] == ev["vid"]
            assert it["color"] == "#123456"
            match = [x for x in ins["events"] if x["key"] == ev["key"] and x.get("vehicle") == ev["vid"]]
            if match:
                assert (it["ins_key"], it["ins_vehicle"]) == (ev["key"], ev["vid"])
                assert it["ins_tag"] == match[0]["tag"]
            else:
                assert it["ins_key"] is None
        held = [it for it in viewer_events[n]["items"] if it["ev"]["t"] is None]
        assert [(h["ins_key"], h["ins_vehicle"]) for h in held] == \
            [(x["key"], x.get("vehicle")) for x in ins["events"] if x["tag"] == "withheld"]
        for h in held:
            assert h["color"] == "#8696b0" and h["lines"][0] == "time withheld"
        assert any(e["key"] for e in raw["events"])


def test_two_vehicles_same_key_get_their_own_insights(viewer_events):
    seen = 0
    for n in VIEWER_DATA:
        items = [it for it in viewer_events[n]["items"] if it["ev"]["t"] is not None]
        keys = [it["ev"]["key"] for it in items]
        for it in items:
            if keys.count(it["ev"]["key"]) > 1 and it["ins_key"]:
                assert it["ins_vehicle"] == it["ev"]["vehicle"]
                seen += 1
    assert seen >= 2


def test_event_panel_says_inferred(viewer_events):
    """M1: an engine event inferred from the overlay speed never reads as a plain 'exact' in the panel."""
    n_inf = 0
    for n in VIEWER_DATA:
        for it in viewer_events[n]["items"]:
            basis = it["ev"].get("basis") or ""
            text = " | ".join(it["lines"])
            if basis.startswith(INFERRED):
                n_inf += 1
                assert INFERRED in text, (n, it["ev"]["key"], text)
                assert not any(line == "exact" or line.startswith("exact:") for line in it["lines"])
            else:
                assert "inferred from overlay speed" not in text
    assert n_inf >= 3


def test_app_uses_events_module():
    app = (ROOT / "viewer" / "app.js").read_text()
    assert "from './events.js'" in app
    # round 26 (critic 3 M1): the flight model moved to flight.js, which app.js imports
    flight = (ROOT / "viewer" / "flight.js").read_text()
    assert "from './events.js'" in flight and "buildEvents(raw, family, tStart, tEnd)" in flight
    assert "from './flight.js'" in app
    assert "eventItems(F.events, F.insights" in app
    assert "acceptInsights(doc, await sha256Hex(" in app
    assert "insightsMatch" not in app and "INSIGHTS_SCHEMA" not in app


# M3: past-flight medians use each baseline flight's current exact time --------------------------------

def _peer(root, name, events, withheld=()):
    d = root / "runs" / name
    d.mkdir(parents=True)
    (d / "telemetry.json").write_text(json.dumps({"events": events, "events_withheld": list(withheld)}))


def test_past_uses_current_peer_times(tmp_path):
    root = tmp_path / "root"
    (root / "data").mkdir(parents=True)

    def st(names, times):
        return {"median": 0, "n": len(names), "names": names, "spread": 1.0, "threshold": 4.0, "times": times}

    thr = {"families": {"starship": {"event_stats": {
        "a|ship": st(["p", "q", "r", "s", "u"], [10.0, 20.0, 30.0, 40.0, 50.0]),
        "b|ship": st(["p", "q", "r"], [10.0, 20.0, 30.0]),
    }}}}
    (root / "data" / "anomaly_thresholds.json").write_text(json.dumps(thr))
    _peer(root, "p", [{"key": "a", "vehicle": "ship", "t": 12.0},                     # moved: 12 used
                      {"key": "b", "vehicle": "ship", "t": 11.0}])
    _peer(root, "q", [{"key": "a", "vehicle": "ship", "t": 21.0, "bound": "lower"},   # now a bound
                      {"key": "b", "vehicle": "booster", "t": 20.0}])                 # other vehicle only
    _peer(root, "r", [{"key": "a", "vehicle": "ship", "t": None}],
          [{"key": "a", "vehicle": "ship", "reason": "frozen"}])                      # now withheld
    _peer(root, "s", [{"key": "a", "vehicle": "ship", "t": 40.0}])                    # unchanged
    # "u" has no run: frozen 50 kept, listed as unchecked
    rd = tmp_path / "me"
    rd.mkdir()
    (rd / "telemetry.json").write_text(json.dumps({
        "schema": "flightreplay/1", "meta": {"name": "me", "family": "starship"}, "vehicles": {},
        "events": [{"key": "a", "label": "A", "t": 35.0, "value": 1.0, "vehicle": "ship"},
                   {"key": "b", "label": "B", "t": 15.0, "value": 1.0, "vehicle": "ship", "bound": "lower"}],
        "events_withheld": []}))
    ins = ib.build(rd, root=root)
    ev = {e["key"]: e for e in ins["events"]}
    a = ev["a"]["past"]
    assert a["names"] == ["p", "s", "u"] and a["times"] == [12.0, 40.0, 50.0] and a["n"] == 3
    assert a["median_t"] == 40.0 and a["offset_s"] == -5.0 and a["status"] == "compared"
    assert [d["name"] for d in a["dropped"]] == ["q", "r"]
    assert a["dropped"][0] == {"name": "q", "frozen_t": 20.0, "why": "now a lower bound (T+21 s)"}
    assert a["dropped"][1]["why"] == "now withheld"
    assert a["unchecked"] == ["u"]
    assert "2 baseline flight(s) dropped: q now a lower bound (T+21 s), r now withheld" in a["note"]
    assert "no current run for u, frozen time used" in a["note"]
    assert "current exact times" in a["note"]
    b = ev["b"]["past"]
    assert b["names"] == ["p"] and b["status"] == "no baseline" and b["offset_s"] is None
    assert b["dropped"] == [{"name": "q", "frozen_t": 20.0, "why": "not in its current outputs"},
                            {"name": "r", "frozen_t": 30.0, "why": "not in its current outputs"}]
    assert "fewer than 2 other flights have this event as an exact time" in b["note"]


def test_bound_event_offset_is_indicative(tmp_path):
    """L3 (cc15): a lower-bound event's offset carries the 'indicative only' note."""
    root = tmp_path / "root"
    (root / "data").mkdir(parents=True)
    thr = {"families": {"starship": {"event_stats": {
        "b|ship": {"median": 0, "n": 3, "names": ["x", "y", "z"], "spread": 1, "threshold": 4, "times": [1.0, 2.0, 3.0]},
        "a|ship": {"median": 0, "n": 3, "names": ["x", "y", "z"], "spread": 1, "threshold": 4, "times": [1.0, 2.0, 3.0]}}}}}
    (root / "data" / "anomaly_thresholds.json").write_text(json.dumps(thr))
    rd = tmp_path / "me"
    rd.mkdir()
    (rd / "telemetry.json").write_text(json.dumps({
        "schema": "flightreplay/1", "meta": {"name": "me", "family": "starship"}, "vehicles": {},
        "events": [{"key": "b", "label": "B", "t": 5.0, "value": 1.0, "vehicle": "ship", "bound": "lower"},
                   {"key": "a", "label": "A", "t": 5.0, "value": 1.0, "vehicle": "ship"}],
        "events_withheld": []}))
    ins = ib.build(rd, root=root)
    ev = {e["key"]: e for e in ins["events"]}
    assert ev["b"]["past"]["offset_s"] == 3.0
    assert "event is a lower bound, offset is indicative only" in ev["b"]["past"]["note"]
    assert "indicative" not in ev["a"]["past"]["note"]


def test_real_runs_compare_only_current_exact_peers():
    """M3 on the committed outputs: no past line leans on a peer whose event is now a bound or withheld."""
    n_dropped = 0
    for p in sorted((ROOT / "runs").glob("*/insights.json")):
        ins = json.loads(p.read_text())
        for e in ins["events"]:
            past = e["past"]
            assert past["unchecked"] == []
            for name, t in zip(past["names"], past["times"]):
                doc = json.loads((ROOT / "runs" / name / "telemetry.json").read_text())
                hit = [x for x in doc["events"] if x["key"] == e["key"] and x.get("vehicle") == e["vehicle"]
                       and isinstance(x.get("t"), (int, float))]
                assert hit and hit[0].get("bound") is None and hit[0]["t"] == pytest.approx(t, abs=1e-3)
            for d in past["dropped"]:
                assert d["name"] not in past["names"] and d["why"]
                n_dropped += 1
    assert n_dropped >= 1


NODE_PAST = """
import { eventInfo } from @READOUT@;
const base = { key: 'meco', label: 'MECO', t: 150, value: 5000, vehicle: 'stage1' };
const ins = (past) => ({ key: 'meco', tag: 'exact', t: 150, past });
const drop = [{ name: 'nrol', frozen_t: 152, why: 'now withheld' }, { name: 'ng25', frozen_t: 149, why: 'now a lower bound (T+149 s)' }];
const out = {
  none: eventInfo(base, ins({ status: 'no baseline', median_t: null, dropped: drop })).lines.slice(-1)[0],
  cmp: eventInfo(base, ins({ status: 'compared', median_t: 148, n: 3, names: ['a', 'b', 'c'], offset_s: 2, dropped: drop.slice(0, 1) })).lines.slice(-1)[0],
  plain: eventInfo(base, ins({ status: 'compared', median_t: 148, n: 3, names: ['a', 'b', 'c'], offset_s: 2, dropped: [] })).lines.slice(-1)[0],
};
console.log(JSON.stringify(out));
"""


def test_past_line_names_dropped_peers():
    r = _node(NODE_PAST)
    assert r["none"] == ("no baseline flights: 2 baseline flights left out "
                         "(nrol now withheld, ng25 now a lower bound (T+149 s))")
    assert r["cmp"] == "+2.0 s vs median of 3 baseline flights (a, b, c); 1 baseline flight left out (nrol now withheld)"
    assert r["plain"] == "+2.0 s vs median of 3 baseline flights (a, b, c)"


# L1: MEDIA.json is pinned; L2: the Flight 14 commit times ---------------------------------------------

def test_media_json_is_pinned():
    im = _load(ROOT / "scripts" / "inputs_manifest.py", "inputs_manifest_c2")
    assert "data/MEDIA.json" in im.GLOBS
    rows = (ROOT / "data" / "INPUTS.sha256").read_text().splitlines()
    line = [r for r in rows if r.endswith("  data/MEDIA.json")]
    assert line == ["%s  data/MEDIA.json" % _sha(ROOT / "data" / "MEDIA.json")]
    assert im.PINNED_SHA256 == _sha(ROOT / "data" / "INPUTS.sha256")


def test_readme_flight14_times():
    assert ("Flight 14's readings (SECO at 506 s) had been in the repository since 1:47 AM ET (commit d0535f0) "
            "and its SpaceX timeline since 2:38 AM ET (commit e22be16)") in README


# L3: latent branches the critic's planted bugs got through ------------------------------------------

def test_timeline_bound_event_gets_no_callout_difference(monkeypatch):
    """cc08: a lower-bound event keeps its callout time but gets no difference from it."""
    tc = _load(ROOT / "crosscheck" / "timeline_check.py", "timeline_check_c2")
    calls = tc.load_callouts()
    rows = [r for r in tc.build()["rows"] if r["derived_bound"] is not None]
    assert rows
    fake = json.loads(json.dumps(calls))
    for r in rows:
        co = fake.setdefault(r["launch"], {})
        co = co.get("callouts", co)
        co[r["event"]] = {"mission_t": r["derived_t"] - 3}
    monkeypatch.setattr(tc, "load_callouts", lambda path=None: fake)
    rows2 = {(r["launch"], r["event"]): r for r in tc.build()["rows"]}
    for r in rows:
        r2 = rows2[(r["launch"], r["event"])]
        assert r2["callout_t"] == r["derived_t"] - 3
        assert r2["derived_minus_callout_s"] is None and r2["derived_minus_spacex_s"] is None
    exact = [r for r in rows2.values() if r["derived_bound"] is None and r["derived_t"] is not None
             and r["callout_t"] is not None]
    assert exact and all(r["derived_minus_callout_s"] is not None for r in exact)


NODE_MECO = """
import { endSummary } from @READOUT@;
const raw = { events: [
  { key: 'meco', t: 170, value: 6000, vehicle: 'booster' },
  { key: 'meco', t: 150, value: 5000, vehicle: 'booster', basis: 'inferred from overlay speed' },
  { key: 'meco', t: 160, value: 7000, vehicle: 'ship' },
], events_withheld: [] };
console.log(JSON.stringify(endSummary(raw).filter((c) => c.key === 'meco')));
"""


def test_end_card_takes_earliest_meco():
    """cc12: with two MECOs the end card shows the earliest, whatever the list order."""
    r = _node(NODE_MECO)
    assert len(r) == 1 and r[0]["t"] == 150 and r[0]["value"] == 5000 and r[0]["inferred"] is True


NODE_INFERRED_EV = """
import { eventInfo } from @READOUT@;
const ev = { key: 'meco', label: 'MECO', t: 150, value: 5000, vehicle: 'stage1',
             basis: 'inferred from overlay speed (proper g from read speed and altitude), not engine telemetry' };
console.log(JSON.stringify({
  with_ins: eventInfo(ev, { key: 'meco', tag: 'exact', t: 150, past: null }).lines,
  bound: eventInfo(Object.assign({}, ev, { bound: 'lower' }), { key: 'meco', tag: 'lower bound', t: 150, past: null }).lines,
  plain: eventInfo(Object.assign({}, ev, { basis: 'read from the overlay' }), { key: 'meco', tag: 'exact', t: 150, past: null }).lines,
}));
"""


def test_panel_reads_basis_from_the_event_itself():
    """M1: the panel row's own basis is enough, even when its insights entry carries none."""
    r = _node(NODE_INFERRED_EV)
    assert r["with_ins"][1] == "gated, inferred from overlay speed: 5000 km/h"
    assert "inferred from overlay speed, not engine telemetry" in r["bound"]
    assert not any("inferred" in line for line in r["plain"])

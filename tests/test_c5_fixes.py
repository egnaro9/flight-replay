"""Fixes for cold critic 5 (M1, L1 to L5).

M1: the altitude gauge carries the MODEL marker exactly while the shown altitude is modelled, and
    the stylesheet shows it then (and only the two pinned rules style it).
L1: the event panel's rows and lines come from readout.js evPanelRows: a row names an inferred,
    derived or bound event as such, and the selected event shows every line of eventInfo.
L2: verify_all fails its pytest step when a test was skipped, unless --allow-skips is given.
L3: the engine-out and throttle-bucket checks say "no overlay G on this vehicle" where overlay G
    was never read, and the README says where they run.
L4: the hero caption says the recording draws the booster's boostback solid.
L5: a Max Q or plateau-apogee offset against the baseline median is given to the whole second,
    as "about", and says why.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
VIEWER = ROOT / "viewer"
SHIM = ROOT / "tests" / "viewer_shim"
VIEWER_DATA = sorted(p.stem for p in (VIEWER / "data").glob("*.json")
                     if "." not in p.stem and p.stem != "index")
README = (ROOT / "README.md").read_text()
FLAT = " ".join(README.split())


def _raw(n):
    return json.loads((VIEWER / "data" / f"{n}.json").read_text())


def _node(script, *args, timeout=600):
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    r = subprocess.run([NODE, "--input-type=module", "-e", script, *args], capture_output=True, text=True,
                       timeout=timeout, cwd=str(VIEWER))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# M1: the altitude gauge's MODEL marker ----------------------------------------------------------------

NODE_GAUGE = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const out = {};
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  const ts = new Set();
  for (const v of F.vehicles) for (const tt of v.t) if (tt >= F.tStart && tt <= F.tEnd) ts.add(tt);
  const rows = [];
  for (const t of [...ts].sort((a, b) => a - b)) {
    hud.update({ t, wall: 0, active: F.first, follow: null });
    for (const p of hud.panels) {
      rows.push([p.v.id, t, p.al.num.textContent, p.al.el.className.split(/\s+/).includes('model')]);
    }
  }
  out[n] = { rows, html: hud.panels.map((p) => [p.v.id, p.el.innerHTML]) };
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def gauge_out():
    return _node(NODE_GAUGE, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA))


def test_altitude_gauge_is_marked_model_exactly_while_modelled(gauge_out):
    n_model = n_read = 0
    for n in VIEWER_DATA:
        veh = _raw(n)["vehicles"]
        idx = {vid: {t: i for i, t in enumerate(v["t"])} for vid, v in veh.items()}
        for vid, t, text, model in gauge_out[n]["rows"]:
            i = idx[vid].get(t)
            if i is None:
                continue
            st = (veh[vid].get("alt_status") or [None] * len(veh[vid]["t"]))[i]
            want = text != "--" and st == "model"
            assert model == want, (n, vid, t, text, st)
            n_model += want
            n_read += text != "--" and not want
    assert n_model >= 200, "Flight 15's ship altitude is modelled for 273 s"
    assert n_read >= 500


def test_altitude_gauge_has_the_model_tag_and_the_speed_gauge_does_not(gauge_out):
    tag = '<span class="g-tag">MODEL</span>'
    for n in VIEWER_DATA:
        for vid, html in gauge_out[n]["html"]:
            gauges = html.split('<div class="gauge">')[1:]
            assert len(gauges) == 2, (n, vid)
            sp, al = gauges
            assert '<span class="g-label">SPEED</span>' in sp and tag not in sp
            assert '<span class="g-label">ALTITUDE</span>' in al and al.count(tag) == 1, (n, vid)


def _css_rules(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(m.group(1).strip(), " ".join(m.group(2).split()))
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css)]


def test_stylesheet_shows_the_model_tag_on_a_model_gauge():
    rules = [r for r in _css_rules((VIEWER / "style.css").read_text()) if "g-tag" in r[0]]
    assert [r[0] for r in rules] == [".g-tag", ".gauge.model .g-tag"]
    base, shown = rules[0][1], rules[1][1]
    assert shown == "opacity: 1;"
    assert "opacity: 0;" in base
    for bad in ("display", "visibility", "transparent", "font-size: 0", "clip", "transform"):
        assert bad not in base, bad
    assert "color: #ffd27a;" in base and "font-size: calc(var(--g) * 0.074);" in base
    # nothing else hides a model gauge or its read-out
    for sel, decl in _css_rules((VIEWER / "style.css").read_text()):
        if ".model" in sel:
            assert sel == ".gauge.model .g-tag", sel


# L1: the event panel -------------------------------------------------------------------------------

NODE_PANEL = r"""
import { readFileSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
const [viewer, namesJson] = process.argv.slice(1);
const { buildFlight, DISPLAY } = await import(pathToFileURL(viewer + '/flight.js').href);
const { eventItems, acceptInsights } = await import(pathToFileURL(viewer + '/events.js').href);
const { eventInfo, evPanelRows } = await import(pathToFileURL(viewer + '/readout.js').href);
const out = {};
for (const n of JSON.parse(namesJson)) {
  const bytes = readFileSync(viewer + '/data/' + n + '.json');
  const F = buildFlight(JSON.parse(bytes.toString('utf8')), { name: n, file: n + '.json' });
  const ip = viewer + '/data/' + n + '.insights.json';
  F.insights = existsSync(ip) ? acceptInsights(JSON.parse(readFileSync(ip, 'utf8')),
                                               createHash('sha256').update(bytes).digest('hex')) : null;
  const items = eventItems(F.events, F.insights, (ev) => ev.color);
  const sel = items.map((it, i) => evPanelRows(items, i, DISPLAY));
  out[n] = { insights: !!F.insights, none: evPanelRows(items, -1, DISPLAY),
             items: items.map((it) => ({ key: it.ev.key, vehicle: it.ev.vehicle, bound: it.ev.bound || null,
                                         basis: it.ev.basis || (it.ins && it.ins.basis) || '',
                                         tag: it.ins ? it.ins.tag || '' : '',
                                         info: eventInfo(it.ev, it.ins) })),
             sel, display: DISPLAY };
}
out.empty = [evPanelRows([], 0, {}), evPanelRows(null, 0, null)];
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def panel_out():
    return _node(NODE_PANEL, str(VIEWER), json.dumps(VIEWER_DATA))


def test_event_panel_detail_is_every_line(panel_out):
    n_lines = 0
    for n in VIEWER_DATA:
        o = panel_out[n]
        assert o["insights"], n
        items = o["items"]
        assert len(items) >= 5
        assert all(r["detail"] is None and r["sel"] is False for r in o["none"])
        for i, rows in enumerate(o["sel"]):
            assert len(rows) == len(items)
            for j, r in enumerate(rows):
                if j == i:
                    assert r["sel"] is True and r["detail"] == items[i]["info"]["lines"], (n, i)
                    n_lines += len(r["detail"])
                else:
                    assert r["sel"] is False and r["detail"] is None
    assert n_lines >= 80
    assert panel_out["empty"] == [[], []]


def test_event_panel_rows_name_inferred_bound_and_derived_events(panel_out):
    seen = set()
    for n in VIEWER_DATA:
        o = panel_out[n]
        for it, r in zip(o["items"], o["none"]):
            v = it["vehicle"]
            title = it["info"]["title"] + (f" ({o['display'].get(v, v)})" if v else "")
            assert r["title"] == title
            first = it["info"]["lines"][0]
            if first == "time withheld":
                q = ""
            elif it["basis"].startswith("inferred"):
                q = "inferred"
            elif it["tag"] == "lower bound" or (not it["tag"] and it["bound"] == "lower"):
                q = "lower bound"
            elif it["basis"].startswith("derived"):
                q = "derived"
            else:
                q = ""
            assert r["row"] == first + (f" ({q})" if q else ""), (n, it["key"], r["row"])
            seen.add(q)
    assert {"inferred", "lower bound", "derived", ""} <= seen


NODE_ROWS = r"""
import { pathToFileURL } from 'node:url';
const [viewer] = process.argv.slice(1);
const { evPanelRows } = await import(pathToFileURL(viewer + '/readout.js').href);
const it = (ev, ins) => ({ ev, ins, color: '#fff' });
const rows = evPanelRows([
  it({ key: 'seco', label: 'SECO', t: 500, vehicle: 'ship' }, { key: 'seco', tag: 'exact', t: 500, basis: 'inferred from speed' }),
  it({ key: 'meco', label: 'MECO', t: 139, vehicle: 'booster', bound: 'lower' }, undefined),
  it({ key: 'max_q', label: 'Max Q', t: 62, basis: 'derived from speed and altitude' }, undefined),
  it({ key: 'liftoff', label: 'Liftoff', t: 0 }, undefined),
], 1, { booster: 'Super Heavy' });
console.log(JSON.stringify(rows));
"""


def test_event_panel_rows_without_insights_or_with_basis_only_in_insights():
    r = _node(NODE_ROWS, str(VIEWER))
    assert [x["row"] for x in r] == ["T+8:20 (inferred)", "T+2:19 (lower bound)", "T+1:02 (derived)", "T+0:00"]
    assert [x["title"] for x in r] == ["SECO (ship)", "MECO (Super Heavy)", "Max Q", "Liftoff"]
    assert [x["detail"] is not None for x in r] == [False, True, False, False]


def test_app_draws_the_rows_it_is_given():
    app = (VIEWER / "app.js").read_text()
    body = app[app.index("function renderEvPanel()"):app.index("async function sha256Hex")]
    assert "const rows = evPanelRows(evItems(), S.evSel, DISPLAY);" in body
    for s in ("a.textContent = r.title;", "c.textContent = r.row;", "t.textContent = r.title;",
              "for (const line of r.detail) {", "l.textContent = line;", "info.appendChild(l);",
              "if (r.detail) {", "list.appendChild(b);"):
        assert body.count(s) == 1, s
    assert "lines[" not in body and "slice(" not in body and "eventInfo" not in app


# L2: skipped tests fail the check ------------------------------------------------------------------

def test_pytest_ok_rejects_skipped_tests():
    va = _load(ROOT / "scripts" / "verify_all.py", "va_c5")
    good = "....\n1221 passed in 400.00s\n"
    skip = "....\n1118 passed, 103 skipped in 300.00s\n"
    assert va.pytest_skipped(good) == 0 and va.pytest_skipped(skip) == 103
    assert va.pytest_ok(0, good) is True
    assert va.pytest_ok(0, skip) is False
    assert va.pytest_ok(0, skip, True) is True
    assert va.pytest_ok(0, "1 skipped in 1s\n", True) is False   # nothing passed
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert 'ap.add_argument("--allow-skips", action="store_true",' in src


# L3: engine checks without overlay G -------------------------------------------------------------

def _doc(gs):
    t = list(range(0, 200))
    v = {"t": t, "proper_g": [1.5] * len(t), "speed_status": ["read"] * len(t), "g_status": gs(len(t))}
    return {"vehicles": {"booster": dict(v), "ship": dict(v)}, "events": [], "events_withheld": []}


def test_no_overlay_g_is_named():
    from flightreplay.insights import engine as e
    sec = e.section(_doc(lambda k: ["absent"] * k), {})
    assert sec["throttle_bucket"]["status"] == e.NO_G_REASON
    assert [x["status"] for x in sec["engine_out_candidates"]] == [e.NO_G_REASON] * 2
    assert e.NO_G_REASON == "not assessed: no overlay G on this vehicle (g_status is never read)"
    sec = e.section(_doc(lambda k: ["read"] * k), {})
    assert sec["throttle_bucket"]["status"] == "assessed"
    sec = e.section(_doc(lambda k: [None] * k), {})
    assert sec["throttle_bucket"]["status"] == "assessed"
    sec = e.section(_doc(lambda k: ["absent"] * (k - 1) + ["read"]), {})
    assert sec["throttle_bucket"]["status"] == e.GAP_REASON


def test_committed_runs_say_no_overlay_g():
    from flightreplay.insights import engine as e
    no = []
    for p in sorted((ROOT / "runs").glob("*/insights.json")):
        ei = json.loads(p.read_text())["engine_inferred"]
        tel = json.loads((p.parent / "telemetry.json").read_text())["vehicles"]
        for it in ei["engine_out_candidates"]:
            gs = tel[it["vehicle"]].get("g_status") or []
            never = bool(gs) and not any(x in ("read", None) for x in gs)
            assert (it["status"] == e.NO_G_REASON) == never, (p.parent.name, it["vehicle"])
            assert it["status"] != e.GAP_REASON or not never
        b = ei["throttle_bucket"]
        gs = tel[b["vehicle"]].get("g_status") or []
        never = bool(gs) and not any(x in ("read", None) for x in gs)
        assert (b["status"] == e.NO_G_REASON) == never, p.parent.name
        if all(it["status"] == e.NO_G_REASON for it in ei["engine_out_candidates"]):
            no.append(p.parent.name)
    assert {"ss13", "ss14", "ss15", "old23"} <= set(no)


def test_readme_says_where_the_engine_checks_run():
    import readme_fragments as rf
    s = rf.eo_runs(str(ROOT))
    assert f"<!-- gen:eo_runs -->{s}<!-- /gen:eo_runs -->" in README
    ran, none = s.split(", and on ")
    assert "nrol" in ran and "ss14" not in ran and "ss14" in none and "nrol" not in none
    assert "The engine-out and throttle-bucket checks need overlay G read on the vehicle:" in FLAT


# L4: the hero caption -----------------------------------------------------------------------------

def test_hero_caption_names_the_solid_boostback():
    cap = README.split("![Starship Flight 15 replayed from its webcast overlay](docs/hero.gif)")[1].split("\n\n")[1]
    assert "It also draws the booster's boostback as a solid line, although its altitude was not read there " \
           "and its ground track is modelled; the current globe dims that span and the info panel lists it." in cap


# L5: plateau offsets ------------------------------------------------------------------------------

NODE_PAST = r"""
import { pathToFileURL } from 'node:url';
const [viewer] = process.argv.slice(1);
const { eventInfo } = await import(pathToFileURL(viewer + '/readout.js').href);
const past = (o, med) => ({ status: 'compared', median_t: med, offset_s: o, n: 5, names: ['a', 'b', 'c', 'd', 'e'] });
const ins = (key, o, med, tag) => ({ key, tag: tag || 'exact', t: 200, past: past(o, med) });
const last = (ev, i) => eventInfo(ev, i).lines.slice(-1)[0];
console.log(JSON.stringify({
  apogee: last({ key: 'apogee', t: 242, value: 114 }, ins('apogee', -19.0, 261)),
  apogee_half: last({ key: 'apogee', t: 242, value: 114 }, ins('apogee', 0.5, 261)),
  apogee_zero: last({ key: 'apogee', t: 242, value: 114 }, ins('apogee', 0.4, 261)),
  max_q: last({ key: 'max_q', t: 68, value: 30 }, ins('max_q', -3.0, 71)),
  meco: last({ key: 'meco', t: 150, value: 5000 }, ins('meco', 1.5, 148.5)),
  bound: last({ key: 'apogee', t: 242, value: 114, bound: 'lower' }, ins('apogee', 3.5, 238.5, 'lower bound')),
}));
"""


def test_plateau_offsets_are_whole_seconds_and_qualified():
    o = _node(NODE_PAST, str(VIEWER))
    names = "median of 5 baseline flights (a, b, c, d, e)"
    assert o["apogee"] == f"about -19 s vs {names}; apogee times are the middles of flat plateaus"
    assert o["apogee_half"] == f"about +1 s vs {names}; apogee times are the middles of flat plateaus"
    assert o["apogee_zero"] == f"about 0 s vs {names}; apogee times are the middles of flat plateaus"
    assert o["max_q"] == f"about -3 s vs {names}; Max Q times are the middles of q windows"
    assert o["meco"] == f"+1.5 s vs {names}"
    assert o["bound"] == f"+3.5 s vs {names}"


def test_no_viewer_file_gives_a_tenth_for_a_plateau_offset(panel_out):
    n = 0
    for name in VIEWER_DATA:
        for it in panel_out[name]["items"]:
            for line in it["info"]["lines"]:
                if " s vs median" not in line:
                    continue
                if it["key"] in ("max_q", "apogee") and it["tag"] == "exact":
                    n += 1
                    assert re.match(r"about [+-]?\d+ s vs median", line), (name, line)
    assert n >= 4
    nrol = [x for x in panel_out["nrol"]["items"] if x["key"] == "apogee" and x["vehicle"] == "stage1"][0]
    assert any(line.startswith("about -19 s vs median of 5 baseline flights") for line in nrol["info"]["lines"])

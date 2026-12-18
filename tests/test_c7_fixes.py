"""Fixes for cold critic 7 (L1 to L6, all low; the critic approved).

L1: the chart header and the hover readout print a whole-km altitude without a decimal, as the
    gauge and the end card do.
L2: the "now" caption and the pop-up notices carry the event's qualifiers (a bound, "inferred",
    "time approximate" with its reason), as the timeline flags and the NEXT caption do.
L3: the README lock hashes validation/results/*.csv, so a quick check notices an edited mutation
    row; the two stale mutation logs that nothing wrote any more are gone.
L4: media_check counts a text file that holds a picture or video as a data: URI as a media file.
L5: the viewer's "[threshold at the 3 s floor]" note is tested.
L6: the planted-bug snapshot is a git checkout, so base00 runs the whole suite; a base00 run that
    skips a test fails.
"""
import base64
import importlib.util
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

NODE = shutil.which("node") or ("/opt/node22/bin/node" if Path("/opt/node22/bin/node").exists() else None)
VIEWER = ROOT / "viewer"
SHIM = ROOT / "tests" / "viewer_shim"
VIEWER_DATA = sorted(p.stem for p in (VIEWER / "data").glob("*.json")
                     if "." not in p.stem and p.stem != "index")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _node(script, *args, timeout=600):
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    r = subprocess.run([NODE, "--input-type=module", "-e", script, *args], capture_output=True, text=True,
                       timeout=timeout, cwd=str(VIEWER))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# One node run for L1, L2 and L5 ---------------------------------------------------------------------

NODE_VIEW = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
const doc = installDom();
const { Hud, wholeKmAt } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const { readout, nowCaption, toastWhen } = await import(pathToFileURL(viewer + '/readout.js').href);
const { DEFS } = await import(pathToFileURL(viewer + '/charts.js').href);
const altDef = DEFS.find((d) => d.key === 'alt_km');
const out = {};
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const r = { readout: [], chart: [], events: [], toasts: [], captions: [] };
  for (const v of F.vehicles) {
    const tt = v.d.t;
    for (let i = 0; i < tt.length; i++) {
      const f = readout(v, tt[i]).fields.find((x) => x.key === 'alt_km');
      if (f.value != null) r.readout.push([v.role, tt[i], f.value, f.text]);
      const half = i + 1 < tt.length ? (tt[i] + tt[i + 1]) / 2 : null;
      for (const t of half == null ? [tt[i]] : [tt[i], half]) {
        const x = v.sample('alt_km', t);
        if (x != null) r.chart.push([v.role, t, x, wholeKmAt(v, t), altDef.fmt(x, v, t)]);
      }
    }
  }
  const hud = new Hud({}, {});
  hud.setFlight(F);
  for (const ev of F.events) {
    r.events.push({ key: ev.key, title: ev.title, t: ev.t, basis: ev.basis ?? null, bound: ev.bound ?? null,
                    window: ev.window ?? null, quiet: !!ev.quiet, veh: ev.veh ? ev.veh.role : null,
                    now: nowCaption(ev), when: toastWhen(ev) });
    hud.toast(ev, 0);
    const kids = doc.byId['toasts'].children;
    r.toasts.push(kids[kids.length - 1].innerHTML);
  }
  for (const ev of F.events) {
    if (ev.t < 0) continue;
    const active = ev.veh || F.first;
    hud.update({ t: ev.t, wall: 0, active, follow: null });
    r.captions.push([ev.key, ev.t, doc.byId['cap-now'].textContent]);
  }
  out[n] = r;
}
// L5: made-up event flags, one at the 3 s floor and one above it
const raw = JSON.parse(readFileSync(viewer + '/data/' + JSON.parse(namesJson)[0] + '.json', 'utf8'));
const flag = (key, floor) => ({ kind: 'event', key, vehicle: 'ship', t: 506, basis: null, deviation: 16.5,
  baseline_median: 490, threshold: 3, baseline_names: ['a', 'b'], confidence: 'low', n: 6, floor_bound: floor });
raw.anomalies = { status: 'flagged', flags: [flag('seco', true), flag('meco', false)], incomplete: [], uninformative: [] };
const hud2 = new Hud({}, {});
hud2.setFlight(buildFlight(raw, { name: 'x', file: 'x.json' }));
out.floor = doc.byId['info-body'].innerHTML || doc.byId['info'].innerHTML;
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def view():
    return _node(NODE_VIEW, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA))


# L1 -------------------------------------------------------------------------------------------------

def test_hover_readout_prints_whole_km_without_a_decimal(view):
    n_whole = 0
    for n in VIEWER_DATA:
        for role, t, value, text in view[n]["readout"]:
            if value >= 100 and float(value).is_integer():
                n_whole += 1
                assert text == f"{int(value):,} km", (n, role, t, text)
            else:
                num = text[:-3]
                assert text.endswith(" km") and len(num.split(".")[-1]) == 1, (n, role, t, text)
                assert abs(float(num) - value) <= 0.05 + 1e-9, (n, role, t, text)
    assert n_whole > 500


def test_ss15_ship_readout_at_t491_reads_162_km(view):
    got = {(r, t): txt for r, t, _, txt in view["ss15"]["readout"]}
    assert any(txt == "162 km" for (r, t), txt in got.items() if abs(t - 491) < 1e-9), got.get(("upper", 491))


def test_chart_header_follows_the_gauge_whole_km_rule(view):
    n_whole = n_frac = 0
    for n in VIEWER_DATA:
        for role, t, x, whole, txt in view[n]["chart"]:
            if whole:
                n_whole += 1
                assert txt == f"{math.floor(x + 0.5):,}", (n, role, t, txt)   # JS Math.round
            else:
                n_frac += 1
                assert len(txt.split(".")[-1]) == 1 and "." in txt, (n, role, t, txt)
                assert abs(float(txt) - x) <= 0.05 + 1e-9, (n, role, t, txt)
    assert n_whole > 500 and n_frac > 500


def test_chart_formatters_take_the_vehicle_and_time():
    src = (VIEWER / "charts.js").read_text()
    assert "txt = def.fmt(val, v, t);" in src
    assert "wholeKmAt(v, t) ? fmtInt(x) : x.toFixed(1)" in src


# L2 -------------------------------------------------------------------------------------------------

def _inferred(b):
    return isinstance(b, str) and b.startswith("inferred")


def test_now_caption_carries_the_event_qualifiers(view):
    seen = set()
    for n in VIEWER_DATA:
        for e in view[n]["events"]:
            now = e["now"]
            assert now.startswith(e["title"]), (n, e["key"], now)
            assert ("inferred" in now) == _inferred(e["basis"]), (n, e["key"], now)
            bound = e["bound"] is not None
            approx = not bound and e["key"] in ("max_q", "apogee")
            assert ("time approximate" in now) == approx, (n, e["key"], now)
            says = "AT LEAST" in e["title"] or "AT OR AFTER" in e["title"]
            assert ("lower bound" in now) == (bound and not says), (n, e["key"], now)
            if bound:
                assert says or "lower bound" in now, (n, e["key"], now)
            if _inferred(e["basis"]):
                seen.add("inferred")
            if approx:
                seen.add("approx")
    assert seen == {"inferred", "approx"}


NODE_CAP = r"""
import { pathToFileURL } from 'node:url';
const [viewer] = process.argv.slice(1);
const { nowCaption, toastWhen } = await import(pathToFileURL(viewer + '/readout.js').href);
const ev = (o) => Object.assign({ key: 'meco', title: 'MECO', t: 139, bound: null, basis: null, window: null }, o);
console.log(JSON.stringify([
  nowCaption(ev({})), nowCaption(ev({ bound: 'lower' })), nowCaption(ev({ key: 'apogee', title: 'APOGEE', bound: 'value' })),
  nowCaption(ev({ title: 'MECO, AT OR AFTER T+139', bound: 'lower', basis: 'inferred from acceleration' })),
  nowCaption(ev({ key: 'max_q', title: 'MAX Q' })), nowCaption(null),
  toastWhen(ev({ bound: 'lower' })), toastWhen(ev({ key: 'max_q', window: [60, 68] })), toastWhen(ev({ t: null })),
]));
"""


def test_now_caption_and_toast_time_rules():
    got = _node(NODE_CAP, str(VIEWER))
    assert got == ["MECO", "MECO, time is a lower bound", "APOGEE, lower bound",
                   "MECO, AT OR AFTER T+139, inferred", "MAX Q, time approximate", "",
                   "at or after T+02:19", "about T+02:19, q window T+01:00 to T+01:08, biased late", ""]


def test_now_caption_on_screen_is_the_qualified_caption(view):
    checked = 0
    for n in VIEWER_DATA:
        evs = {(e["key"], e["t"]): e for e in view[n]["events"]}
        for key, t, cap in view[n]["captions"]:
            e = evs[(key, t)]
            if cap == e["now"]:
                checked += 1
            # a caption is always a whole qualified caption of some event (or COUNTDOWN / empty)
            assert cap in {x["now"] for x in view[n]["events"]} | {"COUNTDOWN", ""}, (n, key, cap)
        for key, t, cap in view[n]["captions"]:
            e = evs[(key, t)]
            if _inferred(e["basis"]) and not e["quiet"]:
                assert cap == e["now"] and "inferred" in cap, (n, key, cap)
    assert checked > 0


def test_toasts_show_about_and_the_reason_for_approximate_times(view):
    for n in VIEWER_DATA:
        for e, html in zip(view[n]["events"], view[n]["toasts"]):
            when = e["when"]
            assert html.endswith("<em>" + _esc(when) + "</em>"), (n, e["key"], html)
            bound = e["bound"] is not None
            if not bound and e["key"] == "max_q":
                assert when.startswith("about T+") and when.endswith("biased late"), when
            if not bound and e["key"] == "apogee":
                assert when.startswith("about T+") and when.endswith("middle of a flat plateau"), when
            if bound:
                assert when.startswith(("at or after T", "lower bound, largest read sample at T")), when
            if e["key"] not in ("max_q", "apogee") and not bound:
                assert when.startswith("T"), when


# L3 -------------------------------------------------------------------------------------------------

def test_the_lock_covers_the_mutation_csv_rows(tmp_path):
    rl = _load(ROOT / "scripts" / "readme_lock.py", "readme_lock_c7")
    assert "validation/results/*.csv" in rl.OUTPUT_GLOBS
    for pat in rl.OUTPUT_GLOBS:
        for p in ROOT.glob(pat):
            rel = p.relative_to(ROOT)
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, tmp_path / rel)
    before = rl.outputs_sha256(str(tmp_path))
    assert before == rl.outputs_sha256(str(ROOT))
    csv = tmp_path / "validation" / "results" / "mutation_current.csv"
    lines = csv.read_text().splitlines()
    i = next(k for k, line in enumerate(lines) if ",missed,kill," in line)
    lines[i] = lines[i].replace(",missed,kill,", ",caught,kill,")
    csv.write_text("\n".join(lines) + "\n")
    assert rl.outputs_sha256(str(tmp_path)) != before


def test_no_stale_mutation_logs_remain():
    assert sorted(p.name for p in (ROOT / "validation" / "results").glob("*.log")) == []


@pytest.mark.parametrize("which", ["gate", "current"])
def test_mutation_csv_rows_add_up_to_the_json(which):
    import csv
    rows = list(csv.DictReader(open(ROOT / "validation" / "results" / f"mutation_{which}.csv")))
    j = json.loads((ROOT / "validation" / "results" / f"mutation_{which}.json").read_text())
    app = [r for r in rows if r["outcome"] != "na"]
    kill = [r for r in app if r["op_type"] == "kill"]
    diag = [r for r in app if r["op_type"] == "diagnostic"]
    assert j["applied"] == len(app)
    assert j["material_applied"] == len(kill)
    assert j["material_caught"] == sum(r["outcome"] == "caught" for r in kill)
    assert j["immaterial_applied"] == len(diag)
    assert j["immaterial_caught"] == sum(r["outcome"] == "caught" for r in diag)
    assert j["errors"] == sum(r["outcome"] == "error" for r in app)


# L4 -------------------------------------------------------------------------------------------------

def _mc():
    return _load(ROOT / "scripts" / "media_check.py", "media_check_c7")


def _b64_picture():
    return base64.b64encode((ROOT / "docs" / "hero.gif").read_bytes()[:600]).decode()


@pytest.mark.parametrize("make,want", [
    (lambda b: '<img src="data:' + 'image/jpeg;base64,' + b + '">', True),
    (lambda b: "url(data:" + "image/png;base64," + b + ")", True),
    (lambda b: "<video src='data:" + "video/mp4;base64," + b + "'>", True),
    (lambda b: 'url("data:' + 'image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22%3E")', True),
    (lambda b: "data:" + "image/svg+xml;charset=utf-8,<svg viewBox='0 0 1 1'/>", True),
    (lambda b: "the scheme data:" + "image/png;base64, is named here", False),
    (lambda b: "plain text " + b[:20], False),
])
def test_embedded_media_is_found(make, want):
    assert _mc().embedded_media(make(_b64_picture()).encode()) is want


def test_a_page_holding_an_embedded_picture_must_be_listed(tmp_path):
    mc = _mc()
    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "viewer").mkdir()
    (tmp_path / "data" / "MEDIA.json").write_text("{}")
    (tmp_path / "README.md").write_text("x\n")
    (tmp_path / "viewer" / "preview.html").write_text('<img src="data:' + 'image/gif;base64,' + _b64_picture() + '">')
    (tmp_path / "viewer" / "app.js").write_text("const x = 'data:' + 'image/png;base64,';\n")
    assert mc.problems(str(tmp_path)) == [("viewer/preview.html", "media file outside docs/ and runs/ not listed")]


def test_no_tracked_text_file_holds_an_embedded_picture():
    mc = _mc()
    embedded = [r for r in mc.media_files(str(ROOT)) if not r.lower().endswith(mc.MEDIA_EXT)
                and mc.embedded_media((ROOT / r).read_bytes())]
    assert embedded == []


# L5 -------------------------------------------------------------------------------------------------

def test_info_panel_names_the_3_s_floor_only_on_a_floor_bound_flag(view):
    html = view["floor"]
    items = [x for x in html.split("<li>")[1:]]
    seco = next(x for x in items if x.startswith("seco "))
    meco = next(x for x in items if x.startswith("meco "))
    assert "[threshold at the 3 s floor]" in seco
    assert "[low confidence: n=6 baseline flights]" in seco
    assert "[threshold at the 3 s floor]" not in meco
    assert "[low confidence: n=6 baseline flights]" in meco


# L6 -------------------------------------------------------------------------------------------------

def _rm():
    sys.path.insert(0, str(ROOT / "dev" / "mut"))
    return _load(ROOT / "dev" / "mut" / "run_mutants.py", "run_mutants_c7")


def test_base00_that_skips_a_test_fails():
    rm = _rm()
    assert rm.classify("base00", 0, "1267 passed in 400.0s") == "SURVIVED"
    assert rm.classify("base00", 0, "1266 passed, 1 skipped in 400.0s") == "SKIPS"
    assert rm.classify("base00", 1, "1 failed, 1266 passed") == "KILLED"
    assert rm.classify("k01_x", 0, "1266 passed, 1 skipped in 400.0s") == "SURVIVED"
    assert rm.classify("k01_x", 1, "1 failed") == "KILLED"


def test_snapshot_is_a_git_checkout_holding_the_runs(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not on PATH")
    tracked_here = subprocess.run(["git", "ls-files", "runs"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not tracked_here:
        pytest.skip("not a git checkout")
    rm = _rm()
    snap = tmp_path / "snap"
    rm.snapshot(str(snap))
    tracked = subprocess.run(["git", "ls-files", "runs"], cwd=snap, capture_output=True, text=True).stdout.split()
    assert sorted(tracked) == sorted(tracked_here)
    assert (snap / ".git").is_dir()

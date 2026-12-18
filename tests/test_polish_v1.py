"""Tests for polish-v1 (Cold Critic 8 low notes L1 to L5)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "viewer"
SHIM = ROOT / "tests" / "viewer_shim"
VIEWER_DATA = sorted(p.stem for p in (VIEWER / "data").glob("*.json")
                     if not p.stem.endswith(".insights") and p.stem != "index")

sys.path.insert(0, str(ROOT / "scripts"))
import media_check  # noqa: E402
from flightreplay.insights import build as insights_build  # noqa: E402
from flightreplay.insights import plan  # noqa: E402


def _node(script, *args):
    p = subprocess.run(["node", "--input-type=module", "-e", script, *args],
                       capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


# L1: .ico in MEDIA_EXT and base64 images inside .ipynb ---------------------------------------------

def test_ico_in_media_ext_and_detected(tmp_path):
    assert ".ico" in media_check.MEDIA_EXT
    (tmp_path / "favicon.ico").write_bytes(b"\x00\x00\x01\x00\x01\x00")
    assert media_check.media_files(str(tmp_path)) == ["favicon.ico"]


def test_ipynb_embedded_base64_and_svg_detected(tmp_path):
    b64 = "iVBORw0KGgo" + "AAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    k_png = "image/" + "png"
    k_svg = "image/" + "svg+xml"
    svg_tag = "<" + "svg width='1' height='1'></svg>"
    nb_str = {"cells": [{"outputs": [{"data": {k_png: b64}}]}]}
    nb_list = {"cells": [{"outputs": [{"data": {k_png: [b64[:12], b64[12:24], b64[24:]]}}]}]}
    nb_svg = {"cells": [{"outputs": [{"data": {k_svg: [svg_tag]}}]}]}
    nb_clean = {"cells": [{"outputs": [{"data": {"text/plain": ["42"]}}]}]}
    (tmp_path / "a.ipynb").write_text(json.dumps(nb_str))
    (tmp_path / "b.ipynb").write_text(json.dumps(nb_list))
    (tmp_path / "c.ipynb").write_text(json.dumps(nb_svg))
    (tmp_path / "clean.ipynb").write_text(json.dumps(nb_clean))
    found = media_check.media_files(str(tmp_path))
    assert found == ["a.ipynb", "b.ipynb", "c.ipynb"]


# L2: wholeKmAt and kmText only treat >= 100 km as whole km -----------------------------------------

NODE_L2 = r"""
import { register } from 'node:module';
import { pathToFileURL } from 'node:url';
const [shim, viewer] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { wholeKmAt } = await import(pathToFileURL(viewer + '/hud.js').href);
const { makeVehicle } = await import(pathToFileURL(viewer + '/flight.js').href);
const { readout } = await import(pathToFileURL(viewer + '/readout.js').href);
const v = makeVehicle('stage1', {
  t: [0, 1, 2, 3, 4],
  alt_km: [63, 99, 100, 114, 114.5],
  alt_status: ['read', 'read', 'read', 'read', 'read'],
  speed_kmh: [1000, 2000, 3000, 4000, 4100],
  speed_status: ['read', 'read', 'read', 'read', 'read'],
}, 'first', '#fff');
const whole = {};
const ro = {};
for (const t of [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4]) whole[String(t)] = wholeKmAt(v, t);
for (const t of [0, 1, 2, 3, 4]) {
  ro[String(t)] = readout(v, t).fields.find((f) => f.key === 'alt_km').text;
}
console.log(JSON.stringify({ whole, ro }));
"""


def test_whole_km_only_at_100_km_and_up():
    got = _node(NODE_L2, str(SHIM), str(VIEWER))
    assert got["whole"] == {
        "0": False, "0.5": False, "1": False, "1.5": False,
        "2": True, "2.5": True, "3": True, "3.5": False, "4": False,
    }
    assert got["ro"] == {
        "0": "63.0 km", "1": "99.0 km", "2": "100 km", "3": "114 km", "4": "114.5 km",
    }


# L3 & L5: chart headers (model mark, derived subtitle) and modelled altitude legend ----------------

NODE_L3_L5 = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
const doc = installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight, makeVehicle } = await import(pathToFileURL(viewer + '/flight.js').href);
const { Charts, DEFS } = await import(pathToFileURL(viewer + '/charts.js').href);

const legends = {};
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  legends[n] = doc.byId['legend'].innerHTML;
}

// Synthetic flight with a modelled altitude sample at t=1 and read at t=0
const v = makeVehicle('stage1', {
  t: [0, 1, 2],
  alt_km: [50, 60, 70],
  alt_status: ['read', 'model', 'read'],
  speed_kmh: [1000, 1200, 1400],
  speed_status: ['read', 'read', 'read'],
  proper_g: [2.0, 2.1, 2.2],
  q_kpa: [10, 12, 11],
}, 'first', '#ff9838');
const Fsyn = {
  vehicles: [v], first: v, upper: null, tStart: 0, tEnd: 2,
  speedMax: 2000, altMax: 100, qPeak: 20, events: [],
};
const root = doc.createElement('div');
const charts = new Charts(root);
charts.setFlight(Fsyn);
const altChart = charts.charts.find((c) => c.def.key === 'alt_km');
altChart.w = 200; altChart.h = 60;
charts._drawOver(altChart, 0);
const readTxt = altChart.spans[0].el.textContent;
const readModel = altChart.spans[0].el.classList.contains('ch-model');
charts._drawOver(altChart, 1);
const modelTxt = altChart.spans[0].el.textContent;
const modelCls = altChart.spans[0].el.classList.contains('ch-model');

console.log(JSON.stringify({
  legends,
  defs: DEFS.map((d) => ({ key: d.key, src: d.src })),
  readTxt, readModel, modelTxt, modelCls,
}));
"""


def test_chart_subtitle_and_model_mark_and_legend():
    html = (VIEWER / "index.html").read_text(encoding="utf-8")
    assert '<span class="ch-sub">webcast overlay</span>' not in html
    assert '<span class="ch-sub">overlay + derived</span>' in html

    got = _node(NODE_L3_L5, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA))
    assert got["defs"] == [
        {"key": "speed_kmh", "src": "overlay"},
        {"key": "alt_km", "src": "overlay"},
        {"key": "proper_g", "src": "derived"},
        {"key": "q_kpa", "src": "derived"},
    ]
    assert got["readTxt"] == "50.0" and got["readModel"] is False
    assert got["modelTxt"] == "60.0 (model)" and got["modelCls"] is True

    for n in VIEWER_DATA:
        lg = got["legends"][n]
        assert "modelled altitude (not measured)" in lg, (n, lg)
        assert "lg-line dashed" in lg, (n, lg)


# L4: plan_vs_actual does not tag Max Q as "exact" without its window ------------------------------

def test_plan_vs_actual_max_q_is_window_midpoint_with_window():
    run_dir = ROOT / "runs" / "ss14"
    if not (run_dir / "telemetry.json").is_file():
        pytest.skip("no committed ss14 run")
    sec = insights_build.build(run_dir)["plan_vs_actual"]
    mq = [r for r in sec["rows"] if r["event"] == "max_q"]
    assert len(mq) == 1
    r = mq[0]
    assert r["actual_tag"] == plan.TAG_WINDOW == "window midpoint"
    assert r["actual_tag"] != "exact"
    assert r["actual_window"] == [68.0, 69.0]
    assert r["offset_s"] == 11.0
    assert r["offset_window_s"] == [10.0, 11.0]
    assert "window T+68.0..69.0 s" in r["note"]

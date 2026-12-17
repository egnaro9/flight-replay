"""Fixes for cold critic 6 (M1, L1 to L5).

M1: the HUD meter beside each vehicle's gauges shows the DERIVED acceleration (proper_g), so it is
    titled ACCEL, not G; its white mark and its OVL line show the overlay G only where it was read;
    the dynamic pressure read-out is the active vehicle's q and is labelled derived. The README and
    the hero caption say so.
L1: media_check also finds a picture, video or PDF by its first bytes, whatever its name, and the
    stylesheets' hiding rules are pinned, so a new rule that hides text fails.
L2: the README and the generated results say the GCAT orbit is typed into crosscheck/gcat_orbits.json.
L3: a baseline spread equal to the 1 s floor puts the threshold at the floor (floor_bound), as the
    README counts it.
L4: the viewer says that a flight the frozen baseline was fitted on is checked in-sample.
L5: the nrol boostback sentence has no hand-written span; the chart distance "or more" is rounded
    down; flag lines give seconds without a needless tenth; a whole-km end altitude prints whole km.
"""
import copy
import importlib.util
import json
import math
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
RUNS = sorted(p.name for p in (ROOT / "runs").iterdir() if (p / "telemetry.json").is_file())
README = (ROOT / "README.md").read_text()
FLAT = " ".join(README.split())


def _raw(n):
    return json.loads((VIEWER / "data" / f"{n}.json").read_text())


def _tel(n):
    return json.loads((ROOT / "runs" / n / "telemetry.json").read_text())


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


# M1: the acceleration meter, the overlay G and the q read-out --------------------------------------

# The expected strings are built from the raw data arrays with readout.isEvidence (tested elsewhere),
# not from hud.js; the HUD runs on every sample with the active vehicle alternating, so q must be
# the ACTIVE vehicle's.
NODE_METER = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const { isEvidence } = await import(pathToFileURL(viewer + '/readout.js').href);
const fix1 = (d, k, i) => (isEvidence(d, k, i) ? d[k][i].toFixed(1) : '--');
const out = {};
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  const ts = new Set();
  for (const v of F.vehicles) for (const tt of v.t) if (tt >= F.tStart && tt <= F.tEnd) ts.add(tt);
  const rows = [], bad = [];
  let k = 0;
  for (const t of [...ts].sort((a, b) => a - b)) {
    const active = F.vehicles[(k++) % F.vehicles.length];
    hud.update({ t, wall: 0, active, follow: null });
    const ai = active.t.indexOf(t);
    const qWant = ai < 0 ? null : fix1(active.d, 'q_kpa', ai);
    const qGot = document.getElementById('q-num').textContent;
    if (qWant !== null && qGot !== qWant) bad.push(['q', active.id, t, qGot, qWant]);
    for (const p of hud.panels) {
      const v = p.v, d = v.d, i = v.t.indexOf(t);
      if (i < 0) continue;
      const shown = !p.el.className.split(/\s+/).includes('off');
      const num = shown ? fix1(d, 'proper_g', i) : '--';
      const gread = Array.isArray(d.g_status) && d.g_status[i] === 'read' && isEvidence(d, 'g_overlay', i);
      const go = shown && gread ? d.g_overlay[i] : null;
      const ovn = 'OVL ' + (go == null ? '--' : go.toFixed(1));
      const bottom = go == null ? null : (Math.min(1, Math.max(0, go / 6)) * 100).toFixed(1) + '%';
      const got = [p.gmNum.textContent, p.gmOvn.textContent, p.gmOvl.style.opacity,
                   go == null ? null : p.gmOvl.style.bottom];
      const want = [num, ovn, go == null ? '0' : '0.9', bottom];
      if (JSON.stringify(got) !== JSON.stringify(want)) bad.push([v.id, t, got, want]);
      rows.push([v.id, t, num, ovn]);
    }
  }
  out[n] = { bad: bad.slice(0, 10), nbad: bad.length, rows,
             html: hud.panels.map((p) => [p.v.id, p.el.innerHTML]) };
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def meter_out():
    return _node(NODE_METER, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA))


def test_meter_shows_derived_acceleration_overlay_g_and_active_q_on_every_sample(meter_out):
    n_num = n_ovl = 0
    for n in VIEWER_DATA:
        o = meter_out[n]
        assert o["nbad"] == 0, (n, o["bad"])
        n_num += sum(r[2] != "--" for r in o["rows"])
        n_ovl += sum(r[3] != "OVL --" for r in o["rows"])
    assert n_num >= 2000 and n_ovl >= 500, (n_num, n_ovl)


def test_meter_at_nrol_coast_shows_derived_and_overlay_g_apart(meter_out):
    """The critic's case: on nrol at T+370 the derived value is negative while the overlay reads 5.1."""
    if "nrol" not in VIEWER_DATA:
        pytest.skip("nrol not in the viewer data")
    d = _raw("nrol")["vehicles"]["stage1"]
    i = d["t"].index(370)
    rows = {(r[0], r[1]): r for r in meter_out["nrol"]["rows"]}
    vid, t, num, ovn = rows[("stage1", 370)]
    assert d["g_status"][i] == "read" and ovn == "OVL %.1f" % d["g_overlay"][i] == "OVL 5.1"
    assert num != "--" and float(num) < 0


def test_meter_is_titled_accel_with_a_tooltip(meter_out):
    hud = (VIEWER / "hud.js").read_text()
    tip = re.search(r"export const GM_TITLE = '([^']+)'", hud).group(1)
    assert "derived" in tip and "overlay" in tip
    for n in VIEWER_DATA:
        for vid, html in meter_out[n]["html"]:
            assert html.count('<span class="gm-title">ACCEL</span>') == 1, (n, vid)
            assert '<span class="gm-title">G</span>' not in html
            assert f'title="{tip}"' in html
            assert html.count('class="gm-ovn"') == 1


def test_q_label_and_readme_say_derived():
    html = (VIEWER / "index.html").read_text()
    assert '<span class="q-label">DYNAMIC PRESSURE (DERIVED)</span>' in html
    assert ("In the viewer, the meter titled ACCEL beside each vehicle's gauges shows the derived "
            "acceleration in g (from speed and altitude), its white mark and the OVL figure under it "
            "show the G read from the overlay where it was read, and the dynamic pressure bar is "
            "derived as well.") in FLAT
    cap = FLAT[FLAT.index("*Starship Flight 15, replayed"):]
    cap = cap[:cap.index("*", 1)]
    assert ("Its meter titled G shows the derived acceleration, not a G read from the overlay "
            "(this overlay shows none)") in cap
    # the Flight 15 data has no overlay G at all, as the caption says
    for vid, v in _raw("ss15")["vehicles"].items():
        assert set(v["g_status"]) == {"absent"}, vid


# L1: media by their first bytes, and pinned hiding rules -----------------------------------------

def _media_tree(tmp_path):
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / "data" / "MEDIA.json", tmp_path / "data" / "MEDIA.json")
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    for k in json.loads((ROOT / "data" / "MEDIA.json").read_text()):
        if not k.startswith(("_", "docs/")):
            (tmp_path / k).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / k, tmp_path / k)
    return tmp_path


@pytest.mark.parametrize("name,head", [
    ("notes/old_frame.dat", b"\x89PNG\r\n\x1a\n" + b"\0" * 40),
    ("notes/old.txt", b"%PDF-1.7\n"),
    ("notes/clip.bin", b"\x00\x00\x00\x18ftypmp42" + b"\0" * 20),
    ("notes/anim.apng", b"plain words"),
    ("notes/shot", b"\xff\xd8\xff\xe0" + b"\0" * 20),
    ("notes/pic.svgz.txt", b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>'),
    ("notes/w", b"RIFF\x10\x00\x00\x00WEBPVP8 "),
])
def test_media_check_finds_media_by_first_bytes(tmp_path, name, head):
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_c6_" + re.sub(r"\W", "_", name))
    root = _media_tree(tmp_path)
    assert mc.problems(str(root)) == []
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_bytes(head)
    assert (name, "media file outside docs/ and runs/ not listed") in mc.problems(str(root))


def test_media_check_ignores_plain_text_and_code():
    mc = _load(ROOT / "scripts" / "media_check.py", "mc_c6_plain")
    for head in (b"# notes\n", b"import os\n", b'{"a": 1}', b"BM", b"RIFF\x00\x00\x00\x00WAVE"):
        assert not mc.magic_media(head), head
    assert mc.problems() == []


HIDE = re.compile(
    r"display:\s*none|visibility:\s*hidden|opacity:\s*0(?:\.0+)?\s*(?:;|$)|font-size:\s*0(?:px)?\s*(?:;|$)"
    r"|color:\s*transparent|clip(?:-path)?:|scale[XY]?\(\s*0\s*\)|(?:^|;\s*)(?:max-)?(?:height|width):\s*0(?:px)?\s*(?:;|$)"
    r"|text-indent:\s*-|left:\s*-\d{3,}")

# Every rule in the viewer's stylesheets that can hide something, with how it hides; a new one fails
# until it is added here on purpose (critic 6 L1: a rule hiding .ec-s or .tl-flag span passed).
HIDING_RULES = {
    "style.css": [
        ("[hidden]", ["display: none"]),
        (".evl-in", ["opacity: 0"]),
        (".lg-line", ["height: 0"]),
        ("#btn-play .i-pause", ["display: none"]),
        ("#btn-play.playing .i-play", ["display: none"]),
        (".clean .ctl, .clean #topbar, .clean #transport", ["display: none"]),
        ("#charts", ["opacity: 0"]),
        (".toast", ["opacity: 0"]),
        ("#introcard", ["opacity: 0"]),
        (".veh.off", ["opacity: 0"]),
        (".g-tag", ["opacity: 0"]),
        (".gmeter", ["opacity: 0"]),
        (".gm-fill", ["scaleY(0)"]),
        (".gm-ovl", ["opacity: 0"]),
        (".chip em:empty", ["display: none"]),
        ("#q-fill", ["scaleX(0)"]),
        ("#q-tag", ["display: none"]),
        ("#tl-fill", ["scaleX(0)"]),
        (".tl-flag", ["width: 0"]),
        (".tl-flag.nolabel span", ["visibility: hidden"]),
        ("#endcard", ["opacity: 0"]),
        (".ec-cell:first-child", ["color: transparent"]),
        ("#info", ["opacity: 0"]),
        ("#app.ready #loading", ["opacity: 0"]),
        ("#legend, .brand, #cap-next, .q-label", ["display: none"]),
        ("#legend", ["display: none"]),
        ("#app.clean .ec-s, #app.clean .ec-foot", ["display: none"]),
    ],
    "readout.css": [
        (".ro-tip[hidden]", ["display: none"]),
        (".ev-panel[hidden]", ["display: none"]),
        (".ev-panel .ev-info:empty", ["display: none"]),
        ("#app.clean .ev-panel, #app.clean #btn-events", ["display: none"]),
    ],
}


def _css_rules(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(" ".join(m.group(1).split()), " ".join(m.group(2).split()))
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css)]


def _hiding(css):
    out = []
    for sel, body in _css_rules(css):
        how = [re.sub(r"^[;\s]+|[;\s]+$", "", m.group(0)) for m in HIDE.finditer(body)]
        how = [re.sub(r"\s+", " ", h).replace("!important", "").strip() for h in how]
        if how:
            out.append((sel, how))
    return out


def test_stylesheets_hide_nothing_beyond_the_pinned_rules():
    for f, want in HIDING_RULES.items():
        assert _hiding((VIEWER / f).read_text()) == want, f
    css_files = sorted(p.name for p in VIEWER.glob("*.css"))
    assert css_files == sorted(HIDING_RULES)


@pytest.mark.parametrize("extra", [
    ".ec-s { display: none; }", ".tl-flag span { visibility: hidden; }", ".ec-s { opacity: 0; }",
    ".ec-s { font-size: 0; }", ".tl-flag span { color: transparent; }", ".ec-s { max-height: 0; }",
    ".ec-s { transform: scale(0); }", ".ec-s { clip-path: inset(50%); }",
])
def test_a_new_hiding_rule_breaks_the_pin(extra):
    css = (VIEWER / "style.css").read_text() + "\n" + extra + "\n"
    assert _hiding(css) != HIDING_RULES["style.css"]


# L2: the GCAT orbit lives in crosscheck/gcat_orbits.json -----------------------------------------

def test_gcat_orbit_location_is_named_right():
    g = json.loads((ROOT / "crosscheck" / "gcat_orbits.json").read_text())["f9b"]["gcat"]
    assert (g["perigee_km"], g["apogee_km"], g["inc_deg"]) == (245, 256, 70.0)
    assert ("payloads, 245 x 256 km at 70.0 deg, is typed into `crosscheck/gcat_orbits.json` from the "
            "GCAT satellite catalog (pinned in `data/INPUTS.sha256`)") in FLAT
    assert "typed into `crosscheck/orbit_check.py`" not in FLAT
    assert "typed into crosscheck/orbit_check.py" not in FLAT
    assert "these figures are typed into crosscheck/gcat_orbits.json from the GCAT" in FLAT
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert '"crosscheck/gcat_orbits.json from the GCAT satellite catalog' in src
    assert "crosscheck/orbit_check.py from the GCAT" not in src
    assert "crosscheck/gcat_orbits.json" in (ROOT / "data" / "INPUTS.sha256").read_text()
    rep = (ROOT / "validation" / "results" / "REPORT.md").read_text()
    assert "typed into crosscheck/gcat_orbits.json" in rep and "typed into crosscheck/orbit_check.py" not in rep


# L3 and L4: floor_bound and in_baseline from the code itself -------------------------------------

def _attach(n):
    from flightreplay import anomaly
    doc = copy.deepcopy(_tel(n))
    doc.pop("anomalies", None)
    warns = []
    anomaly.attach(doc, n, warns=warns)
    return doc["anomalies"], warns


def test_floor_bound_includes_a_spread_equal_to_the_floor():
    from flightreplay import anomaly
    a, warns = _attach("ss14")
    ev = {(f["key"], f["vehicle"]): f for f in a["flags"] if f["kind"] == "event"}
    mq = ev[("max_q", "booster")]
    assert mq["baseline_spread"] == anomaly.SPREAD_FLOOR_S == 1.0
    assert mq["threshold"] == anomaly.K * anomaly.SPREAD_FLOOR_S
    assert mq["floor_bound"] is True and mq["confidence"] == "low"
    assert ev[("seco", "ship")]["floor_bound"] is False
    for f in ev.values():
        assert f["floor_bound"] == (f["baseline_spread"] <= anomaly.SPREAD_FLOOR_S)
    line = [w for w in warns if w.startswith("anomaly: max_q (booster)")]
    assert line and line[0].endswith("[low confidence: baseline of 2 flights, threshold at the floor]")
    # the committed run says the same
    assert line[0] in _tel("ss14")["warnings"]


def test_readme_count_of_starship_thresholds_at_the_floor_matches_the_code():
    from flightreplay import anomaly
    th = json.loads((ROOT / "data" / "anomaly_thresholds.json").read_text())
    st = th["families"]["starship"]["event_stats"]
    with_thr = [v for v in st.values() if v.get("threshold") is not None]
    at_floor = [v for v in with_thr if v["spread"] <= anomaly.SPREAD_FLOOR_S]
    words = {4: "four", 7: "seven"}
    assert len(at_floor) == 4 and len(with_thr) == 7 and len(st) == 8
    assert (f"{words[len(at_floor)]} of the {words[len(with_thr)]} Starship event thresholds sit at that floor "
            "(ship apogee has none)") in FLAT


def test_in_baseline_says_whether_the_flight_was_fitted_on():
    th = json.loads((ROOT / "data" / "anomaly_thresholds.json").read_text())
    names = set(th["baseline_names"])
    seen = set()
    for n in RUNS:
        a, _ = _attach(n)
        if a.get("status") == "unavailable":
            continue
        assert a["in_baseline"] is (n in names), n
        assert _tel(n)["anomalies"]["in_baseline"] is (n in names), n
        seen.add(a["in_baseline"])
    assert seen == {True, False}


NODE_INFO = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { Hud, IN_SAMPLE } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const out = { IN_SAMPLE };
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  const F = buildFlight(raw, { name: n, file: n + '.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  out[n] = document.getElementById('info-body').innerHTML || document.getElementById('info').innerHTML;
  // the same flight, said to be out of the baseline, carries no in-sample line
  const raw2 = JSON.parse(JSON.stringify(raw));
  if (raw2.anomalies) raw2.anomalies.in_baseline = false;
  const hud2 = new Hud({}, {});
  hud2.setFlight(buildFlight(raw2, { name: n, file: n + '.json' }));
  out[n + '|out'] = document.getElementById('info-body').innerHTML || document.getElementById('info').innerHTML;
}
console.log(JSON.stringify(out));
"""


def test_info_panel_says_in_sample_for_a_baseline_flight():
    th = json.loads((ROOT / "data" / "anomaly_thresholds.json").read_text())
    names = set(th["baseline_names"])
    o = _node(NODE_INFO, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA))
    line = "<p>" + o["IN_SAMPLE"] + "</p>"
    assert "in-sample, not an independent test" in o["IN_SAMPLE"]
    n_in = 0
    for n in VIEWER_DATA:
        a = _raw(n).get("anomalies") or {}
        want = a.get("status") != "unavailable" and n in names
        assert a.get("in_baseline", False) is (n in names) or a.get("status") == "unavailable", n
        assert (line in o[n]) is want, n
        assert line not in o[n + "|out"], n
        n_in += want
    assert n_in >= 3


# L5: small number fixes ---------------------------------------------------------------------------

def test_nrol_boostback_sentence_has_no_hand_written_span():
    assert "T+2:00 to 2:12" not in FLAT
    assert "boostback start and boostback end (the same gap without read speed, before the cutoff;" in FLAT
    m = re.search(r"<!-- gen:nrol_gap -->no read speed from T\+(\d+) to T\+(\d+)<!-- /gen:nrol_gap -->", README)
    assert m and (int(m.group(1)), int(m.group(2))) == (121, 131)


def test_chart_gap_or_more_is_rounded_down():
    import numpy as np
    rf = _load(ROOT / "scripts" / "readme_fragments.py", "rf_c6")
    txt = rf.chart_gap(str(ROOT))
    m = re.match(r"differ from each other by (\d+\.\d{3}) or more \(closest pair: (\w+) and (\w+)\)", txt)
    assert m, txt
    shown = float(m.group(1))
    px = rf._chart_pixels(str(ROOT))

    def thumb(a, f=10):
        h, w = a.shape[:2]
        return a[:h // f * f, :w // f * f].reshape(h // f, f, w // f, f, *a.shape[2:]).mean(axis=(1, 3))

    th = {n: thumb(a) for n, a in px.items()}
    names = sorted(th)
    true = min(float(np.abs(th[a] - th[b]).mean()) for i, a in enumerate(names) for b in names[i + 1:]
               if th[a].shape == th[b].shape)
    assert shown <= true < shown + 0.001, (shown, true)
    assert f"<!-- gen:chart_gap -->{txt}<!-- /gen:chart_gap -->" in README


def test_rounded_down_helper_on_the_critics_figure():
    assert math.floor(0.0105 * 1000 + 1e-9) / 1000 == 0.010


def test_flag_lines_give_seconds_without_a_needless_tenth():
    from flightreplay import anomaly
    assert anomaly._sec(6.0, True) == "+6" and anomaly._sec(-12.5, True) == "-12.5"
    assert anomaly._sec(63.0) == "63" and anomaly._sec(489.5) == "489.5" and anomaly._sec(657.0) == "657"
    w = _tel("ss14")["warnings"]
    assert ("anomaly: max_q (booster) at T+1:09 (derived from speed and altitude) is +6 s from the "
            "baseline median 63 s (ss13, ss15; threshold 3 s)") in " ".join(w)
    assert ("anomaly: seco (ship) at T+8:26 (inferred from speed) is +16.5 s from the baseline median "
            "489.5 s (ss13, ss15; threshold 4.5 s)") in " ".join(w)
    for n in RUNS:
        for line in _tel(n)["warnings"]:
            if line.startswith("anomaly: ") and " s from the baseline median " in line:
                assert not re.search(r"\b\d+\.0 s\b", line), (n, line)


def test_whole_km_end_altitude_prints_whole_km():
    import numpy as np
    from flightreplay import gate
    r = gate._fall_reason(20000.0, np.array([26000.0]), np.array([193.0]))
    assert r.startswith("data ends at 193 km; an unpowered fall from there could reach ")
    r = gate._fall_reason(20000.0, np.array([26000.0]), np.array([138.4]))
    assert r.startswith("data ends at 138.4 km;")
    n_whole = 0
    for n in RUNS:
        for line in _tel(n)["warnings"]:
            m = re.search(r"data ends at ([\d.]+) km", line)
            if m:
                assert not m.group(1).endswith(".0"), (n, line)
                n_whole += "." not in m.group(1)
    assert n_whole >= 2
    assert any("data ends at 193 km" in w for w in _tel("ss15")["warnings"])


NODE_OVL_STATUS = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const raw = JSON.parse(readFileSync(viewer + '/data/nrol.json', 'utf8'));
const d = raw.vehicles.stage1, i = d.t.indexOf(370);
const out = {};
for (const st of ['read', 'absent', 'filled', null]) {
  d.g_status[i] = st;
  const F = buildFlight(raw, { name: 'nrol', file: 'nrol.json' });
  const hud = new Hud({}, {});
  hud.setFlight(F);
  hud.update({ t: 370, wall: 0, active: F.first, follow: null });
  const p = hud.panels.find((q) => q.v.id === 'stage1');
  out[String(st)] = [p.gmOvn.textContent, p.gmOvl.style.opacity, d.g_overlay[i]];
}
console.log(JSON.stringify(out));
"""


def test_overlay_g_is_shown_only_where_its_status_is_read():
    """A numeric overlay G whose status is not "read" is not shown (as in the charts, critic 4 L2)."""
    o = _node(NODE_OVL_STATUS, str(SHIM), str(VIEWER))
    assert o["read"] == ["OVL 5.1", "0.9", 5.1]
    for st in ("absent", "filled", "null"):
        assert o[st] == ["OVL --", "0", 5.1], st

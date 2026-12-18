"""Fixes for cold critic 3 (M1 to M3, L1 to L4).

M1: the HUD (viewer/hud.js), the globe labels (viewer/globe.js) and the flight model (viewer/flight.js)
are run under node on every viewer/data file, with a small DOM stand-in (tests/viewer_shim), and the
text a viewer user is shown is checked against values computed here from the data file itself.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal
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
WITHHELD = {"frozen", "offset", "recovering", "dropped"}
SHORT = {"liftoff": "LIFTOFF", "max_q": "MAX Q", "meco": "MECO", "stage_sep": "STAGING", "ses1": "SES-1",
         "boostback_start": "BB START", "boostback_end": "BB END", "apogee": "APOGEE", "seco": "SECO",
         "peak_speed": "V MAX"}


def _esc(s):
    return html.escape(str(s), quote=True).replace("&#x27;", "&#39;")


def _jsround(x):
    # JS Math.round: floor(x + 0.5), on the exact binary value
    return int((Decimal(x) + Decimal("0.5")).to_integral_value(rounding="ROUND_FLOOR"))


def _thousands(x):
    r = _jsround(x)
    return ("-" if r < 0 else "") + f"{abs(r):,}"


def _fixed1(x):
    # JS toFixed(1): the nearest one-decimal number to the exact binary value, ties to the larger
    return str(Decimal(x).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _inferred(basis):
    return isinstance(basis, str) and basis.startswith("inferred")


def _value_text(e):
    v, k = e.get("value"), e["key"]
    s = ""
    if isinstance(v, (int, float)):
        if k == "max_q":
            s = _fixed1(v) + " kPa"
        elif k in ("meco", "seco", "peak_speed"):
            s = _thousands(v) + " km/h"
        elif k == "apogee":
            s = (_thousands(v) if float(v).is_integer() else _fixed1(v)) + " km"   # critic 3 L2
    return " ".join(x for x in (s, "inferred" if _inferred(e.get("basis")) else "") if x)


def _events(raw):
    """The drawn events as the viewer must show them, computed from the data file."""
    fam = "starship" if (raw.get("meta") or {}).get("family") == "starship" else "falcon"
    t0s = [v["t"][0] for v in raw["vehicles"].values()]
    t1s = [v["t"][-1] for v in raw["vehicles"].values()]
    lo, hi = min(-5, min(t0s)), max(t1s)
    evs = sorted((e for e in raw.get("events", []) if isinstance(e.get("t"), (int, float)) and lo <= e["t"] <= hi),
                 key=lambda e: e["t"])
    out = []
    for e in evs:
        label = str(e.get("label") or e["key"])
        title, short = label.upper(), SHORT.get(e["key"], label.upper()[:10])
        if e["key"] == "stage_sep" and fam == "falcon":
            title, short = "STAGE 2 VIEW", "S2 VIEW"
            if any(o["key"] == "ses1" and o["t"] == e["t"] for o in evs):
                title = "STAGE 2 VIEW, SES-1"
        out.append(dict(e, title=title, short=short, valueText=_value_text(e)))
    return fam, out


def _node(script, *args, timeout=120):
    if NODE is None:
        if os.environ.get("CI"):
            pytest.fail("node not on PATH in CI: the viewer tests must run")
        pytest.skip("node not on PATH")
    r = subprocess.run([NODE, "--input-type=module", "-e", script, *args], capture_output=True, text=True,
                       timeout=timeout, cwd=str(VIEWER))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# One node run: every data file, the real anomaly result and five made-up ones ----------------------

NODE_HUD = r"""
import { register } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [shim, viewer, namesJson, variantsJson] = process.argv.slice(1);
register(pathToFileURL(shim + '/hooks.mjs').href);
const { installDom } = await import(pathToFileURL(shim + '/dom.mjs').href);
const doc = installDom();
const { Hud } = await import(pathToFileURL(viewer + '/hud.js').href);
const { Globe } = await import(pathToFileURL(viewer + '/globe.js').href);
const { buildFlight } = await import(pathToFileURL(viewer + '/flight.js').href);
const names = JSON.parse(namesJson), variants = JSON.parse(variantsJson);
const out = {};
for (const n of names) {
  const text = readFileSync(viewer + '/data/' + n + '.json', 'utf8');
  out[n] = {};
  for (const [vn, an] of Object.entries(Object.assign({ real: '__real__' }, variants))) {
    const raw = JSON.parse(text);
    if (an === null) delete raw.anomalies; else if (an !== '__real__') raw.anomalies = an;
    const F = buildFlight(raw, { name: n, file: n + '.json' });
    const hud = new Hud({}, {});
    hud.setFlight(F);
    const ab = doc.byId['anomaly-badge'];
    const r = { badge: { hidden: ab.hidden, cls: ab.className, text: ab.textContent, title: ab.title },
                info: doc.byId['info-body'].innerHTML };
    if (vn === 'real') {
      r.flags = hud.flags.map((f) => ({ key: f.ev.key, t: f.ev.t, text: f.span.textContent, cls: f.el.className }));
      r.toasts = [];
      for (const ev of F.events) {
        hud.toast(ev, 0);
        const kids = doc.byId['toasts'].children;
        r.toasts.push({ key: ev.key, t: ev.t, html: kids[kids.length - 1].innerHTML });
      }
      const layer = doc.createElement('div');
      const g = new Globe(doc.createElement('div'), layer);
      g.setFlight(F);
      r.labels = layer.children.map((el) => {
        const inner = el.children[0];
        return { b: inner.children[0].textContent, span: inner.children[1] ? inner.children[1].textContent : null };
      });
      hud.showEnd(F, 0);
      r.end = doc.byId['endcard'].innerHTML;
      r.gauges = [];
      for (let t = Math.ceil(F.tStart); t <= Math.floor(F.tEnd); t++) {
        hud.update({ t, wall: 0, active: F.first, follow: null });
        r.gauges.push({ t, p: hud.panels.map((p) => [p.v.id, p.sp.num.textContent, p.al.num.textContent]) });
      }
    }
    out[n][vn] = r;
  }
}
console.log(JSON.stringify(out));
"""

EV_FLAG = {"kind": "event", "key": "max_q", "vehicle": "stage1", "t": 70, "deviation": 9.5,
           "baseline_median": 60.5, "threshold": 6.0, "baseline_names": ["a", "b"], "confidence": "low", "n": 2}
SERIES_FLAG = {"kind": "series", "vehicle": "stage1", "quantity": "speed_kmh", "t0": 40, "t1": 52,
               "max_abs_deviation": 310.0, "at_t": 47, "confidence": "normal", "n": 6}
INC = {"kind": "event", "status": "bound_only", "key": "apogee", "vehicle": "stage2", "t": 300, "n": 6}
VARIANTS = {
    "unavailable": {"status": "unavailable", "reason": "test reason <one>", "flags": [], "incomplete": []},
    "missing": None,
    "two_flags": {"status": "ok", "flags": [EV_FLAG, SERIES_FLAG], "incomplete": [INC]},
    "one_flag": {"status": "ok", "flags": [SERIES_FLAG], "incomplete": []},
    "incomplete_only": {"status": "ok", "flags": [], "incomplete": [INC, INC]},
    "clean": {"status": "ok", "flags": [], "incomplete": []},
}


def _expected_badge(an):
    if not an or an.get("status") == "unavailable":
        return False, "badge anomaly unavailable", "ANOMALY CHECK UNAVAILABLE"
    flags, inc = an.get("flags") or [], an.get("incomplete") or []
    low = sum(1 for f in flags if f.get("confidence") == "low")
    if flags:
        return (False, "badge anomaly",
                "ANOMALY" + (f" x{len(flags)}" if len(flags) > 1 else "") + (f" ({low} LOW CONF)" if low else ""))
    if inc:
        return False, "badge anomaly partial", "NOT FULLY ASSESSED"
    return True, "badge anomaly", ""


@pytest.fixture(scope="module")
def hud_out():
    return _node(NODE_HUD, str(SHIM), str(VIEWER), json.dumps(VIEWER_DATA), json.dumps(VARIANTS), timeout=600)


def _raw(n):
    return json.loads((VIEWER / "data" / f"{n}.json").read_text())


def test_viewer_data_files_are_all_run():
    assert len(VIEWER_DATA) >= 3


@pytest.mark.parametrize("variant", ["real", *VARIANTS])
def test_anomaly_badge_says_what_the_check_found(hud_out, variant):
    for n in VIEWER_DATA:
        an = _raw(n).get("anomalies") if variant == "real" else VARIANTS[variant]
        b = hud_out[n][variant]["badge"]
        assert (b["hidden"], b["cls"], b["text"]) == _expected_badge(an), (n, variant)


def test_every_badge_state_is_covered():
    states = {_expected_badge(v)[2] for v in VARIANTS.values()}
    assert states == {"ANOMALY CHECK UNAVAILABLE", "ANOMALY x2 (1 LOW CONF)", "ANOMALY", "NOT FULLY ASSESSED", ""}


@pytest.mark.parametrize("variant", ["real", *VARIANTS])
def test_info_panel_names_low_confidence_and_an_unavailable_check(hud_out, variant):
    for n in VIEWER_DATA:
        an = _raw(n).get("anomalies") if variant == "real" else VARIANTS[variant]
        h = hud_out[n][variant]["info"]
        if not an or an.get("status") == "unavailable":
            reason = (an or {}).get("reason") or "no anomaly result in this file"
            assert "<p>Anomaly check unavailable: " + _esc(reason) + "</p>" in h, (n, variant)
            continue
        for f in an.get("flags") or []:
            if f.get("confidence") == "low":
                assert " [low confidence: n=" + _esc(f.get("n")) + " baseline flights]" in h, (n, variant)
        assert h.count("[low confidence: n=") == sum(1 for f in an.get("flags") or [] if f.get("confidence") == "low")
        if an.get("incomplete"):
            assert "<p>Not assessed (" + str(len(an["incomplete"])) + "):</p>" in h


def test_timeline_flags_show_the_short_name_and_qualifiers(hud_out):
    for n in VIEWER_DATA:
        _, evs = _events(_raw(n))
        got = hud_out[n]["real"]["flags"]
        assert [(g["key"], g["t"]) for g in got] == [(e["key"], e["t"]) for e in evs], n
        for g, e in zip(got, evs):
            want = " ".join(x for x in (e["short"], "\u2265" if e.get("bound") is not None else "",
                                        "INFERRED" if _inferred(e.get("basis")) else "") if x)
            assert g["text"] == want, (n, e["key"])
            assert ("bound" in g["cls"].split()) == (e.get("bound") is not None)


def test_toasts_show_the_event_title_and_value(hud_out):
    for n in VIEWER_DATA:
        _, evs = _events(_raw(n))
        got = hud_out[n]["real"]["toasts"]
        assert len(got) == len(evs)
        for g, e in zip(got, evs):
            want = "<b>" + _esc(e["title"]) + "</b>" + ("<span>" + _esc(e["valueText"]) + "</span>" if e["valueText"] else "")
            assert g["html"].startswith(want + "<em>"), (n, e["key"], g["html"])


def test_globe_labels_show_the_event_title_and_value(hud_out):
    for n in VIEWER_DATA:
        _, evs = _events(_raw(n))
        want = [{"b": e["title"], "span": e["valueText"] or None} for e in evs if e["key"] != "liftoff"]
        assert hud_out[n]["real"]["labels"] == want, n


END_CELLS = [("max_q", "MAX Q", "kPa", 1, "first"), ("meco", "MECO", "km/h", 0, "first"),
             ("seco", "SECO", "km/h", 0, "first"), ("peak_speed", "PEAK SPEED", "km/h", 0, "max"),
             ("apogee", "PEAK ALTITUDE", "km", 1, "max")]


def test_end_card_shows_the_gated_event_values(hud_out):
    seen = 0
    for n in VIEWER_DATA:
        raw = _raw(n)
        h = hud_out[n]["real"]["end"]
        for key, label, unit, digits, pick in END_CELLS:
            mine = [e for e in raw.get("events", []) if e["key"] == key and isinstance(e.get("value"), (int, float))]
            if not mine:
                if any(w.get("key") == key for w in raw.get("events_withheld") or []):
                    assert '<div class="ec-l">' + label + '</div><div class="ec-v">withheld</div>' in h
                continue
            e = max(mine, key=lambda x: x["value"]) if pick == "max" else min(mine, key=lambda x: x["t"])
            v = e["value"]
            num = _thousands(v) if digits == 0 or (key == "apogee" and float(v).is_integer()) else _fixed1(v)
            want = ("at least " if e.get("bound") == "lower" else "") + num
            cell = '<div class="ec-l">' + label + '</div><div class="ec-v">' + want + "<i>" + unit + "</i></div>"
            assert cell in h, (n, key, h)
            seen += 1
    assert seen >= 9


def _gauge_expect(raw, n, out):
    """Gauge text at each whole second, from the data file: '--' where a status withholds the value."""
    fam, evs = _events(raw)
    vids = list(raw["vehicles"])
    first = next((v for v in vids if v in ("stage1", "booster")), vids[0])
    upper = next((v for v in vids if v in ("stage2", "ship")), None)
    sep = next((e for e in evs if e["key"] == "stage_sep"), None) or next((e for e in evs if e["key"] == "meco"), None)
    show = {first: -1e9}
    if upper:
        d = raw["vehicles"][upper]
        show[upper] = min(max(sep["t"], d["t"][0]), d["t"][-1]) if sep else d["t"][0]
    withheld_seen = 0
    for row in out:
        t = row["t"]
        for vid, sp_txt, al_txt in row["p"]:
            d = raw["vehicles"][vid]
            ts = d["t"]
            assert ts[-1] - ts[0] == len(ts) - 1, "the test assumes 1 s samples"
            if t < ts[0]:
                i = 0 if (ts[0] <= 1 and t >= ts[0] - 120) else -1
            elif t > ts[-1]:
                i = -1
            else:
                i = int(t - ts[0])
            shown = vid == first or t >= show[vid] - 1e-6

            def want(key, sk, fmt):
                if not shown or i < 0:
                    return "--"
                v = d[key][i]
                st = (d.get(sk) or [None] * len(ts))[i]
                if not isinstance(v, (int, float)) or st in WITHHELD:
                    return "--"
                return fmt(v)

            ws = want("speed_kmh", "speed_status", _thousands)
            # critic 4 L3: a whole-km reading shows no decimal
            wa = want("alt_km", "alt_status",
                      lambda a: _thousands(a) if a >= 1000 or (a >= 100 and float(a).is_integer()) else _fixed1(a))
            if shown and i >= 0 and (d.get("speed_status") or [None] * len(ts))[i] in WITHHELD:
                withheld_seen += 1
            assert (sp_txt, al_txt) == (ws, wa), (n, vid, t)
    return withheld_seen


def test_gauges_show_gated_values_only(hud_out):
    withheld = 0
    for n in VIEWER_DATA:
        withheld += _gauge_expect(_raw(n), n, hud_out[n]["real"]["gauges"])
    assert withheld >= 20, "the data should hold frozen speed samples the gauge must blank"


def test_upper_stage_gauge_is_blank_before_staging(hud_out):
    two = 0
    for n in VIEWER_DATA:
        rows = hud_out[n]["real"]["gauges"]
        if len(_raw(n)["vehicles"]) < 2:
            continue
        two += 1
        assert len(rows[0]["p"]) == 2
        assert rows[0]["p"][1][1:] == ["--", "--"]
    assert two >= 2


def test_shim_has_no_page_code():
    for p in SHIM.glob("*.mjs"):
        s = p.read_text()
        assert "fetch(" not in s and "process.exit" not in s


# L2: the event panel calls a derived Max Q derived, not exact ---------------------------------------

NODE_INFO = r"""
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [viewer, namesJson] = process.argv.slice(1);
const { eventInfo } = await import(pathToFileURL(viewer + '/readout.js').href);
const out = {};
for (const n of JSON.parse(namesJson)) {
  const raw = JSON.parse(readFileSync(viewer + '/data/' + n + '.json', 'utf8'));
  out[n] = (raw.events || []).map((e) => [e.key, e.basis || '', e.bound || null, eventInfo(e, null).lines]);
}
console.log(JSON.stringify(out));
"""


def test_derived_max_q_is_not_called_exact():
    out = _node(NODE_INFO, str(VIEWER), json.dumps(VIEWER_DATA))
    n = 0
    for name, evs in out.items():
        for key, basis, bound, lines in evs:
            if bound is not None:
                continue
            if basis.startswith("derived"):
                n += 1
                assert any(x.startswith("gated, derived from overlay speed and altitude (USSA76): ") for x in lines), (name, key)
                assert not any(x.startswith("exact") for x in lines)
            elif key == "apogee":
                assert any(re.fullmatch(r"exact: \d+ km", x) for x in lines), (name, lines)
    assert n >= 3


# M2: the Max Q window is the contiguous run around the peak ---------------------------------------

def test_readme_says_the_max_q_window_is_contiguous():
    flat = " ".join(README.split())
    assert "within 1 percent of its peak" not in flat.replace("contiguous run of samples within 1 percent of its peak", "")
    assert "contiguous run of samples within 1 percent of its peak" in flat
    from flightreplay import physics
    assert "contiguous" in " ".join((physics.events.__doc__ or "").split())


def test_readme_lists_samples_near_the_peak_outside_the_window():
    import readme_fragments as rf
    text = rf.maxq_outside(ROOT)
    for name in ("nrol", "f9b", "ss14"):
        assert name in text
    assert "<!-- gen:maxq_outside -->" + text in README.replace("\n", " ") or text in " ".join(README.split())


# M3: the stage 1 apogee plateau length is measured, not typed --------------------------------------

def test_readme_plateau_figure_is_generated():
    import readme_fragments as rf
    text = rf.apogee_plateau(ROOT)
    assert re.search(r"\d+ to \d+ s", text)
    assert text in " ".join(README.split())
    assert "plateau of 10 to 16 s" not in README


# L1: baseline flights are not all "past" flights ---------------------------------------------------

def test_baseline_is_not_called_past_flights():
    ro = (VIEWER / "readout.js").read_text()
    assert "past flights" not in ro and "past-flight" not in ro
    assert "past flights of the family" not in README


# L3: the README lock is pinned a second time -------------------------------------------------------

LOCK_SHA256 = "afa3052ace2ce47391af703dd4e3df8dc6bda77825fd244a5f42bdf38a8bf5b1"


def test_readme_lock_is_pinned():
    got = hashlib.sha256((ROOT / "data" / "README_NUMBERS.lock").read_bytes()).hexdigest()
    assert got == LOCK_SHA256, "data/README_NUMBERS.lock changed: renew it on purpose and update this pin"


# L4: the catalogue orbit used by the cross-check comes from a pinned data file ----------------------

def test_orbit_check_values_come_from_a_pinned_file():
    src = (ROOT / "crosscheck" / "orbit_check.py").read_text()
    assert "245" not in src and "70.00" not in src
    pinned = (ROOT / "data" / "INPUTS.sha256").read_text()
    assert "crosscheck/gcat_orbits.json" in pinned

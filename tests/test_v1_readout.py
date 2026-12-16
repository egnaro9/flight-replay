import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from flightreplay.insights import build as ib

ROOT = Path(__file__).resolve().parents[1]
THRESH = ROOT / "data" / "anomaly_thresholds.json"
THRESH_SHA = "aaec8948bee1c131d6d52a749c411d2d5796a20f2f9b7e251a2613642cd5a192"


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_constants_pinned():
    assert ib.SCHEMA == "flightreplay-insights/1"
    assert ib.MIN_BASELINE == 2
    assert ib.THIN_BASELINE == 2
    assert ib.ROUND_DIGITS == 3
    assert (ib.TAG_EXACT, ib.TAG_BOUND, ib.TAG_WITHHELD) == ("exact", "lower bound", "withheld")
    assert (ib.STATUS_COMPARED, ib.STATUS_NONE, ib.STATUS_THIN) == ("compared", "no baseline", "thin baseline (n=2)")
    assert [n for n, _ in ib.SECTIONS][0] == "events"


def _current_peers(st, own, key, vehicle):
    """Critic 2 M3: the frozen baseline flights, each at its event's current exact time in
    runs/<name>/telemetry.json; a peer whose event is now a bound, withheld or gone is dropped."""
    if st is None:
        return [], []
    keep, dropped = [], []
    for n, _ in zip(st["names"], st["times"]):
        if n in own:
            continue
        doc = json.loads((ROOT / "runs" / n / "telemetry.json").read_text(encoding="utf-8"))
        hit = [e for e in doc.get("events", []) if e.get("key") == key and e.get("vehicle") == vehicle
               and isinstance(e.get("t"), (int, float)) and not isinstance(e.get("t"), bool)]
        if hit and hit[0].get("bound") is None:
            keep.append(float(hit[0]["t"]))
        else:
            dropped.append(n)
    return keep, dropped


def _expected_tags(doc):
    exp, seen = [], set()
    for e in doc.get("events", []):
        seen.add((e.get("key"), e.get("vehicle")))
        b = e.get("bound")
        exp.append((e.get("key"), e.get("vehicle"), "exact" if b is None else "lower bound" if b == "lower" else "withheld"))
    for w in doc.get("events_withheld", []):
        k = (w.get("key"), w.get("vehicle"))
        if k in seen:
            continue
        seen.add(k)
        exp.append((k[0], k[1], "withheld"))
    return exp


@pytest.mark.parametrize("name", ["ss14", "f9b"])
def test_real_run(name, tmp_path):
    src = ROOT / "runs" / name / "telemetry.json"
    rd = tmp_path / name
    rd.mkdir()
    shutil.copyfile(src, rd / "telemetry.json")
    before = (rd / "telemetry.json").read_bytes()
    assert _sha(THRESH) == THRESH_SHA

    p = ib.write(rd, root=ROOT)
    first = p.read_bytes()
    assert p == rd / "insights.json"
    assert ib.write(rd, root=ROOT).read_bytes() == first
    assert (rd / "telemetry.json").read_bytes() == before
    assert _sha(THRESH) == THRESH_SHA
    first.decode("ascii")

    ins = json.loads(first)
    assert ins == ib.build(rd, root=ROOT)
    doc = json.loads(before)
    assert ins["schema"] == "flightreplay-insights/1"
    assert [(e["key"], e["vehicle"], e["tag"]) for e in ins["events"]] == _expected_tags(doc)

    thr = json.loads(THRESH.read_text(encoding="utf-8"))
    assert ins["family"] in thr["families"]
    stats = thr["families"][ins["family"]]["event_stats"]
    own = {name, ins["name"]}
    n_compared = 0
    for i, e in enumerate(ins["events"]):
        past = e["past"]
        assert not own & set(past["names"])
        if e["tag"] == "exact":
            assert e["reason"] is None
        else:
            assert isinstance(e["reason"], str) and e["reason"]
        if e["tag"] == "withheld":
            assert e["t"] is None and e["value"] is None and past["offset_s"] is None
        st = stats.get("%s|%s" % (e["key"], e["vehicle"]))
        others, dropped = _current_peers(st, own, e["key"], e["vehicle"])
        assert [d["name"] for d in past["dropped"]] == dropped
        assert past["unchecked"] == []
        assert past["n"] == len(others)
        assert past["times"] == pytest.approx(others, abs=1e-3)
        if len(others) < 2:
            assert past["status"] == "no baseline"
            assert past["offset_s"] is None and past["median_t"] is None
            continue
        assert past["status"] == ("thin baseline (n=2)" if len(others) == 2 else "compared")
        med = float(np.median(others))
        assert past["median_t"] == pytest.approx(med, abs=1e-3)
        assert past["threshold"] == pytest.approx(st["threshold"], abs=1e-3)
        if e["t"] is not None:
            t = float(doc["events"][i]["t"])
            assert past["offset_s"] == pytest.approx(t - med, abs=1e-3)
            n_compared += 1
    assert n_compared >= 1


def test_synthetic_fail_closed(tmp_path):
    root = tmp_path / "root"
    (root / "data").mkdir(parents=True)

    def st(names, times):
        return {"median": 0, "n": len(names), "names": names, "spread": 1.0, "threshold": 9.5, "times": times}

    thr = {"families": {"starship": {"event_stats": {
        "a|ship": st(["me", "x", "y", "z"], [100.0, 10.0, 20.0, 60.0]),
        "b|ship": st(["me", "x", "y"], [100.0, 10.0, 20.0]),
        "c|ship": st(["me", "x"], [100.0, 10.0]),
        "e|ship": st(["x", "y", "z"], [1.0, 2.0, 3.0]),
        "bad|ship": st(["x", "y", "z"], [1.0, 2.0]),
    }}, "falcon": {"event_stats": {"a|ship": st(["q", "r", "s"], [1.0, 1.0, 1.0])}}}}
    tp = root / "data" / "anomaly_thresholds.json"
    tp.write_text(json.dumps(thr), encoding="utf-8")
    thr_bytes = tp.read_bytes()

    rd = tmp_path / "me"
    rd.mkdir()
    doc = {"schema": "flightreplay/1", "meta": {"name": "me", "family": "starship"}, "vehicles": {},
           "events": [
               {"key": "a", "label": "A", "t": 23.4567891, "value": 1.23456789, "vehicle": "ship"},
               {"key": "b", "label": "B", "t": 18.5, "value": 5.0, "vehicle": "ship", "bound": "lower"},
               {"key": "c", "label": "C", "t": 50.0, "value": None, "vehicle": "ship"},
               {"key": "d", "label": "D", "t": 51.0, "value": 2.0, "vehicle": "ship", "bound": "upper"},
               {"key": "bad", "label": "Bad", "t": 5.0, "value": None, "vehicle": "ship"},
           ],
           "events_withheld": [
               {"key": "b", "vehicle": "ship", "reason": "window cut short"},
               {"key": "e", "vehicle": "ship", "reason": "overlay frozen"},
               {"key": "f", "vehicle": "ship"},
           ]}
    (rd / "telemetry.json").write_text(json.dumps(doc), encoding="utf-8")
    before = (rd / "telemetry.json").read_bytes()

    ins = ib.build(rd, root=root)
    ev = {e["key"]: e for e in ins["events"]}
    assert [e["key"] for e in ins["events"]] == ["a", "b", "c", "d", "bad", "e", "f"]

    a = ev["a"]
    assert a["tag"] == "exact" and a["reason"] is None
    assert a["t"] == 23.457 and a["value"] == 1.235
    assert a["past"]["names"] == ["x", "y", "z"] and a["past"]["n"] == 3
    assert a["past"]["median_t"] == 20.0 and a["past"]["status"] == "compared"
    assert a["past"]["offset_s"] == 3.457
    assert a["past"]["threshold"] == 9.5

    b = ev["b"]
    assert b["tag"] == "lower bound" and b["reason"] == "window cut short"
    assert b["past"]["status"] == "thin baseline (n=2)" and b["past"]["n"] == 2
    assert b["past"]["median_t"] == 15.0 and b["past"]["offset_s"] == 3.5

    c = ev["c"]
    assert c["past"]["status"] == "no baseline" and c["past"]["n"] == 1
    assert c["past"]["offset_s"] is None and c["past"]["median_t"] is None

    d = ev["d"]
    assert d["tag"] == "withheld" and d["t"] is None and d["value"] is None
    assert "bound" in d["reason"] and d["past"]["status"] == "no baseline"

    assert ev["bad"]["past"]["status"] == "no baseline" and ev["bad"]["past"]["offset_s"] is None

    e = ev["e"]
    assert e["tag"] == "withheld" and e["t"] is None and e["reason"] == "overlay frozen"
    assert e["past"]["status"] == "compared" and e["past"]["median_t"] == 2.0 and e["past"]["offset_s"] is None
    assert ev["f"]["tag"] == "withheld" and ev["f"]["reason"]

    p = ib.write(rd, root=root)
    assert p.read_bytes() == ib.write(rd, root=root).read_bytes()
    assert (rd / "telemetry.json").read_bytes() == before
    assert tp.read_bytes() == thr_bytes

    # missing thresholds file: everything is "no baseline", nothing raises
    ins2 = ib.build(rd, root=tmp_path / "nowhere")
    assert all(x["past"]["status"] == "no baseline" and x["past"]["offset_s"] is None for x in ins2["events"])


NODE_SCRIPT = """
import { sampleAt, readout, eventInfo } from %s;
const veh = {
  t: [0, 1, 2, 3, 4, 5, 6],
  speed_kmh: [10, 20, 30, 40, 50, 60, 70],
  alt_km: [1, 2, 3, 4, 5, 6, 7],
  proper_g: [1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7],
  q_kpa: [5, 6, 7, 8, 9, 10, 11],
  accel_g: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
  speed_status: ['read', 'filled', 'frozen', 'offset', 'recovering', 'dropped', 'model'],
  alt_status: ['read', 'read', 'read', 'read', 'read', 'read', 'read'],
};
const veh2 = {
  d: { t: [0, 1, 2], speed_kmh: [10, null, 30], alt_km: [1, 2, 3], proper_g: [1, 1, 1], q_kpa: [5, 6, 7],
       accel_g: [0, 0, 0], speed_status: ['read', 'read', 'weird'], alt_status: ['read', 'read', 'read'],
       g_status: ['frozen', 'read', 'read'] },
};
const past = { median_t: 15, n: 2, names: ['ss13', 'ss15'], times: [10, 20], threshold: 9, offset_s: 3.5,
               status: 'thin baseline (n=2)', note: '' };
const out = {
  rows: veh.t.map((t) => readout(veh, t)),
  rows2: [0, 1, 2].map((t) => readout(veh2, t)),
  idx: [sampleAt(veh, 0.5), sampleAt(veh, 0.6), sampleAt(veh, 7.0), sampleAt(veh, 7.5), sampleAt(veh, -1.01),
        sampleAt({ t: [] }, 0), sampleAt(veh, NaN)],
  far: readout(veh, 99),
  lower: eventInfo({ key: 'apogee', label: 'Apogee', t: 78.5, value: 120.4, vehicle: 'ship', bound: 'lower' },
                   { key: 'apogee', tag: 'lower bound', t: 78.5, reason: 'window cut short', past }),
  exact: eventInfo({ key: 'meco', label: 'MECO', t: 150, value: 5000, vehicle: 'booster' }, undefined),
  rawLower: eventInfo({ key: 'apogee', label: 'Apogee', t: 78.5, value: 120.4, bound: 'lower' }, undefined),
  withheld: eventInfo({ key: 'seco', label: 'SECO', t: null },
                      { key: 'seco', tag: 'withheld', t: null, reason: 'overlay frozen',
                        past: { status: 'no baseline', n: 0, names: [], median_t: null, offset_s: null } }),
};
console.log(JSON.stringify(out));
"""


def test_node_readout():
    node = shutil.which("node")
    if node is None:
        if __import__("os").environ.get("CI"):  # round 22: in CI the viewer tests must run
            pytest.fail("node not on PATH in CI")
        pytest.skip("node not on PATH")
    url = (ROOT / "viewer" / "readout.js").resolve().as_uri()
    r = subprocess.run([node, "--input-type=module", "-e", NODE_SCRIPT % json.dumps(url)],
                       capture_output=True, text=True, timeout=15, cwd=str(ROOT / "viewer"))
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)

    def f(row, key):
        return next(x for x in row["fields"] if x["key"] == key)

    rows = out["rows"]
    assert [x["key"] for x in rows[0]["fields"]] == ["speed_kmh", "alt_km", "proper_g", "q_kpa", "accel_g", "g_overlay"]
    s0 = f(rows[0], "speed_kmh")
    assert s0["value"] == 10 and s0["status"] == "read" and s0["text"] == "10 km/h"
    assert f(rows[0], "q_kpa")["status"] == "derived" and f(rows[0], "q_kpa")["value"] == 5
    assert f(rows[0], "accel_g")["status"] == "derived"

    s1 = f(rows[1], "speed_kmh")
    assert s1["value"] == 20 and s1["status"] == "filled"
    assert f(rows[1], "q_kpa")["status"] == "derived from filled" and f(rows[1], "q_kpa")["value"] == 6
    # round 22 (R21 M2): proper g is derived from speed and altitude, not tagged with a reading status
    assert f(rows[1], "proper_g")["status"] == "derived from filled"
    assert f(rows[0], "g_overlay")["text"] == "withheld (not on this overlay)"

    for i, st in ((2, "frozen"), (3, "offset"), (4, "recovering"), (5, "dropped")):
        for key in ("speed_kmh", "proper_g", "q_kpa", "accel_g"):
            fld = f(rows[i], key)
            assert fld["value"] is None, (i, key)
            assert fld["text"].startswith("withheld"), (i, key)
            assert st in fld["text"], (i, key)
        assert f(rows[i], "speed_kmh")["text"] == "withheld (%s)" % st
        assert f(rows[i], "alt_km")["value"] == i + 1 and f(rows[i], "alt_km")["status"] == "read"

    assert f(rows[6], "speed_kmh")["value"] == 70 and f(rows[6], "speed_kmh")["status"] == "model"
    assert f(rows[6], "q_kpa")["status"] == "derived from model"

    r2 = out["rows2"]
    assert f(r2[0], "proper_g")["value"] == 1 and f(r2[0], "proper_g")["status"] == "derived"
    assert f(r2[0], "g_overlay")["value"] is None and f(r2[0], "g_overlay")["text"] == "withheld (frozen)"
    assert f(r2[0], "speed_kmh")["value"] == 10
    assert f(r2[1], "speed_kmh")["value"] is None and f(r2[1], "speed_kmh")["text"].startswith("withheld")
    assert f(r2[1], "q_kpa")["value"] is None and f(r2[1], "q_kpa")["text"].startswith("withheld")
    assert f(r2[1], "proper_g")["value"] is None and f(r2[1], "g_overlay")["text"] == "withheld (read, no value)"
    assert f(r2[2], "speed_kmh")["value"] is None and f(r2[2], "q_kpa")["value"] is None

    assert out["idx"] == [0, 1, 6, -1, -1, -1, -1]
    assert out["far"]["index"] == -1
    assert all(x["value"] is None and x["text"].startswith("withheld") for x in out["far"]["fields"])

    lower = out["lower"]
    assert lower["title"] == "Apogee" and lower["lines"][0] == "T+1:19"
    assert any("at least 120.4 km" in x for x in lower["lines"])
    assert any("window cut short" in x for x in lower["lines"])
    assert "+3.5 s vs median of 2 past flights (ss13, ss15), thin baseline" in lower["lines"]
    assert any("at least" in x for x in out["rawLower"]["lines"])
    assert out["exact"]["lines"][0] == "T+2:30"
    assert any(x.startswith("exact") for x in out["exact"]["lines"])
    assert "no past-flight baseline" in out["exact"]["lines"]
    wl = out["withheld"]["lines"]
    assert any(x.startswith("withheld") and "overlay frozen" in x for x in wl)
    assert "no past-flight baseline" in wl
    assert not any("T+" in x for x in wl)

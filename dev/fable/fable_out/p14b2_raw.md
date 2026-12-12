=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
def _event(key, label, t, value, vehicle, method, nd=2):
=======
MAXQ_MARGIN_S = 10   # usable q samples must reach this far before and after the peak window
MAXQ_GAP_S = 2       # longest allowed step between consecutive usable q samples in that span
MAXQ_RULE = (f"also not reported unless usable q samples reach at least {MAXQ_MARGIN_S} s "
             "before the window start and after the window end with no gap longer than "
             f"{MAXQ_GAP_S} s between consecutive usable samples in that span, because the "
             "true peak may then lie in the missing data")


def maxq_coverage(tu, ta, tb):
    """None if the usable q sample times tu cover the peak window ta..tb well enough
    to trust it, else a short reason. Needs a sample at or before ta - MAXQ_MARGIN_S,
    one at or after tb + MAXQ_MARGIN_S, and no step longer than MAXQ_GAP_S between
    consecutive samples from the first of these to the second."""
    tu = np.asarray(tu, float)
    tu = np.unique(tu[np.isfinite(tu)])
    win = f"T+{ta:.0f}..{tb:.0f}"
    if not len(tu):
        return "no usable dynamic pressure samples"
    lo, hi = ta - MAXQ_MARGIN_S, tb + MAXQ_MARGIN_S
    if tu[0] > lo:
        return (f"usable data starts only {ta - tu[0]:.0f} s before the peak window ({win}); "
                f"{MAXQ_MARGIN_S} s are required, the true peak may lie before the data")
    if tu[-1] < hi:
        return (f"usable data ends only {tu[-1] - tb:.0f} s after the peak window ({win}); "
                f"{MAXQ_MARGIN_S} s are required, the true peak may lie after the data")
    s = tu[(tu >= tu[tu <= lo][-1]) & (tu <= tu[tu >= hi][0])]
    step = np.diff(s)
    if len(step) and step.max() > MAXQ_GAP_S:
        k = int(np.argmax(step))
        return (f"gap of {step[k]:.0f} s without usable samples (T+{s[k]:.0f}..{s[k + 1]:.0f}) "
                f"within {MAXQ_MARGIN_S} s of the peak window ({win}); the true peak may lie "
                "in the gap")
    return None


def _maxq_reason(mt, usable, fin_q, i, a, b):
    """None if the Max Q window a..b (peak index i) may be reported, else the reason."""
    if i is None:
        return "no usable dynamic pressure samples in T+0..150 s"
    ta, tb = float(mt[a]), float(mt[b])
    if a <= fin_q[0]:
        return (f"the peak window (T+{ta:.0f}..{tb:.0f}) starts at the first dynamic pressure "
                "sample; the true peak may lie before the data")
    return maxq_coverage(mt[usable], ta, tb)


def _event(key, label, t, value, vehicle, method, nd=2):
>>>>>>> NEW

=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
def events(tracks, family):
=======
def events(tracks, family, notes=None):
>>>>>>> NEW

=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
    actually found are returned, sorted by t."""
=======
    actually found are returned, sorted by t. max_q is omitted when the q samples
    do not cover the peak window (see maxq_coverage); if notes is a list, a
    "Max Q not reported: <reason>" string is appended to it in that case."""
>>>>>>> NEW

=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
    fin_q = np.flatnonzero(np.isfinite(q))
    i, a, b = _peak_window(q, m) if m.any() else (None, None, None)
    # a window that touches the first q sample of the track may be cut off by the
    # start of the data (the true peak may lie before it): no max_q event then
    if i is not None and a > fin_q[0]:
=======
    fin_q = np.flatnonzero(np.isfinite(q))
    i, a, b = _peak_window(q, m) if m.any() else (None, None, None)
    # a window that touches the first q sample, sits within MAXQ_MARGIN_S of either
    # end of the usable data, or has a gap longer than MAXQ_GAP_S nearby may hide
    # the true peak: no max_q event then, and the reason goes to notes
    usable = np.asarray(np.isfinite(q) & _status_ok(d, "speed_status")
                        & _status_ok(d, "alt_status"), bool)
    why = _maxq_reason(mt, usable, fin_q, i, a, b)
    if why is not None and notes is not None:
        notes.append("Max Q not reported: " + why)
    if why is None:
>>>>>>> NEW

=== EDIT: flightreplay/physics.py ===
<<<<<<< OLD
                   "then lie before the data")
=======
                   "then lie before the data; " + MAXQ_RULE)
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
from .physics import (apply_boostback, MECO_FALLBACK_LIMIT_S, STACK_KEEP_S, clean_track, derived, events,
                      fill_altitude_model, find_meco, ground_track)
=======
from .physics import (apply_boostback, MAXQ_GAP_S, MAXQ_MARGIN_S, MECO_FALLBACK_LIMIT_S, STACK_KEEP_S,
                      clean_track, derived, events, fill_altitude_model, find_meco, ground_track)
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
G_STATUS_MIN, G_STATUS_MAX = -2.0, 10.0
=======
G_STATUS_MIN, G_STATUS_MAX = -2.0, 10.0
MIN_EVENT_STRIPS = 30   # fewer in-flight strips on the time base: no events, high severity
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
    "samples whose speed and altitude are read or filled are used.",
=======
    "samples whose speed and altitude are read or filled are used. Max Q is reported only when "
    f"such samples reach at least {MAXQ_MARGIN_S} s before and after that window with no gap "
    f"longer than {MAXQ_GAP_S} s between consecutive samples; otherwise it is omitted with a "
    f"warning. No events at all are reported when fewer than {MIN_EVENT_STRIPS} in-flight "
    "strips are on the time base (high severity).",
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
    ev = events(vehicles, fam)
=======
    # strips placed on the time base at mission time >= 0; too few cannot support any event
    n_inflight = int(r.loc[r["mt"] >= 0, "clock_ok"].astype(bool).sum())
    events_ok = n_inflight >= MIN_EVENT_STRIPS
    ev_notes = []
    ev = events(vehicles, fam, notes=ev_notes) if events_ok else []
    if not events_ok:
        warns.append(f"only {n_inflight} in-flight strips on the time base; no events reported")
        severity = "high"
    elif ev_notes:
        warns += ev_notes
        if severity == "ok":
            severity = "warn"
>>>>>>> NEW

=== EDIT: flightreplay/pipeline.py ===
<<<<<<< OLD
        if bb and bb.get("kind") == "burn":
=======
        if events_ok and bb and bb.get("kind") == "burn":
>>>>>>> NEW

=== EDIT: flightreplay/cli.py ===
<<<<<<< OLD
class _UserError(Exception):
    """Input problem that is reported without a traceback."""
=======
class _UserError(Exception):
    """Input problem that is reported without a traceback."""


RESERVED_MSG = "the run name 'index' is reserved; rerun with another --name"


def _safe_name(name):
    """File stem used by bundle for a run name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(name))


def _reserved(name):
    """True if bundle would write this run to index.json (any letter case)."""
    return _safe_name(name).strip().lower() == "index"


def _effective_name(a):
    """The run name the pipeline will use: --name, or the default from the input path."""
    if a.name:
        return a.name
    if a.cmd == "from-strips":
        return Path(a.strips_dir).name
    return Path(a.video if a.cmd == "extract" else a.glyphs_csv).stem
>>>>>>> NEW

=== EDIT: flightreplay/cli.py ===
<<<<<<< OLD
    return meta, None
=======
    if not isinstance(doc.get("vehicles"), dict):
        return None, "no vehicles object"
    if not isinstance(doc.get("events"), list):
        return None, "no events list"
    return meta, None
>>>>>>> NEW

=== EDIT: flightreplay/cli.py ===
<<<<<<< OLD
        metas.append((src, meta))
=======
        if _reserved(meta["name"]):
            print(f"error: {src}: {RESERVED_MSG}", file=sys.stderr)
            return 2
        metas.append((src, meta))
>>>>>>> NEW

=== EDIT: flightreplay/cli.py ===
<<<<<<< OLD
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
=======
        fname = _safe_name(meta["name"]) + ".json"
>>>>>>> NEW

=== EDIT: flightreplay/cli.py ===
<<<<<<< OLD
    try:
        _check_inputs(a)
=======
    try:
        if _reserved(_effective_name(a)):      # before any work: bundle could not hold this run
            raise _UserError(RESERVED_MSG)
        _check_inputs(a)
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
import argparse, json, os, sys
=======
import argparse, json, os, re, sys
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
def _truth(name, tag):
=======
_CLOCK = re.compile(r"T([+-])(?:(\d+):)?(\d+):(\d\d)")
TIME_CHECK_MAX_OFF = 0.10    # at most this share of strips may differ from the truth clock


def clock_seconds(text):
    """Signed mission seconds from a truth clock like 'T+00:01:23' or 'T-00:00:05'; None if unreadable."""
    m = _CLOCK.fullmatch("".join(str(text).split())) if text is not None else None
    if not m:
        return None
    s = int(m.group(2) or 0) * 3600 + int(m.group(3)) * 60 + int(m.group(4))
    return -s if m.group(1) == "-" else s


def time_check(meta, truth):
    """Independent time check: d = mission_t(meta, video_t) - truth clock seconds over the truth
    strips with a T+ clock. Fails when the median of d is not 0, when more than 10 percent of the
    strips have d != 0, or when no strip has a T+ clock (nothing to check against)."""
    d = []
    for vt, s in truth.items():
        text = "".join(str((s or {}).get("clock") or "").split())
        c = clock_seconds(text)
        if c is None or not text.startswith("T+"):
            continue
        d.append(mission_t(meta, int(vt)) - c)
    if not d:
        return {"n": 0, "median_s": None, "n_off": 0, "max_abs_s": None, "ok": False}
    d = np.asarray(d, float)
    med, n_off = float(np.median(d)), int((d != 0).sum())
    return {"n": int(len(d)), "median_s": med, "n_off": n_off, "max_abs_s": int(np.abs(d).max()),
            "ok": bool(med == 0 and n_off <= TIME_CHECK_MAX_OFF * len(d))}


def _truth(name, tag):
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
    C, R, G, skipped = [], [], [], []
    for name in (launches or LAUNCHES):
        if not _tags(name, sets):
            continue
        rd = os.path.join(runs_dir, name)
        if not os.path.exists(os.path.join(rd, "telemetry.json")):
            skipped.append(name)
            continue
        C += evaluate(name, rd, sets)
=======
    C, R, G, skipped, tc = [], [], [], [], {}
    for name in (launches or LAUNCHES):
        if not _tags(name, sets):
            continue
        rd = os.path.join(runs_dir, name)
        if not os.path.exists(os.path.join(rd, "telemetry.json")):
            skipped.append(name)
            continue
        meta = json.load(open(os.path.join(rd, "telemetry.json")))["meta"]
        for tag in _tags(name, sets):
            tc[f"{name}/{SET_NAME[tag]}"] = time_check(meta, _truth(name, tag))
        C += evaluate(name, rd, sets)
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
            if len(sel[0]) or len(sel[1]):
                by_launch[f"{name}/{lab}"] = _summ(*sel)
=======
            key = f"{name}/{lab}"
            if len(sel[0]) or len(sel[1]) or key in tc:
                by_launch[key] = _summ(*sel)
                if key in tc:
                    by_launch[key]["time_check"] = tc[key]
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
    out = {"runs_dir": os.path.relpath(runs_dir, ROOT), "by_launch": by_launch, "by_set": by_set, "total": _summ(c, r, g),
=======
    total = _summ(c, r, g)
    total["time_check_failed"] = [k for k, v in tc.items() if not v["ok"]]
    total["time_check_ok"] = not total["time_check_failed"]
    out = {"runs_dir": os.path.relpath(runs_dir, ROOT), "by_launch": by_launch, "by_set": by_set, "total": total,
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
    if out["skipped_launches"]:
        print("WARNING: no run for", out["skipped_launches"], file=sys.stderr)
    return out
=======
    if out["skipped_launches"]:
        print("WARNING: no run for", out["skipped_launches"], file=sys.stderr)
    for k in out["total"]["time_check_failed"]:
        v = out["by_launch"][k]["time_check"]
        print(f"TIME CHECK FAILED {k}: mission time minus truth clock has median {v['median_s']} s, "
              f"{v['n_off']} of {v['n']} strips off, max {v['max_abs_s']} s", file=sys.stderr)
    return 0 if out["total"]["time_check_ok"] else 1
>>>>>>> NEW

=== EDIT: validation/accuracy.py ===
<<<<<<< OLD
if __name__ == "__main__":
    main()
=======
if __name__ == "__main__":
    sys.exit(main())
>>>>>>> NEW

=== EDIT: validation/holdout_r1.py ===
<<<<<<< OLD
def main():
=======
def time_check_of(summary):
    """Time check record of one accuracy.score summary (None if there is no summary). ok is False
    when a launch fails the check or when no launch could be checked at all."""
    if not summary:
        return None
    per = {k: v["time_check"] for k, v in summary["by_launch"].items() if "time_check" in v}
    return {"ok": bool(summary["total"]["time_check_ok"] and per),
            "failed": list(summary["total"]["time_check_failed"]), "by_launch": per}


def main():
>>>>>>> NEW

=== EDIT: validation/holdout_r1.py ===
<<<<<<< OLD
    if names:
        out["current"] = accuracy.score(os.path.join(ROOT, "runs"), ["_r1"], names)[0]
=======
    if names:
        out["current"] = accuracy.score(os.path.join(ROOT, "runs"), ["_r1"], names)[0]
    # independent time check (run mission time against the truth clock readings): reported for
    # both, a gate only for the current runs
    out["time_check"] = {k: time_check_of(out[k]) for k in ("frozen", "current")}
    if names and not (out["time_check"]["current"] or {}).get("ok", False):
        fail = True
>>>>>>> NEW

=== EDIT: validation/holdout_r1.py ===
<<<<<<< OLD
    for n, r in out["runs"].items():
=======
    for k in ("frozen", "current"):
        tc = out["time_check"][k]
        if tc is None:
            continue
        gate = " (gate)" if k == "current" else " (reported only)"
        print(f"{k:8s} time check {'ok' if tc['ok'] else 'FAILED'}{gate} failed: {tc['failed']}")
        for key, v in tc["by_launch"].items():
            print(f"   {key}: n {v['n']} median {v['median_s']} s, off {v['n_off']}, max {v['max_abs_s']} s")
    for n, r in out["runs"].items():
>>>>>>> NEW

=== FILE: tests/test_round4_rest.py ===
"""Round 4 tests (rest): Max Q coverage rule, minimum strip count for events,
independent time check of the accuracy scorer, reserved bundle name 'index'.
No footage needed."""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flightreplay import cli, physics, pipeline

ROOT = Path(__file__).resolve().parents[1]
GLYPHS = ROOT / "data" / "glyphs"
F9B = GLYPHS / "f9b.glyphs.csv"
F9B_OFFSET = 759

sys.path.insert(0, str(ROOT / "validation"))
import accuracy  # noqa: E402


# ---------------------------------------------------------------- helpers

def _run(csv, out, site="slc4e", azimuth="155.4", name="f9b"):
    rc = cli.main(["from-glyphs", str(csv), "-o", str(out), "--site", site,
                   "--azimuth", azimuth, "--name", name])
    return rc, Path(out)


def _doc(out):
    return json.loads((Path(out) / "telemetry.json").read_text(encoding="ascii"))


def _clip(path, keep):
    """Write the f9b glyph rows whose video t satisfies keep(t array)."""
    g = pd.read_csv(F9B, dtype=str, keep_default_na=False)
    t = pd.to_numeric(g["t"]).to_numpy(float)
    g = g[keep(t)]
    assert len(g)
    order = np.argsort(pd.to_numeric(g["t"]).to_numpy(float), kind="stable")
    g.iloc[order].to_csv(path, index=False)
    return path


def _keys(doc):
    return [e["key"] for e in doc["events"]]


def _maxq_warnings(doc):
    return [w for w in doc["warnings"] if w.startswith("Max Q not reported: ")]


CLIPS = {
    "gapmaxq": lambda t: ~((t >= 805) & (t <= 840)),
    "clip67": lambda t: t <= 826,
    "clip41": lambda t: t <= 800,
    "onestrip": lambda t: t == 800,
    "fivestrips": lambda t: (t >= 800) & (t <= 804),
    "clip1": lambda t: t <= 760,
    "clip28": lambda t: t <= 787,
}


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    d = tmp_path_factory.mktemp("r4_base")
    rc, out = _run(F9B, d / "runs" / "f9b")
    assert rc == 0
    return out, _doc(out)


# ---------------------------------------------------------------- F-N2 (a) pipeline

@pytest.mark.parametrize("case", ["gapmaxq", "clip67", "clip41"])
def test_max_q_not_reported_at_edge_or_gap(case, tmp_path):
    csv = _clip(tmp_path / f"{case}.glyphs.csv", CLIPS[case])
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 0
    doc = _doc(out)
    assert "max_q" not in _keys(doc)
    assert len(_maxq_warnings(doc)) == 1
    assert doc["meta"]["timebase"]["severity"] in ("warn", "high")
    assert "liftoff" in _keys(doc)          # enough strips: other events still reported


def test_base_run_reports_max_q(base):
    _, doc = base
    mq = [e for e in doc["events"] if e["key"] == "max_q"]
    assert len(mq) == 1
    assert abs(mq[0]["t"] - 71) <= 3
    assert abs(mq[0]["value"] - 35.1) <= 1.5
    assert not _maxq_warnings(doc)
    assert "no gap longer than" in mq[0]["method"]


def test_ng25_reports_max_q(tmp_path):
    rc, out = _run(GLYPHS / "ng25.glyphs.csv", tmp_path / "out", site="slc40", azimuth="44",
                   name="ng25")
    assert rc in (0, 3)
    doc = _doc(out)
    assert "max_q" in _keys(doc)
    assert not _maxq_warnings(doc)


# ---------------------------------------------------------------- F-N2 (b) pipeline

@pytest.mark.parametrize("case", ["onestrip", "fivestrips", "clip1", "clip28"])
def test_tiny_input_reports_no_events(case, tmp_path, capsys):
    csv = _clip(tmp_path / f"{case}.glyphs.csv", CLIPS[case])
    rc, out = _run(csv, tmp_path / "out")
    assert rc == 3
    doc = _doc(out)
    assert doc["events"] == []
    hit = [w for w in doc["warnings"] if "in-flight strips on the time base; no events reported" in w]
    assert len(hit) == 1 and hit[0].startswith("only ")
    assert doc["meta"]["timebase"]["severity"] == "high"
    assert "no events reported" in capsys.readouterr().err


def test_min_event_strips_constant():
    # clip28 (at most 29 in-flight strips) must give no events and clip41 (42) must
    # give events: see the two pipeline tests above. This pins the value itself.
    assert pipeline.MIN_EVENT_STRIPS == 30


# ---------------------------------------------------------------- F-N2 (a) physics behaviour

def _track(t0=0, t1=150, nan_q=()):
    """Synthetic first stage: q peaks at T+70 (35 kPa), 99 percent window T+65..75."""
    mt = np.arange(t0, t1 + 1)
    q = np.maximum(35.0 - 0.01 * (mt - 70.0) ** 2, 0.5)
    q[np.isin(mt, list(nan_q))] = np.nan
    return pd.DataFrame({"mt": mt, "speed_kmh": 100.0 + 20.0 * mt, "alt_km": 0.2 * mt,
                         "speed_status": "read", "alt_status": "read", "q_kpa": q,
                         "accel_g": 0.5, "proper_g": 1.5, "gamma_deg": 45.0,
                         "g_overlay": np.nan})


def _max_q(**kw):
    notes = []
    ev = physics.events({"stage1": _track(**kw)}, "falcon", notes=notes)
    mq = [e for e in ev if e["key"] == "max_q"]
    assert len(mq) + len(notes) == 1        # either the event or exactly one reason
    assert all(n.startswith("Max Q not reported: ") for n in notes)
    return mq[0] if mq else None


def test_max_q_synthetic_full_coverage():
    mq = _max_q()
    assert mq["t"] == 70 and mq["window"] == [65, 75] and mq["value"] == 35.0


def test_max_q_margin_after_window():
    assert _max_q(t1=80) is None            # 5 s after the window: fails if the margin is 1
    assert _max_q(t1=84) is None
    assert _max_q(t1=85) is not None        # exactly 10 s: fails if the margin grows


def test_max_q_margin_before_window():
    assert _max_q(t0=60) is None
    assert _max_q(t0=56) is None
    assert _max_q(t0=55) is not None


def test_max_q_gap_rule():
    assert _max_q(nan_q=[60]) is not None           # step of 2 s is allowed
    assert _max_q(nan_q=[59, 60]) is None           # step of 3 s is not
    assert _max_q(nan_q=[58, 59, 60, 61]) is None   # fails if the gap limit is 40
    assert _max_q(nan_q=[78, 79, 80]) is None       # gap after the window counts too
    assert _max_q(nan_q=range(30, 46)) is not None  # gap outside the margin does not


def test_max_q_events_without_notes_argument():
    ev = physics.events({"stage1": _track(t1=80)}, "falcon")
    assert "max_q" not in [e["key"] for e in ev]


def test_maxq_coverage_function_and_constants():
    assert physics.MAXQ_MARGIN_S == 10 and physics.MAXQ_GAP_S == 2
    assert physics.maxq_coverage(np.arange(0, 151), 65, 75) is None
    assert physics.maxq_coverage(np.arange(55, 86), 65, 75) is None
    assert "starts only" in physics.maxq_coverage(np.arange(56, 151), 65, 75)
    assert "ends only" in physics.maxq_coverage(np.arange(0, 85), 65, 75)
    t = np.arange(0, 151)
    assert physics.maxq_coverage(t[t != 70], 65, 75) is None
    assert "gap of 3 s" in physics.maxq_coverage(t[(t != 70) & (t != 71)], 65, 75)
    assert physics.maxq_coverage([], 65, 75) is not None


# ---------------------------------------------------------------- F-N3 accuracy time check

def _clock(k):
    sign = "+" if k >= 0 else "-"
    k = abs(k)
    return f"T{sign}{k // 3600:02d}:{k % 3600 // 60:02d}:{k % 60:02d}"


def _truth(off=None):
    """Small truth dict {video_t: {"clock": ...}} for f9b; off: {mission_t: delta}."""
    tr = {F9B_OFFSET + k: {"clock": _clock(k + (off or {}).get(k, 0))} for k in range(5, 525, 13)}
    tr[F9B_OFFSET - 9] = {"clock": _clock(-9)}
    tr[F9B_OFFSET - 5] = {"clock": "T-00:00:07"}     # T- strips are never part of the check
    return tr


def _meta(offset):
    return {"clock_offset_s": offset,
            "timebase": {"segments": [{"t0": 0, "t1": 5000, "offset": offset}]}}


def test_clock_seconds():
    assert accuracy.clock_seconds("T+00:01:23") == 83
    assert accuracy.clock_seconds("T-00:00:05") == -5
    assert accuracy.clock_seconds("T+ 01:00:00") == 3600
    assert accuracy.clock_seconds("") is None and accuracy.clock_seconds(None) is None


def test_time_check_function():
    ok = accuracy.time_check(_meta(float(F9B_OFFSET)), _truth())
    assert ok == {"n": 40, "median_s": 0.0, "n_off": 0, "max_abs_s": 0, "ok": True}
    for shift in (1.0, -1.0):
        bad = accuracy.time_check(_meta(F9B_OFFSET + shift), _truth())
        assert not bad["ok"] and abs(bad["median_s"]) == 1.0 and bad["n_off"] == 40
    ks = list(range(5, 525, 13))
    four = accuracy.time_check(_meta(float(F9B_OFFSET)), _truth({k: 1 for k in ks[:4]}))
    assert four["ok"] and four["n_off"] == 4 and four["max_abs_s"] == 1      # 10 percent allowed
    five = accuracy.time_check(_meta(float(F9B_OFFSET)), _truth({k: 1 for k in ks[:5]}))
    assert not five["ok"] and five["median_s"] == 0.0                        # more than 10 percent
    none = accuracy.time_check(_meta(float(F9B_OFFSET)), {700: {"clock": "T-00:00:59"}})
    assert none["n"] == 0 and not none["ok"]


@pytest.fixture()
def scorer(base, tmp_path, monkeypatch):
    """accuracy pointed at a small f9b truth file in tmp_path and the real f9b base run."""
    out, _ = base
    tdir = tmp_path / "truth"
    tdir.mkdir()
    (tdir / "f9b_truth.json").write_text(
        json.dumps({"truth": {str(k): v for k, v in _truth().items()}}), encoding="ascii")
    monkeypatch.setattr(accuracy, "truth_path",
                        lambda name, tag: str(tdir / f"{name}_truth{tag}.json"))
    monkeypatch.setattr(accuracy, "LAUNCHES", {"f9b": "falcon"})
    monkeypatch.setattr(accuracy, "SETS", {"f9b": [""]})
    good = out.parent
    bad = tmp_path / "runs_bad"
    shutil.copytree(out, bad / "f9b")
    p = bad / "f9b" / "telemetry.json"
    doc = json.loads(p.read_text(encoding="ascii"))
    doc["meta"]["clock_offset_s"] += 1
    for s in doc["meta"]["timebase"]["segments"]:
        s["offset"] += 1
    p.write_text(json.dumps(doc), encoding="ascii")
    return good, bad


def test_scorer_time_check_passes_on_correct_run(scorer, tmp_path, capsys):
    good, _ = scorer
    out = accuracy.score(str(good), None, ["f9b"])[0]
    tc = out["by_launch"]["f9b/development"]["time_check"]
    assert tc["ok"] and tc["median_s"] == 0.0 and tc["n"] == 40
    assert out["total"]["time_check_ok"] is True and out["total"]["time_check_failed"] == []
    assert accuracy.main(["--runs", str(good), "--out", str(tmp_path / "res" / "acc.json")]) == 0
    assert "TIME CHECK FAILED" not in capsys.readouterr().err


def test_scorer_time_check_fails_on_shifted_offset(scorer, tmp_path, capsys):
    _, bad = scorer
    out = accuracy.score(str(bad), None, ["f9b"])[0]
    tc = out["by_launch"]["f9b/development"]["time_check"]
    assert not tc["ok"] and tc["median_s"] == -1.0
    assert out["total"]["time_check_ok"] is False
    assert out["total"]["time_check_failed"] == ["f9b/development"]
    res = tmp_path / "res" / "acc.json"
    assert accuracy.main(["--runs", str(bad), "--out", str(res)]) == 1
    assert "TIME CHECK FAILED f9b/development" in capsys.readouterr().err
    assert json.loads(res.read_text())["total"]["time_check_ok"] is False


# ---------------------------------------------------------------- F-N4 bundle and --name

def _fake_run(d, name, full=True):
    d.mkdir(parents=True)
    doc = {"schema": "flightreplay/1", "meta": {"name": name, "title": "T", "family": "falcon"}}
    if full:
        doc.update({"warnings": [], "events": [], "vehicles": {}, "fills": []})
    (d / "telemetry.json").write_text(json.dumps(doc), encoding="ascii")
    return d


@pytest.mark.parametrize("name", ["index", "Index", "INDEX"])
def test_bundle_rejects_reserved_name(name, tmp_path, capsys):
    run = _fake_run(tmp_path / "run", name)
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(run), "-o", str(dest)]) == 2
    err = capsys.readouterr().err
    assert "the run name 'index' is reserved; rerun with another --name" in err
    assert str(run / "telemetry.json") in err
    assert not dest.exists()


def test_bundle_rejects_reserved_name_among_good_runs(tmp_path):
    a = _fake_run(tmp_path / "a", "f9b")
    b = _fake_run(tmp_path / "b", "index")
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(a), str(b), "-o", str(dest)]) == 2
    assert not dest.exists()


def test_bundle_rejects_meta_only(tmp_path, capsys):
    run = _fake_run(tmp_path / "run", "f9b", full=False)
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(run), "-o", str(dest)]) == 2
    assert "not a flightreplay telemetry.json" in capsys.readouterr().err
    assert not dest.exists()


def test_bundle_accepts_full_doc(tmp_path):
    run = _fake_run(tmp_path / "run", "f9b")
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(run), "-o", str(dest)]) == 0
    index = json.loads((dest / "index.json").read_text(encoding="ascii"))
    assert [e["file"] for e in index] == ["f9b.json"]
    assert json.loads((dest / "f9b.json").read_text(encoding="ascii"))["meta"]["name"] == "f9b"


def test_bundle_real_run(base, tmp_path):
    out, _ = base
    dest = tmp_path / "dest"
    assert cli.main(["bundle", str(out), "-o", str(dest)]) == 0
    assert (dest / "f9b.json").is_file() and (dest / "index.json").is_file()


@pytest.mark.parametrize("name", ["index", "INDEX"])
def test_from_glyphs_rejects_name_index(name, tmp_path, capsys):
    out = tmp_path / "out"
    rc = cli.main(["from-glyphs", str(F9B), "-o", str(out), "--site", "slc4e",
                   "--azimuth", "155.4", "--name", name])
    assert rc == 2
    assert "the run name 'index' is reserved" in capsys.readouterr().err
    assert not out.exists()                 # rejected before any work


def test_other_commands_reject_name_index(tmp_path, capsys):
    for cmd, src in (("from-strips", tmp_path / "no_strips"), ("extract", tmp_path / "no.mp4")):
        out = tmp_path / ("out_" + cmd)
        assert cli.main([cmd, str(src), "-o", str(out), "--name", "index"]) == 2
        assert "the run name 'index' is reserved" in capsys.readouterr().err
        assert not out.exists()


def test_default_name_index_is_rejected(tmp_path, capsys):
    csv = tmp_path / "index.csv"
    shutil.copyfile(F9B, csv)
    out = tmp_path / "out"
    assert cli.main(["from-glyphs", str(csv), "-o", str(out)]) == 2
    assert "reserved" in capsys.readouterr().err
    assert not out.exists()

No REPLACE TEST blocks: I could only see the helper excerpt of tests/test_round3_rest.py, so I cannot rewrite existing tests verbatim. Nothing here has been run; the edits and the new test file are written against the attached sources only.

NOTES
1. Existing tests most likely to need a change:
   - Bundle tests whose fake telemetry.json holds only "meta": they now need "vehicles": {} and "events": [].
   - Any test that uses the return value of accuracy.main: it now returns 0 or 1, not the summary dict (accuracy.score still returns the summary).
   - Any test that runs a clip starting after liftoff and asserts an empty warnings list: every omitted Max Q now adds one "Max Q not reported: ..." warning (severity warn, exit code unchanged).
2. physics.events gained an optional notes list argument; the pipeline turns its entries into warnings. The Max Q test is physics.maxq_coverage, a pure function with direct boundary tests.
3. The tests build synthetic tracks for physics.events and assume the unseen helpers _col and _status_ok read plain columns with status "read". If they need more, only the _track helper in the test file needs adjusting.
4. MIN_EVENT_STRIPS counts readings with mt >= 0 and clock_ok true. Below 30 the boostback events are suppressed too. The check sits at the events call, so tracks, CSV and chart are still written. The onestrip, fivestrips and clip1 tests assume those inputs still reach that point (they exit 0 today); if the parallel timebase.py change rejects them earlier with exit 2, those tests need updating.
5. Two fail-closed choices beyond the spec in the time check:
   - A truth set with no T+ clock at all fails (n = 0, ok false).
   - holdout_r1.py fails when the current runs have no time check at all.
6. The "index" check also covers the default name taken from the input path (for example index.mp4 or index.csv), not only --name. It is applied to the sanitised name, case-insensitive.
7. by_launch now has an entry for every scored launch and truth set, even when it produced no value rows, so the time check is always recorded.
8. The scorer tests monkeypatch accuracy.truth_path, LAUNCHES and SETS to use a 42-strip truth file in tmp_path with the real f9b run. They assume the f9b offset is 759 throughout, as stated in the brief.
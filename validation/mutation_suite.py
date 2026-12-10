"""Mutation testing of the Flight Replay validation layer with evalmut (github.com/egnaro9/evalmut).

Director-written (Grok Bot), independent of the code writer. Runner and scoring: evalmut, used
unmodified. This file supplies the cases, a grader adapter and telemetry-specific operators.

Case   = one trusted reading (status 'read' after cleaning) in a real extracted track, for one field.
Grader = the cleaning/validation layer under test. It PASSES when a planted misread is still accepted
         as 'read' and FAILS when it is flagged (dropped or replaced by a fill). evalmut scores a DEFECT
         mutant that passes as MISSED (a hole) and one that fails as CAUGHT.
Operators are mined from misreads actually seen in this project (real_origin). A mutation whose
error is below MATERIAL size is typed DIAGNOSTIC (coverage gap), the rest KILL (blind spot if missed).
Run: python validation/mutation_suite.py gate|current   (needs evalmut + gradecore installed)
"""
from __future__ import annotations
import json, random, sys, os, importlib
import numpy as np, pandas as pd
from gradecore import GradeInput
from gradecore.verdict import Verdict
from evalmut import EvalCase, operator, Polarity, OperatorType, run, with_text
from evalmut.operator import MutationOperator

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)   # round 10 (V1): this checkout's flightreplay, not an installed copy
LAUNCHES = {"f9a": "falcon", "f9b": "falcon", "nrol": "falcon", "old23": "falcon", "ss14": "starship", "ss15": "starship"}
N_ANCHORS = int(os.environ.get("MUT_ANCHORS", "12"))
SEED = 20261204


def material(field, ref, new):
    """Error large enough to matter for the physics: speed 50 km/h or 1 percent, altitude 0.5 km or 1 percent."""
    e = abs(new - ref)
    return e >= (max(50.0, 0.01 * abs(ref)) if field == "speed" else max(0.5, 0.01 * abs(ref)))


def _eq(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) < 1e-9


def _validator_gate():
    sys.path.insert(0, os.path.join(ROOT, "dev", "gate", "frozen_20261204"))
    cp = importlib.import_module("clean_plot")

    def v(track):
        df = pd.DataFrame({"clock": track["t"], "t": track["t"], "speed_kmh": track["speed"], "alt_km": track["alt"],
                           "g_overlay": np.nan, "vehicle": "v"})
        out = cp.clean(df, "starship" if track["family"] == "starship" else "falcon").set_index("clock")
        return {int(k): (out.loc[k, "speed_status"], out.loc[k, "alt_status"]) for k in out.index}
    return v


def _validator_current():
    from flightreplay import physics

    def v(track):
        df = pd.DataFrame({"mt": track["t"], "speed_kmh": track["speed"], "alt_km": track["alt"],
                           "g_overlay": np.nan, "source_slot": "x"})
        out = physics.clean_track(df, track["kind"])
        if "mt" in out.columns:
            out = out.set_index("mt")
        return {int(k): (out.loc[k, "speed_status"], out.loc[k, "alt_status"]) for k in out.index}
    return v


VALIDATORS = {"gate": _validator_gate, "current": _validator_current}


def make_grader(validate):
    def grader(gi: GradeInput) -> Verdict:
        mut = json.loads(gi.text); ref = json.loads(gi.expected)
        st = validate(mut)
        diffs = []
        for k, (t, s, a) in enumerate(zip(mut["t"], mut["speed"], mut["alt"])):
            if not _eq(s, ref["speed"][k]): diffs.append((t, 0))
            if not _eq(a, ref["alt"][k]): diffs.append((t, 1))
        if not diffs:
            return Verdict(passed=True, score=1.0, severity="none", detail="reference accepted", grader_id="flightreplay-validation")
        slipped = [d for d in diffs if st.get(d[0], ("missing", "missing"))[d[1]] == "read"]
        passed = len(slipped) > 0
        return Verdict(passed=passed, score=1.0 if passed else 0.0, severity="high" if passed else "none",
                       detail=f"{len(slipped)}/{len(diffs)} planted readings accepted as read", grader_id="flightreplay-validation")
    return grader


# ---------------- operators: (id, family, defect_shape, real_origin, fn(track, i, key) -> new values {idx: val}) ----
def _fmt(key, x):
    if key == "speed":
        return str(int(round(x)))
    return f"{x:.1f}" if x < 100 else str(int(round(x)))


def _digit(a, b):
    def fn(tr, i, key, case_name):
        s = _fmt(key, tr[key][i]); pos = [k for k, ch in enumerate(s) if ch == a]
        if not pos:
            return None
        k = random.Random(f"{case_name}|{a}{b}").choice(pos)
        return {i: float(s[:k] + b + s[k + 1:])}
    return fn


def _drop_last(tr, i, key, _):
    s = _fmt(key, tr[key][i])
    digits = s.replace(".", "")
    if len(digits) < 2:
        return None
    if "." in s:                     # 45.3 -> 4.5 (last digit lost, dot kept before the final digit)
        return {i: float(digits[:-2] + "." + digits[-2])}
    return {i: float(digits[:-1])}


def _extra(tr, i, key, _):
    s = _fmt(key, tr[key][i])
    return {i: float(s[0] + s)}


def _decimal(tr, i, key, _):
    if key != "alt":
        return None
    s = _fmt(key, tr[key][i])
    return {i: float(s.replace(".", "")) if "." in s else tr[key][i] / 10.0}


def _repeat(tr, i, key, _):
    return None if tr[key][i - 1] is None else {i: tr[key][i - 1]}


def _skip(tr, i, key, _):
    return None if tr[key][i + 1] is None else {i: tr[key][i + 1]}


def _stuck(tr, i, key, _):
    return {i + k: tr[key][i] for k in range(1, 7)}


def _junk(tr, i, key, _):
    vals = [5, 17, 4, 8, 32, 8] if key == "speed" else [0.5, 3.0, 1.2, 5.0, 0.8, 2.0]
    return {i + k: float(v) for k, v in enumerate(vals)}


OPERATOR_SPECS = [
    ("swap_8_6", "glyph_confusion", "one digit 8 read as 6", "gate holdout, Starship Flight 15 T+4:37: altitude 78.0 read as 76.0 and passed cleaning", _digit("8", "6")),
    ("swap_6_8", "glyph_confusion", "one digit 6 read as 8", "same glyph pair as the 78.0/76.0 misread, opposite direction", _digit("6", "8")),
    ("swap_3_8", "glyph_confusion", "one digit 3 read as 8", "3 and 8 share right-hand strokes; neighbouring clusters in the template sheets", _digit("3", "8")),
    ("swap_5_6", "glyph_confusion", "one digit 5 read as 6", "5 and 6 differ by one stroke; neighbouring clusters in the template sheets", _digit("5", "6")),
    ("swap_1_7", "glyph_confusion", "one digit 1 read as 7", "thin 1 and 7 glyphs over bright backgrounds", _digit("1", "7")),
    ("swap_0_8", "glyph_confusion", "one digit 0 read as 8", "0 and 8 differ by the waist stroke; washed-out frames", _digit("0", "8")),
    ("drop_last_digit", "segmentation", "last digit lost", "gate dev run, Starship 720p: 3082 read as 308, 26517 as 2651 (13 wrong numbers)", _drop_last),
    ("extra_digit", "segmentation", "a digit duplicated", "a glyph split in two by thresholding yields an extra digit", _extra),
    ("decimal_shift", "segmentation", "decimal point lost or added (x10 or /10)", "the decimal dot is a 4 px glyph that can be filtered by area", _decimal),
    ("clock_repeat", "timebase", "previous second's value repeated", "1 s rounding of video time to mission time; duplicate clock seconds in the gate eval", _repeat),
    ("clock_skip", "timebase", "next second's value used", "dropped frame in a restream", _skip),
    ("stuck_value", "run", "value stuck for 6 s", "a frozen restream frame repeats the overlay", _stuck),
    ("junk_run", "run", "6 s of small junk numbers", "NROL-136 T+2:01 to 2:11: a cutaway showed 5, 17, 4, 8 and the cleaning accepted them", _junk),
]


def _swap_fields(tr, i, key, _):
    return "swap"


def mutate(case_text, op_fn, case_name, swap=False):
    tr = json.loads(case_text); i, key = tr["anchor"], tr["field"]
    if swap:
        s, a = tr["speed"][i], tr["alt"][i]
        if s is None or a is None or _eq(s, a):
            return None
        tr["speed"][i], tr["alt"][i] = a, s
        return json.dumps(tr)
    ch = op_fn(tr, i, key, case_name)
    if not ch:
        return None
    for j, v in ch.items():
        if j < 0 or j >= len(tr[key]) or tr[key][j] is None or v is None or not np.isfinite(v) or v < 0:
            return None
    if all(_eq(v, tr[key][j]) for j, v in ch.items()):
        return None
    for j, v in ch.items():
        tr[key][j] = float(v)
    return json.dumps(tr)


def is_material(ref_text, mut_text):
    ref = json.loads(ref_text); mut = json.loads(mut_text)
    return any(mut[k][j] is not None and ref[k][j] is not None and not _eq(mut[k][j], ref[k][j]) and material(k, ref[k][j], mut[k][j])
               for k in ("speed", "alt") for j in range(len(ref[k])))


def build_operators():
    ops = []
    specs = OPERATOR_SPECS + [("swapped_fields", "layout", "speed and altitude slots swapped for one second",
                               "end-of-webcast centred layout put altitude into the speed slot (found and fixed at the gate)", None)]
    for oid, fam, shape, origin, fn in specs:
        def apply(case, fn=fn, oid=oid):
            m = mutate(case.good.text, fn, case.name, swap=fn is None)
            return None if m is None else with_text(case.good, m)

        def typer(case, apply=apply):
            m = apply(case)
            return OperatorType.KILL if m is not None and is_material(case.good.text, m.text) else OperatorType.DIAGNOSTIC
        ops.append(MutationOperator(id=oid, family=fam, polarity=Polarity.DEFECT, defect_shape=shape, real_origin=origin,
                                    field="text", _apply=apply, _op_type_for=typer))
    return ops


def build_cases(validate, grader):
    cases, rnd = [], random.Random(SEED)
    for name, fam in LAUNCHES.items():
        d = pd.read_csv(os.path.join(ROOT, "runs", name, "telemetry.csv"))
        for veh, g in d.groupby("vehicle"):
            g = g[g.t >= 0].sort_values("t")
            tr = {"t": [int(x) for x in g.t], "speed": [None if pd.isna(x) else float(x) for x in g.speed_kmh_raw],
                  "alt": [None if pd.isna(x) else float(x) for x in g.alt_km_raw], "family": fam, "kind": veh}
            # anchors: readings the shipped pipeline kept as 'read' (from the saved run), so the
            # gate and current validators are measured on the same cases
            stat = {"speed": list(g.speed_status), "alt": list(g.alt_status)}
            for key in ("speed", "alt"):
                ok = [k for k, t in enumerate(tr["t"]) if t >= 5 and 1 <= k < len(tr["t"]) - 8 and tr[key][k] is not None
                      and tr[key][k] > 0 and stat[key][k] == "read"]
                for i in rnd.sample(ok, min(N_ANCHORS, len(ok))):
                    txt = json.dumps(dict(tr, anchor=i, field=key))
                    cases.append(EvalCase(f"{name}/{veh}/{key}/T+{tr['t'][i]}", grader, GradeInput(text=txt, expected=txt),
                                          content_required=True, tags=(key,)))
    return cases


def main(which):
    validate = VALIDATORS[which]()
    grader = make_grader(validate)
    cases = build_cases(validate, grader)
    rep = run(cases, build_operators())
    out = pd.DataFrame([dict(case=r.case_name, op=r.operator_id, outcome=r.outcome.value, op_type=r.op_type.value,
                             detail=r.detail, error=r.grader_error) for r in rep.results])
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    out.to_csv(os.path.join(ROOT, "validation", "results", f"mutation_{which}.csv"), index=False)
    app = out[out.outcome != "na"]; kill = app[app.op_type == "kill"]; diag = app[app.op_type == "diagnostic"]
    summary = {"validator": which, "cases": len(cases), "baseline_failures": len(rep.baseline_failures),
               "applied": int(len(app)), "errors": int((app.outcome == "error").sum()),
               "material_applied": int(len(kill)), "material_caught": int((kill.outcome == "caught").sum()),
               "material_kill_rate": round(float((kill.outcome == "caught").mean()), 4) if len(kill) else None,
               "immaterial_applied": int(len(diag)), "immaterial_caught": int((diag.outcome == "caught").sum()),
               "evalmut_blind_spots": len(rep.blind_spots), "evalmut_coverage_gaps": len(rep.coverage_gaps),
               "by_operator": {op: {"material": f"{int((g[g.op_type == 'kill'].outcome == 'caught').sum())}/{int((g.op_type == 'kill').sum())}",
                                    "immaterial": f"{int((g[g.op_type == 'diagnostic'].outcome == 'caught').sum())}/{int((g.op_type == 'diagnostic').sum())}"}
                               for op, g in app.groupby("op")}}
    json.dump(summary, open(os.path.join(ROOT, "validation", "results", f"mutation_{which}.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "by_operator"}))
    for op, v in summary["by_operator"].items():
        print(f"  {op:16s} material caught {v['material']:>8s}   immaterial caught {v['immaterial']:>8s}")
    return summary


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "current")

"""Round 23 fixes for the round 22 findings (M1, M2, L1 to L3) and for CI, which regenerated
different last digits on GitHub's runners."""
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "validation"))

RUNS = ("f9a", "f9b", "nrol", "old23", "ng25", "u432", "ss13", "ss14", "ss15")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _va():
    return _load(ROOT / "scripts" / "verify_all.py", "verify_all_r23")


# CI: one numeric code path ----------------------------------------------------------------------

def test_the_numeric_pin_is_in_effect_in_the_test_process():
    import numeric_env
    assert numeric_env.problems() == []


def test_the_ci_workflow_sets_the_same_numeric_pin():
    import numeric_env
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    block = text.split("\nenv:\n", 1)[1].split("\n\n", 1)[0]
    env = dict(re.findall(r'^  ([A-Z_]+): "([^"]*)"$', block, re.M))
    assert env == numeric_env.PINNED


def test_problems_reports_an_unpinned_environment(monkeypatch):
    import numeric_env
    monkeypatch.setenv("NPY_DISABLE_CPU_FEATURES", "AVX512_SPR")
    assert any("NPY_DISABLE_CPU_FEATURES" in p for p in numeric_env.problems())

    class FakeNumpy:
        pass
    probs = numeric_env.problems({"numpy": FakeNumpy()})
    assert any("NPY_DISABLE_CPU_FEATURES" in p for p in probs)


def test_verify_all_sets_the_pin_before_importing_numpy_and_checks_it():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert src.index("numeric_env.apply()") < src.index("import numpy as np")
    assert "numeric_env.problems()" in src
    conf = (ROOT / "tests" / "conftest.py").read_text()
    assert conf.index("numeric_env.apply()") < conf.index("import numpy as np")


def test_csv_frame_rounds_floats_and_drops_negative_zero():
    from flightreplay.pipeline import CSV_DECIMALS, csv_frame
    df = pd.DataFrame({"vehicle": ["a", "a", "a"], "t": [1, 2, 3],
                       "q_kpa": [0.00117021839109582, -1e-17, np.nan],
                       "other": [1.23456789012345, -0.0, 2.0]})
    out = csv_frame(df)
    assert out["q_kpa"].iloc[0] == round(0.00117021839109582, CSV_DECIMALS["q_kpa"])
    assert str(out["q_kpa"].iloc[1]) == "0.0" and np.isnan(out["q_kpa"].iloc[2])
    assert out["other"].iloc[0] == round(1.23456789012345, 9) and str(out["other"].iloc[1]) == "0.0"
    assert list(out["t"]) == [1, 2, 3] and list(df["q_kpa"])[0] == 0.00117021839109582


def test_json_lists_and_insights_have_no_negative_zero():
    from flightreplay.insights.build import _clean
    from flightreplay.pipeline import _num_list
    assert [str(x) for x in _num_list(pd.Series([-0.0001, -0.0, 1.25]), 2)] == ["0.0", "0.0", "1.25"]
    assert str(_clean({"x": -0.0001})["x"]) == "0.0"


@pytest.mark.parametrize("run", RUNS)
def test_committed_outputs_have_no_negative_zero_and_fixed_decimals(run):
    from flightreplay.pipeline import CSV_DECIMALS, CSV_DEFAULT_DECIMALS
    text = (ROOT / "runs" / run / "telemetry.csv").read_text()
    assert not re.search(r"(^|,)-0\.0(,|$)", text, re.M)
    df = pd.read_csv(ROOT / "runs" / run / "telemetry.csv")
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            nd = CSV_DECIMALS.get(c, CSV_DEFAULT_DECIMALS)
            x = df[c].dropna().to_numpy(float)
            assert np.allclose(x, np.round(x, nd), rtol=0, atol=10 ** -(nd + 3)), c
    for name in ("telemetry.json", "insights.json"):
        assert "-0.0," not in (ROOT / "runs" / run / name).read_text().replace(" ", "")


# L1: the chart ignores the machine's matplotlib settings ---------------------------------------

def _tracks(run):
    df = pd.read_csv(ROOT / "runs" / run / "telemetry.csv")
    return {v: g.drop(columns="vehicle").rename(columns={"t": "mt"}).reset_index(drop=True)
            for v, g in df.groupby("vehicle", sort=False)}


def test_a_chart_redrawn_under_other_matplotlib_settings_has_the_committed_pixels(tmp_path):
    import matplotlib
    from flightreplay import charts
    va = _va()
    run = "f9b"
    tel = json.loads((ROOT / "runs" / run / "telemetry.json").read_text())
    out = tmp_path / "chart.png"
    odd = {"font.family": ["serif"], "text.hinting": "no_hinting", "figure.dpi": 72,
           "axes.prop_cycle": matplotlib.cycler(color=["k"]), "lines.linewidth": 4}
    with matplotlib.rc_context(odd):
        charts.proof_chart(_tracks(run), tel["events"], tel["meta"]["title"], out)
    committed = va.png_state(str(ROOT / "runs" / run / "chart.png"))
    assert va.same_chart(committed, va.png_state(str(out)))
    assert np.array_equal(committed[2], va.png_pixels(str(out)))


# L3: inferred events say so on the chart -------------------------------------------------------

def test_event_note_marks_inferred_events():
    from flightreplay.charts import event_note
    from flightreplay.pipeline import BASIS_INFERRED
    assert event_note({"label": "MECO", "t": 150, "basis": BASIS_INFERRED}) == "MECO T+2:30 inferred"
    assert event_note({"label": "Max Q", "t": 71, "basis": "derived from overlay speed"}) == "Max Q T+1:11"
    assert event_note({"label": "Liftoff", "t": 0}) == "Liftoff T+0:00"


def test_every_inferred_event_of_the_committed_runs_is_labelled_inferred_on_its_chart():
    from flightreplay.charts import event_note
    n = 0
    for run in RUNS:
        for e in json.loads((ROOT / "runs" / run / "telemetry.json").read_text())["events"]:
            if str(e.get("basis", "")).startswith("inferred"):
                assert event_note(e).endswith(" inferred")
                n += 1
    assert n >= 6


# M1: charts compared in colour, pixel for pixel ------------------------------------------------

def _swap_keep_grey(a, box):
    """Recolour a box: each pixel's red and blue swapped, so its grey level is unchanged."""
    b = a.copy()
    y0, y1, x0, x1 = box
    b[y0:y1, x0:x1, 0], b[y0:y1, x0:x1, 2] = a[y0:y1, x0:x1, 2], a[y0:y1, x0:x1, 0]
    return b


def _coloured_box(a):
    """A 30 x 30 box of the chart with the most coloured pixels (red far from blue)."""
    sat = np.abs(a[..., 0] - a[..., 2])
    h, w = sat.shape
    best, box = -1, None
    for y in range(0, h - 30, 30):
        for x in range(0, w - 30, 30):
            s = sat[y:y + 30, x:x + 30].sum()
            if s > best:
                best, box = s, (y, y + 30, x, x + 30)
    return box


def test_a_recolouring_that_keeps_every_grey_level_is_a_difference():
    va = _va()
    st = va.png_state(str(ROOT / "runs" / "f9b" / "chart.png"))
    swapped = _swap_keep_grey(st[2], _coloured_box(st[2]))
    assert np.allclose(va.grey(swapped), va.grey(st[2]))          # invisible in grey
    forged = (st[0], st[1], swapped)
    assert not va.same_chart(st, forged)
    assert not va.same_chart(st, forged, tolerant=True)


def test_by_default_one_changed_pixel_is_a_difference_and_with_tolerance_it_is_not():
    va = _va()
    st = va.png_state(str(ROOT / "runs" / "f9b" / "chart.png"))
    b = st[2].copy()
    b[600, 800] = 1.0 - b[600, 800] * 0.5
    near = (st[0], st[1], b)
    assert va.same_chart(st, st) and va.same_chart(st, st, tolerant=True)
    assert not va.same_chart(st, near)
    assert va.same_chart(st, near, tolerant=True)


def test_with_tolerance_another_flights_chart_still_fails():
    va = _va()
    a = va.png_state(str(ROOT / "runs" / "f9b" / "chart.png"))
    b = va.png_state(str(ROOT / "runs" / "old23" / "chart.png"))
    assert not va.same_chart(a, (b[0], a[1], b[2]), tolerant=True)


@pytest.mark.parametrize("run", ["f9b", "nrol", "old23"])
def test_with_tolerance_a_chart_drawing_frozen_samples_still_fails(run, tmp_path, monkeypatch):
    from flightreplay import charts
    va = _va()
    tel = json.loads((ROOT / "runs" / run / "telemetry.json").read_text())
    committed = va.png_state(str(ROOT / "runs" / run / "chart.png"))
    monkeypatch.setattr(charts, "evidence", lambda d, col: d[col].to_numpy(float))
    raw = tmp_path / "raw.png"
    charts.proof_chart(_tracks(run), tel["events"], tel["meta"]["title"], raw)
    monkeypatch.undo()
    drawn = va.png_state(str(raw))
    forged = (drawn[0], committed[1], drawn[2])
    assert not va.same_chart(committed, forged)
    assert not va.same_chart(committed, forged, tolerant=True)


def test_compare_trees_passes_the_tolerance_through():
    va = _va()
    rel = "runs/f9b/chart.png"
    st = va.png_state(str(ROOT / rel))
    b = st[2].copy()
    b[600, 800] = 1.0 - b[600, 800] * 0.5
    states = {rel: (st[0], st[1], b)}
    assert va.compare_trees({rel: "a"}, {rel: "b"}, states)[0] == [rel]
    assert va.compare_trees({rel: "a"}, {rel: "b"}, states, tolerant=True) == ([], [rel])
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    assert "compare_trees(before, after, png_before, a.chart_tolerance)" in src


# M2: the frozen holdout code is pinned ---------------------------------------------------------

FROZEN_PIN = "56dc5b8cec6cbb75c8f72a6b428bce6508d02c4d2b8381b3fb971b07c17a59c0"


def test_the_frozen_hash_list_is_pinned_in_code_and_here():
    import holdout_r1
    assert holdout_r1.SHA256_PIN == FROZEN_PIN
    assert hashlib.sha256((ROOT / "dev" / "freeze_r1" / "SHA256").read_bytes()).hexdigest() == FROZEN_PIN
    assert holdout_r1.check_sha() == (True, [])


def _frozen_copy(tmp_path):
    dst = tmp_path / "freeze_r1"
    shutil.copytree(ROOT / "dev" / "freeze_r1", dst, ignore=shutil.ignore_patterns("__pycache__"))
    return dst


def _rewrite_list(freeze):
    lines = []
    for f in sorted((freeze / "flightreplay").rglob("*.py")):
        lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(freeze).as_posix()}")
    (freeze / "SHA256").write_text("\n".join(lines) + "\n")


def test_check_sha_reports_a_changed_frozen_file(tmp_path):
    import holdout_r1
    fz = _frozen_copy(tmp_path)
    assert holdout_r1.check_sha(str(fz)) == (True, [])
    p = fz / "flightreplay" / "charts.py"
    p.write_text(p.read_text() + "\n# changed\n")
    ok, probs = holdout_r1.check_sha(str(fz))
    assert not ok and probs == ["changed flightreplay/charts.py"]


def test_check_sha_reports_an_unlisted_frozen_file(tmp_path):
    import holdout_r1
    fz = _frozen_copy(tmp_path)
    (fz / "flightreplay" / "extra.py").write_text("X = 1\n")
    ok, probs = holdout_r1.check_sha(str(fz))
    assert not ok and probs == ["not listed in SHA256: flightreplay/extra.py"]


def test_check_sha_reports_an_empty_list(tmp_path):
    import holdout_r1
    fz = _frozen_copy(tmp_path)
    (fz / "SHA256").write_text("# nothing\n")
    pin = hashlib.sha256(b"# nothing\n").hexdigest()
    ok, probs = holdout_r1.check_sha(str(fz), pin=pin)
    assert not ok and "SHA256 lists no files" in probs


def test_a_renewed_hash_list_fails_the_pin(tmp_path):
    import holdout_r1
    fz = _frozen_copy(tmp_path)
    src = (ROOT / "flightreplay" / "charts.py").read_text()
    (fz / "flightreplay" / "charts.py").write_text(src)          # the current code swapped in
    _rewrite_list(fz)                                              # and its hash list renewed
    ok, probs = holdout_r1.check_sha(str(fz))
    assert not ok
    assert probs == ["dev/freeze_r1/SHA256 does not match the hash pinned in validation/holdout_r1.py"]
    assert holdout_r1.check_sha(str(fz), pin=holdout_r1.sha_list_sha256(str(fz))) == (True, [])


def test_the_frozen_holdout_totals_are_pinned():
    d = json.loads((ROOT / "validation" / "results" / "holdout_r1.json").read_text())
    t = d["frozen"]["total"]
    assert d["frozen_sha_ok"] is True and d["sha_problems"] == []
    assert (t["values"], t["read_correct"], t["read_wrong"], t["filled_correct"], t["filled_wrong"],
            t["removed"]) == (704, 687, 4, 6, 0, 7)


def test_the_holdout_prose_fails_when_the_frozen_run_has_no_wrong_values(monkeypatch):
    import readme_fragments as rf
    real_sum = rf._holdout_sum

    def none_wrong(root):
        t, by = real_sum(root)
        return dict(t, read_wrong=0, filled_wrong=0), {k: 0 for k in by}
    monkeypatch.setattr(rf, "_holdout_sum", none_wrong)
    with pytest.raises(rf.ProseMismatch):
        rf.holdout_wrong(ROOT)
    readme = (ROOT / "README.md").read_text()
    new, found, unknown = rf.apply(readme, ROOT)
    assert "holdout_wrong" in found and any(u.startswith("holdout_wrong (") for u in unknown)
    assert new.count("<!-- gen:holdout_wrong -->4 wrong values") == readme.count("<!-- gen:holdout_wrong -->4 wrong values")


# rt08 (round 22 reviewer's planted bug): the typed GCAT orbit ----------------------------------

def test_the_typed_gcat_orbit_is_pinned():
    oc = _load(ROOT / "crosscheck" / "orbit_check.py", "orbit_check_r23")
    g = oc.CASES["f9b"]["gcat"]
    assert (g["perigee_km"], g["apogee_km"], g["inc_deg"]) == (245, 256, 70.0)
    res = json.loads((ROOT / "crosscheck" / "orbit_check.json").read_text())["cases"]["f9b"]
    assert (res["published"]["perigee_km"], res["published"]["apogee_km"]) == (245, 256)


# L2: the pre-cutoff state as read --------------------------------------------------------------

def test_the_pre_cutoff_state_gives_the_read_altitude_and_the_speed_range():
    res = json.loads((ROOT / "crosscheck" / "orbit_check.json").read_text())["cases"]["f9b"]
    tel = pd.read_csv(ROOT / "runs" / "f9b" / "telemetry.csv")
    s2 = tel[(tel.vehicle == "stage2") & (tel.speed_status == "read")]
    last6 = s2.tail(6)
    assert res["pre_cutoff_speed_n"] == 6
    assert res["pre_cutoff_speed_range_kmh"] == [float(last6.speed_kmh.min()), float(last6.speed_kmh.max())]
    assert res["pre_cutoff_alt_read_km"] == sorted(set(last6[last6.alt_status == "read"].alt_km.round(1)))
    readme = (ROOT / "README.md").read_text()
    lo, hi = res["pre_cutoff_speed_range_kmh"]
    assert f"(the 6 read samples run from {lo:.0f} to {hi:.0f} km/h) at {res['pre_cutoff_alt_read_km'][0]:g} km as read" in readme


def test_the_orbit_check_recomputes_its_committed_result():
    oc = _load(ROOT / "crosscheck" / "orbit_check.py", "orbit_check_r23b")
    res = json.loads((ROOT / "crosscheck" / "orbit_check.json").read_text())["cases"]["f9b"]
    assert json.loads(json.dumps(oc.check("f9b", oc.CASES["f9b"]))) == res


def test_verify_all_fails_its_pin_step_on_a_problem():
    src = (ROOT / "scripts" / "verify_all.py").read_text()
    i = src.index('step("one numeric code path')
    assert src[i:i + 200].split("\n")[0].rstrip().endswith("not np_probs,")


# CI: no BLAS or LAPACK in the pipeline (flightreplay/numeric.py instead) --------------------------

BLAS_CALLS = re.compile(r"np\.polyfit\(|np\.linalg\.(?!LinAlgError)|savgol_filter|np\.dot\(|\.dot\(|\s@\s"
                        r"|np\.correlate\(|np\.convolve\(|lstsq|scipy\.linalg|np\.einsum\(|np\.matmul\(")


def _pipeline_sources():
    files = sorted((ROOT / "flightreplay").rglob("*.py")) + sorted((ROOT / "crosscheck").glob("*.py"))
    files += sorted((ROOT / "validation").glob("*.py"))
    return [f for f in files if "__pycache__" not in f.parts]


def test_the_pipeline_makes_no_blas_or_lapack_call():
    found = []
    for f in _pipeline_sources():
        for k, line in enumerate(f.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            if BLAS_CALLS.search(code) and not code.lstrip().startswith(('"', "'")):
                found.append(f"{f.relative_to(ROOT)}:{k}: {line.strip()}")
    assert found == []
    assert len(_pipeline_sources()) > 20


def test_the_blas_scan_catches_each_kind_of_call():
    for s in ("c = np.polyfit(x, y, 2)", "sc = vec @ v", "n = np.linalg.norm(v)", "d = savgol_filter(y, 7, 2)",
              "a = m.dot(v)", "z = np.convolve(a, b)"):
        assert BLAS_CALLS.search(s), s
    assert not BLAS_CALLS.search("raise np.linalg.LinAlgError('x')")


@pytest.mark.parametrize("n,w,p", [(50, 7, 2), (7, 7, 2), (8, 7, 2), (60, 21, 2), (25, 21, 2), (5, 5, 2), (40, 9, 3)])
def test_savgol_rate_matches_scipy(n, w, p):
    from scipy.signal import savgol_filter
    from flightreplay import numeric
    y = np.cumsum(np.random.default_rng(n * w).normal(size=n)) * 7.0
    want = savgol_filter(y, w, p, deriv=1, delta=1.0)
    got = numeric.savgol_rate(y, w, p)
    assert np.max(np.abs(got - want)) < 1e-11 * max(1.0, np.max(np.abs(want)))


def test_savgol_weights_differentiate_polynomials_exactly():
    from flightreplay import numeric
    for w, p in ((7, 2), (21, 2), (9, 3)):
        for pos in range(w):
            wt = np.array(numeric.sg_weights(w, p, pos))
            x = np.arange(w, dtype=float)
            assert abs(wt.sum()) < 1e-12                               # constant
            assert abs(wt @ x - 1.0) < 1e-12                          # line: slope 1
            assert abs(wt @ (x ** 2) - 2 * pos) < 1e-9                # parabola: 2 x
    with pytest.raises(ValueError):
        numeric.sg_weights(5, 5, 0)


@pytest.mark.parametrize("deg", [1, 2, 3])
def test_polyfit_matches_numpy(deg):
    from flightreplay import numeric
    rng = np.random.default_rng(deg)
    for shift in (0.0, 30.0, 400.0):
        x = rng.uniform(-20, 20, 30) + shift
        y = 0.3 * x ** 2 - x + rng.normal(size=30)
        want, got = np.polyfit(x, y, deg), numeric.polyfit(x, y, deg)
        assert np.allclose(got, want, rtol=1e-8, atol=1e-10)
    with pytest.raises(np.linalg.LinAlgError):
        numeric.polyfit([1.0, 1.0, 1.0], [1.0, 2.0, 3.0], 1)
    with pytest.raises(ValueError):
        numeric.polyfit([1.0, 2.0], [1.0, 2.0], 2)


def test_glyph_dot_products_match_blas():
    from flightreplay import glyphs, numeric
    vec, lab = glyphs.load_lib(glyphs.DEFAULT_LIB)
    v = np.asarray(vec[3], np.float32)
    assert np.allclose(numeric.rows_dot(vec, v), np.asarray(vec, float) @ np.asarray(v, float), atol=1e-12)
    assert abs(numeric.vec_norm(v) - float(np.linalg.norm(np.asarray(v, float)))) < 1e-12
    assert glyphs.classify(v, (vec, lab))[0] == lab[3]


def test_polyfit_gives_exact_coefficients_for_exact_data():
    # orbit.alt_step switches at 100 km, so a flat 100 km must fit to 100.0, not 99.99999999999999
    from flightreplay import numeric
    x = np.arange(-4.0, 5.0)
    assert numeric.polyfit(x, np.full(9, 100.0), 1)[1] == 100.0
    assert list(numeric.polyfit(x, 3 * x + 100.0, 1)) == [3.0, 100.0]

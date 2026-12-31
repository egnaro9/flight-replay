"""Reproduce every number in the README from data committed to this repository.

    python scripts/verify_all.py           # run everything, rewrite validation/results/REPORT.md
    python scripts/verify_all.py --check   # same, and fail if README.md disagrees with the report
    python scripts/verify_all.py --quick   # skip the two mutation runs (about 10 minutes each)

Steps (no webcast footage needed; the glyph readings of each webcast are in data/glyphs/):
  0. inputs: data/INPUTS.sha256 and its own hash pinned in scripts/inputs_manifest.py (round 22,
     R21 L6); docs/ media listed in data/MEDIA.json, stale recordings captioned (round 22, R21 M1)
  1. flightreplay from-glyphs for every launch in data/launches.json with glyphs -> runs/<launch>/
  2. demo data for the viewer: flightreplay bundle runs/{ss15,f9b,nrol} -> viewer/data/
  3. validation/accuracy.py        raw reader and cleaned accuracy against truth (data/truth/)
  4. validation/holdout_r1.py      frozen cleaning (dev/freeze_r1) on the true holdout
  5. crosscheck/timeline_check.py  event times against SpaceX timelines and webcast callouts
  6. crosscheck/orbit_check.py     SECO state against public orbital elements
  7. validation/mutation_suite.py  evalmut mutation testing, gate-era and current cleaning
  8. validation/broken_readers.py  broken readers and a control against the cleaning
  9. pytest, readme-test-count and deadgate
 10. README sentences between <!-- gen:NAME --> markers (scripts/readme_fragments.py), and the
     lock on every other README paragraph with a number (scripts/readme_lock.py, data/README_NUMBERS.lock)
 11. --check only: every file in the tree after the run equals the file before it (round 19, R18 N1)
Every step must pass its stated criterion; the script exits 1 otherwise.

--check needs a clean git tree: the regenerated runs/, insights, viewer data, results and
crosscheck files must equal the committed ones byte for byte. chart.png images are the one
exception: a chart whose bytes changed must keep its image size and the sha256 of the plotted data
that it carries in a PNG text chunk (round 20, R19-7), and every pixel, in colour, must equal the
committed image (round 23, R22 M1): the charts are drawn with matplotlib's own defaults (not the
machine's matplotlibrc), the verify extra pins matplotlib and the numeric libraries, and
scripts/numeric_env.py pins one numeric code path, so a redraw has the committed pixels and only the
PNG encoding may differ. --chart-tolerance, for a machine without those libraries, accepts colour
pixels within THUMB_TOL on average and BLOCK_MAX in every 10 x 10 block (rounds 21 and 22). No
chart, changed or not, may be blank. The PNG data hash is a label the file carries, not proof of what
is drawn; the pixel comparison is the check of what is drawn.
--check puts the committed chart bytes back afterwards.
"""
import argparse, fcntl, hashlib, json, os, re, struct, subprocess, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# round 23: one numeric code path on every processor, set before numpy is imported here or in any
# child process (scripts/numeric_env.py)
import numeric_env  # noqa: E402
numeric_env.apply()
import numpy as np  # noqa: E402

import readme_fragments  # noqa: E402  (round 19, R18 N1)
import readme_lock  # noqa: E402  (round 20, R19-1)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
BIN = os.path.dirname(PY)  # console scripts of the same environment (pip install -e ".[test,verify]")
DEMO = ["ss15", "f9b", "nrol"]
BEGIN, END = "<!-- verify_all:begin -->", "<!-- verify_all:end -->"
SET_NOTE = {"development": "reader and cleaning were tuned on it",
            "reader holdout": "drawn after the reader was frozen; in-sample for the cleaning",
            "new launch, reader frozen": "reader frozen; in-sample for the cleaning",
            "true holdout": "new launches and a fresh seed, drawn after the cleaning was frozen. Only the frozen-code score is out of sample",
            "holdout launches, current code (in-sample after the NG-25 fix)": "the same launches scored on the current code, which was changed after seeing them"}  # director edit
# round 20 (R19-5): the basis column of the event table, from telemetry.json events[].basis
sys.path.insert(0, ROOT)
from flightreplay.pipeline import BASIS_INFERRED  # noqa: E402
BASIS_CELL = {BASIS_INFERRED: "inferred from speed",
              "derived from overlay speed and altitude (USSA76)": "derived q",
              "overlay switch to the stage 2 view": "overlay switch",
              "read from the overlay": "read"}
BR_STATUS = ("detected", "not detected", "insufficient")


def sh(cmd, **kw):
    t = time.time()
    # round 10 (V1): every step imports the flightreplay of this checkout, never an installed copy
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([ROOT] + [x for x in os.environ.get("PYTHONPATH", "").split(os.pathsep) if x]))
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env, **kw)
    return p.returncode, p.stdout + p.stderr, time.time() - t


def load(rel, optional=False):
    p = os.path.join(ROOT, rel)
    if optional and not os.path.exists(p):
        return None
    return json.load(open(p))


def fmt_t(t):
    return "-" if t is None else f"T+{int(round(t)) // 60}:{int(round(t)) % 60:02d}"


def last(out):
    return out.strip().splitlines()[-1] if out.strip() else ""


def tree_state(root=None):
    """{path: sha256} of every tracked file and every untracked file git does not ignore, or None.
    Untracked files count (round 25, R24 L8): a regeneration that writes a new file must show."""
    root = root or ROOT
    p = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=root,
                       capture_output=True)
    if p.returncode != 0:
        return None
    out = {}
    for rel in sorted(x for x in p.stdout.decode().split("\0") if x):
        fp = os.path.join(root, rel)
        if os.path.isfile(fp):
            out[rel] = hashlib.sha256(open(fp, "rb").read()).hexdigest()
    return out


def git_dirty():
    p = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT,
                       capture_output=True, text=True)
    return None if p.returncode != 0 else [l for l in p.stdout.splitlines() if l.strip()]


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def png_state(path):
    """(width, height), plotted-data sha256 from the chart's text chunk, and a pixel thumbnail; or None.

    round 20 (R19-7): chart.png bytes differ between matplotlib and font versions, so a chart whose
    bytes changed is compared by the hash of what it plots (flightreplay.charts.DATA_KEY) and its size.
    round 21 (R20 F2): the hash is only a label, so the pixels are compared too: the committed image
    and the redrawn one are reduced to 10 x 10 pixel block means, and their mean absolute difference
    must stay under THUMB_TOL and every block within BLOCK_MAX; neither may be blank. A chart without the hash is compared byte for byte."""
    size = png_size(path)
    if size is None:
        return None
    from flightreplay.charts import png_text
    return (size, png_text(path), png_pixels(path))


# round 21 (R20 F2): set after looking at the committed charts. When this was set, the nine charts
# differed from each other by 0.009 or more and a chart redrawn with the same matplotlib differed by
# 0; blank means under 1 percent of the pixels off the background colour, against about 3 percent for
# a real chart. The README sentence gen:chart_gap gives the current figures.
THUMB_TOL = 0.004
INK_MIN = 0.01
# round 22 (R21 L1): no single 10 x 10 block may differ by more than this. A chart that draws the frozen
# samples differs by 0.08 or more in some block (round 21 red team), while its average stays under
# THUMB_TOL; a redraw with the pinned matplotlib differs by 0.
BLOCK_MAX = 0.03


def png_pixels(path):
    """Colour pixels (red, green, blue, each 0 to 1) of a PNG as an H x W x 3 array, or None if it
    cannot be read. round 23 (R22 M1): colour, not grey, so a recolouring that keeps each pixel's grey
    level (stage 1 and stage 2 swapped in a legend) is a difference."""
    import matplotlib.image as mpimg
    try:
        a = mpimg.imread(path)
    except Exception:
        return None
    a = np.asarray(a, dtype=float)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    return a[..., :3]


def grey(a):
    """Grey levels of a png_pixels array (or of a grey array, unchanged)."""
    return a.mean(axis=2) if a.ndim == 3 else a


def thumb(a, f=10):
    """10 x 10 block means, per colour channel for a colour array."""
    h, w = a.shape[:2]
    b = a[:h // f * f, :w // f * f]
    return b.reshape(h // f, f, w // f, f, *a.shape[2:]).mean(axis=(1, 3))


def ink(a):
    """Fraction of pixels that differ from the most common grey level by more than 0.1."""
    a = grey(a)
    vals, counts = np.unique(np.round(a, 2), return_counts=True)
    return float((np.abs(a - vals[counts.argmax()]) > 0.1).mean())


def png_blank(path_or_pixels):
    """True if the image is unreadable or (almost) empty: a blank, single-colour or near-blank chart."""
    a = png_pixels(path_or_pixels) if isinstance(path_or_pixels, (str, os.PathLike)) else path_or_pixels
    return a is None or a.size == 0 or ink(a) < INK_MIN


def same_chart(pb, pa, tolerant=False):
    """True if two png_state values show the same chart: same size, same data hash, neither blank,
    and the same pixels.

    round 23 (R22 M1, L1): the charts are drawn with matplotlib's own defaults and the pinned
    matplotlib, and every number on the pinned numeric code path, so a redraw has exactly the
    committed pixels on any machine; only the PNG encoding may differ. So by default every pixel must
    be equal, in colour. tolerant=True (verify_all.py --chart-tolerance, for a machine without the
    pinned libraries) allows block means within THUMB_TOL on average and BLOCK_MAX in every block,
    per colour channel."""
    if pb is None or pa is None or pb[1] is None or pb[0] != pa[0] or pb[1] != pa[1]:
        return False
    if png_blank(pb[2]) or png_blank(pa[2]) or pb[2].shape != pa[2].shape:
        return False
    if not tolerant:
        return bool(np.array_equal(pb[2], pa[2]))
    d = np.abs(thumb(pb[2]) - thumb(pa[2]))
    return float(d.mean()) < THUMB_TOL and float(d.max()) <= BLOCK_MAX


def inputs_verdict(im):
    """(ok, detail) for the inputs step: every listed file matches data/INPUTS.sha256 (round 20,
    R19-4) and the manifest itself matches its hash pinned in scripts/inputs_manifest.py (round 22,
    R21 L6, the second pin)."""
    md, mpin = im.diff(), im.pin_problem()
    detail = f"{len(im.current())} files" + ("; " + ", ".join(f"{r} ({w})" for r, w in md[:5]) if md else "")
    return (not md and mpin is None), detail + (f"; {mpin}" if mpin else "")


def media_verdict(mc):
    """(ok, detail) for the media step (round 22, R21 M1): every docs/ file listed with its sha256 in
    data/MEDIA.json, and a recording made before the current outputs captioned as such in the README."""
    mp = mc.problems()
    return (not mp), ("; ".join(f"{r} ({w})" for r, w in mp[:3]) if mp else "")


# Round 24 (R23 M2): the pass conditions of the compound steps, as functions, so each criterion has
# a unit test (tests/test_r24_fixes.py) and is not only exercised by a full run. Each returns a bool.
def accuracy_ok(rc, acc):
    """Accuracy: zero read_wrong and zero filled_wrong in every set, something scored, no launch with
    truth skipped, script exit 0."""
    tot = acc["total"]
    return (rc == 0 and tot["values"] > 0 and tot["read_wrong"] == 0 and tot["filled_wrong"] == 0
            and not acc["skipped_launches"])


def holdout_ok(rc, hold):
    """Frozen holdout: script exit 0, results written, frozen hash (and its pin) ok."""
    return rc == 0 and bool(hold) and bool(hold.get("frozen_sha_ok"))


def timeline_ok(rc, rows):
    return rc == 0 and len(rows) > 0


def orbit_ok(rc, orb):
    """(assessed, ok): Earth-relative apogee within 25 km of published and the inertial hypothesis
    suborbital; not assessed (SECO withheld) passes on exit 0 alone and says so."""
    if not orb.get("assessed", True):
        return False, rc == 0
    e = orb["hypothesis_earth_relative"]
    return True, (rc == 0 and abs(e["apogee_minus_published_km"]) <= 25
                  and orb["hypothesis_inertial"]["perigee_km"] < 0)


def mutation_ok(mc):
    return mc["material_kill_rate"] >= 0.95 and mc["errors"] == 0 and mc["baseline_failures"] == 0


def broken_readers_ok(rc, br, statuses):
    ctl = br.get("control")
    ctl_status = br["members"].get(ctl, {}).get("status")
    others = {m: r.get("status") for m, r in br["members"].items() if m != ctl}
    return rc == 0 and ctl_status == "not detected" and len(others) > 0 and all(s in statuses for s in others.values())


def pytest_passed(out):
    m = re.search(r"(\d+) passed", out)
    return int(m.group(1)) if m else 0


def pytest_skipped(out):
    m = re.search(r"(\d+) skipped", out)
    return int(m.group(1)) if m else 0


def pytest_ok(rc, out, allow_skips=False):
    """pytest: exit 0, at least one test passed, no "failed" anywhere and no "error" after the count.
    Round 28 (critic 5 L2): and no test skipped (the viewer tests skip when node is missing, and the
    data tests when a committed file is gone), unless --allow-skips was given."""
    return (rc == 0 and pytest_passed(out) > 0 and "failed" not in out
            and "error" not in out.lower().split("passed")[-1]
            and (allow_skips or pytest_skipped(out) == 0))


def block_ok(new, readme):
    """--check: the README results block equals the regenerated report."""
    return new == readme


def tool_ok(rc):
    """readme-test-count and deadgate: exit 0."""
    return rc == 0


def run_glyphs_problems(root, todo):
    """Round 24 (R23 L1): runs/<n>/glyphs.csv is the copy of the readings each run was made from.
    from-glyphs does not rewrite it, so nothing else would notice a wrong or edited copy. Every
    runs/<n>/glyphs.csv must equal data/glyphs/<n>.glyphs.csv byte for byte, and every launch run
    here must have one. Returns a list of problems (empty: ok)."""
    probs = []
    runs = os.path.join(root, "runs")
    have = sorted(d for d in os.listdir(runs) if os.path.isfile(os.path.join(runs, d, "glyphs.csv"))) \
        if os.path.isdir(runs) else []
    for n in sorted(set(todo) - set(have)):
        probs.append(f"runs/{n}/glyphs.csv missing")
    for n in have:
        src = os.path.join(root, "data", "glyphs", f"{n}.glyphs.csv")
        if not os.path.isfile(src):
            probs.append(f"runs/{n}/glyphs.csv has no data/glyphs/{n}.glyphs.csv")
        elif open(src, "rb").read() != open(os.path.join(runs, n, "glyphs.csv"), "rb").read():
            probs.append(f"runs/{n}/glyphs.csv differs from data/glyphs/{n}.glyphs.csv")
    return probs


# Round 25 (R24 L2): the files a pipeline run writes into runs/<launch>/ and git keeps (debug.json is
# ignored). Nothing else may sit there: media_check leaves runs/ to this rule, and the tree compare
# only sees files a regeneration changes, so a stale picture or a copied chart here went unchecked.
RUN_FILES = ("chart.png", "glyphs.csv", "insights.json", "readings.csv", "telemetry.csv", "telemetry.json")


def runs_extra_files(paths, launches):
    """Paths under runs/ (from tree_state: tracked and untracked, not ignored) that a pipeline run
    does not write: not runs/<launch>/<one of RUN_FILES> for a launch in data/launches.json."""
    bad = []
    for rel in sorted(paths):
        if not rel.startswith("runs/"):
            continue
        parts = rel.split("/")
        if len(parts) != 3 or parts[1] not in launches or parts[2] not in RUN_FILES:
            bad.append(rel)
    return bad


def restore_charts(root, png_only, png_bytes):
    """Round 20 (R19-7), tested since round 25 (R24 L8): after --check, put the committed bytes back
    for every chart that differs in bytes but shows the same chart, so the tree stays clean."""
    for rel in png_only:
        with open(os.path.join(root, rel), "wb") as f:
            f.write(png_bytes[rel])


def compare_trees(before, after, png_before, tolerant=False):
    """Return (differing paths, png paths that differ in bytes but show the same chart)."""
    diff, png_only = [], []
    for rel in sorted(set(before) | set(after)):
        if before.get(rel) == after.get(rel):
            # round 21 (R20 F2): equal bytes still must not be a blank chart
            if rel.endswith(".png") and rel in after and png_blank(os.path.join(ROOT, rel)):
                diff.append(rel)
            continue
        if rel.endswith(".png") and rel in before and rel in after:
            if same_chart(png_before.get(rel), png_state(os.path.join(ROOT, rel)), tolerant):
                png_only.append(rel)
                continue
        diff.append(rel)
    return diff, png_only


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if README.md differs from the generated block")
    ap.add_argument("--quick", action="store_true", help="skip the mutation runs (use saved results)")
    ap.add_argument("--allow-skips", action="store_true",
                    help="let pytest pass with skipped tests (for a machine without node; the viewer "
                         "tests then do not run)")
    ap.add_argument("--chart-tolerance", action="store_true",
                    help="compare charts within THUMB_TOL and BLOCK_MAX instead of pixel for pixel "
                         "(for a machine without the pinned libraries; a small change can then pass)")
    a = ap.parse_args()
    # round 13 (R13-7): verify runs rewrite runs/, results and README on one tree, so two at once
    # corrupt each other (the unresolved 21/23 --check of round 12 had another run overlapping it).
    # An exclusive lock in the git directory (outside the hashed tree) makes a second run refuse.
    gd = os.path.join(ROOT, ".git")
    lock_path = os.environ.get("FLIGHTREPLAY_VERIFY_LOCK") or os.path.join(
        gd if os.path.isdir(gd) else os.path.join(ROOT, "tmp"), "verify_all.lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("verify_all: another verify_all run holds %s; refusing to run concurrently" % lock_path)
        sys.exit(2)
    fails, log = [], []

    def step(name, ok, detail=""):
        log.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            fails.append(name)

    # round 19 (R18 N1): --check compares every regenerated file with the committed one, so the
    # tree must be clean and the state before the run is the commit.
    before = tree_state()
    png_before = {r: png_state(os.path.join(ROOT, r)) for r in (before or {}) if r.endswith(".png")}
    # round 20 (R19-7): --check puts the committed chart bytes back afterwards, so the tree stays clean
    png_bytes = ({r: open(os.path.join(ROOT, r), "rb").read() for r in png_before}
                 if a.check else {})
    if a.check:
        dirty = git_dirty()
        step("check runs on a clean git tree", before is not None and dirty == [],
             "not a git checkout" if before is None or dirty is None
             else "" if not dirty else f"{len(dirty)} uncommitted change(s), first: {dirty[0].strip()}")

    cfg = {n: c for n, c in load("data/launches.json").items() if not n.startswith("_") and isinstance(c, dict)}
    names = {n: c.get("name") or re.sub(r"\s*\([^()]*\)\s*$", "", c["title"]) for n, c in cfg.items()}
    todo = [n for n in cfg if os.path.exists(os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"))]
    # round 20 (R19-4): every input and outside reference file must match data/INPUTS.sha256
    import inputs_manifest
    import media_check
    # round 23: every number below is computed on the pinned numeric code path
    np_probs = numeric_env.problems()
    step("one numeric code path (numpy x86-64-v2 baseline, one BLAS thread)", not np_probs,
         "; ".join(np_probs))
    step("inputs and outside reference data match data/INPUTS.sha256 and its pinned hash",
         *inputs_verdict(inputs_manifest))
    step("docs/ media listed in data/MEDIA.json, stale recordings captioned", *media_verdict(media_check))
    # fails if data/glyphs is empty or misnamed (otherwise every later step would run on stale runs/)
    step("launches with glyph readings found", len(todo) > 0, f"{len(todo)} of {len(cfg)}")
    for n in todo:
        c = cfg[n]
        rc, out, dt = sh([PY, "-m", "flightreplay.cli", "from-glyphs", f"data/glyphs/{n}.glyphs.csv", "-o", f"runs/{n}",
                          "--name", n, "--title", c["title"], "--site", c["site"], "--azimuth", str(c["azimuth"])])
        # fails on any nonzero exit; exit 3 (data-quality warnings) is a FAIL for these curated launches
        step(f"pipeline {n}", rc == 0, f"({dt:.0f} s)" + (f" data-quality warnings: {last(out)}" if rc == 3 else f" exit {rc}" if rc else ""))
    gp = run_glyphs_problems(ROOT, todo)
    step("runs/*/glyphs.csv equal data/glyphs (the readings each run was made from)", not gp,
         "; ".join(gp[:3]) if gp else f"{len(todo)} files")
    cur = tree_state()
    xr = runs_extra_files(cur or {}, set(todo)) if cur is not None else ["git file list not available"]
    step("runs/ holds only what the pipeline writes (" + ", ".join(RUN_FILES) + ")", not xr,
         f"{len(xr)} other file(s): {', '.join(xr[:5])}" if xr else f"{len(todo)} runs")
    # v1: read-only insights sidecars (runs/<n>/insights.json), after every run so trends see the corpus
    rc, out, _ = sh([PY, "-m", "flightreplay.cli", "insights", *[f"runs/{n}" for n in todo]])
    step("insights sidecars (derived checks, telemetry unchanged)", rc == 0, "" if rc == 0 else last(out))
    rc, out, _ = sh([PY, "-m", "flightreplay.cli", "bundle", *[f"runs/{n}" for n in DEMO], "-o", "viewer/data"])
    step("viewer demo data", rc == 0)
    # round 20 (R19-6): the leave-one-out of the anomaly rule is regenerated from the runs, so the
    # tree comparison of --check covers validation/results/anomaly_loo.json
    rc, out, _ = sh([PY, "scripts/anomaly_loo.py"])
    step("anomaly leave-one-out (scripts/anomaly_loo.py)", rc == 0, last(out))

    rc, out, _ = sh([PY, "validation/accuracy.py"])
    acc = load("validation/results/accuracy.json")
    tot = acc["total"]
    # fails if any final read or filled value disagrees with truth in any set, if a launch with truth has no
    # run, or if nothing was scored. raw_wrong is reported only and is not a criterion.
    step("accuracy: zero read_wrong and zero filled_wrong after cleaning, all sets; independent clock time check ok",
         accuracy_ok(rc, acc),
         f"read wrong {tot['read_wrong']}, filled wrong {tot['filled_wrong']} of {tot['values']} values; removed {tot['removed']}; "
         f"raw wrong {tot['raw_wrong']} of {tot['raw_slots']} slots (reported, not a criterion)")

    rc, out, dt = sh([PY, "validation/holdout_r1.py"])
    hold = load("validation/results/holdout_r1.json", optional=True) if rc == 0 else None
    hd = ""
    if hold and hold.get("frozen"):
        f, c = hold["frozen"]["total"], (hold.get("current") or {}).get("total")
        hd = (f"frozen: {f['values']} values, read wrong {f['read_wrong']}, filled wrong {f['filled_wrong']}, removed {f['removed']}"
              + (f"; current: read wrong {c['read_wrong']}, filled wrong {c['filled_wrong']}, removed {c['removed']}" if c else ""))
    # fails (script exit nonzero) if a frozen file differs from dev/freeze_r1/SHA256, a frozen run fails, or
    # no launch has a "_r1" truth set. The holdout numbers themselves are reported, not gated.
    step("holdout_r1: frozen hash ok, frozen runs scored, current-code clock time check ok", holdout_ok(rc, hold), hd or last(out))

    rc, out, _ = sh([PY, "crosscheck/timeline_check.py"])
    tl = load("crosscheck/timeline_check.json")["rows"]
    # fails if the script crashes or produces no comparison rows
    step("timeline check ran", timeline_ok(rc, tl), f"{len(tl)} rows")

    rc, out, _ = sh([PY, "crosscheck/orbit_check.py"])
    orb = load("crosscheck/orbit_check.json")["cases"]["f9b"]
    e = orb["hypothesis_earth_relative"]
    # fails if the Earth-relative apogee is more than 25 km off or the inertial hypothesis is not suborbital.
    # Round 12 (R12-3): with SECO withheld the check is not assessed: no pass or fail, fail closed
    # (no claim is made), and not a gate failure; the step says so.
    assessed, orb_ok = orbit_ok(rc, orb)
    if assessed:
        step("orbit check: Earth-relative apogee within 25 km of published, inertial suborbital",
             orb_ok,
             f"apogee {e['apogee_km']} vs {orb['published']['apogee_km']} km")
    else:
        step("orbit check: not assessed (SECO withheld; no orbit claim is made, not a gate failure)", orb_ok,
             orb.get("status", ""))

    if not a.quick:
        for which in ("gate", "current"):
            rc, out, dt = sh([PY, "-W", "ignore", "validation/mutation_suite.py", which])
            step(f"mutation suite ({which})", rc == 0, f"({dt:.0f} s)")
    mg, mc = load("validation/results/mutation_gate.json"), load("validation/results/mutation_current.json")
    # fails below a 95 percent material kill rate or on any grader error or baseline failure
    step("mutation: current cleaning kills at least 95 percent of material mutants, no grader errors",
         mutation_ok(mc),
         f"{mc['material_caught']}/{mc['material_applied']}")

    rc, out, dt = sh([PY, "validation/broken_readers.py"])
    br = load("validation/results/broken_readers.json")
    ctl = br.get("control")
    ctl_status = br["members"].get(ctl, {}).get("status")
    others = {m: r.get("status") for m, r in br["members"].items() if m != ctl}
    missed = [m for m, s in others.items() if s == "not detected"]
    # fails if the control comes out anything other than "not detected" (the rule would then be unable to fail),
    # if a member has no valid status, or if the script crashes. Members not detected are reported, not gated.
    step("broken readers: control not detected, every other member has a status",
         broken_readers_ok(rc, br, BR_STATUS),
         f"control: {ctl_status}; not detected: {', '.join(missed) or 'none'} ({dt:.0f} s)")

    rc, out, dt = sh([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    passed = pytest_passed(out)
    if not pytest_ok(rc, out, a.allow_skips):
        # The generated report only stores counts. Show the failing tests in the CI log.
        lines = out.splitlines()
        for line in lines:
            if line.startswith(("FAILED ", "ERROR ")):
                print(line[:2000], flush=True)
        start = next((i for i, line in enumerate(lines)
                      if line.startswith("=") and line.strip("= ") in ("FAILURES", "ERRORS")), None)
        details = lines[start:] if start is not None else lines[-80:]
        print("\n".join(details)[:30000], flush=True)
    step("pytest", pytest_ok(rc, out, a.allow_skips),
         f"{passed} passed, {pytest_skipped(out)} skipped"
         f"{' (allowed by --allow-skips)' if a.allow_skips and pytest_skipped(out) else ''} ({dt:.0f} s)")

    rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    rc_dg, out_dg, _ = sh([os.path.join(BIN, "deadgate"), "."])
    report = render(acc, hold, tl, orb, mg, mc, br, passed, names)
    open(os.path.join(ROOT, "validation", "results", "REPORT.md"), "w").write(report)
    readme = open(os.path.join(ROOT, "README.md")).read()
    if BEGIN in readme and END in readme:
        new = readme[:readme.index(BEGIN) + len(BEGIN)] + "\n" + report + readme[readme.index(END):]
        if a.check:
            step("README results block matches the regenerated report", block_ok(new, readme))
        else:
            open(os.path.join(ROOT, "README.md"), "w").write(new)
            step("README results block written", True)
            rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    else:
        step("README has the results markers", False)
    # round 19 (R18 N1): README sentences with pipeline numbers outside the results block
    readme = open(os.path.join(ROOT, "README.md")).read()
    new, found, unknown = readme_fragments.apply(readme, ROOT)
    missing = sorted(set(readme_fragments.RENDER) - set(found))
    frag_ok = not unknown and not missing
    if a.check:
        step("README generated sentences match the outputs", frag_ok and new == readme,
             f"{len(found)} sentences" + (f"; unknown: {unknown}" if unknown else "")
             + (f"; markers missing: {missing}" if missing else ""))
    else:
        open(os.path.join(ROOT, "README.md"), "w").write(new)
        step("README generated sentences written", frag_ok,
             f"{len(found)} sentences" + (f"; unknown: {unknown}" if unknown else "")
             + (f"; markers missing: {missing}" if missing else ""))
    # round 20 (R19-1): every other README paragraph with a number is locked against edits and
    # against changes of the outputs; this step never renews the lock (scripts/readme_lock.py --write)
    lock_problems = readme_lock.check(ROOT)
    step("README hand-written text matches data/README_NUMBERS.lock", not lock_problems,
         f"{len(readme_lock.read_lock(ROOT)[1])} locked paragraphs"
         + (f"; {len(lock_problems)} problem(s): {'; '.join(lock_problems[:3])}" if lock_problems else ""))
    step("readme-test-count", tool_ok(rc_rtc), last(out_rtc))
    step("deadgate (no CI check that cannot fail)", tool_ok(rc_dg), last(out_dg))
    after = tree_state()
    if before is not None and after is not None:
        diff, png_only = compare_trees(before, after, png_before, a.chart_tolerance)
        detail = (f"{len(after)} files; {len(png_only)} chart image(s) differ in bytes but match the committed chart "
                  + ("(size, plotted-data sha256, colour pixels within THUMB_TOL and BLOCK_MAX: --chart-tolerance; "
                     if a.chart_tolerance else "(size, plotted-data sha256, every pixel in colour; ")
                  + "no chart blank)"
                  + (f"; differ: {', '.join(diff[:8])}{' ...' if len(diff) > 8 else ''}" if diff else ""))
        if a.check:
            step("every regenerated file equals the committed file", not diff, detail)
            restore_charts(ROOT, png_only, png_bytes)
        else:
            print(f"[INFO] files changed by this run: {len(diff)}" + (f" ({', '.join(diff[:8])})" if diff else ""))
    elif a.check:
        step("every regenerated file equals the committed file", False, "git file list not available")

    # round 14: content hash of every run's outputs (all runs/*/telemetry.csv in name order, then all
    # runs/*/telemetry.json; the same bytes as `cat runs/*/telemetry.csv runs/*/telemetry.json`),
    # so a reviewer sees in the output itself which outputs a pass checked or wrote
    import glob, hashlib
    hsh = hashlib.sha256()
    for fn in ("telemetry.csv", "telemetry.json"):
        for fp in sorted(glob.glob(os.path.join(ROOT, "runs", "*", fn))):
            hsh.update(open(fp, "rb").read())
    print("runs-content sha256 (runs/*/telemetry.csv then runs/*/telemetry.json): %s" % hsh.hexdigest()[:16])
    print(f"\n{len(log) - len(fails)}/{len(log)} steps passed")
    if fails:
        print("FAILED:", ", ".join(fails))
    return 1 if fails else 0


def _raw_cells(v):
    return f"{v['raw_slots']} | {v['raw_correct']} | {v['raw_wrong']} ({v['raw_wrong_accepted_080']}) | {v['raw_unread']}"


def _clean_cells(v):
    return (f"{v['values']} | {v['read_correct']} | {v['read_wrong']} | {v['filled_correct']} | {v['filled_wrong']} | "
            f"{v['removed']} | {v['timebase_excluded']}")


def removed_note(rows):
    """Round 24 (R23 L3): what "removed" counts. It is every truth value whose final status is
    not read or filled, so it is not scored; it does not mean the value is gone from telemetry.csv
    (frozen and recovering values stay there under their status)."""
    kept, gone = Counter(), Counter()
    for r in rows:
        (kept if r.get("final") is not None else gone)[r.get("status")] += 1
    fmt = lambda c: ", ".join(f"{s} {n}" for s, n in sorted(c.items(), key=lambda x: (-x[1], str(x[0]))))
    n_k, n_g = sum(kept.values()), sum(gone.values())
    return ("Removed counts the values whose final status is neither read nor filled, so they are not scored; "
            "it does not mean they are gone from telemetry.csv: "
            + (f"{n_k} of the {n_k + n_g} keep a value there under their status ({fmt(kept)})" if n_k
               else f"none of the {n_k + n_g} keep a value there")
            + (f" and {n_g} have none ({fmt(gone)})" if n_g else "")
            + ". A frozen or recovering value is shown with its status and is not used for events or derived values.\n")


def render(acc, hold, tl, orb, mg, mc, br, passed, names):
    L = []
    nm = lambda n: names.get(n, n)
    # director edit (round 1): the cleaning changed after the true holdout was scored, so current-code
    # rows for those launches are in-sample again; only the frozen-code table is the holdout result
    relabel = lambda s: "holdout launches, current code (in-sample after the NG-25 fix)" if s == "true holdout" else s
    keys = [(k, k.split("/", 1)[0], relabel(k.split("/", 1)[1])) for k in acc["by_launch"]]
    t = acc["total"]
    L.append("### Reading accuracy against truth\n")
    L.append("Truth is a transcription of randomly sampled strips by the vision model claude-fable-5-2, which saw only the strip "
             "image. The AI director spot-checked 36 strips by eye; no human checked it. Truth sets:\n")
    for s in acc["by_set"]:
        L.append(f"- {s}: {SET_NOTE.get(s, '')}")
        if s == "true holdout":
            L.append(f"- {relabel(s)}: {SET_NOTE.get(relabel(s), '')}")
    L.append("\nRaw reader, per slot string, before the time base or the cleaning removes anything:\n")
    L.append("| launch | truth set | slots | correct | wrong (accepted at score >= 0.80) | unread |")
    L.append("|---|---|---|---|---|---|")
    for k, n, s in keys:
        L.append(f"| {nm(n)} | {s} | {_raw_cells(acc['by_launch'][k])} |")
    L.append(f"| **all** | | {_raw_cells(t)} |\n")
    if acc["raw_wrong_rows"]:
        L.append("Every raw wrong reading:\n")
        for r in acc["raw_wrong_rows"]:
            sc = "none" if r["score"] is None else f"{r['score']:.2f}"
            L.append(f"- {nm(r['launch'])}, {r['set']}, video t {r['video_t']} s, slot {r['slot']}: truth `{r['truth']}`, read `{r['read']}` (score {sc})")
        L.append("")
    else:
        L.append("No raw wrong readings.\n")
    L.append("After cleaning, per vehicle value, by final status:\n")
    L.append("| launch | truth set | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for k, n, s in keys:
        L.append(f"| {nm(n)} | {s} | {_clean_cells(acc['by_launch'][k])} |")
    L.append(f"| **all** | | {_clean_cells(t)} |\n")
    L.append(f"A read value must equal truth exactly; {acc['fill_tolerance']}.\n")
    L.append(removed_note(acc.get("removed_rows", [])))
    # director edit (round 4, F-N3): independent clock time check per launch and truth set
    tcs = [(k, acc["by_launch"][k].get("time_check")) for k, _, _ in keys]
    tcs = [(k, v) for k, v in tcs if v]
    if tcs:
        n_strips = sum(v["n"] for _, v in tcs)
        n_off = sum(v["n_off"] for _, v in tcs)
        meds = sorted({v["median_s"] for _, v in tcs})
        L.append(f"Independent clock time check (the run's mission time minus the clock the truth transcription read, {len(tcs)} launch and "
                 f"truth set pairs, {n_strips} strips): median difference {', '.join(f'{m:g}' for m in meds)} s, "
                 f"{n_off} strips off by 1 s or more, "
                 + ("all checks pass." if t.get("time_check_ok") else "FAILED: " + ", ".join(t.get("time_check_failed", [])) + ".")
                 + "\n")
    g = t["g"]
    L.append(f"G-force (Falcon stage 1 overlay readout): {g['values']} truth values, read correct {g['read_correct']}, "
             f"read wrong {g['read_wrong']}, removed {g['removed']}.\n")
    L.append("### True holdout (cleaning frozen before this truth was drawn)\n")
    L.append("**Headline holdout result: the frozen rows.** The current rows are shown for comparison only. The vehicle "
             "assignment was changed after seeing these results (NG-25), so they are in-sample, not a holdout score.\n")
    if hold and hold.get("frozen"):
        L.append(f"Frozen copy: dev/freeze_r1/flightreplay (hash check {'ok' if hold['frozen_sha_ok'] else 'FAILED'}). "
                 f"Launches: {', '.join(nm(n) for n in hold['launches'])}.\n")
        L.append("| code | launch | slots | raw correct | raw wrong (score >= 0.80) | unread | values | read correct | read wrong | filled correct | filled wrong | removed | time base excluded (strips) |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        cl = {"frozen": "frozen (holdout)", "current": "current (in-sample)"}
        for code in ("frozen", "current"):
            d = hold.get(code)
            if not d:
                continue
            for k, v in d["by_launch"].items():
                L.append(f"| {cl[code]} | {nm(k.split('/', 1)[0])} | {_raw_cells(v)} | {_clean_cells(v)} |")
            L.append(f"| **{cl[code]}** | **all** | {_raw_cells(d['total'])} | {_clean_cells(d['total'])} |")
            if d["skipped_launches"]:
                L.append(f"\n{code}: no run for {', '.join(d['skipped_launches'])}.\n")
        L.append("")
    else:
        L.append("holdout_r1 produced no results in this run.\n")
    L.append("### Event times against SpaceX and the webcast\n")
    L.append("Engine events (MECO, hot staging, SES-1, SECO, boostback) are inferred from the overlay "
             "speed: the time is where the proper g derived from read speed and altitude crosses the "
             "detector's level. Nothing in a webcast measures an engine. A lower bound is shown as "
             "\"at or after\" its time and is not compared with the plan.\n")
    L.append("| launch | event | flightreplay | basis | SpaceX timeline | webcast callout | note |")
    L.append("|---|---|---|---|---|---|---|")
    for r in tl:
        note = r["note"]
        if r.get("derived_bound") == "lower":
            note = (note + "; " if note else "") + "lower bound: the displayed cutoff can only be delayed by an overlay hold, so no difference from the plan is given"
        if r.get("overlay_g_below_1_t") is not None:
            note = (note + "; " if note else "") + f"overlay G-FORCE below 1 g at {fmt_t(r['overlay_g_below_1_t'])}"
        if r.get("q_at_spacex_t_pct_of_peak") is not None:
            note = (note + "; " if note else "") + f"derived q at the SpaceX time is {r['q_at_spacex_t_pct_of_peak']} percent of its peak"
        dcell = fmt_t(r["derived_t"])
        if r.get("derived_bound") == "lower" and r.get("derived_t") is not None:
            dcell = "at or after " + dcell
        L.append(f"| {nm(r['launch'])} | {r['event']} | {dcell} | {BASIS_CELL.get(r.get('derived_basis'), '-')} | {fmt_t(r['spacex_t'])} | {fmt_t(r['callout_t'])} | {note} |")
    e, i = orb["hypothesis_earth_relative"], orb["hypothesis_inertial"]
    L.append("\n### Orbit check (Starlink 15-18, SECO-1)\n")
    L.append("This is a consistency check on one launch, not an accuracy measurement: it decides between Earth-relative and "
             "inertial speed. The 25 km pass threshold of this check was chosen after seeing the result on this launch, "
             "so it has no independent justification; the v1 insights orbit_truth verdict does not use it and takes its "
             "range from the display quantization alone (see v1 insights).\n")
    if not orb.get("assessed", True):   # round 12 (R12-3): f9b SECO is withheld
        L.append("**Not assessed (SECO withheld).** No pass or fail is given and no orbit claim is made: "
                 f"{orb['state_source']}.\n")
    if not orb.get("assessed", True):
        # round 13 (R13-6): only the labelled pre-cutoff speed; no orbit or error figure is shown
        # round 23 (R22 L2): the speeds as a range around their median, the altitude as the overlay
        # shows it (whole km), and the line fit labelled as one
        lo, hi = orb["pre_cutoff_speed_range_kmh"]
        alts = orb["pre_cutoff_alt_read_km"]
        alt_txt = (f"{alts[0]:g} km as read" if len(alts) == 1 else f"{alts[0]:g} to {alts[-1]:g} km as read")
        L.append(f"Pre-cutoff state from the overlay (not a validation): median {orb['pre_cutoff_speed_kmh']:.0f} km/h "
                 f"(the {orb['pre_cutoff_speed_n']} read samples run from {lo:.0f} to {hi:.0f} km/h) at {alt_txt} "
                 f"(a line fit through the window gives {orb['alt_km']:.1f} km). Published first orbit of the payloads (GCAT satellite catalog): {orb['published']['perigee_km']} x "
                 f"{orb['published']['apogee_km']} km at {orb['published']['inc_deg']} deg; these figures are typed into "
                 "crosscheck/gcat_orbits.json from the GCAT satellite catalog, are not in the cached launch rows, and no verdict uses them.\n")
    else:
        L.append(f"State after SECO from the overlay: {orb['speed_after_seco_kmh']:.0f} km/h at {orb['alt_km']:.1f} km, flight path angle {orb['gamma_deg']} deg. "
                 f"Published first orbit of the payloads (GCAT): {orb['published']['perigee_km']} x {orb['published']['apogee_km']} km at {orb['published']['inc_deg']} deg.\n")
        L.append("| overlay speed taken as | inertial speed | perigee | apogee | apogee vs published |")
        L.append("|---|---|---|---|---|")
        L.append(f"| Earth-relative (plus {orb['co_rotation_speed_m_s']:.0f} m/s co-rotation) | {e['v_inertial_km_s']} km/s | {e['perigee_km']} km | {e['apogee_km']} km | {e['apogee_minus_published_km']:+} km |")
        L.append(f"| inertial | {i['v_inertial_km_s']} km/s | {i['perigee_km']} km | {i['apogee_km']} km | {i['apogee_minus_published_km']:+} km |\n")
        L.append(f"The {e['apogee_minus_published_km']:+} km apogee difference equals a speed error of {orb['equivalent_errors']['speed_kmh']} km/h "
                 f"({orb['equivalent_errors']['speed_pct']} percent) or a flight path angle error of {orb['equivalent_errors']['gamma_deg']} deg.\n")
    L.append("### Mutation testing of the cleaning layer (evalmut)\n")
    L.append("| operator | gate-era cleaning | current cleaning |")
    L.append("|---|---|---|")
    for op in mc["by_operator"]:
        L.append(f"| {op} | {mg['by_operator'][op]['material']} | {mc['by_operator'][op]['material']} |")
    L.append(f"| **material mutants caught** | **{mg['material_caught']}/{mg['material_applied']} ({100 * mg['material_kill_rate']:.1f} percent)** | "
             f"**{mc['material_caught']}/{mc['material_applied']} ({100 * mc['material_kill_rate']:.1f} percent)** |\n")
    L.append("### Broken readers (reference-fleet method)\n")
    order = " / ".join(br["launches"])
    L.append(f"A material fault is a truth value whose raw reading the member changed by a material amount; it is caught if the final "
             f"value is correct or removed. A launch counts as detected at a caught rate of at least {br['min_caught_rate']:.2f} with at "
             f"least {br['min_material_faults']} material faults. Per launch cells are in the order {order}.\n")
    L.append("| member | rate | material faults | caught | caught rate | status per launch | status |")
    L.append("|---|---|---|---|---|---|---|")
    cell = lambda pl, f: " / ".join(f(v) for v in pl)
    for m, r in br["members"].items():
        pl = list(r["per_launch"].values())
        L.append(f"| {m}{' (control)' if r.get('control') else ''} | {r['rate']} | {cell(pl, lambda v: str(v['material_faults']))} | "
                 f"{cell(pl, lambda v: str(v['caught']))} | {cell(pl, lambda v: '-' if v['caught_rate'] is None else format(v['caught_rate'], '.2f'))} | "
                 f"{cell(pl, lambda v: v['status'])} | {r['status']} |")
    missed = [m for m, r in br["members"].items() if r["status"] == "not detected" and not r.get("control")]
    L.append(f"\n{br.get('control')} is a control: a smooth 2 percent altitude bias that the cleaning cannot see. It must come out "
             f"not detected, which shows that the rule can fail. Members not detected (control aside): {', '.join(missed) or 'none'}.")
    L.append(f"\nTest suite: {passed} tests.\n")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())

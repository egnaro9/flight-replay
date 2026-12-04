"""Reproduce every number in the README from data committed to this repository.

    python scripts/verify_all.py           # run everything, rewrite validation/results/REPORT.md
    python scripts/verify_all.py --check   # same, and fail if README.md disagrees with the report
    python scripts/verify_all.py --quick   # skip the two mutation runs (about 10 minutes each)

Steps (no webcast footage needed; the glyph readings of each webcast are in data/glyphs/):
  1. flightreplay from-glyphs for the six launches -> runs/<launch>/
  2. demo data for the viewer: flightreplay bundle runs/{ss15,f9b,nrol} -> viewer/data/
  3. validation/accuracy.py        reading accuracy against independent truth (data/truth/)
  4. crosscheck/timeline_check.py  event times against SpaceX timelines and webcast callouts
  5. crosscheck/orbit_check.py     SECO state against public orbital elements
  6. validation/mutation_suite.py  evalmut mutation testing, gate-era and current cleaning
  7. validation/broken_readers.py  reference-fleet style broken readers against the harness
  8. pytest, readme-test-count and deadgate
Every step must pass its stated criterion; the script exits 1 otherwise.
"""
import argparse, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
BIN = os.path.dirname(PY)  # console scripts of the same environment (pip install -e ".[test,verify]")
DEMO = ["ss15", "f9b", "nrol"]
BEGIN, END = "<!-- verify_all:begin -->", "<!-- verify_all:end -->"


def sh(cmd, **kw):
    t = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)
    return p.returncode, p.stdout + p.stderr, time.time() - t


def load(rel):
    return json.load(open(os.path.join(ROOT, rel)))


def fmt_t(t):
    return "-" if t is None else f"T+{int(round(t)) // 60}:{int(round(t)) % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if README.md differs from the generated block")
    ap.add_argument("--quick", action="store_true", help="skip the mutation runs (use saved results)")
    a = ap.parse_args()
    fails, log = [], []

    def step(name, ok, detail=""):
        log.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            fails.append(name)

    cfg = load("data/launches.json")
    for n, c in cfg.items():
        if n.startswith("_"):
            continue
        rc, out, dt = sh([PY, "-m", "flightreplay.cli", "from-glyphs", f"data/glyphs/{n}.glyphs.csv", "-o", f"runs/{n}",
                          "--name", n, "--title", c["title"], "--site", c["site"], "--azimuth", str(c["azimuth"])])
        step(f"pipeline {n}", rc == 0, f"({dt:.0f} s)")
    rc, out, _ = sh([PY, "-m", "flightreplay.cli", "bundle", *[f"runs/{n}" for n in DEMO], "-o", "viewer/data"])
    step("viewer demo data", rc == 0)

    rc, out, _ = sh([PY, "validation/accuracy.py"])
    acc = load("validation/results/accuracy.json")
    tot = acc["total"]
    step("accuracy: zero wrong and zero removed after cleaning", rc == 0 and tot["cleaned_wrong"] == 0 and tot["removed"] == 0,
         f"{tot['cleaned_correct']}/{tot['truth_values']}")

    rc, out, _ = sh([PY, "crosscheck/timeline_check.py"])
    tl = load("crosscheck/timeline_check.json")["rows"]
    step("timeline check ran", rc == 0, f"{len(tl)} rows")

    rc, out, _ = sh([PY, "crosscheck/orbit_check.py"])
    orb = load("crosscheck/orbit_check.json")["cases"]["f9b"]
    e = orb["hypothesis_earth_relative"]
    step("orbit check: Earth-relative apogee within 25 km of published, inertial suborbital",
         rc == 0 and abs(e["apogee_minus_published_km"]) <= 25 and orb["hypothesis_inertial"]["perigee_km"] < 0,
         f"apogee {e['apogee_km']} vs {orb['published']['apogee_km']} km")

    if not a.quick:
        for which in ("gate", "current"):
            rc, out, dt = sh([PY, "-W", "ignore", "validation/mutation_suite.py", which])
            step(f"mutation suite ({which})", rc == 0, f"({dt:.0f} s)")
    mg, mc = load("validation/results/mutation_gate.json"), load("validation/results/mutation_current.json")
    step("mutation: current cleaning kills at least 95 percent of material mutants, no grader errors",
         mc["material_kill_rate"] >= 0.95 and mc["errors"] == 0 and mc["baseline_failures"] == 0,
         f"{mc['material_caught']}/{mc['material_applied']}")

    rc, out, dt = sh([PY, "validation/broken_readers.py"])
    br = load("validation/results/broken_readers.json")
    step("broken readers: every member detected on every launch", rc == 0 and all(m["detected_on_all"] for m in br["members"].values()),
         f"({dt:.0f} s)")

    rc, out, dt = sh([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    m = re.search(r"(\d+) passed", out)
    passed = int(m.group(1)) if m else 0
    step("pytest", rc == 0 and passed > 0 and "failed" not in out and "error" not in out.lower().split("passed")[-1],
         f"{passed} passed ({dt:.0f} s)")

    rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    rc_dg, out_dg, _ = sh([os.path.join(BIN, "deadgate"), "."])
    report = render(acc, tl, orb, mg, mc, br, passed)
    open(os.path.join(ROOT, "validation", "results", "REPORT.md"), "w").write(report)
    readme = open(os.path.join(ROOT, "README.md")).read()
    if BEGIN in readme and END in readme:
        new = readme[:readme.index(BEGIN) + len(BEGIN)] + "\n" + report + readme[readme.index(END):]
        if a.check:
            step("README results block matches the regenerated report", new == readme)
        else:
            open(os.path.join(ROOT, "README.md"), "w").write(new)
            step("README results block written", True)
            rc_rtc, out_rtc, _ = sh([os.path.join(BIN, "readme-test-count")])
    else:
        step("README has the results markers", False)
    step("readme-test-count", rc_rtc == 0, out_rtc.strip().splitlines()[-1] if out_rtc.strip() else "")
    step("deadgate (no CI check that cannot fail)", rc_dg == 0, out_dg.strip().splitlines()[-1] if out_dg.strip() else "")

    print(f"\n{len(log) - len(fails)}/{len(log)} steps passed")
    if fails:
        print("FAILED:", ", ".join(fails))
    return 1 if fails else 0


def render(acc, tl, orb, mg, mc, br, passed):
    L = []
    L.append("### Reading accuracy against independent truth\n")
    L.append("| launch | truth sample | values | raw reader exact | after cleaning: correct | wrong | removed |")
    L.append("|---|---|---|---|---|---|---|")
    names = {"f9a": "Falcon 9 USSF-627", "f9b": "Falcon 9 Starlink 15-18", "nrol": "Falcon 9 NROL-136",
             "old23": "Falcon 9 Starlink 6-13 (2023 overlay)", "ss14": "Starship Flight 14", "ss15": "Starship Flight 15"}
    for k, v in acc["by_launch"].items():
        n, s = k.split("/")
        raw = f"{v['raw_correct']}/{v['truth_values']}" + (f" ({v['raw_absent']} not used)" if v["raw_absent"] else "")
        L.append(f"| {names[n]} | {s} | {v['truth_values']} | {raw} | {v['cleaned_correct']} | {v['cleaned_wrong']} | {v['removed']} |")
    t = acc["total"]
    L.append(f"| **all** | | **{t['truth_values']}** | **{t['raw_correct']}** | **{t['cleaned_correct']}** | **{t['cleaned_wrong']}** | **{t['removed']}** |\n")
    L.append("### Event times against SpaceX and the webcast\n")
    L.append("| launch | event | flightreplay | SpaceX timeline | webcast callout | note |")
    L.append("|---|---|---|---|---|---|")
    for r in tl:
        note = r["note"]
        if r.get("overlay_g_below_1_t") is not None:
            note = (note + "; " if note else "") + f"overlay G-FORCE below 1 g at {fmt_t(r['overlay_g_below_1_t'])}"
        if r.get("q_at_spacex_t_pct_of_peak") is not None:
            note = (note + "; " if note else "") + f"derived q at the SpaceX time is {r['q_at_spacex_t_pct_of_peak']} percent of its peak"
        L.append(f"| {names[r['launch']]} | {r['event']} | {fmt_t(r['derived_t'])} | {fmt_t(r['spacex_t'])} | {fmt_t(r['callout_t'])} | {note} |")
    e, i = orb["hypothesis_earth_relative"], orb["hypothesis_inertial"]
    L.append("\n### Orbit check (Starlink 15-18, SECO-1)\n")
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
    L.append("| member | rate | fired (f9b / ss15 / nrol) | raw wrong on truth | wrong after cleaning (material) | detected |")
    L.append("|---|---|---|---|---|---|")
    for m, r in br["members"].items():
        pl = r["per_launch"].values()
        L.append(f"| {m} | {r['rate']} | {' / '.join(str(v['fired']) for v in pl)} | {' / '.join(str(v['raw_wrong_on_truth']) for v in pl)} | "
                 f"{' / '.join(str(v['cleaned_wrong_on_truth']) + ' (' + str(v['cleaned_wrong_material']) + ')' for v in pl)} | {'yes' if r['detected_on_all'] else 'NO'} |")
    L.append(f"\nTest suite: {passed} tests.\n")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())

"""Score the FROZEN cleaning (dev/freeze_r1/flightreplay) on the true holdout (truth tag "_r1").

The "_r1" truth was drawn (new launches, fresh seed) after the cleaning was frozen, so it is out of
sample for both the reader and the cleaning. Steps: verify the frozen files against
dev/freeze_r1/SHA256 (sha256sum format, paths relative to dev/freeze_r1 or the repository root),
run the frozen package into runs_frozen/<launch>, score it, and score the current runs/<launch>
on the same truth. Exits nonzero if the hash check fails, a frozen run fails, or no launch has a
"_r1" truth set (an empty holdout proves nothing).
Usage: python validation/holdout_r1.py -> validation/results/holdout_r1.json
"""
import hashlib, json, os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREEZE = os.path.join(ROOT, "dev", "freeze_r1")
sys.path.insert(0, os.path.join(ROOT, "validation"))
import accuracy  # noqa: E402

# round 23 (R22 M2): dev/freeze_r1/SHA256 sits beside the frozen code, so anyone who changes the
# frozen code can rewrite it with sha256sum. Its own sha256 is pinned here; no script writes this
# line. Changing the frozen copy on purpose means editing this constant by hand, in review.
SHA256_PIN = "56dc5b8cec6cbb75c8f72a6b428bce6508d02c4d2b8381b3fb971b07c17a59c0"


def sha_list_sha256(freeze=None):
    """sha256 of dev/freeze_r1/SHA256 (the list of frozen file hashes)."""
    with open(os.path.join(freeze or FREEZE, "SHA256"), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check_sha(freeze=None, pin=None):
    """(ok, problems). Fails on: missing SHA256 file, a SHA256 file whose own hash is not SHA256_PIN,
    a listed file missing or changed, a frozen .py file that is not listed, or an empty list."""
    freeze = freeze or FREEZE
    pin = SHA256_PIN if pin is None else pin
    p = os.path.join(freeze, "SHA256")
    if not os.path.exists(p):
        return False, ["dev/freeze_r1/SHA256 is missing"]
    probs, listed = [], set()
    if sha_list_sha256(freeze) != pin:
        probs.append("dev/freeze_r1/SHA256 does not match the hash pinned in validation/holdout_r1.py")
    for line in open(p):
        if not line.strip() or line.startswith("#"):
            continue
        h, rel = line.split(None, 1)
        rel = rel.strip().lstrip("*")
        f = next((c for c in (os.path.join(freeze, rel), os.path.join(ROOT, rel)) if os.path.exists(c)), None)
        if f is None:
            probs.append(f"missing {rel}")
            continue
        listed.add(os.path.realpath(f))
        if hashlib.sha256(open(f, "rb").read()).hexdigest() != h.lower():
            probs.append(f"changed {rel}")
    for d, _, fs in os.walk(os.path.join(freeze, "flightreplay")):
        for f in fs:
            if f.endswith(".py") and os.path.realpath(os.path.join(d, f)) not in listed:
                probs.append(f"not listed in SHA256: {os.path.relpath(os.path.join(d, f), freeze)}")
    if not listed:
        probs.append("SHA256 lists no files")
    return not probs, probs


def time_check_of(summary):
    """Time check record of one accuracy.score summary (None if there is no summary). ok is False
    when a launch fails the check or when no launch could be checked at all."""
    if not summary:
        return None
    per = {k: v["time_check"] for k, v in summary["by_launch"].items() if "time_check" in v}
    return {"ok": bool(summary["total"]["time_check_ok"] and per),
            "failed": list(summary["total"]["time_check_failed"]), "by_launch": per}


def main():
    names = [n for n in accuracy.LAUNCHES if "_r1" in accuracy.SETS[n]]
    ok, probs = check_sha()
    out = {"frozen_sha_ok": ok, "sha_problems": probs, "launches": names, "frozen": None, "current": None, "runs": {}}
    fail = (not ok) or (not names)
    if ok and names:
        cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
        env = dict(os.environ, PYTHONPATH=FREEZE)
        where = subprocess.run([sys.executable, "-c", "import flightreplay; print(flightreplay.__file__)"], cwd=FREEZE, env=env,
                               capture_output=True, text=True).stdout.strip()
        out["frozen_package"] = os.path.relpath(where, ROOT)   # director edit: no absolute paths in results
        if not os.path.realpath(where).startswith(os.path.realpath(FREEZE)):   # fails if another copy is imported
            fail = True
            out["sha_problems"].append(f"frozen run would import {where}")
        for n in names:
            c, od = cfg[n], os.path.join(ROOT, "runs_frozen", n)
            shutil.rmtree(od, ignore_errors=True)       # never score a stale run
            p = subprocess.run([sys.executable, "-m", "flightreplay.cli", "from-glyphs",
                                os.path.join(ROOT, "data", "glyphs", f"{n}.glyphs.csv"), "-o", od, "--name", n,
                                "--title", c["title"], "--site", c["site"], "--azimuth", str(c["azimuth"])],
                               cwd=FREEZE, env=env, capture_output=True, text=True)
            # exit 3 = data-quality warnings: outputs exist and are scored, the code is recorded
            good = p.returncode in (0, 3) and os.path.exists(os.path.join(od, "telemetry.json"))
            out["runs"][n] = {"exit_code": p.returncode, "ok": good, "tail": [l.replace(ROOT + os.sep, "") for l in (p.stdout + p.stderr).strip().splitlines()[-3:]]}
            fail |= not good
        out["frozen"] = accuracy.score(os.path.join(ROOT, "runs_frozen"), ["_r1"], names)[0]
        fail |= bool(out["frozen"]["skipped_launches"])
    if names:
        out["current"] = accuracy.score(os.path.join(ROOT, "runs"), ["_r1"], names)[0]
    # independent time check (run mission time against the truth clock readings): reported for
    # both, a gate only for the current runs
    out["time_check"] = {k: time_check_of(out[k]) for k in ("frozen", "current")}
    if names and not (out["time_check"]["current"] or {}).get("ok", False):
        fail = True
    os.makedirs(os.path.join(ROOT, "validation", "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "validation", "results", "holdout_r1.json"), "w"), indent=1)
    print("frozen sha ok:", ok, probs, "| launches:", names)
    for k in ("frozen", "current"):
        if out[k]:
            t = out[k]["total"]
            print(f"{k:8s} raw {t['raw_correct']}/{t['raw_slots']} wrong {t['raw_wrong']} unread {t['raw_unread']} | values {t['values']} "
                  f"read ok {t['read_correct']} wrong {t['read_wrong']} filled ok {t['filled_correct']} wrong {t['filled_wrong']} "
                  f"removed {t['removed']} | skipped {out[k]['skipped_launches']}")
    for k in ("frozen", "current"):
        tc = out["time_check"][k]
        if tc is None:
            continue
        gate = " (gate)" if k == "current" else " (reported only)"
        print(f"{k:8s} time check {'ok' if tc['ok'] else 'FAILED'}{gate} failed: {tc['failed']}")
        for key, v in tc["by_launch"].items():
            print(f"   {key}: n {v['n']} median {v['median_s']} s, off {v['n_off']}, max {v['max_abs_s']} s")
    for n, r in out["runs"].items():
        print("  frozen run", n, "exit", r["exit_code"], "ok" if r["ok"] else "FAILED")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())

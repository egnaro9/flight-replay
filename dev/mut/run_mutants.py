"""Mutation harness (round 9, committed so that "N/N killed" can be reproduced).

Each mutant replaces one exact snippet (it must occur once) in a snapshot of the repository's
tracked and untracked-not-ignored files, then runs the round 9 and round 8 test files and, only
if those pass, the whole suite. A mutant is KILLED if a test fails, SURVIVED if every test
passes, BAD if its snippet is not found exactly once. `base00` changes nothing and must
survive with no test skipped (the snapshot is a git checkout, round 30). The working tree itself is never edited.

    python dev/mut/run_mutants.py [--only id,id] [--jobs 4] [--list mutants_r9]
"""
import argparse, importlib, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOCUS = sorted(os.path.relpath(p, ROOT) for p in (__import__("glob").glob(os.path.join(ROOT, "tests", "test_v1_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_*_v1.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r19_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r20_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r21_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r22_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r23_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r24_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_r25_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c2_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c3_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c4_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c5_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c6_*.py")) + __import__("glob").glob(os.path.join(ROOT, "tests", "test_c7_*.py")))) + ["tests/test_round15.py", "tests/test_round14_ab.py", "tests/test_round14.py", "tests/test_round13.py", "tests/test_round12.py", "tests/test_round11.py", "tests/test_round10.py", "tests/test_round9.py", "tests/test_round8.py"]


def snapshot(dst):
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.splitlines()
    for f in files:
        src = os.path.join(ROOT, f)
        # round 20: dev/mut/ is copied too, because a README sentence counts the mutant lists
        if not os.path.isfile(src) or f.startswith("venv/"):
            continue
        os.makedirs(os.path.dirname(os.path.join(dst, f)), exist_ok=True)
        shutil.copy2(src, os.path.join(dst, f))
    # round 30 (critic 7 L6): the copy is a git checkout too (every file staged), so the tests that
    # read the git index run here as they do on the clone, and base00 is the whole suite, no skips
    subprocess.run(["git", "init", "-q"], cwd=dst, check=True)
    subprocess.run(["git", "add", "-A"], cwd=dst, check=True)


def _pytest(d, args):
    env = dict(os.environ, PYTHONPATH=d)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
                        "-W", "ignore", "--tb=line"] + args, cwd=d, env=env,
                       capture_output=True, text=True)
    out = (r.stdout + r.stderr).splitlines()
    fail = next((l for l in out if l.startswith("FAILED") or l.startswith("ERROR")), "")
    return r.returncode, (out[-1] if out else ""), fail


def classify(name, rc, last):
    """KILLED when the tests fail, else SURVIVED. Round 30 (critic 7 L6): base00 must run the whole
    suite, so a base00 run that skips a test is SKIPS, which counts as base00 failing."""
    if rc != 0:
        return "KILLED"
    if name == "base00" and "skipped" in last:
        return "SKIPS"
    return "SURVIVED"


def one(m, snap, work):
    name, f, old, new = m
    d = os.path.join(work, name)
    shutil.copytree(snap, d)
    try:
        p = os.path.join(d, f)
        s = open(p).read()
        if s.count(old) != 1:
            return name, "BAD", "snippet found %d times" % s.count(old)
        open(p, "w").write(s.replace(old, new))
        rc, last, fail = _pytest(d, FOCUS)
        if rc == 0:
            rc, last, fail = _pytest(d, [])
        return name, classify(name, rc, last), (fail or last)[:200]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--list", default="mutants_r9")
    a = ap.parse_args(argv)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    M = importlib.import_module(a.list).M
    if a.only:
        keep = set(a.only.split(","))
        M = [m for m in M if m[0] in keep]
    tmp = tempfile.mkdtemp(prefix="fr-mut-")
    try:
        snap = os.path.join(tmp, "snap")
        snapshot(snap)
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        res = []
        with ThreadPoolExecutor(a.jobs) as ex:
            for name, kind, info in ex.map(lambda m: one(m, snap, work), M):
                print(name, kind, info, flush=True)
                res.append((name, kind))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    muts = [r for r in res if r[0] != "base00"]
    killed = sum(k == "KILLED" for _, k in muts)
    base = [k for n, k in res if n == "base00"]
    base_ok = all(k == "SURVIVED" for k in base)
    print("killed %d/%d; base00 %s" % (killed, len(muts),
                                       "not run" if not base else "passes" if base_ok else "FAILS"))
    return 0 if base_ok and killed == len(muts) else 1


if __name__ == "__main__":
    sys.exit(main())

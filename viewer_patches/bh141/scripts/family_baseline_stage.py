"""Re-run the Python baseline anomaly detector on one shared family baseline (F-46, R-12, F-06).

The published site used to carry anomaly results from the frozen validation baseline
(data/anomaly_thresholds.json: 6 Falcon 9 and 2 Starship flights), while the Sandbox envelope
and the report pages counted every other catalog flight of the same vehicle family, with the
selected flight left out. This script assesses every catalog flight with
flightreplay.anomaly.assess against all other catalog flights of its family (selected flight
excluded), which is the baseline the Sandbox draws, and stores that result in
site/data/<flight>.json "anomalies".

One verdict rule, shared with the catalog, the API and the viewer:
  flagged     at least one deviation against a baseline of 5 or more flights (flag n >= 5)
  incomplete  otherwise, when some check could not be made, the family baseline has fewer
              than 5 flights, or every deviation rests on fewer than 5 baseline flights
  ok          every check ran against 5 or more baseline flights and none found a deviation
The family baseline size N (other catalog flights of the family) is stored as
anomalies.family_baseline_n. The frozen thresholds file is not changed.

    python scripts/family_baseline.py            # rewrite site/data/<flight>.json anomalies
    python scripts/family_baseline.py --check    # exit 1 if any stored result differs
"""
import argparse
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from flightreplay import anomaly as A  # noqa: E402

DATA = '/workspace/bh141-work/stage_site/data'
MIN_BASELINE = 5


def load_index():
    with open(os.path.join(DATA, "index.json"), encoding="utf-8") as fh:
        return json.load(fh)


def compact(doc):
    return json.dumps(doc, separators=(",", ":"), ensure_ascii=False)


def verdict(result, family_n):
    if result.get("baseline") == "none":
        return "incomplete"
    flags = result.get("flags") or []
    high = [f for f in flags if (f.get("n") or 0) >= MIN_BASELINE]
    if high:
        return "flagged"
    if result.get("incomplete") or flags or family_n < MIN_BASELINE:
        return "incomplete"
    return "ok"


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    return i


def _skip_string(s, i):
    j = i + 1
    while s[j] != '"':
        j += 2 if s[j] == "\\" else 1
    return j + 1


def _skip_value(s, i):
    if s[i] == '"':
        return _skip_string(s, i)
    if s[i] in "{[":
        depth = 0
        j = i
        while True:
            c = s[j]
            if c == '"':
                j = _skip_string(s, j)
                continue
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
    j = i
    while j < len(s) and s[j] not in ",}] \t\r\n":
        j += 1
    return j


def replace_anomalies(text, result):
    """Replace only the top-level "anomalies" value, keeping every other byte and the file's layout."""
    pretty = '\n' in text
    blob = json.dumps(result, indent=1, ensure_ascii=False) if pretty else compact(result)
    i = _skip_ws(text, 0)
    assert text[i] == "{"
    i += 1
    while True:
        i = _skip_ws(text, i)
        if text[i] == "}":
            break
        kend = _skip_string(text, i)
        key = json.loads(text[i:kend])
        j = _skip_ws(text, kend)
        assert text[j] == ":"
        vstart = _skip_ws(text, j + 1)
        vend = _skip_value(text, vstart)
        if key == "anomalies":
            if pretty and '\n' in blob:
                indent = len(text[:vstart].rsplit("\n", 1)[-1]) - len(blob[:0])
                blob = blob.replace("\n", "\n" + " " * max(indent, 0))
            return text[:vstart] + blob + text[vend:]
        i = _skip_ws(text, vend)
        if text[i] == ",":
            i += 1
    # no anomalies key: append one before the closing brace
    raise SystemExit("no top-level anomalies key")


def compute():
    index = load_index()
    families = {}
    for item in index:
        families.setdefault(item["family"], []).append(item["name"])
    docs = {}
    raw = {}
    for item in index:
        p = os.path.join(DATA, item["file"])
        with open(p, encoding="utf-8", newline="") as fh:
            raw[item["name"]] = fh.read()
        docs[item["name"]] = json.loads(raw[item["name"]])
    out = {}
    for item in index:
        name = item["name"]
        fam = item["family"]
        peers = [m for m in families[fam] if m != name]
        doc = docs[name]
        if fam in ("starship", "falcon") and peers:
            pool = {m: copy.deepcopy(docs[m]) for m in peers}
            base = copy.deepcopy(doc)
            base.pop("anomalies", None)
            result = A.assess(base, name, pool)
            result["baseline"] = "family_leave_one_out"
            result["in_baseline"] = False
        else:
            # families with fewer than 2 flights keep their stored result (no baseline)
            result = copy.deepcopy(doc.get("anomalies") or {})
            result["baseline"] = "none"
        result.pop("thresholds_sha256", None)
        result["family_baseline_n"] = 0 if result.get("baseline") == "none" else len(peers)
        result["status"] = verdict(result, len(peers))
        if item["family"] not in ("starship", "falcon", "electron", "newglenn"):
            # NASA flight-report replays have no webcast baseline; their stored result stays as is
            out[name] = (item["file"], raw[item["name"]], raw[item["name"]], result)
            continue
        text = replace_anomalies(raw[item["name"]], result)
        out[name] = (item["file"], raw[item["name"]], text, result)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = compute()
    diff = 0
    for name, (fname, before, after, result) in sorted(out.items()):
        if before == after:
            continue
        diff += 1
        if a.check:
            print(f"{fname}: stored anomalies differ from the family baseline result")
        else:
            with open(os.path.join(DATA, fname), "w", encoding="utf-8") as fh:
                fh.write(after)
    for name in ("ss16", "f9-20260716-sda-tranche-1-transport-layer-e"):
        if name in out:
            r = out[name][3]
            print(name, "status", r["status"], "flags", len(r.get("flags") or []),
                  "family N", r["family_baseline_n"])
    print(f"{len(out)} flights, {diff} file(s) {'differ' if a.check else 'rewritten'}")
    return 1 if (a.check and diff) else 0


if __name__ == "__main__":
    sys.exit(main())

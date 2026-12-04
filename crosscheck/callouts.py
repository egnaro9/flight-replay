"""Find host callouts (Max Q, MECO, staging, SECO) in webcast auto-captions (YouTube en-orig VTT).

Video time is mapped to mission time with the clock offset that flightreplay derived from the
overlay clock (runs/<name>/telemetry.json meta.clock_offset_s): mission t = video t - offset.
Auto-caption cue start times are word-level for en-orig captions; a callout is said at or shortly
after the event, so callout time is an upper bound on the event time, typically within a few s.
Output stores only, per launch and event, the callout time (mission s) and a quote of at most
8 words around the matched phrase: {launch: {event: {"mission_t": s, "quote": text}}}, plus a
top-level "_snapshot" object that describes the source.

The captions (crosscheck/captions/*.vtt) are not redistributed. Without them this script leaves
the frozen crosscheck/callouts.json unchanged and exits 0.
Usage: python crosscheck/callouts.py  -> crosscheck/callouts.json
"""
import datetime, json, os, re, glob, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = {
    "max_q": r"\bmax(imum)? ?q\b|\bmax queue\b|\bmax cue\b",
    "meco": r"\bmeco\b|\bmeeko\b|\bmeek ?o\b|main engine cut ?off",
    "stage_sep": r"stage sep|separation confirmed|hot stag",
    "ses1": r"second stage (engine )?(start|ignition)|ses ?1\b|ses one",
    # director edit (round 2, N6): a bare "shutdown" or "engine cutoff" does not say which engine, so SECO
    # needs a phrase that names the second stage or ship
    "seco": r"\bseco\b|\bsecko\b|second stage engine cut ?off|ship (engine )?cut ?off|second stage (engine )?shutdown",
}
ANTICIPATION = r"coming up|approaching|when we get|we expect|expect|in about|will |should |next|upcoming"
MIN_T = {"max_q": 30, "meco": 100, "stage_sep": 100, "ses1": 100, "seco": 400}
MAX_WORDS = 8
NO_CAPTIONS_MSG = ("captions not found in crosscheck/captions; crosscheck/callouts.json is a "
                   "frozen snapshot and was left unchanged")


def snapshot():
    return {"source": "webcast auto-captions (YouTube), cue times converted to mission time",
            "generated": datetime.date.today().isoformat(),
            "note": "frozen snapshot; captions are not redistributed"}


def cues(path):
    txt = open(path, encoding="utf-8").read()
    out = []
    for block in txt.split("\n\n"):
        m = re.search(r"(\d+):(\d+):(\d+)\.(\d+) --> ", block)
        if not m:
            continue
        t0 = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
        lines = [l for l in block.split("\n")[1:] if l.strip()]
        raw = " ".join(lines)
        # word-level timestamps <00:00:01.234><c> word</c>
        words = re.findall(r"<(\d+):(\d+):(\d+)\.(\d+)><c>\s*([^<]*)</c>", raw)
        plain = re.sub(r"<[^>]+>", "", raw)
        out.append((t0, plain.lower(), [(int(a) * 3600 + int(b) * 60 + int(c) + int(d) / 1000, w.lower()) for a, b, c, d, w in words]))
    return out


def quote(text, pat, n=MAX_WORDS):
    """At most n words of the cue around the matched phrase (speaker markers removed)."""
    text = text.replace("&gt;", " ").strip()
    m = re.search(pat, text)
    spans = [(w.start(), w.end()) for w in re.finditer(r"\S+", text)]
    if not spans:
        return ""
    hit = [i for i, (a, b) in enumerate(spans) if m and a < m.end() and b > m.start()] or [0]
    lo, hi = hit[0], min(hit[-1], hit[0] + n - 1)
    while hi - lo + 1 < n and (lo > 0 or hi < len(spans) - 1):
        if lo > 0:
            lo -= 1
        if hi - lo + 1 < n and hi < len(spans) - 1:
            hi += 1
    return " ".join(text[a:b] for a, b in spans[lo:hi + 1])


def bare_shutdown(q):
    """True when the quote is only the word "shutdown" (it does not say which engine)."""
    return re.sub(r"[^a-z]", "", q.lower()) == "shutdown"


def pick(hits):
    """One callout per event: the earliest cue that starts with the host-change marker '>>'
    (a new speaker, which is how the launch control callouts appear in the captions) and has the
    keyword within its first 40 characters, not phrased as anticipation, after MIN_T. A "seco"
    candidate whose quote is only "shutdown." is never used."""
    out = {}
    for ev, hs in hits.items():
        c = [h for h in hs if h["text"].startswith("&gt;&gt;") and not h["anticipation"]
             and h["mission_t"] >= MIN_T[ev] and re.search(PATTERNS[ev], h["text"][:48])]
        c = [(h, quote(h["text"], PATTERNS[ev])) for h in c]
        if ev == "seco":
            c = [(h, q) for h, q in c if not bare_shutdown(q)]
        if c:
            best, q = min(c, key=lambda x: x[0]["mission_t"])
            out[ev] = {"mission_t": best["mission_t"], "quote": q}
    return out


def main():
    if not glob.glob(os.path.join(ROOT, "crosscheck", "captions", "*.vtt")):
        print(NO_CAPTIONS_MSG)
        return 0
    cfg = json.load(open(os.path.join(ROOT, "data", "launches.json")))
    res = {}
    for name in [n for n, c in cfg.items() if not n.startswith("_") and isinstance(c, dict)]:
        files = sorted(glob.glob(os.path.join(ROOT, "crosscheck", "captions", f"{name}.en*.vtt")))
        tj = os.path.join(ROOT, "runs", name, "telemetry.json")
        if not files or not os.path.exists(tj):
            print(name, "no captions" if not files else "no run")
            continue
        off = json.load(open(tj))["meta"]["clock_offset_s"]
        hits = {}                                       # kept in memory only, never written
        seen = set()
        for t0, plain, words in cues(files[0]):
            key = (round(t0), plain)
            if key in seen:
                continue
            seen.add(key)
            for ev, pat in PATTERNS.items():
                m = re.search(pat, plain)
                if m:
                    anticipation = bool(re.search(ANTICIPATION, plain))
                    first = m.group(0).split()[0]
                    tw = next((tw for tw, w in words if w.strip(" .,!?").startswith(first[:3])), None)
                    mt = (tw if tw is not None else t0) - off
                    if -30 <= mt <= 700:
                        hits.setdefault(ev, []).append({"mission_t": round(mt, 1), "anticipation": anticipation, "text": plain[:120]})
        res[name] = pick(hits)
    doc = {"_snapshot": snapshot()}
    doc.update(res)
    with open(os.path.join(ROOT, "crosscheck", "callouts.json"), "w") as f:
        json.dump(doc, f, indent=1)
    for n, r in res.items():
        print(n)
        for ev, h in r.items():
            print(f"   {ev:9s} T+{h['mission_t']:7.1f}  {h['quote']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

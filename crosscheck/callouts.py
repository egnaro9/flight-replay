"""Find host callouts (Max Q, MECO, staging, SECO) in webcast auto-captions (YouTube en-orig VTT).

Video time is mapped to mission time with the clock offset that flightreplay derived from the
overlay clock (runs/<name>/telemetry.json meta.clock_offset_s): mission t = video t - offset.
Auto-caption cue start times are word-level for en-orig captions; a callout is said at or shortly
after the event, so callout time is an upper bound on the event time, typically within a few s.
Usage: python crosscheck/callouts.py  -> crosscheck/callouts.json
"""
import json, os, re, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = {
    "max_q": r"\bmax(imum)? ?q\b|\bmax queue\b|\bmax cue\b",
    "meco": r"\bmeco\b|\bmeeko\b|\bmeek ?o\b|main engine cut ?off",
    "stage_sep": r"stage sep|separation confirmed|hot stag",
    "ses1": r"second stage (engine )?(start|ignition)|ses ?1\b|ses one",
    "seco": r"\bseco\b|\bsecko\b|second stage engine cut ?off|ship (engine )?cut ?off|\bshutdown\b|\bengine cut ?off",
}


ANTICIPATION = r"coming up|approaching|when we get|we expect|expect|in about|will |should |next|upcoming"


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


MIN_T = {"max_q": 30, "meco": 100, "stage_sep": 100, "ses1": 100, "seco": 400}


def pick(hits):
    """One callout per event: the earliest cue that starts with the host-change marker '>>'
    (a new speaker, which is how the launch control callouts appear in the captions) and has the
    keyword within its first 40 characters, not phrased as anticipation, after MIN_T."""
    out = {}
    for ev, hs in hits.items():
        c = [h for h in hs if h["text"].startswith("&gt;&gt;") and not h["anticipation"]
             and h["mission_t"] >= MIN_T[ev] and re.search(PATTERNS[ev], h["text"][:48])]
        if ev == "meco" and not c:
            continue
        if c:
            best = min(c, key=lambda h: h["mission_t"])
            out[ev] = {"mission_t": best["mission_t"], "text": best["text"]}
    return out


def main():
    res = {}
    for name in ("f9a", "f9b", "nrol", "old23", "ss14", "ss15"):
        files = sorted(glob.glob(os.path.join(ROOT, "crosscheck", "captions", f"{name}.en*.vtt")))
        tj = os.path.join(ROOT, "runs", name, "telemetry.json")
        if not files or not os.path.exists(tj):
            res[name] = {"status": "no captions" if not files else "no run"}
            continue
        off = json.load(open(tj))["meta"]["clock_offset_s"]
        hits = {}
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
                        hits.setdefault(ev, []).append({"mission_t": round(mt, 1), "word_timed": tw is not None,
                                                  "anticipation": anticipation, "text": plain[:120]})
        res[name] = {"caption_file": os.path.basename(files[0]), "clock_offset_s": off, "hits": hits}
    for n, r in res.items():
        r["callouts"] = pick(r.get("hits", {}))
    json.dump(res, open(os.path.join(ROOT, "crosscheck", "callouts.json"), "w"), indent=1)
    for n, r in res.items():
        print(n, r.get("status", ""))
        for ev, h in r.get("callouts", {}).items():
            if True:
                print(f"   {ev:9s} T+{h['mission_t']:7.1f}  {h['text']}")


if __name__ == "__main__":
    main()

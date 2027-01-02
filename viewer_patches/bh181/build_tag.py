"""Choose and verify Flight Replay build tags. Tags are YYYYMMDD followed by a letter."""
import datetime as dt
import glob, json, os, re
from zoneinfo import ZoneInfo

TAG_RE = re.compile(r"20\d{6}[a-z]")

def bare(tag):
    value = tag[2:] if tag.startswith("v=") else tag
    if not TAG_RE.fullmatch(value):
        raise SystemExit(f"invalid build tag: {tag!r}; expected v=YYYYMMDDx")
    return value

def next_build_tag(base, today=None, markers=None):
    with open(os.path.join(base, "api", "flights.json"), encoding="utf-8") as f:
        current = bare(json.load(f).get("build") or "")
    home = os.path.join(base, "index.html")
    if os.path.exists(home):
        with open(home, encoding="utf-8") as f:
            current = max([current] + re.findall(r"(?:hud\.js|app\.js|style\.css)\?v=(20\d{6}[a-z])", f.read()))
    used = [current]
    if markers is None:
        markers = glob.glob("/workspace/bh*-work/DEPLOYED")
    for marker in markers:
        with open(marker, encoding="utf-8") as f:
            text = f.read()
        used += re.findall(r"(?m)^(?:build|deployed|tag)[ :=].*?\b(20\d{6}[a-z])\b", text)
    latest = max(used)
    today = today or dt.datetime.now(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    if today > latest[:8]:
        return "v=" + today + "a"
    suffix = latest[-1]
    if suffix == "z":
        raise SystemExit(f"no free single-letter build tag after {latest}")
    return "v=" + latest[:8] + chr(ord(suffix) + 1)

def consistency_errors(tree, expected=None, require_summary=False):
    errors = []
    with open(os.path.join(tree, "api", "flights.json"), encoding="utf-8") as f:
        build = json.load(f).get("build") or ""
    if not TAG_RE.fullmatch(build):
        errors.append(f"invalid API build {build!r}")
    if expected is not None and build != bare(expected):
        errors.append(f"API build {build!r} differs from expected {bare(expected)!r}")
    with open(os.path.join(tree, "index.html"), encoding="utf-8") as f:
        tags = set(re.findall(r"(?:hud\.js|app\.js|style\.css)\?v=(20\d{6}[a-z]+)", f.read()))
    if tags != {build}:
        errors.append(f"index.html tags {sorted(tags)} differ from API build {build!r}")
    summary = os.path.join(tree, "api", "summary.json")
    if require_summary:
        if not os.path.exists(summary):
            errors.append("api/summary.json missing")
        else:
            with open(summary, encoding="utf-8") as f:
                sb = json.load(f).get("build")
            if sb != build:
                errors.append(f"summary build {sb!r} differs from API build {build!r}")
    return errors

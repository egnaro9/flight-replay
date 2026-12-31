#!/usr/bin/env python3
"""Generate Flight Replay static statistics, summary JSON and content-based sitemap.
Staging never changes the committed manifest. Run with --help for usage.
"""
import argparse, datetime as dt, glob, hashlib, html, json, os, posixpath, re, subprocess, sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

BASE_URL = "https://flightreplay.org"
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
TZ = ZoneInfo("America/New_York")
HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("FR_SEO_STATE", str(HERE) if str(HERE).startswith("/workspace/flight-replay-archive/") else "/workspace/flight-replay-archive/seo"))
MANIFEST = STATE / "lastmod_manifest.json"
KEY = "0b161ec8a737edbe715b715d3d2864c5"
BEGIN = "<!-- FR-SEO-SUMMARY:BEGIN -->"
END = "<!-- FR-SEO-SUMMARY:END -->"
BLOCK = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)
ET.register_namespace("", NS)

def matches_live(live, local, rel):
    """Allow only Cloudflare's optional Web Analytics script injected into HTML responses."""
    if live == local:
        return True
    if not rel.endswith(".html"):
        return False
    kept = []
    removed = 0
    for line in live.splitlines(keepends=True):
        stripped = line.strip()
        if (stripped.startswith(b'<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js/')
                and b"data-cf-beacon=" in stripped
                and stripped.endswith(b"</" + b"script>")
                and stripped.count(b"<script") == 1):
            removed += 1
            continue
        kept.append(line)
    return removed > 0 and b"".join(kept).rstrip(b"\n") == local.rstrip(b"\n")

def now():
    return dt.datetime.now(TZ)

def read_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))

def write_text(p, text):
    p = Path(p)
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".seo-tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"

def save_json(p, obj):
    write_text(p, dump(obj))

def clean(s):
    return str(s).replace("\u2014", "-").replace("\u2013", "-")

class LocalTree:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.cache = {}
    def exists(self, rel):
        return (self.root / rel).is_file()
    def read(self, rel):
        if rel not in self.cache:
            self.cache[rel] = (self.root / rel).read_text(encoding="utf-8")
        return self.cache[rel]
    def files(self):
        out = []
        for root, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in ("vendor", "functions", ".git")]
            for f in files:
                out.append(str((Path(root) / f).relative_to(self.root)))
        return sorted(out)
    def children(self, rel):
        p = self.root / rel
        return sorted(str(x.relative_to(self.root)) for x in p.iterdir() if x.is_file()) if p.is_dir() else []

class GitTree:
    """Read a historical published site without checking it out."""
    def __init__(self, repo, commit):
        self.repo = repo
        raw = subprocess.check_output(["git", "-C", repo, "ls-tree", "-r", "-z", commit, "--", "site"])
        self.blobs = {}
        for item in raw.split(b"\0"):
            if not item:
                continue
            meta, path = item.split(b"\t", 1)
            path = path.decode()
            if path.startswith("site/"):
                self.blobs[path[5:]] = meta.split()[2].decode()
        self.cache = {}
        self.proc = None
    def exists(self, rel):
        return rel in self.blobs
    def read(self, rel):
        if rel not in self.cache:
            if self.proc is None:
                self.proc = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.proc.stdin.write((self.blobs[rel] + "\n").encode())
            self.proc.stdin.flush()
            header = self.proc.stdout.readline().split()
            size = int(header[2])
            data = self.proc.stdout.read(size)
            self.proc.stdout.read(1)
            self.cache[rel] = data.decode("utf-8")
        return self.cache[rel]
    def files(self):
        return sorted(p for p in self.blobs if not p.startswith(("vendor/", "functions/")))
    def children(self, rel):
        prefix = rel.rstrip("/") + "/"
        return sorted(p for p in self.blobs if p.startswith(prefix) and "/" not in p[len(prefix):])
    def close(self):
        if self.proc:
            self.proc.stdin.close()
            self.proc.wait()
            self.proc.stdout.close()

def parse_sitemap(text):
    root = ET.fromstring(text)
    if root.tag != "{%s}urlset" % NS:
        raise ValueError("invalid sitemap root")
    out = {}
    for u in root:
        loc = u.findtext("{%s}loc" % NS)
        last = u.findtext("{%s}lastmod" % NS)
        if not loc or loc in out:
            raise ValueError("missing or duplicate sitemap URL: %s" % loc)
        out[loc] = last
    return out

def url_path(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != "flightreplay.org" or p.query or p.fragment:
        raise ValueError("unexpected sitemap URL: " + url)
    rel = unquote(p.path).lstrip("/")
    if ".." in rel.split("/"):
        raise ValueError("invalid sitemap path: " + url)
    return rel + "index.html" if not rel or rel.endswith("/") else rel

class PageInfo(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.canonical = None
        self.redirect = False
        self.noindex = False
        self.assets = []
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            if (a.get("http-equiv") or "").lower() == "refresh":
                self.redirect = True
            if (a.get("name") or "").lower() == "robots" and "noindex" in (a.get("content") or "").lower():
                self.noindex = True
        if tag == "link":
            rel = (a.get("rel") or "").lower().split()
            if "canonical" in rel:
                self.canonical = a.get("href")
            if "stylesheet" in rel or "modulepreload" in rel:
                self.assets.append(a.get("href") or "")
        if tag == "script" and a.get("src"):
            self.assets.append(a["src"])

def discover(t):
    old = parse_sitemap(t.read("sitemap.xml")) if t.exists("sitemap.xml") else {}
    urls = list(old)
    redirects = set()
    if t.exists("_redirects"):
        for line in t.read("_redirects").splitlines():
            parts = line.split()
            if len(parts) >= 2 and not parts[0].startswith("#"):
                redirects.add(BASE_URL + parts[0])
    def excluded(u):
        if u in redirects:
            return True
        p = url_path(u)
        if p in ("404.html",):
            return True
        if p.endswith(".html") and t.exists(p):
            info = PageInfo(t.read(p))
            if info.redirect or info.noindex or (info.canonical and info.canonical != u):
                return True
        return False
    for p in t.files():
        if p == "index.html":
            u = BASE_URL + "/"
        elif p.endswith("/index.html"):
            u = BASE_URL + "/" + p[:-len("index.html")]
        elif p.endswith(".html") or p == "llms.txt":
            u = BASE_URL + "/" + p
        else:
            continue
        if u not in urls and not excluded(u):
            urls.append(u)
    if t.exists("data/index.json"):
        for e in json.loads(t.read("data/index.json")):
            u = BASE_URL + "/flights/" + e["name"] + "/"
            if not t.exists(url_path(u)):
                raise ValueError("flight has no report page: " + e["name"])
            if u not in urls:
                urls.append(u)
    urls = [u for u in urls if not excluded(u)]
    missing = [u for u in urls if not t.exists(url_path(u))]
    if missing:
        raise ValueError("sitemap files missing: " + ", ".join(missing[:20]))
    return urls

def normalize(text):
    text = re.sub(r"([?&]v=)20\d{6}[a-z]+\b", r"\1BUILD", text)
    text = re.sub(r"(<time\b[^>]*\bdata-seo-build\b[^>]*>).*?(</time>)", r"<time data-seo-build>BUILD</time>", text)
    text = re.sub(r"(?m)^Site build date: .*$", "Site build date: BUILD", text)
    return re.sub(r"\s+", " ", text).strip()

BASELINE_KEYS = {"family_baseline_n", "incomplete", "uninformative", "n_event_compared", "baseline", "in_baseline"}

class Hasher:
    def __init__(self, t):
        self.t = t
        self.file_cache = {}
        self.dep_cache = {}
        self.index = json.loads(t.read("data/index.json")) if t.exists("data/index.json") else []
        self.by_name = {e["name"]: e for e in self.index}
    def file_hash(self, p):
        if p in self.file_cache:
            return self.file_cache[p]
        t = self.t
        if not t.exists(p):
            value = "missing"
        else:
            text = t.read(p)
            if p.endswith(".json"):
                try:
                    obj = json.loads(text)
                    if isinstance(obj, dict):
                        obj = dict(obj)
                        obj.pop("build", None)
                        obj.pop("generated_at", None)
                        if isinstance(obj.get("anomalies"), dict):
                            an = {k: v for k, v in obj["anomalies"].items() if k not in BASELINE_KEYS}
                            obj["anomalies"] = an
                    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                except ValueError:
                    pass
            text = re.sub(r"Family baseline size: <strong>N=\d+</strong>", "Family baseline size: <strong>N=N</strong>", text)
            text = normalize(text)
            value = hashlib.sha256(text.encode()).hexdigest()
        self.file_cache[p] = value
        return value
    def resolve(self, source, ref):
        if not ref or ref.startswith(("data:", "#", "mailto:")):
            return None
        p = urlsplit(ref)
        if p.netloc and p.netloc != "flightreplay.org":
            return None
        if p.scheme and p.scheme not in ("http", "https"):
            return None
        path = unquote(p.path)
        rel = path.lstrip("/") if path.startswith("/") else posixpath.join(posixpath.dirname(source), path)
        rel = posixpath.normpath(rel)
        if rel.startswith(("../", "vendor/", "assets/")) or rel == "..":
            return None
        return rel if self.t.exists(rel) else None
    def deps(self, p):
        t = self.t
        seen = set()
        todo = []
        if p.endswith(".html"):
            todo = list(PageInfo(t.read(p)).assets)
            todo = [x for x in (self.resolve(p, r) for r in todo) if x]
        queue = [(p, todo)]
        while queue:
            source, refs = queue.pop()
            for ref in refs:
                if ref in seen:
                    continue
                seen.add(ref)
                if ref.endswith(".js"):
                    text = t.read(ref)
                    found = re.findall(r'''(?:\bfrom\s*|\bimport\s*\(?\s*)["']([^"']+\.js(?:\?[^"']*)?)["']''', text)
                    children = [x for x in (self.resolve(ref, r) for r in found) if x]
                    queue.append((ref, children))
        return sorted(seen)
    def hash(self, u):
        t = self.t
        p = url_path(u)
        parts = [p]
        path = urlsplit(u).path
        m = re.fullmatch(r"/flights/([^/]+)/", path)
        if m:
            slug = unquote(m.group(1))
            e = self.by_name.get(slug)
            parts.append("data/" + (e["file"] if e else slug + ".json"))
            for extra in ("data/" + slug + ".insights.json", "data/" + slug + "_catch.json"):
                if t.exists(extra):
                    parts.append(extra)
            parts.extend(x for x in t.children("flights/" + slug) if x.endswith((".csv", ".json")))
        elif path in ("/", "/compare/", "/sandbox/", "/sim/"):
            parts.extend(self.deps(p))
            # Interactive pages render the catalog through JavaScript.
            if t.exists("data/index.json"):
                parts.append("data/index.json")
        h = hashlib.sha256()
        for part in dict.fromkeys(parts):
            h.update((part + "\0" + self.file_hash(part) + "\0").encode())
        return h.hexdigest()

def parse_time(value):
    if not value:
        raise ValueError("missing flight launch date")
    d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)

def summary(root):
    root = Path(root)
    api = read_json(root / "api/flights.json")
    index = read_json(root / "data/index.json")
    ap = {e["id"]: e for e in api["flights"]}
    if len(ap) != len(api["flights"]):
        raise ValueError("duplicate API flight ids")
    names = [e["name"] for e in index]
    if len(set(names)) != len(names) or not set(ap).issubset(names):
        raise ValueError("API and index flight ids disagree")
    counts = Counter()
    flights = []
    for e in index:
        name = e["name"]
        meta = read_json(root / "data" / e["file"]).get("meta", {})
        a = ap.get(name)
        if a is not None:
            prov = a.get("provenance")
            if not prov:
                raise ValueError("missing provenance: " + name)
        elif meta.get("data_source_type") == "nasa_flight_report":
            prov = "nasa_shuttle_planned" if meta.get("planned_trajectory") and e.get("family") == "shuttle" else "nasa_flight_report"
        else:
            raise ValueError("unknown provenance: " + name)
        counts[prov] += 1
        launched = (a or {}).get("launch_utc") or e.get("launch_utc") or meta.get("launch_utc") or (a or {}).get("date")
        flights.append((parse_time(launched), name, a, e, meta))
    if not flights:
        raise ValueError("empty flight catalog")
    latest_time, name, a, e, meta = max(flights, key=lambda x: (x[0], x[1]))
    build = api.get("build") or ""
    if not re.fullmatch(r"20\d{6}[a-z]+", build):
        raise ValueError("cannot determine build from api/flights.json: " + str(build))
    build_date = dt.datetime.strptime(build[:8], "%Y%m%d").date().isoformat()
    webcast = sum(1 for a in ap.values() if a.get("provenance") == "public_webcast_ocr")
    result = {
        "total": len(index),
        "counts_by_provenance": dict(sorted(counts.items())),
        "webcast_read": webcast,
        "nasa_flight_report": counts.get("nasa_flight_report", 0),
        "shuttle_planned": counts.get("nasa_shuttle_planned", 0),
        "latest_flight": {
            "id": name,
            "name": clean((a or {}).get("name") or e.get("title") or meta.get("title") or name),
            "date": latest_time.date().isoformat(),
            "launch_utc": latest_time.isoformat().replace("+00:00", "Z")
        },
        "build": build,
    }
    previous = read_json(root / "api/summary.json", {})
    if previous.get("updated_at") and {k: v for k, v in previous.items() if k != "updated_at"} == result:
        updated = previous["updated_at"]
    else:
        updated = now().isoformat(timespec="seconds")
    result["updated_at"] = updated
    return result

CLIENT_JS = r"""(function () {
  "use strict";
  if (location.protocol === "file:") return;
  var nodes = document.querySelectorAll("[data-seo-summary]");
  if (!nodes.length || !window.fetch) return;
  fetch("/api/summary.json", {cache: "no-cache"}).then(function (r) {
    if (!r.ok) throw new Error("summary unavailable");
    return r.json();
  }).then(function (s) {
    if (!s || typeof s.total !== "number" || !s.latest_flight) return;
    var l = s.latest_flight;
    nodes.forEach(function (n) {
      var text = document.createDocumentFragment();
      function span(value, cls) {
        var e = document.createElement("span");
        e.textContent = value;
        if (cls) e.className = cls;
        return e;
      }
      var count = document.createElement("strong");
      count.dataset.seoTotal = "1";
      count.textContent = s.total + " flights";
      text.appendChild(count);
      text.appendChild(document.createTextNode(": " + s.webcast_read + " webcast-read flights, " + s.nasa_flight_report + " NASA flight-report replays and " + s.shuttle_planned + " Space Shuttle planned-ascent replays. Latest flight: "));
      var a = document.createElement("a");
      a.href = "/flights/" + encodeURIComponent(l.id) + "/";
      a.style.color = "inherit";
      a.textContent = l.name;
      text.appendChild(a);
      text.appendChild(document.createTextNode(" on " + l.date + " UTC. Site build date: "));
      var time = document.createElement("time");
      var b = String(s.build || "");
      var date = b.slice(0, 4) + "-" + b.slice(4, 6) + "-" + b.slice(6, 8);
      time.setAttribute("data-seo-build", "");
      time.textContent = date;
      text.appendChild(time);
      text.appendChild(document.createTextNode("."));
      var p = n.querySelector("[data-seo-text]");
      if (p) { p.textContent = ""; p.appendChild(text); }
    });
  }).catch(function () { /* Keep the statistics already present in the HTML. */ });
})();
"""

def render_html(s, ident):
    e = lambda x: html.escape(clean(x), quote=True)
    l = s["latest_flight"]
    b = s["build"]
    date = b[:4] + "-" + b[4:6] + "-" + b[6:8]
    return (
        BEGIN + '<section id="' + ident + '" data-seo-summary aria-label="Catalog summary" style="font-size:13px;line-height:1.5;padding:8px 4px;">'
        '<p data-seo-text style="margin:0;"><strong data-seo-total="1">' + str(s["total"]) + " flights</strong>: "
        + str(s["webcast_read"]) + " webcast-read flights, " + str(s["nasa_flight_report"]) + " NASA flight-report replays and "
        + str(s["shuttle_planned"]) + " Space Shuttle planned-ascent replays. Latest flight: "
        + '<a style="color:inherit" href="/flights/' + e(l["id"]) + '/">' + e(l["name"]) + "</a> on "
        + l["date"] + ' UTC. Site build date: <time data-seo-build>' + date + "</time>.</p></section>" + END
    )

def update_static(root):
    root = Path(root)
    s = summary(root)
    save_json(root / "api/summary.json", s)
    total = s["total"]
    w, n, sh = s["webcast_read"], s["nasa_flight_report"], s["shuttle_planned"]
    home_p = root / "index.html"
    home = home_p.read_text(encoding="utf-8")

    # Remove only blocks generated by this script, then reinsert.
    def remove(text):
        return re.sub(r"<!-- FR-SEO-([A-Z]+) -->.*?<!-- /FR-SEO-\1 -->", "", text, flags=re.S)
    home = remove(home)
    block = render_html(s, "home-catalog-summary")
    anchor = '<div id="sky-pop"'
    pos = home.index(anchor)
    more = home.index('<div id="more-pop"')
    close = home.rfind("</div>", more, pos)
    if close < 0:
        raise ValueError("cannot locate home More panel")
    home = home[:close] + "<!-- FR-SEO-HOME -->" + block + "<!-- /FR-SEO-HOME -->" + home[close:]
    home = re.sub(r"(<title>Flight Replay: Open Launch Telemetry &amp;? 3D Replays, |<title>Flight Replay: Open Launch Telemetry & 3D Replays, )\d+( Flights</title>)",
                  lambda m: m.group(1) + str(total) + m.group(2), home)
    home = re.sub(r'(3D Replays, )\d+( Flights")', lambda m: m.group(1) + str(total) + m.group(2), home)

    # Synchronize counts in the existing homepage metadata.
    head, sep, rest = home.partition("</head>")
    head = re.sub(r"\b\d+ webcast-read flights", str(w) + " webcast-read flights", head)
    head = re.sub(r"\b\d+ NASA flight-report replays", str(n) + " NASA flight-report replays", head)
    head = re.sub(r"\b\d+ NASA Space Shuttle planned-ascent replays", str(sh) + " NASA Space Shuttle planned-ascent replays", head)
    head = re.sub(r"\(\d+ flights \+ \d+ Space Shuttle planned trajectories\)", "(" + str(total - sh) + " flights + " + str(sh) + " Space Shuttle planned trajectories)", head)
    head = re.sub(r"\b\d+ flights plus \d+ Space Shuttle planned trajectories", str(total - sh) + " flights plus " + str(sh) + " Space Shuttle planned trajectories", head)
    client = '<!-- FR-SEO-CLIENT --><link rel="alternate" type="application/json" title="Flight Replay catalog summary" href="/api/summary.json"><script defer src="/seo_summary.js?v=' + s["build"] + '"></script><!-- /FR-SEO-CLIENT -->'
    home = head + client + sep + rest

    # Surface the summary when JavaScript is disabled by revealing the More panel.
    fallback = """<!-- FR-SEO-NOJS --><noscript><style>
#loading{display:none!important}
#more-pop[hidden]{display:block!important;position:fixed;z-index:10000;left:16px;right:16px;top:16px;max-width:640px;background:#111820;color:#fff;padding:16px}
</style></noscript><!-- /FR-SEO-NOJS -->"""
    home = home.replace("</head>", fallback + "</head>", 1)
    write_text(home_p, home)

    cat_p = root / "flights/index.html"
    cat = remove(cat_p.read_text(encoding="utf-8"))
    index = read_json(root / "data/index.json")
    families = Counter(e.get("family") for e in index)
    cat = re.sub(r"\b\d+ webcast-read launch telemetry replays", str(w) + " webcast-read launch telemetry replays", cat)
    cat = re.sub(r"\b\d+ NASA flight-report replays", str(n) + " NASA flight-report replays", cat)
    cat = re.sub(r"\b\d+ NASA Space Shuttle planned-ascent replays", str(sh) + " NASA Space Shuttle planned-ascent replays", cat)
    cat = re.sub(r"\b\d+ flights total\.", str(total) + " flights total.", cat)
    cat = re.sub(r'(<div class="lbl">Webcast Reports</div><div class="val">)\d+(</div><div class="note">)Plus \d+ NASA in 3D \(\d+ total\)',
                 lambda m: m.group(1) + str(w) + m.group(2) + "Plus " + str(n + sh) + " NASA in 3D (" + str(total) + " total)", cat)
    cat = re.sub(r'(<span id="catalog-count"[^>]*>Showing )\d+( of )\d+( flights</span>)',
                 lambda m: m.group(1) + str(total) + m.group(2) + str(total) + m.group(3), cat)
    for label, fam in [("Starship", "starship"), ("Falcon 9", "falcon"), ("Rocket Lab Electron", "electron")]:
        cat = re.sub(r'(<div class="lbl">' + re.escape(label) + r'</div><div class="val">)\d+(</div>)',
                     lambda m, fam=fam: m.group(1) + str(families.get(fam, 0)) + m.group(2), cat)
    match = re.search(r'<h1>Launch Telemetry Catalog</h1>', cat)
    if not match:
        raise ValueError("catalog heading missing")
    # Place after the introductory paragraph within the catalog hero.
    hero_end = cat.find("</section>", match.end())
    if hero_end < 0:
        raise ValueError("catalog hero missing")
    cat = cat[:hero_end] + "<!-- FR-SEO-CATALOG -->" + render_html(s, "catalog-summary") + "<!-- /FR-SEO-CATALOG -->" + cat[hero_end:]
    cat = cat.replace("</head>", client + "</head>", 1)
    write_text(cat_p, cat)

    lm_p = root / "llms.txt"
    lm = remove(lm_p.read_text(encoding="utf-8"))
    l = s["latest_flight"]
    b = s["build"]
    date = b[:4] + "-" + b[4:6] + "-" + b[6:8]
    text = ("## Current catalog summary\n\n"
            + "Flight Replay currently has " + str(total) + " flights: " + str(w) + " webcast-read flights, "
            + str(n) + " NASA flight-report replays and " + str(sh) + " Space Shuttle planned-ascent replays.\n"
            + "Latest flight: " + clean(l["name"]) + " on " + l["date"] + " UTC. " + BASE_URL + "/flights/" + l["id"] + "/\n"
            + "Site build date: " + date + "\n"
            + "Catalog summary JSON: " + BASE_URL + "/api/summary.json\n\n")
    if "## Key Links" not in lm:
        raise ValueError("llms.txt Key Links missing")
    lm = lm.replace("## Key Links", "<!-- FR-SEO-LLMS -->" + text + "<!-- /FR-SEO-LLMS -->## Key Links", 1)
    write_text(lm_p, lm)
    write_text(root / "seo_summary.js", CLIENT_JS)
    return s

HEADER_BEGIN = "# BEGIN Flight Replay SEO cache rules"
HEADER_END = "# END Flight Replay SEO cache rules"

def update_headers(root):
    p = Path(root) / "_headers"
    text = p.read_text(encoding="utf-8")
    text = re.sub(r"\n*" + re.escape(HEADER_BEGIN) + r".*?" + re.escape(HEADER_END) + r"\n?", "\n", text, flags=re.S).rstrip() + "\n"
    paths = ["/", "/flights/", "/sitemap.xml", "/llms.txt", "/data/index.json", "/api/*.json"]
    # Avoid duplicate Cache-Control values: Cloudflare combines matching rules.
    existing = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith((" ", "\t", "#"))]
    lines = [HEADER_BEGIN]
    for path in paths:
        if path not in existing:
            lines.extend([path, "  Cache-Control: public, max-age=0, must-revalidate", ""])
    lines.append(HEADER_END)
    write_text(p, text + "\n" + "\n".join(lines) + "\n")

def deployed_trees():
    out = []
    for p in glob.glob("/workspace/bh*-work/DEPLOYED"):
        m = re.search(r"/bh(\d+)-work/", p)
        if not m:
            continue
        info = dict(line.strip().split("=", 1) for line in Path(p).read_text().splitlines() if "=" in line)
        tree = Path(info.get("tree") or Path(p).parent / "stage_site")
        if tree.is_dir():
            date = dt.datetime.fromtimestamp(Path(p).stat().st_mtime, TZ).date().isoformat()
            out.append((int(m.group(1)), date, tree))
    return sorted(out, key=lambda x: x[0])

def bootstrap(base):
    """Initialize from the previously deployed tree and available published history."""
    base = Path(base).resolve()
    t = LocalTree(base)
    old = parse_sitemap(t.read("sitemap.xml"))
    h = Hasher(t)
    entries = {}
    for u, date in old.items():
        if t.exists(url_path(u)):
            entries[u] = {"hash": h.hash(u), "lastmod": date}

    def build_of(tree):
        if tree.exists("api/flights.json"):
            b = json.loads(tree.read("api/flights.json")).get("build")
            if b:
                return b
        if tree.exists("index.html"):
            m = re.search(r"\?v=(20\d{6}[a-z]+)", tree.read("index.html"))
            if m:
                return m.group(1)
        return ""

    current_build = build_of(t)
    records = []

    def collect(tree, date, order, label):
        build = build_of(tree)
        if current_build and build and build > current_build:
            return
        hh = Hasher(tree)
        hashes = {}
        for u in entries:
            if tree.exists(url_path(u)):
                hashes[u] = hh.hash(u)
        # Prefer the deployment date. A build tag also identifies the day of that build.
        if re.fullmatch(r"20\d{6}[a-z]+", build or ""):
            date = dt.datetime.strptime(build[:8], "%Y%m%d").date().isoformat()
        records.append({"build": build, "date": date, "order": order, "label": label, "hashes": hashes})
        print("history:", label, build, date, file=sys.stderr, flush=True)

    repo = "/workspace/bh146-publish/repo"
    if Path(repo, ".git").exists():
        log = subprocess.check_output(["git", "-C", repo, "log", "--reverse", "--format=%H %cI", "--", "site"], text=True)
        for i, line in enumerate(log.splitlines()):
            commit, stamp = line.split()
            date = dt.datetime.fromisoformat(stamp).astimezone(TZ).date().isoformat()
            g = GitTree(repo, commit)
            try:
                collect(g, date, 10000 + i, commit[:7])
            finally:
                g.close()

    for n, date, tree in deployed_trees():
        collect(LocalTree(tree), date, n, "bh" + str(n))

    records.sort(key=lambda r: (r["build"], r["order"]))
    final = {u: e["hash"] for u, e in entries.items()}
    records.append({"build": current_build, "date": (current_build[:4] + "-" + current_build[4:6] + "-" + current_build[6:8]) if current_build else now().date().isoformat(),
                    "order": 99999, "label": "base", "hashes": final})

    for u, entry in entries.items():
        previous = None
        seen_snapshot = False
        changed = None
        for r in records:
            value = r["hashes"].get(u)
            if value is not None:
                if previous is not None and value != previous:
                    changed = r["date"]
                elif previous is None and seen_snapshot:
                    changed = r["date"]
                previous = value
            seen_snapshot = True
        if changed and (not entry["lastmod"] or changed > entry["lastmod"][:10]):
            entry["lastmod"] = changed
    return {"version": 1, "build": current_build, "urls": entries}

def calculate(root, previous, reuse_staged=False):
    t = LocalTree(root)
    urls = discover(t)
    h = Hasher(t)
    prev = (previous or {}).get("urls", {})
    staged = parse_sitemap(t.read("sitemap.xml")) if t.exists("sitemap.xml") else {}
    today = now().date().isoformat()
    entries = {}
    for u in urls:
        value = h.hash(u)
        p = prev.get(u)
        if p and p.get("hash") == value:
            date = p["lastmod"]
        elif reuse_staged and staged.get(u):
            date = staged[u]
        else:
            date = today
        if not isinstance(date, str):
            raise ValueError("missing lastmod: " + u)
        # W3C date or full datetime with timezone.
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            dt.date.fromisoformat(date)
        else:
            parsed = dt.datetime.fromisoformat(date.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("lastmod datetime needs a timezone: " + u)
        entries[u] = {"hash": value, "lastmod": date}
    build = read_json(Path(root) / "api/flights.json", {}).get("build")
    return {"version": 1, "build": build, "urls": entries}

def render_sitemap(manifest):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="%s">' % NS]
    for u, e in manifest["urls"].items():
        lines.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (html.escape(u, quote=False), e["lastmod"]))
    lines.append("</urlset>")
    text = "\n".join(lines) + "\n"
    parse_sitemap(text)
    return text

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree", nargs="?")
    ap.add_argument("--base", help="Previously deployed tree, used only to initialize the manifest")
    ap.add_argument("--bootstrap", action="store_true", help="Initialize manifest from tree and its published history")
    a = ap.parse_args()
    import fcntl
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".seo.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if a.bootstrap:
            if not a.tree:
                ap.error("tree required")
            if MANIFEST.exists():
                raise SystemExit("manifest already exists; refusing to overwrite it")
            m = bootstrap(a.tree)
            save_json(MANIFEST, m)
            print("initialized baseline manifest:", len(m["urls"]), "URLs")
            return
        if not a.tree:
            ap.error("tree required")
        root = Path(a.tree).resolve()
        if not MANIFEST.exists():
            if not a.base:
                base = [x for x in deployed_trees() if x[2].resolve() != root]
                if not base:
                    raise SystemExit("no manifest; pass --base with the previously deployed tree")
                a.base = str(base[-1][2])
            save_json(MANIFEST, bootstrap(a.base))
        previous = read_json(MANIFEST)
        s = update_static(root)
        update_headers(root)
        m = calculate(root, previous)
        write_text(root / "sitemap.xml", render_sitemap(m))
        save_json(str(root) + ".seo_manifest.json", m)
        old = previous["urls"]
        changed = [u for u, e in m["urls"].items() if old.get(u) != e]
        print("SEO generated: %d flights, %d sitemap URLs, %d entries differ from previous manifest" % (s["total"], len(m["urls"]), len(changed)))

if __name__ == "__main__":
    main()

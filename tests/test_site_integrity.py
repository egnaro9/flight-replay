"""Site integrity, cache-busting (R-03), Sim physics (R-01/R-02), and critic-rerun regression tests."""
from decimal import Decimal, ROUND_HALF_UP
import csv
import io
import json
import os
from pathlib import Path
import re
import sys
import subprocess

REPO_ROOT = Path(__file__).resolve().parent.parent
# F-32: the deployed site is committed as one tree in site/, and scripts/build_site.py builds it into site_build/.
# CI builds first, so the page tests run against the build output; otherwise they read the committed tree.
_BUILT = REPO_ROOT / "site_build"
_DEFAULT_SITE = _BUILT if (_BUILT / "index.html").is_file() else REPO_ROOT / "site"
SITE_DIR = Path(os.environ.get("FLIGHTREPLAY_SITE_DIR", str(_DEFAULT_SITE)))


def round_half_up(val: float, digits: int = 1) -> float:
    q = Decimal("1") if digits == 0 else Decimal("1." + "0" * digits)
    return float(Decimal(str(val)).quantize(q, rounding=ROUND_HALF_UP))


def test_rounding_half_up_39_55():
    assert round_half_up(39.55, 1) == 39.6
    assert round_half_up(40.16, 1) == 40.2


API_REQUIRED_FIELDS = {
    "anomalies_status", "baseline_n", "csv_url", "date", "duration_s", "ending", "family",
    "high_confidence_flags", "id", "json_url", "launch_site", "launch_utc", "launch_utc_display",
    "launch_utc_precision", "milestones", "name", "peak_altitude_km", "peak_speed_kmh",
    "profile_differences_low_conf", "provenance", "provider", "report_url", "site_region",
    "source_channel", "source_proof", "source_proof_score", "vehicle", "verification_label",
    "verification_status", "viewer_url", "year", "youtube_video_id",
}
API_OPTIONAL_FIELDS = {
    "final_orbit", "official_source", "partial_gaps", "partial_note", "partial_replay",
    "ship_catch", "source_video_url", "x_broadcast_id",
}


def is_redirect_stub(text: str) -> bool:
    """A page that only forwards an old URL to its canonical page."""
    return '<meta http-equiv="refresh"' in text


def test_api_flights_uniform_schema():
    api = json.loads((SITE_DIR / "api" / "flights.json").read_text())
    assert api["schema_version"] == "2.0"
    assert api.get("generated_at")
    flights = api["flights"]
    assert len(flights) == api["count"] == 430
    ids = [fl["id"] for fl in flights]
    assert len(ids) == len(set(ids))
    report_ids = {
        p.parent.name for p in (SITE_DIR / "flights").glob("*/index.html")
        if not is_redirect_stub(p.read_text(encoding="utf-8", errors="ignore"))
    }
    catalog_names = {f["name"] for f in json.loads((SITE_DIR / "data" / "index.json").read_text())}
    assert set(ids) <= report_ids
    assert report_ids == catalog_names
    catalog = {f["name"]: f for f in json.loads((SITE_DIR / "data" / "index.json").read_text())}
    endings = json.loads((SITE_DIR / "data" / "endings.json").read_text())
    for fl in flights:
        fid = fl["id"]
        keys = set(fl)
        assert API_REQUIRED_FIELDS <= keys, f"{fid}: missing fields {sorted(API_REQUIRED_FIELDS - keys)}"
        assert keys <= API_REQUIRED_FIELDS | API_OPTIONAL_FIELDS, f"{fid}: unknown fields {sorted(keys - API_REQUIRED_FIELDS - API_OPTIONAL_FIELDS)}"
        assert fid in catalog
        assert fl["verification_status"] in ("verified", "not_fully_assessed", "flagged", "partial_replay")
        assert fl["verification_status"] == catalog[fid]["verification_status"], fid
        assert fl["provenance"] == "public_webcast_ocr"
        assert "data_source_type" not in json.loads((SITE_DIR / "data" / catalog[fid]["file"]).read_text())["meta"], fid
        partial = fl["verification_status"] == "partial_replay"
        assert bool(fl.get("partial_replay")) == partial, fid
        if partial:
            assert fl["partial_replay"] is True
            assert isinstance(fl.get("partial_note"), str) and fl["partial_note"].strip(), fid
        else:
            assert not ({"partial_replay", "partial_note", "partial_gaps"} & keys), fid
        if "partial_gaps" in fl:
            assert isinstance(fl["partial_gaps"], list) and fl["partial_gaps"], fid
            for gap in fl["partial_gaps"]:
                assert isinstance(gap, dict) and gap.get("label"), fid
                assert gap["t_start"] >= 0, fid
                if gap["t_end"] is None:
                    # An open ended cutoff means the source clip ended; no later data is inferred.
                    assert gap.get("kind") == "cutoff", fid
                else:
                    assert gap["t_start"] <= gap["t_end"], fid
        assert fl["ending"] == endings.get(fid), fid
        if "final_orbit" in fl:
            orbit = fl["final_orbit"]
            assert isinstance(orbit, dict) and isinstance(orbit.get("confirmed"), bool), fid
            if orbit["confirmed"]:
                assert orbit.get("source") and orbit.get("object_id"), fid
                assert orbit["apogee_km"] >= orbit["perigee_km"], fid
            else:
                assert isinstance(orbit.get("summary"), str) and orbit["summary"].strip(), fid
                assert "apogee_km" not in orbit and "perigee_km" not in orbit, fid
        if fl.get("ship_catch") is not None:
            catch = fl["ship_catch"]
            assert fid == "ss16" and isinstance(catch, dict), fid
            assert catch["segment"] == "ship_reentry_catch", fid
            assert (SITE_DIR / "data" / "ss16_catch.json").is_file()
        if "official_source" in fl:
            assert isinstance(fl["official_source"], bool), fid
        assert ("source_video_url" in fl) == ("x_broadcast_id" in fl), fid
        if "source_video_url" in fl:
            assert fl["source_video_url"].startswith("https://"), fid
            assert fl["x_broadcast_id"] in fl["source_video_url"], fid
        for key, suffix in (("csv_url", f"/flights/{fid}/telemetry.csv"),
                            ("report_url", f"/flights/{fid}/"),
                            ("json_url", "/data/" + catalog[fid]["file"])):
            assert fl[key].endswith(suffix), (fid, key, fl[key])
        if fl["family"] in ("electron", "newglenn"):
            assert fl["verification_status"] != "verified", f"1-flight family marked verified: {fl['id']}"
        for m in fl["milestones"].values():
            assert not (isinstance(m, dict) and m.get("tag") == "exact"), f"exact tag left in {fl['id']}"


def test_viewer_catalog_sources_and_endings():
    catalog = json.loads((SITE_DIR / "data" / "index.json").read_text())
    endings = json.loads((SITE_DIR / "data" / "endings.json").read_text())
    assert len(catalog) == 489
    names = [f["name"] for f in catalog]
    assert len(set(names)) == len(names)
    counts = {"webcast": 0, "nasa_flight_report": 0, "shuttle": 0}
    for f in catalog:
        meta = json.loads((SITE_DIR / "data" / f["file"]).read_text())["meta"]
        source = meta.get("data_source_type")
        if f["family"] == "shuttle":
            assert source == "nasa_flight_report", f["name"]
            counts["shuttle"] += 1
        elif source is None:
            counts["webcast"] += 1
        else:
            assert source == "nasa_flight_report", f["name"]
            counts[source] += 1
    assert counts == {"webcast": 430, "nasa_flight_report": 34, "shuttle": 25}
    shuttle = {f["name"] for f in catalog if f["family"] == "shuttle"}
    assert set(endings) == set(names) - shuttle
    for name, ending in endings.items():
        assert ending["type"] in ("orbit", "suborbital", "lost"), name
        assert ending.get("source") and ending.get("source_kind") in ("catalog", "report"), name


def test_telemetry_csv_schema_and_lf():
    expected = "t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s"
    vehicle_first = "vehicle,t_s,speed_kmh,alt_km,proper_g,q_kpa,downrange_km,lat,lon,provenance,video_t_s"
    alternative = {
        "bo_newglenn_ng3", "f9-20250422-bandwagon-3", "f9-20250527-starlink-17-1",
        "f9-20251102-bandwagon-4", "rl-20260619-victus-haze-puma",
    }
    csvs = sorted((SITE_DIR / "flights").glob("*/telemetry.csv"))
    assert len(csvs) == 489
    seen_alternative = set()
    lf, cr = bytes([10]), bytes([13])
    crlf = cr + lf
    for p in csvs:
        raw = p.read_bytes()
        assert raw.endswith(lf), f"CSV does not end with a newline: {p}"
        # The live site serves both LF and RFC 4180 CRLF exports. Reject mixed or bare CR endings.
        if crlf in raw:
            assert lf not in raw.replace(crlf, b""), f"mixed line endings in {p}"
        assert cr not in raw.replace(crlf, b""), f"bare CR in {p}"
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
        fid = p.parent.name
        want = vehicle_first if fid in alternative else expected
        if fid in alternative:
            seen_alternative.add(fid)
        assert rows[0] == want.split(","), f"Header mismatch in {p}: {rows[0]}"
        assert rows[0][-1] == "video_t_s"
        assert all(len(row) == len(rows[0]) for row in rows[1:]), f"Malformed CSV row in {p}"
    assert seen_alternative == alternative


def test_catalog_and_reports_html_and_badges():
    cat = (SITE_DIR / "flights" / "index.html").read_text()
    assert len(re.findall(r"<article\b", cat)) == len(re.findall(r"</article>", cat)) == 489
    assert 'data-filter="verified"' not in cat
    ss16 = (SITE_DIR / "flights" / "ss16" / "index.html").read_text()
    assert len(re.findall(r"<script\b", ss16)) == len(re.findall(r"</script>", ss16))
    assert "<h1>Starship Flight 16" in ss16
    assert "ORBITAL COAST" not in ss16.upper()
    for fid in ("rl_electron_n101", "bo_newglenn_ng2"):
        html = (SITE_DIR / "flights" / fid / "index.html").read_text()
        badges = re.findall(r'class="badge[^"]*">([^<]+)<', html)
        assert all(b.strip().upper() != "VERIFIED" for b in badges), f"VERIFIED badge on {fid}: {badges}"


def test_r03_all_same_origin_assets_versioned():
    """R-03: Every same-origin .js/.css reference and ES module import must carry a ?v= version tag."""
    unversioned = []
    attr_re = re.compile(r'(?:src|href)=["\']([^"\']+\.(?:js|css)(?:\?[^"\']*)?)["\']')
    imp_re = re.compile(r'(?:from|import)\s*["\']([^"\']+\.js(?:\?[^"\']*)?)["\']')
    dyn_re = re.compile(r'import\(\s*["\']([^"\']+\.js(?:\?[^"\']*)?)["\']\s*\)')

    for p in sorted(SITE_DIR.rglob("*")):
        if not p.is_file() or p.suffix not in (".html", ".js"):
            continue
        text = p.read_text(errors="ignore")
        rel = p.relative_to(SITE_DIR).as_posix()
        pats = [attr_re] if p.suffix == ".html" else [imp_re, dyn_re]
        for pat in pats:
            for m in pat.finditer(text):
                url = m.group(1)
                if url.startswith(("http://", "https://", "//", "three/")):
                    continue
                if "?v=" not in url:
                    unversioned.append((rel, url))

    assert unversioned == [], f"Unversioned same-origin assets found: {unversioned[:10]}"


def test_r01_r02_sim_presets_reach_orbit_and_step_invariant():
    """R-01 & R-02: All four Sim presets reach orbit across 180-400 km, match ghost staging, and are step-invariant."""
    sim_path = (SITE_DIR / "sim" / "sim-physics.js").resolve().as_uri()
    js = f"""
import {{ VEHICLE_PRESETS, AscentSimulator }} from {json.dumps(sim_path)};
const ghosts = {{
  starship: {{ t: 139, v: 5846, alt: 56.4 }},
  falcon9:  {{ t: 150, v: 7984, alt: 59.4 }},
  electron: {{ t: 150, v: 7516, alt: 64.0 }},
  newglenn: {{ t: 183, v: 7428, alt: 69.9 }},
}};
function runSim(key, targetKm, dt) {{
  const sim = new AscentSimulator(key);
  sim.apConfig.targetApogee_km = targetKm;
  sim.dt = dt;
  sim.launch();
  for (let i = 0; i < Math.ceil(2200 / dt); i++) {{
    const s = sim.step(dt);
    if (s.status === 'orbit' || s.status === 'suborbital' || s.status === 'impact') {{
      return {{ s, meco: {{ t: sim.meco_t, v: sim.meco_vel_ms * 3.6, alt: sim.meco_alt_km }} }};
    }}
  }}
  return {{ s: sim.telemetry, meco: {{ t: sim.meco_t, v: sim.meco_vel_ms * 3.6, alt: sim.meco_alt_km }} }};
}}
for (const key of Object.keys(VEHICLE_PRESETS)) {{
  const preset = VEHICLE_PRESETS[key];
  const defTgt = preset.autopilotDefaults.targetApogee_km;
  const base = runSim(key, defTgt, 0.05);
  if (base.s.status !== 'orbit') throw new Error(key + ' default did not orbit: ' + base.s.status);
  if (base.s.perigee_km < 150) throw new Error(key + ' perigee < 150: ' + base.s.perigee_km);
  if (Math.abs(base.s.apogee_km - defTgt) > 10) throw new Error(key + ' apogee miss: ' + base.s.apogee_km);
  const g = ghosts[key];
  if (Math.abs(base.meco.t - g.t) > 5) throw new Error(key + ' staging time off: ' + base.meco.t);
  if (Math.abs(base.meco.v - g.v) / g.v > 0.05) throw new Error(key + ' staging speed off: ' + base.meco.v);
  if (Math.abs(base.meco.alt - g.alt) > 5) throw new Error(key + ' staging alt off: ' + base.meco.alt);
  const half = runSim(key, defTgt, 0.025);
  if (Math.abs(base.s.perigee_km - half.s.perigee_km) >= 1.0) throw new Error(key + ' step halving dPe >= 1 km');
  for (const tgt of [180, 250, 400]) {{
    const r = runSim(key, tgt, 0.05);
    if (r.s.status !== 'orbit' || r.s.perigee_km < 150 || Math.abs(r.s.apogee_km - tgt) > 10) {{
      throw new Error(key + ' target ' + tgt + ' failed: ' + r.s.status + ' ' + r.s.apogee_km + 'x' + r.s.perigee_km);
    }}
  }}
}}
console.log('SIM_OK');
"""
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "SIM_OK" in out.stdout

def test_preserved_live_features():
    assert "createHotStageMaterial" in (SITE_DIR / "sim_shaders.js").read_text()
    idx = (SITE_DIR / "index.html").read_text()
    assert "analysis-exit" in idx
    assert "proof-webcast-audio" in (SITE_DIR / "proof.js").read_text()
    assert "video_t_s" in (SITE_DIR / "app.js").read_text()
    assert (SITE_DIR / "0b161ec8a737edbe715b715d3d2864c5.txt").is_file()
    assert "ORBITAL COAST" not in (SITE_DIR / "sim_vehicles.js").read_text().upper()
    assert "SHIP PEAK ALT" not in (SITE_DIR / "app.js").read_text().upper()


def test_f32_clean_checkout_builds_every_public_page(tmp_path):
    """F-32: scripts/build_site.py builds the whole deployed site from the committed site/ tree."""
    out = tmp_path / "built"
    r = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "build_site.py"), "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 problem(s)" in r.stdout
    pages = sorted((out / "flights").glob("*/index.html"))
    pages = [p for p in pages if 'http-equiv="refresh"' not in p.read_text(encoding="utf-8", errors="ignore")]
    assert len(pages) == 489
    for rel in ("index.html", "flights/index.html", "compare/index.html", "sandbox/index.html", "sim/index.html",
                "404.html", "0b161ec8a737edbe715b715d3d2864c5.txt"):
        assert (out / rel).is_file(), rel
    src = REPO_ROOT / "site"
    src_files = sorted(p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file())
    out_files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert src_files == out_files
    for rel in src_files:
        assert (src / rel).read_bytes() == (out / rel).read_bytes(), rel


def test_f25_same_nav_on_every_page_with_current_page_highlighted():
    """F-25: every public page carries the Replay / Catalog / Compare / Sandbox / Sim nav."""
    want = [("/", "Replay"), ("/flights/", "Catalog"), ("/compare/", "Compare"), ("/sandbox/", "Sandbox"), ("/sim/", "Sim")]
    missing = []
    for p in sorted(SITE_DIR.rglob("*.html")):
        text = p.read_text(encoding="utf-8")
        if is_redirect_stub(text):
            target = re.search(r'<link rel="canonical" href="https://flightreplay[.]org/flights/([^/"]+)/">', text)
            assert target and (SITE_DIR / "flights" / target.group(1) / "index.html").is_file(), p
            canonical = SITE_DIR / "flights" / target.group(1) / "index.html"
            assert not is_redirect_stub(canonical.read_text(encoding="utf-8")), p
            continue
        m = re.search(r'<nav[^>]*aria-label="Site navigation"[^>]*>(.*?)</nav>', text, re.S)
        if not m:
            missing.append(p.relative_to(SITE_DIR).as_posix())
            continue
        links = re.findall(r'<a ([^>]*)>([^<]*)</a>', m.group(1))
        assert [(h, t.strip()) for a, t in links for h in re.findall(r'href="([^"]*)"', a)] == want, p
    assert missing == [], f"pages without the site nav: {missing}"
    idx = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="site-nav"' in idx and 'href="/" aria-current="page">Replay<' in idx


def test_f34_progressive_textures_present():
    """F-34: first load uses 1024px textures that are upgraded to 2048px after the first interaction."""
    g = (SITE_DIR / "globe.js").read_text(encoding="utf-8")
    assert "frLoadProgressive" in g and "_1024.webp" in g
    for name in ("starbase_regional", "starbase_sat", "starbase_mid", "starbase_tight", "starbase_ground"):
        assert (SITE_DIR / "assets" / "pads" / f"{name}_1024.webp").is_file(), name
    assert (SITE_DIR / "assets" / "earth" / "earth_day_1024.webp").is_file()


def test_t02_script_tag_balance_every_html_page():
    r"""T-02 & F-43: every HTML file in site/ must have balanced <script> and </script> tags and no escaped <\/script>."""
    bad = []
    html_files = sorted(SITE_DIR.rglob("*.html"))
    assert len(html_files) >= 192
    for p in html_files:
        text = p.read_text(encoding="utf-8")
        opens = len(re.findall(r"<script\b", text, re.I))
        closes = len(re.findall(r"</script>", text, re.I))
        if opens != closes or r"<\/script>" in text:
            bad.append((p.relative_to(SITE_DIR).as_posix(), opens, closes))
    assert bad == [], f"unbalanced or escaped script tags: {bad}"


def test_r3_preserved_invariants():
    """Verify preserved features and owner-locked lines are intact."""
    assert (SITE_DIR / "0b161ec8a737edbe715b715d3d2864c5.txt").is_file()
    assert "createHotStageMaterial" in (SITE_DIR / "sim_shaders.js").read_text(encoding="utf-8")
    assert "analysis-exit" in (SITE_DIR / "index.html").read_text(encoding="utf-8") or "analysis-exit" in (SITE_DIR / "app.js").read_text(encoding="utf-8")
    assert "proof-webcast-audio" in (SITE_DIR / "proof.js").read_text(encoding="utf-8")
    # The report must name the checking method recorded in the flight's proof manifest.
    proof = json.loads((SITE_DIR / "verify" / "ss16.json").read_text(encoding="utf-8"))
    page = (SITE_DIR / "flights" / "ss16" / "index.html").read_text(encoding="utf-8")
    assert proof["checker"] == "Automated OCR extraction + automated frame comparison on static proof sheets"
    statement = proof["checker"] + " matched <strong>" + str(proof["matches"]) + " of " + str(proof["compared"]) + "</strong>"
    assert statement in page
    assert '<a href="/verify/ss16.json">' in page
    assert "manual frame spot-check by Erik Hill" not in page
    # T-03: no viewer rule in globe.js keys to flight name 'ss16'
    assert "F.name === 'ss16'" not in (SITE_DIR / "globe.js").read_text(encoding="utf-8")


def _datasets_in(html_text: str):
    """Yield every schema.org Dataset node in a page's JSON-LD blocks."""
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html_text, re.S):
        stack = [json.loads(block)]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                if node.get("@type") == "Dataset":
                    yield node
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))


def test_dataset_structured_data_has_required_fields():
    """Google Dataset Search skips a Dataset without description (critical); license and creator are recommended."""
    pages = [SITE_DIR / "index.html", SITE_DIR / "flights" / "index.html", *sorted((SITE_DIR / "flights").glob("*/index.html"))]
    seen = 0
    for page in pages:
        for ds in _datasets_in(page.read_text(encoding="utf-8")):
            seen += 1
            desc = ds.get("description") or ""
            assert 50 <= len(desc) <= 5000, f"Dataset description length {len(desc)} in {page}: {ds.get('name')}"
            assert ds.get("license"), f"Dataset without license in {page}: {ds.get('name')}"
            assert ds.get("creator"), f"Dataset without creator in {page}: {ds.get('name')}"
    assert seen > 0


def test_catalog_haspart_covers_every_api_flight():
    api = json.loads((SITE_DIR / "api" / "flights.json").read_text(encoding="utf-8"))["flights"]
    cat = (SITE_DIR / "flights" / "index.html").read_text(encoding="utf-8")
    urls = {ds["url"] for ds in _datasets_in(cat)}
    assert urls == {f["report_url"] for f in api}

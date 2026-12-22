"""Site integrity, API schema, HTML balance, and critic-brief regression tests (F-01..F-50)."""
import csv, glob, json, os, re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import pytest

SITE_DIR = Path(os.environ.get("FLIGHTREPLAY_SITE_DIR", "/workspace/flight-replay-pages-deploy"))
HAS_SITE = (SITE_DIR / "api" / "flights.json").exists()

def round_half_up(val: float, digits: int = 1) -> float:
    q = Decimal("1") if digits == 0 else Decimal("1." + "0" * digits)
    return float(Decimal(str(val)).quantize(q, rounding=ROUND_HALF_UP))

def test_rounding_half_up_39_55():
    assert round_half_up(39.55, 1) == 39.6
    assert round_half_up(40.16, 1) == 40.2

@pytest.mark.skipif(not HAS_SITE, reason="Deployed site directory not present")
def test_api_flights_uniform_schema():
    with open(SITE_DIR / "api" / "flights.json") as f:
        api = json.load(f)
    flights = api["flights"]
    assert len(flights) == api["count"] >= 187
    key_sets = {tuple(sorted(x.keys())) for x in flights}
    assert len(key_sets) == 1, f"Multiple API entry shapes found: {len(key_sets)}"
    for fl in flights:
        assert fl["verification_status"] in ("verified", "not_fully_assessed", "flagged")
        if fl["family"] in ("electron", "newglenn"):
            assert fl["verification_status"] != "verified", f"1-flight family marked verified: {fl['id']}"

@pytest.mark.skipif(not HAS_SITE, reason="Deployed site directory not present")
def test_all_telemetry_csv_same_header():
    expected = "t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s"
    csvs = glob.glob(str(SITE_DIR / "flights" / "*" / "telemetry.csv"))
    assert len(csvs) >= 187
    for p in csvs:
        with open(p) as f:
            hdr = f.readline().strip()
        assert hdr == expected, f"Header mismatch in {p}: {hdr}"

@pytest.mark.skipif(not HAS_SITE, reason="Deployed site directory not present")
def test_catalog_and_ss16_html_balanced():
    cat = (SITE_DIR / "flights" / "index.html").read_text()
    assert len(re.findall(r"<article\b", cat)) == len(re.findall(r"</article>", cat)) == 187
    ss16 = (SITE_DIR / "flights" / "ss16" / "index.html").read_text()
    assert len(re.findall(r"<script\b", ss16)) == len(re.findall(r"</script>", ss16))
    assert "<h1>Starship Flight 16" in ss16

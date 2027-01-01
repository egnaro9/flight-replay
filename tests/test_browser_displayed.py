"""F-43: Browser tests asserting displayed values on every main page of Flight Replay."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SITE_DIR = Path(__file__).resolve().parent.parent / "site"
# Screenshots go to the system temp dir, not the repository: media files inside the tree that are
# not listed in data/MEDIA.json fail scripts/media_check.py later in the same suite run.
SHOT_DIR = Path(tempfile.gettempdir()) / "flight-replay-screenshots-r3"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def base_url():
    handler = partial(QuietHandler, directory=str(SITE_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


@pytest.fixture(scope="module")
def pw_browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = "/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None
        launch_kw = {"headless": True, "args": ["--use-gl=angle", "--use-angle=swiftshader"]}
        if exe:
            launch_kw["executable_path"] = exe
        browser = p.chromium.launch(**launch_kw)
        yield browser
        browser.close()


def test_compare_cards_t01_f36_and_sim_csv_t02(base_url, pw_browser):
    """T-01, F-36, T-02, F-40: Compare cards hide missing/modelled values & deltas when unchecked, tag when checked; Load Sim CSV draws 3rd trace."""
    page = pw_browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(f"{base_url}/compare/?a=ss16&b=ss15", wait_until="domcontentloaded")
    page.wait_for_function("() => window.__compare3d && window.__compare3d.getState().flightA === 'ss16'", timeout=45000)

    # Check Flight 16 vs Flight 15 at T+7:00 (420 s): inside missing-speed (T+6:36..7:34) and modelled-alt (T+2:20..7:34)
    page.evaluate("() => window.__compare3d.setTime(420)")
    page.wait_for_timeout(150)
    spd_a = page.locator("#c3d-spd-a").inner_text().strip()
    alt_a = page.locator("#c3d-alt-a").inner_text().strip()
    d_spd = page.locator("#c3d-delta-spd").inner_text().strip()
    d_alt = page.locator("#c3d-delta-alt").inner_text().strip()
    assert spd_a == "--", f"Expected '--' for missing speed A at T+7:00, got {spd_a!r}"
    assert alt_a == "--", f"Expected '--' for modelled alt A at T+7:00, got {alt_a!r}"
    assert d_spd == "--", f"Expected '--' for speed delta at T+7:00, got {d_spd!r}"
    assert d_alt == "--", f"Expected '--' for alt delta at T+7:00, got {d_alt!r}"

    # Also check T+3:20 (200 s): altitude A is modelled, speed A is clean read
    page.evaluate("() => window.__compare3d.setTime(200)")
    page.wait_for_timeout(100)
    assert page.locator("#c3d-alt-a").inner_text().strip() == "--"
    assert "km/h" in page.locator("#c3d-spd-a").inner_text().strip()

    # Screenshot unchecked state at T+7:00
    page.evaluate("() => window.__compare3d.setTime(420)")
    page.wait_for_timeout(100)
    page.locator("#c3d-spd-a").scroll_into_view_if_needed()
    page.wait_for_timeout(100)
    page.screenshot(path=str(SHOT_DIR / "compare_t01_unchecked.png"), full_page=False)

    # Tick "Include tainted or modelled samples" -> altitude tagged (modelled), speed tagged (missing)
    page.locator("#tg-tainted").check()
    page.wait_for_timeout(150)
    spd_a_on = page.locator("#c3d-spd-a").inner_text().strip()
    alt_a_on = page.locator("#c3d-alt-a").inner_text().strip()
    assert "missing" in spd_a_on.lower(), f"Expected missing tag when ticked, got {spd_a_on!r}"
    assert "modelled" in alt_a_on.lower(), f"Expected modelled tag when ticked, got {alt_a_on!r}"
    page.locator("#c3d-spd-a").scroll_into_view_if_needed()
    page.wait_for_timeout(100)
    page.screenshot(path=str(SHOT_DIR / "compare_t01_checked.png"), full_page=False)

    # T-02: Load a 9-column Sim CSV and verify status line & 3rd trace on all 4 charts
    csv_txt = (
        "# Flight Replay /sim/ exported telemetry\n"
        "t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s\n"
        "0,booster,0.0,0.00,1.000,0.000,0,speed:sim;alt:sim,\n"
        "60,booster,1450.0,8.50,1.850,28.400,0,speed:sim;alt:sim,\n"
        "140,booster,5600.0,55.00,2.900,1.200,0,speed:sim;alt:sim,\n"
        "300,ship,12500.0,130.00,1.600,0.000,0,speed:sim;alt:sim,\n"
        "480,ship,26400.0,185.00,2.100,0.000,0,speed:sim;alt:sim,\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix="-starship-sim.csv", delete=False) as tf:
        tf.write(csv_txt)
        tf_path = tf.name
    try:
        page.locator("#load-sim-csv").set_input_files(tf_path)
        page.wait_for_function("() => (document.getElementById('sim-csv-status')?.textContent || '').includes('Loaded Sim CSV')", timeout=5000)
        status_txt = page.locator("#sim-csv-status").inner_text().strip()
        assert "Loaded Sim CSV:" in status_txt and "5 rows" in status_txt
        # All 4 charts should contain a purple (#c084fc or #e879f9) path from the Sim CSV trace
        sim_paths = page.evaluate("""() => {
          return Array.from(document.querySelectorAll('#charts svg')).map(svg =>
            svg.querySelectorAll('path[stroke="#c084fc"], path[stroke="#e879f9"]').length
          );
        }""")
        assert len(sim_paths) == 4 and all(c >= 1 for c in sim_paths), f"Expected Sim trace on all 4 charts, got {sim_paths}"
        page.locator("#charts").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOT_DIR / "compare_t02_sim_csv.png"), full_page=False)
    finally:
        os.unlink(tf_path)
    page.close()


def test_replay_viewer_t05_f35_t03_f33(base_url, pw_browser):
    """T-05, F-35/R-04, T-03, F-33: Tagline visible, NAVBALL blank below 1 km, catch illustration labelled & NAVBALL blanked at T+6:25."""
    page = pw_browser.new_page(viewport={"width": 1280, "height": 860})
    page.goto(f"{base_url}/?flight=ss16&t=20", wait_until="domcontentloaded")
    page.wait_for_function("() => window.__fr && typeof window.__fr.seek === 'function' && (document.getElementById('title')?.textContent || '').includes('Flight 16')", timeout=45000)
    page.wait_for_timeout(400)

    # T-05: first-screen tagline explaining what the site is
    tagline = (page.locator("#site-tagline").text_content() or "").strip()
    assert page.locator("#site-tagline").is_visible()
    assert len(tagline) > 20 and "telemetry" in tagline.lower()

    # Software WebGL can render a seek several seconds late on a busy runner.
    # Pause playback and wait until the viewer clock shows the requested time.
    def seek_and_wait(t, clock):
        page.evaluate("(t) => window.__fr.seek(t)", t)
        if clock is not None:
            page.wait_for_function("(c) => document.getElementById('clock')?.textContent === c", arg=clock, timeout=30000)
        page.wait_for_timeout(350)

    page.evaluate("() => window.__fr.pause()")

    # F-35 / R-04: at T+20 (alt ~0.6 km < 3 km), NAVBALL FPA must be blank '--'
    seek_and_wait(20, "T+00:00:20")
    fpa20 = page.locator("#v10-nb-pitch").inner_text().strip()
    assert fpa20 == "--", f"Expected blank FPA '--' at T+20 (below 1 km), got {fpa20!r}"

    # At T+67 (Max Q, alt 10.5 km), FPA is resolved and displayed
    seek_and_wait(67, "T+00:01:07")
    page.wait_for_function("() => (document.getElementById('v10-nb-pitch')?.textContent || '').includes('deg')", timeout=30000)
    fpa67 = page.locator("#v10-nb-pitch").inner_text().strip()
    assert "deg" in fpa67, f"Expected resolved FPA at T+67, got {fpa67!r}"
    assert abs(float(fpa67.split()[0]) - 52.12) <= 5.0, f"Expected FPA at T+67 near 52.12 deg, got {fpa67!r}"

    # T-03: At T+385 (T+6:25) with booster (Super Heavy) selected, NAVBALL must be '--', caption blank, and illustration badge visible
    page.evaluate("() => window.__fr.setFollow('booster')")
    seek_and_wait(385, "T+00:06:25")
    assert page.locator("#v10-nb-pitch").inner_text().strip() == "--"
    assert page.locator("#v10-nb-g").inner_text().strip() == "--"
    assert page.locator("#cap-now").inner_text().strip() == ""
    assert page.locator("#v10-illus-badge").is_visible()
    # T-07: pad G reads 1.00 g at rest (T-5)
    page.evaluate("() => { window.__fr.setFollow('booster'); window.__fr.seek(-5); }")
    page.wait_for_function("() => !(document.getElementById('clock')?.textContent || '').startsWith('T+00:06:25')", timeout=30000)
    page.wait_for_timeout(300)
    page.wait_for_function("() => document.getElementById('v10-nb-g')?.textContent == '1.00 g'", timeout=30000)
    assert page.locator("#v10-nb-g").inner_text().strip() == "1.00 g"
    # F-35/R-04: FPA at T+50 within 5 deg of 58.0 deg line fit
    seek_and_wait(50, "T+00:00:50")
    page.wait_for_function("() => (document.getElementById('v10-nb-pitch')?.textContent || '').includes('deg')", timeout=30000)
    fpa50_txt = page.locator("#v10-nb-pitch").inner_text().strip()
    assert fpa50_txt.endswith("deg") and abs(float(fpa50_txt.split()[0]) - 58.0) <= 5.0, f"Expected FPA at T+50 near 58 deg, got {fpa50_txt!r}"
    assert "ILLUSTRATION, NOT TELEMETRY" in page.locator("#v10-illus-badge").inner_text()
    page.close()


def test_sim_phone_t10_and_t09(base_url, pw_browser):
    """T-10 & T-09: On a 360px phone, Sim LAUNCH button & NOT REAL FLIGHT DATA banner are visible without opening a sheet, and pad G reads 1.00 g."""
    page = pw_browser.new_page(viewport={"width": 360, "height": 740})
    page.goto(f"{base_url}/sim/", wait_until="domcontentloaded")
    page.wait_for_timeout(400)
    assert page.locator("#btn-mob-launch").is_visible(), "Mobile LAUNCH button must be visible at 360px"
    assert page.locator("#sim-banner").is_visible(), "NOT REAL FLIGHT DATA banner must be visible at 360px"
    assert "NOT REAL FLIGHT DATA" in page.locator("#sim-banner").inner_text()
    assert page.locator("#t-g").inner_text().strip() == "1.00 g"
    assert page.locator("#mob-flight-bar").is_visible(), "Mobile flight bar (clock/alt/speed) must be visible at 360px without tap"
    page.screenshot(path=str(SHOT_DIR / "sim_phone_360.png"), full_page=False)
    page.close()


def test_sandbox_t04_and_f41(base_url, pw_browser):
    """T-04 & F-41: Default Starship Sandbox reads Orbital with Apogee + Perigee; TWR 1.20 reads Surface Impact; Flight 16 envelope has no post-SECO proper G peak."""
    page = pw_browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(f"{base_url}/sandbox/", wait_until="domcontentloaded")
    page.wait_for_function("() => (document.getElementById('sb-sim-stats')?.textContent || '').toLowerCase().includes('orbit status')", timeout=45000)

    stats_txt = page.locator("#sb-sim-stats").inner_text()
    assert "Orbital" in stats_txt, f"Expected default Starship preset to read Orbital, got: {stats_txt}"
    assert "Apogee" in stats_txt and "Perigee" in stats_txt
    import re as _re
    m_ap = _re.search(r"Apogee\s+([\d,]+)\s*km", stats_txt)
    assert m_ap and int(m_ap.group(1).replace(",", "")) < 300, f"Default apogee must be < 300 km: {stats_txt}"

    # Set TWR to 1.20 -> Surface Impact (not Suborbital / SECO)
    page.evaluate("() => { const el = document.getElementById('sl-twr'); el.value = '1.20'; el.dispatchEvent(new Event('input')); }")
    page.wait_for_timeout(200)
    imp_txt = page.locator("#sb-sim-stats").inner_text()
    assert "Surface Impact" in imp_txt, f"Expected Surface Impact at TWR 1.20, got: {imp_txt}"
    assert "SECO" not in imp_txt

    # F-41: Check Envelope tab on Starship Flight 16
    page.locator("#tab-btn-envelope").click()
    page.wait_for_timeout(300)
    page.locator("#env-flight").select_option("ss16")
    page.wait_for_timeout(300)
    flags_txt = page.locator("#env-flags").inner_text()
    assert "T+8:15" not in flags_txt, f"Post-SECO proper G peak T+8:15 must not appear: {flags_txt}"
    page.close()


def test_catalog_t10_t14_and_ss16_report_f33(base_url, pw_browser):
    """T-10, T-14, F-33, T-08: Catalog sorts by date, paginates, hides empty SECO; Flight 16 report shows 25 of 27 and 9-column CSV key."""
    page = pw_browser.new_page(viewport={"width": 360, "height": 740})
    page.goto(f"{base_url}/flights/", wait_until="domcontentloaded")
    page.wait_for_timeout(200)
    assert page.locator("#cat-sort").is_visible()
    assert page.locator("#cat-pager").is_visible()
    vis_cards = page.locator("article.card:not(.is-hidden)").count()
    assert vis_cards == 24, f"Expected 24 paginated cards, got {vis_cards}"
    assert "SECO--" not in page.locator("article.card:not(.is-hidden)").nth(5).inner_text().replace("\n", "")

    page.goto(f"{base_url}/flights/ss16/", wait_until="domcontentloaded")
    body = page.locator("body").inner_text()
    assert "source-proofed (25/27)" in body.lower()
    assert "25 of 27" in body
    assert "automated frame comparison on static proof sheets" in body
    assert "manual frame spot-check" not in body
    assert "sZ1Q-9AcoAs" in body
    assert "9-column CSV schema key" in body
    # T-10: stacked report cards must fit inside 360px viewport
    max_card_w = page.evaluate("() => Math.max(...Array.from(document.querySelectorAll('table tr')).map(r => r.getBoundingClientRect().width))")
    assert max_card_w <= 360, f"Report card overflowed 360px viewport: {max_card_w}px"
    page.close()

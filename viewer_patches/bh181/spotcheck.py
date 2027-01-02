#!/usr/bin/env python3
import sys, json, subprocess, time, os
from pathlib import Path
from playwright.sync_api import sync_playwright

tree = Path(sys.argv[1])
added = json.load(open(sys.argv[2]))
out = Path("/workspace/bh181-work/shots")
out.mkdir(exist_ok=True)
port = 18819
base = f"http://127.0.0.1:{port}"
srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", str(tree)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
results = {}
api = {f["id"]: f for f in json.load(open(tree / "api/flights.json"))["flights"]}
sources = json.load(open(tree / "data/sources.json"))["flights"]

try:
 with sync_playwright() as p:
  b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
  for slug in added:
   res = {"errors": [], "failures": []}
   ctx = b.new_context(viewport={"width":1280,"height":900})
   pg = ctx.new_page()
   pg.on("pageerror", lambda e: res["errors"].append("pageerror: " + str(e)))
   pg.on("response", lambda r: res["errors"].append(f"HTTP {r.status}: {r.url}") if r.url.startswith(base) and r.status >= 400 else None)
   d = json.load(open(tree / "data" / f"{slug}.json"))
   title = d["meta"]["title"]
   def ck(cond, msg):
    print(("PASS" if cond else "FAIL"), slug, msg, flush=True)
    if not cond: res["failures"].append(msg)
   try:
    resp = pg.goto(f"{base}/?flight={slug}&t=30&cam=chase&warm=0", wait_until="load", timeout=90000)
    ck(resp.status == 200, "replay HTTP 200")
    pg.wait_for_function("(s) => window.__fr && window.__fr.globe && window.__fr.state().ready && window.__fr.state().flight === s", arg=slug, timeout=90000)
    pg.wait_for_timeout(1500)
    states = []
    times = [30, 100, 300]
    for i,t in enumerate(times):
     cam = "globe" if i == 2 else "chase"
     pg.evaluate("""async ([t,cam]) => {const f=window.__fr; f.pause(); f.seek(t); f.setCam(cam); for(let i=0;i<4;i++) await f.step(0.05); f.pause();}""", [t,cam])
     pg.wait_for_timeout(600)
     st = pg.evaluate("() => {const s=window.__fr.state(); return {ready:s.ready,flight:s.flight,t:s.t,tStart:s.tStart,tEnd:s.tEnd,camera:s.camera,active:s.active};}")
     states.append(st)
     ck(st["flight"] == slug and st["ready"] and abs(st["t"]-t)<2, f"replay seek T+{t}: {st}")
     txt = pg.inner_text("body")
     if i == 1:
      pg.screenshot(path=str(out / f"{slug}_replay.png"))
     if i == 2:
      pg.screenshot(path=str(out / f"{slug}_globe.png"))
    res["states"] = states
    txt = pg.inner_text("body")
    # Identify displayed mission using a distinctive part of the title.
    short = title.replace("Falcon 9 ", "").split(" (")[0]
    res["replay_title"] = pg.title()
    ck(short.lower() in (txt + " " + pg.title()).lower() or title in pg.content(), f"replay identifies {short}")
    cv = pg.evaluate("""() => {const c=window.__fr.globe.renderer.domElement; return {w:c.width,h:c.height,lost:window.__fr.globe.renderer.getContext().isContextLost()};}""")
    ck(cv["w"] > 0 and cv["h"] > 0 and not cv["lost"], f"WebGL canvas {cv}")
    try:
     pg.evaluate("() => {const f=window.__fr; f.seek(60); f.play();}")
     # Software-rendered frames can be far apart, and the viewer advances the clock only on frames.
     # Wait for real playback progress rather than sampling after a fixed 1.2 seconds.
     pg.wait_for_function("() => {const s=window.__fr.state(); return s.playing && s.t >= 60.3 && s.t < 120;}",timeout=15000)
     first=pg.evaluate("() => window.__fr.state().t")
     pg.wait_for_function("(t) => {const s=window.__fr.state(); return s.playing && s.t > t && s.t < 120;}",arg=first,timeout=15000)
     st2=pg.evaluate("() => window.__fr.state().t")
     pg.evaluate("() => window.__fr.pause()")
     res["playback_t"]=st2
     ck(60.3 <= first < st2 < 120, f"replay advances during playback: {first} -> {st2}")
     pg.evaluate("() => window.__fr.step(0)")
     paused=pg.evaluate("() => window.__fr.state().t")
     pg.evaluate("async () => {for(let i=0;i<2;i++) await window.__fr.step(0);}")
     paused2=pg.evaluate("() => window.__fr.state().t")
     ck(paused==paused2 and not pg.evaluate("() => window.__fr.state().playing"), f"replay stays paused: {paused} -> {paused2}")
     # Exercise playback inside the known upper-stage telemetry gap.
     pg.evaluate("() => {const f=window.__fr; f.seek(165); f.play();}")
     pg.wait_for_function("() => {const s=window.__fr.state(); return s.playing && s.t > 165 && s.t < 225;}",timeout=15000)
     gap_t=pg.evaluate("() => window.__fr.state().t")
     pg.evaluate("() => window.__fr.pause()")
     ck(165 < gap_t < 225, f"replay advances within telemetry gap: {gap_t}")
    except Exception as e:
     ck(False,"playback: "+str(e))

    resp = pg.goto(f"{base}/flights/{slug}/", wait_until="load", timeout=90000)
    pg.wait_for_timeout(1000)
    ck(resp.status == 200, "report HTTP 200")
    h1 = pg.locator("h1").first.inner_text() if pg.locator("h1").count() else ""
    body = pg.inner_text("body")
    res["report_h1"] = h1
    res["report_title"] = pg.title()
    ck(short.lower() in (h1 + " " + pg.title()).lower(), f"report heading: {h1}")
    src = sources[slug]
    ck(src["channel"] in body, f"report shows source {src['channel']}")
    date = d["meta"]["launch_utc"][:10]
    ck(date in body, f"report shows launch date {date}")
    template = json.load(open(tree/"data/f9-20250528-starlink-10-32.json"))["meta"]["title"]
    template2 = json.load(open(tree/"data/f9-20251014-amazon-leo.json"))["meta"]["title"]
    ck(template not in body and template2 not in body, "report has no template flight title")
    ck("—" not in body and "–" not in body, "report has no em or en dashes")
    links = pg.eval_on_selector_all("a[href]", "(els)=>els.map(e=>e.getAttribute('href'))")
    ck(any(("flight="+slug) in l for l in links), "report links to its replay")
    ck("automated webcast hud proof stills for this flight are pending" in body.lower(), "report does not claim copied Source Proof")
    ck(src["video_id"] in body, "report shows its own video ID")
    csv = ctx.request.get(f"{base}/flights/{slug}/telemetry.csv")
    ck(csv.status == 200 and csv.text().splitlines()[0].split(",")[-1] == "video_t_s", "report CSV available with video_t_s last")
    partial = any(e["name"] == slug and e.get("partial_replay") for e in json.load(open(tree/"data/index.json")))
    res["partial"] = partial
    pg.screenshot(path=str(out / f"{slug}_report.png"))
    ck(slug in api, "flight present in API")
   except Exception as e:
    ck(False, "exception: " + str(e))
   ck(not res["errors"], f"no browser errors or local HTTP errors: {res['errors']}")
   results[slug] = res
   print("RESULT", slug, "FAIL" if res["failures"] else "PASS", flush=True)
   ctx.close()
  b.close()
finally:
 srv.terminate()
 (Path("/workspace/bh181-work")/"spotcheck.json").write_text(json.dumps(results,indent=2,ensure_ascii=False))
bad=[s for s,r in results.items() if r["failures"]]
print("SUMMARY:",len(results),"flights;",len(bad),"failed",bad)
sys.exit(1 if bad or len(results)!=len(added) else 0)

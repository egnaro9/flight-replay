#!/usr/bin/env python3
"""Verify Flight Replay telemetry JSON against the public webcast overlay (BH-63).

Free and local: yt-dlp resolves a direct https stream URL (nothing is downloaded in full),
ffmpeg seeks and grabs single frames at the exact timestamps, Pillow crops the webcast HUD
and builds side-by-side proof sheets (cropped HUD next to the JSON values for that second).

It does NOT read the HUD digits for you. The sheets are meant for a human (or an agent
looking at the static PNG) to compare digit by digit. Read-only on the deploy data dir.

Usage:
  python3 verify_against_video.py --flagship
  python3 verify_against_video.py ss15 f9b
  python3 verify_against_video.py ss15 --local-video /path/to/video.mp4
Outputs go to /workspace/flight-replay-qa/video-verify/ (frames/, proof_<flight>.png,
proof_<flight>_p1.png ..., verify_report.json).
"""
import argparse, glob, json, os, subprocess, sys, time, concurrent.futures as cf
from PIL import Image, ImageDraw, ImageFont

DATA = "/workspace/flight-replay-pages-deploy/data"
OUT = "/workspace/flight-replay-qa/video-verify"
ARCHIVE = "/workspace/flight-replay-archive"
YTDLP = "/home/box/.local/bin/yt-dlp"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
KMH_PER_MPH = 1.609344
KM_PER_FT = 0.0003048

# Layout boxes are fractions of the frame: (x0, y0, x1, y1). Clock box is used for T+0 sync.
LAYOUTS = {
    "starship": {"hud": [(0.0, 0.84, 0.22, 1.0), (0.36, 0.85, 1.0, 1.0)], "clock": (0.40, 0.87, 0.62, 0.98)},
    "falcon": {"hud": [(0.0, 0.84, 0.27, 1.0), (0.28, 0.84, 0.72, 1.0)], "clock": (0.40, 0.90, 0.60, 0.99)},
    "newglenn": {"hud": [(0.0, 0.87, 1.0, 1.0)], "clock": (0.40, 0.89, 0.62, 0.99)},
    "electron": {"hud": [(0.80, 0.07, 1.0, 0.24), (0.75, 0.84, 1.0, 1.0)], "clock": (0.80, 0.07, 1.0, 0.24)},
}

# slug -> youtube id, video base (first video second of the section the extractor cut; 0 = whole video),
# layout family, HUD units. Source URLs come from the archive manifests and flight-replay/data/launches.json.
FLAGSHIP = {
    "ss15": {"vid": "yJl5iujO76g", "base": 0, "layout": "starship"},
    "ss12": {"vid": "OT_ZXZUrUcU", "base": 0, "layout": "starship"},
    "f9b": {"vid": "OVOVtaf15eY", "base": 0, "layout": "falcon"},
    "ng25": {"vid": "OARw-flyNQ4", "base": 1560, "layout": "falcon"},
    "f9-20260310-echostar-25": {"vid": "8lKK_twe7vE", "base": 0, "layout": "falcon"},
    "rl_electron_n101": {"vid": "p75NOkFoyXs", "base": 0, "layout": "electron"},
    "bo_newglenn_ng2": {"vid": "ecfxcTEl-1I", "base": 0, "layout": "newglenn", "units": "mph_ft"},
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def font(sz, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, sz)


def clean(s):
    # house rule: no em or en dashes anywhere in outputs
    return str(s).replace("\u2014", "-").replace("\u2013", "-")


def load_flight(slug):
    d = json.load(open(os.path.join(DATA, slug + ".json")))
    return d


def sample_at(vehicle, t):
    ts = vehicle["t"]
    best = None
    for i, x in enumerate(ts):
        if abs(x - t) < 0.5:
            best = i
            break
    if best is None:
        return None
    return {k: vehicle[k][best] for k in ("speed_kmh", "alt_km", "speed_status", "alt_status") if k in vehicle}


def pick_rows(d, maxrows=10):
    """Pick 8 to 10 key mission times: liftoff, early ascent, Max-Q, MECO, stage sep, apogee or landing,
    SECO, peak speed, plus flagged spikes/dropouts (negative altitude, big jumps, anomaly flags)."""
    ev = {}
    for e in d["events"]:
        ev.setdefault(e["key"], []).append(e)
    first = lambda k: ev[k][0]["t"] if k in ev else None
    cand = []  # (priority, t, label)
    cand.append((0, 0, "liftoff"))
    cand.append((5, 30, "early ascent"))
    if first("max_q") is not None:
        cand.append((0, first("max_q"), "max_q"))
    if first("meco") is not None:
        cand.append((0, first("meco"), "meco"))
    if first("stage_sep") is not None:
        cand.append((0, first("stage_sep"), "stage_sep"))
    elif first("meco") is not None:
        cand.append((3, first("meco") + 10, "post-MECO +10 s"))
    for k, lab in (("boostback_end", "boostback_end"), ("landing", "landing"), ("apogee", "apogee (first)")):
        if first(k) is not None:
            cand.append((2, first(k), lab))
            break
    if first("seco") is not None:
        cand.append((1, first("seco"), "seco"))
    pk = [e for e in d["events"] if e["key"] == "peak_speed"]
    if pk:
        cand.append((2, pk[-1]["t"], "peak_speed (last)"))
    tmax = max(max(v["t"]) for v in d["vehicles"].values())
    # spikes and dropouts from the data itself
    flagged = []
    for vk, v in d["vehicles"].items():
        t, alt, spd = v["t"], v["alt_km"], v["speed_kmh"]
        for i in range(len(t)):
            if alt[i] is not None and alt[i] < -0.5:
                flagged.append((abs(alt[i]), t[i], "SPIKE %s alt_km=%s" % (vk, alt[i])))
        for i in range(1, len(t)):
            if alt[i] is None or alt[i - 1] is None or t[i] - t[i - 1] > 1.5:
                continue
            dj = abs(alt[i] - alt[i - 1])
            if dj > 8 and alt[i - 1] > 0:
                flagged.append((dj, t[i], "JUMP %s alt %.1f to %.1f km" % (vk, alt[i - 1], alt[i])))
        gaps = [(t[i - 1], t[i]) for i in range(1, len(t)) if t[i] - t[i - 1] > 3]
        for a, b in gaps[:1]:
            flagged.append((b - a, a + 1, "DROPOUT %s gap %s to %s s" % (vk, a, b)))
    for fl in d.get("anomalies", {}).get("flags", []):
        if fl.get("kind") == "profile" and "at_t" in fl:
            flagged.append((fl.get("max_abs_deviation", 0) / max(fl.get("threshold", 1), 1e-9) + 1,
                            fl["at_t"], "FLAG %s %s dev %.1f" % (fl.get("vehicle"), fl.get("quantity"), fl.get("max_abs_deviation", 0))))
    flagged.sort(reverse=True)
    for sc, t, lab in flagged[:3]:
        cand.append((1, t, lab))
    # fill with mid-flight if short
    cand.append((6, round(tmax * 0.5), "mid-flight"))
    cand.append((6, round(tmax * 0.8), "late flight"))
    cand = [c for c in cand if 0 <= c[1] <= tmax]
    cand.sort(key=lambda c: (c[0], c[1]))
    chosen = []
    for pr, t, lab in cand:
        if any(abs(t - c[0]) < 3 for c in chosen):
            continue
        chosen.append((float(t), lab))
        if len(chosen) >= maxrows:
            break
    chosen.sort()
    return chosen


def resolve_stream(vid, tries=4):
    """Direct https DASH mp4 URL (video only, 720p to 1080p). Retries with backoff on bot checks."""
    fmts = "bv*[protocol=https][vcodec^=avc1][height<=1080][height>=720]/bv*[protocol=https][height<=1080][height>=720]"
    for n in range(tries):
        r = subprocess.run([YTDLP, "--js-runtimes", "node", "--no-warnings", "-f", fmts, "-g",
                            "https://www.youtube.com/watch?v=" + vid], capture_output=True, text=True, timeout=180)
        lines = [l for l in r.stdout.strip().split("\n") if l.startswith("http")]
        if lines:
            return lines[0]
        wait = [30, 90, 180, 300][n]
        log("  no stream url for %s (try %d): %s; waiting %ds" % (vid, n + 1, r.stderr.strip()[-120:].replace("\n", " "), wait))
        time.sleep(wait)
    return None


def grab(src, vt, out):
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return True
    for _ in range(2):
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", "%.3f" % vt, "-i", src,
                            "-frames:v", "1", "-q:v", "2", out], capture_output=True, text=True, timeout=180)
        if r.returncode == 0 and os.path.exists(out):
            return True
        time.sleep(3)
    return False


def crop_frac(im, b):
    w, h = im.size
    return im.crop((int(b[0] * w), int(b[1] * h), int(b[2] * w), int(b[3] * h)))


def hud_strip(im, layout, maxw):
    parts = [crop_frac(im, b) for b in LAYOUTS[layout]["hud"]]
    H = max(p.size[1] for p in parts)
    W = sum(p.size[0] for p in parts) + 8 * (len(parts) - 1)
    s = Image.new("RGB", (W, H), (40, 0, 40))
    x = 0
    for p in parts:
        s.paste(p, (x, 0))
        x += p.size[0] + 8
    if W > maxw:
        s = s.resize((maxw, int(H * maxw / W)), Image.LANCZOS)
    return s


def fmt_vals(d, t, units):
    lines = []
    for vk, v in d["vehicles"].items():
        s = sample_at(v, t)
        if s is None:
            lines.append("%-8s no sample" % vk)
            continue
        sp, al = s.get("speed_kmh"), s.get("alt_km")
        txt = "%-8s spd %s km/h  alt %s km" % (vk, sp, al)
        lines.append(txt)
        if units == "mph_ft" and sp is not None and al is not None:
            lines.append("         = %.0f mph, %.0f ft, %.1f mi" % (sp / KMH_PER_MPH, al / KM_PER_FT, al / KMH_PER_MPH))
        st = "%s/%s" % (s.get("speed_status"), s.get("alt_status"))
        if st != "ok/ok":
            lines.append("         status %s" % st)
    return lines


def build_sheets(slug, d, cfg, spot, t0frames, outdir, tag=""):
    layout = cfg["layout"]
    units = cfg.get("units")
    LABW, HUDW, PAD = 560, 1340, 8
    title = "%s | %s | video id %s | JSON clock_offset_s %s | video t = %s + offset + mission t" % (
        slug, d["meta"].get("title", ""), cfg["vid"], d["meta"].get("clock_offset_s"), cfg["base"])
    rows = []
    for r in spot:
        im = Image.open(r["frame"]).convert("RGB")
        strip = hud_strip(im, layout, HUDW)
        lab = ["ROW %d  T+%.0f s  (video %.2f s)" % (r["idx"], r["t"], r["video_t"]), "event: " + r["label"]]
        lab += fmt_vals(d, r["t"], units)
        lab.append("JSON clock expected: T+%s" % clock_str(r["t"]))
        rows.append((lab, strip))
    # T+0 block
    ck = LAYOUTS[layout]["clock"]
    t0 = []
    for name, p in t0frames:
        im = Image.open(p).convert("RGB")
        c = crop_frac(im, ck)
        c = c.resize((300, max(40, int(c.size[1] * 300 / c.size[0]))), Image.LANCZOS)
        t0.append((name, c))

    def draw_sheet(rowset, with_t0, path, ttl):
        W = LABW + HUDW + 3 * PAD
        hdr = 56
        t0h = 0
        if with_t0 and t0:
            per = max(1, (W - PAD) // (300 + PAD))
            nrow = (len(t0) + per - 1) // per
            ch = max(c.size[1] for _, c in t0)
            t0h = 34 + nrow * (ch + 26)
        H = hdr + t0h + sum(max(s.size[1], 24 * len(l) + 12) + PAD for l, s in rowset) + PAD
        sh = Image.new("RGB", (W, H), (18, 18, 24))
        dr = ImageDraw.Draw(sh)
        dr.text((PAD, 8), clean(ttl), font=font(18, True), fill=(255, 255, 255))
        dr.text((PAD, 32), "HUD crop on the right is a still from the public webcast. JSON values on the left. Compare digit by digit.",
                font=font(15), fill=(180, 180, 200))
        y = hdr
        if with_t0 and t0:
            dr.text((PAD, y), "T+0 SYNC: clock crops. Integer seconds T-2..T+3 and T+5..T+25 (step 5) first, then 0.25 s steps T-1.0..T+1.0 (video t shown)",
                    font=font(16, True), fill=(255, 220, 120))
            y += 30
            per = max(1, (W - PAD) // (300 + PAD))
            ch = max(c.size[1] for _, c in t0)
            for i, (nm, c) in enumerate(t0):
                cx = PAD + (i % per) * (300 + PAD)
                cy = y + (i // per) * (ch + 26)
                sh.paste(c, (cx, cy))
                dr.text((cx, cy + ch + 2), clean(nm), font=font(13), fill=(200, 255, 200))
            y += ((len(t0) + per - 1) // per) * (ch + 26) + 4
        for lab, s in rowset:
            rh = max(s.size[1], 24 * len(lab) + 12)
            dr.rectangle((0, y - 2, W, y + rh + 2), fill=(26, 26, 36))
            for j, ln in enumerate(lab):
                dr.text((PAD, y + 4 + 24 * j), clean(ln), font=font(17, j == 0), fill=(255, 255, 255) if j == 0 else (220, 230, 255))
            sh.paste(s, (LABW + 2 * PAD, y))
            y += rh + PAD
        sh.save(path)
        return path

    full = draw_sheet(rows, True, os.path.join(outdir, "proof_%s%s.png" % (slug, tag)), title)
    pages = []
    half = (len(rows) + 1) // 2
    pages.append(draw_sheet(rows[:half], True, os.path.join(outdir, "proof_%s%s_p1.png" % (slug, tag)), title + " [page 1: T+0 + rows 1-%d]" % half))
    pages.append(draw_sheet(rows[half:], False, os.path.join(outdir, "proof_%s%s_p2.png" % (slug, tag)), title + " [page 2: rows %d-%d]" % (half + 1, len(rows))))
    return full, pages


def extra_sheet(slug, d, cfg, src, args, fdir, rep):
    off = d["meta"].get("clock_offset_s") or 0
    base = cfg["base"]
    jobs, rows = [], []
    for t in args.extra_t:
        for dt in (-2, -1, 0, 1, 2):
            vt = base + off + t + dt + args.shift
            p = os.path.join(fdir, "extra_t%05d_%+d.jpg" % (t, dt))
            jobs.append((vt, p))
            rows.append((t, dt, vt, p))
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda j: grab(src, j[0], j[1]), jobs))
    HUDW = 1100
    items = []
    for t, dt, vt, p in rows:
        if not os.path.exists(p):
            continue
        strip = hud_strip(Image.open(p).convert("RGB"), cfg["layout"], HUDW)
        vals = []
        for vk, v in d["vehicles"].items():
            sm = sample_at(v, t + dt) or {}
            vals.append("%s %s/%s" % (vk, sm.get("speed_kmh"), sm.get("alt_km")))
        lab = ["T+%.0f (%+d s) video %.1f" % (t + dt, dt, vt)] + ["JSON " + x for x in vals]
        items.append((lab, strip))
    W = 480 + HUDW + 30
    H = 40 + sum(max(s_.size[1], 24 * len(l) + 8) + 6 for l, s_ in items)
    sh = Image.new("RGB", (W, H), (18, 18, 24))
    dr = ImageDraw.Draw(sh)
    dr.text((8, 8), clean("%s extra neighbor check, mission t %s, +-2 s" % (slug, args.extra_t)), font=font(18, True), fill=(255, 255, 255))
    y = 36
    for lab, s_ in items:
        rh = max(s_.size[1], 24 * len(lab) + 8)
        for j, ln in enumerate(lab):
            dr.text((8, y + 2 + 24 * j), clean(ln), font=font(16, j == 0), fill=(220, 230, 255))
        sh.paste(s_, (490, y))
        y += rh + 6
    path = os.path.join(OUT, "proof_%s%s_extra.png" % (slug, args.tag))
    sh.save(path)
    rep["status"] = "ok_extra"
    rep["proof_sheet_extra"] = path
    return rep


def clock_str(t):
    t = int(round(t))
    return "%02d:%02d:%02d" % (t // 3600, (t % 3600) // 60, t % 60)


def process(slug, cfg, args):
    d = load_flight(slug)
    off = d["meta"].get("clock_offset_s") or 0
    base = cfg["base"]
    fdir = os.path.join(OUT, "frames", slug + args.tag)
    os.makedirs(fdir, exist_ok=True)
    rep = {"flight": slug, "title": d["meta"].get("title"), "video_id": cfg["vid"], "layout": cfg["layout"],
           "json_clock_offset_s": off, "video_base_s": base, "source_url": "https://www.youtube.com/watch?v=" + cfg["vid"],
           "vt_formula": "video_t = video_base_s + json_clock_offset_s + mission_t"}
    src = args.local_video
    if not src and not args.dry_run:
        loc = glob.glob(os.path.join(ARCHIVE, "**", slug + ".mp4"), recursive=True)
        src = loc[0] if loc else None
        if src:
            log(slug, "using cached local video", src)
    if not src and not args.dry_run:
        src = resolve_stream(cfg["vid"])
        if not src:
            rep["status"] = "no_stream"
            return rep
    if args.extra_t:
        return extra_sheet(slug, d, cfg, src, args, fdir, rep)
    spot_sel = pick_rows(d)
    jobs = []
    spot = []
    for i, (t, lab) in enumerate(spot_sel, 1):
        vt = base + off + t + args.shift
        spot.append({"idx": i, "t": t, "label": lab, "video_t": vt, "frame": os.path.join(fdir, "spot_%02d_t%05d.jpg" % (i, t))})
    t0frames = []
    t0jobs = []
    for dt in (-2, -1, 0, 1, 2, 3, 5, 10, 15, 20, 25):
        vt = base + off + dt + args.shift
        p = os.path.join(fdir, "t0_int_%+d.jpg" % dt)
        t0jobs.append((vt, p))
        t0frames.append(("T%+d video %.2f" % (dt, vt), p))
    for k in range(-4, 5):
        dt = k * 0.25
        vt = base + off + dt + args.shift
        p = os.path.join(fdir, "t0_fine_%+.2f.jpg" % dt)
        t0jobs.append((vt, p))
        t0frames.append(("T%+.2f video %.2f" % (dt, vt), p))
    allj = [(s["video_t"], s["frame"]) for s in spot] + t0jobs
    if args.dry_run:
        rep["status"] = "dry_run"
        rep["rows"] = [{"idx": s["idx"], "t": s["t"], "label": s["label"], "video_t": s["video_t"]} for s in spot]
        return rep
    with cf.ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda j: grab(src, j[0], j[1]), allj))
    ok = sum(res)
    log(slug, "frames grabbed %d/%d" % (ok, len(allj)))
    if ok < len(allj):
        # stream url may have expired or been throttled: re-resolve once and retry failures
        if not args.local_video:
            src = resolve_stream(cfg["vid"], tries=2) or src
        miss = [j for j, r_ in zip(allj, res) if not r_]
        with cf.ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda j: grab(src, j[0], j[1]), miss))
    spot = [s for s in spot if os.path.exists(s["frame"])]
    t0frames = [(n, p) for n, p in t0frames if os.path.exists(p)]
    if not spot:
        rep["status"] = "no_frames"
        return rep
    full, pages = build_sheets(slug, d, cfg, spot, t0frames, OUT, args.tag)
    rep["status"] = "ok"
    rep["proof_sheet"] = full
    rep["proof_sheet_pages"] = pages
    rep["t0_sync_video_seconds_checked"] = [round(base + off + dt, 3) for dt in (-2, -1, 0, 1, 2, 3, 5, 10, 15, 20, 25)]
    rep["t0_fine_video_seconds_checked"] = [round(base + off + k * 0.25, 3) for k in range(-4, 5)]
    rep["rows"] = []
    for s in spot:
        vals = {}
        for vk, v in d["vehicles"].items():
            vals[vk] = sample_at(v, s["t"])
        rep["rows"].append({"idx": s["idx"], "mission_t_s": s["t"], "video_t_s": s["video_t"], "label": s["label"],
                            "frame": s["frame"], "json_values": vals, "json_clock_expected": "T+" + clock_str(s["t"])})
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("flights", nargs="*")
    ap.add_argument("--flagship", action="store_true")
    ap.add_argument("--local-video")
    ap.add_argument("--shift", type=float, default=0.0, help="extra seconds added to video t (to test an offset hypothesis)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--tag", default="", help="suffix for frame dir and sheet names (use with --shift)")
    ap.add_argument("--extra-t", type=float, nargs="*", default=[], help="mission times: build proof_<flight>_extra.png with HUD at t-2..t+2 s")
    ap.add_argument("--report", default=None)
    args = ap.parse_args()
    if args.report is None:
        args.report = os.path.join(OUT, "verify_report%s.json" % args.tag)
    os.makedirs(OUT, exist_ok=True)
    slugs = list(FLAGSHIP) if args.flagship else args.flights
    reps = []
    if os.path.exists(args.report) and not args.flagship:
        try:
            reps = [r for r in json.load(open(args.report)).get("flights", []) if r["flight"] not in slugs]
        except Exception:
            reps = []
    for slug in slugs:
        if slug not in FLAGSHIP:
            log("unknown flight", slug)
            continue
        log("==", slug)
        try:
            rep = process(slug, FLAGSHIP[slug], args)
        except Exception as e:
            rep = {"flight": slug, "status": "error", "error": repr(e)[:300]}
        log(slug, rep.get("status"))
        reps.append(rep)
        out = {"generated": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "tool": "verify_against_video.py", "flights": reps}
        json.dump(out, open(args.report, "w"), indent=1)
        time.sleep(5)
    log("report", args.report)


if __name__ == "__main__":
    main()

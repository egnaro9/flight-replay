#!/usr/bin/env python3
"""Reusable batch ingestion for Flight Replay waves (free local script, run detached with nohup).

Usage examples:
  python3 ingest_wave.py --wave 2 --status
  nohup python3 ingest_wave.py --wave 2 --max-flights 6 >> ingest_wave2.log 2>&1 &

Per flight (manifest order), for waves 2 and later:
  falcon9  : flightreplay extract --family falcon, then flightreplay insights
  electron : wave<N>_extractors/electron_wave2.py
  newglenn : wave<N>_extractors/newglenn_wave2.py (wave 2 extractors are reused for later waves)

Files for wave N: wave<N>_manifest.json, wave<N>_status.json, wave<N>_runs/, wave<N>_logs/, tmp /tmp/fr_ingest_wave<N>.

Differences from ingest_wave2.py (which is kept for history):
  * Preflight: aborts before any download if the extractor binary (flightreplay) or extractor scripts are missing.
    A missing tool is a global failure: it never burns a flight's attempts and it stops the queue.
    (All 65 Wave 2 failures on Dec 20 2026 were a missing /workspace/flight-replay/venv, not YouTube.)
  * Circuit breaker: 2 consecutive flights that hit a YouTube bot check, HTTP 429 or HTTP 403 pause the whole queue for
    45 minutes, then 90, then 120 minutes (cap). A successful download resets the breaker.
  * Pacing: random 90 to 180 s between flights, yt-dlp --sleep-requests 2, optional --cookies PATH (auto uses
    /workspace/flight-replay-archive/youtube_cookies.txt when present; the file is never read or printed here).
  * --max-flights N limits flights attempted per run, for small spaced batches (for example 5 to 8 per hour).
  * Status retry_download: a flight whose download was rate limited. It never consumes MAX_ATTEMPTS and is retried
    automatically on a later run or after the cooldown. Real extraction failures stay status failed and use MAX_ATTEMPTS.
  * Cleanup and subprocess launch tolerate missing files, so a missing temp file can no longer abort a flight.
Never writes inside /workspace/flight-replay or /workspace/flight-replay-pages-deploy.
"""
import argparse, datetime, fcntl, glob, json, os, random, shutil, signal, subprocess, sys, time

BASE = "/workspace/flight-replay-archive"
W1_LOCK = os.path.join(BASE, ".ingest_wave1.lock")
DEFAULT_COOKIES = os.path.join(BASE, "youtube_cookies.txt")
YTDLP = "/home/box/.local/bin/yt-dlp"
FR = "/workspace/flight-replay/venv/bin/flightreplay"
PY = "/usr/bin/python3"
MAX_ATTEMPTS = 3          # real extraction failures only
MAX_DL_RETRIES = 12       # rate limited download tries per flight before it is parked as failed (stage download)
BREAKER_N = 2
BREAKER_PAUSES_MIN = [45, 90, 120]
JITTER = (90, 180)
WAIT_S = 30
DL_TIMEOUT = 3600
EX_TIMEOUT = 4 * 3600
MIN_FREE_TMP = 6 * 1024**3
MIN_FREE_WS = 2 * 1024**3
VIDEO_EXT = (".mp4", ".webm", ".mkv", ".mov")
RATE_MARKERS = ("not a bot", "HTTP Error 429", "HTTP Error 403", "Too Many Requests", "Sign in to confirm")

stop = False
A = None  # parsed args
P = {}    # per wave paths


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def free(path):
    s = os.statvfs(path)
    return s.f_bavail * s.f_frsize


def rm(p):
    try:
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    except (FileNotFoundError, NotADirectoryError):
        pass


def cleanup(slug):
    for p in glob.glob(os.path.join(P["tmp"], slug + ".*")) + glob.glob(os.path.join(P["tmp"], slug)):
        rm(p)


def sleep_interruptible(seconds):
    end = time.time() + seconds
    while not stop and time.time() < end:
        time.sleep(min(15, max(0.1, end - time.time())))


def wave1_lock_held():
    if not os.path.exists(W1_LOCK):
        return False
    try:
        with open(W1_LOCK, "r") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(f, fcntl.LOCK_UN)
            return False
    except OSError:
        return False


class ToolMissing(Exception):
    pass


def run_logged(cmd, logpath, timeout):
    with open(logpath, "a") as lf:
        lf.write(f"\n[{now()}] $ {' '.join(cmd)}\n")
        lf.flush()
        try:
            p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        except FileNotFoundError as ex:
            lf.write(f"[{now()}] TOOL MISSING: {cmd[0]} ({ex})\n")
            raise ToolMissing(cmd[0])
        try:
            return p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            lf.write(f"[{now()}] TIMEOUT after {timeout}s\n")
            return -9


def find_video(slug):
    cands = []
    for p in glob.glob(os.path.join(P["tmp"], slug + ".*")):
        try:
            if p.endswith(VIDEO_EXT) and os.path.getsize(p) > 1_000_000:
                cands.append(p)
        except FileNotFoundError:
            pass
    return sorted(cands, key=os.path.getsize)[-1] if cands else None


def rate_limited(logpath, since_pos):
    try:
        with open(logpath, errors="replace") as f:
            f.seek(since_pos)
            t = f.read()
    except FileNotFoundError:
        return False
    return any(m in t for m in RATE_MARKERS)


def download(entry, logpath, cookies):
    """Return (video_path or None, kind) where kind is ok, rate_limited, stopped or error:<note>.
    One pass over the format list; no internal sleeping on rate limits (the circuit breaker owns that)."""
    slug = entry["slug"]
    fmts = [
        "bv*[height<=1080][height>=720][vcodec^=avc1]/bv*[height<=1080][height>=720][ext=mp4]/bv*[height<=1080][height>=720]/b[height<=1080][height>=720]",
        "bv*[height<=1080]/b[height<=1080]/b",
    ]
    note = "error:no format downloaded"
    for fmt in fmts:
        if stop:
            return None, "stopped"
        cleanup(slug)
        pos = os.path.getsize(logpath) if os.path.exists(logpath) else 0
        cmd = [YTDLP, "--js-runtimes", "node", "-f", fmt, "--merge-output-format", "mp4", "--no-progress",
               "--retries", "5", "--fragment-retries", "10", "--sleep-requests", "2"]
        if cookies:
            cmd += ["--cookies", cookies]
        cmd += ["-o", os.path.join(P["tmp"], slug + ".%(ext)s"), entry["url"]]
        rc = run_logged(cmd, logpath, DL_TIMEOUT)
        v = find_video(slug)
        if rc == 0 and v:
            if not v.endswith(".mp4"):
                out = os.path.join(P["tmp"], slug + ".remux.mp4")
                rrc = run_logged(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", v, "-c", "copy", out], logpath, 1800)
                if rrc == 0 and os.path.exists(out):
                    rm(v)
                    os.replace(out, os.path.join(P["tmp"], slug + ".mp4"))
                    v = os.path.join(P["tmp"], slug + ".mp4")
            return v, "ok"
        if rate_limited(logpath, pos):
            return None, "rate_limited"
        note = f"error:rc={rc}"
        sleep_interruptible(20)
    return None, note


def probe_video(path):
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,width,height", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60)
        return p.stdout.strip()
    except Exception as e:
        return f"ffprobe error: {e}"


def summarize(slug):
    try:
        t = load_json(os.path.join(P["runs"], slug, "telemetry.json"), {})
        m = t.get("meta", {})
        out = dict(family_detected=m.get("family"), n_strips=m.get("n_strips"),
                   timebase_severity=(m.get("timebase") or {}).get("severity"),
                   n_warnings=len(t.get("warnings", [])), n_events=len(t.get("events", [])),
                   anomaly_status=(t.get("anomalies") or {}).get("status"))
        out["vehicles"] = {k: len(v.get("t", [])) for k, v in (t.get("vehicles") or {}).items()}
        return out
    except Exception as e:
        return dict(summary_error=str(e))


def on_term(signum, frame):
    global stop
    stop = True
    log(f"signal {signum} received; stopping after current step")


def extract_cmd(entry, video, outdir, entry_path):
    ex = entry.get("extractor") or {"falcon": "falcon9"}.get(entry.get("family"), entry.get("family"))
    xdir = P["extractors"] if os.path.isdir(P["extractors"]) else os.path.join(BASE, "wave2_extractors")
    if ex == "falcon9":
        return [FR, "extract", video, "-o", outdir, "--family", "falcon", "--name", entry["slug"],
                "--title", entry["title"], "--site", entry["site"], "--azimuth", str(entry["azimuth"])]
    if ex in ("electron", "newglenn"):
        return [PY, os.path.join(xdir, f"{ex}_wave2.py"), video, "-o", outdir, "--entry", entry_path,
                "--work", os.path.join(P["tmp"], entry["slug"] + ".strips")]
    raise ValueError(f"unknown extractor {ex!r}")


def preflight(flights, todo):
    """Fail fast on missing tools before touching YouTube. Returns a list of problems."""
    bad = []
    if not os.path.exists(YTDLP):
        bad.append(f"yt-dlp missing: {YTDLP}")
    for tool in ("ffmpeg", "ffprobe", "node"):
        if not shutil.which(tool):
            bad.append(f"{tool} not on PATH")
    kinds = {(e.get("extractor") or {"falcon": "falcon9"}.get(e.get("family"), e.get("family"))) for e in todo}
    if "falcon9" in kinds:
        if not os.path.exists(FR):
            bad.append(f"flightreplay missing: {FR} (rebuild: python3 -m venv venv && venv/bin/pip install -e . in /workspace/flight-replay)")
        else:
            try:
                r = subprocess.run([FR, "--help"], capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    bad.append(f"flightreplay --help exited {r.returncode}")
            except Exception as ex:
                bad.append(f"flightreplay not runnable: {ex!r}")
    xdir = P["extractors"] if os.path.isdir(P["extractors"]) else os.path.join(BASE, "wave2_extractors")
    if kinds & {"electron", "newglenn"} and not shutil.which("tesseract"):
        bad.append("tesseract binary missing (needed by the electron and newglenn extractors; falcon9 flights are unaffected, use --only-falcon to skip the others)")
    for k in ("electron", "newglenn"):
        if k in kinds and not os.path.exists(os.path.join(xdir, f"{k}_wave2.py")):
            bad.append(f"extractor script missing: {k}_wave2.py")
    return bad


def main():
    global stop, A, P
    ap = argparse.ArgumentParser(description="Spaced, rate limit aware Flight Replay wave ingest")
    ap.add_argument("--wave", type=int, default=2)
    ap.add_argument("--max-flights", type=int, default=0, help="stop after attempting N flights this run (0 = no limit)")
    ap.add_argument("--cookies", default=None, help="Netscape cookies file for yt-dlp (default: youtube_cookies.txt in the archive dir if present)")
    ap.add_argument("--jitter-min", type=int, default=JITTER[0])
    ap.add_argument("--jitter-max", type=int, default=JITTER[1])
    ap.add_argument("--breaker-pauses", default=",".join(map(str, BREAKER_PAUSES_MIN)), help="minutes, comma separated, last value is the cap")
    ap.add_argument("--no-wait-wave1", action="store_true", help="do not queue behind a held .ingest_wave1.lock")
    ap.add_argument("--only-falcon", action="store_true", help="only process falcon9 flights (skips electron and newglenn)")
    ap.add_argument("--status", action="store_true", help="print counts and exit")
    A = ap.parse_args()
    w = A.wave
    P = dict(manifest=os.path.join(BASE, f"wave{w}_manifest.json"), status=os.path.join(BASE, f"wave{w}_status.json"),
             runs=os.path.join(BASE, f"wave{w}_runs"), logs=os.path.join(BASE, f"wave{w}_logs"),
             tmp=f"/tmp/fr_ingest_wave{w}", lock=os.path.join(BASE, f".ingest_wave{w}.lock"),
             extractors=os.path.join(BASE, f"wave{w}_extractors"))
    manifest = load_json(P["manifest"], {})
    flights = manifest.get("flights", [])
    st = load_json(P["status"], {"flights": {}})
    st.setdefault("flights", {})

    def refresh_counts():
        c = {"total": len(flights), "clean": 0, "review": 0, "failed": 0, "pending": 0, "retry_download": 0, "running": 0}
        for e in flights:
            s = st["flights"].get(e["slug"], {}).get("status", "pending")
            c[s] = c.get(s, 0) + 1
        st["counts"] = c
        st["updated"] = now()

    refresh_counts()
    if A.status:
        print(json.dumps(st["counts"]))
        return 0

    os.makedirs(P["logs"], exist_ok=True); os.makedirs(P["runs"], exist_ok=True); os.makedirs(P["tmp"], exist_ok=True)
    lockf = open(P["lock"], "w")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log(f"another ingest for wave {w} holds the lock; exiting")
        return 1
    lockf.write(str(os.getpid())); lockf.flush()
    signal.signal(signal.SIGTERM, on_term); signal.signal(signal.SIGINT, on_term)

    cookies = A.cookies or (DEFAULT_COOKIES if os.path.exists(DEFAULT_COOKIES) else None)
    if cookies and not os.path.exists(cookies):
        log(f"cookies file not found: {cookies}"); return 2
    pauses = [float(x) for x in A.breaker_pauses.split(",") if x.strip()]

    # interrupted runs are not failures
    for slug, rec in st["flights"].items():
        if rec.get("status") == "running":
            rec.update(status="retry_download", note="interrupted while running; attempt not counted")
            rec["attempts"] = max(0, rec.get("attempts", 1) - 1)

    def eligible(e):
        rec = st["flights"].get(e["slug"], {})
        s = rec.get("status", "pending")
        if s in ("clean", "review"):
            return False
        if s == "failed":
            return False  # real failures are only retried by hand (reset status to pending)
        return True
    def is_falcon(e):
        return (e.get("extractor") or {"falcon": "falcon9"}.get(e.get("family"), e.get("family"))) == "falcon9"
    todo = [e for e in flights if eligible(e) and (is_falcon(e) or not A.only_falcon)]
    bad = preflight(flights, todo)
    if bad:
        for b in bad:
            log("PREFLIGHT FAILED: " + b)
        st["state"] = "preflight_failed"; st["preflight"] = bad
        refresh_counts(); save_json(P["status"], st)
        return 3

    st["pid"] = os.getpid(); st["state"] = "running"; st["started_ingest"] = now()
    st.pop("paused_until", None); st.pop("preflight", None)
    refresh_counts(); save_json(P["status"], st)
    log(f"start pid {os.getpid()} wave {w} eligible {len(todo)} max_flights {A.max_flights or 'all'} cookies {'yes' if cookies else 'no'} counts {st['counts']}")

    waited = 0
    while not stop and not A.no_wait_wave1 and wave1_lock_held():
        st["state"] = "queued"; refresh_counts(); save_json(P["status"], st)
        if waited % 600 == 0:
            log(f"queued behind Wave 1 lock, waited {waited}s")
        time.sleep(WAIT_S); waited += WAIT_S
    st["state"] = "running"

    consecutive_rl = 0
    breaker_trips = 0
    attempted = 0
    first = True
    for e in todo:
        slug = e["slug"]
        if stop:
            break
        if A.max_flights and attempted >= A.max_flights:
            log(f"reached --max-flights {A.max_flights}; stopping")
            break
        if not e.get("verified", False):
            st["flights"][slug] = dict(st["flights"].get(slug, {}), status="failed", error="manifest entry not verified; skipped")
            refresh_counts(); save_json(P["status"], st)
            continue
        if not first:
            j = random.uniform(A.jitter_min, A.jitter_max)
            log(f"jitter sleep {j:.0f}s")
            sleep_interruptible(j)
            if stop:
                break
        first = False
        waited_disk = 0
        while (free("/tmp") < MIN_FREE_TMP or free(BASE) < MIN_FREE_WS) and not stop and waited_disk <= 3600:
            log(f"low disk: /tmp free {free('/tmp')/2**30:.1f} GiB, archive fs free {free(BASE)/2**30:.1f} GiB; waiting")
            time.sleep(120); waited_disk += 120
        if free("/tmp") < MIN_FREE_TMP or free(BASE) < MIN_FREE_WS:
            log("disk still low; stopping"); break

        logpath = os.path.join(P["logs"], slug + ".log")
        rec = st["flights"].get(slug, {})
        rec.update(status="running", started=now(), title=e["title"], url=e["url"], family=e["family"], extractor=e.get("extractor"))
        st["flights"][slug] = rec; st["current"] = slug
        refresh_counts(); save_json(P["status"], st)
        attempted += 1
        log(f"{slug}: download {e['url']} ({e.get('extractor')})")
        t0 = time.time()
        try:
            cleanup(slug)
            video, kind = download(e, logpath, cookies)
            rec["download_s"] = round(time.time() - t0, 1)
            if kind == "stopped":
                rec["status"] = "retry_download"; rec["note"] = "stopped by signal"
                continue
            if kind == "rate_limited":
                rec["dl_retries"] = rec.get("dl_retries", 0) + 1
                rec.update(status="retry_download", download_exit=1, note="YouTube bot check, 429 or 403; will retry after cooldown", last_rate_limited=now())
                if rec["dl_retries"] >= MAX_DL_RETRIES:
                    rec.update(status="failed", stage="download", note=f"rate limited {rec['dl_retries']} times")
                consecutive_rl += 1
                log(f"{slug}: rate limited (consecutive {consecutive_rl}); status {rec['status']}")
                if consecutive_rl >= BREAKER_N:
                    mins = pauses[min(breaker_trips, len(pauses) - 1)]
                    breaker_trips += 1
                    until = (datetime.datetime.now().astimezone() + datetime.timedelta(minutes=mins)).isoformat(timespec="seconds")
                    st["state"] = "paused_rate_limit"; st["paused_until"] = until; st["breaker_trips"] = breaker_trips
                    st["flights"][slug] = rec; refresh_counts(); save_json(P["status"], st)
                    log(f"CIRCUIT BREAKER: {consecutive_rl} consecutive rate limited flights; pausing whole queue {mins} min until {until}")
                    cleanup(slug)
                    sleep_interruptible(mins * 60)
                    consecutive_rl = 0
                    st["state"] = "running"; st.pop("paused_until", None)
                continue
            if not video:
                rec.update(status="retry_download", download_exit=1, note=kind)
                rec["dl_retries"] = rec.get("dl_retries", 0) + 1
                if rec["dl_retries"] >= MAX_DL_RETRIES:
                    rec.update(status="failed", stage="download")
                log(f"{slug}: download did not produce a video ({kind}); status {rec['status']}")
                continue
            consecutive_rl = 0
            breaker_trips = 0
            rec["attempts"] = rec.get("attempts", 0) + 1
            rec["download_exit"] = 0
            rec.pop("note", None)
            rec["video"] = probe_video(video)
            rec["video_bytes"] = os.path.getsize(video)
            outdir = os.path.join(P["runs"], slug)
            os.makedirs(outdir, exist_ok=True)
            entry_path = os.path.join(P["tmp"], slug + ".entry.json")
            save_json(entry_path, e)
            t1 = time.time()
            rc = run_logged(extract_cmd(e, video, outdir, entry_path), logpath, EX_TIMEOUT)
            rec["extract_exit"] = rc
            rec["extract_s"] = round(time.time() - t1, 1)
            if rc in (0, 3) and (e.get("extractor") == "falcon9"):
                irc = run_logged([FR, "insights", outdir], logpath, 1800)
                rec["insights_exit"] = irc
                rec["insights_written"] = os.path.exists(os.path.join(outdir, "insights.json"))
            rec.pop("stage", None)
            if rc == 0 and os.path.exists(os.path.join(outdir, "telemetry.json")):
                rec["status"] = "clean"
            elif rc == 3 and os.path.exists(os.path.join(outdir, "telemetry.json")):
                rec["status"] = "review"
            else:
                rec["status"] = "failed"; rec["stage"] = "extract"
            rec.update(summarize(slug))
            rec["finished"] = now()
            log(f"{slug}: extract exit {rc} -> {rec['status']} ({rec['extract_s']} s, video {rec.get('video')})")
        except ToolMissing as tm:
            # global problem, not the flight's fault: keep it retryable and stop the queue
            rec.update(status="retry_download", error=f"tool missing: {tm}", finished=now())
            rec["attempts"] = max(0, rec.get("attempts", 1) - 1)
            log(f"{slug}: required tool missing ({tm}); stopping the queue without counting an attempt")
            stop = True
        except Exception as ex:
            rec.update(status="failed", stage="exception", error=repr(ex), finished=now())
            log(f"{slug}: exception {ex!r}")
        finally:
            cleanup(slug)
            rec["tmp_deleted"] = not glob.glob(os.path.join(P["tmp"], slug + "*"))
            st["flights"][slug] = rec
            refresh_counts(); save_json(P["status"], st)

    for p in glob.glob(os.path.join(P["tmp"], "*")):
        rm(p)
    st["state"] = "stopped" if stop else ("batch_done" if (A.max_flights and attempted >= A.max_flights) else "done")
    st["current"] = None; st["finished"] = now()
    refresh_counts(); save_json(P["status"], st)
    log(f"done state {st['state']} attempted {attempted} counts {st['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

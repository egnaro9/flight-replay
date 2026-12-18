"""Command line interface: flightreplay extract | from-strips | from-glyphs | bundle | view."""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

from .charts import fmt_t
from .pipeline import SITES, resolve_site, run

GLYPH_COLS = ("t", "kind", "cx", "cy", "text", "value", "min_score", "n_glyphs")
EPILOG = ("exit codes: 0 = success (warnings, if any, are printed to stderr); "
          "2 = usage or input error, nothing useful written; "
          "3 = outputs written but a high-severity warning applies (unreliable time base, "
          "replay, or vehicle family mismatch).")


class _UserError(Exception):
    """Input problem that is reported without a traceback."""


RESERVED_MSG = "the run name 'index' is reserved; rerun with another --name"


def _safe_name(name):
    """File stem used by bundle for a run name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(name))


def _reserved(name):
    """True if bundle would write this run to index.json (any letter case)."""
    return _safe_name(name).strip().lower() == "index"


def _effective_name(a):
    """The run name the pipeline will use: --name, or the default from the input path."""
    if a.name:
        return a.name
    if a.cmd == "from-strips":
        return Path(a.strips_dir).name
    return Path(a.video if a.cmd == "extract" else a.glyphs_csv).stem


def _add_common(p):
    p.add_argument("-o", "--out", required=True, help="output directory")
    p.add_argument("--t0", type=int, default=None, help="first video second to use")
    p.add_argument("--t1", type=int, default=None, help="last video second to use")
    p.add_argument("--family", choices=("auto", "falcon", "starship"), default="auto")
    p.add_argument("--name", default=None, help="short identifier (default: input name)")
    p.add_argument("--title", default=None, help="chart and viewer title")
    p.add_argument("--site", default=None,
                   help=f"launch site: one of {', '.join(sorted(SITES))} or lat,lon")
    p.add_argument("--azimuth", type=float, default=None, help="launch azimuth in degrees")
    p.add_argument("--keep-strips", action="store_true", help="keep the temporary strip images")
    p.add_argument("--clock-check", action="store_true",
                   help="run independent T+ mission clock audit and taint distrusted frames")
    p.add_argument("--secondary-readings", default=None,
                   help="secondary rebroadcast readings.csv or glyphs.csv for dual-stream cross-check")
    p.add_argument("--gcat-check", action="store_true",
                   help="cross-check extracted flight against local McDowell GCAT launch catalog")
    p.add_argument("--gcat-path", default=None,
                   help="path to local GCAT TSV/JSON launch catalog (defaults to bundled data/orbit/gcat_launch_rows.tsv)")
    p.add_argument("--launch-tag", default=None, help="GCAT Launch_Tag (e.g. 2026-246) for external cross-check")
    p.add_argument("--launch-utc", default=None, help="expected launch UTC timestamp or YYYY-MM-DD date")
    p.add_argument("--faa-records", default=None, help="path to local FAA commercial launch records JSON/CSV")
    p.add_argument("--faa-license", default=None, help="FAA license number for disambiguated lookup")


def _check_glyphs(path):
    p = Path(path)
    if not p.is_file():
        raise _UserError(f"glyphs CSV not found: {p}")
    if p.stat().st_size == 0:
        raise _UserError(f"glyphs CSV is empty: {p}")
    try:
        head = pd.read_csv(p, nrows=1)
    except Exception as e:      # unreadable or not a CSV at all
        raise _UserError(f"cannot read {p} as a CSV file ({e})") from None
    missing = [c for c in GLYPH_COLS if c not in head.columns]
    if missing:
        raise _UserError(f"{p} is not a glyphs.csv: missing column(s) {', '.join(missing)} "
                         f"(needs {','.join(GLYPH_COLS)})")
    if len(head) == 0:
        raise _UserError(f"glyphs CSV has a header but no rows: {p}")


def _check_strips(path):
    p = Path(path)
    if not p.is_dir():
        raise _UserError(f"strips directory not found: {p}")
    if not any(p.glob("*.png")):
        raise _UserError(f"no png files in strips directory: {p}")


def _check_video(path):
    p = Path(path)
    if not p.is_file():
        raise _UserError(f"video file not found: {p}")
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise _UserError(f"{tool} not found on PATH; install FFmpeg to use 'extract'")
    try:
        q = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", str(p)],
                           capture_output=True, text=True)
        dur = float(q.stdout.strip().splitlines()[0]) if q.returncode == 0 else math.nan
    except (OSError, ValueError, IndexError):
        dur = math.nan
    if not (math.isfinite(dur) and dur > 0):
        raise _UserError(f"ffprobe could not read a duration from {p}; is it a video file?")


def _check_inputs(a):
    resolve_site(a.site)                      # ValueError with a clear message on bad input
    if a.azimuth is not None and not (math.isfinite(a.azimuth) and 0.0 <= a.azimuth < 360.0):
        raise _UserError(f"--azimuth must be a finite number in [0, 360), got {a.azimuth}")
    if a.cmd == "from-glyphs":
        _check_glyphs(a.glyphs_csv)
    elif a.cmd == "from-strips":
        _check_strips(a.strips_dir)
    else:
        _check_video(a.video)


def _summary(doc):
    m = doc["meta"]
    print(f"{m['title']} [{m['family']}]  clock offset {m['clock_offset_s']} s, "
          f"{m['n_strips']} strips")
    for name, v in doc["vehicles"].items():
        # round 15 (cold critic C3): only READ samples; frozen, offset, recovering, filled and
        # modelled values are not evidence, so they are not the peak
        sst = v.get("speed_status") or ["read"] * len(v["t"])
        ast = v.get("alt_status") or ["read"] * len(v["t"])
        sp = [(x, t) for x, t, st in zip(v["speed_kmh"], v["t"], sst) if x is not None and st == "read"]
        al = [x for x, st in zip(v["alt_km"], ast) if x is not None and st == "read"]
        n_model = sum(1 for s in v["alt_status"] if s == "model")
        line = f"  {name}: {len(v['t'])} s"
        if sp:
            x, t = max(sp)
            line += f", peak speed {x:.0f} km/h at {fmt_t(t)}"
        if al:
            line += f", peak altitude {max(al):.1f} km"
        if n_model:
            line += f", {n_model} s of modelled altitude"
        print(line)
    mq = next((e for e in doc["events"] if e["key"] == "max_q"), None)
    if mq and mq["value"] is not None:
        print(f"  Max Q: {mq['value']:.1f} kPa at {fmt_t(mq['t'])}")
    print("  Events:")
    for e in doc["events"]:
        val = "" if e["value"] is None else f"{e['value']:.1f}"
        print(f"    {fmt_t(e['t']):>9}  {e['label']:<24} {val:>10}  {e['vehicle']}")


def _telemetry_path(o):
    """Path of the telemetry.json for a run directory or file argument, or None."""
    src = Path(o)
    src = src / "telemetry.json" if src.is_dir() else src
    return src if src.is_file() else None


def _first_missing(outs):
    return next((o for o in outs if _telemetry_path(o) is None), None)


def _read_meta(src):
    """(meta, None) from a telemetry.json, or (None, short reason) if it is not one."""
    try:
        with open(src, encoding="utf-8") as f:
            doc = json.load(f)
    except (ValueError, OSError) as e:
        return None, f"not valid JSON: {str(e)[:80]}"
    if not isinstance(doc, dict):
        return None, "top level is not an object"
    meta = doc.get("meta")
    if not isinstance(meta, dict):
        return None, "no meta object"
    for key in ("name", "title", "family"):
        if key not in meta:
            return None, f"meta has no {key}"
    if not isinstance(doc.get("vehicles"), dict):
        return None, "no vehicles object"
    if not isinstance(doc.get("events"), list):
        return None, "no events list"
    return meta, None


def _stale_insights(ins, telemetry):
    """None when insights.json was built from this telemetry.json, else the reason it is not."""
    from flightreplay.insights import build as _ib
    try:
        recorded = json.loads(Path(ins).read_text(encoding="utf-8")).get("telemetry_sha256")
    except (OSError, ValueError, AttributeError):
        return "insights.json is not readable"
    if not recorded:
        return "insights.json records no telemetry_sha256"
    if recorded != _ib.telemetry_sha256(telemetry):
        return "insights.json was built from a different telemetry.json"
    return None


def _bundle(outs, dest):
    """Copy the telemetry.json of each run into dest and write index.json.
    Returns 0, or 2 (nothing written) when a run directory does not exist or a
    telemetry.json is malformed."""
    bad = _first_missing(outs)
    if bad is not None:
        print(f"error: run directory not found: {bad}", file=sys.stderr)
        return 2
    metas = []
    for o in outs:
        src = _telemetry_path(o)
        meta, reason = _read_meta(src)
        if meta is None:
            print(f"error: {src}: not a flightreplay telemetry.json ({reason})", file=sys.stderr)
            return 2
        if _reserved(meta["name"]):
            print(f"error: {src}: {RESERVED_MSG}", file=sys.stderr)
            return 2
        metas.append((src, meta))
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for src, meta in metas:
        fname = _safe_name(meta["name"]) + ".json"
        if any(e["file"] == fname for e in index):
            print(f"warning: duplicate name {meta['name']!r}; {src} overwrites the earlier one",
                  file=sys.stderr)
            index = [e for e in index if e["file"] != fname]
        shutil.copyfile(src, dest / fname)
        # v1: optional sidecar. Round 19 (R18 N2): copied only when it was built from this exact
        # telemetry.json (telemetry_sha256); otherwise it is left out and any older copy removed.
        ins = Path(src).parent / "insights.json"
        ins_dest = dest / (_safe_name(meta["name"]) + ".insights.json")
        if ins_dest.exists():
            ins_dest.unlink()
        if ins.exists():
            why = _stale_insights(ins, src)
            if why is None:
                shutil.copyfile(ins, ins_dest)
            else:
                print(f"warning: {ins} not bundled: {why}; run `flightreplay insights` on the run first",
                      file=sys.stderr)
        index.append({"name": meta["name"], "title": meta["title"], "family": meta["family"],
                      "file": fname})
    with open(dest / "index.json", "w", encoding="ascii") as f:
        json.dump(index, f, indent=2)
    print(f"bundled {len(index)} flight(s) into {dest}")
    return 0


VIEWER_DIR = Path(__file__).resolve().parent.parent / "viewer"


def _view(outs, port, open_browser):
    """Serve the static viewer; with run directories, show those flights instead of the demo data."""
    import functools
    import http.server
    import tempfile
    import threading
    import webbrowser
    bad = _first_missing(outs or [])
    if bad is not None:
        print(f"error: run directory not found: {bad}", file=sys.stderr)
        return 2
    if not (VIEWER_DIR / "index.html").exists():
        print(f"viewer not found at {VIEWER_DIR}; run from a clone of the repository", file=sys.stderr)
        return 2
    data_dir = VIEWER_DIR / "data"
    if outs:
        data_dir = Path(tempfile.mkdtemp(prefix="flightreplay_view_"))
        rc = _bundle(outs, data_dir)
        if rc:
            return rc

    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            clean = path.split("?", 1)[0].split("#", 1)[0]
            if clean.startswith("/data/"):
                return str(data_dir / Path(clean[len("/data/"):]).name)
            return super().translate_path(path)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port),
                                            functools.partial(Handler, directory=str(VIEWER_DIR)))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"Flight Replay viewer at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv=None):
    """Entry point for the flightreplay command."""
    ap = argparse.ArgumentParser(prog="flightreplay",
                                 description="Telemetry from SpaceX webcast overlays.",
                                 epilog=EPILOG)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="video file to telemetry", epilog=EPILOG)
    p.add_argument("video")
    _add_common(p)
    p.add_argument("--locate-overlay", action="store_true",
                   help="dynamically locate telemetry overlay strip in video frames")
    p.add_argument("--pixel-freeze", action="store_true",
                   help="flag pixel-identical gauge ROIs while mission clock advances")
    p.add_argument("--pass2", action="store_true",
                   help="run bounded second-pass OCR recovery on bracketed skipped transitions")
    p = sub.add_parser("from-strips", help="directory of strip images to telemetry", epilog=EPILOG)
    p.add_argument("strips_dir")
    _add_common(p)
    p.add_argument("--pixel-freeze", action="store_true",
                   help="flag pixel-identical gauge ROIs while mission clock advances")
    p.add_argument("--pass2", action="store_true",
                   help="run bounded second-pass OCR recovery on bracketed skipped transitions")
    p = sub.add_parser("from-glyphs", help="glyphs.csv from an earlier run to telemetry (no footage needed)",
                       epilog=EPILOG)
    p.add_argument("glyphs_csv")
    _add_common(p)
    p = sub.add_parser("dual-check",
                       help="cross-check primary vs secondary rebroadcast readings.csv or glyphs.csv")
    p.add_argument("primary", help="primary readings.csv or glyphs.csv")
    p.add_argument("secondary", help="secondary rebroadcast readings.csv or glyphs.csv")
    p.add_argument("-o", "--out", default=None, help="optional path to write JSON report")
    p.add_argument("--merged-csv", default=None, help="optional path to write merged readings CSV")
    p = sub.add_parser("external-check",
                       help="cross-check telemetry.json (or run dir) against GCAT and/or FAA launch records")
    p.add_argument("target", help="telemetry.json path or run output directory")
    p.add_argument("--gcat-check", action="store_true", help="enable McDowell GCAT cross-check")
    p.add_argument("--gcat-path", default=None, help="local GCAT TSV/JSON path")
    p.add_argument("--launch-tag", default=None, help="GCAT Launch_Tag (e.g. 2026-246)")
    p.add_argument("--launch-utc", default=None, help="expected launch UTC timestamp or YYYY-MM-DD")
    p.add_argument("--faa-records", default=None, help="local FAA launch records JSON/CSV")
    p.add_argument("--faa-license", default=None, help="FAA license number")
    p.add_argument("-o", "--out", default=None, help="optional path to write JSON report")
    p = sub.add_parser("insights", help="write insights.json (derived checks, never edits telemetry)")
    p.add_argument("outs", nargs="+")
    p = sub.add_parser("bundle", help="collect telemetry.json files for the viewer")
    p.add_argument("outs", nargs="+", help="output directories (or telemetry.json paths)")
    p.add_argument("-o", "--out", required=True, help="viewer data directory")
    p = sub.add_parser("view", help="open the 3D viewer (demo flights, or the given output directories)")
    p.add_argument("outs", nargs="*", help="output directories (or telemetry.json paths) to show")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    a = ap.parse_args(argv)
    if a.cmd == "dual-check":
        from flightreplay.dual_stream import cross_check_streams
        try:
            ds = cross_check_streams(a.primary, a.secondary)
        except (FileNotFoundError, ValueError, RuntimeError) as e:
            print(f"flightreplay: error: {e}", file=sys.stderr)
            return 2
        rep = ds.to_debug_dict()
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            with open(a.out, "w", encoding="ascii") as f:
                json.dump(rep, f, indent=2)
        if a.merged_csv:
            Path(a.merged_csv).parent.mkdir(parents=True, exist_ok=True)
            ds.merged.to_csv(a.merged_csv, index=False)
        print(f"dual-check: offset={ds.offset_s:+d}s, freezes={len(ds.freezes)}, "
              f"fills={len(ds.fills)}, conflicts={len(ds.conflicts)}")
        for w in ds.warnings:
            print(f"warning: {w}", file=sys.stderr)
        return 3 if ds.conflicts else 0
    if a.cmd == "external-check":
        from flightreplay.external_records import AMBIGUOUS, MISMATCH, cross_check_external_records
        tp = Path(a.target)
        if tp.is_dir():
            tp = tp / "telemetry.json"
        if not tp.is_file():
            print(f"flightreplay: error: telemetry.json not found: {tp}", file=sys.stderr)
            return 2
        doc = json.loads(tp.read_text(encoding="utf-8"))
        enable_gcat = bool(a.gcat_check or a.gcat_path)
        if not enable_gcat and a.faa_records is None:
            print("flightreplay: error: external-check requires --gcat-check, --gcat-path, or --faa-records", file=sys.stderr)
            return 2
        res = cross_check_external_records(
            doc,
            enable_gcat=enable_gcat,
            gcat_path=a.gcat_path,
            launch_tag=a.launch_tag,
            launch_utc=a.launch_utc,
            faa_records_path=a.faa_records,
            faa_license=a.faa_license,
        )
        rep = res.to_dict()
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            with open(a.out, "w", encoding="ascii") as f:
                json.dump(rep, f, indent=2)
        sc = rep["status_counts"]
        print(f"external-check: overall={rep['overall_status']} "
              f"(MATCH={sc['MATCH']}, MISMATCH={sc['MISMATCH']}, "
              f"AMBIGUOUS={sc['AMBIGUOUS']}, UNAVAILABLE={sc['UNAVAILABLE']})")
        for w in res.warnings:
            print(f"warning: {w}", file=sys.stderr)
        return 3 if res.overall_status in (MISMATCH, AMBIGUOUS) else 0
    if a.cmd == "view":
        return _view(a.outs, a.port, not a.no_open)
    if a.cmd == "insights":
        from flightreplay.insights import build as _ib
        for o in a.outs:
            print("wrote", _ib.write(o))
        return 0
    if a.cmd == "bundle":
        return _bundle(a.outs, a.out)
    try:
        if _reserved(_effective_name(a)):      # before any work: bundle could not hold this run
            raise _UserError(RESERVED_MSG)
        _check_inputs(a)
        doc = run(video=a.video if a.cmd == "extract" else None,
                  glyphs_csv=a.glyphs_csv if a.cmd == "from-glyphs" else None,
                  strips_dir=a.strips_dir if a.cmd == "from-strips" else None,
                  out_dir=a.out, t0=a.t0, t1=a.t1, family=a.family, name=a.name, title=a.title,
                  site=a.site, azimuth=a.azimuth, keep_strips=a.keep_strips,
                  locate_overlay=bool(getattr(a, "locate_overlay", False)),
                  pixel_freeze=bool(getattr(a, "pixel_freeze", False)),
                  pass2_recovery=bool(getattr(a, "pass2", False)),
                  clock_check=bool(getattr(a, "clock_check", False)),
                  secondary_readings=getattr(a, "secondary_readings", None),
                  gcat_check=bool(getattr(a, "gcat_check", False)),
                  gcat_path=getattr(a, "gcat_path", None),
                  launch_tag=getattr(a, "launch_tag", None),
                  launch_utc=getattr(a, "launch_utc", None),
                  faa_records=getattr(a, "faa_records", None),
                  faa_license=getattr(a, "faa_license", None))
    except (_UserError, ValueError, RuntimeError) as e:
        print(f"flightreplay: error: {e}", file=sys.stderr)
        return 2
    _summary(doc)
    print(f"wrote {Path(a.out) / 'telemetry.json'}, telemetry.csv, chart.png")
    for w in doc.get("warnings") or []:
        print(f"warning: {w}", file=sys.stderr)
    severity = (doc.get("meta", {}).get("timebase") or {}).get("severity", "ok")
    if severity == "high":
        print("warning: high severity; outputs were written but should not be trusted "
              "without review (exit code 3)", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Command line interface: flightreplay extract | from-strips | from-glyphs | bundle | view."""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from .charts import fmt_t
from .pipeline import SITES, run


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


def _summary(doc):
    m = doc["meta"]
    print(f"{m['title']} [{m['family']}]  clock offset {m['clock_offset_s']} s, "
          f"{m['n_strips']} strips")
    for name, v in doc["vehicles"].items():
        sp = [(x, t) for x, t in zip(v["speed_kmh"], v["t"]) if x is not None]
        al = [x for x in v["alt_km"] if x is not None]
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


def _bundle(outs, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = []
    for o in outs:
        src = Path(o)
        src = src / "telemetry.json" if src.is_dir() else src
        with open(src, encoding="utf-8") as f:
            meta = json.load(f)["meta"]
        fname = re.sub(r"[^A-Za-z0-9._-]", "_", str(meta["name"])) + ".json"
        if any(e["file"] == fname for e in index):
            print(f"warning: duplicate name {meta['name']!r}; {src} overwrites the earlier one",
                  file=sys.stderr)
            index = [e for e in index if e["file"] != fname]
        shutil.copyfile(src, dest / fname)
        index.append({"name": meta["name"], "title": meta["title"], "family": meta["family"],
                      "file": fname})
    with open(dest / "index.json", "w", encoding="ascii") as f:
        json.dump(index, f, indent=2)
    print(f"bundled {len(index)} flight(s) into {dest}")


VIEWER_DIR = Path(__file__).resolve().parent.parent / "viewer"


def _view(outs, port, open_browser):
    """Serve the static viewer; with run directories, show those flights instead of the demo data."""
    import functools
    import http.server
    import tempfile
    import threading
    import webbrowser
    if not (VIEWER_DIR / "index.html").exists():
        print(f"viewer not found at {VIEWER_DIR}; run from a clone of the repository", file=sys.stderr)
        return 2
    data_dir = VIEWER_DIR / "data"
    if outs:
        data_dir = Path(tempfile.mkdtemp(prefix="flightreplay_view_"))
        _bundle(outs, data_dir)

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
                                 description="Telemetry from SpaceX webcast overlays.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="video file to telemetry")
    p.add_argument("video")
    _add_common(p)
    p = sub.add_parser("from-strips", help="directory of strip images to telemetry")
    p.add_argument("strips_dir")
    _add_common(p)
    p = sub.add_parser("from-glyphs", help="glyphs.csv from an earlier run to telemetry (no footage needed)")
    p.add_argument("glyphs_csv")
    _add_common(p)
    p = sub.add_parser("bundle", help="collect telemetry.json files for the viewer")
    p.add_argument("outs", nargs="+", help="output directories (or telemetry.json paths)")
    p.add_argument("-o", "--out", required=True, help="viewer data directory")
    p = sub.add_parser("view", help="open the 3D viewer (demo flights, or the given output directories)")
    p.add_argument("outs", nargs="*", help="output directories (or telemetry.json paths) to show")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    a = ap.parse_args(argv)
    if a.cmd == "view":
        return _view(a.outs, a.port, not a.no_open)
    if a.cmd == "bundle":
        _bundle(a.outs, a.out)
        return 0
    doc = run(video=a.video if a.cmd == "extract" else None,
              glyphs_csv=a.glyphs_csv if a.cmd == "from-glyphs" else None,
              strips_dir=a.strips_dir if a.cmd == "from-strips" else None,
              out_dir=a.out, t0=a.t0, t1=a.t1, family=a.family, name=a.name, title=a.title,
              site=a.site, azimuth=a.azimuth, keep_strips=a.keep_strips)
    _summary(doc)
    print(f"wrote {Path(a.out) / 'telemetry.json'}, telemetry.csv, chart.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())

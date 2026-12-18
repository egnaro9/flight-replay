"""Proof chart: speed, altitude, acceleration and dynamic pressure per vehicle."""
import hashlib
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, MultipleLocator

from .physics import runs

COLOURS = ("tab:blue", "tab:orange", "tab:green", "tab:red")
# round 20 (R19-7): matplotlib output differs between library and font versions, so the PNG bytes
# cannot be compared across machines. The chart carries a sha256 of exactly what it plots (series
# rounded to 4 decimals, event labels and times, title) in a PNG text chunk under this key, and
# scripts/verify_all.py compares that hash and checks that the image is not blank.
DATA_KEY = "flightreplay-chart-data-sha256"
SERIES = ("speed_kmh", "alt_km", "alt_status", "proper_g", "accel_g", "g_overlay", "q_kpa")


def _r(a):
    out = []
    for x in a:
        if isinstance(x, str):
            out.append(x)
        else:
            x = float(x)
            out.append(None if not np.isfinite(x) else round(x, 4))
    return out


# round 21 (R20 F1): a sample is drawn only when the statuses it rests on are evidence; frozen,
# offset, recovering and dropped samples leave a gap (the same rule as viewer/readout.js isEvidence)
WITHHELD = ("frozen", "offset", "recovering", "dropped")


def _status_cols(d, col):
    if col == "speed_kmh":
        return ["speed_status"]
    if col == "alt_km":
        return ["alt_status"]
    # round 22 (R21 M2): proper g is computed from speed and altitude, like q and accel
    if col in ("proper_g", "q_kpa", "accel_g"):
        return ["speed_status", "alt_status"]
    # round 27 (critic 4 L2): overlay G rests on its own status, as in the viewer
    if col == "g_overlay":
        return ["g_status"]
    return []


def evidence(d, col):
    """Values of column col as floats, NaN where a status it rests on is withheld."""
    x = np.asarray(d[col], dtype=float).copy()
    for sc in _status_cols(d, col):
        if sc in d:
            bad = np.isin(np.asarray(d[sc]).astype(str), WITHHELD)
            x[bad] = np.nan
    return x


def event_note(e):
    """The text written beside an event line on the speed panel. round 23 (R22 L3): events found
    from proper g (MECO, SECO, stage separation) say "inferred", as the viewer's labels do.
    Round 27 (critic 4 L2): Max Q gives its window and a read apogee says "about" (its time is the
    middle of a plateau of whole-km readings), so neither reads as an exact time."""
    w = e.get("window")
    if e.get("key") == "max_q" and isinstance(w, (list, tuple)) and len(w) == 2:
        return f"Max Q window {window_text(w)}"
    about = " about" if e.get("key") == "apogee" and not e.get("bound") else ""
    note = f"{e['label']}{about} {fmt_t(e['t'])}"
    if str(e.get("basis") or "").startswith("inferred"):
        note += " inferred"
    return note


def chart_data_sha256(tracks, events, title):
    """sha256 of the plotted data and the event notes, independent of how matplotlib draws it."""
    doc = {"title": title or "", "tracks": {}, "events": [
        [e["key"], e.get("vehicle"), e["label"], int(e["t"]),
         None if e.get("value") is None else round(float(e["value"]), 4), event_note(e)]
        for e in sorted(events, key=lambda x: (x["t"], x["key"], str(x.get("vehicle"))))]}
    for name, d in tracks.items():
        doc["tracks"][name] = {"mt": _r(d["mt"])}
        for c in SERIES:
            if c in d:
                doc["tracks"][name][c] = _r(d[c]) if c in ("alt_status",) else _r(evidence(d, c))
    return hashlib.sha256(json.dumps(doc, sort_keys=True, allow_nan=False).encode()).hexdigest()


def png_text(path, key=DATA_KEY):
    """Value of a tEXt chunk of a PNG file, or None."""
    import struct
    with open(path, "rb") as f:
        b = f.read()
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    i = 8
    while i + 8 <= len(b):
        n, typ = struct.unpack(">I4s", b[i:i + 8])
        if typ == b"tEXt":
            k, _, v = b[i + 8:i + 8 + n].partition(b"\0")
            if k.decode("latin-1") == key:
                return v.decode("latin-1")
        if typ == b"IEND":
            break
        i += 12 + n
    return None


def window_text(w):
    """A Max Q window as "T+1:10 to 1:11" (one time when both ends are the same second)."""
    a, b = fmt_t(w[0]), fmt_t(w[1])
    return a if a == b else f"{a} to {b[2:]}"


def fmt_t(x, _=None):
    """Mission time in seconds as T+m:ss (or T-m:ss)."""
    s = int(round(abs(x)))
    return f"T{'-' if x < -0.5 else '+'}{s // 60}:{s % 60:02d}"


# round 23 (R22 L1): the chart is drawn with matplotlib's own defaults and its bundled DejaVu Sans,
# whatever matplotlibrc the machine has, so that a redraw anywhere with the pinned matplotlib gives
# the same pixels as the committed chart
CHART_RC = {"font.family": ["DejaVu Sans"]}


def proof_chart(tracks, events, title, out_png):
    """Write a 1600x1200 px chart with 4 stacked panels (see _proof_chart), with the machine's
    matplotlib settings replaced by matplotlib's defaults."""
    with matplotlib.style.context("default"), matplotlib.rc_context(CHART_RC):
        return _proof_chart(tracks, events, title, out_png)


def _proof_chart(tracks, events, title, out_png):
    """Write a 1600x1200 px chart with 4 stacked panels.

    tracks: dict name -> derived DataFrame (physics.derived output). Altitude spans
    with alt_status "model" are dashed and shaded. Acceleration: proper_g solid,
    kinematic accel_g dotted, overlay G as markers when present."""
    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(16, 12), dpi=100, constrained_layout=True)
    colour, t_lo, t_hi, overlay_done, model_done = {}, np.inf, -np.inf, False, False
    for k, (name, d) in enumerate(tracks.items()):
        col = colour[name] = COLOURS[k % len(COLOURS)]
        t = d["mt"].to_numpy(float)
        if not len(t):
            continue
        t_lo, t_hi = min(t_lo, t[0]), max(t_hi, t[-1])
        axes[0].plot(t, evidence(d, "speed_kmh"), color=col, lw=1.3, alpha=0.9, label=name)
        h = evidence(d, "alt_km")
        model = (d["alt_status"] == "model").to_numpy()
        axes[1].plot(t, np.where(model, np.nan, h), color=col, lw=1.3, alpha=0.9, label=name)
        for i, j in runs(model):
            lo, hi = max(i - 1, 0), min(j, len(t) - 1)
            axes[1].plot(t[lo:hi + 1], h[lo:hi + 1], "--", color=col, lw=1.3,
                         label=None if model_done else "model-filled (gamma-linear)")
            axes[1].axvspan(t[lo], t[hi], color=col, alpha=0.08, lw=0)
            model_done = True
        axes[2].plot(t, evidence(d, "proper_g"), color=col, lw=1.2, alpha=0.9, label=f"{name} proper")
        axes[2].plot(t, evidence(d, "accel_g"), ":", color=col, lw=1.0, alpha=0.9, label=f"{name} kinematic")
        if not overlay_done and "g_overlay" in d and d["g_overlay"].notna().any():
            axes[2].plot(t, evidence(d, "g_overlay"), ".", color="k", ms=3, label="overlay G")
            overlay_done = True
        axes[3].plot(t, evidence(d, "q_kpa"), color=col, lw=1.3, alpha=0.9, label=name)
    for k, e in enumerate(sorted(events, key=lambda x: x["t"])):
        col = colour.get(e.get("vehicle"), "0.3")
        for ax in axes:
            ax.axvline(e["t"], color=col, ls="--", lw=0.8, alpha=0.6)
        axes[0].annotate(event_note(e), (e["t"], 1.0),
                         xycoords=axes[0].get_xaxis_transform(), xytext=(2, -3 - 11 * (k % 5)),
                         textcoords="offset points", fontsize=7, va="top", color=col)
        if e["key"] == "max_q" and e.get("value") is not None:
            axes[3].plot([e["t"]], [e["value"]], "o", color="k", ms=5)
            axes[3].annotate(f"{event_note(e)}, peak {e['value']:.1f} kPa", (e["t"], e["value"]),
                             xytext=(8, -4), textcoords="offset points", fontsize=9, va="top")
    axes[2].axhline(0, color="0.6", lw=0.6)
    for ax, lab in zip(axes, ("Speed (km/h)", "Altitude (km)", "Acceleration (g)",
                              "Dynamic pressure (kPa)")):
        ax.set_ylabel(lab)
        ax.grid(alpha=0.25, lw=0.5)
        ax.margins(x=0.01)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper right" if ax is axes[2] else "lower right", fontsize=8,
                      frameon=False, ncol=2 if ax is axes[2] else 1)
    span = max(t_hi - t_lo, 1.0) if np.isfinite(t_hi - t_lo) else 1.0
    step = next((s for s in (10, 30, 60, 120, 300, 600, 1200, 1800) if span / s <= 14), 3600)
    axes[3].xaxis.set_major_locator(MultipleLocator(step))
    axes[3].xaxis.set_major_formatter(FuncFormatter(fmt_t))
    axes[3].set_xlabel("Mission time")
    fig.suptitle(title or "", fontsize=13)
    fig.savefig(out_png, dpi=100,
                metadata={DATA_KEY: chart_data_sha256(tracks, events, title), "Software": None})
    plt.close(fig)

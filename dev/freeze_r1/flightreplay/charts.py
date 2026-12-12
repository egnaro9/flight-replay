"""Proof chart: speed, altitude, acceleration and dynamic pressure per vehicle."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, MultipleLocator

from .physics import runs

COLOURS = ("tab:blue", "tab:orange", "tab:green", "tab:red")


def fmt_t(x, _=None):
    """Mission time in seconds as T+m:ss (or T-m:ss)."""
    s = int(round(abs(x)))
    return f"T{'-' if x < -0.5 else '+'}{s // 60}:{s % 60:02d}"


def proof_chart(tracks, events, title, out_png):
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
        axes[0].plot(t, d["speed_kmh"], color=col, lw=1.3, alpha=0.9, label=name)
        h = d["alt_km"].to_numpy(float)
        model = (d["alt_status"] == "model").to_numpy()
        axes[1].plot(t, np.where(model, np.nan, h), color=col, lw=1.3, alpha=0.9, label=name)
        for i, j in runs(model):
            lo, hi = max(i - 1, 0), min(j, len(t) - 1)
            axes[1].plot(t[lo:hi + 1], h[lo:hi + 1], "--", color=col, lw=1.3,
                         label=None if model_done else "model-filled (gamma-linear)")
            axes[1].axvspan(t[lo], t[hi], color=col, alpha=0.08, lw=0)
            model_done = True
        axes[2].plot(t, d["proper_g"], color=col, lw=1.2, alpha=0.9, label=f"{name} proper")
        axes[2].plot(t, d["accel_g"], ":", color=col, lw=1.0, alpha=0.9, label=f"{name} kinematic")
        if not overlay_done and "g_overlay" in d and d["g_overlay"].notna().any():
            axes[2].plot(t, d["g_overlay"], ".", color="k", ms=3, label="overlay G")
            overlay_done = True
        axes[3].plot(t, d["q_kpa"], color=col, lw=1.3, alpha=0.9, label=name)
    for k, e in enumerate(sorted(events, key=lambda x: x["t"])):
        col = colour.get(e.get("vehicle"), "0.3")
        for ax in axes:
            ax.axvline(e["t"], color=col, ls="--", lw=0.8, alpha=0.6)
        axes[0].annotate(f"{e['label']} {fmt_t(e['t'])}", (e["t"], 1.0),
                         xycoords=axes[0].get_xaxis_transform(), xytext=(2, -3 - 11 * (k % 5)),
                         textcoords="offset points", fontsize=7, va="top", color=col)
        if e["key"] == "max_q" and e.get("value") is not None:
            axes[3].plot([e["t"]], [e["value"]], "o", color="k", ms=5)
            axes[3].annotate(f"Max Q {fmt_t(e['t'])}, {e['value']:.1f} kPa", (e["t"], e["value"]),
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
    fig.savefig(out_png, dpi=100)
    plt.close(fig)

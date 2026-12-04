```python
#!/usr/bin/env python3
"""Physics-based cleaning and proof plot for SpaceX webcast telemetry tracks.

Usage: python clean_plot.py NAME KIND "TITLE"   (KIND: falcon | starship)
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter, MultipleLocator
from scipy.interpolate import PchipInterpolator
from scipy.signal import savgol_filter

G0 = 9.80665
A_MAX_G, V_MAX_KMH, H_MAX_KM = 6.0, 32000.0, 450.0
MAX_GAP_S, SG_WIN, SG_POLY = 5, 7, 2
STATUSES = ("read", "filled", "dropped", "missing")

# US Standard Atmosphere 1976, geopotential layers up to 86 km geometric
R_EARTH, GMR, R_AIR = 6356.766, 34.163195, 287.053
_HB = np.array([0.0, 11.0, 20.0, 32.0, 47.0, 51.0, 71.0, 84.852])
_LR = np.array([-6.5, 0.0, 1.0, 2.8, 0.0, -2.8, -2.0])


def _layer_bases():
    T, P = [288.15], [101325.0]
    for i in range(7):
        dh, L = _HB[i + 1] - _HB[i], _LR[i]
        Tn = T[i] + L * dh
        P.append(P[i] * (np.exp(-GMR * dh / T[i]) if L == 0 else (T[i] / Tn) ** (GMR / L)))
        T.append(Tn)
    return np.array(T), np.array(P)


_TB, _PB = _layer_bases()


def rho_ussa76(alt_km):
    """Air density in kg/m^3 at geometric altitude (km); 0 above 86 km."""
    z = np.clip(np.asarray(alt_km, float), 0.0, None)
    h = R_EARTH * z / (R_EARTH + z)
    i = np.clip(np.searchsorted(_HB, h, side="right") - 1, 0, 6)
    dh, L = h - _HB[i], _LR[i]
    T = _TB[i] + L * dh
    with np.errstate(all="ignore"):
        p = np.where(L == 0, _PB[i] * np.exp(-GMR * dh / _TB[i]),
                     _PB[i] * (T / _TB[i]) ** (-GMR / np.where(L == 0, 1.0, L)))
        rho = p / (R_AIR * T)
    return np.where(np.isnan(z), np.nan, np.where(z > 86.0, 0.0, rho))


def _neighbour_outliers(ok, viol):
    """Drop samples that violate viol(a, b) against BOTH nearest valid neighbours,
    iterating until stable. An end sample is dropped only if its sole neighbour
    is itself consistent with the next valid sample."""
    ok = ok.copy()
    while True:
        idx = np.flatnonzero(ok)
        if len(idx) < 3:
            return ok
        bad = np.array([viol(a, b) for a, b in zip(idx[:-1], idx[1:])], bool)
        flag = np.zeros(len(idx), bool)
        flag[1:-1] = bad[:-1] & bad[1:]
        flag[0] = bad[0] and not bad[1]
        flag[-1] = bad[-1] and not bad[-2]
        if not flag.any():
            return ok
        ok[idx[flag]] = False


def _mono_keep(y, rel, abs_tol):
    """Keep-mask of the longest non-decreasing chain (within tolerance), so a
    single high misread is removed instead of the good samples after it."""
    n = len(y)
    if n < 2:
        return np.ones(n, bool)
    best, prev = np.ones(n, int), np.full(n, -1)
    for i in range(1, n):
        cand = np.flatnonzero(y[i] >= y[:i] * (1.0 - rel) - abs_tol)
        if len(cand):
            j = cand[np.argmax(best[cand])]
            best[i], prev[i] = best[j] + 1, j
    keep = np.zeros(n, bool)
    i = n - 1 - int(np.argmax(best[::-1]))
    while i >= 0:
        keep[i] = True
        i = prev[i]
    return keep


def _fill(c, y, ok):
    """PCHIP-fill interior runs of at most MAX_GAP_S invalid samples."""
    out = np.where(ok, y, np.nan)
    status = np.where(ok, "read", np.where(np.isfinite(y), "dropped", "missing")).astype(object)
    idx = np.flatnonzero(ok)
    if len(idx) >= 2:
        f = PchipInterpolator(c[idx], y[idx])
        for a, b in zip(idx[:-1], idx[1:]):
            if 1 < b - a <= MAX_GAP_S + 1:
                out[a + 1:b] = f(c[a + 1:b])
                status[a + 1:b] = "filled"
    return out, status


def _accel_g(v_kmh):
    """Savitzky-Golay derivative over each contiguous finite run (1 s grid)."""
    a = np.full(len(v_kmh), np.nan)
    edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(v_kmh), False]))
    for i, j in zip(edges[::2], edges[1::2]):
        ms = v_kmh[i:j] / 3.6
        if j - i >= SG_WIN:
            a[i:j] = savgol_filter(ms, SG_WIN, SG_POLY, deriv=1, delta=1.0)
        elif j - i >= 2:
            a[i:j] = np.gradient(ms)
    return a / G0


def _alt_step(a, b):
    """Display resolution (km) shared by two altitude readings."""
    for s in (1.0, 0.1):
        if all(abs(x / s - round(x / s)) < 1e-6 for x in (a, b)):
            return s
    return 0.0


def _segments(veh):
    return (veh != veh.shift()).cumsum().to_numpy()


def _liftoff_mask(d):
    """Mask of the segment containing liftoff (T+0, else the first segment) and its t0."""
    c, seg = d["clock"].to_numpy(float), _segments(d["vehicle"])
    s = seg[int(np.argmin(np.abs(c)))] if c.min() <= 0 <= c.max() else seg[0]
    m = seg == s
    return m, max(c[m][0], 0.0)


def max_q(d):
    m, t0 = _liftoff_mask(d)
    c, q = d["clock"].to_numpy(float), d["q_kpa"].to_numpy(float)
    m = m & (c >= t0) & (c <= t0 + 150) & np.isfinite(q)
    if not m.any():
        return {"time_s": None, "kpa": None}
    i = np.flatnonzero(m)[np.argmax(q[m])]
    return {"time_s": float(c[i]), "kpa": round(float(q[i]), 3)}


def g_compare(d):
    """Median |overlay G - derived G| from T+0 to peak speed of the liftoff segment."""
    m, t0 = _liftoff_mask(d)
    c, v = d["clock"].to_numpy(float), d["speed_kmh"].to_numpy(float)
    a, g = d["accel_g"].to_numpy(float), d["g_overlay"].to_numpy(float)
    if not (m & np.isfinite(v)).any():
        return {"n": 0, "median_abs_diff_g": None}
    t_peak = c[np.flatnonzero(m)[np.nanargmax(v[m])]]
    m = m & (c >= t0) & (c <= t_peak) & np.isfinite(a) & np.isfinite(g)
    med = round(float(np.median(np.abs(g[m] - a[m]))), 3) if m.any() else None
    return {"n": int(m.sum()), "median_abs_diff_g": med}


def clean(df, kind):
    if kind not in ("falcon", "starship"):
        raise ValueError("kind must be 'falcon' or 'starship'")
    d = df.dropna(subset=["clock"]).copy()
    if d.empty:
        raise ValueError("no rows with a valid clock")
    d["clock"] = d["clock"].round().astype(int)
    d = d.drop_duplicates("clock", keep="first").set_index("clock").sort_index()
    d = d.reindex(np.arange(d.index.min(), d.index.max() + 1)).rename_axis("clock")
    d["vehicle"] = d["vehicle"].ffill().bfill().fillna("unknown").astype(str)
    c = d.index.to_numpy(float)
    raw_v = pd.to_numeric(d["speed_kmh"], errors="coerce").to_numpy(float)
    raw_h = pd.to_numeric(d["alt_km"], errors="coerce").to_numpy(float)
    n, seg = len(d), _segments(d["vehicle"])
    c0, t_asc = c[0], max(c[0], 0.0)
    v, h, acc = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    vs, hs = np.empty(n, object), np.empty(n, object)
    for s in np.unique(seg):
        m = np.flatnonzero(seg == s)
        sl = slice(m[0], m[-1] + 1)
        cs, rv, rh = c[sl], raw_v[sl], raw_h[sl]
        # speed: range, 6 g to both neighbours, early-ascent monotonicity
        ms = rv / 3.6
        ok = np.isfinite(rv) & (rv >= 0) & (rv <= V_MAX_KMH)
        ok = _neighbour_outliers(ok, lambda a, b: abs(ms[b] - ms[a]) / (cs[b] - cs[a]) > A_MAX_G * G0)
        w = np.flatnonzero(ok & (cs <= t_asc + 120))
        ok[w[~_mono_keep(rv[w], 0.015, 0.0)]] = False
        v[sl], vs[sl] = _fill(cs, np.where(ok | np.isnan(rv), rv, rv), ok)
        acc[sl] = _accel_g(v[sl])
        # altitude: range, vertical rate vs speed, early monotonicity (first segment)
        vk = v[sl] / 3600.0

        def too_steep(a, b):
            span = vk[a:b + 1]
            if np.isnan(span).any():
                return False
            lim = 1.05 * span.max() * (cs[b] - cs[a]) + 0.2 + _alt_step(rh[a], rh[b])
            return abs(rh[b] - rh[a]) > lim

        ok = np.isfinite(rh) & (rh >= 0) & (rh <= H_MAX_KM)
        ok = _neighbour_outliers(ok, too_steep)
        if s == seg[0]:
            w = np.flatnonzero(ok & (cs <= c0 + 90))
            ok[w[~_mono_keep(rh[w], 0.0, 0.15)]] = False
        h[sl], hs[sl] = _fill(cs, rh, ok)
    g = pd.to_numeric(d["g_overlay"], errors="coerce").to_numpy(float) \
        if kind == "falcon" and "g_overlay" in d else np.full(n, np.nan)
    out = pd.DataFrame({
        "clock": d.index.to_numpy(), "t": d["t"].to_numpy() if "t" in d else np.nan,
        "vehicle": d["vehicle"].to_numpy(), "speed_kmh_raw": raw_v, "alt_km_raw": raw_h,
        "speed_kmh": v, "alt_km": h, "speed_status": vs, "alt_status": hs,
        "accel_g": acc, "g_overlay": g,
        "q_kpa": 0.5 * rho_ussa76(h) * (v / 3.6) ** 2 / 1000.0})
    out.attrs["max_q"] = max_q(out)
    if kind == "falcon":
        out.attrs["g_overlay_vs_derived"] = g_compare(out)
    return out


def _fmt_t(x, _=None):
    s = int(round(abs(x)))
    return f"T{'-' if x < -0.5 else '+'}{s // 60}:{s % 60:02d}"


def make_plot(df_clean, name, title, out_png):
    d = df_clean
    c = d["clock"].to_numpy(float)
    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(1600 / 120, 1200 / 120), dpi=120,
                             constrained_layout=True)
    for ax, col, st, color, lab in ((axes[0], "speed_kmh", "speed_status", "tab:blue", "Speed (km/h)"),
                                    (axes[1], "alt_km", "alt_status", "tab:green", "Altitude (km)")):
        ax.plot(c, d[col], color=color, lw=1.3)
        f = (d[st] == "filled").to_numpy()
        if f.any():
            ax.plot(c[f], d[col].to_numpy()[f], "o", ms=3.5, mfc="none", mec="tab:red", mew=0.8,
                    label="filled (PCHIP)")
            ax.legend(loc="lower right", fontsize=8, frameon=False)
        ax.set_ylabel(lab)
    axes[2].plot(c, d["accel_g"], color="tab:purple", lw=1.2, label="derived from speed")
    if "g_overlay" in d and d["g_overlay"].notna().any():
        axes[2].plot(c, d["g_overlay"], ":", color="tab:orange", lw=1.4, label="overlay G")
    axes[2].axhline(0, color="0.6", lw=0.6)
    axes[2].legend(loc="upper right", fontsize=8, frameon=False)
    axes[2].set_ylabel("Acceleration (g)")
    axes[3].plot(c, d["q_kpa"], color="tab:brown", lw=1.3)
    axes[3].set_ylabel("Dynamic pressure (kPa)")
    mq = max_q(d)
    if mq["time_s"] is not None:
        axes[3].axvline(mq["time_s"], color="k", ls="--", lw=0.9)
        axes[3].plot([mq["time_s"]], [mq["kpa"]], "o", color="k", ms=5)
        axes[3].annotate(f"Max Q {_fmt_t(mq['time_s'])}, {mq['kpa']:.1f} kPa", (mq["time_s"], mq["kpa"]),
                         xytext=(8, -4), textcoords="offset points", fontsize=9, va="top")
    veh = d["vehicle"].to_numpy()
    for i in np.flatnonzero(veh[1:] != veh[:-1]) + 1:
        for ax in axes:
            ax.axvline(c[i], color="0.35", ls=":", lw=0.9)
        axes[0].annotate(str(veh[i]), (c[i], 1.0), xycoords=axes[0].get_xaxis_transform(),
                         xytext=(3, -3), textcoords="offset points", fontsize=7, va="top", color="0.25")
    span = max(c[-1] - c[0], 1.0)
    step = next((s for s in (10, 30, 60, 120, 300, 600, 1200, 1800) if span / s <= 12), 3600)
    for ax in axes:
        ax.grid(alpha=0.25, lw=0.5)
        ax.margins(x=0.01)
    axes[3].xaxis.set_major_locator(MultipleLocator(step))
    axes[3].xaxis.set_major_formatter(FuncFormatter(_fmt_t))
    axes[3].set_xlabel("Mission time")
    fig.suptitle(title or name, fontsize=13)
    fig.text(0.995, 0.003, name, ha="right", va="bottom", fontsize=7, color="0.4")
    fig.savefig(out_png, dpi=120)
    plt.close(fig)


def _num(x, nd=3):
    return round(float(x), nd) if x is not None and np.isfinite(x) else None


def main(argv):
    if len(argv) != 4 or argv[2] not in ("falcon", "starship"):
        print('usage: python clean_plot.py NAME KIND "TITLE"  (KIND: falcon | starship)', file=sys.stderr)
        return 2
    name, kind, title = argv[1:]
    d = clean(pd.read_csv(Path("out") / f"{name}_tracks_raw.csv"), kind)
    Path("out").mkdir(exist_ok=True)
    Path("plots").mkdir(exist_ok=True)
    d.to_csv(Path("out") / f"{name}_clean.csv", index=False)
    make_plot(d, name, title, Path("plots") / f"{name}_proof.png")
    summary = {
        "n_samples": int(len(d)),
        "speed_status": {k: int((d["speed_status"] == k).sum()) for k in STATUSES},
        "alt_status": {k: int((d["alt_status"] == k).sum()) for k in STATUSES},
        "max_q": d.attrs["max_q"],
        "peak_speed_kmh": _num(d["speed_kmh"].max(), 1),
        "peak_alt_km": _num(d["alt_km"].max(), 2),
        "max_accel_g": _num(d["accel_g"].max()),
    }
    if kind == "falcon":
        summary["g_overlay_vs_derived"] = d.attrs["g_overlay_vs_derived"]
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

- **Altitude rate check deviates from the spec:** I added one display step (1 km for whole-number readings, 0.1 km for one-decimal readings) to the 5 percent plus 0.2 km margin. Without it, a correct whole-km altitude tick at low speed (e.g. 1 km to 2 km at 100 m/s) would be rejected as an outlier.
- **Ascent windows:** the 120 s speed rule covers clock up to max(first clock, 0) + 120 and is checked inside each segment. Violations are resolved by keeping the longest non-decreasing chain, so one high misread is flagged rather than the good samples after it.
- **Segment-end outliers:** a first or last sample of a segment has only one neighbour. It is flagged only if it violates the limit against that neighbour and the neighbour agrees with the next valid sample.
- **Gaps, powered ascent and Max Q:** a fillable gap is a run of at most 5 invalid samples between two valid ones in the same segment. "Powered ascent" for the G comparison is T+0 to peak speed in the liftoff segment. The Max Q window starts at max(segment start, 0).

The script has not been run against real track files.
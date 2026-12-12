You are the code writer for an open-source Python package `flightreplay` (Python 3.13; numpy, pandas, scipy, matplotlib, opencv available; ffmpeg binary on PATH). I am the director: I run, test and verify everything you write against real data, so be exact and keep it debuggable. It turns a SpaceX launch webcast video file into telemetry (speed, altitude, accelerations, dynamic pressure, events, approximate ground track) read from the on-screen overlay.

ALREADY WRITTEN (do not rewrite; import them):
- `flightreplay/glyphs.py`: `read_strips(bar_dir, lib_path=DEFAULT_LIB, workers=8) -> DataFrame` with columns t (int video second, from strip filename), kind ("gauge"|"clock"), cx, cy, text, value, min_score, n_glyphs, x, y, w, h.
- `flightreplay/readings.py` (source below): `assemble(groups_df) -> DataFrame`, one row per strip time t, columns t, clock_txt, clock_signed (usually NaN: the sign glyph is rarely read), clock_abs (unsigned mission clock seconds or NaN), cinema (bool), and slots L1, L2, R1, R2 (digit strings or None) with *_present (bool: a gauge group exists in that slot even if unreadable) and *_score.
- `clean_plot.py` (your earlier file, source below; keep its cleaning logic, which is validated: port `clean`, `rho_ussa76`, filters, PCHIP fill into the new physics module, adapting as needed).

STRIPS: bottom 19.4 percent of each frame, sampled at 1 fps, file NNNNN.png where NNNNN = video second. Make them with ffmpeg: `ffmpeg -ss T0 -t DUR -i VIDEO -vf "fps=1,crop=W:CH:0:H-CH" -start_number T0 DIR/%05d.png` with CH = round(H*210/1080); probe W,H with ffprobe.

OVERLAY LAYOUTS (verified on 6 webcasts, 2023 to 2026). Slot contents by vehicle family:
FALCON 9:
 a) early ascent: L1 = stage 1 speed km/h (integer), L2 = stage 1 altitude km (one decimal below 100 km, integer above). R1 = overlay G-force (one decimal, value < 10) on 2025+ overlays, absent on 2023 overlays (then right side empty or caption text). R2 absent.
 b) after stage separation: L1/L2 = stage 1, R1 = stage 2 speed (integer), R2 = stage 2 altitude.
 c) end of webcast "cinema" layout (readings.cinema True): L1 = stage 2 speed, R1 = stage 2 altitude.
STARSHIP:
 a) liftoff to staging: L slots empty (engine icons; L1_present may be True with text None), R1 = stack speed, R2 = stack altitude. The stack is booster plus ship.
 b) after hot staging: L1/L2 = Super Heavy booster speed/altitude; R1 = ship speed; R2 is an engine icon (no ship altitude shown!).
 c) after booster flight ends (about T+6:40): L1/L2 = ship speed/altitude; R slots are icons.
 Ship altitude is therefore missing between staging (about T+2:40) and (c). Booster L readings start a little after staging.
Family auto detection: in the first 60 s after liftoff, Starship has R1 and R2 numeric and no numeric L1; Falcon has numeric L1 and L2.

WRITE THESE MODULES (each with docstrings; total under about 1000 lines; no TODO bodies; ASCII hyphens only, no other dash characters anywhere):

1. `flightreplay/timebase.py`: `fit_offset(readings) -> (offset, info)`. Mission time = video_t - offset. Robust method: candidate offsets (t - clock_abs) assuming T+, histogram with 1 s bins, pick the mode, refine with the median of candidates within 1.5 s of the mode; strips whose clock implies T- satisfy t + clock_abs close to offset (count them in info). Then `add_mission_time(readings, offset)` adding `mt = round(t - offset)` (int) and `clock_ok` flag (clock agrees within 1.5 s, or clock missing). Liftoff = mt 0. Keep strips with mt >= 0 only downstream.

2. `flightreplay/vehicles.py`: `detect_family(r)` and `build_tracks(r, family) -> dict[str, DataFrame]` with columns mt, speed_kmh, alt_km, g_overlay (Falcon only), source_slot. Tracks: Falcon -> "stage1", "stage2"; Starship -> "booster", "ship". Before separation both tracks contain the same stack readings (Falcon stage1 slots; Starship R1/R2). Separation time = first mt where the second vehicle's own readings appear (Falcon: R1 integer and R2 present; Starship: numeric L1 while R1 numeric). Starship (c) assignment: when R1 is not numeric and L1 numeric after separation, the L reading belongs to the ship if it is within 6 percent of the last ship speed (continuity), else to the booster. Drop duplicate mt keeping the first. Parse numbers safely.

3. `flightreplay/physics.py`:
 - `clean_track(df, track_kind)` from the validated clean() (speed and altitude outlier filters, PCHIP fill of gaps up to 5 s, statuses read/filled/dropped/missing) on a 1 s grid.
 - `fill_altitude_model(df)`: for a gap in altitude longer than 5 s with valid anchors on both sides (h_a at t_a, h_b at t_b) and speed available through the gap, integrate dh/dt = v(t) sin(gamma(t)) with gamma linear in time from gamma_a (estimated from the last 10 s before the gap: sin gamma = (dh/dt)/v) to an unknown gamma_b chosen by root finding (brentq on [-30, 60] degrees) so the integral reaches h_b. Mark those samples alt_status "model". If no right anchor exists, extrapolate holding gamma constant but cap at 30 s and mark "model". Return the df plus a list of dicts describing each filled span (t_a, t_b, gamma_a_deg, gamma_b_deg).
 - `derived(df)`: accel_g (along-track kinematic, Savitzky-Golay as in clean_plot), gamma_deg (flight path angle from dh/dt and v, smoothed, clipped), proper_g = accel_g + (g_local/g0) * sin(gamma) with g_local = g0*(R/(R+h))^2 (this is what an accelerometer reads along the velocity vector), q_kpa (USSA76 density, Earth-relative speed, no wind), downrange_km = integral of sqrt(max(v^2 - vdot_h^2, 0)) * R/(R+h) dt using the clean altitude rate.
 - `ground_track(downrange_km, lat0, lon0, azimuth_deg)` on a sphere R = 6371 km (great-circle destination formula) -> lat, lon arrays.
 - `events(tracks, family)` returning a list of {key, label, t, value, vehicle, method}: liftoff (t 0); max_q on the liftoff stack (first 150 s, peak q); meco (Falcon stage1, Starship booster): the last second, before separation plus 10 s, at which proper_g > 1.2 followed within 5 s by proper_g < 0.6; stage_sep (from vehicles); seco (Falcon stage2 / Starship ship): after mt 300, the last second with proper_g > 0.6 that is followed by at least 15 s of proper_g < 0.25; peak speed and its time per vehicle; apogee only if altitude peaks inside the data. Use NaN-safe code and return only events found.
4. `flightreplay/charts.py`: `proof_chart(tracks, events, title, out_png)`: 4 stacked panels (speed, altitude with model-filled spans drawn dashed and shaded, acceleration with proper_g solid, kinematic dotted and g_overlay as markers when present, dynamic pressure), one colour per vehicle, vertical lines with labels for events, x axis as T+m:ss, 1600x1200 px.
5. `flightreplay/pipeline.py`: `run(video=None, strips_dir=None, out_dir, t0=None, t1=None, family="auto", name=None, title=None, site=None, azimuth=None, keep_strips=False)`: make strips (whole video if t0/t1 are None) into a temp dir under out_dir, read, assemble, timebase, tracks, clean, model fill, derived, events, ground track (only if site and azimuth given; site may be a key of SITES = {"slc4e": ("SLC-4E, Vandenberg", 34.632, -120.611), "slc40": ("SLC-40, Cape Canaveral", 28.5619, -80.5772), "lc39a": ("LC-39A, Kennedy", 28.6082, -80.6041), "starbase": ("Starbase Pad, Texas", 25.9960, -97.1550)} or "lat,lon"). Writes out_dir/telemetry.csv (long format, one row per vehicle per second, all columns), out_dir/telemetry.json (schema below), out_dir/chart.png; returns the JSON dict. Delete the temp strips unless keep_strips.
   telemetry.json schema: {"schema": "flightreplay/1", "meta": {"name","title","family","site": {"name","lat","lon"} or null,"azimuth_deg" or null,"clock_offset_s","n_strips","assumptions": [strings stating every modelling assumption: Earth-relative speed, no wind, USSA76, flat azimuth great circle, gamma-linear altitude model, proper acceleration definition],"tool": "flightreplay 0.1.0"}, "events": [...], "vehicles": {"stage1": {"t": [...], "speed_kmh": [...], "alt_km": [...], "alt_status": [...], "speed_status": [...], "accel_g": [...], "proper_g": [...], "g_overlay": [...], "gamma_deg": [...], "q_kpa": [...], "downrange_km": [...], "lat": [...], "lon": [...]}, ...}, "fills": [...]}. Use null for NaN, round floats sensibly (speed 0.1, alt 0.01, g 0.001, q 0.01, lat/lon 1e-5).
6. `flightreplay/cli.py` with `main()` (argparse, entry point `flightreplay`): subcommands `extract VIDEO -o OUT [--t0 --t1 --family --name --title --site --azimuth --keep-strips]`, `from-strips DIR -o OUT [...same]`, `bundle OUT1 OUT2 ... -o VIEWER_DATA_DIR` (copies each telemetry.json to VIEWER_DATA_DIR/<name>.json and writes VIEWER_DATA_DIR/index.json listing name, title, family, file). Print a short human summary after extract (peak speed, max q time and value, events table).

Return each file as a separate fenced block preceded by a line `=== FILE: path ===`. After the files, at most 6 bullets of assumptions or deviations.

readings.py source:
```python
"""Assemble per-strip gauge readings from glyph groups (director glue code, Grok Bot).

Slots: L1, L2 (left gauge pair), R1, R2 (right gauge pair), by position as a fraction of strip width.
'cinema' is True for the centred end-of-webcast layout (one number left of centre, one right)."""
import re
import numpy as np
import pandas as pd

BINS = {"L1": (0.04, 0.115), "L2": (0.12, 0.205), "R1": (0.78, 0.875), "R2": (0.88, 0.96)}


def _clock_abs(x):
    if not isinstance(x, str) or not re.fullmatch(r"\d{6}", x):
        return np.nan
    return int(x[:2]) * 3600 + int(x[2:4]) * 60 + int(x[4:])


def assemble(groups):
    """groups: DataFrame (or CSV path) from glyphs.read_strips. One row per strip time t."""
    d = pd.read_csv(groups, dtype={"text": str}) if isinstance(groups, str) else groups.copy()
    d["text"] = d["text"].map(lambda s: s if isinstance(s, str) and s != "None" else None)
    d["value"] = pd.to_numeric(d["value"], errors="coerce")
    rows = []
    for t, g in d.groupby("t"):
        r = {"t": int(t), "clock_txt": None, "clock_signed": np.nan, "cinema": False}
        c = g[g.kind == "clock"]
        if len(c):
            r["clock_txt"] = c.iloc[0].text
            r["clock_signed"] = c.iloc[0].value
        gg = g[(g.kind == "gauge") & (g.cy > 0.5) & (g.cy < 0.75)].sort_values("cx")
        for f in BINS:
            r[f] = None; r[f + "_present"] = False; r[f + "_score"] = np.nan
        used = set()
        for f, (lo, hi) in BINS.items():
            sel = gg[(gg.cx >= lo) & (gg.cx < hi)]
            if len(sel):
                sel = sel.assign(_ok=sel.text.notna().astype(int)).sort_values(["_ok", "n_glyphs"], ascending=False)
                row = sel.iloc[0]; used.add(sel.index[0])
                r[f] = row.text
                r[f + "_present"] = True; r[f + "_score"] = row.min_score
        left_over = gg[~gg.index.isin(used) & gg.text.notna()]
        if not any(r[f + "_present"] for f in BINS) and len(left_over):
            lo_ = left_over[left_over.cx < 0.5]; ro_ = left_over[left_over.cx >= 0.5]
            if len(lo_) and len(ro_):
                r["cinema"] = True
            if len(lo_): r["L1"] = lo_.iloc[0].text; r["L1_present"] = True; r["L1_score"] = lo_.iloc[0].min_score
            if len(ro_): r["R1"] = ro_.iloc[0].text; r["R1_present"] = True; r["R1_score"] = ro_.iloc[0].min_score
        rows.append(r)
    r = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)
    r["clock_abs"] = r.clock_txt.map(_clock_abs)
    return r
```

clean_plot.py source (yours, validated):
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

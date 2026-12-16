"""Shared synthetic-track helpers for the flightreplay physics tests (no footage needed)."""
import os
import sys
import types

# round 23: the numeric code path that verify_all.py and CI use (scripts/numeric_env.py), set before
# numpy is imported, so that tests comparing a redraw with a committed output agree on any processor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numeric_env  # noqa: E402
numeric_env.apply()
sys.path.pop(0)

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest

from flightreplay.physics import clean_track

G0 = 9.80665
T_MECO, T_SES, T_SECO = 160.0, 170.0, 500.0
GAMMA_MECO = 52.5


def gamma_deg(t):
    """Flight path angle: vertical to T+10, linear pitch-over to MECO, then exponential decay."""
    t = np.asarray(t, float)
    g1 = 90.0 - 35.0 * (np.clip(t, 10.0, T_MECO) - 10.0) / 140.0
    g2 = GAMMA_MECO * np.exp(-(t - T_MECO) / 40.0)
    return np.where(t <= T_MECO, g1, g2)


def accel_ms2(t, relight=None):
    """Along-track kinematic acceleration of the 2-stage-like ascent (m/s^2).
    Stage 1 0.3..2.65 g, ballistic coast, stage 2 0.6..2.6 g, zero after SECO,
    optional 0.5 g relight strictly after t = relight."""
    t = np.asarray(t, float)
    gam = np.radians(gamma_deg(t))
    a1 = 0.3 + 2.2 * t / 150.0
    a2 = 0.6 + 2.0 * (t - T_SES) / (T_SECO - T_SES)
    a = np.where(t < T_MECO, a1,
                 np.where(t < T_SES, -np.sin(gam), np.where(t < T_SECO, a2, 0.0)))
    if relight is not None:
        a = np.where(t > relight, 0.5, a)
    return a * G0


def integrate(accel_fn, gamma_fn, t_end, sub=50):
    """Integrate speed and altitude on a fine grid; return truth sampled at 1 s."""
    n = int(t_end) * sub
    tf = np.arange(n + 1) / float(sub)
    dt = 1.0 / sub
    a = accel_fn(tf)
    gd = gamma_fn(tf)
    v = np.r_[0.0, np.cumsum(0.5 * (a[1:] + a[:-1]) * dt)]
    rate = v * np.sin(np.radians(gd))
    h = np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]) * dt)] / 1000.0
    s = slice(None, None, sub)
    return pd.DataFrame({"mt": np.arange(int(t_end) + 1), "v_kmh": v[s] * 3.6,
                         "h_km": h[s], "gamma_deg": gd[s]})


def ascent(t_end=520, relight=None):
    return integrate(lambda t: accel_ms2(t, relight), gamma_deg, t_end)


def _coast_accel(t):
    """2 g, smooth tail-off 90..100 s, exact zero 100..120 s, smooth restart to 1.5 g."""
    t = np.asarray(t, float)
    a = np.where(t < 90.0, 2.0,
                 np.where(t < 100.0, 2.0 * (100.0 - t) / 10.0,
                          np.where(t <= 120.0, 0.0,
                                   np.where(t < 130.0, 1.5 * (t - 120.0) / 10.0, 1.5))))
    return a * G0


def _coast_gamma(t):
    t = np.asarray(t, float)
    return 90.0 - 80.0 * (np.clip(t, 10.0, 100.0) - 10.0) / 90.0


def smooth_coast(t_end=160):
    return integrate(_coast_accel, _coast_gamma, t_end)


def overlay_raw(truth):
    """Raw track rounded like the overlay: integer km/h, 0.1 km below 100 km, integer km above."""
    h = truth["h_km"].to_numpy(float)
    alt = np.where(h < 100.0, np.round(h, 1), np.round(h))
    n = len(truth)
    return pd.DataFrame({"mt": truth["mt"].to_numpy(int),
                         "speed_kmh": np.round(truth["v_kmh"].to_numpy(float)),
                         "alt_km": alt, "g_overlay": np.full(n, np.nan),
                         "source_slot": np.full(n, "L", object)})


def make_clean(mt, v_kmh, h_km):
    """Frame shaped like clean_track output (exact values, all status read)."""
    n = len(mt)
    return pd.DataFrame({"mt": np.asarray(mt, int), "speed_kmh": np.asarray(v_kmh, float),
                         "alt_km": np.asarray(h_km, float),
                         "speed_status": np.full(n, "read", object),
                         "alt_status": np.full(n, "read", object)})


def cleaned_like(truth):
    return make_clean(truth["mt"].to_numpy(), truth["v_kmh"].to_numpy(), truth["h_km"].to_numpy())


def boostback_frame(burn=True, t_end=300):
    """First stage in level flight at 100 km: 0..6000 km/h until MECO at 150 s. With burn the
    speed goes linearly 6000 -> 1500 -> 6000 km/h between 160 and 210 s (minimum at 185 s)."""
    mt = np.arange(t_end + 1)
    t = mt.astype(float)
    v = np.where(t < 150.0, 6000.0 * t / 150.0, 6000.0)
    if burn:
        inb = (t >= 160.0) & (t <= 210.0)
        v = np.where(inb, 1500.0 + 4500.0 * np.abs(t - 185.0) / 25.0, v)
    return make_clean(mt, v, np.full(len(mt), 100.0))


@pytest.fixture(scope="session")
def synth():
    return types.SimpleNamespace(
        G0=G0, T_MECO=T_MECO, T_SES=T_SES, T_SECO=T_SECO, gamma_deg=gamma_deg,
        ascent=ascent, smooth_coast=smooth_coast, overlay_raw=overlay_raw,
        make_clean=make_clean, cleaned_like=cleaned_like, boostback_frame=boostback_frame)


@pytest.fixture(scope="session")
def ascent_truth():
    """Exact 1 s truth of the standard ascent, T+0..520 s. Do not mutate."""
    return ascent(520)


@pytest.fixture
def ascent_raw(ascent_truth):
    """Fresh overlay-rounded raw track of the standard ascent."""
    return overlay_raw(ascent_truth)


@pytest.fixture(scope="session")
def ascent_clean(ascent_truth):
    """clean_track output of the pristine overlay-rounded ascent. Do not mutate."""
    return clean_track(overlay_raw(ascent_truth), "stage1")

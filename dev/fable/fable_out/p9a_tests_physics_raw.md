=== FILE: tests/conftest.py ===
```python
"""Shared synthetic-track helpers for the flightreplay physics tests (no footage needed)."""
import types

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
```

=== FILE: tests/test_physics.py ===
```python
"""Tests for flightreplay.physics (areas 1 to 8), synthetic data only."""
import numpy as np
import pytest

from flightreplay import physics as ph

R = 6371.0
VOCAB = {"read", "filled", "dropped", "missing"}


def _ev(evs, key):
    hits = [e for e in evs if e["key"] == key]
    return hits[0] if hits else None


def _nonread(out, col):
    return int((out[col].to_numpy() != "read").sum())


# ------------------------------------------------------------------ 1. atmosphere

@pytest.mark.parametrize("alt_km, rho", [
    (0.0, 1.2250), (11.0, 0.36392), (20.0, 0.088910), (32.0, 0.013225),
    (50.0, 0.0010269), (80.0, 1.846e-5)])
def test_rho_ussa76_table(alt_km, rho):
    assert float(ph.rho_ussa76(alt_km)) == pytest.approx(rho, rel=0.005)


def test_rho_zero_above_86_km():
    assert float(ph.rho_ussa76(85.9)) > 0.0
    out = ph.rho_ussa76(np.array([86.5, 100.0, 400.0]))
    assert out.shape == (3,)
    assert np.all(out == 0.0)


def test_rho_nan_in_nan_out():
    out = ph.rho_ussa76(np.array([0.0, np.nan, 90.0]))
    assert out[0] == pytest.approx(1.2250, rel=0.005)
    assert np.isnan(out[1])
    assert out[2] == 0.0
    assert np.isnan(float(ph.rho_ussa76(np.nan)))


def test_rho_monotonic_and_clipped_below_zero():
    z = np.linspace(0.0, 86.0, 200)
    assert np.all(np.diff(ph.rho_ussa76(z)) < 0.0)
    assert float(ph.rho_ussa76(-2.0)) == pytest.approx(float(ph.rho_ussa76(0.0)), rel=1e-12)


# ------------------------------------------------------------------ 2. runs

@pytest.mark.parametrize("mask, expected", [
    ([], []),
    ([False, False], []),
    ([True, True, True], [(0, 3)]),
    ([False, True, False], [(1, 2)]),
    ([True, True, False, True], [(0, 2), (3, 4)]),
    ([False, True, True, False, False, True, True, True], [(1, 3), (5, 8)]),
])
def test_runs(mask, expected):
    got = ph.runs(mask)
    assert got == expected
    assert all(isinstance(i, int) and isinstance(j, int) for i, j in got)


def test_runs_accepts_numpy_and_covers_mask():
    mask = np.array([1, 0, 1, 1, 0, 0, 1], bool)
    rebuilt = np.zeros(len(mask), bool)
    for i, j in ph.runs(mask):
        rebuilt[i:j] = True
    assert np.array_equal(rebuilt, mask)


# ------------------------------------------------------------------ 3. clean_track

def test_clean_track_pristine_ascent_untouched(ascent_raw, ascent_clean):
    out = ascent_clean
    assert len(out) == len(ascent_raw) == 521
    assert (out["speed_status"] == "read").all()
    assert (out["alt_status"] == "read").all()
    assert np.array_equal(out["speed_kmh"].to_numpy(), ascent_raw["speed_kmh"].to_numpy())
    assert np.array_equal(out["alt_km"].to_numpy(), ascent_raw["alt_km"].to_numpy())
    assert np.array_equal(out["speed_kmh_raw"].to_numpy(), ascent_raw["speed_kmh"].to_numpy())
    for ch in ("speed", "alt"):
        st = out.attrs["clean_stats"][ch]
        assert st["valid"] == 521 and st["kept"] == 521
        assert st["neighbour"] + st["monotonic"] + st["gate"] + st["stuck"] + st["residual"] == 0


def _plant_speed_drop_last_digit(raw):
    k = 100
    return "speed_kmh", k, float(int(raw.loc[k, "speed_kmh"]) // 10)


def _plant_alt_decimal_shift(raw):
    k = 100
    return "alt_km", k, round(float(raw.loc[k, "alt_km"]) / 10.0, 1)


def _plant_speed_extra_digit(raw):
    k = 60
    return "speed_kmh", k, float(raw.loc[k, "speed_kmh"]) * 10.0 + 7.0


def _plant_alt_8_to_6(raw):
    alt = raw["alt_km"].to_numpy(float)
    for k in np.flatnonzero((alt >= 78.0) & (alt < 90.0)):
        whole, frac = ("%.1f" % alt[k]).split(".")
        if "8" in whole:
            return "alt_km", int(k), float(whole.replace("8", "6", 1) + "." + frac)
    raise AssertionError("no altitude reading with an 8 near 78 km")


@pytest.mark.parametrize("plant", [_plant_speed_drop_last_digit, _plant_alt_decimal_shift,
                                   _plant_speed_extra_digit],
                         ids=["speed_drop_last_digit", "alt_decimal_shift", "speed_extra_digit"])
def test_clean_track_single_gross_misread_is_replaced(plant, ascent_raw, ascent_truth, ascent_clean):
    col, k, bad = plant(ascent_raw)
    good = float(ascent_raw.loc[k, col])
    assert abs(bad - good) > 0.5 * good          # the planted error is gross
    ascent_raw.loc[k, col] = bad
    out = ph.clean_track(ascent_raw, "stage1")
    scol = col.split("_")[0] + "_status"
    truth = float(ascent_truth.loc[k, "v_kmh" if col == "speed_kmh" else "h_km"])
    assert out.loc[k, scol] == "filled"
    assert out.loc[k, col] == pytest.approx(truth, rel=0.01)
    assert out.loc[k, col + "_raw"] == bad
    # exactly one more non-read sample than the pristine track: no collateral damage
    assert _nonread(out, scol) == _nonread(ascent_clean, scol) + 1


def test_clean_track_altitude_digit_swap_8_to_6_flagged(ascent_raw, ascent_truth, ascent_clean):
    col, k, bad = _plant_alt_8_to_6(ascent_raw)
    good = float(ascent_raw.loc[k, col])
    assert 78.0 <= good < 90.0 and good - bad >= 2.0 - 1e-9
    ascent_raw.loc[k, col] = bad
    out = ph.clean_track(ascent_raw, "stage1")
    assert out.loc[k, "alt_status"] in ("filled", "dropped")
    val = float(out.loc[k, "alt_km"])
    assert np.isnan(val) or abs(val - float(ascent_truth.loc[k, "h_km"])) < 1.0
    # the continuity gate may sacrifice a few neighbours of a 2 km misread, but not many
    assert _nonread(out, "alt_status") <= _nonread(ascent_clean, "alt_status") + 8
    assert (out["speed_status"] == ascent_clean["speed_status"]).all()


def test_clean_track_junk_run_fully_dropped(ascent_raw):
    junk = [31.0, 12.0, 45.0, 8.0, 27.0, 19.0]
    assert 4500.0 < ascent_raw.loc[117, "speed_kmh"] < 5500.0
    ascent_raw.loc[118:123, "speed_kmh"] = junk
    out = ph.clean_track(ascent_raw, "stage1")
    assert list(out.loc[118:123, "speed_status"]) == ["dropped"] * 6
    assert out.loc[118:123, "speed_kmh"].isna().all()
    assert list(out.loc[118:123, "speed_kmh_raw"]) == junk
    assert out.loc[117, "speed_status"] == "read" and out.loc[124, "speed_status"] == "read"
    st = out.attrs["clean_stats"]["speed"]
    drops = st["neighbour"] + st["monotonic"] + st["gate"] + st["stuck"] + st["residual"]
    assert st["kept"] == st["valid"] - drops
    assert st["kept"] == int((out["speed_status"] == "read").sum())


def test_clean_track_stuck_speed_dropped_except_first(ascent_raw, ascent_truth):
    stuck = float(ascent_raw.loc[100, "speed_kmh"])
    ascent_raw.loc[100:105, "speed_kmh"] = stuck
    out = ph.clean_track(ascent_raw, "stage1")
    assert out.loc[100, "speed_status"] == "read"
    assert out.loc[100, "speed_kmh"] == stuck
    assert (out.loc[101:105, "speed_status"] != "read").all()
    assert out.loc[106, "speed_status"] == "read"
    truth = ascent_truth.loc[101:105, "v_kmh"].to_numpy()
    got = out.loc[101:105, "speed_kmh"].to_numpy()
    assert np.all(np.isfinite(got))               # a 5 s hole is PCHIP-filled
    assert np.allclose(got, truth, rtol=0.01)
    assert np.all(got > stuck + 30.0)             # the frozen value is gone
    assert out.attrs["clean_stats"]["speed"]["stuck"] == 5


def test_clean_track_orbital_coast_between_burns_kept(synth):
    truth = synth.ascent(560, relight=520)
    raw = synth.overlay_raw(truth)
    plateau = raw.loc[500:520, "speed_kmh"]
    assert plateau.nunique() == 1 and len(plateau) == 21      # 20 s of identical readings
    assert raw.loc[499, "speed_kmh"] < plateau.iloc[0] < raw.loc[521, "speed_kmh"]
    out = ph.clean_track(raw, "stage2")
    assert (out.loc[500:520, "speed_status"] == "read").all()
    assert np.array_equal(out.loc[500:520, "speed_kmh"].to_numpy(), plateau.to_numpy())
    assert out.attrs["clean_stats"]["speed"]["stuck"] == 0


def test_clean_track_smooth_coast_mid_ascent_kept(synth):
    truth = synth.smooth_coast(160)
    raw = synth.overlay_raw(truth)
    plateau = raw.loc[100:120, "speed_kmh"]
    assert plateau.nunique() == 1 and 6000.0 < plateau.iloc[0] < 7500.0
    assert raw.loc[99, "speed_kmh"] < plateau.iloc[0] < raw.loc[121, "speed_kmh"]
    out = ph.clean_track(raw, "stage1")
    assert (out.loc[100:120, "speed_status"] == "read").all()
    assert int((out["speed_status"] == "dropped").sum()) == 0
    assert out.attrs["clean_stats"]["speed"]["stuck"] == 0


def test_clean_track_short_gaps_filled_within_one_percent(ascent_raw, ascent_truth):
    v_gaps = [(50, 50), (80, 81), (110, 112), (200, 203), (300, 304)]
    h_gaps = [(95, 95), (105, 106), (125, 127), (220, 223), (320, 324)]
    for a, b in v_gaps:
        ascent_raw.loc[a:b, "speed_kmh"] = np.nan
    for a, b in h_gaps:
        ascent_raw.loc[a:b, "alt_km"] = np.nan
    out = ph.clean_track(ascent_raw, "stage1")
    for gaps, col, scol, tcol in ((v_gaps, "speed_kmh", "speed_status", "v_kmh"),
                                  (h_gaps, "alt_km", "alt_status", "h_km")):
        for a, b in gaps:
            assert (out.loc[a:b, scol] == "filled").all(), (col, a, b)
            assert np.allclose(out.loc[a:b, col].to_numpy(),
                               ascent_truth.loc[a:b, tcol].to_numpy(), rtol=0.01), (col, a, b)
            assert out.loc[a - 1, scol] == "read" and out.loc[b + 1, scol] == "read"
        assert int((out[scol] == "filled").sum()) == 15
        assert int((out[scol] == "dropped").sum()) == 0


def test_clean_track_six_second_gap_not_filled(ascent_raw):
    ascent_raw.loc[400:405, "speed_kmh"] = np.nan
    out = ph.clean_track(ascent_raw, "stage1")
    assert (out.loc[400:405, "speed_status"] == "missing").all()
    assert out.loc[400:405, "speed_kmh"].isna().all()
    assert out.loc[399, "speed_status"] == "read" and out.loc[406, "speed_status"] == "read"


def test_clean_track_status_vocabulary(ascent_raw):
    ascent_raw.loc[118:123, "speed_kmh"] = [31.0, 12.0, 45.0, 8.0, 27.0, 19.0]   # dropped
    ascent_raw.loc[200:202, "speed_kmh"] = np.nan                                 # filled
    ascent_raw.loc[300:307, "speed_kmh"] = np.nan                                 # missing
    ascent_raw.loc[250:252, "alt_km"] = np.nan
    out = ph.clean_track(ascent_raw, "stage1")
    assert set(out["speed_status"]) == VOCAB
    assert set(out["alt_status"]) <= VOCAB
    assert {"read", "filled"} <= set(out["alt_status"])
    assert out["speed_kmh"].notna().equals(out["speed_status"].isin(["read", "filled"]))
    assert out["alt_km"].notna().equals(out["alt_status"].isin(["read", "filled"]))


def test_clean_track_rejects_bad_kind_and_empty(ascent_raw):
    with pytest.raises(ValueError, match="track_kind"):
        ph.clean_track(ascent_raw, "payload")
    with pytest.raises(ValueError, match="no rows"):
        ph.clean_track(ascent_raw.iloc[0:0], "stage1")


# ------------------------------------------------------------------ 4. altitude model

def _gapped(synth, truth, a, b, speed_too=False):
    d = synth.cleaned_like(truth)
    d.loc[a:b, "alt_km"] = np.nan
    d.loc[a:b, "alt_status"] = "missing"
    if speed_too:
        d.loc[a:b, "speed_kmh"] = np.nan
        d.loc[a:b, "speed_status"] = "missing"
    return d


def test_fill_altitude_model_bridges_60_s_gap(synth, ascent_truth):
    d = _gapped(synth, ascent_truth, 200, 259)
    out, fills = ph.fill_altitude_model(d)
    assert (out.loc[200:259, "alt_status"] == "model").all()
    assert int((out["alt_status"] == "model").sum()) == 60
    err = out.loc[200:259, "alt_km"].to_numpy() - ascent_truth.loc[200:259, "h_km"].to_numpy()
    assert np.max(np.abs(err)) < 3.0
    assert np.all(np.diff(out.loc[199:260, "alt_km"].to_numpy()) > 0.0)   # still climbing
    assert d.loc[200:259, "alt_km"].isna().all()                          # input not mutated
    assert len(fills) == 1
    f = fills[0]
    assert (f["t_a"], f["t_b"], f["speed_interp_s"]) == (199, 260, 0)
    assert f["kind"] == "bridge_quadratic"
    # gamma is fitted over the 10 s before / after the gap, i.e. about 5 s outside it
    assert f["gamma_a_deg"] == pytest.approx(float(synth.gamma_deg(194.0)), abs=1.5)
    assert f["gamma_b_deg"] == pytest.approx(float(synth.gamma_deg(265.0)), abs=1.5)
    assert f["gamma_b_deg"] < f["gamma_mid_deg"] < f["gamma_a_deg"]


def test_fill_altitude_model_gap_without_speed_warns(synth, ascent_truth):
    d = _gapped(synth, ascent_truth, 200, 259, speed_too=True)
    with pytest.warns(UserWarning, match="speed missing"):
        out, fills = ph.fill_altitude_model(d)
    assert fills == []
    assert out.loc[200:259, "alt_km"].isna().all()
    assert (out.loc[200:259, "alt_status"] == "missing").all()
    assert out.loc[199, "alt_km"] == d.loc[199, "alt_km"]


def test_fill_altitude_model_bridges_speed_hole(synth, ascent_truth):
    d = _gapped(synth, ascent_truth, 200, 259)
    d.loc[220:229, "speed_kmh"] = np.nan
    out, fills = ph.fill_altitude_model(d)
    assert len(fills) == 1 and fills[0]["speed_interp_s"] == 10
    assert out.loc[220:229, "speed_kmh"].isna().all()     # the speed column is not filled
    err = out.loc[200:259, "alt_km"].to_numpy() - ascent_truth.loc[200:259, "h_km"].to_numpy()
    assert np.max(np.abs(err)) < 3.0


def test_fill_altitude_model_trailing_gap_extrapolates_30_s(synth, ascent_truth):
    d = _gapped(synth, ascent_truth, 300, 520)
    out, fills = ph.fill_altitude_model(d)
    assert len(fills) == 1
    f = fills[0]
    assert (f["kind"], f["t_a"], f["t_b"]) == ("extrapolation", 299, 329)
    assert f["gamma_a_deg"] == f["gamma_b_deg"] == f["gamma_mid_deg"]
    assert (out.loc[300:329, "alt_status"] == "model").all()
    assert out.loc[330:, "alt_km"].isna().all()
    err = out.loc[300:329, "alt_km"].to_numpy() - ascent_truth.loc[300:329, "h_km"].to_numpy()
    assert np.max(np.abs(err)) < 3.0


def test_fill_altitude_model_leaves_short_gap(synth, ascent_truth):
    d = _gapped(synth, ascent_truth, 200, 202)
    out, fills = ph.fill_altitude_model(d)
    assert fills == []
    assert out.loc[200:202, "alt_km"].isna().all()
    assert "model" not in set(out["alt_status"])


# ------------------------------------------------------------------ 5. derived

def test_derived_proper_g_vertical_constant_speed(synth):
    mt = np.arange(121)
    h = 1.0 + 0.5 * mt                                   # 0.5 km/s straight up
    out = ph.derived(synth.make_clean(mt, np.full(121, 1800.0), h))
    g_rel = (R / (R + h)) ** 2
    assert np.allclose(out["gamma_deg"], 90.0, atol=1e-3)
    assert np.allclose(out["accel_g"], 0.0, atol=1e-6)
    assert np.allclose(out["proper_g"], g_rel, atol=1e-6)
    assert np.all(np.abs(out["proper_g"] - 1.0) < 0.03)


def test_derived_accel_of_2g_ramp(synth):
    mt = np.arange(61)
    v = 2.0 * synth.G0 * 3.6 * mt
    out = ph.derived(synth.make_clean(mt, v, np.full(61, 10.0)))
    assert np.allclose(out["accel_g"], 2.0, atol=1e-3)
    assert np.all(np.abs(out["accel_g"] - 2.0) < 0.05)


def test_derived_q_sea_level_value(synth):
    mt = np.arange(30)
    out = ph.derived(synth.make_clean(mt, np.full(30, 360.0), np.zeros(30)))
    # 0.5 * 1.225 kg/m^3 * (100 m/s)^2 = 6.125 kPa
    assert np.allclose(out["q_kpa"], 6.125, rtol=0.005)


def test_derived_q_matches_half_rho_v2_on_ascent(synth, ascent_truth):
    out = ph.derived(synth.cleaned_like(ascent_truth))
    v = ascent_truth["v_kmh"].to_numpy() / 3.6
    expect = 0.5 * ph.rho_ussa76(ascent_truth["h_km"].to_numpy()) * v ** 2 / 1000.0
    assert np.allclose(out["q_kpa"], expect, rtol=1e-9, atol=1e-12)
    assert 28.0 < out["q_kpa"].max() < 48.0
    assert (out.loc[out["alt_km"] > 86.0, "q_kpa"] == 0.0).all()


def test_derived_downrange_horizontal_flight(synth):
    mt = np.arange(101)
    out = ph.derived(synth.make_clean(mt, np.full(101, 3600.0), np.full(101, 100.0)))
    dr = out["downrange_km"].to_numpy()
    assert dr[0] == 0.0
    assert dr[-1] == pytest.approx(100.0 * R / (R + 100.0), rel=1e-6)
    assert np.allclose(np.diff(dr), R / (R + 100.0), rtol=1e-6)
    assert set(["accel_g", "gamma_deg", "proper_g", "q_kpa", "downrange_km"]) <= set(out.columns)


# ------------------------------------------------------------------ 6. ground track

def test_ground_track_zero_distance_is_site():
    lat, lon = ph.ground_track([0.0], 34.632, -120.611, 155.4)
    assert lat[0] == pytest.approx(34.632, abs=1e-9)
    assert lon[0] == pytest.approx(-120.611, abs=1e-9)


@pytest.mark.parametrize("lat0", [0.0, 28.5619, 34.632])
def test_ground_track_one_degree_north(lat0):
    lat, lon = ph.ground_track(np.array([111.19]), lat0, -80.5772, 0.0)
    assert lat[0] - lat0 == pytest.approx(1.0, abs=1e-4)
    assert lon[0] == pytest.approx(-80.5772, abs=1e-9)


@pytest.mark.parametrize("dist", [50.0, 500.0, 3000.0])
def test_ground_track_due_east_from_equator(dist):
    lat, lon = ph.ground_track(np.array([dist]), 0.0, 10.0, 90.0)
    assert lat[0] == pytest.approx(0.0, abs=1e-9)
    assert lon[0] - 10.0 == pytest.approx(np.degrees(dist / R), rel=1e-9)


def test_ground_track_longitude_wraps():
    lat, lon = ph.ground_track(np.array([0.0, 111.19]), 0.0, 179.5, 90.0)
    assert lon[0] == pytest.approx(179.5, abs=1e-9)
    assert lon[1] == pytest.approx(-179.5, abs=1e-3)
    assert np.all((lon >= -180.0) & (lon < 180.0))


# ------------------------------------------------------------------ 7. events

@pytest.fixture(scope="module")
def ascent_derived(synth, ascent_truth):
    return ph.derived(synth.cleaned_like(ascent_truth))


def test_events_meco_at_planted_cutoff(synth, ascent_derived):
    evs = ph.events({"stage1": ascent_derived}, "falcon")
    meco = _ev(evs, "meco")
    assert meco is not None
    assert abs(meco["t"] - synth.T_MECO) <= 2
    assert meco["vehicle"] == "stage1"
    assert meco["value"] == pytest.approx(float(ascent_derived.loc[meco["t"], "speed_kmh"]), abs=0.06)
    assert ph.find_meco(ascent_derived) == meco["t"]
    assert _ev(evs, "seco") is None                     # no stage2 track given
    assert [e["t"] for e in evs] == sorted(e["t"] for e in evs)
    assert evs[0]["key"] == "liftoff" and evs[0]["t"] == 0


def test_events_meco_attr_takes_precedence(ascent_derived):
    d = ascent_derived.copy()
    d.attrs["meco_t"] = 140
    assert _ev(ph.events({"stage1": d}, "falcon"), "meco")["t"] == 140


def test_events_max_q_at_true_peak(ascent_truth, ascent_derived):
    v = ascent_truth["v_kmh"].to_numpy() / 3.6
    q = 0.5 * ph.rho_ussa76(ascent_truth["h_km"].to_numpy()) * v ** 2 / 1000.0
    t_peak = int(np.argmax(q[:151]))
    assert 45 <= t_peak <= 75                           # sanity of the synthetic profile
    mq = _ev(ph.events({"stage1": ascent_derived}, "falcon"), "max_q")
    assert mq is not None
    assert abs(mq["t"] - t_peak) <= 2
    assert mq["value"] == pytest.approx(float(q[t_peak]), rel=0.01)


def test_events_seco_when_data_ends_4_s_after_cutoff(synth, ascent_truth):
    cut = ascent_truth.iloc[:int(synth.T_SECO) + 5]     # T+0..504
    assert int(cut["mt"].iloc[-1]) == 504
    d = ph.derived(synth.cleaned_like(cut))
    seco = _ev(ph.events({"stage2": d}, "falcon"), "seco")
    assert seco is not None
    assert abs(seco["t"] - synth.T_SECO) <= 2
    assert seco["vehicle"] == "stage2"
    assert seco["value"] == pytest.approx(float(cut["v_kmh"].iloc[-1]), rel=0.01)


def test_events_full_two_stage_sequence(synth, ascent_derived):
    evs = ph.events({"stage1": ascent_derived, "stage2": ascent_derived.copy()}, "falcon")
    meco, ses1, seco = _ev(evs, "meco"), _ev(evs, "ses1"), _ev(evs, "seco")
    assert meco is not None and ses1 is not None and seco is not None
    assert abs(meco["t"] - synth.T_MECO) <= 2
    assert abs(ses1["t"] - synth.T_SES) <= 3
    assert abs(seco["t"] - synth.T_SECO) <= 2
    assert meco["t"] < ses1["t"] < seco["t"]
    peak = [e for e in evs if e["key"] == "peak_speed"]
    assert len(peak) == 2
    assert peak[0]["value"] == pytest.approx(float(ascent_derived["speed_kmh"].max()), abs=0.06)


def test_events_no_seco_while_still_burning(synth, ascent_truth):
    d = ph.derived(synth.cleaned_like(ascent_truth.iloc[:481]))
    evs = ph.events({"stage2": d}, "falcon")
    assert _ev(evs, "seco") is None
    assert _ev(evs, "peak_speed")["t"] == 480


# ------------------------------------------------------------------ 8. boostback

def test_apply_boostback_reverses_downrange(synth):
    d = ph.derived(synth.boostback_frame(burn=True))
    before = d["downrange_km"].to_numpy().copy()
    out = ph.apply_boostback(d, 150)
    bb = out.attrs["boostback"]
    assert bb is not None and bb["kind"] == "burn"
    assert bb["t_flip"] == 185                           # speed minimum inside the burn
    assert abs(bb["t_start"] - 160) <= 3 and abs(bb["t_end"] - 210) <= 3
    dr = out["downrange_km"].to_numpy()
    assert int(np.argmax(dr)) == 185
    assert dr[-1] < dr.max() - 100.0
    assert np.allclose(dr[:186], before[:186], rtol=0, atol=1e-9)
    assert dr[-1] == pytest.approx(2.0 * before[185] - before[-1], abs=1e-6)
    assert np.all(np.diff(dr[186:]) < 0.0)
    assert np.array_equal(d["downrange_km"].to_numpy(), before)   # input not mutated


def test_apply_boostback_without_burn_unchanged(synth):
    d = ph.derived(synth.boostback_frame(burn=False))
    out = ph.apply_boostback(d, 150)
    assert out.attrs["boostback"] is None
    assert np.array_equal(out["downrange_km"].to_numpy(), d["downrange_km"].to_numpy())
    assert np.all(np.diff(out["downrange_km"].to_numpy()) >= 0.0)
    assert out["downrange_km"].iloc[-1] > 350.0


def test_apply_boostback_without_meco_unchanged(synth):
    d = ph.derived(synth.boostback_frame(burn=True))
    out = ph.apply_boostback(d, None)
    assert out.attrs["boostback"] is None
    assert np.array_equal(out["downrange_km"].to_numpy(), d["downrange_km"].to_numpy())


def test_apply_boostback_hidden_in_readout_gap(synth):
    f = synth.boostback_frame(burn=False)
    f.loc[155:199, "speed_kmh"] = np.nan
    f.loc[155:199, "speed_status"] = "missing"
    f.loc[200:, "speed_kmh"] = 2000.0
    out = ph.apply_boostback(ph.derived(f), 150)
    bb = out.attrs["boostback"]
    assert bb is not None and bb["kind"] == "gap"
    assert (bb["t_start"], bb["t_end"]) == (155, 200)
    assert 155 < bb["t_flip"] < 200
    dr = out["downrange_km"].to_numpy()
    assert np.all(np.isfinite(dr))
    assert np.all(np.diff(dr[201:]) < 0.0)
    assert dr[-1] < dr[200] - 40.0
    assert dr[-1] < np.max(dr)
```

Notes
- I did not run this suite. Expected values come from tracing `physics.py` by hand, so a red test on first run can be a real defect or my misprediction.
- The conftest ascent has MECO at 160 s, SES at 170 s and SECO at 500 s, with zero acceleration after SECO, so 78 km and the 100 km display-resolution change sit well clear of the MECO kink.
- 3(e) limitation: by my reading, `_stuck` drops a 20 s constant-speed plateau that is bracketed by abrupt burns of more than about 0.6 g at speeds below roughly 20000 km/h. I did not write that case as a test; the two coast tests (orbital speed with a gentle relight, mid-ascent with smooth throttle shoulders) should both pass. Say if you want the abrupt low-speed case added as a test I expect to fail.
- 3(b) altitude 8->6: a 2 km misread passes the continuity gate, which then drops a few good readings after it before the residual filter removes the misread. The test therefore asserts the misread is not "read", any filled value is within 1 km of truth, and at most 8 collateral non-read samples.
- 3(d): the five stuck samples end up "filled" (a 5 s hole is PCHIP-filled), not "dropped"; the test asserts they are non-read and within 1 percent of truth.
- Events tests use unrounded truth through `derived()`, because 0.1 km altitude rounding alone can move the Max Q argmax by about 2 s.
- The misread tests compare non-read counts against the pristine-track baseline, so they do not depend on 3(a) being fully green.
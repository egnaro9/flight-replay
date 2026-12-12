=== FILE: tests/test_round1_append.py ===
```python
def _r1d_profile():
    """Synthetic single-stage ascent on a 1 s grid, T+0..200. Returns displayed values."""
    import numpy as np

    t = np.arange(0, 201, dtype=float)
    v = 5.0 * t + 0.06 * t ** 2                         # m/s
    sin_g = 1.0 - 0.7 * np.minimum(t, 100.0) / 100.0
    rate = v * sin_g / 1000.0                           # km/s
    h = np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]))]
    g = 1.0 + (5.0 + 0.12 * t) / 9.80665
    return np.rint(v * 3.6), np.round(h, 1), np.round(g, 1)


def _r1d_write_glyphs(path, offset, bad_seconds, clock_error_s):
    """Synthetic glyph CSV with no replay block. The strips at bad_seconds show a clock
    that is wrong by clock_error_s while their gauge values are the true values."""
    import numpy as np
    import pandas as pd

    v, h, g = _r1d_profile()
    rows = []

    def add(t, kind, cx, text, n):
        rows.append(dict(t=t, kind=kind, cx=cx, cy=0.6119, text=text,
                         value=np.nan if kind == "clock" else float(text),
                         min_score=0.97, n_glyphs=n, x=100, y=115, w=60, h=28))

    for mt in range(-10, 201):
        vt = offset + mt
        clock = abs(mt) + (clock_error_s if mt in bad_seconds else 0)
        add(vt, "clock", 0.5055,
            "%02d%02d%02d" % (clock // 3600, clock // 60 % 60, clock % 60), 6)
        if mt >= 0:
            add(vt, "gauge", 0.0703, "%d" % v[mt], 4)
            add(vt, "gauge", 0.1573, "%.1f" % h[mt], 3)
            add(vt, "gauge", 0.8313, "%.1f" % g[mt], 3)
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_clock_mismatch_strips_are_dropped_not_read(tmp_path):
    # kills the DROP_CLOCK_MISMATCH mutant (True -> False lets misread-clock strips reach the tracks)
    import pandas as pd
    import pytest

    from flightreplay import pipeline

    offset = 100
    bad = (80, 110, 140)
    csv = _r1d_write_glyphs(tmp_path / "mismatch.glyphs.csv", offset, bad, 40)
    out = tmp_path / "out"
    doc = pipeline.run(glyphs_csv=str(csv), out_dir=str(out), name="mismatch",
                       family="auto", site="slc40", azimuth=90)

    r = pd.read_csv(out / "readings.csv")
    for mt in bad:
        row = r[r["t"] == offset + mt]
        assert len(row) == 1, mt
        # the strip keeps its true mission second, only its clock text disagrees
        assert int(row["mt"].iloc[0]) == mt
        assert str(row["tb_reason"].iloc[0]) == "clock_mismatch", mt
    assert int((r["tb_reason"] == "clock_mismatch").sum()) == len(bad)
    assert int((r["tb_reason"] == "replay").sum()) == 0

    assert list(doc["vehicles"]) == ["stage1"]
    s1 = doc["vehicles"]["stage1"]
    status = dict(zip(s1["t"], s1["speed_status"]))
    speed = dict(zip(s1["t"], s1["speed_kmh"]))
    v, _, _ = _r1d_profile()
    for mt in bad:
        # dropped strip, 1 s gap interpolated
        assert status[mt] == "filled", mt
        assert speed[mt] == pytest.approx(v[mt], rel=2e-3)
        # neighbours come straight from the overlay
        assert status[mt - 1] == "read", mt - 1
        assert status[mt + 1] == "read", mt + 1
```

I have not run this test, so please run it once with the flag True and once with it False before merging.

The test also asserts things you did not ask for:
- Each bad strip keeps its true mission second in readings.csv.
- There are exactly 3 clock_mismatch rows and no replay rows.
- stage1 is the only vehicle.
- The filled speed is within 0.2 percent of the true value.

Drop any of these if you want the test minimal.
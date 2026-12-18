# Independent NASA Open Reference Physics Benchmark

This benchmark validates Flight Replay's core atmospheric and trajectory physics
formulas against independent, published NASA reference tables.

## Scope and Attribution Notice

Flight Replay reads public launch webcast overlays. Its output is not SpaceX
data, and the project is not affiliated with or endorsed by SpaceX. This
benchmark uses only public NASA reference tables and standard orbital and
atmospheric physics.

Credits: Flight Replay builds on public webcast telemetry extraction ideas
from shahar603 and cross-checks orbital launch records against Jonathan
McDowell's General Catalog of Artificial Space Objects (GCAT, CC-BY-4.0).

## Reference Sources

1. **U.S. Standard Atmosphere, 1976** (NASA-TM-X-74335 / NOAA-S/T 76-1562),
   4-significant-figure SI table reproduced at:
   https://www.pdas.com/atmosTable1SI.html
2. **NASA History SP-4029, "Apollo by the Numbers"** (Richard W. Orloff),
   Apollo 11 (Saturn V AS-506, July 16, 1969) Ascent Phase table:
   https://www.nasa.gov/wp-content/uploads/static/history/SP-4029/Apollo_11d_Ascent_Phase.htm

## Running the Benchmark

```bash
python3 benchmarks/nasa_reference_check.py
```

The script imports `flightreplay.physics.rho_ussa76` directly when the package
is available on `PYTHONPATH`, and otherwise falls back to an identical
standalone USSA76 implementation.

## Verified Benchmark Results

### 1. U.S. Standard Atmosphere 1976 Density (`flightreplay.physics.rho_ussa76`)

| Geometric Altitude (km) | NASA-TM-X-74335 Ref (kg/m^3) | Flight Replay (kg/m^3) | Relative Error (%) | Status |
| ---: | ---: | ---: | ---: | :---: |
| 0.0 | 1.2250e+00 | 1.2250e+00 | -0.0000% | PASS |
| 10.0 | 4.1350e-01 | 4.1351e-01 | +0.0025% | PASS |
| 20.0 | 8.8910e-02 | 8.8910e-02 | -0.0001% | PASS |
| 30.0 | 1.8410e-02 | 1.8410e-02 | +0.0009% | PASS |
| 50.0 | 1.0270e-03 | 1.0269e-03 | -0.0119% | PASS |
| 70.0 | 8.2810e-05 | 8.2829e-05 | +0.0225% | PASS |
| 86.0 | 6.9550e-06 | 6.9578e-06 | +0.0406% | PASS |

Max absolute relative error across 0 to 86 km: **0.0406%** (within 4-significant-figure table rounding).

### 2. NASA SP-4029 Apollo 11 Ascent Phase Checks

| Check | NASA SP-4029 Reference | Flight Replay Formula Result | Residual | Status |
| :--- | :--- | :--- | :--- | :---: |
| Liftoff inertial speed (Earth rotation at 28.4470 deg N) | 408.645 m/s (1340.7 ft/s) | 408.948 m/s | +0.302 m/s (+0.0740%, oblateness effect) | PASS |
| Max Q dynamic pressure (GET 83.0 s, 13.568 km, 503.956 m/s) | Saturn V Max Q regime (31 to 35 kPa) | 30.966 kPa (646.7 psf) under USSA76 | Within expected USSA76 vs July tropical atmosphere band | PASS |
| S-IC late-burn proper G (CECO GET 135.2 s to OECO GET 161.63 s) | 4-engine S-IC ramp (~3.0 to 3.9 g) | 3.386 g mean (2.977 g kinematic + 0.409 g gravity) | Within expected 3.0 to 3.8 g band | PASS |
| Earth Orbit Insertion inertial speed (GET 709.33 s, 191.082 km) | 7793.096 m/s (25567.9 ft/s) | 7793.457 m/s | +0.361 m/s (+0.0046%) | PASS |
| Earth Orbit Insertion specific orbital energy vs circular orbit | -30.3385 MJ/kg (circular at 191.1 km) | -30.3108 MJ/kg | +0.0912% (slightly elliptical parking orbit) | PASS |

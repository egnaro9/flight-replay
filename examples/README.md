# University Rocketry / Student Flight-Computer CSV Adapter

This standalone example shows how collegiate rocketry teams (Spaceport America
Cup, NASA Student Launch, IREC, and university propulsion labs) can apply
Flight Replay's fail-closed verification checks to generic flight-computer CSV
logs (`t_s`, `alt_m`, `vel_ms`, optional `accel_g`).

## Scope Notice

Flight Replay reads public webcast overlays, is not SpaceX data, and is not
affiliated with or endorsed by SpaceX. This adapter brings the same fail-closed
verification rules (clock monotonicity, stuck-sensor freeze detection, physics
continuity, and honest lower-bound vs exact event verdicts) to student
flight-computer logs, which often pair raw sensor telemetry with ground or
onboard launch video.

## Input CSV Schema

| Column | Required | Units | Description |
| :--- | :---: | :--- | :--- |
| `t_s` | Yes | seconds | Mission or flight-computer timestamp |
| `alt_m` | Yes | meters | Altitude AGL (barometer, GPS, or Kalman filter) |
| `vel_ms` | Yes | m/s | Speed magnitude or vertical velocity |
| `accel_g` | No | g | Optional IMU proper acceleration along flight axis |

## Usage

Run the built-in self-test (uses clearly labeled **synthetic example data**,
not real flight telemetry):

```bash
python3 examples/student_rocket_csv_check.py --self-test
```

Audit a real flight-computer CSV:

```bash
python3 examples/student_rocket_csv_check.py --csv my_flight_log.csv
python3 examples/student_rocket_csv_check.py --csv my_flight_log.csv --json
```

## Fail-Closed Apogee Rules

- **`exact`**: Clean, non-frozen altitude samples exist across apogee, no clock
  gap or sensor freeze occurs within +/- 3.0 s of peak altitude, and at least
  3.0 s of post-apogee descent is confirmed.
- **`lower_bound`**: The peak value is reported honestly as a lower bound with
  explicit reasons whenever telemetry ends early, a barometer/sensor freeze
  overlaps the apogee window, or a time gap straddles the peak.
- **`withheld`**: Fewer than 3 clean altitude samples remain after filtering.

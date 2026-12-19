# Private Telemetry Mode: Drop-In Viewer Patch for v6

This folder stages the zero-upload browser enhancements so they can be applied cleanly
to `/workspace/flight-replay-pages-v6-photoreal/` once the v6 build completes.

## Staged Files

- `viewer_patches/_headers`: Cloudflare Pages headers locking `connect-src 'self'`,
  `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.
- `viewer_patches/sim_private_telemetry.js`: Self-contained ES module providing:
  - `showLocalDataBadge(visible, detailText)` for the `LOCAL DATA ONLY · ZERO NETWORK UPLOAD` HUD pill
  - `connectLocalBridge({ onFlight, onError, stream })` for `?local=1` and `?stream=1`
  - `ecefToGeodetic(xM, yM, zM)` for WGS-84 ECEF client-side drop parity
  - `sampleMeasuredAttitude(vehicle, t)` and `sampleMeasuredThrottle(vehicle, t)`
  - `attachCustomChannelPlotter(chartsRoot, rawFlight)` for selectable custom numeric channels

## Quick Apply Command (After v6 Build Finishes)

```bash
cp /workspace/flight-replay/viewer_patches/_headers /workspace/flight-replay-pages-v6-photoreal/_headers
cp /workspace/flight-replay/viewer_patches/sim_private_telemetry.js /workspace/flight-replay-pages-v6-photoreal/sim_private_telemetry.js
```

## Wiring Hooks in `app.js` and `globe.js`

1. **Import the helper at the top of `app.js`:**
   ```js
   import {
     showLocalDataBadge,
     connectLocalBridge,
     sampleMeasuredAttitude,
     sampleMeasuredThrottle,
     attachCustomChannelPlotter,
   } from './sim_private_telemetry.js';
   ```

2. **Show the badge on local CSV drop (`loadLocalCsvText`) and hide on catalog flight load:**
   - Inside `loadLocalCsvText(csvText, fileName)`, after `S.isLocalCsv = true;`:
     ```js
     showLocalDataBadge(true, 'Parsed locally in-tab from ' + (fileName || 'telemetry.csv'));
     S.customPlotter = attachCustomChannelPlotter($('charts-body'), raw);
     ```
   - Inside `exitLocalCsv()` and `loadFlight()`:
     ```js
     showLocalDataBadge(false);
     if (S.customPlotter) { S.customPlotter = null; }
     ```
   - Inside the animation loop (`frame()`), if `S.customPlotter`, call `S.customPlotter.update(S.t)`.

3. **Auto-connect `?local=1` / `?stream=1` during `boot()`:**
   ```js
   if (Q.get('local') === '1') {
     await connectLocalBridge({
       stream: Q.get('stream') === '1',
       onFlight: (raw) => loadNormalizedLocalFlight(raw),
       onError: (err) => hud.notice('LOCAL BRIDGE', err.message, '#ff6b6b', S.wall),
     });
   }
   ```

4. **Measured attitude and throttle hook in `globe.js`:**
   - Before computing physics-derived vehicle orientation and plume scale at time `t`:
     ```js
     const measAtt = sampleMeasuredAttitude(v.raw, t);
     const measThr = sampleMeasuredThrottle(v.raw, t);
     ```
   - When `measAtt` is non-null, apply `measAtt.quat` (or Euler `pitch_deg, yaw_deg, roll_deg`)
     to the vehicle mesh orientation instead of the velocity-vector tangent heuristic.
   - When `measThr` is non-null, drive plume intensity directly from `measThr` (0..1)
     instead of inferring burn state from acceleration.

5. **Rebuild the air-gapped offline tarball and verify zero external CDN URLs:**
   ```bash
   /workspace/flight-replay/scripts/build_offline_bundle.sh \
     /workspace/flight-replay-pages-v6-photoreal \
     /tmp/flight-replay-v6-offline
   ```

# Mobile sheet blur, chase camera vibration and motion fixes (deployed to flightreplay.org)

The deployed site source is the Cloudflare Pages folder, not viewer/. This patch records the exact change set
against the previously deployed files (app.js, globe.js, hud.js, index.html, readout.css, style.css, _headers).

Root causes and fixes:

1. Blurry Events, NOT FULLY ASSESSED (provenance), Export and Imagery sheets on mobile. The #sheet-scrim had
   backdrop-filter blur(2px) and lived at body level, while those sheets live inside #app, which is a fixed
   stacking context. The scrim (z 55) therefore painted over the sheets (z 60 inside #app) and blurred them.
   Fix: scrim moved inside #app, blur removed, mobile sheets are opaque with no backdrop-filter.
2. Earth vibrating in CHASE and ONBOARD at altitude. The procedural camera shake kept its thrust term in vacuum and
   rotated the camera about a fixed look target, so only the distant Earth swung. Fix: shake fades with air density
   (gone by 75 km) and the look target moves with the camera.
3. Near motionless chase view above about 35 km. The sim rig used the x6 exaggerated radius, so the camera sat at
   about 944 km when the HUD said 156 km. Fix: rig altitude follows the telemetry 1:1 above 7 km (exaggerated
   climb below 3 km is kept for the pad logic), plus coastlines and graticule fade in above 35 km.
4. Timeline hidden and bottom padding added for open sheets, plain-language NOT FULLY ASSESSED explanation,
   toasts kept clear of the ALT x6 badge, event caption switches to the live phase after 30 s, and the CSP now
   allows the Cloudflare Insights beacon (script-src static.cloudflareinsights.com, connect-src cloudflareinsights.com).

Apply with: patch -p1 -d <old deployed site> < bh66_mobile_blur_motion.patch  (paths are a/ and b/ prefixed)

// sim_v10_hud.js
// Compact telemetry-derived Navball / Flight-Director HUD and subtle Event Callout Beats.
// Strictly computed from verified state vectors (pitch from flight-path angle, heading from
// launch azimuth, Mach from USSA76 speed of sound, q and axial G from telemetry).
// Zero fabricated roll, zero fabricated gimbal, zero external network requests.

const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

function speedOfSoundKmh(altKm) {
  const a = isNum(altKm) ? Math.max(0, altKm) : 0;
  if (a < 11) return 1225.0 - 14.8 * a;
  if (a < 25) return 1062.0;
  return 1095.0;
}

const CALLOUT_KEYS = new Set(['max_q', 'meco', 'stage_sep', 'fairing_sep', 'seco']);

export class V10Hud {
  constructor() {
    this.navEl = document.getElementById('v10-navball');
    this.calloutEl = document.getElementById('v10-callout');
    this.elHorizon = document.getElementById('v10-nb-horizon');
    this.elPitch = document.getElementById('v10-nb-pitch');
    this.elHdg = document.getElementById('v10-nb-hdg');
    this.elMach = document.getElementById('v10-nb-mach');
    this.elQ = document.getElementById('v10-nb-q');
    this.elG = document.getElementById('v10-nb-g');
    this.elCallTitle = document.getElementById('v10-co-title');
    this.elCallSub = document.getElementById('v10-co-sub');

    this.navEnabled = true;
    this.calloutsEnabled = true;
    this._flightName = null;
    this._prevT = null;
    this._prevMach = null;
    this._fired = new Set();
    this._hideAtWall = -1;
    this._activeKey = null;
    this._initLayout();
  }

  // v10.1: keep the navball below the wrapped top toolbar, and keep the zoom controls clear of the right gauge cluster.
  _initLayout() {
    const place = () => {
      const nav = this.navEl;
      const bars = [document.getElementById('topbar'), document.getElementById('titleblock')].filter(Boolean);
      let bottom = 0;
      for (const b of bars) {
        const r = b.getBoundingClientRect();
        if (r.height > 0 && r.width > 0) bottom = Math.max(bottom, r.bottom);
      }
      // include wrapped toolbar buttons that may extend past the nav box
      const tb = document.getElementById('topbar');
      if (tb) {
        for (const ch of tb.children) {
          const r = ch.getBoundingClientRect();
          if (r.height > 0) bottom = Math.max(bottom, r.bottom);
        }
      }
      if (bottom > 0) {
        document.documentElement.style.setProperty('--topbar-bottom', Math.round(bottom + 10) + 'px');
      }
      if (window.__fr && typeof window.__fr.updateHudLayout === 'function') {
        window.__fr.updateHudLayout();
      }
      const zoom = document.getElementById('zoom-ctl');
      // BH-103: in Split-Screen Proof Mode (and beside the right-hand panels) the zoom controls are anchored by top, so an inline
      // bottom would stretch or squash the flex column and make the buttons shift. Only the default bottom anchored stack dodges the gauges.
      const topAnchored = document.body.classList.contains('split-on') || (zoom && zoom.classList.contains('zc-beside'));
      if (zoom && topAnchored) {
        if (zoom.style.bottom) zoom.style.bottom = '';
      } else if (zoom) {
        const prevBottom = zoom.style.bottom;
        if (prevBottom) zoom.style.bottom = '';
        const zr = zoom.getBoundingClientRect();
        let limit = Infinity;
        for (const g of document.querySelectorAll('.gauge')) {
          if (!g.offsetParent) continue;
          const r = g.getBoundingClientRect();
          if (r.width === 0) continue;
          const horiz = !(r.right < zr.left - 6 || r.left > zr.right + 6);
          if (horiz) limit = Math.min(limit, r.top);
        }
        let want = '';
        if (isFinite(limit) && zr.bottom > limit - 10) {
          const cur = parseFloat(getComputedStyle(zoom).bottom) || 0;
          want = Math.round(cur + (zr.bottom - (limit - 10))) + 'px';
        }
        if (want !== zoom.style.bottom) zoom.style.bottom = want;   // write only on a real change, never a clear and rewrite flicker
      }
    };
    this._placeHud = place;
    const run = () => requestAnimationFrame(place);
    window.addEventListener('resize', run);
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(run);
      for (const id of ['topbar', 'titleblock']) { const e = document.getElementById(id); if (e) ro.observe(e); }
      document.querySelectorAll('.gauge').forEach((g) => ro.observe(g));
    }
    setInterval(place, 700);
    run();
  }

  setNavballEnabled(on) {
    this.navEnabled = !!on;
    if (this.navEl) this.navEl.classList.toggle('v10-off', !this.navEnabled);
  }

  setCalloutsEnabled(on) {
    this.calloutsEnabled = !!on;
    if (this.calloutEl) {
      this.calloutEl.classList.toggle('v10-off', !this.calloutsEnabled);
      if (!this.calloutsEnabled) this.calloutEl.classList.remove('show');
    }
  }

  reset(flightName) {
    this._flightName = flightName || null;
    this._prevT = null;
    this._prevMach = null;
    this._fired.clear();
    this._hideAtWall = -1;
    this._activeKey = null;
    if (this.calloutEl) this.calloutEl.classList.remove('show');
  }

  _triggerCallout(key, title, sub, wall) {
    if (!this.calloutsEnabled || !this.calloutEl) return;
    if (this.elCallTitle) this.elCallTitle.textContent = title;
    if (this.elCallSub) this.elCallSub.textContent = sub || '';
    this._activeKey = key;
    this._hideAtWall = wall + 2.8;
    this.calloutEl.classList.add('show');
    if (window.__fr && typeof window.__fr.updateHudLayout === 'function') {
      window.__fr.updateHudLayout();
    }
  }

  update(F, veh, t, simInfo, wall) {
    if (!F || !veh) return;
    if (this._flightName !== F.name) this.reset(F.name);

    const altKm = veh.sample('alt_km', t);
    const speedKmh = veh.sample('speed_kmh', t);
    const qKpa = veh.sample('q_kpa', t);
    const properG = veh.sample('proper_g', t);
    const gammaDeg = veh.sample('gamma_deg', t);

    // F-35: Flight path angle held at 90 deg until altitude rate resolves (<180 km/h or <1 km or t<15s),
    // and monotonically non-increasing during first 60 s of ascent so altitude quantization never makes FPA rise.
    let rawPitch = (simInfo && isNum(simInfo.pitchDeg))
      ? simInfo.pitchDeg
      : (isNum(gammaDeg) ? clamp(gammaDeg, -90, 90) : 90);
    if (t < 15 || !isNum(speedKmh) || speedKmh < 180 || !isNum(altKm) || altKm < 1.0) {
      rawPitch = 90.0;
    } else if (t <= 60) {
      // Compute monotonic non-increasing pitchover from t=15..t using vehicle samples
      let minP = 90.0;
      const step = 1;
      for (let ts = 15; ts <= Math.floor(t); ts += step) {
        const sp = veh.sample('speed_kmh', ts);
        const al = veh.sample('alt_km', ts);
        const gm = veh.sample('gamma_deg', ts);
        if (isNum(sp) && sp >= 180 && isNum(al) && al >= 1.0 && isNum(gm)) {
          minP = Math.min(minP, clamp(gm, 0, 90));
        }
      }
      rawPitch = Math.min(minP, clamp(rawPitch, 0, 90));
    }
    const pitchDeg = rawPitch;
    const hdgDeg = isNum(F.azimuth) ? ((F.azimuth % 360) + 360) % 360 : 90;
    const mach = isNum(speedKmh) ? (speedKmh / speedOfSoundKmh(altKm)) : null;

    // 1. Update Telemetry Navball (zero fabricated roll)
    if (this.navEl && this.navEnabled) {
      // Shift horizon vertically: pitch 90 deg -> all sky (+36px), pitch 0 deg -> centered (0px), -90 -> all ground (-36px)
      if (this.elHorizon) {
        const yOff = clamp((pitchDeg / 90) * 34, -34, 34);
        this.elHorizon.setAttribute('transform', 'translate(0 ' + yOff.toFixed(1) + ')');
      }
      if (this.elPitch) this.elPitch.textContent = isNum(pitchDeg) ? pitchDeg.toFixed(1) + ' deg' : '--';
      if (this.elHdg) this.elHdg.textContent = Math.round(hdgDeg).toString().padStart(3, '0') + ' deg';
      if (this.elMach) this.elMach.textContent = isNum(mach) ? 'M ' + mach.toFixed(2) : '--';
      if (this.elQ) this.elQ.textContent = isNum(qKpa) ? qKpa.toFixed(1) + ' kPa' : '--';
      if (this.elG) this.elG.textContent = isNum(properG) ? properG.toFixed(2) + ' g' : '--';
    }

    // 2. Update Event Callout Beats
    if (this.calloutEl && this.calloutsEnabled) {
      const jumped = this._prevT === null || Math.abs(t - this._prevT) > 6 || t < this._prevT;
      if (jumped) this._fired.clear();

      // Check Mach 1 crossing or direct seek near Mach 1
      if (isNum(mach) && isNum(altKm) && altKm < 35 && t > 10) {
        const crossedMach1 = !jumped && isNum(this._prevMach) && this._prevMach < 1.0 && mach >= 1.0;
        const nearMach1 = jumped && Math.abs(mach - 1.0) < 0.08 && !this._fired.has('mach1');
        if ((crossedMach1 || nearMach1) && !this._fired.has('mach1')) {
          this._fired.add('mach1');
          const sub = 'TRANSONIC  |  ALT ' + (isNum(altKm) ? altKm.toFixed(1) + ' km' : '--');
          this._triggerCallout('mach1', 'MACH 1', sub, wall);
        }
      }

      // Check verified mission events
      const evs = Array.isArray(F.events) ? F.events : [];
      for (let i = 0; i < evs.length; i++) {
        const ev = evs[i];
        if (!CALLOUT_KEYS.has(ev.key)) continue;
        const keyId = ev.key + '@' + ev.t;
        const crossed = !jumped && this._prevT < ev.t && t >= ev.t;
        const soughtNear = jumped && Math.abs(t - ev.t) <= 1.25;
        if ((crossed || soughtNear) && !this._fired.has(keyId)) {
          this._fired.add(keyId);
          const label = ev.key === 'max_q' ? 'MAX Q'
            : ev.key === 'meco' ? 'MECO'
            : ev.key === 'stage_sep' ? (F.family === 'falcon' ? 'STAGE 2 VIEW' : 'STAGE SEPARATION')
            : ev.key === 'fairing_sep' ? 'FAIRING SEPARATION'
            : ev.key === 'seco' ? 'SECO'
            : ev.title;
          const parts = [];
          if (ev.valueText) parts.push(ev.valueText);
          if (isNum(altKm)) parts.push('ALT ' + altKm.toFixed(1) + ' km');
          this._triggerCallout(keyId, label, parts.join('  |  '), wall);
          break;
        }
      }

      if (this._hideAtWall > 0 && wall >= this._hideAtWall) {
        this.calloutEl.classList.remove('show');
        this._hideAtWall = -1;
      }
    }

    this._prevT = t;
    this._prevMach = mach;
  }
}

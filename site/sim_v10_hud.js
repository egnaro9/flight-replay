// sim_v10_hud.js
// Compact telemetry-derived Navball / Flight-Director HUD and subtle Event Callout Beats.
// Strictly computed from verified state vectors (pitch from flight-path angle, heading from
// launch azimuth, Mach from USSA76 speed of sound, q and axial G from telemetry).
// Zero fabricated roll, zero fabricated gimbal, zero external network requests.

const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

// USSA76 speed of sound (km/h) up to 86 km; returns null above 86 km where atmosphere model has no air (R-16).
function speedOfSoundKmh(altKm) {
  if (!isNum(altKm) || altKm >= 86.0) return null;
  const h = Math.max(0, altKm);
  let T;
  if (h < 11) T = 288.15 - 6.5 * h;
  else if (h < 20) T = 216.65;
  else if (h < 32) T = 216.65 + 1.0 * (h - 20);
  else if (h < 47) T = 228.65 + 2.8 * (h - 32);
  else if (h < 51) T = 270.65;
  else if (h < 71) T = 270.65 - 2.8 * (h - 51);
  else T = 214.65 - 2.0 * (h - 71);
  const aMs = Math.sqrt(1.4 * 287.05287 * Math.max(150, T));
  return aMs * 3.6;
}

// Smoothed flight-path angle from at least 3 altitude steps (R-04). Returns null until resolved.
function computeSmoothedFpaDeg(veh, t) {
  if (!veh || typeof veh.sample !== 'function') return null;
  const sp = veh.sample('speed_kmh', t);
  const al = veh.sample('alt_km', t);
  if (!isNum(sp) || sp < 180 || !isNum(al) || al < 1.0) return null;
  // Linear regression of alt_km over a 13 s centered window (smooths 1 km quantization over >= 3 steps)
  const halfW = 6;
  let sumT = 0, sumA = 0, sumTT = 0, sumTA = 0, n = 0;
  let minA = Infinity, maxA = -Infinity;
  for (let dt = -halfW; dt <= halfW; dt++) {
    const a = veh.sample('alt_km', t + dt);
    if (isNum(a)) {
      sumT += dt; sumA += a; sumTT += dt * dt; sumTA += dt * a; n++;
      if (a < minA) minA = a;
      if (a > maxA) maxA = a;
    }
  }
  if (n < 5 || (maxA - minA) < 1.0) {
    // Fallback to gamma_deg only if already well above 20 km
    if (al >= 20.0) {
      const g = veh.sample('gamma_deg', t);
      return isNum(g) ? clamp(g, -90, 90) : null;
    }
    return null;
  }
  const denom = n * sumTT - sumT * sumT;
  if (Math.abs(denom) < 1e-9) return null;
  const dAltKmPerS = (n * sumTA - sumT * sumA) / denom;
  const vKms = sp / 3600.0;
  if (vKms <= 1e-4) return null;
  const sinG = clamp(dAltKmPerS / vKms, -1, 1);
  return Math.asin(sinG) * (180 / Math.PI);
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
// R8FIX BEGIN y02-nodata-init ICAgIHRoaXMuaWxsdXNFbCA9IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKCd2MTAtaWxsdXMtYmFkZ2UnKTsK
    this.illusEl = document.getElementById('v10-illus-badge');
    this.noDataEl = document.getElementById('v10-nodata-badge');
// R8FIX END y02-nodata-init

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
          const vehEl = g.closest('.veh');
          if (vehEl && vehEl.classList.contains('off')) continue;
          const cs = getComputedStyle(g);
          if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) continue;
          if (vehEl) {
            const vcs = getComputedStyle(vehEl);
            if (vcs.display === 'none' || vcs.visibility === 'hidden' || parseFloat(vcs.opacity) < 0.05) continue;
          }
          const r = g.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) continue;
          const horiz = !(r.right < zr.left - 6 || r.left > zr.right + 6);
          if (horiz) limit = Math.min(limit, r.top);
        }
        const cur = parseFloat(getComputedStyle(zoom).bottom) || 0;
        const minTop = bottom > 0 ? (bottom + 8) : 0;
        let want = '';
        if (isFinite(limit) && zr.bottom > limit - 10) {
          const desiredRaise = zr.bottom - (limit - 10);
          const maxRaise = minTop > 0 ? Math.max(0, zr.top - minTop) : desiredRaise;
          const raise = Math.min(desiredRaise, maxRaise);
          if (raise > 0.5) {
            want = Math.round(cur + raise) + 'px';
          }
        }
        if (!want && minTop > 0 && zr.top < minTop) {
          const drop = minTop - zr.top;
          want = Math.max(8, Math.round(cur - drop)) + 'px';
        }
        if (want !== zoom.style.bottom) zoom.style.bottom = want;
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

    // T-03: Show on-screen illustration banner when vehicle moves after its telemetry ends; blank NAVBALL when no data.
    const isIllustration = !!(simInfo && simInfo.isIllustration);
    const isCatchLeg = !!(F && F.catchLeg);
// R8FIX BEGIN y02-nodata-update ICAgIGlmICh0aGlzLmlsbHVzRWwpIHsKICAgICAgaWYgKGlzSWxsdXN0cmF0aW9uICYmICFpc0NhdGNoTGVnICYmIHNpbUluZm8uaWxsdXN0cmF0aW9uTm90ZSkgewogICAgICAgIHRoaXMuaWxsdXNFbC50ZXh0Q29udGVudCA9IHNpbUluZm8uaWxsdXN0cmF0aW9uTm90ZTsKICAgICAgICB0aGlzLmlsbHVzRWwuaGlkZGVuID0gZmFsc2U7CiAgICAgIH0gZWxzZSB7CiAgICAgICAgdGhpcy5pbGx1c0VsLmhpZGRlbiA9IHRydWU7CiAgICAgIH0KICAgIH0K
    if (this.illusEl) {
      if (isIllustration && !isCatchLeg && simInfo.illustrationNote) {
        this.illusEl.textContent = simInfo.illustrationNote;
        this.illusEl.hidden = false;
      } else {
        this.illusEl.hidden = true;
      }
    }
    if (this.noDataEl) {
      const showNoData = !!(simInfo && simInfo.altMissing && !isIllustration && !isCatchLeg);
      this.noDataEl.hidden = !showNoData;
    }
// R8FIX END y02-nodata-update
    const vehInRange = (t <= 0) || (t >= veh.t0 && t <= veh.t1);
    const hasData = (isCatchLeg || !isIllustration) && vehInRange && (!simInfo || simInfo.hasData !== false);

    const altKm = hasData ? veh.sample('alt_km', t) : null;
    const speedKmh = hasData ? veh.sample('speed_kmh', t) : null;
    let qKpa = hasData ? veh.sample('q_kpa', t) : null;
    // BH166 Q: dynamic pressure between report points is derived from interpolated speed and altitude.
    if (qKpa != null && F && F.meta && F.meta.checkpoint_replay && veh && typeof veh.status === 'function') {
      const sst = veh.status('speed_status', t);
      const ast = veh.status('alt_status', t);
      if (sst === 'interpolated' || ast === 'interpolated') qKpa = null;
    }
    const atPadRest = hasData && t <= 0 && (!isNum(speedKmh) || speedKmh <= 1);
    const properGRaw = atPadRest ? 1.0 : (hasData ? veh.sample('proper_g', t) : null);
    const properG = isNum(properGRaw) ? (Math.abs(properGRaw) < 0.005 ? 0 : properGRaw) : null;
    const altModelled = !!(hasData && typeof veh.status === 'function' && veh.status('alt_status', t) === 'model');

    // F-35 & R-04: Blank FPA until altitude rate resolves above 1 km and the 3D pose agrees with the 13 s line fit within 5 deg.
    // Once resolved, use the exact same smoothed 3D pose angle (simInfo.pitchDeg) so panel and 3D pose agree.
    const resolvedFpa = hasData ? computeSmoothedFpaDeg(veh, t) : null;
    let smoothedFpa = null;
    if (isNum(resolvedFpa)) {
      if (simInfo && isNum(simInfo.pitchDeg)) {
        if (Math.abs(simInfo.pitchDeg - resolvedFpa) <= 5.0) {
          smoothedFpa = simInfo.pitchDeg;
        }
      } else {
        smoothedFpa = resolvedFpa;
      }
    }
    const pitchDeg = isNum(smoothedFpa) ? clamp(smoothedFpa, -90, 90) : null;
    const hdgDeg = (hasData && isNum(F.azimuth)) ? ((F.azimuth % 360) + 360) % 360 : null;
    const sos = hasData ? speedOfSoundKmh(altKm) : null;
    let mach = (hasData && isNum(speedKmh) && isNum(sos) && sos > 0) ? (speedKmh / sos) : null;
    // BH166 MACH: withhold Mach when speed or altitude at this time is only an interpolation between report points.
    if (mach != null && F && F.meta && F.meta.checkpoint_replay && veh && typeof veh.status === 'function') {
      const sst = veh.status('speed_status', t);
      const ast = veh.status('alt_status', t);
      if (sst === 'interpolated' || ast === 'interpolated') mach = null;
    }

    // 1. Update Telemetry Navball (zero fabricated roll)
    if (this.navEl && this.navEnabled) {
      if (this.elHorizon) {
        const yOff = isNum(pitchDeg) ? clamp((pitchDeg / 90) * 34, -34, 34) : 34;
        this.elHorizon.setAttribute('transform', 'translate(0 ' + yOff.toFixed(1) + ')');
      }
      if (this.elPitch) this.elPitch.textContent = isNum(pitchDeg) ? pitchDeg.toFixed(1) + ' deg' : '--';
      if (this.elHdg) this.elHdg.textContent = isNum(hdgDeg) ? Math.round(hdgDeg).toString().padStart(3, '0') + ' deg' : '--';
      if (this.elMach) this.elMach.textContent = isNum(mach) ? 'M ' + mach.toFixed(2) : '--';
      if (this.elQ) this.elQ.textContent = isNum(qKpa) ? qKpa.toFixed(1) + ' kPa' : '--';
      if (this.elG) this.elG.textContent = isNum(properG) ? properG.toFixed(2) + ' g' : '--';
      const nbTag = this.navEl.querySelector('.v10-nb-tag');
      if (nbTag) nbTag.textContent = altModelled ? 'MODELLED' : 'DERIVED';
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

      // Check detected mission events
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
          if (ev.valueText) parts.push(ev.key === 'max_q' ? (ev.valueText + ' peak (DERIVED)') : ev.valueText);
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

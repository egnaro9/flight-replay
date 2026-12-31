// flightreplay viewer - Flight Simulator cockpit HUD (pitch ladder, Mach, G, Max Q, verification badge).
import { isNum, clamp } from './hud.js?v=20261231h';

const $ = (id) => document.getElementById(id);

// US Standard Atmosphere 1976 approximate speed of sound (m/s) vs altitude (km)
export function speedOfSoundMs(altKm) {
  if (!isNum(altKm)) return 340.3;
  const h = clamp(altKm, 0, 86);
  let T;
  if (h <= 11) T = 288.15 - 6.5 * h;
  else if (h <= 20) T = 216.65;
  else if (h <= 32) T = 216.65 + 1.0 * (h - 20);
  else if (h <= 47) T = 228.65 + 2.8 * (h - 32);
  else if (h <= 51) T = 270.65;
  else if (h <= 71) T = 270.65 - 2.8 * (h - 51);
  else T = 214.65 - 2.0 * (h - 71);
  return Math.sqrt(1.4 * 287.05 * Math.max(160, T));
}

export class SimHud {
  constructor() {
    this.visible = false;
    this.root = $('sim-hud');
    if (!this.root) return;

    this.elPhase = $('sh-phase');
    this.elCamTag = $('sh-cam');
    this.elMach = $('sh-mach');
    this.elMachSub = $('sh-mach-sub');
    this.elPitch = $('sh-pitch');
    this.elG = $('sh-g');
    this.elGBar = $('sh-g-fill');
    this.elQ = $('sh-q');
    this.elQBar = $('sh-q-fill');
    this.elQRow = $('sh-q-row');
    this.elLadder = $('sh-ladder-g');
    this.elPitchRead = $('sh-pitch-read');
    this.elBadge = $('sh-badge');

    this._buildLadder();
  }

  _buildLadder() {
    if (!this.elLadder) return;
    // Build pitch ticks from -30 to +90 deg (3.2 px per degree)
    const parts = [];
    for (let deg = -30; deg <= 90; deg += 10) {
      const y = -deg * 3.2;
      const major = deg % 30 === 0;
      const isHorizon = deg === 0;
      const w = isHorizon ? 78 : major ? 44 : 24;
      const gap = isHorizon ? 16 : 14;
      const cls = isHorizon ? 'hl-zero' : major ? 'hl-maj' : 'hl-min';
      parts.push(
        '<line class="' + cls + '" x1="' + (-w) + '" y1="' + y + '" x2="' + (-gap) + '" y2="' + y + '"/>' +
        '<line class="' + cls + '" x1="' + gap + '" y1="' + y + '" x2="' + w + '" y2="' + y + '"/>'
      );
      if (major) {
        const lbl = (deg > 0 ? '+' : '') + deg;
        parts.push(
          '<text class="hl-txt" x="' + (w + 6) + '" y="' + (y + 3.5) + '">' + lbl + '</text>' +
          '<text class="hl-txt" text-anchor="end" x="' + (-w - 6) + '" y="' + (y + 3.5) + '">' + lbl + '</text>'
        );
      }
    }
    this.elLadder.innerHTML = parts.join('');
  }

  setVisible(on) {
    this.visible = !!on;
    if (this.root) this.root.classList.toggle('on', this.visible);
  }

  update(info) {
    if (!this.visible || !this.root || !info) return;
    const { camMode, phase, pitchDeg, speedKmh, altKm, properG, qKpa, qPeak, thrust, altModelled, isHistoric } = info;
    if (this.elBadge) {
      if (isHistoric) {
        this.elBadge.textContent = altModelled
          ? 'NASA REPORT: speed | MODELLED: alt, FPA, Q, ground track | DERIVED: G'
          : 'NASA REPORT: speed, alt | DERIVED: G, Q, FPA | MODELLED: ground track';
      } else if (altModelled) {
        this.elBadge.textContent = 'READ: speed | MODELLED: alt, FPA, Q, ground track | DERIVED: G';
      } else {
        this.elBadge.textContent = 'READ: speed, alt | DERIVED: G, Q, FPA | MODELLED: ground track';
      }
    }

    if (this.elCamTag) {
      const labels = {
        globe: 'GLOBE 3D',
        chase: 'CHASE CAM',
        onboard: 'ONBOARD FUSELAGE',
        pad: 'PAD TRACKING',
      };
      this.elCamTag.textContent = labels[camMode] || 'SIM';
    }

    if (this.elPhase) {
      this.elPhase.textContent = phase || 'STANDBY';
      this.elPhase.classList.toggle('burn', thrust > 0.12);
      this.elPhase.classList.toggle('hot', phase === 'MAX Q' || phase === 'STAGE SEP');
    }

    // Mach number
    if (this.elMach) {
      if (!isNum(speedKmh)) {
        this.elMach.textContent = '--';
        if (this.elMachSub) this.elMachSub.textContent = 'STD ATM';
      } else if (isNum(altKm) && altKm > 86) {
        const kms = speedKmh / 3600;
        this.elMach.textContent = kms.toFixed(2);
        if (this.elMachSub) this.elMachSub.textContent = 'KM/S VAC';
      } else {
        const a = speedOfSoundMs(altKm);
        const mach = (speedKmh / 3.6) / a;
        this.elMach.textContent = 'M ' + mach.toFixed(2);
        if (this.elMachSub) this.elMachSub.textContent = mach >= 5 ? 'HYPERSONIC' : mach >= 1 ? 'SUPERSONIC' : 'SUBSONIC';
      }
    }

    // Flight-path angle / horizon ladder (F-35 / T-07: blank when unresolved or no data)
    const hasPitch = isNum(pitchDeg);
    const pDeg = hasPitch ? clamp(pitchDeg, -90, 90) : 90;
    if (this.elPitch) this.elPitch.textContent = hasPitch ? pDeg.toFixed(1) + ' deg' : '--';
    if (this.elPitchRead) this.elPitchRead.textContent = hasPitch ? 'FPA ' + pDeg.toFixed(0) + ' DEG' : 'FPA --';
    if (this.elLadder) {
      // Shift ladder so current pitch sits at center reticle (y = 0)
      const dy = pDeg * 3.2;
      this.elLadder.setAttribute('transform', 'translate(0,' + dy.toFixed(1) + ')');
    }

    // G-force meter
    if (this.elG && this.elGBar) {
      const gVal = isNum(properG) ? (Math.abs(properG) < 0.005 ? 0 : properG) : null;
      this.elG.textContent = gVal == null ? '--' : gVal.toFixed(2) + ' g';
      const frac = gVal == null ? 0 : clamp(gVal / 6, 0, 1);
      this.elGBar.style.transform = 'scaleX(' + frac.toFixed(3) + ')';
    }

    // Dynamic pressure / Max Q
    if (this.elQ && this.elQBar) {
      const qVal = isNum(qKpa) ? Math.max(0, qKpa) : null;
      this.elQ.textContent = qVal == null ? '--' : qVal.toFixed(1) + ' kPa';
      const qMax = Math.max(25, isNum(qPeak) ? qPeak : 35);
      const frac = qVal == null ? 0 : clamp(qVal / qMax, 0, 1);
      this.elQBar.style.transform = 'scaleX(' + frac.toFixed(3) + ')';
      if (this.elQRow) {
        const hot = qVal != null && qPeak > 5 && qVal >= qPeak * 0.85;
        this.elQRow.classList.toggle('hot', hot);
      }
    }
  }
}

// flightreplay viewer - synthesized Web Audio API rocket engine sound (muted by default).
// Tuned for both desktop speakers and mobile phone speakers (includes mid-band rocket roar).

const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);

export class SimAudio {
  constructor() {
    this.enabled = false;
    this.ctx = null;
    this.master = null;
    this.rumbleGain = null;
    this.roarGain = null;
    this.subGain = null;
    this.rumbleFilter = null;
    this.roarFilter = null;
    this.osc = null;
    this.lastInfo = null;
  }

  _init() {
    if (this.ctx) return true;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    const ctx = new AC();
    this.ctx = ctx;

    const sr = ctx.sampleRate;
    const len = sr * 3;

    // Buffer 1: brown noise for deep low-end rumble
    const brownBuf = ctx.createBuffer(1, len, sr);
    const brown = brownBuf.getChannelData(0);
    let last = 0;
    for (let i = 0; i < len; i++) {
      const w = Math.random() * 2 - 1;
      last = (last + 0.05 * w) / 1.05;
      brown[i] = clamp(last * 4.0, -1, 1);
    }

    // Buffer 2: crackly rocket exhaust noise (pink-ish + occasional sharp crackle peaks)
    const roarBuf = ctx.createBuffer(1, len, sr);
    const roar = roarBuf.getChannelData(0);
    let b0 = 0, b1 = 0, b2 = 0;
    for (let i = 0; i < len; i++) {
      const w = Math.random() * 2 - 1;
      b0 = 0.997 * b0 + w * 0.029;
      b1 = 0.985 * b1 + w * 0.032;
      b2 = 0.950 * b2 + w * 0.048;
      let s = (b0 + b1 + b2 + w * 0.14) * 1.4;
      // Subtle supersonic exhaust crackle spikes
      if (Math.random() < 0.008) s += (Math.random() * 2 - 1) * 0.65;
      roar[i] = clamp(s, -1, 1);
    }

    const master = ctx.createGain();
    master.gain.value = 0.55;
    master.connect(ctx.destination);

    // Layer 1: Low-end rumble (desktop/headphones)
    const noiseLow = ctx.createBufferSource();
    noiseLow.buffer = brownBuf;
    noiseLow.loop = true;

    const rumbleFilter = ctx.createBiquadFilter();
    rumbleFilter.type = 'lowpass';
    rumbleFilter.frequency.value = 260;
    rumbleFilter.Q.value = 0.7;

    const rumbleGain = ctx.createGain();
    rumbleGain.gain.value = 0;

    noiseLow.connect(rumbleFilter);
    rumbleFilter.connect(rumbleGain);
    rumbleGain.connect(master);

    // Layer 2: Mid-band rocket roar & crackle (clearly audible on phone speakers)
    const noiseRoar = ctx.createBufferSource();
    noiseRoar.buffer = roarBuf;
    noiseRoar.loop = true;

    const roarFilter = ctx.createBiquadFilter();
    roarFilter.type = 'bandpass';
    roarFilter.frequency.value = 720;
    roarFilter.Q.value = 0.65;

    const roarGain = ctx.createGain();
    roarGain.gain.value = 0;

    noiseRoar.connect(roarFilter);
    roarFilter.connect(roarGain);
    roarGain.connect(master);

    // Layer 3: Harmonic engine throat tone (sawtooth lowpassed so upper harmonics carry on mobile)
    const osc = ctx.createOscillator();
    osc.type = 'sawtooth';
    osc.frequency.value = 78;

    const subFilter = ctx.createBiquadFilter();
    subFilter.type = 'lowpass';
    subFilter.frequency.value = 240;

    const subGain = ctx.createGain();
    subGain.gain.value = 0;

    osc.connect(subFilter);
    subFilter.connect(subGain);
    subGain.connect(master);

    noiseLow.start();
    noiseRoar.start();
    osc.start();

    this.rumbleFilter = rumbleFilter;
    this.roarFilter = roarFilter;
    this.rumbleGain = rumbleGain;
    this.roarGain = roarGain;
    this.subGain = subGain;
    this.osc = osc;
    this.master = master;
    return true;
  }

  _playEnableChime() {
    if (!this.ctx || !this.master) return;
    const now = this.ctx.currentTime;
    const o = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    o.type = 'sine';
    o.frequency.setValueAtTime(520, now);
    o.frequency.exponentialRampToValueAtTime(780, now + 0.08);
    g.gain.setValueAtTime(0.001, now);
    g.gain.linearRampToValueAtTime(0.14, now + 0.015);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.14);
    o.connect(g);
    g.connect(this.master);
    o.start(now);
    o.stop(now + 0.15);
  }

  toggle() {
    this.setEnabled(!this.enabled);
    return this.enabled;
  }

  setEnabled(on) {
    this.enabled = !!on;
    if (this.enabled) {
      if (!this._init()) { this.enabled = false; return; }
      if (this.ctx.state === 'suspended') {
        this.ctx.resume().then(() => {
          this._playEnableChime();
          if (this.lastInfo) this.update(this.lastInfo);
        }).catch(() => {});
      } else {
        this._playEnableChime();
        if (this.lastInfo) this.update(this.lastInfo);
      }
    } else if (this.ctx) {
      const now = this.ctx.currentTime;
      this.rumbleGain.gain.setTargetAtTime(0, now, 0.06);
      this.roarGain.gain.setTargetAtTime(0, now, 0.06);
      this.subGain.gain.setTargetAtTime(0, now, 0.06);
    }
  }

  update(info) {
    this.lastInfo = info;
    if (!this.ctx || !this.rumbleGain) return;
    const now = this.ctx.currentTime;
    if (!this.enabled || !info || !info.playing) {
      this.rumbleGain.gain.setTargetAtTime(0, now, 0.08);
      this.roarGain.gain.setTargetAtTime(0, now, 0.08);
      this.subGain.gain.setTargetAtTime(0, now, 0.08);
      return;
    }

    const thrust = clamp(info.thrust || 0, 0, 1);
    const altKm = Math.max(0, info.altKm || 0);
    const qKpa = Math.max(0, info.qKpa || 0);
    const camMode = info.camMode || 'globe';

    // Atmospheric acoustic attenuation: strong below 35 km, fades smoothly in upper atmosphere
    const atmo = Math.exp(-altKm / 26);
    // Keep audible structural vibration during upper-stage vacuum burns so audio does not vanish
    const hull = camMode === 'onboard' ? 0.42 : 0.22;
    const acoustic = Math.max(atmo, hull);

    const qFactor = clamp(qKpa / 30, 0, 1);
    const targetRumble = (thrust * 0.78 + qFactor * 0.25 * atmo) * acoustic;
    const targetRoar = (thrust * 0.58 + qFactor * 0.42 * atmo) * (0.28 + 0.72 * atmo);
    const targetSub = thrust * 0.24 * acoustic;

    const rumbleFreq = 160 + thrust * 240 * atmo + qFactor * 200 * atmo;
    const roarFreq = 520 + thrust * 680 * atmo + qFactor * 540 * atmo;

    this.rumbleGain.gain.setTargetAtTime(clamp(targetRumble, 0, 0.9), now, 0.08);
    this.roarGain.gain.setTargetAtTime(clamp(targetRoar, 0, 0.75), now, 0.08);
    this.subGain.gain.setTargetAtTime(clamp(targetSub, 0, 0.32), now, 0.08);
    this.rumbleFilter.frequency.setTargetAtTime(clamp(rumbleFreq, 120, 620), now, 0.1);
    this.roarFilter.frequency.setTargetAtTime(clamp(roarFreq, 380, 1900), now, 0.1);
    this.osc.frequency.setTargetAtTime(68 + thrust * 38, now, 0.12);
  }
}

// BH-81: world-anchored exhaust wake for the sim cameras (ONBOARD and CHASE).
// The vehicle is drawn ~126x oversize, so the only way to read 1000+ km/h in a camera locked to the stack is
// something fixed in the world that the vehicle visibly pulls away from. This ribbon is rebuilt every frame from
// the telemetry track (stateless, so it is exact after any seek): points are the past positions of the active
// vehicle mapped through the same altitude map and the same pad lift as the vehicle itself, so the head always
// meets the nozzle and the rendered radius along the wake is monotone like the vehicle's.
//
// BH-83: the track is drawn through the x6 altitude map, so in world space its slope is much steeper than the
// telemetry pitch that orients the body and the engine plume (ss15 Max Q: body pitch 44 deg, wake almost vertical),
// which drew a V under the engines. Near the nozzle the wake now runs along the engine axis (-nose) and only
// bends into the world anchored track further down, after the visible plume has ended. The wake is still
// rebuilt statelessly every frame, so it stays exact after any seek.
import * as THREE from 'three';

export const WAKE_SPAN_S = 60;
export const WAKE_N = 120;
// Distance (in vehicle heights, measured along the track) that the wake follows the engine axis exactly, and the
// distance by which it has fully joined the world anchored track.
export const AXIS_HOLD_H = 12;
export const AXIS_JOIN_H = 50;

const VERT = `
attribute float aAge;
attribute float aSide;
attribute float aAlpha;
varying float vAge;
varying float vSide;
varying float vAlpha;
varying float vSeed;
void main() {
  vAge = aAge; vSide = aSide; vAlpha = aAlpha;
  vSeed = aAge * 61.0 + aSide * 3.7;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

const FRAG = `
uniform float uLight;
varying float vAge;
varying float vSide;
varying float vAlpha;
varying float vSeed;
void main() {
  float edge = clamp(1.0 - vSide * vSide, 0.0, 1.0);
  float soft = edge * sqrt(edge);
  float wisp = 0.78 + 0.22 * sin(vSeed * 2.3) * cos(vSeed * 0.9 + vAge * 40.0);
  float a = vAlpha * soft * wisp;
  if (a < 0.004) discard;
  vec3 hot = vec3(1.0, 0.80, 0.52);
  vec3 cool = vec3(0.93, 0.95, 0.98);
  vec3 col = mix(hot, cool, smoothstep(0.0, 0.10, vAge)) * (0.30 + 0.70 * uLight);
  gl_FragColor = vec4(col, a);
}`;

export class AscentWake {
  constructor() {
    const n = WAKE_N;
    this.n = n;
    this.pos = new Float32Array(n * 2 * 3);
    this.age = new Float32Array(n * 2);
    this.side = new Float32Array(n * 2);
    this.alpha = new Float32Array(n * 2);
    const idx = [];
    for (let i = 0; i < n - 1; i++) {
      const a = 2 * i, b = 2 * i + 1, c = 2 * i + 2, d = 2 * i + 3;
      idx.push(a, b, c, b, d, c);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3));
    g.setAttribute('aAge', new THREE.BufferAttribute(this.age, 1));
    g.setAttribute('aSide', new THREE.BufferAttribute(this.side, 1));
    g.setAttribute('aAlpha', new THREE.BufferAttribute(this.alpha, 1));
    g.setIndex(idx);
    for (let i = 0; i < n; i++) { this.side[2 * i] = -1; this.side[2 * i + 1] = 1; }
    this.uniforms = { uLight: { value: 1 } };
    const m = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FRAG, uniforms: this.uniforms,
      transparent: true, depthWrite: false, depthTest: true, side: THREE.DoubleSide,
    });
    this.mesh = new THREE.Mesh(g, m);
    this.mesh.frustumCulled = false;
    this.mesh.renderOrder = 2.8;
    this.mesh.visible = false;
    this._pts = Array.from({ length: n }, () => new THREE.Vector3());
    this._ok = new Uint8Array(n);
    this._alt = new Float32Array(n);
    this._Q = Array.from({ length: n }, () => new THREE.Vector3());
    this._axis = new THREE.Vector3();
    this._tan = new THREE.Vector3(); this._tmp = new THREE.Vector3(); this._side = new THREE.Vector3(); this._prevSide = new THREE.Vector3(1, 0, 0);
  }

  hide() { this.mesh.visible = false; }

  // P[0] is the head (now), P[n-1] the oldest. fill(tau, out) writes the world position and returns altitude km, or -1.
  update(camPos, head, headAlt, radius, strength, light, fill, t, nose, vehH) {
    const n = this.n, P = this._pts;
    let last = 0;
    for (let i = 0; i < n; i++) {
      const age = i / (n - 1);
      const tau = t - age * WAKE_SPAN_S;
      if (i === 0) { P[0].copy(head); this._ok[0] = 1; this._alt[0] = headAlt; last = 0; continue; }
      if (tau < 0) { this._ok[i] = 0; continue; }
      const alt = fill(tau, P[i]);
      const ok = alt >= 0;
      this._ok[i] = ok ? 1 : 0;
      this._alt[i] = ok ? alt : 0;
      if (ok) last = i;
    }
    // BH-83: blend the near-nozzle part onto the engine axis so engine light, plume and wake are one stream
    const Q = this._Q;
    Q[0].copy(P[0]);
    let arc = 0;
    for (let i = 1; i <= last; i++) {
      arc += P[i].distanceTo(P[i - 1]);
      let w = 0;
      if (nose && vehH > 0) {
        const h = arc / vehH;
        w = 1 - smoothstep(AXIS_HOLD_H, AXIS_JOIN_H, h);
      }
      if (w > 0) {
        this._axis.copy(P[0]).addScaledVector(nose, -arc);
        // never let the axis line dip under the world anchored track's own radius (no digging into the ground)
        const rTrack = P[i].length();
        if (this._axis.length() < rTrack) this._axis.setLength(rTrack);
        Q[i].lerpVectors(P[i], this._axis, w);
      } else {
        Q[i].copy(P[i]);
      }
    }
    let drawn = 0;
    for (let i = 0; i < n; i++) {
      const age = i / (n - 1);
      const ok = this._ok[i] && i <= last;
      const p = Q[ok ? i : Math.min(last, n - 1)];
      const i0 = Math.max(0, i - 1), i1 = Math.min(last, i + 1);
      this._tan.subVectors(Q[i1], Q[i0]);
      if (this._tan.lengthSq() < 1e-18) this._tan.set(0, 1, 0);
      this._tan.normalize();
      this._tmp.subVectors(camPos, p);
      this._side.crossVectors(this._tan, this._tmp);
      if (this._side.lengthSq() < 1e-24) this._side.set(1, 0, 0);
      this._side.normalize();
      if (i > 0 && this._side.dot(this._prevSide) < 0) this._side.negate();
      this._prevSide.copy(this._side);
      const alt = this._alt[ok ? i : last];
      // thin-air fade (a real wake needs dense air) and age fade; wider and fainter with age
      const air = 1 - smoothstep(28, 70, alt);
      const ageFade = Math.pow(1 - age, 1.4) * smoothstep(0.0, 0.015, age + 0.012);
      const w = radius * (1.0 + 2.2 * Math.pow(age, 0.7));
      const a = ok ? strength * air * ageFade : 0;
      for (let k = 0; k < 2; k++) {
        const j = 2 * i + k;
        const s = k === 0 ? -1 : 1;
        this.pos[3 * j] = p.x + this._side.x * w * s;
        this.pos[3 * j + 1] = p.y + this._side.y * w * s;
        this.pos[3 * j + 2] = p.z + this._side.z * w * s;
        this.age[j] = age;
        this.alpha[j] = a;
      }
      if (a > 0.004) drawn++;
    }
    const g = this.mesh.geometry;
    g.attributes.position.needsUpdate = true;
    g.attributes.aAge.needsUpdate = true;
    g.attributes.aAlpha.needsUpdate = true;
    this.uniforms.uLight.value = light;
    this.mesh.visible = drawn > 1;
  }
}

function smoothstep(a, b, x) {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

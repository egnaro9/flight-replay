// flightreplay viewer - GLSL shaders for NASA Earth, volumetric plumes, clouds, atmosphere, sky, stars, vapor, and selective HDR bloom.
import * as THREE from 'three';

function asUniform(v, fallback) {
  if (v && typeof v === 'object' && 'value' in v) return v;
  return { value: v !== undefined ? v : fallback };
}

/* ------------------------------------------------------------------ */
/* Shared GLSL snippets (GLSL ES 1.00 compatible, no derivatives)      */
/* ------------------------------------------------------------------ */

const GLSL_HASH = `
float hash11(float p) {
  p = fract(p * 0.1031);
  p *= p + 33.33;
  p *= p + p;
  return fract(p);
}
float hash21(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
float hash31(vec3 p) {
  p = fract(p * 0.1031);
  p += dot(p, p.zyx + 31.32);
  return fract((p.x + p.y) * p.z);
}
float vnoise2(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  float a = hash21(i);
  float b = hash21(i + vec2(1.0, 0.0));
  float c = hash21(i + vec2(0.0, 1.0));
  float d = hash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float vnoise3(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  vec3 u = f * f * (3.0 - 2.0 * f);
  float n000 = hash31(i);
  float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
  float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
  float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
  float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
  float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
  float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
  float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
  return mix(
    mix(mix(n000, n100, u.x), mix(n010, n110, u.x), u.y),
    mix(mix(n001, n101, u.x), mix(n011, n111, u.x), u.y),
    u.z);
}
`;

/* ------------------------------------------------------------------ */
/* 1. Rocket exhaust plume (HDR emissive for selective bloom)          */
/* ------------------------------------------------------------------ */

const PLUME_VERT = `
uniform float uVacuum;
uniform float uTime;
uniform float uThrust;
uniform float uLayer;
uniform float uAltKm;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
varying vec3 vAxisV;
varying vec3 vLocalPos;
varying float vTurbDisp;
${GLSL_HASH}
void main() {
  vUv = uv;
  vAxisV = normalize((modelViewMatrix * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
  float vac = clamp(uVacuum, 0.0, 1.0);
  float down = clamp(1.0 - uv.y, 0.0, 1.0);
  float alt = max(uAltKm, 0.0);
  // Sea level: overexpanded column stays tight, with a slight nozzle pinch.
  // Vacuum: ambient pressure no longer confines the jet, so the tail opens into a wide bell.
  float seaPinch = mix(0.88, 1.02, smoothstep(0.0, 0.28, down));
  float vacFlare = 1.0 + vac * 2.20 * pow(down, 1.08);
  float flare = mix(seaPinch, vacFlare, vac);
  vec3 pos = vec3(position.x * flare, position.y, position.z * flare);

  // Dual-speed 3D turbulence: lively sea-level shear, smoother vacuum expansion.
  float rad = length(pos.xz);
  float thrust = clamp(uThrust, 0.0, 1.5);
  vec3 np = vec3(pos.x * 1.55, pos.y * 0.52 + uTime * (5.1 + 2.8 * thrust), pos.z * 1.55);
  float nA = vnoise3(np) - 0.5;
  float nB = vnoise3(np * 2.35 + vec3(7.3, uTime * 3.8, 3.9)) - 0.5;
  float nC = vnoise3(np * 4.10 + vec3(2.2, uTime * 6.4, 8.1)) - 0.5;
  float nLatX = vnoise3(vec3(pos.y * 0.42 + uTime * 4.1, 2.1, 5.7)) - 0.5;
  float nLatZ = vnoise3(vec3(pos.y * 0.42 + uTime * 4.1, 9.4, 1.3)) - 0.5;
  float seaTurb = 1.0 - smoothstep(10.0, 42.0, alt);
  float turbAmp = (0.55 + 0.45 * seaTurb) * (1.0 - vac * 0.48) * (0.11 + 0.40 * pow(down, 1.18)) * (0.70 + 0.30 * uLayer);
  float radScale = 1.0 + (nA * 0.55 + nB * 0.30 + nC * 0.15) * 2.35 * turbAmp;
  pos.x = pos.x * radScale + nLatX * rad * 0.62 * turbAmp;
  pos.z = pos.z * radScale + nLatZ * rad * 0.62 * turbAmp;
  vTurbDisp = clamp(0.5 + (nA * 0.55 + nB * 0.30 + nC * 0.15) * 1.55, 0.0, 1.0);
  vLocalPos = pos;

  vNormalV = normalize(normalMatrix * normal);
  vec4 mv = modelViewMatrix * vec4(pos, 1.0);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

// BH-94: shared orbital exposure (0 on the ground, 1 for the ONBOARD camera in orbit). Brightens the sunlit limb and widens the lit side past the terminator.
export const ORBITAL_EXPOSURE = { value: 0 };

const PLUME_FRAG = `
precision highp float;
uniform vec3 uCoreColor;
uniform vec3 uPlumeTint;
uniform vec3 uOuterColor;
uniform float uThrust;
uniform float uTime;
uniform float uLayer;
uniform float uVacuum;
uniform float uIsMethalox;
uniform float uAltKm;
uniform float uOpacity;
uniform float uLand;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
varying vec3 vAxisV;
varying vec3 vLocalPos;
varying float vTurbDisp;
${GLSL_HASH}
float fbm3(vec3 p) {
  float a = 0.5;
  float s = 0.0;
  for (int i = 0; i < 4; i++) {
    s += a * vnoise3(p);
    p = p * 2.04 + vec3(13.7, 9.2, 5.3);
    a *= 0.5;
  }
  return s;
}
void main() {
  float y = clamp(vUv.y, 0.0, 1.0);
  float along = clamp(1.0 - y, 0.0, 1.0);
  float vac = clamp(uVacuum, 0.0, 1.0);
  float thrust = clamp(uThrust, 0.0, 1.5);
  float layer = clamp(uLayer, 0.0, 1.0);
  float meth = clamp(uIsMethalox, 0.0, 1.0);

  vec3 Vn = normalize(vViewDir);
  vec3 Nn = normalize(vNormalV);
  vec3 Ax = normalize(vAxisV);
  float ndvRaw = abs(dot(Nn, Vn));
  float axialAmt = smoothstep(0.50, 0.90, abs(dot(Vn, Ax)));
  vec3 Vp = Vn - dot(Vn, Ax) * Ax;
  float vpLen = length(Vp);
  float ndvPerp = vpLen > 1e-3 ? abs(dot(Nn, Vp / vpLen)) : 1.0;
  ndvPerp = max(ndvPerp, 0.72);
  float ndv = mix(ndvRaw, max(ndvRaw, ndvPerp), axialAmt);
  float fres = smoothstep(0.0, 0.32, ndv);
  fres = fres * (0.55 + 0.45 * fres);

  // BH-88: object-space 3D noise with distance-scaled advection and domain warp
  float t = uTime;
  float advSpeed = (3.0 + 2.2 * thrust) * (1.0 + 2.0 * along);
  vec3 q = vLocalPos * vec3(1.6, 0.75, 1.6) + vec3(0.0, t * advSpeed, 0.0);
  float n1 = fbm3(q);
  float warpStr = 0.35 + 1.45 * along;
  vec3 warp = vec3(n1 - 0.5, fbm3(q * 1.5 + vec3(4.3, t * 2.1, 1.7)) - 0.5, fbm3(q * 1.5 + vec3(8.1, 2.3, t * 1.8)) - 0.5);
  float n2 = fbm3(q * 1.85 + warp * warpStr);
  float turb = mix(n1, n2, 0.62);

  // Ragged edge erosion using 3D turbulence + vertex displacement
  float edgeErode = smoothstep(0.12, 0.68, turb * 0.82 + vTurbDisp * 0.42 - (1.0 - ndv) * (0.16 + 0.52 * along) * (1.0 - vac * 0.55));

  // Axial fade: long high-energy sea-level column, short bright core plus wide faint vacuum skirt
  float coreAxial = 1.0 - smoothstep(0.70, 1.0, along);
  float shearAxial = 1.0 - smoothstep(0.74, 1.0, along);
  float vacAxial = 1.0 - smoothstep(0.06, 0.32, along);
  float vacSkirt = 1.0 - smoothstep(0.12, 0.96, along);
  float taper = mix(coreAxial, vacAxial, vac);

  float radial = pow(clamp(ndv, 0.0, 1.0), mix(2.15, 0.42, vac));
  float coreFlick = 0.82 + 0.18 * sin(t * (31.0 + 12.0 * thrust) + along * 19.0 + turb * 9.0);
  float core = radial * taper * coreFlick;
  core *= mix(1.0, 0.50, layer);
  core *= mix(0.78, 1.0, vac);

  float shear = smoothstep(0.14, 0.88, turb + (1.0 - radial) * 0.34) * edgeErode;
  float vacPlasma = (0.22 + 0.78 * turb) * vacSkirt * pow(clamp(1.0 - radial * 0.55, 0.0, 1.0), 0.85);
  float plasma = mix(shear, vacPlasma, vac) * mix(shearAxial, 1.0, vac);

  // Mach diamonds: tight cells at sea level, cells stretch as shock angle opens, gone in thin air
  float lowAltMask = 1.0 - smoothstep(11.0, 23.0, uAltKm);
  float diamondZone = smoothstep(0.48, 0.60, y) * (1.0 - smoothstep(0.92, 0.995, y)) * lowAltMask * (1.0 - vac);
  float freq = mix(mix(13.2, 8.0, meth), mix(8.4, 5.4, meth), smoothstep(0.0, 18.0, uAltKm));
  float ph = (y - 0.48) * freq;
  float cell = abs(fract(ph) - 0.5) * 2.0;
  float pinch = pow(clamp(1.0 - cell, 0.0, 1.0), mix(2.4, 3.4, meth));
  float axisMask = pow(clamp(ndv, 0.0, 1.0), mix(1.7, 2.4, meth));
  float diamondFlicker = 0.78 + 0.22 * sin(t * 41.0 + y * 33.0 + turb * 6.0);
  float diamonds = pinch * diamondZone * axisMask * diamondFlicker * (0.62 + 0.38 * thrust) * (1.0 - 0.42 * layer);
  core *= mix(1.0, 0.58 + 0.42 * pinch, diamondZone * axisMask * (1.0 - 0.35 * layer));

  vec3 core2 = uCoreColor;
  vec3 outer2 = uOuterColor;
  vec3 hotWhite = mix(vec3(1.0, 0.94, 0.74), vec3(0.98, 0.96, 1.0), meth);
  vec3 diamondCol = mix(vec3(1.0, 0.96, 0.82), vec3(0.86, 0.95, 1.0), meth);
  vec3 shearCol = mix(outer2 * vec3(1.18, 0.86, 0.48), outer2 * vec3(0.92, 0.88, 1.18), meth);

  float altBlend = smoothstep(6.0, 28.0, uAltKm);
  vec3 lowCol = mix(vec3(1.0, 0.64, 0.32), vec3(1.0, 0.76, 0.62), meth);
  vec3 baseOuter = mix(lowCol, outer2, altBlend);
  vec3 col = mix(baseOuter, shearCol, 0.48 * turb);
  col = mix(col, core2, clamp(core * 1.05, 0.0, 1.0));
  float landK = clamp(uLand, 0.0, 1.0);
  col = mix(col, hotWhite, clamp(core * core * 1.15, 0.0, 1.0) * (1.0 - 0.80 * landK));
  col += diamondCol * diamonds * 2.55;

  // BH-94: landing burn grade. Translucent blue-violet core inside an orange shear sheath, with mach diamonds repeating along the whole short jet.
  float phL = (y - 0.28) * 15.0;
  float cellL = abs(fract(phL) - 0.5) * 2.0;
  float pinchL = pow(clamp(1.0 - cellL, 0.0, 1.0), 3.4);
  float zoneL = smoothstep(0.28, 0.42, y) * (1.0 - smoothstep(0.97, 0.995, y));
  float diaL = pinchL * zoneL * pow(clamp(ndv, 0.0, 1.0), 2.2) * (0.80 + 0.20 * sin(t * 51.0 + y * 40.0));
  vec3 landCore = vec3(0.50, 0.64, 1.0);
  vec3 landOuter = vec3(1.0, 0.46, 0.15);
  vec3 landCol = mix(landOuter, landCore, clamp(core * 1.35, 0.0, 1.0));
  col = mix(col, landCol, landK * 0.92);
  col += vec3(0.62, 0.78, 1.0) * diaL * landK * 1.5;

  float nozzleCore = smoothstep(0.78, 0.99, y) * radial;
  col += hotWhite * nozzleCore * mix(0.72, 0.42, vac) * (1.0 - 0.72 * landK);
  // Vacuum plume cools toward a pale translucent bell rather than a solid white tube
  col = mix(col, mix(col, vec3(0.76, 0.84, 1.0), 0.40 * meth + 0.22), vac * 0.62);

  float alpha = (core * 0.82 + plasma * mix(0.78, 0.50, vac) + diamonds * 0.78) * fres * (0.48 + 0.52 * edgeErode);
  alpha *= smoothstep(0.01, 0.14, thrust);
  alpha *= mix(1.0, 0.74, layer);
  alpha = clamp(alpha, 0.0, mix(0.94, 0.46, vac));
  // Vacuum stays translucent so the wide bell reads as exhaust, not a gray streak
  alpha *= mix(1.0, 0.30, vac);
  alpha += diaL * landK * 0.22;
  alpha *= mix(1.0, 0.66, landK);
  alpha *= uOpacity;

  vec3 outc = col * mix(1.16 + 1.18 * core + 2.35 * diamonds, 0.50 + 0.38 * core + 0.22 * nozzleCore, vac);
  outc *= (1.0 + 0.22 * axialAmt * (1.0 - vac));
  gl_FragColor = vec4(outc * uPlumeTint, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;
// BH-84: shared plume grade for AUTO CAM shots (webcast colour match). One uniform object shared by every plume material.
export const PLUME_GRADE = { tint: { value: new THREE.Vector3(1, 1, 1) } };

export function createPlumeMaterial({
  coreColor = new THREE.Color(1.0, 0.95, 0.8),
  outerColor = new THREE.Color(1.0, 0.55, 0.15),
  layer = 0,
  isMethalox = false
} = {}) {
  const cCore = coreColor instanceof THREE.Color ? coreColor.clone() : new THREE.Color(coreColor);
  const cOuter = outerColor instanceof THREE.Color ? outerColor.clone() : new THREE.Color(outerColor);
  return new THREE.ShaderMaterial({
    uniforms: {
      uCoreColor: { value: cCore },
      uOuterColor: { value: cOuter },
      uThrust: { value: 1.0 },
      uTime: { value: 0.0 },
      uLayer: { value: layer },
      uVacuum: { value: 0.0 },
      uIsMethalox: { value: isMethalox ? 1.0 : 0.0 },
      uAltKm: { value: 0.0 },
      uOpacity: { value: 1.0 },
      uLand: { value: 0.0 },
      uPlumeTint: PLUME_GRADE.tint
    },
    vertexShader: PLUME_VERT,
    fragmentShader: PLUME_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 2. Earth surface (NASA Blue Marble + Black Marble + Elevation Bump) */
/* ------------------------------------------------------------------ */

const EARTH_VERT = `
varying vec3 vW;
varying vec3 vNorm;
varying vec3 vViewPos;
void main() {
  vW = normalize(position);
  vNorm = normalize(mat3(modelMatrix) * position);
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vViewPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const EARTH_FRAG = `
precision highp float;
uniform vec3 uSun;
uniform sampler2D uLand;
uniform sampler2D uDayMap;
uniform sampler2D uNightMap;
uniform sampler2D uBumpMap;
uniform float uHasDay;
uniform float uHasNight;
uniform float uHasBump;
uniform vec3 uCamPos;
uniform sampler2D uPadSatTex;
uniform vec4 uPadBounds;
uniform float uPadSatMix;
uniform sampler2D uTightSatTex;
uniform vec4 uTightBounds;
uniform float uTightSatMix;
uniform sampler2D uRegSatTex;
uniform vec4 uRegBounds;
uniform float uRegSatMix;
uniform sampler2D uMidSatTex;
uniform vec4 uMidBounds;
uniform float uMidSatMix;
uniform sampler2D uLiveSatTex;
uniform vec4 uLiveBounds;
uniform float uLiveSatMix;
uniform float uTelemetryBlue;
uniform float uShowNight;
uniform float uCloudFade;
uniform float uOrb;
varying vec3 vW;
varying vec3 vNorm;
varying vec3 vViewPos;
${GLSL_HASH}
float fbm3(vec3 p) {
  float a = 0.5;
  float s = 0.0;
  for (int i = 0; i < 4; i++) {
    s += a * vnoise3(p);
    p = p * 2.07 + vec3(11.3, 5.7, 8.1);
    a *= 0.5;
  }
  return s;
}
// Multi-scale world-space close-up terrain height (zero UV seams or pole pinching)
float landMicroHeight(vec3 w, float wMid, float wClose, float wUltra) {
  float h = 0.0;
  if (wMid > 0.001) {
    h += (vnoise3(w * 620.0 + vec3(3.1, 7.4, 1.9)) - 0.5) * 0.42 * wMid;
    h += (vnoise3(w * 1950.0 + vec3(13.7, 2.3, 9.5)) - 0.5) * 0.32 * wMid;
  }
  if (wClose > 0.001) {
    h += (vnoise3(w * 6800.0 + vec3(5.9, 17.2, 4.1)) - 0.5) * 0.24 * wClose;
  }
  if (wUltra > 0.001) {
    h += (vnoise3(w * 22000.0 + vec3(23.4, 8.6, 15.2)) - 0.5) * 0.16 * wUltra;
  }
  return h;
}
float ggx(float NdH, float rough) {
  float a2 = rough * rough;
  float d = NdH * NdH * (a2 - 1.0) + 1.0;
  return a2 / (3.14159265 * d * d + 1e-5);
}
void main() {
  vec3 N = normalize(vNorm);
  vec3 L = normalize(uSun);
  vec3 camVec = uCamPos - vViewPos;
  float camDist = length(camVec);
  vec3 V = camVec / max(camDist, 1e-6);

  float lat = asin(clamp(vW.y, -1.0, 1.0));
  float lon = atan(-vW.z, vW.x);
  vec2 eqUv = vec2(lon / 6.28318530718 + 0.5, lat / 3.14159265359 + 0.5);

  vec4 m = texture2D(uLand, eqUv);
  float land = smoothstep(0.35, 0.65, m.r);
  float shelf = m.g;
  float city = m.b;

  float absLat = abs(lat) * 57.29578;
  float ndl = dot(N, L);
  float dayAmt = smoothstep(-0.12, 0.18, ndl);
  float iceMask = smoothstep(66.0, 72.0, absLat);
  // BH-91: at grazing view angles (low sim camera looking toward the horizon, or zoomed out CHASE) the sub-pixel land
  // relief and tonal noise alias into long horizontal streaks. Fade that detail out as the view flattens.
  float graze = smoothstep(0.04, 0.30, clamp(dot(N, V), 0.0, 1.0));

  // Smooth distance-based weights for close-up procedural surface detail (1.0 = 6371 km)
  float midDetailW = 1.0 - smoothstep(0.018, 0.068, camDist);     // fades in < ~430 km, full < ~115 km
  float closeDetailW = 1.0 - smoothstep(0.0035, 0.028, camDist);  // fades in < ~180 km, full < ~22 km
  float ultraDetailW = 1.0 - smoothstep(0.0008, 0.009, camDist);  // fades in < ~57 km, full < ~5 km

  // Tangent basis on unit sphere for analytical bump gradients
  vec3 T = normalize(vec3(-vW.z, 0.0, vW.x) + vec3(1e-5, 0.0, 0.0));
  vec3 B = normalize(cross(N, T));

  vec3 albedo;
  vec3 Nsurf = N;
  vec3 Nocean = N;

  float padSatActive = 0.0;
  float satClear = 0.0; // BH-97: weight of cloudless baked satellite imagery (skips the baked-cloud removal)
  if (uTelemetryBlue > 0.5) {
    // Telemetry Blue: clean dark-blue mission-control reference globe with zero satellite topography
    vec3 tbDeep = vec3(0.008, 0.025, 0.072);
    vec3 tbMid = vec3(0.012, 0.038, 0.102);
    vec3 tbShelf = vec3(0.018, 0.068, 0.155);
    vec3 tbOcean = mix(tbDeep, tbMid, smoothstep(-0.3, 0.6, ndl));
    tbOcean = mix(tbOcean, tbShelf, smoothstep(0.05, 0.8, shelf) * 0.65);
    vec3 tbLand = mix(vec3(0.028, 0.074, 0.168), vec3(0.044, 0.106, 0.222), smoothstep(0.0, 0.85, max(ndl, 0.0)));
    tbLand = mix(tbLand, vec3(0.058, 0.125, 0.245), iceMask * 0.35);
    vec3 tbCol = mix(tbOcean, tbLand, land);
    float tbNdV = clamp(dot(N, V), 0.0, 1.0);
    float tbDiff = clamp(dot(N, L), 0.0, 1.0);
    vec3 tbLit = tbCol * (0.68 + 0.58 * tbDiff);
    float tbRim = pow(1.0 - tbNdV, 3.0);
    tbLit += vec3(0.08, 0.28, 0.62) * tbRim * 0.32;
    gl_FragColor = vec4(tbLit, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    return;
  }
  if (uHasDay > 0.5) {
    // Real NASA Blue Marble Next Generation daytime albedo (decode sRGB -> linear)
    vec3 daySrgb = texture2D(uDayMap, eqUv).rgb;
    albedo = pow(max(daySrgb, vec3(0.0)), vec3(2.2));

    // Mid-range regional satellite patch (~400 km Copernicus Sentinel-2 Cloudless 2024)
    if (uRegSatMix > 0.001) {
      vec2 rUv = vec2(
        (lon - uRegBounds.z) / max(uRegBounds.w - uRegBounds.z, 1e-6),
        (lat - uRegBounds.x) / max(uRegBounds.y - uRegBounds.x, 1e-6)
      );
      if (rUv.x > 0.0 && rUv.x < 1.0 && rUv.y > 0.0 && rUv.y < 1.0) {
        vec2 dEdgeR = min(rUv, 1.0 - rUv);
        float edgeFR = smoothstep(0.0, 0.14, dEdgeR.x) * smoothstep(0.0, 0.14, dEdgeR.y);
        float regW = clamp(edgeFR * uRegSatMix, 0.0, 1.0);
        vec3 regSrgb = texture2D(uRegSatTex, rUv).rgb;
        vec3 regLin = pow(max(regSrgb, vec3(0.0)), vec3(2.2));
        albedo = mix(albedo, regLin, regW);
        padSatActive = max(padSatActive, regW * 0.65);
        satClear = max(satClear, regW);
      }
    }

    // BH-97 mid regional tier (60 to 80 km, about 30 to 40 m/px Sentinel-2 cloudless). Sits between the 400 km regional
    // patch and the 27 km pad patch; blended in albedo space on the same sphere so it cannot z-fight at any altitude.
    if (uMidSatMix > 0.001) {
      vec2 mUv = vec2(
        (lon - uMidBounds.z) / max(uMidBounds.w - uMidBounds.z, 1e-6),
        (lat - uMidBounds.x) / max(uMidBounds.y - uMidBounds.x, 1e-6)
      );
      if (mUv.x > 0.0 && mUv.x < 1.0 && mUv.y > 0.0 && mUv.y < 1.0) {
        vec2 dEdgeM = min(mUv, 1.0 - mUv);
        float edgeFM = smoothstep(0.0, 0.20, dEdgeM.x) * smoothstep(0.0, 0.20, dEdgeM.y);
        float midW = clamp(edgeFM * uMidSatMix, 0.0, 1.0);
        vec3 midSrgb = texture2D(uMidSatTex, mUv).rgb;
        vec3 midLin = pow(max(midSrgb, vec3(0.0)), vec3(2.2));
        albedo = mix(albedo, midLin, midW);
        padSatActive = max(padSatActive, midW * 0.72);
        satClear = max(satClear, midW);
      }
    }

    // Opt-in online streaming tile layer (OFF by default; locked OFF in private local telemetry mode)
    if (uLiveSatMix > 0.001) {
      vec2 lUv = vec2(
        (lon - uLiveBounds.z) / max(uLiveBounds.w - uLiveBounds.z, 1e-6),
        (lat - uLiveBounds.x) / max(uLiveBounds.y - uLiveBounds.x, 1e-6)
      );
      if (lUv.x > 0.0 && lUv.x < 1.0 && lUv.y > 0.0 && lUv.y < 1.0) {
        vec2 dEdgeL = min(lUv, 1.0 - lUv);
        float edgeFL = smoothstep(0.0, 0.12, dEdgeL.x) * smoothstep(0.0, 0.12, dEdgeL.y);
        float liveW = clamp(edgeFL * uLiveSatMix, 0.0, 1.0);
        vec3 liveSrgb = texture2D(uLiveSatTex, lUv).rgb;
        vec3 liveLin = pow(max(liveSrgb, vec3(0.0)), vec3(2.2));
        albedo = mix(albedo, liveLin, liveW);
        padSatActive = max(padSatActive, liveW * 0.8);
        satClear = max(satClear, liveW);
      }
    }

    // High-resolution local satellite patch (USGS ortho/NAIP + Copernicus Sentinel-2)
    // Texture uploaded with flipY = true: v = 1 at latMax (north), v = 0 at latMin (south)
    if (uPadSatMix > 0.001) {
      vec2 pUv = vec2(
        (lon - uPadBounds.z) / max(uPadBounds.w - uPadBounds.z, 1e-6),
        (lat - uPadBounds.x) / max(uPadBounds.y - uPadBounds.x, 1e-6)
      );
      if (pUv.x > 0.0 && pUv.x < 1.0 && pUv.y > 0.0 && pUv.y < 1.0) {
        vec2 dEdge = min(pUv, 1.0 - pUv);
        float edgeF = smoothstep(0.0, 0.14, dEdge.x) * smoothstep(0.0, 0.14, dEdge.y);
        vec2 cOff = (pUv - 0.5) * 2.0;
        float radF = 1.0 - smoothstep(0.76, 1.0, length(cOff));
        float satW = clamp(edgeF * mix(0.68, 1.0, radF) * uPadSatMix, 0.0, 1.0);
        vec3 satSrgb = texture2D(uPadSatTex, pUv).rgb;
        vec3 satLin = pow(max(satSrgb, vec3(0.0)), vec3(2.2));
        // BH-97: the single-date Sentinel water fill baked into the pad patch (turquoise shallows, glint) clashes with the
        // cloudless regional layers beneath it. Where the pad patch reads as open water, relax it toward the underlying layer
        // so the 27 km box never shows as a tinted rectangle. Land keeps the full pad patch detail.
        float satWater = smoothstep(0.03, 0.14, min(satLin.b, satLin.g) - satLin.r * 1.15) * (1.0 - smoothstep(1.05, 1.45, satLin.g / max(satLin.b, 1e-4)));
        satLin = mix(satLin, albedo, satWater * 0.88 * clamp(uMidSatMix + uRegSatMix, 0.0, 1.0));
        albedo = mix(albedo, satLin, satW);
        padSatActive = satW;
        satClear = max(satClear, satW);
      }
    }

    // BH-93 sharp inner tier (3 to 6 m/px RGBA, alpha already carries aerial coverage x border feather).
    // Same lat/lon equirect mapping as the 27 km patch; blends over it so there is no seam.
    if (uTightSatMix > 0.001) {
      vec2 tUv = vec2(
        (lon - uTightBounds.z) / max(uTightBounds.w - uTightBounds.z, 1e-6),
        (lat - uTightBounds.x) / max(uTightBounds.y - uTightBounds.x, 1e-6)
      );
      if (tUv.x > 0.0 && tUv.x < 1.0 && tUv.y > 0.0 && tUv.y < 1.0) {
        vec4 tS = texture2D(uTightSatTex, tUv);
        float tW = clamp(tS.a * uTightSatMix, 0.0, 1.0);
        vec3 tLin = pow(max(tS.rgb, vec3(0.0)), vec3(2.2));
        // BH-97: same open-water relax as the pad patch so aerial water (NAIP sun glint, turquoise shallows) never shows a tinted box.
        float tWater = smoothstep(0.03, 0.14, min(tLin.b, tLin.g) - tLin.r * 1.15) * (1.0 - smoothstep(1.05, 1.45, tLin.g / max(tLin.b, 1e-4)));
        tLin = mix(tLin, albedo, tWater * 0.88 * clamp(uMidSatMix + uRegSatMix, 0.0, 1.0));
        albedo = mix(albedo, tLin, tW);
        padSatActive = max(padSatActive, tW);
        satClear = max(satClear, tW);
      }
    }

    // Real NASA global elevation bump normal perturbation on land
    if (uHasBump > 0.5 && land > 0.05) {
      vec2 du = vec2(1.0 / 2048.0, 0.0);
      vec2 dv = vec2(0.0, 1.0 / 1024.0);
      float hL = texture2D(uBumpMap, eqUv - du).r;
      float hR = texture2D(uBumpMap, eqUv + du).r;
      float hD = texture2D(uBumpMap, eqUv - dv).r;
      float hU = texture2D(uBumpMap, eqUv + dv).r;
      float bumpStrength = 2.6 * land * (1.0 - iceMask * 0.6) * mix(0.25, 1.0, graze);
      Nsurf = normalize(N + T * (hL - hR) * bumpStrength + B * (hD - hU) * bumpStrength);
    }

    // Multi-scale procedural land micro-detail & analytical micro-normal relief for close-ups
    if (midDetailW > 0.001 && land > 0.02) {
      float h0 = landMicroHeight(vW, midDetailW, closeDetailW, ultraDetailW);
      float eps = mix(0.00028, 0.000032, ultraDetailW);
      float hT = landMicroHeight(normalize(vW + T * eps), midDetailW, closeDetailW, ultraDetailW);
      float hB = landMicroHeight(normalize(vW + B * eps), midDetailW, closeDetailW, ultraDetailW);

      // Crisp coastal scrub / sand / rocky terrain tonal modulation preserving NASA macro colors
      float patchN = vnoise3(vW * 1100.0 + vec3(4.2, 11.8, 6.7)) - 0.5;
      float gritN = vnoise3(vW * 12500.0 + vec3(9.1, 3.4, 19.2)) - 0.5;
      float fineGrit = vnoise3(vW * 42000.0 + vec3(17.3, 6.2, 28.4)) - 0.5;
      float modAmt = (h0 * 0.68 + patchN * 0.24 * closeDetailW + gritN * 0.20 * closeDetailW + fineGrit * 0.16 * ultraDetailW) * land * (1.0 - iceMask * 0.7) * graze;
      vec3 warmTint = mix(vec3(0.90, 0.98, 0.88), vec3(1.12, 1.04, 0.90), smoothstep(-0.16, 0.20, h0 + patchN * 0.5));
      albedo = mix(albedo, albedo * warmTint * clamp(1.0 + modAmt, 0.68, 1.32), land * (0.50 * midDetailW + 0.50 * closeDetailW) * (1.0 - padSatActive * 0.68));

      // Analytical normal perturbation for crisp sunlit terrain micro-relief at 6-40 km altitude
      float microBump = (0.75 * midDetailW + 1.45 * closeDetailW + 0.95 * ultraDetailW) * land * (1.0 - iceMask * 0.65) * graze;
      Nsurf = normalize(Nsurf + (T * (h0 - hT) + B * (h0 - hB)) * microBump * 3.6);
    }

    // Ocean richness + close-up wind-wave micro-normal ripples
    vec3 oceanBase = albedo * vec3(0.95, 1.02, 1.08);
    if (closeDetailW > 0.001 && land < 0.98) {
      float w1 = vnoise3(vW * 4200.0 + vec3(2.1, 5.4, 8.3)) - 0.5;
      float w2 = vnoise3(vW * 15500.0 + vec3(14.7, 3.9, 6.1)) - 0.5;
      float wT = vnoise3((vW + T * 0.000045) * 15500.0 + vec3(14.7, 3.9, 6.1)) - 0.5;
      float wB = vnoise3((vW + B * 0.000045) * 15500.0 + vec3(14.7, 3.9, 6.1)) - 0.5;
      float waveStrength = (0.14 * closeDetailW + 0.16 * ultraDetailW) * (1.0 - land) * (1.0 - iceMask) * mix(0.2, 1.0, graze);
      Nocean = normalize(N + (T * (w2 - wT) + B * (w2 - wB)) * waveStrength * 1.45);
      oceanBase *= (1.0 + (w1 * 0.055 + w2 * 0.04) * closeDetailW);
    }
    albedo = mix(oceanBase, albedo, land);

    // BH-91: the NASA day texture has real clouds baked into it. Seen from a sim camera near the ground (vehicle
    // below the cloud deck, uCloudFade 0) those blotches stretch into long white streaks across the sea and coast.
    // Replace the white cloud pixels with plain ocean or land colour, fading back to the full texture by 6 km.
    float minC = min(albedo.r, min(albedo.g, albedo.b));
    float baked = mix(smoothstep(0.035, 0.18, minC), smoothstep(0.10, 0.34, minC), land);
    vec3 clearCol = mix(vec3(0.010, 0.046, 0.115), vec3(0.075, 0.085, 0.045), land);
    float deCloud = (1.0 - uCloudFade) * baked * (1.0 - iceMask) * (1.0 - max(padSatActive, satClear));
    albedo = mix(albedo, clearCol, deCloud);
  } else {
    // Graceful procedural fallback while textures load or offline
    float nLarge = fbm3(vW * 6.0);
    float nMid = fbm3(vW * 22.0 + 3.0);
    float nFine = vnoise3(vW * 90.0);

    vec3 deep = vec3(0.004, 0.014, 0.055);
    vec3 mid = vec3(0.008, 0.032, 0.095);
    vec3 shallow = vec3(0.015, 0.14, 0.22);
    vec3 ocean = mix(deep, mid, smoothstep(0.0, 0.5, nLarge));
    ocean = mix(ocean, shallow, smoothstep(0.05, 0.75, shelf) * 0.85);

    float latJitter = (nLarge - 0.5) * 9.0 + (nMid - 0.5) * 4.0;
    float eLat = absLat + latJitter;
    vec3 desert = vec3(0.32, 0.22, 0.09);
    vec3 desertDark = vec3(0.18, 0.10, 0.045);
    vec3 olive = vec3(0.055, 0.095, 0.02);
    vec3 emerald = vec3(0.015, 0.085, 0.02);
    vec3 tundra = vec3(0.13, 0.14, 0.10);
    vec3 ice = vec3(0.75, 0.80, 0.88);

    float vegNoise = smoothstep(0.3, 0.7, nMid);
    vec3 veg = mix(olive, emerald, vegNoise);
    float tropical = 1.0 - smoothstep(10.0, 24.0, eLat);
    veg = mix(veg, emerald * vec3(0.8, 1.0, 0.8), tropical * 0.6);

    float aridBand = smoothstep(14.0, 20.0, eLat) * (1.0 - smoothstep(30.0, 36.0, eLat));
    float aridNoise = smoothstep(0.35, 0.65, nLarge + (nMid - 0.5) * 0.4);
    vec3 arid = mix(desertDark, desert, nMid);
    vec3 landCol = mix(veg, arid, aridBand * aridNoise);
    landCol = mix(landCol, tundra, smoothstep(52.0, 66.0, eLat));
    landCol = mix(landCol, ice, iceMask);
    landCol *= 0.90 + 0.18 * nFine;
    albedo = mix(ocean, landCol, land);
  }

  /* ---------------- Lighting (linear HDR) ---------------- */
  float diff = clamp(dot(Nsurf, L) + 0.15 * uOrb, 0.0, 1.0);
  // BH-89: subtle broken cloud shadow on sunlit Earth surface + cleaner daylight balance
  float cShadowNoise = fbm3(vW * 5.2 + vec3(0.04, 0.02, 0.03)) * 0.65 + fbm3(vW * 14.5) * 0.35;
  float cShadow = 1.0 - 0.22 * uCloudFade * smoothstep(0.50, 0.74, cShadowNoise) * smoothstep(0.05, 0.30, ndl);
  vec3 sunCol = vec3(1.0, 0.98, 0.94);
  vec3 lit = albedo * (diff * (1.82 + 0.55 * uOrb) * cShadow * sunCol + vec3(0.012, 0.022, 0.048));

  // Ocean-only GGX specular sunglint (masked by coastline land mask so continents never shine)
  vec3 H = normalize(L + V);
  float NdH = clamp(dot(Nocean, H), 0.0, 1.0);
  float NdV = clamp(dot(N, V), 0.0, 1.0);
  float wave = (vnoise3(vW * 160.0) - 0.5) * 0.018;
  float roughWater = mix(0.09, 0.135, closeDetailW);
  float D = ggx(clamp(NdH + wave, 0.0, 1.0), roughWater);
  float F0 = 0.02;
  float fresSpec = F0 + (1.0 - F0) * pow(1.0 - clamp(dot(H, V), 0.0, 1.0), 5.0);
  float spec = min(D * fresSpec * max(ndl, 0.0) * 0.11, 2.2);
  lit += sunCol * spec * (1.0 - land) * smoothstep(0.0, 0.1, ndl) * (1.0 - iceMask);

  // Subtle, narrow (~3-5 deg) sunset/sunrise terminator transition into night
  float twiCore = exp(-pow((ndl - 0.01) / 0.042, 2.0));
  float twiGold = exp(-pow((ndl - 0.05) / 0.055, 2.0));
  vec3 twiOrange = vec3(0.95, 0.38, 0.14);
  vec3 twiAmber = vec3(0.96, 0.62, 0.32);
  float twiMask = smoothstep(-0.08, 0.02, ndl);
  lit += (twiOrange * twiCore * 0.09 + twiAmber * twiGold * 0.045) * (0.50 + 0.50 * land) * twiMask * (1.0 - 0.6 * uOrb);
  lit += twiOrange * twiCore * pow(1.0 - NdV, 2.8) * 0.07 * twiMask;

  // Night city lights: real NASA Black Marble with procedural fallback (fade grazing horizon streaks at low cam)
  float night = 1.0 - smoothstep(-0.04, 0.08, ndl + 0.20 * uOrb);
  float lowCamNight = 1.0 - smoothstep(0.004, 0.042, max(length(uCamPos) - 1.0, 0.0));
  float nightHorizonFade = mix(1.0, smoothstep(0.04, 0.22, NdV), lowCamNight * 0.92);
  if (uShowNight > 0.5) {
    if (uHasNight > 0.5) {
      vec3 nightSrgb = texture2D(uNightMap, eqUv).rgb;
      vec3 lights = max(nightSrgb - vec3(0.04, 0.06, 0.18), vec3(0.0));
      lights = pow(lights, vec3(1.85)) * vec3(1.35, 1.05, 0.72);
      lit += lights * night * nightHorizonFade * 1.45;
    } else {
      float cluster = smoothstep(0.62, 0.82, fbm3(vW * 70.0 + 2.0));
      float cluster2 = smoothstep(0.55, 0.9, vnoise3(vW * 240.0));
      float cityMask = land * city * (0.35 * cluster + 0.9 * cluster * cluster2 + 0.08 * cluster2) * (1.0 - iceMask);
      lit += vec3(1.0, 0.58, 0.18) * cityMask * night * nightHorizonFade * 0.65;
    }
  }

  // Smooth aerial perspective & Rayleigh Fresnel haze on the day side
  float rim = pow(1.0 - NdV, mix(3.0, 2.1, uOrb));
  vec3 limbCol = mix(vec3(0.16, 0.42, 0.95), vec3(0.22, 0.52, 1.0), uOrb);
  lit += limbCol * rim * (0.30 + 1.45 * uOrb) * smoothstep(-0.1 - 0.20 * uOrb, 0.4, ndl);
  // Unified physical Rayleigh + forward Mie aerial perspective matching ATMO_FRAG and SKY_FRAG
  float lowCam = 1.0 - smoothstep(0.004, 0.042, max(length(uCamPos) - 1.0, 0.0));
  float horizHaze = pow(1.0 - NdV, 2.3) * lowCam * dayAmt;
  float muViewSun = clamp(dot(-V, L), -1.0, 1.0);
  float gMie = 0.72;
  float mieFwd = clamp((1.0 - gMie * gMie) / pow(1.0 + gMie * gMie - 2.0 * gMie * muViewSun, 1.5) * 0.04, 0.0, 1.2);
  vec3 rayleighAir = mix(vec3(0.22, 0.42, 0.76), vec3(0.88, 0.66, 0.42), clamp(twiCore * 0.65 + mieFwd * 0.25, 0.0, 0.85));
  lit = mix(lit, rayleighAir * (0.52 + 0.48 * diff), clamp(horizHaze * 0.52, 0.0, 0.58));
  lit += vec3(0.95, 0.76, 0.52) * mieFwd * horizHaze * 0.16;
  lit += vec3(0.014, 0.035, 0.09) * (1.0 - NdV) * 0.36 * dayAmt;

  gl_FragColor = vec4(lit, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export function createEarthMaterial(uSun, landMaskTex) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uSun: asUniform(uSun, new THREE.Vector3(1, 0.3, 0.2)),
      uLand: { value: landMaskTex },
      uDayMap: { value: null },
      uNightMap: { value: null },
      uBumpMap: { value: null },
      uHasDay: { value: 0.0 },
      uHasNight: { value: 0.0 },
      uHasBump: { value: 0.0 },
      uCamPos: { value: new THREE.Vector3(0, 0, 5) },
      uPadSatTex: { value: null },
      uPadBounds: { value: new THREE.Vector4(0, 1, 0, 1) },
      uPadSatMix: { value: 0.0 },
      uTightSatTex: { value: null },
      uTightBounds: { value: new THREE.Vector4(0, 1, 0, 1) },
      uTightSatMix: { value: 0.0 },
      uRegSatTex: { value: null },
      uRegBounds: { value: new THREE.Vector4(0, 1, 0, 1) },
      uRegSatMix: { value: 0.0 },
      uMidSatTex: { value: null },
      uMidBounds: { value: new THREE.Vector4(0, 1, 0, 1) },
      uMidSatMix: { value: 0.0 },
      uLiveSatTex: { value: null },
      uLiveBounds: { value: new THREE.Vector4(0, 1, 0, 1) },
      uLiveSatMix: { value: 0.0 },
      uTelemetryBlue: { value: 0.0 },
      uShowNight: { value: 1.0 },
      uCloudFade: { value: 1.0 },
      uOrb: ORBITAL_EXPOSURE
    },
    vertexShader: EARTH_VERT,
    fragmentShader: EARTH_FRAG,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 3. Cloud layer                                                      */
/* ------------------------------------------------------------------ */

const CLOUD_VERT = `
varying vec3 vW;
varying vec3 vNorm;
varying vec3 vPosW;
void main() {
  vW = normalize(position);
  vNorm = normalize(mat3(modelMatrix) * position);
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vPosW = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const CLOUD_FRAG = `
precision highp float;
uniform vec3 uSun;
uniform float uTime;
uniform float uSimFade;
varying vec3 vW;
varying vec3 vNorm;
varying vec3 vPosW;
${GLSL_HASH}
float fbm3(vec3 p) {
  float a = 0.5;
  float s = 0.0;
  for (int i = 0; i < 4; i++) {
    s += a * vnoise3(p);
    p = p * 2.05 + vec3(7.1, 13.4, 3.9);
    a *= 0.5;
  }
  return s;
}
void main() {
  vec3 N = normalize(vNorm);
  vec3 L = normalize(uSun);
  vec3 V = normalize(cameraPosition - vPosW);

  // BH-89: crisp broken cumulus/stratocumulus cloud layer visible from 4 km ascent through orbit
  float ndv = abs(dot(N, V));
  float grazingFade = smoothstep(0.06, 0.30, ndv);
  float camAlt = max(length(cameraPosition) - 1.0, 0.0);
  float lowAltFade = smoothstep(0.00055, 0.0038, camAlt);
  // BH-91: the shell lives at the surface radius, so a zoomed-out CHASE camera several km above a vehicle that is
  // still near the pad would see it as a stretched white sheet over the ground and sea. uSimFade (from the vehicle's
  // real telemetry altitude in sim cameras, 1 in GLOBE and FREE) keeps it off until the vehicle is truly above it.
  float shellFade = grazingFade * lowAltFade * uSimFade;
  if (shellFade < 0.005) discard;

  float ndl = dot(N, L);

  // Slowly drifting planetary weather bands + crisp mesoscale broken cloud cells
  float drift = uTime * 0.004;
  float cs = cos(drift), sn = sin(drift);
  vec3 p = vec3(vW.x * cs - vW.z * sn, vW.y, vW.x * sn + vW.z * cs);

  vec3 warp = vec3(
    fbm3(p * 4.2 + vec3(1.2, 0.0, 2.4)),
    fbm3(p * 4.2 + vec3(5.3, 2.1, 0.7)),
    fbm3(p * 4.2 + vec3(0.4, 6.2, 3.1))
  );
  float c1 = fbm3(p * 5.2 + (warp - 0.5) * 1.45);
  float c2 = fbm3(p * 14.5 + warp * 0.9);
  float c3 = fbm3(p * 36.0 + warp * 0.4);
  float lat = abs(p.y);
  float belt = 0.88 + 0.24 * exp(-pow((lat - 0.1) / 0.18, 2.0)) + 0.22 * exp(-pow((lat - 0.65) / 0.22, 2.0));
  float rawC = (c1 * 0.55 + c2 * 0.30 + c3 * 0.15) * belt;
  float cov = smoothstep(0.44, 0.70, rawC);

  if (cov < 0.01) discard;

  float diff = clamp(ndl * 0.88 + 0.14, 0.0, 1.0);
  float day = smoothstep(-0.14, 0.20, ndl);
  float twi = exp(-pow(ndl / 0.055, 2.0));
  // Crisp sunlit cloud tops with subtle self-shadow contrast
  float topLight = 0.86 + 0.22 * smoothstep(0.50, 0.78, c2 * 0.6 + c3 * 0.4);
  vec3 col = mix(vec3(0.02, 0.03, 0.06), vec3(0.92, 0.95, 0.99) * diff * topLight, day);
  // Unified Mie forward-scattering silver lining along sun direction
  float muCloud = clamp(dot(-V, L), -1.0, 1.0);
  float gC = 0.68;
  float mieCloud = clamp((1.0 - gC * gC) / pow(1.0 + gC * gC - 2.0 * gC * muCloud, 1.5) * 0.05, 0.0, 1.3);
  col += vec3(1.0, 0.94, 0.84) * mieCloud * 0.28 * day;
  col += vec3(0.92, 0.46, 0.22) * twi * 0.10;

  gl_FragColor = vec4(col, cov * 0.76 * shellFade);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export function createCloudMaterial(uSun) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uSun: asUniform(uSun, new THREE.Vector3(1, 0.3, 0.2)),
      uTime: { value: 0.0 },
      uSimFade: { value: 1.0 }
    },
    vertexShader: CLOUD_VERT,
    fragmentShader: CLOUD_FRAG,
    transparent: true,
    depthWrite: false,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 4. Atmospheric limb shell                                           */
/* ------------------------------------------------------------------ */

const ATMO_VERT = `
varying vec3 vNorm;
varying vec3 vViewDirW;
varying vec3 vPosW;
void main() {
  vNorm = normalize(mat3(modelMatrix) * position);
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vPosW = wp.xyz;
  vViewDirW = normalize(cameraPosition - wp.xyz);
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const ATMO_FRAG = `
precision highp float;
uniform vec3 uSun;
uniform float uAtmo;
uniform float uOrb;
varying vec3 vNorm;
varying vec3 vViewDirW;
varying vec3 vPosW;
void main() {
  vec3 L = normalize(uSun);
  vec3 P0 = cameraPosition;
  vec3 rayVec = vPosW - P0;
  float tEnd = length(rayVec);
  if (tEnd < 1e-6) discard;
  vec3 D = rayVec / tEnd;

  // Actual outer shell radius from mesh geometry (works for 1.028 or 1.036)
  float rShell = max(length(vPosW), 1.015);
  float hShell = max(rShell - 1.0, 0.015);

  // Entry intersection with outer atmosphere shell (0.0 if camera is inside the atmosphere)
  float b = dot(P0, D);
  float c = dot(P0, P0) - rShell * rShell;
  float disc = b * b - c;
  if (disc <= 0.0) discard;
  float tNear = max(0.0, -b - sqrt(disc));
  float tFar = tEnd;
  float pathLen = max(tFar - tNear, 0.0);
  if (pathLen <= 1e-6) discard;

  // 4-point physical Rayleigh + Mie optical depth integration along the view ray
  float segLen = pathLen * 0.25;
  float optR = 0.0;
  float optM = 0.0;
  float sunAccum = 0.0;
  float wAccum = 1e-5;

  for (int i = 0; i < 4; i++) {
    float tMid = tNear + (float(i) + 0.5) * segLen;
    vec3 p = P0 + D * tMid;
    float r = length(p);
    float u = clamp((r - 1.0) / hShell, 0.0, 1.0);

    // Smooth outer-rim feather reaches EXACT 0.0 well before the geometric sphere boundary
    float outerFade = 1.0 - smoothstep(0.54, 0.985, u);
    outerFade *= outerFade;

    float rhoR = exp(-u * 6.8) * outerFade;
    float rhoM = exp(-u * 14.5) * outerFade;
    optR += rhoR * segLen;
    optM += rhoM * segLen;

    float sDot = dot(p / max(r, 1e-5), L);
    sunAccum += sDot * rhoR;
    wAccum += rhoR;
  }

  // Normalize optical depth to physical visual range (smooth exponential transmittance, zero hard clipping)
  float tauR = 1.0 - exp(-optR * 6.2);
  float tauM = 1.0 - exp(-optM * 9.5);
  float intensity = clamp(tauR * 0.95 + tauM * 0.45, 0.0, 1.0);
  if (intensity < 0.002) discard;

  float sunDot = sunAccum / wAccum;
  float dayAmt = smoothstep(-0.24 - 0.16 * uOrb, 0.32 - 0.16 * uOrb, sunDot);

  // Smooth spectral Rayleigh gradient: deep royal blue high -> cobalt mid -> bright cyan-sky near surface
  vec3 royal = vec3(0.012, 0.045, 0.26);
  vec3 cobalt = vec3(0.04, 0.19, 0.72);
  vec3 cyan = vec3(0.18, 0.58, 1.0);
  vec3 col = mix(royal, cobalt, smoothstep(0.06, 0.42, tauR));
  col = mix(col, cyan, smoothstep(0.32, 0.85, tauR));

  // Forward-scattered Mie solar glow
  float mu = clamp(dot(D, L), -1.0, 1.0);
  float g = 0.74;
  float miePhase = (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * mu, 1.5);
  miePhase = clamp(miePhase * 0.045, 0.0, 1.4);
  col += vec3(0.95, 0.72, 0.42) * miePhase * tauM * 0.55 * dayAmt;

  // Sunset / sunrise terminator amber glow along the limb
  float twi = exp(-pow(sunDot / 0.09, 2.0));
  col = mix(col, vec3(0.92, 0.44, 0.18), twi * 0.20 * (1.0 - 0.75 * uOrb) * smoothstep(0.20, 0.80, tauR));

  float alpha = intensity * mix(0.04 + 0.22 * uOrb, 0.88 + 0.08 * uOrb, dayAmt) * clamp(uAtmo, 0.0, 1.4);
  alpha = clamp(alpha, 0.0, 0.96);
  gl_FragColor = vec4(col * (0.62 + 0.55 * dayAmt) * (1.0 + 0.85 * uOrb) * alpha, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export function createAtmosphereMaterial(uSun, uAtmo) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uSun: asUniform(uSun, new THREE.Vector3(1, 0.3, 0.2)),
      uAtmo: asUniform(uAtmo, 1.0),
      uOrb: ORBITAL_EXPOSURE
    },
    vertexShader: ATMO_VERT,
    fragmentShader: ATMO_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    blending: THREE.AdditiveBlending,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 5. Sky dome (with HDR solar disc & corona for selective bloom)      */
/* ------------------------------------------------------------------ */

const SKY_VERT = `
varying vec3 vDir;
void main() {
  vDir = normalize(position);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vec4 clip = projectionMatrix * mv;
  gl_Position = clip.xyww;
}
`;

const SKY_FRAG = `
precision highp float;
uniform vec3 uUp;
uniform float uAlt;
uniform vec3 uSun;
uniform float uSkyGain;
uniform vec3 uSkyTint;
uniform float uSkyDeep;
varying vec3 vDir;
void main() {
  vec3 d = normalize(vDir);
  vec3 up = normalize(uUp);
  vec3 L = normalize(uSun);

  float alt = max(uAlt, 0.0);
  float h = dot(d, up);
  float sunH = dot(L, up);

  float dens = 1.0 - smoothstep(8.0, 85.0, alt);
  dens = dens * dens;
  float strat = smoothstep(2.0, 45.0, alt);

  // Linear sky palette (stays well below bloom threshold 0.88)
  vec3 zenithLow = vec3(0.032, 0.145, 0.56);
  vec3 zenithHigh = vec3(0.004, 0.015, 0.095);
  vec3 horizonLow = vec3(0.28, 0.44, 0.68);
  vec3 horizonHigh = vec3(0.04, 0.12, 0.38);
  vec3 zenith = mix(zenithLow, zenithHigh, strat);
  vec3 horizon = mix(horizonLow, horizonHigh, strat);

  float hh = clamp(h, 0.0, 1.0);
  float horizonBlend = pow(1.0 - hh, mix(3.0, 5.0, strat)) * (1.0 - 0.9 * uSkyDeep);   // BH-84 per-cue grade: deeper, clearer sky
  vec3 sky = mix(zenith, horizon, horizonBlend);

  float dayF = smoothstep(-0.18, 0.12, sunH);
  sky *= (0.03 + 0.97 * dayF);

  float mu = clamp(dot(d, L), -1.0, 1.0);
  float twi = exp(-pow(sunH / 0.18, 2.0));
  sky += vec3(0.95, 0.30, 0.08) * twi * pow(clamp(mu * 0.5 + 0.5, 0.0, 1.0), 4.0) * pow(1.0 - hh, 3.0) * 0.55;

  // Rayleigh horizon haze
  sky += vec3(0.20, 0.32, 0.56) * pow(1.0 - hh, 6.0) * 0.22 * dens * dayF * (1.0 - uSkyDeep);

  // Mie solar aureole
  float g = 0.78;
  float mie = (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * mu, 1.5);
  mie = clamp(mie * 0.025, 0.0, 1.8);
  sky += vec3(1.0, 0.80, 0.48) * mie * dens * dayF * 0.38;

  float spaceFade = 1.0 - smoothstep(58.0, 90.0, alt);
  sky *= spaceFade;

  // Solar disc (HDR > 2.5 so selective bloom creates a natural optical solar glow)
  float ang = acos(clamp(mu, -1.0, 1.0));
  float discR = 0.0095;
  float disc = 1.0 - smoothstep(discR * 0.92, discR * 1.04, ang);
  float limbDark = 1.0 - 0.25 * pow(clamp(ang / discR, 0.0, 1.0), 2.0);
  vec3 discCol = vec3(1.0, 0.96, 0.86) * 4.2 * limbDark;
  // BH-89: stronger optical solar bloom and broad 40-deg lens glare halo in onboard/space views
  float corona = exp(-ang * 48.0) * 0.92 + exp(-ang * 11.0) * 0.26 + exp(-ang * 3.8) * 0.085;
  vec3 coronaCol = vec3(1.0, 0.91, 0.74) * corona;
  float ring = exp(-pow((ang - 0.026) / 0.0035, 2.0)) * 0.06;
  vec3 ringCol = vec3(0.80, 0.90, 1.0) * ring;

  float sunVisible = max(smoothstep(-0.02, 0.02, dot(L, up) + 0.012), 1.0 - dens);
  vec3 sun = (discCol * disc + coronaCol + ringCol) * sunVisible * mix(0.65, 1.0, 1.0 - dens);

  vec3 col = sky * uSkyGain * uSkyTint + sun;
  // Soft coastal horizon aerial-perspective mist so pad ground blends smoothly into sky
  float horizonMist = exp(-pow(h / 0.055, 2.0)) * dens * dayF * (1.0 - uSkyDeep);
  col += vec3(0.24, 0.34, 0.48) * horizonMist * 0.22;
  float below = smoothstep(-0.14, 0.03, h);
  float skyAlpha = clamp(max(spaceFade * below, disc * sunVisible), 0.0, 1.0);
  float glowAlpha = clamp(max(corona, ring * 4.0) * sunVisible, 0.0, 1.0);
  float alpha = clamp(max(skyAlpha, glowAlpha), 0.0, 1.0);

  gl_FragColor = vec4(col, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createSkyDomeMaterial(uUp, uAlt, uSun) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uSkyGain: { value: 1.0 },
      uSkyTint: { value: new THREE.Vector3(1, 1, 1) },
      uSkyDeep: { value: 0.0 },
      uUp: asUniform(uUp, new THREE.Vector3(0, 1, 0)),
      uAlt: asUniform(uAlt, 0.0),
      uSun: asUniform(uSun, new THREE.Vector3(1, 0.3, 0.2))
    },
    vertexShader: SKY_VERT,
    fragmentShader: SKY_FRAG,
    transparent: true,
    depthWrite: false,
    depthTest: true,
    side: THREE.BackSide,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 6. Starfield                                                        */
/* ------------------------------------------------------------------ */

const STAR_VERT = `
uniform float uPixelRatio;
attribute float aSize;
attribute vec3 color;
varying vec3 vColor;
void main() {
  vColor = color;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = clamp(aSize * uPixelRatio, 1.0, 2.8);
}
`;

const STAR_FRAG = `
precision mediump float;
uniform float uOpacity;
varying vec3 vColor;
void main() {
  vec2 p = gl_PointCoord - vec2(0.5);
  float r2 = dot(p, p) * 4.0;
  float g = exp(-r2 * 4.5);
  float core = exp(-r2 * 16.0);
  float a = clamp(g * 0.75 + core * 0.5, 0.0, 1.0) * uOpacity;
  if (a < 0.01) discard;
  gl_FragColor = vec4(vColor * (0.6 + 0.5 * core), a);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createStarfieldMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uOpacity: { value: 1.0 },
      uPixelRatio: { value: 1.0 }
    },
    vertexShader: STAR_VERT,
    fragmentShader: STAR_FRAG,
    transparent: true,
    depthWrite: false,
    depthTest: true,
    blending: THREE.AdditiveBlending,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 7. Vapor cone                                                       */
/* ------------------------------------------------------------------ */

const VAPOR_VERT = `
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
void main() {
  vUv = uv;
  vNormalV = normalize(normalMatrix * normal);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

const VAPOR_FRAG = `
precision mediump float;
uniform float uIntensity;
uniform float uTime;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
${GLSL_HASH}
void main() {
  if (uIntensity <= 0.005) discard;
  float y = clamp(vUv.y, 0.0, 1.0);
  // Soft axial caps: both cylinder ends fade out so the cone cannot leave hard discs or stray beams
  float lead = smoothstep(1.0, 0.90, y) * smoothstep(0.78, 0.92, y);
  float trail = smoothstep(0.0, 0.22, y) * (1.0 - smoothstep(0.70, 0.98, y));
  float body = smoothstep(0.04, 0.18, y) * smoothstep(0.98, 0.86, y);
  vec2 vp = vec2(vUv.x * 8.0, y * 4.0 + uTime * 3.8);
  float n1 = vnoise2(vp) * 0.55 + vnoise2(vp * 2.1 + 1.7) * 0.30 + vnoise2(vp * 4.3 + 3.1) * 0.15;
  float n2 = vnoise2(vec2(vUv.x * 18.0 - uTime * 1.2, y * 10.0 + uTime * 7.5));
  float wisp = smoothstep(0.22, 0.82, n1 * 0.7 + n2 * 0.3);
  float edge = abs(dot(normalize(vNormalV), normalize(vViewDir)));
  float fres = smoothstep(0.0, 0.45, edge) * (0.45 + 0.55 * (1.0 - edge));
  float shock = exp(-pow((y - 0.84) / 0.08, 2.0)) * 0.72;
  float alpha = (body * trail * (0.38 + 0.62 * wisp) + shock * lead * 1.05) * fres * uIntensity * 0.82;
  if (alpha < 0.004) discard;
  vec3 col = mix(vec3(0.70, 0.80, 0.92), vec3(0.97, 0.99, 1.0), clamp(shock * 1.1 + wisp * 0.45, 0.0, 1.0));
  gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.78));
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createVaporConeMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uIntensity: { value: 0.0 },
      uTime: { value: 0.0 }
    },
    vertexShader: VAPOR_VERT,
    fragmentShader: VAPOR_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    toneMapped: true
  });
}

/* ------------------------------------------------------------------ */
/* 8. Lightweight Selective HDR Bloom (extract, 9-tap blur, composite) */
/* ------------------------------------------------------------------ */

const FULLSCREEN_VERT = `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

const BLOOM_EXTRACT_FRAG = `
precision highp float;
uniform sampler2D uScene;
uniform float uThreshold;
uniform float uKnee;
varying vec2 vUv;
void main() {
  vec3 c = texture2D(uScene, vUv).rgb;
  float br = max(max(c.r, c.g), c.b);
  float soft = br - uThreshold + uKnee;
  soft = clamp(soft, 0.0, 2.0 * uKnee);
  soft = soft * soft / (4.0 * uKnee + 1e-5);
  float contrib = max(soft, br - uThreshold) / max(br, 1e-5);
  gl_FragColor = vec4(c * max(contrib, 0.0), 1.0);
}
`;

const BLOOM_BLUR_FRAG = `
precision highp float;
uniform sampler2D uTex;
uniform vec2 uDir;
varying vec2 vUv;
void main() {
  vec3 sum = texture2D(uTex, vUv).rgb * 0.227027;
  sum += texture2D(uTex, vUv + uDir * 1.384615).rgb * 0.316216;
  sum += texture2D(uTex, vUv - uDir * 1.384615).rgb * 0.316216;
  sum += texture2D(uTex, vUv + uDir * 3.230769).rgb * 0.070270;
  sum += texture2D(uTex, vUv - uDir * 3.230769).rgb * 0.070270;
  gl_FragColor = vec4(sum, 1.0);
}
`;

const BLOOM_COMPOSITE_FRAG = `
precision highp float;
uniform sampler2D uScene;
uniform sampler2D uBloom;
uniform float uStrength;
uniform float uShimmer;
uniform float uTime;
varying vec2 vUv;
void main() {
  vec2 uv = vUv;
  // Subtle flame-trench heat shimmer near liftoff in lower portion of frame
  if (uShimmer > 0.005) {
    float lowMask = smoothstep(0.62, 0.12, uv.y) * smoothstep(0.0, 0.10, uv.y);
    float w1 = sin(uv.y * 92.0 - uTime * 21.0 + uv.x * 26.0);
    float w2 = sin(uv.y * 160.0 - uTime * 32.0 - uv.x * 38.0);
    vec2 disp = vec2(w1 * 0.6 + w2 * 0.4, w1 * 0.28) * 0.0012 * uShimmer * lowMask;
    uv = clamp(uv + disp, vec2(0.001), vec2(0.999));
  }
  vec3 base = texture2D(uScene, uv).rgb;
  vec3 bloom = texture2D(uBloom, uv).rgb;
  // Subtle horizontal optical glare on intense engine/solar highlights
  vec3 glare = (texture2D(uBloom, clamp(uv + vec2(0.011, 0.0), 0.0, 1.0)).rgb +
                texture2D(uBloom, clamp(uv - vec2(0.011, 0.0), 0.0, 1.0)).rgb) * 0.10;
  gl_FragColor = vec4(base + (bloom + glare) * uStrength, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createBloomMaterials() {
  const extract = new THREE.ShaderMaterial({
    uniforms: {
      uScene: { value: null },
      uThreshold: { value: 0.88 },
      uKnee: { value: 0.26 }
    },
    vertexShader: FULLSCREEN_VERT,
    fragmentShader: BLOOM_EXTRACT_FRAG,
    depthTest: false,
    depthWrite: false,
    toneMapped: false
  });
  const blur = new THREE.ShaderMaterial({
    uniforms: {
      uTex: { value: null },
      uDir: { value: new THREE.Vector2(1 / 512, 0) }
    },
    vertexShader: FULLSCREEN_VERT,
    fragmentShader: BLOOM_BLUR_FRAG,
    depthTest: false,
    depthWrite: false,
    toneMapped: false
  });
  const composite = new THREE.ShaderMaterial({
    uniforms: {
      uScene: { value: null },
      uBloom: { value: null },
      uStrength: { value: 0.45 },
      uShimmer: { value: 0.0 },
      uTime: { value: 0.0 }
    },
    vertexShader: FULLSCREEN_VERT,
    fragmentShader: BLOOM_COMPOSITE_FRAG,
    depthTest: false,
    depthWrite: false,
    toneMapped: true
  });
  return { extract, blur, composite };
}


/* ------------------------------------------------------------------ */
/* 9. Reentry plasma sheath (bow-shock / windward TPS aero heating)    */
/* ------------------------------------------------------------------ */

const REENTRY_VERT = `
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
void main() {
  vUv = uv;
  vNormalV = normalize(normalMatrix * normal);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

const REENTRY_FRAG = `
precision highp float;
uniform float uIntensity;
uniform float uTime;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
${GLSL_HASH}
float fbmR(vec2 p) {
  float a = 0.5;
  float s = 0.0;
  for (int i = 0; i < 4; i++) {
    s += a * vnoise2(p);
    p = p * 2.1 + vec2(9.7, 5.3);
    a *= 0.5;
  }
  return s;
}
void main() {
  if (uIntensity <= 0.005) discard;
  float y = clamp(vUv.y, 0.0, 1.0);
  float ndv = abs(dot(normalize(vNormalV), normalize(vViewDir)));
  // Rim-wrapped bow shock glow so plasma hugs the windward silhouette
  float rim = pow(clamp(1.0 - ndv, 0.0, 1.0), 1.45);
  float coreWrap = 0.35 + 0.65 * rim;

  // High-speed ionized plasma streaks flowing aft
  vec2 flow = vec2(vUv.x * 10.0, y * 6.0 - uTime * 9.5);
  float n1 = fbmR(flow);
  float n2 = fbmR(flow * 2.2 + vec2(n1 * 1.4, -uTime * 5.2));
  float streaks = smoothstep(0.22, 0.88, mix(n1, n2, 0.6));

  // Stagnation zone concentrated near leading windward face (y near 0..0.35)
  float stag = exp(-pow((y - 0.16) / 0.24, 2.0));
  float wakeFade = smoothstep(1.0, 0.18, y) * smoothstep(0.0, 0.08, y);

  vec3 whiteHot = vec3(1.0, 0.94, 0.78);
  vec3 orangePlasma = vec3(1.0, 0.40, 0.07);
  vec3 magentaIon = vec3(0.88, 0.22, 0.68);

  vec3 col = mix(magentaIon, orangePlasma, smoothstep(0.15, 0.75, stag + streaks * 0.45));
  col = mix(col, whiteHot, smoothstep(0.55, 1.0, stag * (0.65 + 0.55 * uIntensity)));

  float alpha = (stag * 0.75 + wakeFade * streaks * 0.65) * coreWrap * uIntensity;
  alpha = clamp(alpha, 0.0, 0.92);

  // HDR emissive boost so selective bloom lights up the bow shock
  vec3 outc = col * (1.25 + 1.65 * stag * uIntensity);
  gl_FragColor = vec4(outc, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createReentryPlasmaMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uIntensity: { value: 0.0 },
      uTime: { value: 0.0 },
    },
    vertexShader: REENTRY_VERT,
    fragmentShader: REENTRY_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    toneMapped: true,
  });
}

/* ------------------------------------------------------------------ */
/* 10. Cold-gas nitrogen RCS thruster puffs                            */
/* ------------------------------------------------------------------ */

const RCS_VERT = `
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
void main() {
  vUv = uv;
  vNormalV = normalize(normalMatrix * normal);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

const RCS_FRAG = `
precision mediump float;
uniform float uIntensity;
uniform float uTime;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
${GLSL_HASH}
void main() {
  if (uIntensity <= 0.005) discard;
  // vUv.y: 1.0 at thruster nozzle exit, 0.0 at expanded vapor tip
  float y = clamp(vUv.y, 0.0, 1.0);
  float ndv = abs(dot(normalize(vNormalV), normalize(vViewDir)));
  // Very soft Fresnel falloff so the plume reads as translucent vapor from every angle
  float fres = smoothstep(0.08, 0.78, ndv);
  fres = fres * fres;
  // Smooth axial dissipation: crisp tiny core near nozzle, diffusing into thin mist downstream
  float axial = pow(y, 1.35) * smoothstep(1.0, 0.90, y);
  float nozzlePop = exp(-pow((1.0 - y) / 0.14, 2.0)) * 0.42;
  // Multi-octave fast cold-gas turbulence flowing outward from nozzle
  vec2 flow = vec2(vUv.x * 7.0, (1.0 - y) * 4.5 - uTime * 7.5);
  float n1 = vnoise2(flow);
  float n2 = vnoise2(flow * 2.3 + vec2(3.1, -uTime * 5.0));
  float wisp = smoothstep(0.18, 0.88, n1 * 0.6 + n2 * 0.4);
  float alpha = (axial * (0.28 + 0.72 * wisp) + nozzlePop * fres) * fres * uIntensity * 0.44;
  alpha = clamp(alpha, 0.0, 0.36);
  if (alpha < 0.004) discard;
  vec3 col = mix(vec3(0.70, 0.84, 0.98), vec3(0.95, 0.98, 1.0), clamp(y * 0.65 + nozzlePop, 0.0, 1.0));
  gl_FragColor = vec4(col, alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createRcsPuffMaterial() {
  return new THREE.ShaderMaterial({
    uniforms: {
      uIntensity: { value: 0.0 },
      uTime: { value: 0.0 },
    },
    vertexShader: RCS_VERT,
    fragmentShader: RCS_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    toneMapped: true,
  });
}

/* ------------------------------------------------------------------ */
/* 11. Starship hot-staging interstage glow and vent jets              */
/* ------------------------------------------------------------------ */

const HOT_VERT = `
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
void main() {
  vUv = uv;
  vNormalV = normalize(normalMatrix * normal);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

const HOT_FRAG = `
precision mediump float;
uniform float uIntensity;
uniform float uTime;
uniform float uVent;
varying vec2 vUv;
varying vec3 vNormalV;
varying vec3 vViewDir;
${GLSL_HASH}
void main() {
  if (uIntensity <= 0.01) discard;
  float y = clamp(vUv.y, 0.0, 1.0);
  float x = vUv.x;
  float ndv = abs(dot(normalize(vNormalV), normalize(vViewDir)));
  float fres = 0.35 + 0.65 * (1.0 - ndv);
  float flick = 0.84 + 0.16 * sin(uTime * 47.0 + x * 28.0 + y * 11.0);
  float n = vnoise2(vec2(x * 10.0, y * 4.0 - uTime * 6.5));
  float band = smoothstep(0.08, 0.28, y) * (1.0 - smoothstep(0.72, 0.96, y));
  float vent = mix(1.0, 0.35 + 0.65 * pow(abs(fract(x * 16.0) - 0.5) * 2.0, 1.4), clamp(uVent, 0.0, 1.0));
  float axial = mix(band, pow(1.0 - y, 1.15) * smoothstep(0.0, 0.18, y), clamp(uVent, 0.0, 1.0));
  float alpha = uIntensity * fres * flick * axial * vent * (0.55 + 0.45 * n);
  alpha = clamp(alpha, 0.0, mix(0.55, 0.42, uVent));
  if (alpha < 0.004) discard;
  vec3 col = mix(vec3(1.0, 0.42, 0.10), vec3(1.0, 0.86, 0.52), clamp(uIntensity * 0.65 + n * 0.25, 0.0, 1.0));
  gl_FragColor = vec4(col * (1.15 + 0.55 * uIntensity), alpha);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createHotStageMaterial(isVent) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uIntensity: { value: 0.0 },
      uTime: { value: 0.0 },
      uVent: { value: isVent ? 1.0 : 0.0 }
    },
    vertexShader: HOT_VERT,
    fragmentShader: HOT_FRAG,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
    toneMapped: true
  });
}

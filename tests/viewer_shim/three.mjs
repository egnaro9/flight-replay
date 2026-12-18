// Stand-in for three.js (round 26, critic 3 M1): every class and value is a forgiving proxy, so the
// DOM side of viewer/globe.js (the event labels) can run under node. Nothing here draws.
const fn = function () {};
const handler = {
  get(t, k) {
    if (k === Symbol.toPrimitive) return () => 0;
    if (k === 'then') return undefined;
    if (k === Symbol.iterator) return function* () {};
    if (k in t) return t[k];
    if (k === 'domElement') { t[k] = globalThis.document.createElement('canvas'); return t[k]; }
    t[k] = any();
    return t[k];
  },
  set(t, k, v) { t[k] = v; return true; },
  apply() { return any(); },
  construct() { return any(); },
};
export function any() { return new Proxy(function () {}, handler); }
const names = ['Vector3', 'Vector2', 'BufferAttribute', 'BufferGeometry', 'LineBasicMaterial', 'Sprite', 'Mesh',
  'LineSegments', 'SpriteMaterial', 'ShaderMaterial', 'SphereGeometry', 'CanvasTexture', 'WebGLRenderer', 'Scene',
  'RingGeometry', 'PointsMaterial', 'Points', 'PerspectiveCamera', 'MeshBasicMaterial', 'Line', 'Group', 'Color',
  'Quaternion', 'Matrix4', 'Float32BufferAttribute', 'MathUtils', 'Clock', 'Raycaster', 'Object3D'];
const T = {};
for (const n of names) T[n] = any();
export const { Vector3, Vector2, BufferAttribute, BufferGeometry, LineBasicMaterial, Sprite, Mesh, LineSegments,
  SpriteMaterial, ShaderMaterial, SphereGeometry, CanvasTexture, WebGLRenderer, Scene, RingGeometry, PointsMaterial,
  Points, PerspectiveCamera, MeshBasicMaterial, Line, Group, Color, Quaternion, Matrix4, Float32BufferAttribute,
  MathUtils, Clock, Raycaster, Object3D } = T;
export const AdditiveBlending = 2, SRGBColorSpace = 'srgb', DoubleSide = 2, BackSide = 1, FrontSide = 0;
export const OrbitControls = any();

// Stand-in for three.js (round 26, critic 3 M1): every class and value is a forgiving proxy, so the
// DOM side of viewer/globe.js (the event labels) can run under node. Nothing here draws.
const fn = function () {};
const handler = {
  get(t, k) {
    if (k === Symbol.toPrimitive) return () => 0;
    if (k === 'then') return undefined;
    if (k === Symbol.iterator) return function* () {};
    if (k === 'length') return () => 1;
    if (k in t) return t[k];
    if (k === 'domElement') { t[k] = globalThis.document.createElement('canvas'); return t[k]; }
    t[k] = any();
    return t[k];
  },
  set(t, k, v) { if (typeof t === 'function' && k === 'name') { Object.defineProperty(t, k, { value: v, configurable: true, writable: true }); return true; } t[k] = v; return true; },
  apply() { return any(); },
  construct() { return any(); },
};
export function any() { return new Proxy(function () {}, handler); }
const names = ['Vector3', 'Vector2', 'BufferAttribute', 'BufferGeometry', 'LineBasicMaterial', 'Sprite', 'Mesh',
  'LineSegments', 'SpriteMaterial', 'ShaderMaterial', 'SphereGeometry', 'CanvasTexture', 'WebGLRenderer', 'Scene',
  'RingGeometry', 'PointsMaterial', 'Points', 'PerspectiveCamera', 'MeshBasicMaterial', 'Line', 'Group', 'Color',
  'Quaternion', 'Matrix4', 'Float32BufferAttribute', 'MathUtils', 'Clock', 'Raycaster', 'Object3D', 'PlaneGeometry', 'CylinderGeometry', 'BoxGeometry', 'ConeGeometry', 'TorusGeometry', 'LatheGeometry', 'CapsuleGeometry', 'CircleGeometry', 'IcosahedronGeometry', 'MeshStandardMaterial', 'MeshPhysicalMaterial', 'MeshPhongMaterial', 'MeshLambertMaterial', 'DirectionalLight', 'AmbientLight', 'HemisphereLight', 'PointLight', 'SpotLight', 'TextureLoader', 'DataTexture', 'Euler', 'FogExp2', 'CatmullRomCurve3', 'TubeGeometry', 'ExtrudeGeometry', 'Shape', 'EdgesGeometry', 'InstancedMesh', 'InstancedBufferGeometry', 'InstancedBufferAttribute', 'LOD', 'Box3', 'Sphere', 'Plane', 'Ray', 'Line3', 'Spherical', 'Vector4', 'Matrix3', 'PMREMGenerator', 'WebGLRenderTarget', 'CubeTextureLoader'];
const T = {};
for (const n of names) T[n] = any();
export const { Vector3, Vector2, BufferAttribute, BufferGeometry, LineBasicMaterial, Sprite, Mesh, LineSegments,
  SpriteMaterial, ShaderMaterial, SphereGeometry, CanvasTexture, WebGLRenderer, Scene, RingGeometry, PointsMaterial,
  Points, PerspectiveCamera, MeshBasicMaterial, Line, Group, Color, Quaternion, Matrix4, Float32BufferAttribute,
  MathUtils, Clock, Raycaster, Object3D } = T;
export const AdditiveBlending = 2, SRGBColorSpace = 'srgb', DoubleSide = 2, BackSide = 1, FrontSide = 0;
export const OrbitControls = any();

export const { PlaneGeometry, CylinderGeometry, BoxGeometry, ConeGeometry, TorusGeometry, LatheGeometry, CapsuleGeometry, CircleGeometry, IcosahedronGeometry, MeshStandardMaterial, MeshPhysicalMaterial, MeshPhongMaterial, MeshLambertMaterial, DirectionalLight, AmbientLight, HemisphereLight, PointLight, SpotLight, TextureLoader, DataTexture, Euler, FogExp2, CatmullRomCurve3, TubeGeometry, ExtrudeGeometry, Shape, EdgesGeometry, InstancedMesh, InstancedBufferGeometry, InstancedBufferAttribute, LOD, Box3, Sphere, Plane, Ray, Line3, Spherical, Vector4, Matrix3, PMREMGenerator, WebGLRenderTarget, CubeTextureLoader } = T;
export const NormalBlending = 1, DynamicDrawUsage = 35048, NoToneMapping = 0, ACESFilmicToneMapping = 4, RepeatWrapping = 1000, ClampToEdgeWrapping = 1001, LinearFilter = 1006, NearestFilter = 1003, RGBAFormat = 1023, UnsignedByteType = 1009, FloatType = 1015, LinearSRGBColorSpace = 'srgb-linear', EquirectangularReflectionMapping = 303;

// Auto-exported missing THREE symbols used by viewer/*.js
export const HalfFloatType = any();
export const LineDashedMaterial = any();
export const LinearMipmapLinearFilter = any();
export const OrthographicCamera = any();
export const PCFShadowMap = any();

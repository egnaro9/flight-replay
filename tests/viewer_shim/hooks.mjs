// node module hooks: "three" and "three/addons/..." resolve to the stand-in in three.mjs.
const STUB = new URL('./three.mjs', import.meta.url).href;
export async function resolve(spec, ctx, next) {
  if (spec === 'three' || spec.startsWith('three/')) return { url: STUB, shortCircuit: true };
  return next(spec, ctx);
}

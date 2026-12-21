
p='/workspace/flight-replay-pages-deploy/sim_vehicles.js'; s=open(p).read()
old="""  const cylH = H * 0.62;
  const noseH = H * 0.38;
"""
assert s.count(old)==1
s=s.replace(old,"""  const darkMetalU = new THREE.MeshStandardMaterial({ color: 0x262c36, metalness: 0.72, roughness: 0.42 });
"""+old)
open(p,'w').write(s)

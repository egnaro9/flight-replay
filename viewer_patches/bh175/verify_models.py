import sys,json,hashlib,os
from pathlib import Path
from playwright.sync_api import sync_playwright

oldbase,newbase=sys.argv[1:3]
JS=r"""async () => {
 const html=await (await fetch('/')).text();
 const doc=new DOMParser().parseFromString(html,'text/html');
 const maps=JSON.parse(doc.querySelector('script[type=importmap]').textContent);
 const T=await import(new URL(maps.imports.three,location.href).href);
 const app=doc.querySelector('script[type=module][src*="app.js"]');
 const appText=await (await fetch(app.src)).text();
 let m=appText.match(/from\s+['"]([^'"]*sim_vehicles\.js[^'"]*)['"]/);
 let url;
 if(m)url=new URL(m[1],app.src).href;
 else {
   const gm=appText.match(/['"]([^'"]*globe\.js[^'"]*)['"]/);
   const gu=new URL(gm[1],app.src).href;
   const gt=await (await fetch(gu)).text();
   m=gt.match(/['"]([^'"]*sim_vehicles\.js[^'"]*)['"]/);
   url=new URL(m[1],gu).href;
 }
 const V=await import(url);
 const idx=await (await fetch('/data/index.json')).json();
 function hash(arr){
   let h=2166136261;
   const a=arr||[];
   for(let i=0;i<a.length;i++){h^=Math.round(a[i]*1e10)|0;h=Math.imul(h,16777619);}
   return (h>>>0).toString(16);
 }
 const cache=new Map();
 function gh(g){
  if(!g)return null;
  if(cache.has(g.uuid))return cache.get(g.uuid);
  const p=g.attributes.position;
  const v=[g.type,p?p.count:0,p?hash(p.array):'',g.index?hash(g.index.array):''].join(':');
  cache.set(g.uuid,v);return v;
 }
 const material=m=>Array.isArray(m)?m.map(material):m?[m.type,m.color?m.color.getHexString():null,m.side,m.opacity,m.transparent,m.metalness,m.roughness]:null;
 function desc(o){
   return {type:o.type,geometry:o.geometry?gh(o.geometry):null,material:o.material?material(o.material):null,
    p:o.position.toArray(),q:o.quaternion.toArray(),s:o.scale.toArray(),visible:o.visible,
    children:o.children.map(desc)};
 }
 const seen=new Map();
 const out=[];
 for(const f of idx){
   // Build every affected flight plus at least two representatives of every other family.
   const n=seen.get(f.family)||0;seen.set(f.family,n+1);
   if(!['shuttle','gemini','saturn1','saturnib','saturnv'].includes(f.family)&&n>=2)continue;
   const rig=new V.SimVehicleRig(f.family,f.name);
   rig.root.updateMatrixWorld(true);
   const stages={};
   let str='';
   for(const key of ['first','upper']){
     const g=rig[key].group;
     const inv=g.matrixWorld.clone().invert();
     let minY=Infinity,maxY=-Infinity,bad=0;
     g.traverse(o=>{
       if(!o.isMesh||!o.geometry||!o.geometry.attributes.position)return;
       const mats=Array.isArray(o.material)?o.material:[o.material];
       if(mats.some(m=>m&&m.transparent))return;
       const p=o.geometry.attributes.position;
       const mat=new T.Matrix4().multiplyMatrices(inv,o.matrixWorld);
       for(let i=0;i<p.count;i++){
         const v=new T.Vector3().fromBufferAttribute(p,i).applyMatrix4(mat);
         if(!Number.isFinite(v.x+v.y+v.z)){bad++;continue;}
         minY=Math.min(minY,v.y);maxY=Math.max(maxY,v.y);
       }
     });
     stages[key]={minY,maxY,height:rig[key].height,bad};
     str+=JSON.stringify(desc(g));
   }
   str+=JSON.stringify(desc(rig.padMesh));
   let h=2166136261;
   for(let i=0;i<str.length;i++){h^=str.charCodeAt(i);h=Math.imul(h,16777619);}
   const named=[];
   rig.upper.group.traverse(o=>{
    if(/^(shuttleWing|shuttleWingTiles|gemini|apolloLes)/.test(o.name)){
      const orb=o.parent;
      const b=o.isMesh?(o.geometry.computeBoundingBox(),o.geometry.boundingBox):null;
      named.push({name:o.name,position:o.position.toArray(),scale:o.scale.toArray(),
        params:o.geometry&&o.geometry.type==='CylinderGeometry'?{top:o.geometry.parameters.radiusTop,bottom:o.geometry.parameters.radiusBottom,height:o.geometry.parameters.height}:null,
        children:o.children.length,
        z:b&&o.name.startsWith('shuttleWing')?[b.min.z*o.scale.z+o.position.z,b.max.z*o.scale.z+o.position.z]:null});
    }
   });
   out.push({id:f.name,family:f.family,dim:rig.dim,stages,hash:(h>>>0).toString(16),named});
 }
 return out;
}"""

with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 results={}
 for label,base in [('before',oldbase),('after',newbase)]:
  pg=b.new_page()
  pg.set_default_timeout(180000)
  # A lightweight same-origin document avoids rendering the full viewer.
  import re, urllib.request
  html=urllib.request.urlopen(base+'/').read().decode()
  start=html.index('<script',html.rindex('<script',0,html.index('importmap')))
  end=html.index('</script>',start)+len('</script>')
  mp=html[start:end]
  pg.route(base+'/__verify.html',lambda route:route.fulfill(status=200,content_type='text/html',body='<html><head>'+mp+'</head><body>verify</body></html>'))
  pg.goto(base+'/__verify.html')
  results[label]=pg.evaluate(JS)
  pg.close()
  print(label,len(results[label]),flush=True)
 b.close()

Path('/workspace/bh175-work/model_verification.json').write_text(json.dumps(results,indent=1))
old={x['id']:x for x in results['before']}
fail=[]
counts={}
for x in results['after']:
 a=old[x['id']];f=x['family']
 counts[f]=counts.get(f,0)+1
 pgf=[]
 if any(x['stages'][k]['bad'] for k in ['first','upper']):pgf.append('nonfinite geometry')
 if f not in ['shuttle','gemini','saturn1','saturnib','saturnv']:
   if a['hash']!=x['hash']:pgf.append('unrelated vehicle changed')
 if f=='shuttle':
   ws=[n for n in x['named'] if n['name'] in ['shuttleWing','shuttleWingTiles']]
   if len(ws)!=4:pgf.append('wing count')
   for i in range(0,len(ws),2):
    w,u=ws[i:i+2]
    aw,au=a['named'][i:i+2]
    U=.002/70
    if abs(w['z'][1]-u['z'][0])>U*1e-3:pgf.append('wing slabs overlap or gap')
    if abs(w['z'][0]-aw['z'][0])>U*1e-3 or abs(u['z'][1]-au['z'][1])>U*1e-3:pgf.append('outer wing extent changed')
 if f=='gemini':
   U=.00255/110.6
   total=x['stages']['first']['height']+x['stages']['upper']['maxY']
   prev=a['stages']['first']['height']+a['stages']['upper']['maxY']
   if abs(total-prev)>U*.001:pgf.append(f'height {prev/U} -> {total/U}')
   names=[n['name'] for n in x['named']]
   for n in ['geminiAdapter','geminiCapsule','geminiRendezvousRecovery','geminiNose']:
    if n not in names:pgf.append('missing '+n)
 if f in ['saturn1','saturnib','saturnv']:
   names=[n['name'] for n in x['named']]
   expected=x['id'] not in ['sa8','sa9','sa10','as203']
   if ('apolloLesTruss' in names)!=expected:pgf.append('LES presence')
   if expected:
    tr=next(n for n in x['named'] if n['name']=='apolloLesTruss')
    if tr['children']!=40:pgf.append('truss member count '+str(tr['children']))
 print(x['id'],f,'FAIL '+ '; '.join(pgf) if pgf else 'PASS')
 if pgf:fail.append((x['id'],pgf))
print('COUNTS',counts)
print('SUMMARY',len(results['after'])-len(fail),'passed',len(fail),'failed')
sys.exit(1 if fail else 0)

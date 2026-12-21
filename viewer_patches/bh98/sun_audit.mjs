
import fs from 'fs';
const dir='/workspace/flight-replay-pages-deploy/';
const { computeSkyForFlight } = await import(dir+'sim_sky_ephemeris.js');
const idx=JSON.parse(fs.readFileSync(dir+'data/index.json','utf8'));
const rows=[];
for(const x of idx){
  const d=JSON.parse(fs.readFileSync(dir+'data/'+x.file,'utf8'));
  const sky=computeSkyForFlight(d,0);
  rows.push({name:x.name,title:x.title,utc:sky.utcIso,verified:sky.verified,elev:sky.sun.elevationDeg,az:sky.sun.azimuthDeg,phase:sky.sun.phase,lat:sky.site.lat,lon:sky.site.lon,dir:sky.sun.dir,decl:sky.sun.decDeg,ra:sky.sun.raDeg});
}
fs.writeFileSync('/workspace/flight-replay-w/sun_rows.json',JSON.stringify(rows));
const c={}; rows.forEach(r=>{const k=r.phase+'/'+r.verified; c[k]=(c[k]||0)+1;}); console.log(c);
console.log(rows.filter(r=>r.phase!=='day').map(r=>r.name+' '+r.utc+' elev='+r.elev.toFixed(1)+' '+r.phase).slice(0,14).join('\n'));
const fb=computeSkyForFlight({meta:{title:'Test (Nov 13 2026)',site:{lat:25.996,lon:-97.155}}},0); console.log('fallback',fb.utcIso,fb.verified,fb.sun.elevationDeg.toFixed(1));

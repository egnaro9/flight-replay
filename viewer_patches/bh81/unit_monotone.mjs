
import { padLiftFor, PAD_R, LIFTOFF_CLAMP_R } from '/workspace/flight-replay-pages-deploy/pad_lift.js';
import fs from 'fs';
const R_KM=6371;
const src=fs.readFileSync('/workspace/flight-replay-pages-deploy/sim_vehicles.js','utf8');
const gl=fs.readFileSync('/workspace/flight-replay-pages-deploy/globe.js','utf8');
const fams={}; for (const m of src.matchAll(/^\s*(\w+):\s*\{ totalH: ([0-9.]+)/gm)) fams[m[1]]={visualH:+m[2]};
const sm=gl.match(/REAL_STACK_H_KM = \{([^}]*)\}/)[1]; for (const m of sm.matchAll(/(\w+): ([0-9.]+)/g)) if(fams[m[1]]) fams[m[1]].stackKm=+m[2];
const smooth=(a,b,x)=>{const t=Math.min(1,Math.max(0,(x-a)/(b-a)));return t*t*(3-2*t);};
function simRigAltKm(a,ex){ const K=16,B=56,w=B-K; if(a<=K) return ex*a; const u=Math.min(1,(a-K)/w); const g=u-u*u*u+0.5*u*u*u*u; return ex*K+(a-K)+(ex-1)*w*g; }
const vehRof=(a,ex)=>Math.max(LIFTOFF_CLAMP_R, 1+simRigAltKm(a*1,ex)/R_KM);
function oldLift(vehR,vh,sk,ex){ const climbKm=Math.max(0,vehR-LIFTOFF_CLAMP_R)*R_KM/ex; const heights=climbKm/sk; const keep=1-smooth(3.2,4.6,climbKm); return Math.max(0,heights*vh-(vehR-PAD_R))*keep; }
let globalMin=Infinity, bad=0, oldBad=0, rows=[];
for (const [fam,{visualH,stackKm}] of Object.entries(fams)) for (const ex of [1,3,6,12,30]) {
  let prev=-Infinity, prevO=-Infinity, minStep=Infinity, minStepAt=0, oldMinStep=Infinity, peakLift=0, n=0;
  for (let a=0; a<=200.0001; a+=0.05) {
    const vr=vehRof(a,ex); const R=vr+padLiftFor(vr,visualH,stackKm,ex); const Ro=vr+oldLift(vr,visualH,stackKm,ex);
    if (prev>-Infinity){ const d=R-prev; if(d<minStep){minStep=d;minStepAt=a;} if(d< -1e-15) bad++; const dO=Ro-prevO; if(dO<oldMinStep) oldMinStep=dO; if(dO<-1e-15) oldBad++; }
    peakLift=Math.max(peakLift, padLiftFor(vr,visualH,stackKm,ex)); prev=R; prevO=Ro; n++;
  }
  globalMin=Math.min(globalMin,minStep);
  rows.push([fam,ex,n,minStep.toExponential(2),minStepAt.toFixed(2),(peakLift/visualH).toFixed(2),(oldMinStep*R_KM).toFixed(1)]);
}
// fine grid to 200 km too
let bad2=0; for (const [fam,{visualH,stackKm}] of Object.entries(fams)) for (const ex of [1,6,30]) { let prev=-Infinity; for(let a=0;a<=200;a+=0.005){ const vr=vehRof(a,ex); const R=vr+padLiftFor(vr,visualH,stackKm,ex); if(R<prev-1e-15) bad2++; prev=R; } }
console.log('family exag samples minStep(rad units) at_a(km) peakLift(stacks) oldMinStep(km visual)');
for(const r of rows) console.log(r.join('  '));
console.log('families', Object.keys(fams).join(','));
console.log('NEW backward steps (0.05km grid):',bad,' fine grid 0.005km to 200km:',bad2,' OLD backward steps:',oldBad,' global min step',globalMin.toExponential(3));

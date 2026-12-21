import numpy as np, json
from PIL import Image
from scipy import ndimage
import sys
sys.path.insert(0,'.')
import bake_pads_bh93 as B
def lum(a): 
    a=np.asarray(a,float); return a[...,:3].mean(-1)
def corr(a,b):
    a=ndimage.zoom(a,256/a.shape[0],order=1); b=ndimage.zoom(b,256/b.shape[0],order=1)
    a=(a-a.mean())/a.std(); b=(b-b.mean())/b.std(); return float((a*b).mean())
def test(name,patch,b):
    E=lum(B.earth_sampler(b,512)); P=ndimage.gaussian_filter(lum(Image.open(patch).convert('RGB').resize((512,512))),6); E=ndimage.gaussian_filter(E,2)
    res={'as_is':corr(P,E),'flipV(N-S)':corr(P[::-1],E),'flipH(E-W)':corr(P[:,::-1],E),'rot180':corr(P[::-1,::-1],E),'transpose':corr(P.T,E)}
    print(name,{k:round(v,3) for k,v in res.items()})
for s in ['starbase','canaveral','vandenberg']:
    for k in ['regional','sat']:
        m=json.load(open('/workspace/flight-replay-pages-deploy/assets/pads/%s_%s_meta.json'%(s,k)))
        test(s+' '+k,'/workspace/flight-replay-pages-deploy/assets/pads/%s_%s_2048.webp'%(s,k),m['bbox'])
for k in ['regional','sat']:
    m=json.load(open('out/mahia_%s_meta.json'%k)); test('mahia '+k,'out/mahia_%s_2048.webp'%k,m['bbox'])

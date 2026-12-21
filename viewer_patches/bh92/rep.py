
import numpy as np, json, math
def nz(v): return v/np.linalg.norm(v)
def resolve(spec,dt):
    ks=sorted(spec['k'],key=lambda x:x['dt']) if 'k' in spec else None
    base={k:v for k,v in spec.items() if k!='k'}
    if not ks: return base
    if dt<=ks[0]['dt']: base.update(ks[0]); return base
    if dt>=ks[-1]['dt']: base.update(ks[-1]); return base
    i=0
    while i<len(ks)-2 and ks[i+1]['dt']<=dt: i+=1
    a,b=ks[i],ks[i+1]; u=(dt-a['dt'])/max(1e-6,b['dt']-a['dt']); s=u*u*(3-2*u)
    out=dict(base); out.update(a)
    for k,y in b.items():
        if k=='dt': continue
        x=a.get(k)
        out[k]=x+(y-x)*s if isinstance(x,(int,float)) and isinstance(y,(int,float)) else (y if u>=0.5 else (y if x is None else x))
    return out
def camera(d,sh,asp=16/9):
    A=lambda k:np.array(d[k]); gp,nose,right,up,fwdH=A('gp'),A('nose'),A('right'),A('up'),A('fwdH')
    camH=d['camH']; g=lambda k,df: sh.get(k,df)
    veh=gp+nose*camH*0.52
    Dm=camH*g('dist',2.9); az=math.radians(g('az',30)); el=math.radians(g('el',10))
    C=veh+nose*camH*g('look',0)
    if sh.get('frame')=='vehicle':
        back=A('back'); D=(right*math.cos(az)+back*math.sin(az))*math.cos(el)-nose*math.sin(el)
    else:
        D=(-fwdH*math.cos(az)+right*math.sin(az))*math.cos(el)+up*math.sin(el)
    pos=C+D*Dm
    if np.linalg.norm(pos)<1.00028: pos=nz(pos)*1.00028
    look=C.copy(); upv=up.copy(); fov=g('fov',48)
    sx,sy=g('sx',0),g('sy',0)
    if sx or sy:
        dd=np.linalg.norm(pos-look); hh=dd*math.tan(math.radians(fov)/2); hw=hh*asp
        f=nz(look-pos); r=np.cross(f,upv); 
        if np.dot(r,r)>1e-12:
            r=nz(r); u=nz(np.cross(r,f)); look=look-r*sx*hw-u*sy*hh
    roll=g('roll',0)
    if roll:
        f=nz(look-pos); th=math.radians(roll); k=f
        upv=upv*math.cos(th)+np.cross(k,upv)*math.sin(th)+k*np.dot(k,upv)*(1-math.cos(th))
    return pos,look,upv,fov
def project(P,cam,asp=16/9,W=1920,H=1080):
    pos,look,upv,fov=cam
    f=nz(look-pos); r=nz(np.cross(f,upv)); u=np.cross(r,f)
    v=np.array(P)-pos; xc,yc,zc=v@r,v@u,v@f
    t=math.tan(math.radians(fov)/2)
    x=xc/(zc*t*asp); y=yc/(zc*t)
    return ((x+1)/2*W,(1-y)/2*H)
def pts(d):
    A=lambda k:np.array(d[k]); gp,nose=A('gp'),A('nose')
    return gp+nose*d['camH'], gp+nose*d['firstH'], gp


"""The three desert scorpions, built by code (the shapes approved as sketches): geometry in units
of 34 pixels, with the bone of every vertex and the colour ramp of every material."""

import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import glb
import rig

def add(a,b): return (a[0]+b[0],a[1]+b[1],a[2]+b[2])
def sub(a,b): return (a[0]-b[0],a[1]-b[1],a[2]-b[2])
def mul(a,k): return (a[0]*k,a[1]*k,a[2]*k)
def dot(a,b): return sum(x*y for x,y in zip(a,b))
def cross(a,b): return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def unit(a):
    l=math.sqrt(dot(a,a)); return mul(a,1/l) if l>1e-9 else (0.,1.,0.)
def lerp(a,b,t): return add(mul(a,1-t),mul(b,t))
def rgb(r,g,b): return (r/255,g/255,b/255)
def shade(c,k): return tuple(min(1,x*k) for x in c)

def _h(x,y,z):
    n=(x*374761393+y*668265263+z*1274126177)&0xffffffff
    n=((n^(n>>13))*1103515245)&0xffffffff
    return ((n^(n>>16))&1023)/1023
def noise(p,f):
    x,y,z=(v*f for v in p); i,j,k=math.floor(x),math.floor(y),math.floor(z); a,b,c=x-i,y-j,z-k
    r=0
    for di in (0,1):
        for dj in (0,1):
            for dk in (0,1):
                r+=_h(i+di,j+dj,k+dk)*(a if di else 1-a)*(b if dj else 1-b)*(c if dk else 1-c)
    return r
def paint(c,amp=0.35,f=13):
    return lambda p,n,u=0,v=0: shade(c,1+amp*(noise(p,f)-0.5)*2)

class Mesh:
    def __init__(s): s.P=[];s.N=[];s.C=[];s.I=[];s.B=[];s.bone='body'
    def vert(s,p,n,c): s.P.append(p);s.N.append(n);s.C.append(c);s.B.append(s.bone); return len(s.P)-1
    def grid(s,rows):
        for a,b in zip(rows,rows[1:]):
            for k in range(len(a)-1):
                s.I+=[a[k],a[k+1],b[k+1],a[k],b[k+1],b[k]]
    def ball(s,c,r,color,axis=(0,0,1),lat=20,lon=28):
        w=unit(axis); u=unit(cross((0,1,0),w)) if abs(w[1])<0.95 else (1.,0.,0.); v=cross(w,u)
        rows=[]
        for i in range(lat+1):
            t=math.pi*i/lat; row=[]
            for j in range(lon+1):
                f=2*math.pi*j/lon; l=(math.sin(t)*math.cos(f),math.sin(t)*math.sin(f),math.cos(t))
                p=add(c,add(add(mul(u,l[0]*r[0]),mul(v,l[1]*r[1])),mul(w,l[2]*r[2])))
                n=unit(add(add(mul(u,l[0]/r[0]),mul(v,l[1]/r[1])),mul(w,l[2]/r[2])))
                row.append(s.vert(p,n,color(p,n,i/lat,j/lon)))
            rows.append(row)
        s.grid(rows)
    def tube(s,path,radii,color,sides=14,flat=1.0):
        if len(radii)!=len(path):
            radii=[radii[0]+(radii[-1]-radii[0])*i/(len(path)-1) for i in range(len(path))]
        side=None; run=0; rows=[]
        for i,p in enumerate(path):
            run+=math.dist(path[i-1],p) if i else 0
            ax=unit(sub(path[min(i+1,len(path)-1)],path[max(i-1,0)]))
            if side is None: side=unit(cross(ax,(0,1,0) if abs(ax[1])<0.9 else (1,0,0)))
            side=unit(sub(side,mul(ax,dot(side,ax)))); up=cross(ax,side)
            if up[1]<0: pass
            row=[]
            for k in range(sides+1):
                a=2*math.pi*k/sides
                off=add(mul(side,math.cos(a)*radii[i]),mul(up,math.sin(a)*radii[i]))
                off=(off[0],off[1]*flat,off[2])
                n=unit((off[0],off[1]/flat/flat,off[2]))
                q=add(p,off); row.append(s.vert(q,n,color(q,n,run,k/sides)))
            rows.append(row)
        s.grid(rows)
    def cone(s,a,b,r,color): s.tube([a,lerp(a,b,.5),b],[r,r*.6,0.004],color,sides=8)
    def hairs(s,path,radius,color,count,length,seed):
        rnd=random.Random(seed)
        for _ in range(count):
            i=rnd.randrange(len(path)-1); p=lerp(path[i],path[i+1],rnd.random())
            d=unit((rnd.uniform(-1,1),rnd.uniform(-.4,1),rnd.uniform(-1,1)))
            s.cone(add(p,mul(d,radius*.7)),add(p,mul(d,radius+length)),0.018,color)

def spline(pts,steps=10):
    out=[]
    for i in range(len(pts)-1):
        p0,p1,p2,p3=pts[max(i-1,0)],pts[i],pts[i+1],pts[min(i+2,len(pts)-1)]
        for k in range(steps):
            t=k/steps
            out.append(tuple(.5*(2*p1[d]+(p2[d]-p0[d])*t+(2*p0[d]-5*p1[d]+4*p2[d]-p3[d])*t*t+(3*p1[d]-p0[d]-3*p2[d]+p3[d])*t**3) for d in range(3)))
    out.append(pts[-1]); return out

def leg(m,pts,radii,color,bones,joints,joint=1.18):
    """A jointed limb: segment i hangs from bones[i]."""
    for i in range(len(pts)-1):
        m.bone=bones[i]; joints[bones[i]]=pts[i]
        m.tube([pts[i],lerp(pts[i],pts[i+1],.5),pts[i+1]],[radii[i],radii[i]*.9 if i else radii[i]*1.1,radii[i+1]],color,sides=10)
        if i: m.ball(pts[i],(radii[i]*joint,)*3,color,lat=8,lon=10)
    m.cone(pts[-1],add(pts[-1],(0,-0.04,0.02)),radii[-1],color)

def scorpion(kind):
    m=Mesh(); J={"body":(0,.34,0)}
    if kind=="emperador":
        body=paint(rgb(48,44,40),.5); legs=paint(rgb(76,54,40)); claw=paint(rgb(58,46,42),.55,16); tail=paint(rgb(52,44,40),.4); sting=paint(rgb(140,62,40)); W,L=1.28,1.0
    elif kind=="dorado":
        body=paint(rgb(186,148,78),.35); legs=paint(rgb(196,160,90)); claw=paint(rgb(190,138,70),.3); tail=paint(rgb(192,152,80),.3); sting=paint(rgb(66,40,28)); W,L=0.8,1.0
    else:
        body=paint(rgb(112,52,38),.5); legs=paint(rgb(104,64,40)); claw=paint(rgb(150,70,48),.5); tail=paint(rgb(128,58,42),.4); sting=paint(rgb(54,34,30)); W,L=1.1,1.05
    y=0.34
    m.ball((0,y+.02,.28),(.30*W,.17,.32),body)
    for i in range(5):
        z=0.02-0.17*i; w=(.33-.035*max(0,i-1))*W
        m.ball((0,y+.01,z),(w,.16-.008*i,.13),lambda p,n,u=0,v=0,z=z: shade(body(p,n),0.55 if abs(p[2]-z)>.095 else 1.05))
    for s in (-1,1):
        for i,(z,sp) in enumerate(((.28,.34),(.08,.08),(-.14,-.2),(-.34,-.5))):
            side='l' if s>0 else 'r'
            leg(m,[(s*.22*W,y-.04,z),(s*(.66+.04*i),.62,z+sp*.55),(s*(.92+.05*i),.24,z+sp),(s*(1.04+.07*i),.02,z+sp*1.35)],[.062,.055,.042,.025],legs,[f'leg{i+1}{c}_{side}' for c in 'abc'],J)
        # pedipalpos
        side='l' if s>0 else 'r'; AB=[f'arm_{side}',f'fore_{side}']
        if kind=="emperador":
            arm=[(s*.24,y,.46),(s*.86,.52,.66),(s*.80,.36,1.08)]; leg(m,arm,[.12,.115,.11],claw,AB,J); m.bone=f'hand_{side}'; J[m.bone]=arm[-1]
            h=(s*.70,.36,1.32); m.ball(h,(.30,.19,.36),claw,axis=(-s*.35,0,1))
            for k,(dx,dy) in enumerate(((s*.20,0),(-s*.12,0))):
                base=add(h,(dx*.9,dy,.24)); tip=add(h,(-s*.05+dx*.15,-.05,.80))
                m.bone=f'finger_{side}' if k else f'hand_{side}'
                if k: J[m.bone]=base
                m.tube(spline([base,add(h,(dx*1.25,.0,.55)),tip],8),[.11,.015],claw)
        elif kind=="dorado":
            arm=[(s*.18,y,.46),(s*.66,.52,.74),(s*.46,.34,1.18)]; leg(m,arm,[.062,.052,.048],claw,AB,J); m.bone=f'hand_{side}'; J[m.bone]=arm[-1]
            h=(s*.43,.34,1.34); m.ball(h,(.085,.075,.19),claw,axis=(-s*.25,0,1))
            for k,dx in enumerate((s*.07,-s*.05)):
                m.bone=f'finger_{side}' if k else f'hand_{side}'
                if k: J[m.bone]=add(h,(dx*.7,0,.12))
                m.tube(spline([add(h,(dx*.7,0,.12)),add(h,(dx*1.6,0,.34)),add(h,(-s*.03,-.02,.52))],8),[.045,.008],claw)
        else:
            arm=[(s*.24,y,.46),(s*.80,.54,.72),(s*.68,.38,1.18)]; leg(m,arm,[.095,.085,.08],claw,AB,J); m.bone=f'hand_{side}'; J[m.bone]=arm[-1]
            h=(s*.62,.38,1.38); m.ball(h,(.19,.13,.27),claw,axis=(-s*.25,0,1))
            for k,dx in enumerate((s*.14,-s*.09)):
                m.bone=f'finger_{side}' if k else f'hand_{side}'
                if k: J[m.bone]=add(h,(dx*.8,0,.18))
                m.tube(spline([add(h,(dx*.8,0,.18)),add(h,(dx*1.5,0,.44)),add(h,(-s*.04,-.04,.66))],8),[.075,.01],claw)
            m.bone=f'hand_{side}'
            for k in range(3): m.cone(add(h,(s*.17,.04,-.08+.12*k)),add(h,(s*.34,.14,-.02+.12*k)),.045,sting)
    m.bone='body'
    for s in (-1,1): m.ball((s*.07,y-.04,.60),(.05,.05,.08),paint(rgb(170,130,40) if kind!="dorado" else rgb(90,50,30)))
    for s in (-1,1): m.ball((s*.09,y+.17,.36),(.035,.035,.035),paint(rgb(20,16,14),.1))
    def tailrun(points,radius,big,side=''):
        path=spline(points,20); n=len(path); total=sum(math.dist(a,b) for a,b in zip(path,path[1:]))
        seg=6; 
        for k in range(seg):
            a=int(n*k/seg); b=min(n-1,int(n*(k+1)/seg))
            mid=path[(a+b)//2]; d=unit(sub(path[b],path[a])); l=math.dist(path[a],path[b])
            r=radius*(1-.28*k/seg)
            m.bone=f'tail{k+1}{side}'; J[m.bone]=path[a]
            m.ball(mid,(r,r*.95,l*.68),tail,axis=d,lat=14,lon=18)
        end=path[-1]; d=unit(sub(path[-1],path[-6]))
        m.bone=f'sting{side}'; J[m.bone]=end
        c=add(end,mul(d,.08*big)); m.ball(c,(.11*big,.11*big,.15*big),tail,axis=d)
        t0=add(c,mul(d,.11*big))
        m.tube(spline([t0,add(t0,mul(d,.13*big)),add(t0,add(mul(d,.17*big),(0,-.19*big,0)))],10),[.06*big,.005],sting,sides=10)
    if kind=="emperador":
        tailrun([(0,y+.04,-.72),(0,.52,-1.06),(0,.98,-1.18),(0,1.28,-.92),(0,1.30,-.62)],.18,1.25)
    elif kind=="dorado":
        tailrun([(0,y+.04,-.72),(0,.50,-1.25),(0,1.18,-1.55),(0,1.90,-1.22),(0,2.02,-.55),(0,1.78,-.12)],.12,1.5)
    else:
        for s in (-1,1):
            tailrun([(s*.12,y+.04,-.70),(s*.50,.52,-1.05),(s*1.02,1.00,-1.08),(s*1.14,1.46,-.76),(s*.94,1.54,-.28)],.135,1.15,'_l' if s>0 else '_r')
        m.bone='body'
        for i in range(4):
            for s in (-1,1): m.cone((s*.12,y+.14,.1-.2*i),(s*.22,y+.38,.02-.2*i),.05,sting)
    # the tails a model does not have sit where the ones it has are
    for k in [f'tail{i}' for i in range(1,rig.TAIL+1)]+['sting']:
        if k not in J: J[k]=J[k+'_l']
        for e in ('_l','_r'):
            J.setdefault(k+e,J[k])
    return m,J


# colour each part is modelled in -> the ramp (ramps.py) it is painted with
MATERIALS = {
    "emperador": {(48,44,40):"negro",(76,54,40):"pardo",(58,46,42):"morado",(52,44,40):"negro",(140,62,40):"rojo",(170,130,40):"ocre",(20,16,14):"negro"},
    "dorado": {(186,148,78):"arena",(196,160,90):"ocre_claro",(190,138,70):"naranja",(192,152,80):"arena",(66,40,28):"marron",(90,50,30):"marron",(20,16,14):"negro"},
    "doscolas": {(112,52,38):"rosa",(104,64,40):"pardo",(150,70,48):"rosa",(128,58,42):"rosa",(54,34,30):"negro",(170,130,40):"ocre",(20,16,14):"negro"},
}


def material(color, table):
    """The material whose colour points the same way, and how light the vertex is within it."""
    n = math.sqrt(sum(x * x for x in color)) or 1e-9
    length = lambda k: math.sqrt(sum(x * x for x in k)) or 1e-9
    key = max(table, key=lambda k: sum(a * b for a, b in zip(color, k)) / (n * length(k)))
    return table[key], min(1.0, .55 * n / (length(key) / 255))


def main(out, kind):
    m, joints = scorpion(kind)
    order = list(rig.NODES)
    tags = [material(c, MATERIALS[kind]) for c in m.C]
    names = sorted({t for t, _ in tags})
    primitives = []
    for i, name in enumerate(names):
        indices = [v for a in range(0, len(m.I), 3) if tags[m.I[a]][0] == name for v in m.I[a:a + 3]]
        used = sorted(set(indices))
        at = {v: k for k, v in enumerate(used)}
        primitives.append({"positions": [m.P[v] for v in used], "normals": [m.N[v] for v in used],
                           "indices": [at[v] for v in indices], "uvs": None, "colors": [(tags[v][1],) * 3 for v in used],
                           "material": i, "joints": [(order.index(m.B[v]), 0, 0, 0) for v in used],
                           "weights": [(1.0, 0.0, 0.0, 0.0)] * len(used)})
    look = {"materials": [{"name": name, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}} for name in names],
            "textures": [], "samplers": [], "images": []}
    bones = [(n, order.index(rig.NODES[n][0]) if rig.NODES[n][0] else None, joints[n]) for n in order]
    glb.write(out / "model.glb", primitives, look, bones, {})
    (out / "marks.json").write_text(json.dumps({n: [round(c * 34, 3) for c in joints[n]] for n in order}) + "\n")

"""What the code-built creatures share: a small mesh builder (geometry in units of 34 pixels) in
which every vertex knows its bone, and the writing of model.glb with one material per colour ramp."""

import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import glb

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
    def hairs(s,path,radius,color,count,length,seed,bones=None):
        rnd=random.Random(seed)
        for _ in range(count):
            i=rnd.randrange(len(path)-1); p=lerp(path[i],path[i+1],rnd.random())
            if bones: s.bone=bones[i]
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


def material(color, table):
    """The material whose colour points the same way, and how light the vertex is within it."""
    n = math.sqrt(sum(x * x for x in color)) or 1e-9
    length = lambda k: math.sqrt(sum(x * x for x in k)) or 1e-9
    key = max(table, key=lambda k: sum(a * b for a, b in zip(color, k)) / (n * length(k)))
    return table[key], min(1.0, .55 * n / (length(key) / 255))


def write(out, m, table, joints, nodes):
    """model.glb and marks.json. table: colour a part is modelled in -> ramp (desert_ramps.py).
    joints: {node: position}; nodes: the rig's NODES. A vertex's bone is a name or {name: weight}."""
    order = list(nodes)
    tags = [material(c, table) for c in m.C]
    names = sorted({t for t, _ in tags})

    def bound(bone):
        share = sorted(({bone: 1.0} if isinstance(bone, str) else bone).items(), key=lambda e: (-e[1], order.index(e[0])))[:4]
        total = sum(w for _, w in share)
        pad = 4 - len(share)
        return (tuple([order.index(b) for b, _ in share] + [0] * pad), tuple([w / total for _, w in share] + [0.0] * pad))

    primitives = []
    for i, name in enumerate(names):
        indices = [v for a in range(0, len(m.I), 3) if tags[m.I[a]][0] == name for v in m.I[a:a + 3]]
        used = sorted(set(indices))
        at = {v: k for k, v in enumerate(used)}
        skins = [bound(m.B[v]) for v in used]
        primitives.append({"positions": [m.P[v] for v in used], "normals": [m.N[v] for v in used],
                           "indices": [at[v] for v in indices], "uvs": None, "colors": [(tags[v][1],) * 3 for v in used],
                           "material": i, "joints": [j for j, _ in skins], "weights": [w for _, w in skins]})
    look = {"materials": [{"name": name, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}} for name in names],
            "textures": [], "samplers": [], "images": []}
    bones = [(n, order.index(nodes[n][0]) if nodes[n][0] else None, joints[n]) for n in order]
    glb.write(out / "model.glb", primitives, look, bones, {})
    (out / "marks.json").write_text(json.dumps({n: [round(c * 34, 3) for c in joints[n]] for n in order}) + "\n")

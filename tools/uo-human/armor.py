# SPDX-License-Identifier: BSD-2-Clause
"""Armor sets made on top of original equipment: same pixels and shading, new colours and small painted details.

Prototype that renders the standing approval sheet (original platemail beside each set) at game pixel size.
Only the Stand action is built; the full 35 actions, gumps and items come after the sample is approved.

    python3 armor.py --uo <game folder> --base base.json --out sample.png
"""
import argparse
import json
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import camera
from uofiles import Frame, UoFiles

uo = POSE = HEAD = CHEST = H = C = None


class Files(UoFiles):
    """UoFiles that follows Bodyconv.def as the client does (the ninja hood, 513, lives in anim4)."""

    def __init__(self, folder):
        super().__init__(folder)
        self.moved = {}
        with open(self.path("Bodyconv.def"), errors="ignore") as f:
            for line in f:
                fields = line.split("#")[0].split()
                if len(fields) > 1 and fields[0].isdigit():
                    for n, value in enumerate(fields[1:5], 2):
                        if value.isdigit():
                            self.moved[int(fields[0])] = (n, int(value))

    def block(self, body, action, direction):
        if body not in self.moved:
            return super().block(body, action, direction)
        n, index = self.moved[body]
        own = self._aidx, self._anim
        self._aidx, self._anim = self._table(f"anim{n}.idx"), self._map(f"anim{n}.mul")
        try:
            return super().block(index, action, direction)
        finally:
            self._aidx, self._anim = own


def fr(body, d, action=4, i=0):
    frames = uo.block(body, action, d)
    return frames[min(i, len(frames) - 1)] if frames else None


def blit(canvas, frame, ax, ay):
    if frame is None or not frame.img.size:
        return
    h, w = frame.img.shape[:2]
    x, y = ax + frame.left, ay + frame.top
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, canvas.shape[1]), min(y + h, canvas.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    part = frame.img[y0 - y:y1 - y, x0 - x:x1 - x]
    solid = part[..., 3] > 0
    canvas[y0:y1, x0:x1][solid] = part[solid, :3]



# ramps taken from tones of the original art, dark to light
R=dict(
 chitin=[(12,14,8),(28,38,18),(46,62,28),(68,90,42),(100,124,62),(156,170,102)],
 horn=[(28,18,8),(66,48,28),(106,86,56),(140,118,82),(176,154,112)],
 gold=[(24,16,8),(62,40,14),(104,74,28),(142,108,46),(184,150,78),(214,190,122)],
 scale=[(18,12,8),(50,36,22),(86,64,36),(118,92,52),(152,124,76),(180,158,108)],
 leather=[(14,10,8),(40,26,18),(66,46,32),(90,66,46),(122,96,72)],
 black=[(9,8,9),(20,19,22),(32,31,36),(46,44,50),(68,64,70),(112,104,102)],
 red=[(14,4,4),(30,6,6),(46,10,8),(66,14,12),(92,26,20)],
 green=[(8,14,8),(18,34,16),(30,54,24),(46,76,34),(74,102,50)],
 beige=[(34,26,16),(74,60,40),(112,94,66),(148,126,90),(178,158,118),(204,188,148)],
 blue=[(8,10,22),(16,26,48),(28,44,76),(46,66,104),(72,96,136),(108,130,162)],
 mane=[(46,32,18),(94,74,48),(138,116,82),(178,158,116),(212,198,158)],
 bone=[(30,28,24),(74,70,60),(112,108,94),(150,146,128),(186,182,164)],
)
LUMA=np.array([.3,.6,.1])
def lum(c): return c.astype(float)@LUMA
_rng={}
def mold_range(a):
    if a not in _rng:
        v=np.concatenate([lum(f.points()[1]) for d in range(5) for f in [fr(a,d)] if f is not None and f.img.size])
        _rng[a]=(np.percentile(v,2),np.percentile(v,98))
    return _rng[a]
def ramp_map(ramp,t):
    r=np.array(R[ramp],float); x=np.clip(t,0,1)*(len(r)-1); k=np.minimum(x.astype(int),len(r)-2); f=(x-k)[...,None]
    return (r[k]*(1-f)+r[k+1]*f).astype(np.uint8)
def recolor(a,frame,ramp,gamma=1.0,split=None):
    """Mismos pixeles que el original; solo cambia el color segun su luminancia. split=(test,rampa) para dos materiales."""
    if frame is None or not frame.img.size: return frame
    lo,hi=mold_range(a); img=frame.img.copy(); m=img[...,3]>0
    c=img[...,:3][m]; t=np.clip((lum(c)-lo)/(hi-lo),0,1)**gamma
    out=ramp_map(ramp,t)
    if split:
        test,other=split; s=test(c.astype(int)); out[s]=ramp_map(other,t)[s]
    img[...,:3][m]=out
    return Frame(img,frame.cx,frame.cy)

# ---- detalles: piezas chicas pintadas pixel a pixel, ancladas en 3D ----
SS=4
def turn(d):
    y=np.radians(-45.0*d); return np.array([[np.cos(y),0,np.sin(y)],[0,1,0],[-np.sin(y),0,np.cos(y)]])
EL=camera.ELEVATION
def depth(p,d):
    q=turn(d)@p; return q[2]*np.cos(EL)+q[1]*np.sin(EL)
def canvas_grid(box):
    x0,y0,x1,y1=box
    off=(np.arange(SS)+.5)/SS
    xs=(np.arange(x0,x1)[:,None]+off).ravel(); ys=(np.arange(y0,y1)[:,None]+off).ravel()
    return np.meshgrid(xs,ys)
LIGHT=np.array([-0.55,-0.83])   # de arriba y un poco de la izquierda, como los originales
class Part:
    def __init__(s,mask,t,left,top,z,ramp):
        s.mask,s.t,s.left,s.top,s.z,s.ramp=mask,t,left,top,z,ramp
    def frame(s,outline=True):
        m=s.mask; p=np.pad(m,1)
        edge=m&~(p[:-2,1:-1]&p[2:,1:-1]&p[1:-1,:-2]&p[1:-1,2:])
        t=s.t.copy()
        if outline:
            low=m&~(np.pad(m,((0,1),(0,1)))[1:,1:])     # borde de sombra: abajo a la derecha
            t[edge]*=.55; t[low]=0.02
        # pocos tonos: bandas duras
        n=len(R[s.ramp])-1; t=np.round(np.clip(t,0,1)*n)/n
        img=np.zeros((*m.shape,4),np.uint8); img[...,:3]=ramp_map(s.ramp,t); img[...,3]=m*255
        h,w=m.shape
        return Frame(img,-s.left,-(s.top+h))
def finish(xx,yy,inside,val,box,z,ramp,cover=.45):
    x0,y0,x1,y1=box; w,h=x1-x0,y1-y0
    i=inside.reshape(h,SS,w,SS).sum((1,3)); v=np.where(inside,val,0).reshape(h,SS,w,SS).sum((1,3))
    m=i>=SS*SS*cover
    return Part(m,np.where(i>0,v/np.maximum(i,1),0),x0,y0,z,ramp)
def tube(d,pts,radii,ramp,base=.55,gain=.4,flat=False,cover=.42):
    """Cono curvo: cuernos, puas, crines, colas de tela."""
    pts=[np.array(p,float) for p in pts]
    ctr=[]; rad=[]
    for i in range(len(pts)-1):
        p0=pts[max(i-1,0)];p1=pts[i];p2=pts[i+1];p3=pts[min(i+2,len(pts)-1)]
        for k in range(8):
            u=k/8
            q=.5*((2*p1)+(-p0+p2)*u+(2*p0-5*p1+4*p2-p3)*u*u+(-p0+3*p1-3*p2+p3)*u**3)
            ctr.append(q); rad.append(radii[i]*(1-u)+radii[i+1]*u)
    ctr.append(pts[-1]); rad.append(radii[-1])
    P=camera.matrix(d); uv=np.array([P@p for p in ctr]); rad=np.array(rad)
    box=(int(np.floor((uv[:,0]-rad).min()))-1,int(np.floor((uv[:,1]-rad).min()))-1,int(np.ceil((uv[:,0]+rad).max()))+1,int(np.ceil((uv[:,1]+rad).max()))+1)
    xx,yy=canvas_grid(box)
    best=np.full(xx.shape,np.inf); val=np.zeros(xx.shape)
    for c,r in zip(uv,rad):
        dx,dy=xx-c[0],yy-c[1]; q=np.hypot(dx,dy)/max(r,1e-3)
        sel=q<best
        best=np.where(sel,q,best)
        val=np.where(sel,base+gain*(dx*LIGHT[0]+dy*LIGHT[1])/max(r,1e-3),val)
    return finish(xx,yy,best<=1,val,box,np.mean([depth(p,d) for p in ctr]),ramp,cover)
def blob(d,c,rx,ry,rz,ramp,base=.5,gain=.45,stripes=0,cut=None,zbias=0):
    """Elipsoide: turbante, melena. stripes=vueltas de tela marcadas."""
    P=camera.matrix(d); c=np.array(c,float); u0=P@c
    A=turn(d); ry_s=np.hypot(ry*np.cos(EL),rz*np.sin(EL)); rx_s=np.hypot(rx*A[0,0],rz*A[0,2])
    box=(int(np.floor(u0[0]-rx_s))-1,int(np.floor(u0[1]-ry_s))-1,int(np.ceil(u0[0]+rx_s))+1,int(np.ceil(u0[1]+ry_s))+1)
    xx,yy=canvas_grid(box)
    nx=(xx-u0[0])/rx_s; ny=(yy-u0[1])/ry_s; q=nx*nx+ny*ny
    nz=np.sqrt(np.clip(1-q,0,1))
    val=base+gain*(nx*LIGHT[0]+ny*LIGHT[1]+nz*.25)
    if stripes:
        val=val-.22*(((yy+(xx-u0[0])*.45)%stripes)<1.0)
    inside=q<=1
    if cut is not None: inside&=(yy-u0[1])<=cut
    return finish(xx,yy,inside,val,box,depth(c,d)+zbias,ramp,.5)

def merge(layers):
    """Une varios frames (en orden) en uno solo: asi queda una pieza = una animacion."""
    layers=[l for l in layers if l is not None and l.img.size]
    L=min(l.left for l in layers); T=min(l.top for l in layers)
    W=max(l.left+l.img.shape[1] for l in layers)-L; H=max(l.top+l.img.shape[0] for l in layers)-T
    img=np.zeros((H,W,4),np.uint8)
    for l in layers:
        h,w=l.img.shape[:2]; y,x=l.top-T,l.left-L; m=l.img[...,3]>0
        img[y:y+h,x:x+w][m]=l.img[m]
    return Frame(img,-L,-(T+H))
def hide_behind(f,body,below):
    img=f.img.copy(); bm=body.img[...,3]>0
    for y,x in zip(*np.nonzero(img[...,3])):
        v=f.top+y; bx=f.left+x-body.left; by=v-body.top
        if v>below and 0<=by<bm.shape[0] and 0<=bx<bm.shape[1] and bm[by,bx]: img[y,x]=0
    return Frame(img,f.cx,f.cy)
def bands(frame,d,step=4,k=.62):
    """Segmentos de caparazon: una linea oscura cada `step` px debajo del pecho, que acompaña al pecho."""
    img=frame.img.copy(); v0=int(round((camera.matrix(d)@C)[1]))
    m=img[...,3]>0; u0=(camera.matrix(d)@C)[0]
    ys,xs=np.nonzero(m)
    for y,x in zip(ys,xs):
        v=frame.top+y; u=frame.left+x
        bend=int(round(((u-u0)/7.0)**2))          # curva, como un abdomen
        q=(v-v0+bend)%step
        if v>v0-2 and q==0: img[y,x,:3]=(img[y,x,:3]*k).astype(np.uint8)
        elif v>v0-2 and q==1: img[y,x,:3]=np.minimum(img[y,x,:3]*1.16,200).astype(np.uint8)
    return Frame(img,frame.cx,frame.cy)
def with_parts(d,mold,parts,anchor,outline=True):
    z=depth(anchor,d)
    body=fr(400,d); neck=(camera.matrix(d)@(H+V(0,-8,0)))[1]
    back=[p.frame(outline) for p in parts if p.z<z-.6]; front=[p.frame(outline) for p in parts if p.z>=z-.6]
    if depth(V(0,0,1),d)>.2:          # de frente: lo que cuelga por detras lo tapa el cuerpo
        back=[hide_behind(f,body,neck) for f in back]
    return merge(back+[mold]+front)

def V(x,y,z): return np.array([x,y,z],float)
def shoulder_tips(d,frame,n=2):
    """Punto mas alto de cada hombrera del molde (cada mancha del arte de brazos)."""
    m=frame.img[...,3]>0
    seen=np.zeros_like(m); blobs=[]
    for y,x in zip(*np.nonzero(m)):
        if seen[y,x]: continue
        st=[(y,x)]; seen[y,x]=True; px=[]
        while st:
            a,b=st.pop(); px.append((b,a))
            for ny in range(max(a-1,0),min(a+2,m.shape[0])):
                for nx in range(max(b-1,0),min(b+2,m.shape[1])):
                    if m[ny,nx] and not seen[ny,nx]: seen[ny,nx]=True; st.append((ny,nx))
        blobs.append(np.array(px))
    blobs.sort(key=len,reverse=True)
    out=[]
    mid=np.mean([b[:,0].mean() for b in blobs[:n]])
    for b in blobs[:n]:
        if len(b)<12: continue
        top=b[:,1].min(); sel=b[b[:,1]<=top+3]
        x=sel[:,0].mean()+.5; cx=b[:,0].mean()
        side=1 if cx+frame.left>(camera.matrix(d)@C)[0] else -1
        out.append((frame.left+x,frame.top+top+2.0,side))
    return out
def spike2d(x,y,dx,dy,r,ramp,base=.55):
    """Puas ancladas en pantalla (nacen del hombro del molde)."""
    pts=np.array([[x,y],[x+dx*.55,y+dy*.6],[x+dx,y+dy]])
    rad=np.linspace(r,.35,3)
    box=(int(np.floor(pts[:,0].min()-r))-1,int(np.floor(pts[:,1].min()-r))-1,int(np.ceil(pts[:,0].max()+r))+1,int(np.ceil(pts[:,1].max()+r))+1)
    xx,yy=canvas_grid(box); best=np.full(xx.shape,np.inf); val=np.zeros(xx.shape)
    for i in range(2):
        for k in range(9):
            u=k/8; c=pts[i]*(1-u)+pts[i+1]*u; rr=rad[i]*(1-u)+rad[i+1]*u
            ex,ey=xx-c[0],yy-c[1]; q=np.hypot(ex,ey)/rr; sel=q<best
            best=np.where(sel,q,best); val=np.where(sel,base+.4*(ex*LIGHT[0]+ey*LIGHT[1])/rr,val)
    return finish(xx,yy,best<=1,val,box,0,ramp,.4)
def spikes_on_arms(d,frame,ramp,spec):
    out=[frame]
    for x,y,side in shoulder_tips(d,frame):
        for dx,dy,r in spec: out.append(spike2d(x,y,dx*side,dy,r,ramp).frame(False))
    return merge(out)

# ---- las piezas de cada set: (capa, funcion(d) -> frame) ----
def mold(a,d): return fr(a,d)
def piece(a,ramp,gamma=1.0,**kw): return lambda d: recolor(a,mold(a,d),ramp,gamma,**kw)

def chitin_helm(d):
    m=recolor(928,mold(928,d),'chitin',1.0)
    parts=[tube(d,[H+V(0,4,3),H+V(0,10,5.5),H+V(0,14.5,3.5),H+V(0,15.5,-1)],[2.2,1.6,1.1,.45],'horn')]
    for s in (-1,1):
        parts.append(tube(d,[H+V(s*4.2,-1.5,3),H+V(s*6,-4.5,5.5),H+V(s*3,-7,7.5)],[1.7,1.3,.45],'horn',base=.55,gain=.45))
    return with_parts(d,m,parts,H)
def chitin_arms(d):
    m=recolor(528,mold(528,d),'chitin',1.0)
    return spikes_on_arms(d,m,'horn',[(4,-6,1.7),(6.5,-2,1.5)])
def mordor_helm(d):
    m=recolor(563,mold(563,d),'black',.9)
    parts=[]
    for x,z,h,lean in ((0,3.2,9,0),(-3.4,1.5,7,-2.2),(3.4,1.5,7,2.2),(0,-3.2,6,0),(-3.8,-1.5,4.5,-2.5),(3.8,-1.5,4.5,2.5)):
        b=H+V(x,4,z); parts.append(tube(d,[b,b+V(lean*.4,h*.55,0),b+V(lean,h,0)],[1.25,.8,.35],'black',base=.75,gain=.35,cover=.38))
    return with_parts(d,m,parts,H)
def mordor_arms(d):
    m=recolor(528,mold(528,d),'black',.9)
    return spikes_on_arms(d,m,'black',[(2,-7,1.5),(6,-2.5,1.3)])
def rohan_helm(d):
    m=recolor(929,mold(929,d),'gold',1.0)
    crest=[tube(d,[H+V(0,6,2),H+V(0,11,0),H+V(0,11,-4),H+V(0,6,-8),H+V(0,-1,-9),H+V(0,-8,-10)],[1.4,2.4,2.8,2.6,2.0,.7],'mane',base=.55,gain=.45)]
    return with_parts(d,m,crest,H)
def nomad_head(d):
    m=recolor(513,mold(513,d),'blue',.8)
    tail=tube(d,[H+V(1,2,-5),H+V(2,-6,-7),H+V(2.5,-14,-7),H+V(3,-21,-6.5)],[2.2,2.6,2.4,1.3],'blue',base=.4,gain=.35)
    wrap=blob(d,H+V(0,4.2,-.5),6.6,4.6,6.6,'blue',base=.5,stripes=3)
    jewel=blob(d,H+V(0,3.5,6.2),1.5,1.7,1.3,'gold',base=.7,zbias=1)
    parts=[tail,wrap]+([jewel] if depth(V(0,0,1),d)>.3 else [])
    return with_parts(d,m,parts,H)

SETS={
 'platemail (original)':{'Legs':lambda d:mold(529,d),'Arms':lambda d:mold(528,d),'Torso':lambda d:mold(527,d),'Gloves':lambda d:mold(530,d),'Helmet':lambda d:mold(563,d)},
 'quitina':{'Legs':piece(529,'chitin',.85),'Arms':chitin_arms,'Torso':lambda d:bands(recolor(527,mold(527,d),'chitin',.7),d),'Gloves':piece(530,'chitin'),'Helmet':chitin_helm},
 'nomade':{'Shoes':piece(477,'leather'),'Robe':lambda d:merge([recolor(469,mold(469,d),'beige',1.1),recolor(490,mold(490,d),'gold')]),'Waist':piece(466,'blue'),'Helmet':nomad_head},
 'Rohan':{'Shoes':piece(476,'leather',.9),'Arms':piece(523,'leather'),'Torso':piece(521,'scale',.9),'Gloves':piece(545,'leather'),'Helmet':rohan_helm,'Cloak':piece(468,'green',1.1)},
 'Mordor':{'Legs':piece(529,'black',.9),'Arms':mordor_arms,'Torso':piece(527,'black',.9),'Gloves':piece(530,'black',.9),'Helmet':mordor_helm,'Cloak':piece(468,'red',1.1)},
}
ORDER=['Shirt','Pants','Shoes','Legs','Arms','Torso','Tunic','Gloves','Skirt','Robe','Waist','Helmet']

def _hues():
    with open(uo.path('hues.mul'),'rb') as f:
        return f.read()
def hue_table(h):
    i=h-1; off=(i//8)*(4+8*88)+4+(i%8)*88
    return np.array([uorgb(c) for c in struct.unpack_from('<32H',_hues(),off)],np.uint8)
def uorgb(c): return (((c>>10)&31)*255//31,((c>>5)&31)*255//31,(c&31)*255//31)
def skin(frame,h=1002):
    t=hue_table(h); img=frame.img.copy(); c=img[...,:3].astype(int)
    grey=(img[...,3]>0)&(c[...,0]==c[...,1])&(c[...,1]==c[...,2])
    img[...,:3][grey]=t[(c[...,0][grey]*31+127)//255]
    return Frame(img,frame.cx,frame.cy)
def dress(name,d):
    parts=SETS[name]; order=[l for l in ORDER if l in parts]
    if 'Robe' in parts: order=[l for l in order if l not in ('Torso','Arms')]
    if 'Cloak' in parts:
        if d==0: order.insert(0,'Cloak')
        else: order.insert(order.index('Helmet') if 'Helmet' in order else len(order),'Cloak')
    return [skin(fr(400,d))]+[parts[l](d) for l in order]


LABELS = ["platemail de hoy", "quitina", "nómade", "Rohan", "Mordor"]
BG = (96, 86, 66)


def render(name, d, w=80, h=112):
    cell = np.zeros((h, w, 3), np.uint8)
    cell[:] = BG
    for frame in dress(name, d):
        blit(cell, frame, w // 2, h - 18)
    return cell


def sheet(path, facings=(1, 3), w=80, h=112, scale=4):
    try:                                  # Pillow's built-in font has no accents
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
    except OSError:
        font = ImageFont.load_default(size=20)
    top = h * scale * len(facings)
    img = Image.new("RGB", (w * scale * len(SETS), top + 144), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w * scale, img.height], fill=(80, 72, 56))
    for i, (name, label) in enumerate(zip(SETS, LABELS)):
        for r, d in enumerate(facings):
            big = Image.fromarray(render(name, d, w, h)).resize((w * scale, h * scale), Image.NEAREST)
            img.paste(big, (i * w * scale, r * h * scale))
        draw.text((i * w * scale + (w * scale - draw.textlength(label, font=font)) / 2, top + 10), label,
                  fill=(245, 238, 220), font=font)
        for k, d in enumerate(facings):      # the same at game size
            small = render(name, d, 64, 100)
            mask = Image.fromarray(((small != BG).any(2) * 255).astype(np.uint8))
            img.paste(Image.fromarray(small), (i * w * scale + w * scale // 2 - 68 + k * 72, top + 44), mask)
    draw.text((10, top + 114), "tamaño real", fill=(190, 180, 160), font=font)
    img.save(path)


def main():
    global uo, POSE, HEAD, CHEST, H, C
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--base", required=True, help="base.json from base.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    uo = Files(args.uo)
    with open(args.base) as f:
        POSE = json.load(f)["actions"]["Stand"][0]
    HEAD = H = np.array(POSE["head"]["xyz"][0])
    CHEST = C = np.array(POSE["chest"]["xyz"][0])
    sheet(args.out)


if __name__ == "__main__":
    main()

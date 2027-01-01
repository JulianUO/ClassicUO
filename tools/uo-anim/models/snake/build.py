"""The three desert snakes, built by code (the shapes approved as sketches)."""

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import rig
from painted import *


def lengths(path):
    run = [0.0]
    for a, b in zip(path, path[1:]):
        run.append(run[-1] + math.dist(a, b))
    return run


def point(path, s):
    run = lengths(path)
    want = s * run[-1]
    for i in range(1, len(run)):
        if run[i] >= want:
            return lerp(path[i - 1], path[i], (want - run[i - 1]) / ((run[i] - run[i - 1]) or 1.0))
    return path[-1]


def nearest(path, p, after):
    """Where on the body, past `after`, is closest to a point."""
    run = lengths(path)
    return min((math.dist(p, q), run[i] / run[-1]) for i, q in enumerate(path) if run[i] / run[-1] >= after)[1]


def weights(s):
    """The bones that carry the body at `s`: the segment's own, eased into its neighbour."""
    side = "h" if s >= .5 else "t"
    x = abs(s - .5) * 2 * rig.N
    k = min(rig.N - 1, int(x))
    part = min(1.0, x - k)
    other, share = None, 0.0
    if part < .5:
        other, share = (f"{side}{k - 1}" if k else ("t0" if side == "h" else "h0")), .5 - part
    elif k < rig.N - 1:
        other, share = f"{side}{k + 1}", part - .5
    bones = {f"{side}{k}": 1.0 - share}
    if share > 0:
        bones[other] = bones.get(other, 0.0) + share
    return bones


def snake_body(m, path, radius_at, color):
    run = lengths(path)
    total = run[-1]
    m.route = path

    def scales(p, n, u, v):
        # rows of scales fixed along and around the body
        t = u / total
        a, b = t * total / .085 + v * 11, t * total / .085 - v * 11
        edge = min(a % 1, b % 1)
        return shade(color(p, n, t, v), .62 if edge < .22 else 1.18 if (a % 1 > .55 and b % 1 > .55) else .98)

    first, sides = len(m.P), 22
    m.tube(path, [radius_at(l / total) for l in run], scales, sides=sides)
    for i in range(first, len(m.P)):
        m.B[i] = weights(run[(i - first) // (sides + 1)] / total)


def head(m,pos,d,color,size,wide=1.0,eye=rgb(190,140,30),open_=True):
    d=unit(d); side=unit(cross((0,1,0),d)); m.bone=f'h{rig.N}'
    c=add(pos,mul(d,.14*size))
    m.ball(c,(.17*size*wide,.11*size,.24*size),color,axis=d)
    m.ball(add(c,mul(d,.17*size)),(.10*size*wide,.07*size,.14*size),color,axis=d)
    for s in (-1,1):
        m.ball(add(c,add(mul(side,s*.125*size*wide),add(mul(d,.08*size),(0,.065*size,0)))),(.04*size,)*3,paint(eye,.2))
    if open_:
        j=add(c,(0,-.09*size,0))
        m.ball(add(j,mul(d,.10*size)),(.09*size*wide,.035*size,.17*size),paint(rgb(120,40,34),.3),axis=unit(add(d,(0,-.25,0))))
        for s in (-1,1):
            f=add(c,add(mul(d,.24*size),mul(side,s*.055*size)))
            m.cone(add(f,(0,-.03*size,0)),add(f,(0,-.14*size,0)),.022*size,paint(rgb(214,204,176),.1))
    return c,side

def cobra():
    m=Mesh(); base=rgb(132,100,52); dark=rgb(58,40,26); belly=rgb(196,170,112)
    def col(p,n,t,v):
        if n[1]<-.35 or (n[2]>.55 and p[1]>.35): c=shade(belly,0.8 if int(p[1]*16)%2 else 1.05)
        else: c=dark if (t*17)%1<.22 else base
        return shade(c,1+(noise(p,18)-.5)*.5)
    path=spline([(.95,.06,-1.05),(.20,.08,-1.30),(-.55,.12,-.95),(-.35,.15,-.40),(.45,.15,-.42),(.52,.16,.06),(.05,.17,.14),(0,.40,.24),(0,.86,.16),(0,1.28,.14),(0,1.52,.30)],14)
    snake_body(m,path,lambda t: .03+.15*min(1,t*2.6) if t<.9 else .135,col)
    def hood(p,n,u=0,v=0):
        x,y=p[0],p[1]
        if n[2]>.2: c=shade(belly,0.75 if abs((y-.98)*14)%2<.6 else 1.0); c=dark if math.hypot(x,p[2]-.13)>.47 else c
        else:
            c=base
            for s in (-1,1):
                d=math.hypot(math.hypot(x,p[2]-.13)*(1 if x>0 else -1)-s*.24,y-1.14)
                if d<.055: c=dark
                elif d<.115: c=rgb(206,184,128)
            if math.hypot(x,p[2]-.13)>.47: c=dark
        return shade(c,1+(noise(p,18)-.5)*.4)
    first=len(m.P)
    m.ball((0,1.10,.13),(.66,.52,.085),hood,axis=(.45,0,1),lat=34,lon=44)
    for i in range(first,len(m.P)): m.B[i]=weights(nearest(m.route,m.P[i],.55))
    head(m,(0,1.50,.24),(0,-.12,1),paint(base,.35),1.05)
    for s in (-1,1): m.cone((s*.02,1.40,.66),(s*.07,1.34,.80),.012,paint(rgb(150,40,40),.1))
    return m

def horned_viper():
    m=Mesh(); base=rgb(198,164,108); saddle=rgb(112,76,44); belly=rgb(216,196,156)
    def col(p,n,t,v):
        if n[1]<-.2: c=belly
        else:
            k=(t*11)%1
            c=saddle if (k<.42 and n[1]>.35) or (abs(n[1]-.15)<.22 and .5<k<.8) else base
        return shade(c,1+(noise(p,24)-.5)*.75)
    path=spline([(1.30,.05,-.55),(.80,.11,-.98),(.10,.18,-.85),(-.10,.20,-.30),(.55,.21,.02),(.80,.21,.45),(.35,.22,.80),(-.10,.28,.76),(-.34,.40,.92)],16)
    snake_body(m,path,lambda t: .025+.22*math.sin(math.pi*min(1,t*.82+.03))**.8 if t<.86 else max(.115,.19-(t-.86)*.7),col)
    c,side=head(m,(-.33,.40,.90),(-.45,-.05,1),paint(base,.5,20),1.15,1.45)
    for s in (-1,1):
        b=add(c,add(mul(side,s*.16),(0,.10,.05)))
        m.tube(spline([b,add(b,add(mul(side,s*.08),(0,.18,0))),add(b,add(mul(side,s*.07),(0,.34,-.10)))],8),[.055,.006],paint(rgb(96,66,40),.3),sides=8)
    return m

def rattlesnake():
    m=Mesh(); base=rgb(140,112,78); dia=rgb(62,42,28); rim=rgb(206,184,138); belly=rgb(196,176,134)
    def col(p,n,t,v):
        if n[1]<-.45: c=belly
        else:
            k=abs((t*15)%1-.5)*2+abs(v*2%1-.5)*.9
            c=dia if k<.55 else rim if k<.80 else base
            if t<.09: c=rim if (t*60)%2<1 else dia
        return shade(c,1+(noise(p,24)-.5)*.55)
    pts=[(1.22,.98,-.42),(1.20,.55,-.50),(1.02,.20,-.55)]
    turns=1.75
    for k in range(1,22):
        a=k/21*turns*2*math.pi - .5
        r=.92-.48*k/21
        pts.append((math.cos(a)*r,.15+.17*max(0,k-9)/12,math.sin(a)*r-.05))
    last=pts[-1]
    pts+= [(last[0]*.5,.66,last[2]*.5+.05),(0,.98,.06),(0,1.10,.34)]
    path=spline(pts,10)
    snake_body(m,path,lambda t: .055+.125*min(1,t*4) if t<.9 else .125,col)
    head(m,(0,1.10,.30),(-.25,-.18,1),paint(base,.5,20),1.15,1.35)
    m.bone=f't{rig.N}'
    for i in range(6):
        c=(1.22+.004*i,1.02+.095*i,-.42)
        m.ball(c,(.095-.008*i,.06,.085-.007*i),paint(rgb(206,180,122) if i%2==0 else rgb(150,122,78),.2),axis=(0,1,0),lat=10,lon=12)
    return m


# colour each part is modelled in -> the ramp (desert_ramps.py) it is painted with
MATERIALS = {
    "cobra": {(132,100,52):"arena",(58,40,26):"marron",(196,170,112):"arena",(206,184,128):"vientre",(190,140,30):"ocre_claro",(120,40,34):"rojo",(214,204,176):"gris",(150,40,40):"rojo"},
    "cornuda": {(198,164,108):"arena",(112,76,44):"pardo",(216,196,156):"vientre",(96,66,40):"marron",(190,140,30):"ocre_claro",(120,40,34):"rojo",(214,204,176):"gris"},
    "cascabel": {(140,112,78):"arena",(62,42,28):"marron",(206,184,138):"vientre",(196,176,134):"vientre",(206,180,122):"arena",(150,122,78):"pardo",(190,140,30):"ocre_claro",(120,40,34):"rojo",(214,204,176):"gris"},
}
MODELS = {"cobra": cobra, "cornuda": horned_viper, "cascabel": rattlesnake}


def main(out, kind):
    m = MODELS[kind]()
    joints = {"mid": point(m.route, .5)}
    for side in "ht":
        for k in range(rig.N + 1):
            joints[f"{side}{k}"] = point(m.route, rig.along(side, k))
    write(out, m, MATERIALS[kind], joints, rig.NODES)

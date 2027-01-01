"""The three desert spiders, built by code (the shapes approved as sketches)."""

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import rig
from painted import *

def tarantula():
    m=Mesh(); J={'body':(0,.46,.10),'abdomen':(0,.50,-.18)}; fur=paint(rgb(70,44,34),.75,26); leg_c=paint(rgb(62,42,34),.7,24); knee=paint(rgb(170,92,36),.4,24)
    m.ball((0,.46,.14),(.33,.22,.36),fur)
    def ab(p,n,u=0,v=0):
        c=fur(p,n); 
        return shade(rgb(146,80,36),1+(noise(p,26)-.5)) if n[1]>.55 and noise(p,11)>.52 else c
    m.bone='abdomen'
    m.ball((0,.56,-.52),(.47,.38,.55),ab,axis=(0,.25,1))
    m.hairs([(0,.66,-.25),(0,.68,-.85)],.36,paint(rgb(128,92,66),.3),150,.08,1)
    for s in (-1,1):
        t='l' if s>0 else 'r'
        for i,(ang) in enumerate((38,76,112,148)):
            a=math.radians(ang); dx,dz=math.sin(a)*s,math.cos(a)
            h=(s*.22,.40,.34-.16*i)
            pts=[h,(h[0]+dx*.44,.76,h[2]+dz*.44),(h[0]+dx*.76,.50,h[2]+dz*.76),(h[0]+dx*.98,.04,h[2]+dz*.98)]
            leg(m,pts,[.105,.095,.085,.05],leg_c,[f'leg{i+1}{c}_{t}' for c in 'abc'],J,1.05)
            m.bone=f'leg{i+1}b_{t}'; m.ball(pts[1],(.108,)*3,knee,lat=8,lon=10)
            m.bone=f'leg{i+1}c_{t}'; m.ball(pts[2],(.095,)*3,knee,lat=8,lon=10)
            m.hairs(pts,.085,paint(rgb(120,88,66),.3),36,.075,10*i+s+5,[f'leg{i+1}{c}_{t}' for c in 'abc'])
        leg(m,[(s*.12,.40,.44),(s*.30,.50,.78),(s*.30,.16,1.00)],[.085,.075,.045],leg_c,[f'palpa_{t}',f'palpb_{t}'],J)
        m.bone=f'jaw_{t}'; J[m.bone]=(s*.10,.34,.46)
        m.ball((s*.10,.32,.54),(.085,.12,.10),fur)
        m.bone=f'fang_{t}'; J[m.bone]=(s*.10,.26,.60)
        m.cone((s*.10,.26,.60),(s*.06,.04,.62),.05,paint(rgb(34,22,18),.2))
        m.bone='body'
        m.ball((s*.07,.60,.44),(.035,.035,.035),paint(rgb(205,190,150),.1))
    return m,J

def camel_spider():
    m=Mesh(); J={'body':(0,.48,.24),'abdomen':(0,.45,-.08)}; skin=paint(rgb(192,158,104),.4,18); dk=paint(rgb(134,94,56),.4,18); jaw=paint(rgb(150,76,40),.4); tip=paint(rgb(52,30,22),.2); leg_c=paint(rgb(178,142,92),.45,22)
    m.ball((0,.50,.36),(.27,.21,.26),skin); m.ball((0,.46,.06),(.20,.16,.18),dk)
    m.bone='abdomen'
    for i in range(6):
        z=-.16-.17*i; r=(.20,.27,.30,.29,.23,.14)[i]
        m.ball((0,.44-.012*i,z),(r,r*.72,.14),lambda p,n,u=0,v=0,z=z: shade((skin if n[1]<.86 else dk)(p,n),0.62 if abs(p[2]-z)>.10 else 1.0))
    for s in (-1,1):
        t='l' if s>0 else 'r'
        m.bone=f'jaw_{t}'; J[m.bone]=(s*.14,.47,.54)
        m.ball((s*.15,.47,.70),(.15,.18,.27),jaw,axis=(0,-.15,1))
        m.tube(spline([(s*.17,.55,.90),(s*.19,.52,1.16),(s*.05,.32,1.28)],10),[.085,.008],tip)
        m.bone=f'fang_{t}'; J[m.bone]=(s*.14,.36,.86)
        m.tube(spline([(s*.14,.34,.88),(s*.17,.24,1.10),(s*.04,.27,1.24)],10),[.065,.008],tip)
        m.bone='body'
        m.ball((s*.07,.70,.52),(.045,.045,.045),paint(rgb(20,14,10),.1))
        pp=[(s*.18,.44,.34),(s*.56,.80,.72),(s*.66,.68,1.18),(s*.58,.38,1.46)]
        leg(m,pp,[.07,.062,.055,.05],leg_c,[f'leg1{c}_{t}' for c in 'abc'],J); m.hairs(pp,.06,skin,22,.09,20+s,[f'leg1{c}_{t}' for c in 'abc'])
        for i,ang in enumerate((62,102,142)):
            a=math.radians(ang); dx,dz=math.sin(a)*s,math.cos(a); h=(s*.16,.42,.20-.18*i); R=1+.12*i
            pts=[h,(h[0]+dx*.48*R,.74,h[2]+dz*.48*R),(h[0]+dx*.80*R,.42,h[2]+dz*.80*R),(h[0]+dx*1.06*R,.03,h[2]+dz*1.06*R)]
            leg(m,pts,[.068,.056,.044,.025],leg_c,[f'leg{i+2}{c}_{t}' for c in 'abc'],J); m.hairs(pts,.05,skin,22,.09,30+i*3+s,[f'leg{i+2}{c}_{t}' for c in 'abc'])
    for t,s in (('l',1),('r',-1)):
        J[f'palpa_{t}']=J[f'palpb_{t}']=(s*.10,.40,.60)
    return m,J

def widow():
    m=Mesh(); J={'body':(0,.86,.02),'abdomen':(0,.92,-.16)}; blk=paint(rgb(48,38,40),.35); legc=paint(rgb(58,40,34),.4); red=rgb(168,38,26)
    m.ball((0,.86,.10),(.21,.15,.26),blk)
    def ab(p,n,u=0,v=0):
        x,y,z=p
        if y>1.24 and abs(x)<.05+abs(z+.55)*.55 and -.95<z<-.18: return shade(red,1+(noise(p,14)-.5)*.5)
        return blk(p,n)
    m.bone='abdomen'
    m.ball((0,1.04,-.55),(.43,.43,.52),ab,axis=(0,.55,1),lat=28,lon=36)
    for s in (-1,1):
        t='l' if s>0 else 'r'
        for i,ang in enumerate((28,66,116,154)):
            a=math.radians(ang); dx,dz=math.sin(a)*s,math.cos(a); h=(s*.15,.82,.26-.12*i)
            R=(1.22,.95,.9,1.12)[i]
            pts=[h,(h[0]+dx*.52*R,1.46,h[2]+dz*.52*R),(h[0]+dx*.98*R,.86,h[2]+dz*.98*R),(h[0]+dx*1.28*R,.02,h[2]+dz*1.28*R)]
            leg(m,pts,[.062,.052,.038,.022],legc,[f'leg{i+1}{c}_{t}' for c in 'abc'],J,1.35)
            m.bone=f'leg{i+1}b_{t}'
            m.ball(pts[1],(.07,)*3,paint(red,.3),lat=8,lon=10)
        leg(m,[(s*.08,.80,.30),(s*.22,.88,.54),(s*.20,.54,.68)],[.05,.045,.03],legc,[f'palpa_{t}',f'palpb_{t}'],J)
        m.bone=f'fang_{t}'; J[m.bone]=J[f'jaw_{t}']=(s*.06,.76,.34)
        m.cone((s*.06,.76,.34),(s*.04,.52,.40),.05,paint(rgb(120,30,22),.2))
        m.bone='body'
        m.ball((s*.06,.98,.32),(.03,.03,.03),paint(rgb(180,60,40),.1))
    return m,J


# colour each part is modelled in -> the ramp (desert_ramps.py) it is painted with
MATERIALS = {
    "tarantula": {(70,44,34):"marron",(62,42,34):"pardo",(170,92,36):"naranja",(146,80,36):"naranja",(128,92,66):"pardo",(120,88,66):"pardo",(34,22,18):"negro",(205,190,150):"gris"},
    "camello": {(192,158,104):"arena",(134,94,56):"ocre",(150,76,40):"naranja",(52,30,22):"marron",(178,142,92):"arena",(20,14,10):"negro"},
    "viuda": {(48,38,40):"negro",(58,40,34):"marron",(168,38,26):"carmin",(120,30,22):"rojo",(180,60,40):"rojo"},
}
MODELS = {"tarantula": tarantula, "camello": camel_spider, "viuda": widow}


def main(out, kind):
    m, joints = MODELS[kind]()
    write(out, m, MATERIALS[kind], joints, rig.NODES)

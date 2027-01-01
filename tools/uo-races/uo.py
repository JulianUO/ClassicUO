import struct, os
import numpy as np
from PIL import Image
U=os.environ.get("UO_DIR", r"C:\Games\Ascension UO") + "/"
def c16(c):
    r=(c>>10)&31; g=(c>>5)&31; b=c&31
    return ((r<<3)|(r>>2),(g<<3)|(g>>2),(b<<3)|(b>>2))
_files={}
def f(name):
    if name not in _files: _files[name]=open(U+name,'rb')
    return _files[name]
def people_entry(body): return (body-400)*175+35000 if body>=400 else (22000+(body-200)*65 if body>=200 else body*110)
def anim(body,group,d,file='anim'):
    i=f(file+'.idx'); i.seek((people_entry(body)+group*5+d)*12)
    b=i.read(12)
    if len(b)<12: return []
    off,ln,_=struct.unpack('<iii',b)
    if off<0 or ln<=0: return []
    m=f(file+'.mul'); m.seek(off); data=m.read(ln)
    pal=struct.unpack('<256H',data[:512]); base=512
    n=struct.unpack_from('<I',data,base)[0]
    offs=struct.unpack_from('<%dI'%n,data,base+4)
    frames=[]
    for o in offs:
        p=base+o
        cx,cy,w,h=struct.unpack_from('<hhHH',data,p); p+=8
        pix={}
        if w and h:
            while True:
                hd=struct.unpack_from('<I',data,p)[0]; p+=4
                if hd==0x7FFF7FFF: break
                run=hd&0xFFF; x=(hd>>22)&0x3FF; y=(hd>>12)&0x3FF
                if x&0x200: x-=0x400
                if y&0x200: y-=0x400
                for k in range(run):
                    pix[(x+k, y)]=pal[data[p+k]]
                p+=run
        frames.append(dict(cx=cx,cy=cy,w=w,h=h,pix=pix))
    return frames
# pixel coords relative to the anchor (mobile's feet): x = px, y = py
def frame_points(fr):
    return {(x,y):v for (x,y),v in fr['pix'].items()}
def layer(canvas_size, origin, fr, hue=None, partial=False):
    W,H=canvas_size; ox,oy=origin
    a=np.zeros((H,W,4),np.uint8)
    for (x,y),v in fr['pix'].items():
        X=ox+x; Y=oy+y
        if 0<=X<W and 0<=Y<H:
            rgb=apply_hue(v,hue,partial)
            a[Y,X]=(*rgb,255)
    return Image.fromarray(a,'RGBA')
_hues=None
def hue_table(h):
    d=open(U+'hues.mul','rb').read()
    i=(h&0x3FFF)-1
    g,idx=divmod(i,8)
    off=g*(4+8*88)+4+idx*88
    return struct.unpack_from('<32H',d,off)
def apply_hue(v,hue,partial):
    r,g,b=c16(v)
    if hue is None: return (r,g,b)
    custom = isinstance(hue, np.ndarray)
    if not custom and not hue: return (r,g,b)
    r5=(v>>10)&31; g5=(v>>5)&31; b5=v&31
    if partial and not (r5==g5==b5): return (r,g,b)
    if custom: return tuple(int(c) for c in hue[r5])
    return c16(hue_table(hue)[r5])
def gump(gid):
    i=f('Gumpidx.mul'); i.seek(gid*12); b=i.read(12)
    if len(b)<12: return None
    off,ln,extra=struct.unpack('<iiI',b)
    if off<0 or ln<=0: return None
    w=(extra>>16)&0xFFFF; h=extra&0xFFFF
    m=f('Gumpart.mul'); m.seek(off); data=m.read(ln)
    look=struct.unpack_from('<%di'%h,data,0)
    a=np.zeros((h,w),np.uint16)
    for y in range(h):
        p=look[y]*4; x=0
        while x<w:
            col,run=struct.unpack_from('<HH',data,p); p+=4
            a[y,x:x+run]=col; x+=run
    return a
def gump_img(a,hue=None,partial=False):
    h,w=a.shape; out=np.zeros((h,w,4),np.uint8)
    ys,xs=np.nonzero(a)
    for y,x in zip(ys,xs):
        out[y,x]=(*apply_hue(int(a[y,x]),hue,partial),255)
    return Image.fromarray(out,'RGBA')
def tiledata_items():
    d=open(U+'tiledata.mul','rb').read()
    new = len(d)>=3188736
    landrec=30 if new else 26; p=512*(4+32*landrec)
    rec=41 if new else 37
    i=0
    while p+4+32*rec<=len(d):
        p+=4
        for k in range(32):
            r=d[p:p+rec]; p+=rec
            if new:
                flags=struct.unpack_from('<Q',r,0)[0]; o=8
            else:
                flags=struct.unpack_from('<I',r,0)[0]; o=4
            weight,lay,count=struct.unpack_from('<BBi',r,o)
            animid=struct.unpack_from('<H',r,o+6)[0]
            name=r[-20:].split(b'\0')[0].decode('latin1')
            yield i, dict(flags=flags,layer=lay,anim=animid,name=name)
            i+=1

def bodyconv():
    m={}
    for line in open(U+'Bodyconv.def',encoding='latin1'):
        p=line.split('#')[0].split()
        try: ids=[int(x) for x in p]
        except ValueError: continue
        for col,v in enumerate(ids[1:],1):
            if v>=0 and col<5: m[ids[0]]=(('','anim2','anim3','anim4','anim5')[col],v)
    return m
BC=bodyconv()
def equip(animid,group,d):
    file,body=BC.get(animid,('anim',animid))
    return anim(body,group,d,file)

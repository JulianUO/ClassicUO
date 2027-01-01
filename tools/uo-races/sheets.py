import face, race, uo
from PIL import Image, ImageDraw, ImageFont
OUT=''
LEATHER=[(543,None),(544,None),(542,None),(545,None),(546,None)]
PLATE=[(529,None),(528,None),(527,None),(530,None),(531,None)]
def font(s): return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',s)
BG=(86,90,76,255); INK=(240,234,216)
P=race.PALE
def label(d,xy,text,size=24,anchor='ma'): d.text(xy,text,font=font(size),fill=INK,anchor=anchor)

# 1 faces
S=8; W,H=44*S,46*S
cv=Image.new('RGBA',(190+2*W,44+2*H),BG); d=ImageDraw.Draw(cv)
for i,t in enumerate(['A','B']): label(d,(190+i*W+W//2,10),t)
for r,(k,h,name) in enumerate([('mordor',1803,'Mordor'),('uruk',1144,'Uruk-hai')]):
    label(d,(12,44+r*H+H//2),name,anchor='lm')
    for i,method in enumerate(['warp','sculpt']):
        cv.alpha_composite(face.gump(k,h,method).crop((69,44,113,90)).resize((W,H),Image.NEAREST),(190+i*W,44+r*H))
cv.convert('RGB').save(OUT+'1-caras.png')

# 2 bare bodies on the paperdoll
SHAPES=[('slim','Fina'),('human','Igual al humano'),('strong','Robusta'),('huge','Enorme')]
RACES=[('elf',P,'Elfo de Lorien'),('mordor',1803,'Orco de Mordor'),('uruk',1144,'Uruk-hai')]
def bare(k,h,shape):
    if k=='elf':
        g=race.elf_gump(h,shape); p=uo.gump(50000+891); g.alpha_composite(uo.gump_img(p,151,False)); return g
    return face.gump(k,h,'warp',shape)
S=2; W,H=150*S,200*S
cv=Image.new('RGBA',(5*W,44+3*(H+34)),BG); d=ImageDraw.Draw(cv)
for i,t in enumerate(['Humano (original)']+[s[1] for s in SHAPES]): label(d,(i*W+W//2,10),t)
for r,(k,h,name) in enumerate(RACES):
    y=44+r*(H+34)
    ims=[Image.fromarray(race.gump_body(0x3EA))]+[bare(k,h,s) for s,_ in SHAPES]
    for i,im in enumerate(ims):
        cv.alpha_composite(im.crop((20,40,170,240)).resize((W,H),Image.NEAREST),(i*W,y))
    label(d,(W+2*W,y+H+2),name)
cv.convert('RGB').save(OUT+'2-cuerpos-paperdoll.png')

# 3 bare bodies in game
S=3; W,H=88*S,76*S
cv=Image.new('RGBA',(5*W,44+3*(H+34)),BG); d=ImageDraw.Draw(cv)
for i,t in enumerate(['Humano (original)']+[s[1] for s in SHAPES]): label(d,(i*W+W//2,10),t,20)
def ingame(k,h,shape,dr,action='Stand',f=0):
    return race.sprite(k,h,[],dr,action,f,hair=(891,151) if k=='elf' else None,shape=shape)
for r,(k,h,name) in enumerate(RACES):
    y=44+r*(H+34)
    for i,(kk,hh,s) in enumerate([('human',0x3EA,'human')]+[(k,h,s) for s,_ in SHAPES]):
        for j,dr in enumerate((0,1)):
            cv.alpha_composite(ingame(kk,hh,s,dr).crop((18,16,62,92)).resize((44*S,H),Image.NEAREST),(i*W+j*44*S,y))
    label(d,(W+2*W,y+H+2),name)
cv.convert('RGB').save(OUT+'3-cuerpos-en-juego.png')

# 4 the same armour on three builds
S=3; W,H=150*S,200*S
cv=Image.new('RGBA',(3*W,44+2*H),BG); d=ImageDraw.Draw(cv)
for i,t in enumerate(['Igual al humano','Robusta','Enorme']): label(d,(i*W+W//2,10),'Uruk-hai: '+t)
for r,items in enumerate((LEATHER,PLATE)):
    for i,s in enumerate(['human','strong','huge']):
        im=race.dress_gump(face.gump('uruk',1144,'warp',s),items)
        cv.alpha_composite(im.crop((20,40,170,240)).resize((W,H),Image.NEAREST),(i*W,44+r*H))
cv.convert('RGB').save(OUT+'4-misma-armadura.png')

# 5 walking without clothes
S=4
G=[('human',0x3EA,'human','Humano'),('elf',P,'slim','Elfo fino'),('mordor',1803,'human','Mordor igual'),('uruk',1144,'strong','Uruk robusto'),('uruk',1144,'huge','Uruk enorme')]
frames=[]
for f in range(10):
    c=Image.new('RGBA',(5*56*S,84*S+30),BG); d=ImageDraw.Draw(c)
    for i,(k,h,s,t) in enumerate(G):
        c.alpha_composite(ingame(k,h,s,1,'WalkUnarmed',f).crop((12,12,68,96)).resize((56*S,84*S),Image.NEAREST),(i*56*S,0))
        label(d,(i*56*S+28*S,84*S+2),t,20)
    frames.append(c.convert('RGB').convert('P',palette=Image.ADAPTIVE,colors=255))
frames[0].save(OUT+'5-caminando-sin-ropa.gif',save_all=True,append_images=frames[1:],duration=100,loop=0,disposal=2)

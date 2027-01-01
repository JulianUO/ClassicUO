import outfits, race, uo
from PIL import Image, ImageDraw, ImageFont
NAMES=[('elf_lorien','Elfo de Lorien'),('elf_noldor','Elfo Noldor'),('elf_silvan','Elfo silvano'),('mordor','Orco de Mordor'),('uruk','Uruk-hai'),('moria','Orco de Moria')]
def font(s): return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',s)
# paperdolls
cv=Image.new('RGBA',(6*360,2*30+480),(86,90,76,255)); d=ImageDraw.Draw(cv)
for i,(n,label) in enumerate(NAMES):
    cv.alpha_composite(outfits.gump(n).crop((0,30,180,245)).resize((360,430),Image.NEAREST),(i*360,50))
    d.text((i*360+180,14),label,font=font(26),fill=(240,234,216),anchor='ma')
cv=cv.crop((0,0,6*360,490)); cv.convert('RGB').save('paperdolls.png')
# bare bodies with the head, next to the originals
bare=[('Humano (original)',race.gump_body(0x3EA)),('Elfo actual (original)',None),('Elfo nuevo',race.elf_gump(race.PALE)),('Orco de Mordor',race.orc_gump('mordor',1803)),('Uruk-hai',race.orc_gump('uruk',1144)),('Orco de Moria',race.orc_gump('moria',765))]
cv=Image.new('RGBA',(6*360,420),(86,90,76,255)); d=ImageDraw.Draw(cv)
for i,(label,im) in enumerate(bare):
    if im is None: im=uo.gump_img(uo.gump(0xE),0x3EA,True)
    else: im=Image.fromarray(im) if not isinstance(im,Image.Image) else im
    cv.alpha_composite(im.crop((61,40,121,100)).resize((360,360),Image.NEAREST),(i*360,50))
    d.text((i*360+180,14),label,font=font(26),fill=(240,234,216),anchor='ma')
cv.convert('RGB').save('cabezas.png')
# in game, 5 facings
S=3
a=Image.new('RGBA',(190+5*56*S,6*76*S),(86,90,76,255)); d=ImageDraw.Draw(a)
for r,(n,label) in enumerate(NAMES):
    d.text((10,r*76*S+100),label,font=font(20),fill=(240,234,216))
    for k in range(5):
        a.alpha_composite(outfits.sprite(n,k).crop((12,16,68,92)).resize((56*S,76*S),Image.NEAREST),(190+k*56*S,r*76*S))
a.convert('RGB').save('en-juego.png')
# walking
frames=[]
G=[('elf_lorien','Lorien'),('elf_noldor','Noldor'),('mordor','Mordor'),('mordor_helm','con casco orco'),('uruk','Uruk-hai'),('moria','Moria')]
for f in range(10):
    c=Image.new('RGBA',(6*64*S,84*S+26),(86,90,76,255)); d=ImageDraw.Draw(c)
    for i,(n,label) in enumerate(G):
        c.alpha_composite(outfits.sprite(n,1,'WalkArmed',f).crop((8,12,72,96)).resize((64*S,84*S),Image.NEAREST),(i*64*S,0))
        d.text((i*64*S+32*S,84*S+2),label,font=font(18),fill=(240,234,216),anchor='ma')
    frames.append(c.convert('P',palette=Image.ADAPTIVE,colors=255))
frames[0].save('caminando.gif',save_all=True,append_images=frames[1:],duration=100,loop=0,disposal=2)

import race, uo
from PIL import Image, ImageDraw
P=race.PALE
# (anim id, hue) in drawing order
OUT={
 'elf_lorien': dict(race='elf', skin=P, hair=(891,151), cloak=(468,1420), items=[(920,0x599),(941,0x45e),(907,0x597),(649,None)]),
 'elf_noldor': dict(race='elf', skin=P, hair=(893,1109), cloak=(468,1319), items=[(946,151),(941,1109),(947,151),(942,151),(945,151),(944,151),(618,None)]),
 'elf_silvan': dict(race='elf', skin=1002, hair=(891,1118), cloak=None, items=[(543,2207),(941,2413),(544,2207),(542,2207),(545,2207),(649,None)]),
 'mordor': dict(race='mordor', skin=1803, hair=None, cloak=None, items=[(522,2406),(477,1109),(523,2406),(521,2406),(524,2406),(525,2406),(615,None)]),
 'mordor_helm': dict(race='mordor', skin=1803, hair=None, cloak=None, items=[(549,2406),(477,1109),(550,2406),(548,2406),(973,2406),(615,None)]),
 'uruk': dict(race='uruk', skin=1144, hair=None, cloak=None, items=[(529,2306),(528,2306),(527,2306),(530,2306),(531,2306),(618,2306)]),
 'moria': dict(race='moria', skin=765, hair=None, cloak=None, items=[(555,2413),(556,2413),(554,2413),(557,2413),(653,2406)]),
}
def gump(name):
    o=OUT[name]
    base = race.elf_gump(o['skin']) if o['race']=='elf' else race.orc_gump(o['race'],o['skin'])
    if o['cloak']:
        g=uo.gump(50000+o['cloak'][0])
        if g is not None:
            # the cloak hangs behind the body
            c=uo.gump_img(g,o['cloak'][1],False); c.alpha_composite(base); base=c
    items=list(o['items'])
    weapons=[i for i in items if i[0] in (649,618,615,653)]
    items=[i for i in items if i not in weapons]
    if o['hair'] and not any(i[0] in (973,967,562) for i in items): items.append(o['hair'])
    return race.dress_gump(base, items+weapons)
HELMS=(973,967,562,564,563)
def sprite(name,d,action='Stand',frame=0):
    o=OUT[name]
    items=list(o['items'])
    if o['hair'] and not any(i[0] in HELMS for i in items):
        k=next((n for n,i in enumerate(items) if i[0] in (649,618,615,653)),len(items)); items.insert(k,o['hair'])
    if o['cloak']:
        if d<3: items=[o['cloak']]+items
        else: items=items+[o['cloak']]
    img=None
    if o['cloak'] and d<3:
        # cloak behind the body for the front facings
        frames=uo.equip(o['cloak'][0],race.GROUPS[action],d)
        back=uo.layer(race.ANIM_SIZE,race.ANIM_ORIGIN,frames[frame%len(frames)],o['cloak'][1],False)
        front=race.sprite(o['race'],o['skin'],items[1:],d,action,frame)
        back.alpha_composite(front); return back
    return race.sprite(o['race'],o['skin'],items,d,action,frame)

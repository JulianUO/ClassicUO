"""The install folder of a new mount: its animation, the tiledata record of the
mount item and the Sphere script. Copied inside the game folder and run with
Instalar.bat. The game's files are not modified: the installer works on the
copies in <game>\\uoa-armas that the client's files_override points to, which the
other installers share. Standard library only."""

import base64
import json
import shutil
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent / "montura"
WEARABLE, MOUNT_LAYER = 0x00400000, 25
TILE_RECORD = 41

SPHERE = """// {label}: generado por tools/uo-anim/pipeline/mount.py
// En el juego: .add {chardef}   (como GM, doble clic para montarlo)

[ITEMDEF 0{item:x}]
DEFNAME={itemdef}
NAME={label}
TYPE=t_eq_horse
LAYER=layer_horse
TDATA3={chardef}
WEIGHT=0

[CHARDEF 0{body:x}]
DEFNAME={chardef}
NAME={label}
ICON=i_pet_skeletalmount
SOUND=snd_monster_skletn1
CAN=MT_WALK|MT_RUN
DAM=8,13
ARMOR=50
DESIRES=r_graveyards,t_coin,t_gold
AVERSIONS=r_civilization,e_carnivores3
FOODTYPE=t_meat_raw
MAXFOOD=35
RESOURCES=1 i_ribs_raw, 2 i_hide
TAG.Barding.Diff=49.1
FOLLOWERSLOTS=1
DAMCOLD=50
TAG.SlayerGroup=UNDEAD
TEVENTS=e_horses
CATEGORY=Mounts
SUBSECTION=Wild
DESCRIPTION={label}

ON=@Create
   NPC=brain_animal
   FAME={{1500 1999}}
   KARMA={{-1500 -1999}}
   STR={{91 100}}
   MAXHITS={{41 50}}
   DEX={{46 60}}
   MAXSTAM={{46 60}}
   INT={{46 55}}
   MAXMANA={{46 55}}
   MAGICRESISTANCE={{95.0 100.0}}
   TACTICS={{45.0 55.0}}
   WRESTLING={{70.0 80.0}}
   RESPHYSICAL={{0 10}}
   RESCOLD={{90 95}}
   RESENERGY={{10 15}}
   RESFIRE=0
   RESPOISON=100

[DEFNAME mount_items_{slug}]
mount_0x{body:x} {itemdef}

[EOF]
"""


def tile_offset(item):
    """Where an item's record is in a tiledata.mul of client 7.0.9 or later."""
    return 512 * (4 + 32 * 30) + (item // 32) * (4 + 32 * TILE_RECORD) + 4 + (item % 32) * TILE_RECORD


def tile_record(body, label):
    """flags, weight, layer, count, animation, hue, light, height, name"""
    record = struct.pack("<QBBiHHHB", WEARABLE, 255, MOUNT_LAYER, 0, body, 0, 0, 1)
    return record + label.encode("latin1")[:19].ljust(20, b"\0")


def package(folder, animation, name, body, settings):
    item = int(settings["item"], 0)
    label = settings.get("name", name)
    slug = name.replace("-", "_")
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "sphere").mkdir(parents=True)
    shutil.copyfile(animation, folder / "anim.vd")
    manifest = {"name": label, "body": body, "item": item, "tileOffset": tile_offset(item),
                "tile": base64.b64encode(tile_record(body, label)).decode()}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    script = SPHERE.format(label=label, item=item, body=body, slug=slug, itemdef=f"i_mt_{slug}", chardef=f"c_{slug}")
    (folder / "sphere" / f"{slug}.scp").write_text(script, encoding="ascii", newline="\r\n")
    for file in ("instalar.ps1", "Instalar.bat", "desinstalar.ps1", "Desinstalar.bat"):
        text = (HERE / file).read_text(encoding="ascii")
        (folder / file).write_text(text, encoding="ascii", newline="\r\n")

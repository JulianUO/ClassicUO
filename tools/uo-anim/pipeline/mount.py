"""What a new mount is delivered as: a folder for <game>\\uoa-custom (the animation and
a manifest that adds it and the mount item; see docs/custom-content.md) and the Sphere
script. The game's files are not touched. Standard library only."""

import json
import shutil
from pathlib import Path

PIPELINE = Path(__file__).resolve().parent
MOUNT_LAYER = 25


def package(build, animation, creature_folder, name, body, settings):
    item = int(settings["item"], 0)
    label = settings.get("name", name)
    slug = name.replace("-", "_")

    folder = build / "uoa-custom" / name
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    shutil.copyfile(animation, folder / f"{name}.vd")
    manifest = {"animations": [{"body": body, "vd": f"{name}.vd"}],
                "items": [{"id": f"0x{item:04x}", "name": label, "flags": ["Wearable"], "weight": 255,
                           "layer": MOUNT_LAYER, "count": 0, "anim": body, "hue": 0, "light": 0, "height": 1}]}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    # Sphere needs to know it is an animal: one line in a file shared by every addition, so it is
    # printed to be added to what is there rather than written over it.
    print(f"     Add this line to <game>\\uoa-custom\\mobtypes.txt: {body} ANIMAL 0")

    # The creature's own sphere.scp if it has one (its stats and sounds), or the plain horse's.
    template = creature_folder / "sphere.scp"
    if not template.exists():
        template = PIPELINE / "mount_sphere.scp"
    script = template.read_text(encoding="ascii")
    for key, value in (("{label}", label), ("{item:x}", f"{item:x}"), ("{body:x}", f"{body:x}"), ("{slug}", slug),
                       ("{itemdef}", f"i_mt_{slug}"), ("{chardef}", f"c_{slug}")):
        script = script.replace(key, value)
    (build / "sphere").mkdir(exist_ok=True)
    (build / "sphere" / f"{slug}.scp").write_text(script, encoding="ascii", newline="\r\n")

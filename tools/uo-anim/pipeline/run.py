#!/usr/bin/env python3
"""From a creature's 3D model to its UO animation, in one command:

    python3 pipeline/run.py <creature folder> [--stand] [--uo <game folder>]

--stand bakes only the standing pose and build/compare.png, to be approved before the rest.
--uo overrides creature.json's "uo" (where the original to compare with and the fire come from).

The folder holds creature.json, the model (a static .glb, standing, as made from
the picture) and, once checked by hand, marks.json. Everything else is written to
<folder>/build. The same folder always gives the same bytes. Needs Python 3 and
the .NET 10 SDK; see pipeline/README.md.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

PIPELINE = Path(__file__).resolve().parent
TOOL = PIPELINE.parent
sys.path.insert(0, str(PIPELINE))

import glb
import libre
import marks as marks_page
import mount
import original as game
import rigging

SETTINGS = {"model": "model.glb", "family": "dragon", "turn": 0, "height": None, "without": [], "pose": None,
            "body": None, "uo": None, "fireArt": None, "fire": True, "style": "uo",
            "like": None, "likeFile": "anim", "original": None, "levels": None, "finish": {}, "mount": None,
            "replace": False, "name": None}


commented_json = libre.commented_json


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def uoanim(*args):
    dll = TOOL / "bin" / "Release" / "net10.0" / "uoanim.dll"
    sources = list(TOOL.glob("*.cs")) + [TOOL / "UoAnim.csproj"]
    if not dll.exists() or dll.stat().st_mtime < max(s.stat().st_mtime for s in sources):
        print("Building uoanim...")
        subprocess.run(["dotnet", "build", str(TOOL / "UoAnim.csproj"), "-c", "Release", "-v", "q", "--nologo"], check=True)
    result = subprocess.run(["dotnet", str(dll), *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(result.stderr.strip() or result.stdout.strip())
    return result.stdout


def sphere_script(build, folder, name, body, label):
    """The CHARDEF a new creature needs on the server: the folder's own sphere.scp, or a plain monster."""
    template = folder / "sphere.scp"
    if not template.exists():
        template = PIPELINE / "creature_sphere.scp"
    slug = name.replace("-", "_")
    script = template.read_text(encoding="utf-8")
    for key, value in (("{label}", label), ("{body:x}", f"{body:x}"), ("{chardef}", f"c_{slug}"), ("{slug}", slug)):
        script = script.replace(key, value)
    (build / "sphere").mkdir(exist_ok=True)
    (build / "sphere" / f"{slug}.scp").write_text(script, encoding="cp1252", newline="\r\n")


def main():
    args = sys.argv[1:]
    stand_only = "--stand" in args
    args = [a for a in args if a != "--stand"]
    uo = None
    if "--uo" in args:
        at = args.index("--uo")
        uo = args[at + 1] if at + 1 < len(args) else None
        del args[at:at + 2]
        if uo is None:
            raise SystemExit(__doc__)
    if len(args) != 1:
        raise SystemExit(__doc__)
    folder = Path(args[0]).resolve()
    build = folder / "build"
    build.mkdir(parents=True, exist_ok=True)
    given = commented_json(folder / "creature.json")
    unknown = set(given) - set(SETTINGS)
    if unknown:
        raise SystemExit(f"creature.json: unknown settings {', '.join(sorted(unknown))}")
    creature = {**SETTINGS, **given}
    name = re.sub(r"[^a-z0-9_-]+", "-", folder.name.lower()).strip("-") or "creature"

    family_file = PIPELINE / "families" / f"{creature['family']}.json"
    if not family_file.exists():
        raise SystemExit(f"No family \"{creature['family']}\". There is: {', '.join(f.stem for f in family_file.parent.glob('*.json'))}")
    family = commented_json(family_file)
    sys.path.insert(0, str((family_file.parent / family["rig"]).resolve()))
    import rig

    height = creature["height"] or family["height"]
    scale = height / family["height"]

    print("1/5  Model")
    # two ways to a model: a script in the folder that builds it, or a .glb from elsewhere
    script = folder / "model.py"
    if script.exists():
        subprocess.run([sys.executable, str(script), str(build)], check=True)
        model = build / "model.glb"
        primitives, look = glb.read(model)
        for p in primitives:  # already in place, at one unit for 34 pixels
            p["positions"] = [tuple(c * 34 for c in v) for v in p["positions"]]
    else:
        model = folder / creature["model"]
        if not model.exists():
            raise SystemExit(f"{folder.name} needs a {creature['model']} or a model.py")
        primitives, look = glb.read(model)
        rigging.normalize(primitives, creature["turn"], height, family["feetZ"] * scale)
    pose = creature["pose"] or ("rest" if script.exists() else "standing")
    points = [v for p in primitives for v in p["positions"]]

    print("2/5  Joints")
    marks_file = folder / "marks.json"
    if not marks_file.exists() and script.exists():
        marks_file = build / "marks.json"  # the script knows where it put its joints
    checked = marks_file.exists() and (marks_file.parent == folder or script.exists())
    if checked:
        marks = commented_json(marks_file)
    else:
        marks = rigging.guess(points, family)
        (build / "marks.json").write_text(json.dumps(marks, indent=1) + "\n")
    marks_page.page(build / "marks.html", name, points, marks, rig)
    missing = [n for n in family["joints_marked"] if rigging.editable(n) and n not in marks]
    if missing:
        raise SystemExit(f"marks.json lacks: {', '.join(missing)}")

    print("3/5  Skeleton and movements")
    rest = rigging.rest_joints(rig, marks, scale)
    if not rigging.keep(primitives, rig):
        rigging.skin(primitives, rig, rest, height, creature["without"])
    motion = commented_json((family_file.parent / family["motion"]).resolve())
    frames = rigging.retarget(rig, family, motion, rest, scale, standing=pose == "standing")
    order = list(rig.NODES)
    bones = [(n, order.index(rig.NODES[n][0]) if rig.NODES[n][0] else None, rest[n]) for n in order]
    for p in primitives:
        p["positions"] = [tuple(c / 34 for c in v) for v in p["positions"]]
    unit = lambda p: tuple(c / 34 for c in p)
    clips = {}
    for action, posed in frames.items():
        tracks = rigging.tracks(rig, posed)
        clips[action] = {i: (r, [unit(t) for t in moved] if moved else None) for i, (r, moved) in tracks.items()}
    # a run with --stand keeps its own files, so that it leaves a finished build alone
    stem = "stand" if stand_only else "rigged"
    if stand_only:
        clips = {"Stand": clips["Stand"]}
    glb.write(build / f"{stem}.glb", primitives, look, [(n, parent, unit(at)) for n, parent, at in bones], clips)

    print("4/5  Sprites")
    uo = uo or creature["uo"]
    uo = uo if uo and Path(uo).is_dir() else None
    # a creature is added under a number of its own unless it says it takes the place of one
    adds = not creature["replace"] and not creature["mount"]
    if adds and uo and creature["body"] is not None and family.get("type", "monster") == "monster":
        number = creature["body"]
        owner = libre.users(uo, name).get(number)
        problem = f"is taken ({owner})" if owner else None if number in libre.BODIES else \
            "is outside the numbers for new creatures, 1000 to 2047"
        if problem:
            raise SystemExit(f"creature.json: body {number} {problem}. See pipeline/libre.py, "
                             "or say \"replace\": true if it is meant to take the place of one")
    # what it is held against: as said, or the animal its family moves like, or the one it replaces
    like = next((b for b in (creature["like"], family.get("original"), creature["body"]) if b is not None), None)
    held = folder / creature["original"] if creature["original"] else None
    if held and not held.exists():
        raise SystemExit(f"creature.json: there is no {creature['original']}")
    if not held and like is not None:
        held = build / f"original-{creature['likeFile']}-{like}.vd"
        if not held.exists() and uo:
            uoanim("extract", "--uo", uo, "--body", like, "--file", creature["likeFile"], "-o", held)
        held = held if held.exists() else None
    previews = family.get("previews", {"walk": 0, "stand": 1, "cast": 12})
    finish = {**commented_json(PIPELINE / f"style_{creature['style']}.json"), **family.get("finish", {})}
    if held and "levels" not in family.get("finish", {}):
        finish["levels"] = game.levels(held, previews["stand"])  # as bright as the one it is held against
    finish.update(creature["finish"])
    if family.get("ramps"):  # colours taken from the game's own sprites, see the script
        script = (family_file.parent / family["ramps"]["script"]).resolve()
        for body in family["ramps"]["bodies"]:
            art = build / f"original-anim-{body}.vd"
            if not art.exists():
                if not uo:
                    raise SystemExit(f"The colours come from the game's body {body}: give \"uo\" or --uo")
                uoanim("extract", "--uo", uo, "--body", body, "-o", art)
        subprocess.run([sys.executable, str(script), str(build), str(build / "ramps.json")], check=True)
        used = {m["name"] for m in look["materials"]}
        finish["ramps"] = {k: v for k, v in commented_json(build / "ramps.json").items() if k in used}
    if creature["levels"]:
        finish["levels"] = creature["levels"]
    actions = {"Stand": family["actions"]["Stand"]} if stand_only else family["actions"]
    kind = family.get("type", "monster")
    spec = {"type": kind, "model": f"{stem}.glb", **finish,
            "actions": {a: {"frames": n, "loop": False, "inPlace": False} for a, n in actions.items()}}
    spec_file = build / ("stand.json" if stand_only else "spec.json")
    spec_file.write_text(json.dumps(spec, indent=1) + "\n")
    output = build / (f"{name}-stand.vd" if stand_only else f"{name}.vd")
    effects = []
    fire = family.get("fire") if creature["fire"] and not stand_only else None
    if fire:
        art = folder / creature["fireArt"] if creature["fireArt"] else build / f"body{fire['fromBody']}.vd"
        if not art.exists() and uo:
            uoanim("extract", "--uo", uo, "--body", fire["fromBody"], "-o", art)
        if art.exists():
            sys.path.insert(0, str(TOOL / "models" / "skeletal_dragon"))
            import fire as flame
            flame.write_fire(art, rest, frames[fire["action"]], build, scale)
            effects = ["--overlay", build / "fire_over.vd", "--underlay", build / "fire_under.vd"]
        else:
            print(f"     No fire: give \"uo\" (the game folder) or \"fireArt\" (body {fire['fromBody']} as .vd) in creature.json")
    uoanim("bake", spec_file, "-o", output, *effects)
    game.compare(output, previews["stand"], build / "compare.png", held)
    print(f"     {build / 'compare.png'}: " + ("the original, the new one, and the new one under the original's outline"
                                              if held else "the new one alone: give \"uo\" or \"original\" to set it beside the game's"))
    print(f"     brightness {game.levels(output, previews['stand'])}" + (f", the original {game.levels(held, previews['stand'])}" if held else ""))
    if stand_only:
        print("\nOnce the standing pose is approved, run again without --stand.")
        return
    for preview, action in previews.items():
        uoanim("sheet", output, "-o", build / f"{preview}.png", "--action", action, "--scale", 2)

    print("5/5  Package for uoa-custom")
    body = creature["body"]
    if creature["mount"]:
        if kind != "animal" or body is None or not 200 <= body < 2048:
            raise SystemExit("creature.json: a mount needs an animal family and a \"body\" below 2048 (new ones from 1000)")
        mount.package(build, output, folder, name, body, creature["mount"])
    elif body is None:
        print("     No package: give \"body\" in creature.json")
    else:
        package = build / "uoa-custom" / name
        package.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(output, package / f"{name}.vd")
        manifest = {"animations": [{"body": body, "vd": f"{name}.vd"}]}
        (package / "manifest.json").write_text(json.dumps(manifest) + "\n")
        if adds:
            sphere_script(build, folder, name, body, creature["name"] or name.replace("-", " "))

    report = [f"{'checked' if checked else 'GUESSED'} joints", f"model  {digest(model)}  {model.name}"]
    if checked:
        report.append(f"marks  {digest(marks_file)}  marks.json")
    report += [f"rigged {digest(build / 'rigged.glb')}  rigged.glb", f"output {digest(output)}  {output.name}"]
    (build / "report.txt").write_text("\n".join(report) + "\n")
    print(f"\nDone: {output}")
    if not checked:
        print("The joints are a first guess. Open build/marks.html, move them, save marks.json next to creature.json and run again.")


if __name__ == "__main__":
    main()

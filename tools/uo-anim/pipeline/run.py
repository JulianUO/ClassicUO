#!/usr/bin/env python3
"""From a creature's 3D model to its UO animation, in one command:

    python3 pipeline/run.py <creature folder>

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
import marks as marks_page
import mount
import rigging

SETTINGS = {"model": "model.glb", "family": "dragon", "turn": 0, "height": None, "without": [], "pose": None,
            "body": None, "file": "anim2", "uo": None, "fireArt": None, "fire": True, "style": "uo", "mount": None}


def commented_json(path):
    return json.loads(re.sub(r"(?m)^\s*//.*$", "", path.read_text(encoding="utf-8")))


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


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    folder = Path(sys.argv[1]).resolve()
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
    glb.write(build / "rigged.glb", primitives, look, [(n, parent, unit(at)) for n, parent, at in bones], clips)

    print("4/5  Sprites")
    style = commented_json(PIPELINE / f"style_{creature['style']}.json")
    kind = family.get("type", "monster")
    spec = {"type": kind, "model": "rigged.glb", **style, **family.get("finish", {}),
            "actions": {a: {"frames": n, "loop": False, "inPlace": False} for a, n in family["actions"].items()}}
    (build / "spec.json").write_text(json.dumps(spec, indent=1) + "\n")
    output = build / f"{name}.vd"
    effects = []
    fire = family.get("fire") if creature["fire"] else None
    if fire:
        art = folder / creature["fireArt"] if creature["fireArt"] else build / f"body{fire['fromBody']}.vd"
        if not art.exists() and creature["uo"]:
            uoanim("extract", "--uo", creature["uo"], "--body", fire["fromBody"], "-o", art)
        if art.exists():
            sys.path.insert(0, str(TOOL / "models" / "skeletal_dragon"))
            import fire as flame
            flame.write_fire(art, rest, frames[fire["action"]], build, scale)
            effects = ["--overlay", build / "fire_over.vd", "--underlay", build / "fire_under.vd"]
        else:
            print(f"     No fire: give \"uo\" (the game folder) or \"fireArt\" (body {fire['fromBody']} as .vd) in creature.json")
    uoanim("bake", build / "spec.json", "-o", output, *effects)
    for preview, action in family.get("previews", {"walk": 0, "stand": 1, "cast": 12}).items():
        uoanim("sheet", output, "-o", build / f"{preview}.png", "--action", action, "--scale", 2)

    print("5/5  Installer")
    body = creature["body"]
    if creature["mount"]:
        if kind != "animal" or body is None or not 200 <= body < 400:
            raise SystemExit("creature.json: a mount needs an animal family and a \"body\" from 200 to 399")
        mount.package(build / "instalar", output, name, body, creature["mount"])
    elif kind == "monster" and body is not None and 0 <= body < 200:
        package = build / "instalar"
        package.mkdir(exist_ok=True)
        shutil.copyfile(output, package / f"{name}.vd")
        script = (PIPELINE / "instalar.ps1.in").read_text(encoding="utf-8")
        for key, value in (("{NAME}", name), ("{BODY}", str(body)), ("{FILE}", creature["file"])):
            script = script.replace(key, value)
        (package / "instalar.ps1").write_text(script, encoding="utf-8-sig", newline="\r\n")
        (package / "Instalar.bat").write_text('@echo off\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"\npause\n',
                                              encoding="ascii", newline="\r\n")
    else:
        print("     No installer: give \"body\" (a monster below 200, or a \"mount\") in creature.json")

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

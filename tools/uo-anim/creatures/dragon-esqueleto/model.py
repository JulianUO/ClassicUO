"""The "by code" way: this script writes model.glb and marks.json into the folder it is given.

The model names the bone of every vertex, so the pipeline does not have to guess it.
For another creature, copy this folder and write its geometry here; the functions of
models/skeletal_dragon/build.py (tubes, balls, splines, membranes) can be reused."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "skeletal_dragon"))

import build
import poses
import rig

out = Path(sys.argv[1])
_, stand = poses.stands()
rest = rig.rest_positions(stand)
build.build({name: tuple(p) for name, p in stand.items()}, rest)
build.write_glb(out / "model.glb", rest, {name: list(build.triangles[name]) for name in build.MATERIALS}, {})
(out / "marks.json").write_text(json.dumps(stand) + "\n")

"""The skeletal horse, by code: writes model.glb and marks.json into the folder it is given."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "skeletal_horse"))

import build

build.model(Path(sys.argv[1]))

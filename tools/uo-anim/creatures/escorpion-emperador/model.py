import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "scorpion"))

import build

build.main(Path(sys.argv[1]), "emperador")

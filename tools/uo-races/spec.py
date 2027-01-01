"""Reads the race files (races/*.json)."""
import glob
import json
import os

import face
import race
import ramps

HERE = os.path.dirname(os.path.abspath(__file__))


def load(paths=()):
    """The races of the given files, or every one in races/. Each gets "table", its 32 skin colours."""
    specs = []
    for path in paths or sorted(glob.glob(os.path.join(HERE, "races", "*.json"))):
        with open(path, encoding="utf-8") as src:
            spec = json.load(src)
        spec["steps"] = ramps.sample(spec["ramp"], os.path.dirname(os.path.abspath(path)))
        spec["table"] = ramps.rgb8(spec["steps"])
        specs.append(spec)
    return specs


def paperdoll(spec, table):
    """The body gump with the given skin: race.GREY for the one to install, spec["table"] to look at it."""
    if spec["head"]["type"] == "elf":
        return race.elf_gump(table, spec["head"]["eyes"], spec["build"])
    return face.gump(spec["face"], table, spec["build"])

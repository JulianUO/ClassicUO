"""Download the CC0 Poly Haven maps listed in material_sources.json.

For each entry it saves <name>.jpg (colour), <name>_nor.jpg (normal, OpenGL)
and <name>_disp.jpg (height) at 1k into --out.

Usage:  python3 fetch_materials.py --out /path/to/ph
Uses curl: Poly Haven refuses Python's default user agent.
"""

import argparse
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))


def curl(url: str, dest: str | None = None) -> str:
    cmd = ["curl", "-s", "-L", url] + (["-o", dest] if dest else [])
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    src = json.load(open(os.path.join(HERE, "material_sources.json")))
    for name, v in src.items():
        files = json.loads(curl(f"https://api.polyhaven.com/files/{v['asset']}"))
        urls = {"": files["Diffuse"]["1k"]["jpg"]["url"],
                "_nor": files["nor_gl"]["1k"]["jpg"]["url"],
                "_disp": files["Displacement"]["1k"]["jpg"]["url"]}
        for suffix, url in urls.items():
            curl(url, os.path.join(args.out, f"{name}{suffix}.jpg"))
        v["diffuse_url"], v["normal_url"], v["height_url"] = urls[""], urls["_nor"], urls["_disp"]
        v.pop("url", None)
        print(name, v["asset"])
    json.dump(src, open(os.path.join(args.out, "sources.json"), "w"), indent=1)


if __name__ == "__main__":
    main()

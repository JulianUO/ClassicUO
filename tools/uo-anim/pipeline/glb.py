"""Reads the meshes of a glTF binary and writes them back with a skeleton and its
animations. Only what uoanim draws is kept: positions, normals, UVs, vertex
colours, materials and textures. Standard library only."""

import json
import math
import struct

TYPES = {5120: ("b", 127.0), 5121: ("B", 255.0), 5122: ("h", 32767.0), 5123: ("H", 65535.0), 5125: ("I", 1.0), 5126: ("f", 1.0)}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
UNREADABLE = ("KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu")


def read(path):
    """(primitives, look): each primitive in world space; look = materials, textures and images."""
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise SystemExit(f"{path.name} is not a .glb file")
    length = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + length])
    binary = data[28 + length:]
    blocked = [e for e in gltf.get("extensionsRequired", []) + gltf.get("extensionsUsed", []) if e in UNREADABLE]
    if blocked:
        raise SystemExit(f"{path.name} uses {', '.join(blocked)}. Export it again without compression and with PNG or JPEG textures.")

    def values(index):
        a = gltf["accessors"][index]
        view = gltf["bufferViews"][a["bufferView"]]
        code, full = TYPES[a["componentType"]]
        width = WIDTHS[a["type"]]
        size = struct.calcsize(code) * width
        stride = view.get("byteStride", size)
        at = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        rows = [struct.unpack_from(f"<{width}{code}", binary, at + i * stride) for i in range(a["count"])]
        if a.get("normalized"):
            rows = [tuple(v / full for v in row) for row in rows]
        return rows

    nodes = gltf.get("nodes", [])
    parent = {child: i for i, n in enumerate(nodes) for child in n.get("children", [])}

    def local(node):
        if "matrix" in node:
            m = node["matrix"]
            return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        s, t = node.get("scale", (1, 1, 1)), node.get("translation", (0, 0, 0))
        r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
             [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
             [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        return [[r[i][j] * s[j] for j in range(3)] + [t[i]] for i in range(3)] + [[0, 0, 0, 1]]

    def world(i):
        m = local(nodes[i])
        while i in parent:
            i = parent[i]
            p = local(nodes[i])
            m = [[sum(p[r][k] * m[k][c] for k in range(4)) for c in range(4)] for r in range(4)]
        return m

    primitives = []
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        # a skinned mesh is already given in the pose it was bound in
        m = None if "skin" in node else world(i)
        for p in gltf["meshes"][node["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            attributes = p["attributes"]
            positions = values(attributes["POSITION"])
            bound = None  # bones chosen by whoever made the model, by name
            if "skin" in node and "JOINTS_0" in attributes and "WEIGHTS_0" in attributes:
                names = [nodes[j].get("name") for j in gltf["skins"][node["skin"]]["joints"]]
                bound = [{names[j]: w for j, w in zip(js, ws) if w > 0}
                         for js, ws in zip(values(attributes["JOINTS_0"]), values(attributes["WEIGHTS_0"]))]
            normals = values(attributes["NORMAL"]) if "NORMAL" in attributes else None
            if m is not None:
                positions = [tuple(m[r][0] * x + m[r][1] * y + m[r][2] * z + m[r][3] for r in range(3)) for x, y, z in positions]
                if normals:
                    # the cofactor matrix turns normals right under any scale
                    c = [[m[(r + 1) % 3][(k + 1) % 3] * m[(r + 2) % 3][(k + 2) % 3]
                          - m[(r + 1) % 3][(k + 2) % 3] * m[(r + 2) % 3][(k + 1) % 3] for k in range(3)] for r in range(3)]
                    normals = [unit(tuple(c[r][0] * x + c[r][1] * y + c[r][2] * z for r in range(3))) for x, y, z in normals]
            indices = [v for (v,) in values(p["indices"])] if "indices" in p else list(range(len(positions)))
            primitives.append({
                "positions": positions, "normals": normals or flat_normals(positions, indices), "indices": indices,
                "uvs": values(attributes["TEXCOORD_0"]) if "TEXCOORD_0" in attributes else None,
                "colors": values(attributes["COLOR_0"]) if "COLOR_0" in attributes else None,
                "material": p.get("material"), "bound": bound,
            })
    if not primitives:
        raise SystemExit(f"{path.name} has no triangle meshes")

    images = []
    for image in gltf.get("images", []):
        if "bufferView" not in image:
            raise SystemExit(f"{path.name} keeps its textures in separate files. Export it as a single .glb.")
        view = gltf["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        images.append((image.get("mimeType", "image/png"), binary[start:start + view["byteLength"]]))
    # point textures straight at their image: uoanim reads WebP without the extension
    textures = [dict(t) for t in gltf.get("textures", [])]
    for t in textures:
        webp = t.get("extensions", {}).pop("EXT_texture_webp", None)
        if webp:
            t["source"] = webp["source"]
            t.pop("extensions")
    look = {"materials": gltf.get("materials", []), "textures": textures,
            "samplers": gltf.get("samplers", []), "images": images}
    return primitives, look


def unit(v):
    length = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / length for c in v)


def flat_normals(positions, indices):
    total = [[0.0, 0.0, 0.0] for _ in positions]
    for i in range(0, len(indices) - 2, 3):
        a, b, c = (positions[indices[i + k]] for k in range(3))
        u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        for k in range(3):
            for axis in range(3):
                total[indices[i + k]][axis] += n[axis]
    return [unit(n) for n in total]


def write(path, primitives, look, bones, animations):
    """bones: [(name, parent index or None, position)] with no rotation at rest; each primitive
    has "joints" and "weights". animations: {name: {bone index: (rotations, translations or None)}},
    one key per second."""
    buffer = bytearray()
    views, accessors = [], []

    def view(data):
        views.append({"buffer": 0, "byteOffset": len(buffer), "byteLength": len(data)})
        buffer.extend(data)
        buffer.extend(b"\0" * (-len(buffer) % 4))
        return len(views) - 1

    def accessor(rows, kind, component=5126, bounds=False):
        code = TYPES[component][0]
        width = WIDTHS[kind]
        flat = [v for row in rows for v in row]
        a = {"bufferView": view(struct.pack(f"<{len(flat)}{code}", *flat)), "componentType": component,
             "count": len(rows), "type": kind}
        if bounds:
            a["min"] = [min(r[i] for r in rows) for i in range(width)]
            a["max"] = [max(r[i] for r in rows) for i in range(width)]
        accessors.append(a)
        return len(accessors) - 1

    written = []
    for p in primitives:
        attributes = {"POSITION": accessor(p["positions"], "VEC3", bounds=True), "NORMAL": accessor(p["normals"], "VEC3"),
                      "JOINTS_0": accessor(p["joints"], "VEC4", 5121), "WEIGHTS_0": accessor(p["weights"], "VEC4")}
        if p["uvs"]:
            attributes["TEXCOORD_0"] = accessor(p["uvs"], "VEC2")
        if p["colors"]:
            attributes["COLOR_0"] = accessor(p["colors"], "VEC3" if len(p["colors"][0]) == 3 else "VEC4")
        primitive = {"attributes": attributes, "indices": accessor([(i,) for i in p["indices"]], "SCALAR", 5125)}
        if p["material"] is not None:
            primitive["material"] = p["material"]
        written.append(primitive)

    nodes = []
    for name, parent, position in bones:
        origin = bones[parent][2] if parent is not None else (0, 0, 0)
        nodes.append({"name": name, "translation": [position[i] - origin[i] for i in range(3)]})
    for index, (_, parent, _) in enumerate(bones):
        if parent is not None:
            nodes[parent].setdefault("children", []).append(index)
    nodes.append({"name": "creature", "mesh": 0, "skin": 0})
    inverse = [(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1) for _, _, (x, y, z) in bones]

    clips = []
    for name, tracks in animations.items():
        count = len(next(iter(tracks.values()))[0])
        time = accessor([(float(t),) for t in range(count)], "SCALAR", bounds=True)
        samplers, channels = [], []
        for bone, (rotations, translations) in tracks.items():
            for target, rows, kind in (("rotation", rotations, "VEC4"), ("translation", translations, "VEC3")):
                if rows:
                    samplers.append({"input": time, "output": accessor(rows, kind), "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": bone, "path": target}})
        clips.append({"name": name, "samplers": samplers, "channels": channels})

    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim pipeline"},
        "scene": 0, "scenes": [{"nodes": [0, len(bones)]}],
        "nodes": nodes, "meshes": [{"name": "creature", "primitives": written}],
        "skins": [{"joints": list(range(len(bones))), "inverseBindMatrices": accessor(inverse, "MAT4")}],
        "animations": clips,
    }
    images = [{"bufferView": view(data), "mimeType": mime} for mime, data in look["images"]]
    for key, value in (("materials", look["materials"]), ("textures", look["textures"]),
                       ("samplers", look["samplers"]), ("images", images)):
        if value:
            gltf[key] = value
    gltf.update({"accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buffer)}]})
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)

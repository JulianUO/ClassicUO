# UO terrain export

Turns a facet's land (no statics) into engine-neutral files for the 3D rebuild,
plus a small browser viewer to check the result.

Needs Python 3.10+ with `numpy` and `Pillow`.

```
python3 export_terrain.py --uo "C:/Games/Ascension UO" --facet 0 \
    --region 1220,1390,512,512 --out out/britain
```

- `--region x,y,w,h` in cells. Leave it out for the whole facet.
- `--diffs` applies `mapdifl/mapdif`. Off by default: Ascension's `map0.mul`
  is already the complete map, and the stock diffs would overwrite about 48,700
  cells of it outside Britain.

## What it writes

| File | Contents |
| --- | --- |
| `heightmap_r16.png` | 16-bit heights, one vertex per cell, `(z + 128) * 256` |
| `tile_ids_r16.png` | 16-bit land tile id per cell |
| `atlas.png` | each land tile's 44x44 art diamond un-rotated into a top-down square |
| `atlas_texmap.png` | the same slots from tiledata texmaps |
| `tiles.csv` | per tile id: name, texmap, wet, impassable, atlas slot, cell count |
| `manifest.json` | sizes, origin, scale, encodings, source |
| `viewer_data.*`, `viewer_tiles.json` | compact data for the browser viewer |
| `preview_facet.png` | whole facet in radar colours, 1/4 scale |

## Conventions

- Tile `(x, y)` takes its four corners from cells `(x, y)`, `(x+1, y)`,
  `(x+1, y+1)`, `(x, y+1)`, the same as the client's stretched land.
- Scale: 1 cell = 1.5 m, 1 z = 0.15 m (a 20 z wall is 3 m).
- Map file layout: 8x8 blocks, block index `bx * (height / 8) + by`,
  cell `(u16 tile id, s8 z)`.

## Viewer

`viewer/index.html` loads the export files from its own folder
(three.js from jsDelivr). Copy the outputs next to it, together with `viewer/js/`, and serve the folder.

One module per part, so changes to one part stay in one file:

| File in `viewer/js/` | Part |
| --- | --- |
| `main.js`, `camera.js`, `projection.js`, `data.js`, `util.js` | wiring, camera, loading |
| `terrain.js`, `heights.js` | ground material, mesh and heights |
| `water.js` | water |
| `statics.js` | sprites |
| `volumes.js` | statics as 3D volumes |
| `light.js`, `mood.js` | sun, lamps, shadows, colour of each area |

## Whole facet for Unreal

```
python3 classify_tiles.py --uo "C:/Games/Ascension UO" --facet 0 --out out/classes
python3 export_facet_tiles.py --uo "C:/Games/Ascension UO" --facet 0 \
    --classes out/classes/tile_classes.csv --out out/felucca
```

Writes 8 x 5 tiles of 1009 x 1009 vertices (`felucca_x<i>_y<j>.png`) for
heights, tile ids and one weight map per terrain layer, named for World
Partition's tiled landscape import. Unreal scale: X/Y 150, Z 7.5
(see `facet_manifest.json`).

## Camera

The view starts as the classic UO projection: a cell moves 22 px across
and 22 px down per step in x or y, and each z lifts it 4 px. Turning (Q / E,
the buttons, right-drag or a two-finger twist) rotates the world about the
vertical axis through the ground at the centre of the screen and then applies
that same projection, so 0 degrees is exactly what the client draws.
`?rot=90` in the address opens the view already turned.

## Statics (viewer only)

```
python3 export_statics.py --uo "C:/Games/Ascension UO" --facet 0 \
    --region 1220,1390,512,512 --out out/britain
```

Packs each static's original art into 2048 px pages and writes positions.
The viewer's "Draw statics" checkbox draws them as screen-facing sprites,
anchored where ChunkMesh.cs anchors them. Hues are not applied yet.

HD statics: add `--hd <folder> --hd-scale 8` with the sprites written by
`tools/static-hd` (e.g. `out/bank/relief`). Graphics that have an HD sprite use it;
the rest keep the original art. The viewer draws HD sprites at their original size
with smooth filtering and mipmaps, the others stay crisp. The normal/height maps
from the `relief` style are not used by the viewer yet.
It also writes `lights.json`: torches, sconces, braziers and fires, which light
the ground at night.

## Materials, transitions and cliffs (Modern)

`fetch_materials.py` downloads the CC0 Poly Haven colour, normal and height maps listed in
`material_sources.json`; `export_terrain.py --materials <folder>` packs them as
`materials.jpg` (colour) and `materials_normal.png` (R, G = normal, B = height), one layer per
terrain plus three cliff walls (earth, sand, rock). `manifest.json` lists the layers, each one's
size, parallax and cliff wall, and a `seasons` table that says which layer a terrain uses, so a
season or an area is a different table and no shader change.

- Where two terrains meet, one overlaps the other outright. The winner is the one with the best
  coverage, priority and surface height, so the border follows the stones, roots and grass of the
  material on top. A lit lip and a cast shadow give the top layer thickness; water gets a foam line.
- Photos are hex-tiled (three shifted copies blended, contrast restored), so no repeat shows.
- Steep faces use the wall material projected sideways. Grass-like terrains hang blades of grass
  over the top edge, measured in metres below the lip.
- The Types view colours every sector by its terrain, hatches the cliff faces and outlines each
  overlap. Click a terrain in its legend to isolate it.

`export_catalog.py` writes the tile catalog (`catalog/index.html` is the page): every land tile
used on the facet, its art, decoded corner terrains, and UO's texmap beside the material used.

## Lighting (Modern)

Modern lights the ground in linear light: each photo's normal map
(`materials_normal.png`) on top of the terrain's own slope, ambient occlusion
and terrain shadows worked out from the original heights, then a filmic tone
curve. The "Time of day" slider moves the sun east to west and swaps it for a
cool moon at night, when the torches come on. Tile art and Texmaps keep the
client's look and are only tinted for the time of day.

## Statics as volumes

```
python3 export_statics.py --uo "C:/Games/Ascension UO" --facet 0 --region 1220,1390,512,512 --out out/britain
python3 export_volumes.py --uo "C:/Games/Ascension UO" --facet 0 --region 1220,1390,512,512 --out out/britain
```

`export_volumes.py` measures every static graphic: it fits the geometry whose classic projection
covers the art, choosing the family from tiledata (walls as slabs or L corners, roofs as sloped
pieces, stairs as steps, tables on legs, floors flat, props as boxes). It writes `volumes.csv`
(width, depth, height in metres and a fit score) and `volumes.json`:

```
{"format": "uo-volumes/1", "cell_m": 1.5, "z_m": 0.15,
 "graphics": {"<id>": {"name", "family", "confidence", "box": [x0,y0,z0,x1,y1,z1], "size_m": [w,d,h],
                       "parts": [[x0,y0,z0,x1,y1,z1], ...], "roof"?: {...}, "billboard"?: true}}}
```

x and y are cells inside the static's tile (0,0 = vertex (x, y), 1,1 = vertex (x+1, y+1)); z is in
UO units above the static's z. In the viewer's world: X = (x + bx) * 1.5, Y = (z + bz) * 0.15,
Z = (y + by) * 1.5.

`viewer/js/volumes.js` builds the meshes and colours each face by projecting the art back onto it.
The faces the classic art never shows mirror the opposite face. Trees, plants and irregular things
keep flat art that turns with the camera inside their measured volume.

## Regional mood

`viewer/felucca_moods.json` says which mood each area of Felucca has (brighter,
warmer cities; darker graveyards, marshes and dungeons), in map cells, so any
renderer can use it. A mood is a grade over the finished picture: exposure,
saturation, contrast, tint, shadow colour, ground mist, lamp strength and edge
darkness. `viewer/js/mood.js` applies it by world position; later regions in the
file paint over earlier ones and borders fade over `feather` cells.

```
python3 bake_moods.py --out out/moods [--step 4] [--preview overview.png]
```

writes the same moods as facet textures for another engine and, with an
overview picture of the facet, a map to review them.

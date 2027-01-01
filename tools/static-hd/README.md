# UO statics → HD

Repeatable pipeline that takes the classic 44-px-wide static art (`art.mul`) and
produces an HD version in several styles, so the viewer can zoom in without the art
turning into big pixels. Not a one-off conversion: point it at any region of any facet
and it finds the statics, restyles them and renders the check images.

Needs Python 3.10+, `numpy` and `Pillow`. No GPU, no model downloads.

```
python static_hd.py run --uo "C:/Games/Ascension UO" --region 1425,1680,18,14 \
    --scale 8 --styles crisp,painted,relief --out out/bank \
    --zoom 1432,1689,10,6 --sheet-ids 0x34,0x33,0x37,0x29b9,0x51a
```

* `--region x,y,w,h` cells of the facet to scan (the Britain bank is `1425,1680,18,14`).
* `--scale` HD factor (default 8 → a 44 px tile becomes 352 px). 4 and 16 work too.
* `--only 0x34,0x51a` restyle only some graphics (good for tuning a style).
* `preview` (same options, no `--only`) re-renders previews from files already on disk.

## What it writes

```
out/bank/manifest.json            graphics found, kind, source/HD size, style descriptions
out/bank/src/<id>.png             original art
out/bank/<style>/<id>.png         HD sprite, RGBA, exactly --scale x the source canvas
out/bank/relief/<id>_n.png        normal map   (styles with maps: true)
out/bank/relief/<id>_h.png        height map
out/bank/preview_{orig,crisp,painted,relief}.png   whole region
out/bank/zoom_*.png               close-up at full HD resolution
out/bank/sheet_N.png              sprite-by-sprite comparison
```

Because an HD sprite is the source canvas × scale, **anchors, offsets and draw order
are the classic ones multiplied by the scale**. In the viewer that means replacing a
sprite page's PNG and multiplying its UVs/size by the scale; nothing else moves.

## How it works (`hd_engine.py`)

1. **Classify** each sprite from its alpha: `floor` (a 44×44 diamond), `wall` (bottom
   edge made of exact 45° segments) or `generic` (tables, signs, trees...).
2. **Rectify.** Floors are un-projected into a top-down square; wall faces are
   un-sheared column by column (an integer shift, lossless). The 1 px staircases of the
   iso art become straight courses and joints. Generic sprites stay in screen space.
3. **Split** into a clean base (bilateral filter) and a detail residual.
4. **Upscale** the base with bicubic, pre-blur, then an Osher–Rudin *shock filter* so
   edges come back hard and smooth, with UO's own colours.
5. **Style** (see below): add detail, grain, bevel light from a height map, cel bands,
   ink, toning. Saturated pixels (stained glass) are protected from the lighting.
6. **Re-project** to the iso view at full resolution (45° lines are exact now) and
   build the alpha at high resolution. Floor rims are re-drawn as straight bands.
7. Wall caps (the thin top surface) are blended in from a screen-space pass so they
   don't inherit the face's shear.

Everything is deterministic (the grain is seeded by graphic id).

## Styles (`STYLES` in `hd_engine.py`)

| Key | Look |
| --- | --- |
| `crisp` | A · UO as it is, with hard clean edges at any zoom. Original colours. |
| `painted` | B · Illustrated: flat bricks, cel-shaded light bands, ink in the joints, cool shadows / warm lights. |
| `relief` | C · Stone with volume: bevel, joint occlusion, fine generated grain. Also writes height + normal maps for shader lighting. |

A new style is a `Style(...)` entry; the knobs are documented on the dataclass.

## Limits

* Each sprite is processed on its own with replicated edges, so neighbouring wall
  pieces can differ by a hair at the 22 px seams (not visible in the previews).
* Wall corners (`0x33`) and end faces are rectified per 45° segment; very small
  segments (the 5 px wall end) get less detail.
* Nothing here restyles land tiles; the preview styles them on demand only to have
  something under the statics.

## AI variant (`ai_upscale.py`)

Same inputs and outputs, but the upscaling is a neural net (Real-ESRGAN, two 4x passes
resampled to 8x) instead of `hd_engine`. Needs `torch` and the weights from the
Real-ESRGAN releases (`RealESRGAN_x4plus_anime_6B.pth`, `RealESRGAN_x4plus.pth`).

```
python ai_upscale.py --src out/bank/src --weights RealESRGAN_x4plus_anime_6B.pth --blocks 6 --out out/bank/ai_anime
python ai_upscale.py --src out/bank/src --weights RealESRGAN_x4plus.pth --blocks 23 --out out/bank/ai_plus
```

Runs on a 4-core CPU in about 1 min (anime) / 3 min (x4plus) for the bank. Trade-offs vs
the classic pipeline: richer, more illustrated detail, but colours drift (browner), each
sprite is hallucinated on its own so wall pieces and floor tiles do not tile seamlessly,
and there are no height/normal maps.

## Style D "grim" (`grim_hybrid.py`)

Gritty, dark hand-painted look (Diablo 3 mood). Takes colour and structure from the
`relief` sprites, the fine grit from the high frequencies of the AI x4plus result, then
grades it (desaturate, S-curve, dirty shadows, edge wear). Keeps UO's colours and tiling,
and avoids the cartoon look of the raw AI output.

```
python grim_hybrid.py --base out/bank/relief --detail out/bank/ai_plus --out out/bank/grim \
    --src out/bank/src --weights RealESRGAN_x4plus.pth --grout 0.55
python export_statics.py ... --hd out/bank/grim
```

* Wood (door posts, beams) is detected by colour and redrawn with a brown ramp, long grain, pores and dark edges.
* Floor/roof diamonds (with `--src` + `--weights`): the tile is un-projected to a top-down square, mirrored at the edges (no seams),
  upscaled twice by the net on a 3x3 mosaic, colour-matched to the original and laid over the whole tile.
  `--grout` sets how much of the original dark grout stays (0 = texture edge to edge; 0.85 recommended). The fill is matte:
  denoised before the net, one 4x pass, bright flecks clamped, soft bevel (light upper-left, dark lower-right). About 3 min for the bank on CPU.

## Using the sprites in the client (`to_customart.py`)

The 2D client loads PNG overrides from `Data/Client/CustomArt` (or `<UO folder>/CustomArt`).
The world zooms to 2x at most, so downscale before copying:

```
python to_customart.py out/bank/grim out/client --from-scale 8 --to-scale 2
```

Then copy `out/client/CustomArt` next to the client's `Data/Client` or into the UO folder.
The sprites are derived from UO's art, so they are not committed here.

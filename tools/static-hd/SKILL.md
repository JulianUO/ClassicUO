---
name: uo-static-hd
description: Upscale and restyle classic UO static art (walls, floors, roofs, windows, doors) to HD in several styles with tools/static-hd, review the result and tune it.
---

# UO statics → HD

Use when asked to make UO statics (art.mul sprites) look good at high zoom, for a region
(e.g. a town building) or a set of graphic ids, or to add/tune a style.

## Steps
1. **Get the data.** Need `art.mul`, `artidx.mul`, `tiledata.mul`, `map<N>.mul`, `statics<N>.mul`,
   `staidx<N>.mul`, `texmaps.mul`, `texidx.mul` (stage them from the user's UO folder if running remotely).
2. **Find the region.** Render a classic preview of a generous area, pick the building, note its
   cell rectangle `x,y,w,h` (the Britain bank is `1425,1680,18,14`).
3. **Run** `python tools/static-hd/static_hd.py run --uo <dir> --region x,y,w,h --scale 8 --out <out> --zoom <x,y,w,h> --sheet-ids <ids>`.
   Use `--only 0x34,0x51a` while tuning.
4. **Review like a person.** Open `comparison_zoom.png`/`zoom_*.png` and `sheet_*.png`. Check, per style:
   straight 45° mortar/grout; no jagged cap along wall tops; no visible seam every 22 px along a wall;
   stained glass keeps its colours; paver rims straight and dark enough; tiles meet without gaps.
5. **Tune** the `Style(...)` knobs in `hd_engine.py` (preblur = roundness, shock_* = edge hardness,
   detail_keep/grain = texture, bevel/ao/cel = lighting, ink, posterize) or add a new style; re-run with `--only`.
   Never judge from a single sprite: judge on the composed zoom.
6. **Deliver** to the project folder (`/mnt/project-files/statics/<name>/`), attach the comparison + sheets.
   Commit code only; generated art derived from game files stays out of git.

## Notes
- HD sprite = source canvas × scale: anchors, offsets and draw order are the classic ones × scale.
- Sprites are classified `floor` / `wall` / `generic`; new shapes (roofs with other slopes, stairs) fall back
  to `generic` (screen space, stair-steps stay softer) until a rectifier is added for them.
- Deterministic: grain is seeded by graphic id, so reruns reproduce the same files.

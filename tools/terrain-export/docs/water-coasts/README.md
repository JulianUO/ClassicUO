# Coasts and water

Why the old shores looked bad: the water was painted onto the terrain per cell. That gave ghost walls on
slopes, cell-aligned stair-step edges, ragged sand/grass cliffs and dark halos.

Now water is real geometry (`viewer/js/water.js`):

* The open sea has a bed: `export_water.py` writes `water_bed.png` (R = z to subtract, up to 16 z with the
  distance from the coast) and `data.js` applies it when loading (`carveBed`).
* One flat quad per water cell at its own level (`water_cells.png`, alpha = z + 128), plus 2 rings of dry
  cells where the ground reaches the level, so the surface meets the bank inside the cell.
* The shader uses real depth (level minus the terrain shown, height scale and smoothing included).
  Colour, clarity, foam and the waterline follow it, and nothing depends on the camera.
* The ground under water is drawn as `seabed` (one line in `terrain.js`, `uWaterStyle == 1`).
* "Custom water" off falls back to the plain ground-shader water.

`shore_report.py` inventories every shore edge (water kind x class under water x bank class x relief).
Britain: 108 combinations, 4,819 edges, in `shore_inventory.csv`. `before-after-*.jpg` show the 24 most
frequent ones (cells x, y are region-relative, listed in the csv); `rotated-views.jpg` shows 4 of them at
45, 135 and 225 degrees.

Not done yet: water statics still draw their sprites on top when "Draw statics" is on
(`export_statics.py` should skip `export_water.is_water_static`); the Unreal export does not carve the bed;
steps between neighbouring water levels (lake against river) have no skirt.

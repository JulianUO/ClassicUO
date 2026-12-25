// Everything read from the export files before the scene is built. Owner: camera / integration thread.
import { $, loadImageRGBA } from './util.js';
import { carveBed } from './water.js';

export async function loadData() {
  const [buf, tiles, artImg, texImg, manifest] = await Promise.all([
    fetch('viewer_data.json').then(r => r.json()).then(j => Uint8Array.from(atob(j.base64), c => c.charCodeAt(0)).buffer),
    fetch('viewer_tiles.json').then(r => r.json()),
    loadImageRGBA('atlas.png'),
    loadImageRGBA('atlas_texmap.png'),
    fetch('manifest.json').then(r => r.json()),
  ]);
  const [matImg, vclassImg, norImg, lightList, catalog] = await Promise.all([
    loadImageRGBA(manifest.blend.materials.file), loadImageRGBA('vertex_class.png'),
    loadImageRGBA(manifest.blend.materials.normals),
    fetch('lights.json').then(r => r.ok ? r.json() : { lights: [] }).then(j => j.lights).catch(() => []),
    fetch('viewer_catalog.json').then(r => r.ok ? r.json() : []).catch(() => []),
  ]);

  // Custom water (port of the client's Water.fx): per-cell water mask plus per-corner shore, clear-water and shadow fields.
  const [waterFieldImg, waterCellsImg, waterBedImg] = await Promise.all([
    loadImageRGBA('water_field.png').catch(() => null), loadImageRGBA('water_cells.png').catch(() => null),
    loadImageRGBA('water_bed.png').catch(() => null),
  ]);

  const dv = new DataView(buf);
  const W = dv.getUint32(4, true), H = dv.getUint32(8, true);
  const nSlots = dv.getUint32(12, true), cols = dv.getUint32(16, true);
  const cellM = dv.getFloat32(20, true), zM = dv.getFloat32(24, true);
  let off = 28;
  const VW = W + 1, VH = H + 1;
  const zRaw = new Int8Array(buf.slice(off, off + VW * VH)); off += VW * VH;
  // The open sea gets a real bed: its vertices go down with the distance from the coast.
  if (waterCellsImg) carveBed(zRaw, waterBedImg, VW, VH);
  const slots = new Uint16Array(buf.slice(off, off + W * H * 2)); off += W * H * 2;

  const R = manifest.region;
  $('regionline').textContent = `Cells ${R.x}–${R.x + R.w}, ${R.y}–${R.y + R.h} · 1 cell = ${cellM} m · land only`;

  return {
    manifest, R, W, H, VW, VH, nSlots, cols, cellM, zM, zRaw, slots, tiles, catalog, lightList,
    artImg, texImg, matImg, vclassImg, norImg, waterFieldImg, waterCellsImg,
  };
}

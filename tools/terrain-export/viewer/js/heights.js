// Terrain mesh and heights: original corners, optionally rounded. Owner: terrain thread.
import * as THREE from 'three';

export function createHeights({ W, H, VW, VH, cellM, zM, zRaw }) {
  // Smooth heights: like the client's 9-edge tweak, every tile is split 3 x 3 and the
  // new points follow a Catmull-Rom curve THROUGH the original corner heights, so every
  // bump, cliff and coastline from the map stays exactly where it was, only rounded.
  const SUB = 4;
  let smoothGeo = null, zFine = null;
  function catmull(p0, p1, p2, p3, t) {
    return 0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t);
  }
  function buildSmooth() {
    const SW = W * SUB + 1, SH = H * SUB + 1;
    const zAt = (x, y) => zRaw[Math.min(VH - 1, Math.max(0, y)) * VW + Math.min(VW - 1, Math.max(0, x))];
    const rows = new Float32Array(VH * SW);  // pass 1: along x on every original row
    for (let y = 0; y < VH; y++) for (let i = 0; i < SW; i++) {
      const x = Math.floor(i / SUB), t = (i % SUB) / SUB;
      rows[y * SW + i] = t === 0 ? zAt(x, y) : catmull(zAt(x - 1, y), zAt(x, y), zAt(x + 1, y), zAt(x + 2, y), t);
    }
    const rowAt = (y, i) => rows[Math.min(VH - 1, Math.max(0, y)) * SW + i];
    zFine = new Float32Array(SW * SH);         // pass 2: along y
    for (let j = 0; j < SH; j++) {
      const y = Math.floor(j / SUB), t = (j % SUB) / SUB;
      for (let i = 0; i < SW; i++) {
        zFine[j * SW + i] = t === 0 ? rowAt(y, i) : catmull(rowAt(y - 1, i), rowAt(y, i), rowAt(y + 1, i), rowAt(y + 2, i), t);
      }
    }
    const p = new Float32Array(SW * SH * 3);
    for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) {
      const o = (j * SW + i) * 3;
      p[o] = (i / SUB) * cellM; p[o + 2] = (j / SUB) * cellM;
    }
    const ix = new Uint32Array((SW - 1) * (SH - 1) * 6);
    let n = 0;
    for (let j = 0; j < SH - 1; j++) for (let i = 0; i < SW - 1; i++) {
      const a = j * SW + i, b = a + 1, c = a + SW, d = c + 1;
      ix[n++] = a; ix[n++] = c; ix[n++] = d; ix[n++] = a; ix[n++] = d; ix[n++] = b;
    }
    smoothGeo = new THREE.BufferGeometry();
    smoothGeo.setAttribute('position', new THREE.BufferAttribute(p, 3));
    smoothGeo.setIndex(new THREE.BufferAttribute(ix, 1));
  }

  // Geometry: one vertex per cell corner. Tile (x, y) spans vertices (x, y)..(x+1, y+1).
  const pos = new Float32Array(VW * VH * 3);
  for (let y = 0; y < VH; y++) for (let x = 0; x < VW; x++) {
    const i = (y * VW + x) * 3;
    pos[i] = x * cellM; pos[i + 2] = y * cellM;
  }
  const idx = new Uint32Array(W * H * 6);
  let k = 0;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const a = y * VW + x, b = a + 1, c = a + VW, d = c + 1;
    // Split along the diagonal with the smaller height difference.
    if (Math.abs(zRaw[a] - zRaw[d]) <= Math.abs(zRaw[b] - zRaw[c])) {
      idx.set([a, c, d, a, d, b], k);
    } else {
      idx.set([a, c, b, b, c, d], k);
    }
    k += 6;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));

  let hScale = 1, useSmooth = true;
  let mesh = null;
  function applyHeights() {
    let g = geo;
    if (useSmooth) {
      if (!smoothGeo) buildSmooth();
      g = smoothGeo;
      const p = g.attributes.position.array;
      for (let i = 0; i < zFine.length; i++) p[i * 3 + 1] = zFine[i] * zM * hScale;
    } else {
      for (let i = 0; i < VW * VH; i++) pos[i * 3 + 1] = zRaw[i] * zM * hScale;
    }
    g.attributes.position.needsUpdate = true;
    g.computeVertexNormals();
    if (useSmooth) {
      // Soften the normals over about a cell: shading and the steep-face test then change gradually,
      // so slopes read as curves and cliff borders have room to wobble.
      const nr = g.attributes.normal.array, SWn = W * SUB + 1, SHn = H * SUB + 1, R = SUB;
      const tmp = new Float32Array(nr.length);
      for (let pass = 0; pass < 2; pass++) {
        for (let j = 0; j < SHn; j++) for (let i = 0; i < SWn; i++) {
          let a = 0, b = 0, c = 0, m = 0;
          for (let d = -R; d <= R; d++) { const ii = i + d; if (ii < 0 || ii >= SWn) continue; const o = (j * SWn + ii) * 3; a += nr[o]; b += nr[o + 1]; c += nr[o + 2]; m++; }
          const o = (j * SWn + i) * 3; tmp[o] = a / m; tmp[o + 1] = b / m; tmp[o + 2] = c / m;
        }
        for (let j = 0; j < SHn; j++) for (let i = 0; i < SWn; i++) {
          let a = 0, b = 0, c = 0, m = 0;
          for (let d = -R; d <= R; d++) { const jj = j + d; if (jj < 0 || jj >= SHn) continue; const o = (jj * SWn + i) * 3; a += tmp[o]; b += tmp[o + 1]; c += tmp[o + 2]; m++; }
          const l = Math.hypot(a, b, c) || 1, o = (j * SWn + i) * 3; nr[o] = a / l; nr[o + 1] = b / l; nr[o + 2] = c / l;
        }
      }
      g.attributes.normal.needsUpdate = true;
    }
    g.computeBoundingSphere();
    g.computeBoundingBox();
    if (mesh) mesh.geometry = g;
  }
  applyHeights();

  // Height in metres of the ground at (x, z) metres, outside the region = edge value.
  function heightAt(xm, zm) {
    const fine = useSmooth ? zFine : null, n = fine ? SUB : 1;
    const sw = W * n + 1, sh = H * n + 1;
    const x = Math.min(sw - 1.001, Math.max(0, (xm / cellM) * n)), y = Math.min(sh - 1.001, Math.max(0, (zm / cellM) * n));
    const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j, src = fine || zRaw, a = j * sw + i;
    const top = src[a] + (src[a + 1] - src[a]) * fx, bot = src[a + sw] + (src[a + sw + 1] - src[a + sw]) * fx;
    return (top + (bot - top) * fy) * zM * hScale;
  }

  return {
    get geometry() { return useSmooth ? smoothGeo : geo; },
    get hScale() { return hScale; },
    heightAt,
    attach(m) { mesh = m; },
    setScale(s) { hScale = s; applyHeights(); },
    setSmooth(on) { useSmooth = on; applyHeights(); },
  };
}

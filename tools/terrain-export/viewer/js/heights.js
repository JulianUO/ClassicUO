// Terrain mesh and heights: original corners, optionally rounded. Owner: terrain thread.
import * as THREE from 'three';

export function createHeights({ W, H, VW, VH, cellM, zM, zRaw, vclassImg, manifest }) {
  // Smooth heights: like the client's 9-edge tweak, every tile is split 3 x 3 and the
  // new points follow a Catmull-Rom curve THROUGH the original corner heights, so every
  // bump, cliff and coastline from the map stays exactly where it was, only rounded.
  const SUB = 4;
  let smoothGeo = null, zFine = null;
  function catmull(p0, p1, p2, p3, t) {
    return 0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t);
  }
  // Real mountains: where the map says rock/cave, add ridged fractal relief on top of the original
  // heights, weighted by a blurred rock mask so it fades to nothing at the foot and the original
  // corners rule outside. Pure geometry, so it holds when the camera turns.
  const MOUNTAIN = { amp: 7, base: 0.45 };   // amp in z units (1 z = 0.15 m), base = extra slope amplification
  function addMountainRelief(SW, SH) {
    const order = manifest && manifest.blend && manifest.blend.class_order;
    if (!order || !vclassImg) return;
    const rk = new Set(['rock', 'cave'].map(n => order.indexOf(n)).filter(i => i >= 0));
    const mask = new Float32Array(SW * SH);
    for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) {
      const vx = Math.min(VW - 1, Math.round(i / SUB)), vy = Math.min(VH - 1, Math.round(j / SUB));
      mask[j * SW + i] = rk.has(vclassImg.data[(vy * VW + vx) * 4]) ? 1 : 0;
    }
    // box blur ~1.5 cells, twice
    const R = Math.round(SUB * 1.5), tmp = new Float32Array(mask.length);
    for (let pass = 0; pass < 2; pass++) {
      for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) {
        let a = 0, m = 0; for (let d = -R; d <= R; d++) { const ii = i + d; if (ii < 0 || ii >= SW) continue; a += mask[j * SW + ii]; m++; } tmp[j * SW + i] = a / m;
      }
      for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) {
        let a = 0, m = 0; for (let d = -R; d <= R; d++) { const jj = j + d; if (jj < 0 || jj >= SH) continue; a += tmp[jj * SW + i]; m++; } mask[j * SW + i] = a / m;
      }
    }
    const hash = (x, y) => { const h = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return h - Math.floor(h); };
    const vn = (x, y) => { const xi = Math.floor(x), yi = Math.floor(y), fx = x - xi, fy = y - yi, u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy);
      return (hash(xi, yi) * (1 - u) + hash(xi + 1, yi) * u) * (1 - v) + (hash(xi, yi + 1) * (1 - u) + hash(xi + 1, yi + 1) * u) * v; };
    const ridged = (x, y) => { let a = 0, f = 1, w = 0.5; for (let o = 0; o < 5; o++) { a += w * (1 - Math.abs(2 * vn(x * f, y * f) - 1)); f *= 2.03; w *= 0.5; } return a; };
    // local mean height inside the rock (for pushing peaks up and valleys down around it)
    const mean = new Float32Array(zFine.length);
    for (let pass = 0; pass < 1; pass++) {
      const R2 = SUB * 5;
      for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) { let a = 0, m = 0; for (let d = -R2; d <= R2; d += 2) { const ii = i + d; if (ii < 0 || ii >= SW) continue; a += zFine[j * SW + ii]; m++; } tmp[j * SW + i] = a / m; }
      for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) { let a = 0, m = 0; for (let d = -R2; d <= R2; d += 2) { const jj = j + d; if (jj < 0 || jj >= SH) continue; a += tmp[jj * SW + i]; m++; } mean[j * SW + i] = a / m; }
    }
    for (let j = 0; j < SH; j++) for (let i = 0; i < SW; i++) {
      const k = j * SW + i, w = mask[k] * mask[k] * (3 - 2 * mask[k]);
      if (w <= 0.001) continue;
      const rid = ridged(i / SUB * 0.55, j / SUB * 0.55) - 0.5;
      zFine[k] += w * (MOUNTAIN.amp * rid + MOUNTAIN.base * (zFine[k] - mean[k]));
    }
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
    addMountainRelief(SW, SH);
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

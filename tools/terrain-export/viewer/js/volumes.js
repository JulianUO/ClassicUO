// Statics as real 3D volumes. Geometry comes from volumes.json (tools/terrain-export/export_volumes.py)
// and each face takes its colour by projecting the original art back onto it, so from the classic view a
// building looks as before, and it still has width, depth and height when the camera turns.
// Faces the classic art never shows (-x and -y) mirror the opposite face, or stay blank on request.
// Foliage and irregular things keep their art on an upright sheet that turns with the camera.

const HIDDEN = 1, SHEET = 2;

// Art pixel (relative to the sprite canvas) of a point in tile coordinates.
const artPx = (w, h, x, y, z) => [w / 2 + 22 * (x - y), h + 22 * (x + y - 2) - 4 * z];

/** Triangles of one graphic in tile space: {v: [[x, y, z, u, v, nx, ny, nz, flags], ...]} (3 per triangle). */
function template(entry, w, h) {
  const out = [];
  const put = (p, uvFrom, n, flags) => {
    const [u, v] = artPx(w, h, ...uvFrom);
    out.push([p[0], p[1], p[2], u, v, n[0], n[1], n[2], flags]);
  };
  // a, b, c, d in order around the face.
  const quad = (pts, uvPts, n, flags) => {
    for (const i of [0, 1, 2, 0, 2, 3]) put(pts[i], uvPts[i], n, flags);
  };
  if (entry.billboard) {
    // Four corners of the whole art; the shader stands it up at the middle of the volume.
    const c = [[0, h], [w, h], [w, 0], [0, 0]];
    for (const i of [0, 1, 2, 0, 2, 3]) out.push([0.5, 0.5, 0, c[i][0], c[i][1], 0, 0, 1, SHEET]);
    return out;
  }
  if (entry.roof) {
    const { heights, foot: [x0, x1, y0, y1], thick } = entry.roof;
    const pt = (i, j) => [x0 + (x1 - x0) * i / 2, y0 + (y1 - y0) * j / 2, heights[j * 3 + i]];
    for (let j = 0; j < 2; j++) for (let i = 0; i < 2; i++) {
      const q = [pt(i, j), pt(i, j + 1), pt(i + 1, j + 1), pt(i + 1, j)];
      for (const t of [[0, 1, 2], [0, 2, 3]]) {
        const [a, b, c] = t.map((k) => q[k]);
        // Normal in metres: x, z (up), y.
        const e1 = [(b[0] - a[0]) * 1.5, (b[2] - a[2]) * 0.15, (b[1] - a[1]) * 1.5];
        const e2 = [(c[0] - a[0]) * 1.5, (c[2] - a[2]) * 0.15, (c[1] - a[1]) * 1.5];
        const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
        const l = Math.hypot(...n) || 1;
        for (const p of [a, b, c]) put(p, p, n.map((v) => v / l), 0);
      }
    }
    if (thick > 0) {
      // The thatch or shingle edge: a skirt hanging from each side of the piece.
      const side = (a, b, n, flags) => {
        const low = (p) => [p[0], p[1], p[2] - thick];
        const q = [low(a), low(b), b, a];                   // counter-clockwise from outside
        quad(q, q, n, flags);
      };
      for (let k = 0; k < 2; k++) {
        side(pt(k, 2), pt(k + 1, 2), [0, 0, 1], 0);        // +y
        side(pt(2, k + 1), pt(2, k), [1, 0, 0], 0);        // +x
        side(pt(k + 1, 0), pt(k, 0), [0, 0, -1], HIDDEN);  // -y
        side(pt(0, k), pt(0, k + 1), [-1, 0, 0], HIDDEN);  // -x
      }
    }
    return out;
  }
  for (const [x0, y0, z0, x1, y1, z1] of entry.parts) {
    // Counter-clockwise seen from outside, in world axes (X = x, Y = z, Z = y).
    const top = [[x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1]];
    quad(top, top, [0, 1, 0], 0);
    if (z1 - z0 < 0.01) continue;                          // floors are a single face
    const px = [[x1, y1, z0], [x1, y0, z0], [x1, y0, z1], [x1, y1, z1]];
    const py = [[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]];
    quad(px, px, [1, 0, 0], 0);
    quad(py, py, [0, 0, 1], 0);
    const mx = [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]];
    quad(mx, mx.map((p) => [x1, p[1], p[2]]), [-1, 0, 0], HIDDEN);
    const my = [[x1, y0, z0], [x0, y0, z0], [x0, y0, z1], [x1, y0, z1]];
    quad(my, my.map((p) => [p[0], y1, p[2]]), [0, 0, -1], HIDDEN);
  }
  return out;
}

async function loadRGBA(url) {
  const img = new Image();
  img.src = url;
  await img.decode();
  const c = document.createElement('canvas');
  c.width = img.width; c.height = img.height;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  return g.getImageData(0, 0, img.width, img.height).data;
}

const fetchJson = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });

/**
 * Loads volumes.json and the statics export from `base` and builds the meshes.
 * opts: { THREE, scene, cellM, zM, light: { uniforms, glsl } (optional; glsl declares groundAt, lightAt, toLin,
 *         toSrgb and aces), viewRot: uniform { value: Matrix3 } with the camera's turn (world to view), base: '' }
 */
export async function buildVolumes(opts) {
  const { THREE, scene, cellM, zM, base = '' } = opts;
  // One art pixel to the right, one up, and one metre toward the viewer, for the classic projection.
  const K = 22 / cellM, KZ = 4 / zM, DEPTH_Y = (2 * K) / KZ;
  const upY = 1 / (K * DEPTH_Y + KZ), upXZ = (-DEPTH_Y * upY) / 2;
  const pxRight = new THREE.Vector3(1 / (2 * K), 0, -1 / (2 * K));
  const pxUp = new THREE.Vector3(upXZ, upY, upXZ);
  const toward = new THREE.Vector3(1, DEPTH_Y, 1);
  const [catalog, data, spr] = await Promise.all(
    ['volumes.json', 'statics_data.json', 'statics_sprites.json'].map((f) => fetchJson(base + f)));
  const P = spr.page_px;
  const pages = await Promise.all(Array.from({ length: spr.pages }, (_, i) => loadRGBA(`${base}statics_page_${i}.png`)));
  const all = new Uint8Array(P * P * 4 * spr.pages);
  pages.forEach((p, i) => all.set(p, i * P * P * 4));
  const mkTex = (mag) => {
    const t = new THREE.DataArrayTexture(all, P, P, spr.pages);
    t.colorSpace = THREE.NoColorSpace;
    t.magFilter = mag;
    t.minFilter = THREE.LinearMipmapLinearFilter;
    t.generateMipmaps = true;
    t.needsUpdate = true;
    return t;
  };

  // Per sprite: its graphic, its template and the average colour used for blank faces.
  const sprites = spr.sprites.map(([g, page, sx, sy, w, h, scale = 1]) => {
    const entry = catalog.graphics[g];
    let r = 0, gg = 0, b = 0, n = 0;
    for (let y = sy; y < sy + h; y += 2) for (let x = sx; x < sx + w; x += 2) {
      const o = (page * P * P + y * P + x) * 4;
      if (all[o + 3] < 128) continue;
      r += all[o]; gg += all[o + 1]; b += all[o + 2]; n++;
    }
    n = n || 1;
    return { g, page, sx, sy, w, h, scale, entry, avg: [r / n, gg / n, b / n],
      tpl: entry ? template(entry, w / scale, h / scale) : [] };
  });

  const raw = Uint8Array.from(atob(data.base64), (c) => c.charCodeAt(0));
  const dv = new DataView(raw.buffer);
  const N = data.count;
  const inst = new Array(N);
  const CHUNK = 64, chunks = new Map();
  for (let i = 0; i < N; i++) {
    const o = i * 10;
    const s = sprites[dv.getUint16(o, true)];
    const it = { i, s, x: dv.getInt16(o + 2, true), y: dv.getInt16(o + 4, true), z: dv.getInt8(o + 6), prio: dv.getUint8(o + 7) };
    inst[i] = it;
    const key = `${Math.floor(it.x / CHUNK)},${Math.floor(it.y / CHUNK)}`;
    let c = chunks.get(key);
    if (!c) chunks.set(key, c = { items: [], count: 0 });
    c.items.push(it); c.count += s.tpl.length;
  }

  const uniforms = {
    ...(opts.light ? opts.light.uniforms : {}),
    uPages: { value: mkTex(THREE.NearestFilter) }, uPagesHD: { value: mkTex(THREE.LinearFilter) }, uPageSize: { value: P },
    uHScale: { value: 1 }, uCellM: { value: cellM }, uViewRot: opts.viewRot || { value: new THREE.Matrix3() },
    uPxRight: { value: pxRight }, uPxUp: { value: pxUp }, uToward: { value: toward },
    uBlank: { value: 0 }, uSel: { value: -1 }, uLit: { value: 0 },
  };
  const lit = !!opts.light;
  const material = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    uniforms,
    vertexShader: /* glsl */`
      in vec2 uvp; in vec4 rect; in vec3 info; in vec3 nrm; in vec3 avg; in float inst;
      uniform float uHScale; uniform float uCellM; uniform mat3 uViewRot; uniform float uSel;
      uniform vec3 uPxRight; uniform vec3 uPxUp; uniform vec3 uToward;
      out vec2 vUv; flat out vec4 vRect; flat out vec3 vInfo; out vec3 vN; flat out vec3 vAvg; flat out float vSel; out vec2 vCell; out float vHeight;
      void main() {
        vUv = uvp; vRect = rect; vInfo = info; vAvg = avg;
        vSel = abs(inst - uSel) < 0.5 ? 1.0 : 0.0;
        vec3 p = vec3(position.x, position.y * uHScale, position.z);
        vCell = p.xz / uCellM;
        mat3 toWorld = transpose(uViewRot);
        if (mod(floor(info.z / 2.0), 2.0) > 0.5) {
          // An upright sheet: the sprite exactly where the client draws it, turned with the camera.
          float du = (uvp.x - rect.x - rect.z * 0.5) / info.y;
          float dv = (rect.y + rect.w - uvp.y) / info.y;
          p += toWorld * (vec3(0.5, 0.0, 0.5) * uCellM + uPxRight * du + uPxUp * dv + uToward * 0.05);
          vCell = position.xz / uCellM + 0.5;
          vN = toWorld * normalize(vec3(0.55, 1.0, 0.55));
        } else {
          // Mostly the light the sprite had, with a little of the face's own direction.
          vN = normalize(mix(toWorld * normalize(vec3(0.55, 1.0, 0.55)), nrm, 0.4));
        }
        vHeight = p.y;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }`,
    fragmentShader: /* glsl */`
      precision highp float; precision highp sampler2DArray;
      in vec2 vUv; flat in vec4 vRect; flat in vec3 vInfo; in vec3 vN; flat in vec3 vAvg; flat in float vSel; in vec2 vCell; in float vHeight;
      uniform sampler2DArray uPages; uniform sampler2DArray uPagesHD; uniform float uPageSize;
      uniform float uBlank; uniform int uMode;
      ${lit ? opts.light.glsl : ''}
      out vec4 outColor;
      vec4 art(vec2 p, vec2 gx, vec2 gy) {
        vec3 uv = vec3(p / uPageSize, vInfo.x);
        return vInfo.y > 1.5 ? textureGrad(uPagesHD, uv, gx, gy) : textureGrad(uPages, uv, gx, gy);
      }
      void main() {
        float sheet = mod(floor(vInfo.z / 2.0), 2.0);
        float hidden = mod(vInfo.z, 2.0);
        float sc = vInfo.y;
        vec2 lo = vRect.xy + 0.5, hi = vRect.xy + vRect.zw - 0.5;
        vec2 p = clamp(vUv, lo, hi);
        if (distance(p, vUv) > 1.5 * sc) discard;
        vec2 gx = dFdx(vUv) / uPageSize, gy = dFdy(vUv) / uPageSize;
        vec4 c = art(p, gx, gy);
        float cut = sc > 1.5 ? 0.3 : 0.5;
        if (c.a < cut && sheet < 0.5) {
          // Close the one-pixel seams between a face and the edge of its art.
          for (int k = 0; k < 4 && c.a < cut; k++) {
            vec2 o = k == 0 ? vec2(1.0, 0.0) : k == 1 ? vec2(-1.0, 0.0) : k == 2 ? vec2(0.0, 1.0) : vec2(0.0, -1.0);
            c = art(clamp(p + o * sc, lo, hi), gx, gy);
          }
        }
        if (c.a < cut) discard;
        vec3 rgb = c.rgb;
        if (hidden > 0.5) rgb = uBlank > 0.5 ? vec3(dot(vAvg, vec3(0.333))) / 255.0 : rgb * 0.82;
        vec3 col = rgb;
        vec3 n = normalize(vN);
        ${lit ? /* glsl */`
        vec4 g = groundAt(vCell);
        if (uMode == 2) {
          col = toSrgb(aces(toLin(rgb) * lightAt(n, vec4(1.0, g.g, g.b, 1.0))));
          col = mix(vec3(dot(col, vec3(0.299, 0.587, 0.114))), col, 0.85);
        } else {
          col = rgb * (uTint + uLampCol * g.g * uLamp * 0.35);
        }
        col = applyMood(col, vCell, vHeight, g.g * uLamp);` : ''}
        if (vSel > 0.5) col = mix(col, vec3(1.0, 0.82, 0.3), 0.45);
        outColor = vec4(col, 1.0);
      }`,
  });
  if (!uniforms.uMode) uniforms.uMode = { value: 2 };

  const group = new THREE.Group();
  group.name = 'volumes';
  for (const c of chunks.values()) {
    const n = c.count;
    const pos = new Float32Array(n * 3), uvp = new Float32Array(n * 2), rect = new Uint16Array(n * 4);
    const info = new Uint8Array(n * 3), nrm = new Int8Array(n * 3), avg = new Uint8Array(n * 3), ids = new Float32Array(n);
    let k = 0, top = 0;
    for (const it of c.items) {
      const s = it.s;
      // Flat pieces at one height would fight for the same pixels: stack them in the client's draw order.
      const lift = 0.006 + it.prio * 0.00006;
      for (const [x, y, z, u, v, nx, ny, nz, flags] of s.tpl) {
        const Y = (it.z + z) * zM + lift;
        pos[k * 3] = (it.x + x) * cellM; pos[k * 3 + 1] = Y; pos[k * 3 + 2] = (it.y + y) * cellM;
        uvp[k * 2] = s.sx + u * s.scale; uvp[k * 2 + 1] = s.sy + v * s.scale;
        rect[k * 4] = s.sx; rect[k * 4 + 1] = s.sy; rect[k * 4 + 2] = s.w; rect[k * 4 + 3] = s.h;
        info[k * 3] = s.page; info[k * 3 + 1] = s.scale; info[k * 3 + 2] = flags;
        nrm[k * 3] = nx * 127; nrm[k * 3 + 1] = ny * 127; nrm[k * 3 + 2] = nz * 127;
        avg.set(s.avg, k * 3);
        ids[k] = it.i;
        top = Math.max(top, Y);
        k++;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('uvp', new THREE.BufferAttribute(uvp, 2));
    geo.setAttribute('rect', new THREE.BufferAttribute(rect, 4));
    geo.setAttribute('info', new THREE.BufferAttribute(info, 3));
    geo.setAttribute('nrm', new THREE.BufferAttribute(nrm, 3, true));
    geo.setAttribute('avg', new THREE.BufferAttribute(avg, 3));
    geo.setAttribute('inst', new THREE.BufferAttribute(ids, 1));
    geo.computeBoundingSphere();
    geo.boundingSphere.radius += 3 * top + 12;           // sheets grow and height scales in the shader
    group.add(new THREE.Mesh(geo, material));
  }
  scene.add(group);

  // ---------------------------------------------------------------- picking and measures
  const boxOf = (it, part) => {
    const [x0, y0, z0, x1, y1, z1] = part || it.s.entry.box;
    const hs = uniforms.uHScale.value;
    return new THREE.Box3(
      new THREE.Vector3((it.x + x0) * cellM, (it.z + z0) * zM * hs, (it.y + y0) * cellM),
      new THREE.Vector3((it.x + x1) * cellM, (it.z + Math.max(z1, z0 + 0.2)) * zM * hs, (it.y + y1) * cellM));
  };
  const describe = (it) => ({ index: it.i, graphic: it.s.g, x: it.x, y: it.y, z: it.z, ...it.s.entry });

  const lines = new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: 0xffd24a, depthTest: false, transparent: true }));
  lines.renderOrder = 10; lines.frustumCulled = false;
  scene.add(lines);
  function outline(list) {
    const v = [];
    for (const it of list) {
      for (const part of it.s.entry.parts) {
        const { min: a, max: b } = boxOf(it, part);
        const c = [[a.x, a.y, a.z], [b.x, a.y, a.z], [b.x, a.y, b.z], [a.x, a.y, b.z], [a.x, b.y, a.z], [b.x, b.y, a.z], [b.x, b.y, b.z], [a.x, b.y, b.z]];
        for (const [i, j] of [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]]) v.push(...c[i], ...c[j]);
      }
    }
    lines.geometry.dispose();
    lines.geometry = new THREE.BufferGeometry();
    lines.geometry.setAttribute('position', new THREE.Float32BufferAttribute(v, 3));
  }

  return {
    group, material, catalog, count: N,
    covers: (graphicId) => !!catalog.graphics[graphicId],
    setVisible(on) { group.visible = on; },            // the outline of a selection shows in any view
    setHeightScale(h) { uniforms.uHScale.value = h; },
    setBlankHidden(on) { uniforms.uBlank.value = on ? 1 : 0; },
    /** Nearest static whose measured volume the ray crosses, or null. */
    pick(ray) {
      let best = null, bd = Infinity;
      const hit = new THREE.Vector3();
      for (const it of inst) {
        if (!it.s.entry || !ray.intersectsBox(boxOf(it))) continue;
        for (const part of it.s.entry.parts) {
          if (!ray.intersectBox(boxOf(it, part), hit)) continue;
          const d = hit.distanceToSquared(ray.origin) - it.prio * 1e-4;
          if (d < bd) { bd = d; best = it; }
        }
      }
      return best && describe(best);
    },
    select(index) { uniforms.uSel.value = index ?? -1; outline(index == null ? [] : [inst[index]]); },
    /** Outlines of every volume within `radius` cells of (x, y), region cells. */
    outlineAround(x, y, radius) {
      outline(inst.filter((it) => it.s.entry && Math.abs(it.x - x) <= radius && Math.abs(it.y - y) <= radius));
    },
  };
}

/** Entry point the modular viewer calls (viewer/js/main.js). */
export function createVolumes(ctx) {
  let api = null, visible = false;
  const uniforms = ctx.light && { ...ctx.light.uniforms, ...ctx.mood.uniforms };
  const ready = (async () => {
    api = await buildVolumes({
      THREE: ctx.THREE || await import('three'), scene: ctx.scene, cellM: ctx.data.cellM, zM: ctx.data.zM,
      light: uniforms ? { uniforms, glsl: ctx.light.GLSL + ctx.mood.GLSL } : null,
      viewRot: uniforms && uniforms.uViewRot,
    });
    api.setVisible(visible);
    return api;
  })();
  return {
    ready,
    covers: (g) => !!api && api.covers(g),
    setVisible(on) { visible = on; if (api) api.setVisible(on); },
    update() { if (api && ctx.heights) api.setHeightScale(ctx.heights.hScale); },
    get api() { return api; },
  };
}

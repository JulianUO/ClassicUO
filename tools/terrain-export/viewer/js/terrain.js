// Ground material (tile art, texmaps, Modern, Types), legend and tile readout. Owner: terrain thread.
import * as THREE from 'three';
import { $, atlasToArray } from './util.js';

export function createTerrain(data, { light, water, mood }) {
  const { manifest, R, W, H, VW, VH, nSlots, cols, cellM, zRaw, slots, tiles, catalog, artImg, texImg, matImg, vclassImg, norImg } = data;
  const slotTex = new THREE.DataTexture(slots, W, H, THREE.RedIntegerFormat, THREE.UnsignedShortType);
  slotTex.internalFormat = 'R16UI';
  slotTex.minFilter = slotTex.magFilter = THREE.NearestFilter;
  slotTex.needsUpdate = true;

  const flags = new Uint8Array(nSlots);
  tiles.forEach((t, i) => { flags[i] = t[2]; });
  const flagTex = new THREE.DataTexture(flags, nSlots, 1, THREE.RedIntegerFormat, THREE.UnsignedByteType);
  flagTex.internalFormat = 'R8UI';
  flagTex.minFilter = flagTex.magFilter = THREE.NearestFilter;
  flagTex.needsUpdate = true;

  const classOrder = manifest.blend.class_order;
  const vclass = new Uint8Array(VW * VH);
  const vblend = new Uint8Array(VW * VH * 4);
  for (let i = 0; i < VW * VH; i++) {
    vclass[i] = vclassImg.data[i * 4];
    vblend.set(vclassImg.data.subarray(i * 4, i * 4 + 4), i * 4);
  }
  // RGBA8UI: R main class, G second class, B second class weight (0..255).
  const vclassTex = new THREE.DataTexture(vblend, VW, VH, THREE.RGBAIntegerFormat, THREE.UnsignedByteType);
  vclassTex.internalFormat = 'RGBA8UI';
  vclassTex.minFilter = vclassTex.magFilter = THREE.NearestFilter;
  vclassTex.needsUpdate = true;
  // Materials. One layer per material (terrain colour layers, then the cliff walls). Which layer a
  // terrain uses goes through manifest.materials.seasons, so a season is a different table, nothing else.
  const M = manifest.blend.materials;
  const layers = M.layers, NL = layers.length, NC = classOrder.length;
  const season = 'summer';
  const layerOf = (name) => layers.indexOf((M.seasons[season] || {})[name] || name);
  const matArr = atlasToArray(matImg, NL, 1, M.layer_px);
  const norArr = atlasToArray(norImg, NL, 1, M.normal_px);
  for (const t of [matArr, norArr]) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  const prioList = M.priority || classOrder;
  const prio = classOrder.map(c => Math.max(0, prioList.indexOf(c)) / (prioList.length - 1));
  const waterIdx = classOrder.indexOf('water');
  const layerArr = classOrder.map(layerOf);
  const rockAlts = ['rock', 'rock_a', 'rock_b', 'rock_c'].filter(n => layers.includes(n));
  const WALL_SRC = { wall_earth: 'dirt', wall_sand: 'sand', wall_rock: 'rock', wall_bluff: 'cliff' };
  const wallArr = classOrder.map(c => layerOf(WALL_SRC[M.params[c].wall] || M.params[c].wall));
  const fringeArr = classOrder.map(c => M.params[c].fringe || 0);
  const scaleArr = layers.map(n => M.params[n].tiles_per_photo);
  const parArr = layers.map(n => M.params[n].parallax);
  const typeCol = classOrder.map(c => { const h = (manifest.blend.type_colors || {})[c] || '#ff00ff'; return new THREE.Vector3(parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255); });

  // Each tile's own four corner terrains (N, E, S, W) from the catalog. Man-made floors keep straight tile
  // edges and the original transition tile's shape; so do sand-to-mountain borders.
  const ARTIFICIAL = ['wood_floor'], ROCKISH = ['rock', 'cave', 'obsidian'];
  const artfArr = classOrder.map(c => ARTIFICIAL.includes(c) ? 1 : 0);
  const rockArr = classOrder.map(c => ROCKISH.includes(c) ? 1 : 0);
  const wallRock = layerOf('rock');
  const wallSand = layerOf('cliff');
  const clfArr = classOrder.map(c => c === 'cliff' ? 1 : 0);
  const tcBytes = new Uint8Array(nSlots * 4);
  catalog.forEach((e, i) => { if (e && e[2]) e[2].split('|').forEach((n, k) => { tcBytes[i * 4 + k] = Math.max(0, classOrder.indexOf(n)); }); });
  const tileCornerTex = new THREE.DataTexture(tcBytes, nSlots, 1, THREE.RGBAIntegerFormat, THREE.UnsignedByteType);
  tileCornerTex.internalFormat = 'RGBA8UI';
  tileCornerTex.minFilter = tileCornerTex.magFilter = THREE.NearestFilter;
  tileCornerTex.needsUpdate = true;

  const S = manifest.atlas.slot_px;
  const artArr = atlasToArray(artImg, nSlots, cols, S);
  const texArr = atlasToArray(texImg, nSlots, cols, S);

  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    uniforms: {
      ...light.uniforms, ...water.uniforms, ...mood.uniforms,
      uArt: { value: artArr }, uTex: { value: texArr },
      uSlots: { value: slotTex }, uFlags: { value: flagTex },
      uSize: { value: new THREE.Vector2(W, H) }, uCell: { value: cellM },
      uVClass: { value: vclassTex }, uMat: { value: matArr }, uNor: { value: norArr }, uWater: { value: waterIdx }, uSeabed: { value: classOrder.indexOf('seabed') },
      uPrio: { value: prio }, uLayer: { value: layerArr }, uWallOf: { value: wallArr }, uFringe: { value: fringeArr },
      uScale: { value: scaleArr }, uPar: { value: parArr }, uTypeCol: { value: typeCol }, uHi: { value: -1 },
      uTileCorners: { value: tileCornerTex }, uUseTiles: { value: catalog.length ? 1 : 0 },
      uArtf: { value: artfArr }, uRock: { value: rockArr }, uWallRock: { value: wallRock }, uWallSand: { value: wallSand }, uClf: { value: clfArr },
      uGrid: { value: 0 },
    },
    vertexShader: /* glsl */`
      out vec3 vPos; out vec3 vNormal;
      void main() {
        vPos = position; vNormal = normal;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: /* glsl */`
      precision highp float; precision highp int;
      precision highp sampler2DArray; precision highp usampler2D;
      in vec3 vPos; in vec3 vNormal;
      uniform sampler2DArray uArt; uniform sampler2DArray uTex;
      uniform usampler2D uSlots; uniform usampler2D uFlags;
      uniform usampler2D uVClass; uniform sampler2DArray uMat; uniform sampler2DArray uNor;
      uniform int uWater; uniform int uSeabed; uniform int uHi;
      uniform float uPrio[NCLASS]; uniform float uLayer[NCLASS]; uniform float uWallOf[NCLASS]; uniform float uFringe[NCLASS];
      uniform float uScale[NLAYER]; uniform float uPar[NLAYER]; uniform vec3 uTypeCol[NCLASS];
      uniform usampler2D uTileCorners; uniform int uUseTiles; uniform float uArtf[NCLASS]; uniform float uRock[NCLASS]; uniform float uWallRock; uniform float uWallSand; uniform float uClf[NCLASS];
      uniform vec2 uSize; uniform float uCell; uniform int uMode; uniform int uGrid;
      LIGHT_GLSL
      out vec4 outColor;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      vec2 hash22(vec2 p) { p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3))); return fract(sin(p) * 43758.5453); }
      float vnoise(vec2 p) {
        vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
      }

      WATER_GLSL

      // The Modern land's grade: a little more colour and an S-curve, so the day reads vivid and punchy, not flat.
      vec3 grade(vec3 col) {
        float lumG = dot(col, vec3(0.299, 0.587, 0.114));
        col = mix(vec3(lumG), col, 1.35);
        col = clamp((col - 0.5) * 1.18 + 0.5 - 0.02, 0.0, 1.0);
        float lum = dot(col, vec3(0.299, 0.587, 0.114));
        return mix(vec3(lum), col, 0.75);
      }

      // ---- Materials. Hex tiling: every point blends three randomly shifted copies of the
      // photo, so no repeat is ever visible; contrast is put back afterwards. The height
      // channel shapes the edges between terrains and shifts the picture a little (parallax),
      // so the ground has a thin 3D layer under the flat colour.
      void hexGrid(vec2 uv, out vec2 o0, out vec2 o1, out vec2 o2, out vec3 w) {
        vec2 st = uv * 3.4641016;
        vec2 sk = vec2(st.x - 0.57735027 * st.y, 1.15470054 * st.y);
        vec2 base = floor(sk), fr = fract(sk);
        float z = 1.0 - fr.x - fr.y;
        vec2 v0, v1, v2;
        if (z > 0.0) { w = vec3(z, fr.y, fr.x); v0 = base; v1 = base + vec2(0.0, 1.0); v2 = base + vec2(1.0, 0.0); }
        else { w = vec3(-z, 1.0 - fr.y, 1.0 - fr.x); v0 = base + vec2(1.0, 1.0); v1 = base + vec2(1.0, 0.0); v2 = base + vec2(0.0, 1.0); }
        o0 = hash22(v0); o1 = hash22(v1); o2 = hash22(v2);
        w = w * w * w; w /= (w.x + w.y + w.z);
      }
      float matHeight(float layer, vec2 uv, vec2 gx, vec2 gy) {
        vec2 o0, o1, o2; vec3 w; hexGrid(uv, o0, o1, o2, w);
        float h = w.x * textureGrad(uNor, vec3(uv + o0, layer), gx, gy).b
                + w.y * textureGrad(uNor, vec3(uv + o1, layer), gx, gy).b
                + w.z * textureGrad(uNor, vec3(uv + o2, layer), gx, gy).b;
        return 0.5 + (h - 0.5) * inversesqrt(dot(w, w));
      }
      void sampleMat(float layer, vec2 uv, vec2 gx, vec2 gy, float par, out vec3 col, out vec3 tn, out float h) {
        vec2 o0, o1, o2; vec3 w; hexGrid(uv, o0, o1, o2, w);
        float k = inversesqrt(dot(w, w));
        h = 0.5 + (w.x * textureGrad(uNor, vec3(uv + o0, layer), gx, gy).b
                 + w.y * textureGrad(uNor, vec3(uv + o1, layer), gx, gy).b
                 + w.z * textureGrad(uNor, vec3(uv + o2, layer), gx, gy).b - 0.5) * k;
        vec2 sh = -turned(vec2(0.909)) * (h - 0.5) * par;   // shift away from the viewer
        vec3 u0 = vec3(uv + o0 + sh, layer), u1 = vec3(uv + o1 + sh, layer), u2 = vec3(uv + o2 + sh, layer);
        vec3 mean = textureLod(uMat, vec3(0.5, 0.5, layer), 9.0).rgb;
        vec3 c = w.x * textureGrad(uMat, u0, gx, gy).rgb + w.y * textureGrad(uMat, u1, gx, gy).rgb + w.z * textureGrad(uMat, u2, gx, gy).rgb;
        col = max(mean + (c - mean) * k, 0.0);
        vec2 n = (w.x * textureGrad(uNor, u0, gx, gy).rg + w.y * textureGrad(uNor, u1, gx, gy).rg + w.z * textureGrad(uNor, u2, gx, gy).rg - 0.5) * 2.0 * k;
        tn = vec3(n, sqrt(max(1.0 - dot(n, n), 0.04)));
      }
      // Cliff walls: the picture is projected sideways (x-y and z-y planes) so it hangs down the
      // face instead of being stretched from above.
      void wallSample(float layer, vec3 p, vec3 gn, vec3 gpx, vec3 gpy, out vec3 col, out vec3 nrm, out float h) {
        float sc = uScale[int(layer)] * uCell;
        vec3 bw = pow(abs(gn), vec3(5.0)); bw.y = 0.0; bw /= (bw.x + bw.z + 1e-4);
        vec2 uvX = vec2(p.z, -p.y) / sc, uvZ = vec2(p.x, -p.y) / sc;
        vec2 gxX = vec2(gpx.z, -gpx.y) / sc, gyX = vec2(gpy.z, -gpy.y) / sc;
        vec2 gxZ = vec2(gpx.x, -gpx.y) / sc, gyZ = vec2(gpy.x, -gpy.y) / sc;
        vec3 cX, nX, cZ, nZ; float hX, hZ;
        sampleMat(layer, uvX, gxX, gyX, 0.0, cX, nX, hX);
        sampleMat(layer, uvZ, gxZ, gyZ, 0.0, cZ, nZ, hZ);
        col = cX * bw.x + cZ * bw.z; h = hX * bw.x + hZ * bw.z;
        nX = vec3(nX.xy + gn.zy, abs(nX.z) * gn.x);
        nZ = vec3(nZ.xy + gn.xy, abs(nZ.z) * gn.z);
        nrm = normalize(nX.zyx * bw.x + nZ.xyz * bw.z);
      }

      // ---- Which terrain is where. Each vertex carries up to two terrains and a weight; the four
      // corners give every terrain a coverage at this pixel. The terrain with the best coverage,
      // priority and surface height wins outright: no blending, one terrain overlaps the other and
      // the border follows the stones, roots and grass of the material that is on top.
      int ks[8]; float ws[8]; int nk; int gFringe; int gOwn; bool gStraight; bool gRockNear; bool gClifNear; float gSteep; float gMicro; float gBig = 1.0; float gWarp = 1.0;
      void addClass(int k, float w) {
        for (int i = 0; i < 8; i++) { if (i < nk && ks[i] == k) { ws[i] += w; return; } }
        ks[nk] = k; ws[nk] = w; nk++;
      }
      void addCorner(ivec2 v, float b) {
        uvec4 k = texelFetch(uVClass, clamp(v, ivec2(0), ivec2(uSize)), 0);
        float w2 = float(k.b) / 255.0;
        int c1 = int(k.r), c2 = int(k.g);
        // A natural tile never grows a border over its neighbour's man-made floor: it keeps its own terrain there.
        if (uUseTiles == 1) { if (uArtf[c1] > 0.5) c1 = gOwn; if (uArtf[c2] > 0.5) c2 = gOwn; }
        // On a sheer face a sea vertex at the foot must not tint the wall: keep the tile's own land terrain.
        if (gSteep > 0.5 && gOwn != uWater) { if (c1 == uWater) c1 = gOwn; if (c2 == uWater) c2 = gOwn; }
        // Water is its own surface now (water.js): the ground under it is sea bed.
        if (uWaterStyle == 1 && uMode != 3) { if (c1 == uWater) c1 = uSeabed; if (c2 == uWater) c2 = uSeabed; }
        addClass(c1, b * (1.0 - w2));
        if (k.g != k.r && w2 > 0.0) addClass(c2, b * w2);
      }
      void surface(vec2 c, vec2 gcx, vec2 gcy, uvec4 tc, out int k1, out int k2, out float m) {
        nk = 0;
        ivec2 v0 = ivec2(floor(c));
        vec2 f = fract(c);
        bool art = false, mixedRock = false;
        gOwn = int(tc.x);
        if (uUseTiles == 1) {
          art = uArtf[int(tc.x)] + uArtf[int(tc.y)] + uArtf[int(tc.z)] + uArtf[int(tc.w)] > 0.5;
          bool rk = uRock[int(tc.x)] + uRock[int(tc.y)] + uRock[int(tc.z)] + uRock[int(tc.w)] > 0.5;
          mixedRock = rk && !(tc.x == tc.y && tc.y == tc.z && tc.z == tc.w);
        }
        gStraight = art;
        gRockNear = mixedRock; gClifNear = false;
        if (art || mixedRock) {
          // The original tile's own shape: its four corners, bilinear, no noise on man-made floors.
          addClass(int(tc.x), (1.0 - f.x) * (1.0 - f.y));
          addClass(int(tc.y), f.x * (1.0 - f.y));
          addClass(int(tc.z), f.x * f.y);
          addClass(int(tc.w), (1.0 - f.x) * f.y);
        } else {
          // Wobble the sampling point so a long border between two terrains wanders like a real edge.
          vec2 cw = c + ((vec2(vnoise(c * 2.1), vnoise(c * 2.1 + 31.0)) - 0.5) * 0.45 + (vec2(vnoise(c * 5.3 + 7.0), vnoise(c * 5.3 + 53.0)) - 0.5) * 0.18) * gWarp;
          v0 = ivec2(floor(cw)); f = fract(cw);
          addCorner(v0, (1.0 - f.x) * (1.0 - f.y));
          addCorner(v0 + ivec2(1, 0), f.x * (1.0 - f.y));
          addCorner(v0 + ivec2(0, 1), (1.0 - f.x) * f.y);
          addCorner(v0 + ivec2(1, 1), f.x * f.y);
        }
        float nz = vnoise(c * 1.3) * 0.6 + vnoise(c * 4.1 + 17.0) * 0.4;
        int b1 = 0, b2 = -1; float s1 = -9.0, s2 = -9.0;
        for (int i = 0; i < 8; i++) {
          if (i >= nk) break;
          float sc = ws[i];
          if (nk > 1 && !art) {
            float body = min(ws[i] * 4.0, 1.0);
            sc += 0.18 * uPrio[ks[i]] + (nz - 0.5) * 0.6 * body;
            if (gMicro > 0.001) {
              // Stones, roots and blades shape the edge only when close enough to see them.
              float lay = uLayer[ks[i]];
              float scl = uScale[int(lay)];
              sc += (matHeight(lay, c / (scl * gBig), gcx / (scl * gBig), gcy / (scl * gBig)) - 0.5) * 0.7 * gMicro * body;
            }
          }
          if (sc > s1) { s2 = s1; b2 = b1; s1 = sc; b1 = i; }
          else if (sc > s2) { s2 = sc; b2 = i; }
        }
        k1 = ks[b1]; k2 = b2 >= 0 ? ks[b2] : -1;
        gFringe = -1; float fw = 0.0;
        for (int i = 0; i < 8; i++) {
          if (i >= nk) break;
          if (uFringe[ks[i]] > 0.5 && ws[i] > fw) { fw = ws[i]; gFringe = ks[i]; }
          if (uRock[ks[i]] > 0.5 && ws[i] > 0.15) gRockNear = true;
          if (uClf[ks[i]] > 0.5 && ws[i] > 0.1) gClifNear = true;
        }
        m = b2 >= 0 ? s1 - s2 : 1.0;
      }

      void main() {
        vec2 c = vPos.xz / uCell;
        ivec2 ci = clamp(ivec2(floor(c)), ivec2(0), ivec2(uSize) - 1);
        uint slot = texelFetch(uSlots, ci, 0).r;
        uint fl = texelFetch(uFlags, ivec2(int(slot), 0), 0).r;
        vec2 f = fract(c);
        vec2 dx = dFdx(c), dy = dFdy(c);
        vec3 uvw = vec3(f, float(slot));
        vec3 gn = normalize(vNormal);
        vec3 gpx = dFdx(vPos), gpy = dFdy(vPos);
        vec2 td = normalize(vec2(-gn.z, gn.x) + 1e-5);       // along a cliff face, horizontally
        float along = dot(vPos.xz, td) / uCell;
        vec2 galong = vec2(dFdx(along), dFdy(along));
        vec4 g = groundAt(c);
        vec3 col;
        if (uMode >= 2) {
          int k1, k2; float m;
          float ppc = 1.0 / max(length(dx), 1e-4);                           // pixels per cell
          gMicro = smoothstep(8.0, 40.0, ppc);                               // fades only when really far out
          gBig = clamp(90.0 / ppc, 1.0, 3.0);                                 // at game zoom the border detail is drawn bigger, so it still reads
          uvec4 tc = uUseTiles == 1 ? texelFetch(uTileCorners, ivec2(int(slot), 0), 0) : uvec4(0u);
          gSteep = smoothstep(0.02, 0.1, 1.0 - gn.y);
          gWarp = 1.0 - smoothstep(0.12, 0.34, 1.0 - gn.y);   // no wobble on slopes: cliff lips stay clean
          surface(c, dx, dy, tc, k1, k2, m);
          float fwm = fwidth(m) + 1e-5;
          float slope = 1.0 - gn.y;
          float wm = smoothstep(0.13, 0.36, slope);        // 0 flat ground ... 1 sheer face
          bool isWater = k1 == uWater;
          bool hasEdge = k2 >= 0;
          bool shore = hasEdge && ((k1 == uWater) != (k2 == uWater));
          float near = hasEdge ? 1.0 - smoothstep(0.0, max(0.05, 3.0 * fwm), m) : 0.0;
          float fwWm = fwidth(wm);
          bool high = hasEdge && uPrio[k1] > uPrio[k2];
          // Direction to the border, for bevelling the edge of the terrain that lies on top.
          vec2 gm = vec2(0.0);
          if (hasEdge) {
            vec2 dm = vec2(dFdx(m), dFdy(m));
            gm = inverse(transpose(mat2(dx, dy))) * dm;
            gm = gm / (length(gm) + 1e-4);
          }
          if (uMode == 3) {
            // Debug view: terrain type per pixel, flat colour, lit by the real shape only.
            col = uTypeCol[k1] * (0.5 + 0.5 * max(dot(gn, normalize(vec3(-0.45, 0.8, -0.4))), 0.0)) * mix(0.75, 1.0, g.r);
            if (wm > 0.5 && !isWater) col *= mix(1.0, 0.45, step(0.5, fract((gl_FragCoord.x + gl_FragCoord.y) / 7.0)));
            if (hasEdge) col *= 1.0 - 0.55 * (1.0 - smoothstep(0.0, 1.6 * fwidth(m) + 1e-4, m));
            if (uHi >= 0 && k1 != uHi) col = vec3(dot(col, vec3(0.333))) * 0.3;
          } else {
            float lay = uLayer[k1];
            float scl = uScale[int(lay)];
            vec3 alb, tn; float hh;
            sampleMat(lay, c / scl, dx / scl, dy / scl, uPar[int(lay)], alb, tn, hh);
            // Slow tone drift over the ground, so even a big meadow is never one flat patch.
            alb *= 0.9 + 0.2 * (vnoise(c * 0.35) * 0.6 + vnoise(c * 0.11 + 9.0) * 0.4);
            alb = toLin(alb);
            if (hasEdge && fwm < 0.5) {
              // Anti-alias the border: within about a pixel of it, take half of the terrain underneath.
              float aa = smoothstep(0.0, 1.5 * fwm, m);
              if (aa < 1.0) {
                float lay2 = uLayer[k2], scl2 = uScale[int(lay2)];
                vec3 a2, n2; float h2;
                sampleMat(lay2, c / scl2, dx / scl2, dy / scl2, 0.0, a2, n2, h2);
                alb = mix(toLin(a2), alb, 0.5 + 0.5 * aa);
              }
            }
            vec3 T = normalize(vec3(1.0, 0.0, 0.0) - gn * gn.x);
            vec3 B = cross(gn, T);
            vec3 N = normalize(T * tn.x + B * tn.y + gn * tn.z);
            if (hasEdge && !shore) {
              // The terrain on top is a thin layer: a lit lip on its edge, a shadow it casts on the lower one.
              bool sameFam = uFringe[k1] > 0.5 && uFringe[k2] > 0.5;   // grass / forest / jungle: one meadow, no rim
              if (!sameFam) {
                alb *= high ? 1.0 + 0.16 * near : 1.0 - 0.4 * near;
                alb *= 1.0 - 0.3 * (1.0 - smoothstep(0.0, 1.3 * fwm + 1e-4, m));   // crisp 1px outline, pixel-art style
              }
              if (!sameFam) N = normalize(N + vec3(gm.x, 0.0, gm.y) * (high ? -0.9 : 0.35) * near);
            }
            if (hasEdge && shore && !isWater) alb *= mix(0.55, 1.0, smoothstep(0.0, 0.25, m));   // wet shore
            // Cliffs: a sheer face is a wall material hanging down, with the grass fringe overhanging.
            if (wm > 0.0 && !isWater) {
              float wl = gRockNear ? uWallRock : gClifNear ? uWallSand : uWallOf[k1];
              vec3 wcol, wn; float wh;
              wallSample(wl, vPos, gn, gpx, gpy, wcol, wn, wh);
              float edge = wm + (wh - 0.5) * 0.45 * gMicro + (vnoise(c * 2.7) - 0.5) * 0.4 + (vnoise(c * 6.3 + 11.0) - 0.5) * 0.3 + (vnoise(c * 15.0 + 5.0) - 0.5) * 0.16;
              float fe = max(0.03, 1.5 * fwWm);
              float wmix = smoothstep(0.5 - fe, 0.5 + fe, edge);
              if (wmix > 0.0) {
                float d = max(edge - 0.5, 0.0);
                alb = mix(alb, toLin(wcol) * (0.74 + 0.1 * smoothstep(0.0, 0.2, d)), wmix);   // shadow under the overhang
                if (wmix > 0.5) N = wn;
                if (gFringe >= 0 && edge > 0.5) {
                  // Grass hangs over the lip: blades of varying length, measured in metres below the top edge.
                  float depth = max((g.a * 255.0 - 128.0) * uZ - vPos.y, 0.0);
                  float t = along * 4.0 + 0.7 * vnoise(vec2(along * 0.9, 3.0));
                  float bi = floor(t), bf = fract(t);
                  float len = 0.25 + 0.9 * hash(vec2(bi, 5.1));
                  float width = clamp(1.25 - depth / len, 0.0, 1.0);
                  if (depth < len && abs(bf - 0.5) < 0.5 * width) {
                    float fl_ = uLayer[gFringe], fs = uScale[int(fl_)];
                    vec2 uvG = vec2(along, -vPos.y * 0.4) / fs;
                    vec3 gcol, gtn; float gh;
                    sampleMat(fl_, uvG, vec2(galong.x, -gpx.y * 0.4) / fs, vec2(galong.y, -gpy.y * 0.4) / fs, 0.0, gcol, gtn, gh);
                    alb = toLin(gcol) * (0.7 + 0.45 * depth / len);
                    N = normalize(gn + vec3(0.0, 0.5, 0.0));
                  }
                }
              }
            }
            vec3 land = alb * lightAt(N, g);
            if (isWater && uWaterStyle == 0) land = simpleWater(c, alb, g, shore, near);
            col = grade(toSrgb(aces(land)));
          }
        } else {
          col = (uMode == 0 ? textureGrad(uArt, uvw, dx, dy) : textureGrad(uTex, uvw, dx, dy)).rgb;
          if ((fl & 2u) != 0u) col = vec3(0.09, 0.08, 0.07);
          // Classic modes: art as the client draws it, slopes shaded, tinted for the time of day.
          float slope = clamp((1.0 - gn.y) * 6.0, 0.0, 1.0);
          float light = mix(1.0, 0.55 + 0.6 * max(dot(gn, normalize(vec3(-0.45, 0.8, -0.4))), 0.0), slope);
          if ((fl & 1u) != 0u && uWaterStyle == 0) {
            float w = sin(c.x * 1.7 + uTime * 1.3) * sin(c.y * 1.3 - uTime * 0.9);
            col *= 1.0 + 0.06 * w;
            light = 1.0;
          }
          col *= light * uTint + uLampCol * g.g * uLamp * 0.35;
        }
        if (uWaterStyle == 1 && uMode != 3) col = overWater(col, c, ci, gn, g);
        col = applyMood(col, c, vPos.y, g.g * uLamp);
        if (uGrid == 1) {
          vec2 gg = abs(f - 0.5);
          vec2 fw = fwidth(c);
          float edge = 1.0 - smoothstep(0.0, 1.2, min((0.5 - gg.x) / fw.x, (0.5 - gg.y) / fw.y));
          col = mix(col, vec3(0.0), edge * 0.45);
        }
        outColor = vec4(col, 1.0);
      }`.replace(/NCLASS/g, String(NC)).replace(/NLAYER/g, String(NL)).replace('LIGHT_GLSL', light.GLSL + mood.GLSL).replace('WATER_GLSL', water.GLSL),
  });
  mat.extensions = { derivatives: true };

  const setMode = (m) => {
    mat.uniforms.uMode.value = m;
    $('modeArt').setAttribute('aria-pressed', String(m === 0));
    $('modeTex').setAttribute('aria-pressed', String(m === 1));
    $('modeMod').setAttribute('aria-pressed', String(m === 2));
    $('modeTyp').setAttribute('aria-pressed', String(m === 3));
    $('legend').hidden = m !== 3;
  };
  $('modeArt').onclick = () => setMode(0);
  $('modeTex').onclick = () => setMode(1);
  $('modeMod').onclick = () => setMode(2);
  $('modeTyp').onclick = () => setMode(3);
  // Legend for the Types view: every terrain present, with its share of the map.
  {
    const counts = new Array(NC).fill(0);
    for (let i = 0; i < VW * VH; i++) counts[vclass[i]]++;
    const hex = (v) => '#' + [v.x, v.y, v.z].map(q => Math.round(q * 255).toString(16).padStart(2, '0')).join('');
    let hi = -1;
    const box = $('legendRows');
    classOrder.map((c, i) => [c, i]).filter(([, i]) => counts[i] > 0).sort((a, b) => counts[b[1]] - counts[a[1]]).forEach(([c, i]) => {
      const b = document.createElement('button');
      b.className = 'lg'; b.setAttribute('aria-pressed', 'false');
      b.innerHTML = `<i style="background:${hex(typeCol[i])}"></i><span>${c.replace('_', ' ')}</span><b>${(100 * counts[i] / (VW * VH)).toFixed(1)}%</b>`;
      b.onclick = () => {
        hi = hi === i ? -1 : i;
        mat.uniforms.uHi.value = hi;
        box.querySelectorAll('.lg').forEach(x => x.setAttribute('aria-pressed', String(x === b && hi === i)));
      };
      box.appendChild(b);
    });
  }
  $('rockSel').onchange = (e) => {
    const li = layers.indexOf(e.target.value); if (li < 0) return;
    ['rock'].forEach(n => { const ci = classOrder.indexOf(n); if (ci >= 0) mat.uniforms.uLayer.value[ci] = li; });
    mat.uniforms.uWallRock.value = li;
  };
  $('grid').onchange = (e) => { mat.uniforms.uGrid.value = e.target.checked ? 1 : 0; };

  // Text for the readout of the tile under (xm, zm), in metres from the region's corner.
  function describe(xm, zm) {
    const cx = Math.min(W - 1, Math.max(0, Math.floor(xm / cellM)));
    const cy = Math.min(H - 1, Math.max(0, Math.floor(zm / cellM)));
    const s = slots[cy * W + cx];
    const t = tiles[s];
    const z = zRaw[cy * VW + cx];
    return       `<b>X</b> ${R.x + cx}  <b>Y</b> ${R.y + cy}  <b>Z</b> ${z}<br>` +
      `<b>Tile</b> 0x${t[0].toString(16).toUpperCase().padStart(4, '0')} · ${t[1] || 'unnamed'}${t[2] & 1 ? ' · wet' : ''}${t[2] & 2 ? ' · not drawn' : ''}<br>` +
      `<b>Terrain</b> ${classOrder[vclass[cy * VW + cx]].replace('_', ' ')}` + (() => {
        const cat = catalog[s];
        const lname = layers[layerOf(classOrder[vclass[cy * VW + cx]])];
        const src = (M.sources || {})[lname];
        return cat ? `<br><b>Catalogued</b> ${cat[0].replace('_', ' ')} · ${cat[1] || '–'} · corners ${cat[2].replace(/\|/g, ' ')}` +
          `<br><b>Material</b> ${lname}${src ? ' · ' + src.asset : ''}` : '';
      })();
  }

  return { material: mat, setMode, describe };
}

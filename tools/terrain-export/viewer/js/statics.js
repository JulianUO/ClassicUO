// Statics drawn as sprites with their original (or HD) art. Owner: statics thread.
import * as THREE from 'three';
import { $, loadImageRGBA } from './util.js';
import { projection } from './projection.js';

const HALF_TILE = 22;                                   // screen px from tile centre to its bottom corner
const glf = (v) => v.toFixed(8);

export function createStatics({ data, scene, renderer, light, mood, heights }) {
  const { cellM, zM } = data;
  const { K, DEPTH_Y, upA, upB } = projection(cellM, zM);
  const CORNER_BIAS = HALF_TILE * upB / DEPTH_Y;        // keeps the depth the bottom-corner anchor had
  let hidden = () => false, onChange = () => {};
  // Statics: original art drawn as sprites exactly where the client puts them.
  // The client anchors a static's bottom centre on the bottom corner of its tile
  // diamond (vertex x+1, y+1) lifted z * 4 px, which is 22 screen px below the tile
  // centre. Sprites hang from the tile centre, so they stay on their tile when the
  // view turns; the vertex shader builds each quad from the camera's pixel axes.
  let staticsMesh = null, staticsData = null;
  async function loadStatics() {
    const [data, spr] = await Promise.all([
      fetch('statics_data.json').then(r => r.json()),
      fetch('statics_sprites.json').then(r => r.json()),
    ]);
    const pages = await Promise.all(Array.from({ length: spr.pages }, (_, i) => loadImageRGBA(`statics_page_${i}.png`)));
    const P = spr.page_px;
    const all = new Uint8Array(P * P * 4 * spr.pages);
    pages.forEach((p, i) => all.set(p.data, i * P * P * 4));
    const tex = new THREE.DataArrayTexture(all, P, P, spr.pages);
    tex.colorSpace = THREE.NoColorSpace;
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.generateMipmaps = true;
    tex.needsUpdate = true;
    // Same pages with smooth filtering, for HD sprites (scale > 1); the originals stay crisp.
    const texHD = new THREE.DataArrayTexture(all, P, P, spr.pages);
    texHD.colorSpace = THREE.NoColorSpace;
    texHD.magFilter = THREE.LinearFilter;
    texHD.minFilter = THREE.LinearMipmapLinearFilter;
    texHD.generateMipmaps = true;
    texHD.anisotropy = renderer.capabilities.getMaxAnisotropy();
    texHD.needsUpdate = true;
    const bytes = Uint8Array.from(atob(data.base64), c => c.charCodeAt(0));
    staticsData = { dv: new DataView(bytes.buffer), n: data.count, spr: spr.sprites, P, tex };
    const nHD = spr.sprites.filter(s => (s[6] || 1) > 1).length;
    const n = data.count;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 12), 3));
    const offA = new Float32Array(n * 8), biasA = new Float32Array(n * 4), hideA = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) {
      const s = staticsData.spr[staticsData.dv.getUint16(i * 10, true)];
      const sc = s[6] || 1, w = s[4] / sc, h = s[5] / sc;   // HD sprites draw at their original size
      const prio = staticsData.dv.getUint8(i * 10 + 7);
      offA.set([-w / 2, -HALF_TILE, w / 2, -HALF_TILE, w / 2, h - HALF_TILE, -w / 2, h - HALF_TILE], i * 8);
      const b = CORNER_BIAS + 0.04 + prio * 0.0015 + (i % 64) * 0.00001;
      biasA.set([b, b, b, b], i * 4);
    }
    geo.setAttribute('off', new THREE.BufferAttribute(offA, 2));
    geo.setAttribute('bias', new THREE.BufferAttribute(biasA, 1));
    geo.setAttribute('hide', new THREE.BufferAttribute(hideA, 1));
    const uvp = new Float32Array(n * 12);
    const idx = new Uint32Array(n * 6);
    for (let i = 0; i < n; i++) {
      const s = staticsData.spr[staticsData.dv.getUint16(i * 10, true)];
      const [, page, sx, sy, w, h] = s;
      const u0 = sx / P, u1 = (sx + w) / P, v0 = sy / P, v1 = (sy + h) / P;
      // corners: bottom-left, bottom-right, top-right, top-left
      uvp.set([u0, v1, page, u1, v1, page, u1, v0, page, u0, v0, page], i * 12);
      const b = i * 4;
      idx.set([b, b + 1, b + 2, b, b + 2, b + 3], i * 6);
    }
    geo.setAttribute('uvp', new THREE.BufferAttribute(uvp, 3));
    const hdA = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) {
      const sc = staticsData.spr[staticsData.dv.getUint16(i * 10, true)][6] || 1;
      hdA.set([sc > 1 ? 1 : 0, sc > 1 ? 1 : 0, sc > 1 ? 1 : 0, sc > 1 ? 1 : 0], i * 4);
    }
    geo.setAttribute('hd', new THREE.BufferAttribute(hdA, 1));
    const cellA = new Float32Array(n * 8);
    for (let i = 0; i < n; i++) {
      const x = staticsData.dv.getInt16(i * 10 + 2, true) + 1, y = staticsData.dv.getInt16(i * 10 + 4, true) + 1;
      cellA.set([x, y, x, y, x, y, x, y], i * 8);
    }
    geo.setAttribute('cell', new THREE.BufferAttribute(cellA, 2));
    geo.setIndex(new THREE.BufferAttribute(idx, 1));
    const smat = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      uniforms: { ...light.uniforms, ...mood.uniforms, uPages: { value: tex }, uPagesHD: { value: texHD } },
      vertexShader: /* glsl */`
        in vec3 uvp; in vec2 cell; in float hd; in vec2 off; in float bias; in float hide;
        uniform mat3 uViewRot; out vec3 vUv; out vec2 vCell; out float vHD; out float vHeight;
        void main() {
          vUv = uvp; vCell = cell; vHD = hd; vHeight = position.y;
          mat3 toWorld = transpose(uViewRot);
          vec3 p = position + toWorld * (vec3(PX_R, 0.0, -PX_R) * off.x + vec3(PX_A, PX_B, PX_A) * off.y + vec3(1.0, DEPTH_Y, 1.0) * bias);
          gl_Position = hide > 0.5 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * modelViewMatrix * vec4(p, 1.0);
        }`.replace(/PX_R/g, glf(1 / (2 * K))).replace(/PX_A/g, glf(upA)).replace(/PX_B/g, glf(upB)).replace(/DEPTH_Y/g, glf(DEPTH_Y)),
      fragmentShader: /* glsl */`
        precision highp float; precision highp sampler2DArray;
        in vec3 vUv; in vec2 vCell; in float vHD; in float vHeight; uniform sampler2DArray uPages; uniform sampler2DArray uPagesHD; uniform int uMode; out vec4 outColor;
        LIGHT_GLSL
        void main() {
          vec4 c = mix(texture(uPages, vUv), texture(uPagesHD, vUv), vHD);
          if (c.a < mix(0.5, 0.3, vHD)) discard;
          vec4 g = groundAt(vCell);
          vec3 col;
          if (uMode == 2) {
            // Sprites face the camera: light them as a surface tilted toward the viewer.
            vec2 nr = turned(vec2(0.55));
            vec3 n = normalize(vec3(nr.x, 1.0, nr.y));
            col = toSrgb(aces(toLin(c.rgb) * lightAt(n, vec4(1.0, g.g, g.b, 1.0))));
            col = mix(vec3(dot(col, vec3(0.299, 0.587, 0.114))), col, 0.85);
          } else {
            col = c.rgb * (uTint + uLampCol * g.g * uLamp * 0.35);
          }
          outColor = vec4(applyMood(col, vCell, vHeight, g.g * uLamp), 1.0);
        }`.replace('LIGHT_GLSL', light.GLSL + mood.GLSL),
    });
    staticsMesh = new THREE.Mesh(geo, smat);
    staticsMesh.frustumCulled = false;
    scene.add(staticsMesh);
    placeStatics();
    $('staticsNote').textContent = n.toLocaleString() + (nHD ? ` (${nHD} HD graphics)` : '');
  }
  function placeStatics() {
    if (!staticsMesh) return;
    const { dv, n } = staticsData;
    const pos = staticsMesh.geometry.attributes.position.array;
    for (let i = 0; i < n; i++) {
      const o = i * 10;
      const x = dv.getInt16(o + 2, true), y = dv.getInt16(o + 4, true), z = dv.getInt8(o + 6);
      for (let k = 0; k < 4; k++) pos.set([(x + 0.5) * cellM, z * zM * heights.hScale, (y + 0.5) * cellM], i * 12 + k * 3);
    }
    staticsMesh.geometry.attributes.position.needsUpdate = true;
  }

  // Hide the sprites of the graphics something else draws (volumes).
  function applyHidden() {
    if (!staticsMesh) return;
    const { dv, n, spr } = staticsData;
    const a = staticsMesh.geometry.attributes.hide;
    for (let i = 0; i < n; i++) a.array.fill(hidden(spr[dv.getUint16(i * 10, true)][0]) ? 1 : 0, i * 4, i * 4 + 4);
    a.needsUpdate = true;
  }

  $('statics').onchange = async (e) => {
    if (e.target.checked && !staticsMesh) {
      $('staticsNote').textContent = 'loading…';
      try { await loadStatics(); applyHidden(); } catch (err) { $('staticsNote').textContent = 'failed to load'; console.error(err); return; }
    }
    if (staticsMesh) staticsMesh.visible = e.target.checked;
      onChange(e.target.checked);
  };

  return {
    place: placeStatics,
    get data() { return staticsData; },        // { dv, n, spr, P }, null until "Draw statics" is ticked
    hide(fn) { hidden = fn; applyHidden(); },
    onToggle(fn) { onChange = fn; },
  };
}

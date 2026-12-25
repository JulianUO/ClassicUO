// Sun, moon, lamps, ground occlusion and terrain shadows, time of day. Owner: regional mood thread.
import * as THREE from 'three';
import { $ } from './util.js';

export function createLight({ VW, VH, cellM, zM, zRaw, lightList }, heights) {
  // Ground light, one texel per map vertex: R = ambient occlusion from the original
  // heights (hollows and the foot of cliffs get less sky), G = torch and fire light,
  // B = sunlit (0 where a hill or cliff casts a shadow for the current sun).
  const ground = new Uint8Array(VW * VH * 4);
  {
    const RAD = 4;
    for (let y = 0; y < VH; y++) for (let x = 0; x < VW; x++) {
      const h = zRaw[y * VW + x];
      let occ = 0, n = 0;
      for (let dy = -RAD; dy <= RAD; dy++) for (let dx = -RAD; dx <= RAD; dx++) {
        const d = Math.hypot(dx, dy);
        if (d === 0 || d > RAD) continue;
        const xx = Math.min(VW - 1, Math.max(0, x + dx)), yy = Math.min(VH - 1, Math.max(0, y + dy));
        const rise = (zRaw[yy * VW + xx] - h) * zM / (d * cellM);
        occ += Math.max(0, Math.atan(rise)) / (Math.PI / 2); n++;
      }
      ground[(y * VW + x) * 4] = Math.round(255 * Math.max(0.35, 1 - 1.6 * occ / n));
      let top = -128;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
        const xx = Math.min(VW - 1, Math.max(0, x + dx)), yy = Math.min(VH - 1, Math.max(0, y + dy));
        top = Math.max(top, zRaw[yy * VW + xx]);
      }
      ground[(y * VW + x) * 4 + 3] = top + 128;
    }
    const LR = 6;
    const lamp = new Float32Array(VW * VH);
    for (const [lx, ly] of lightList) {
      for (let dy = -LR; dy <= LR; dy++) for (let dx = -LR; dx <= LR; dx++) {
        const x = lx + 1 + dx, y = ly + 1 + dy;
        if (x < 0 || y < 0 || x >= VW || y >= VH) continue;
        const t = Math.max(0, 1 - Math.hypot(dx, dy) / LR);
        lamp[y * VW + x] += t * t;
      }
    }
    for (let i = 0; i < VW * VH; i++) { ground[i * 4 + 1] = Math.round(255 * Math.min(1, lamp[i])); ground[i * 4 + 2] = 255; }
  }
  const groundTex = new THREE.DataTexture(ground, VW, VH, THREE.RGBAFormat, THREE.UnsignedByteType);
  groundTex.minFilter = groundTex.magFilter = THREE.LinearFilter;
  groundTex.colorSpace = THREE.NoColorSpace;
  groundTex.needsUpdate = true;
  // Terrain shadows: march from each vertex toward the sun over the original heights.
  function castShadows(dir) {
    const elev = Math.asin(Math.min(1, Math.max(-1, dir.y)));
    const hx = dir.x, hz = dir.z, hl = Math.hypot(hx, hz) || 1;
    const sx = hx / hl, sy = hz / hl, rise = Math.tan(Math.max(elev, 0.02)) * cellM / zM; // z per cell
    for (let y = 0; y < VH; y++) for (let x = 0; x < VW; x++) {
      const h0 = zRaw[y * VW + x] * heights.hScale + 0.5;
      let lit = 1;
      for (let d = 0.75; d < 40; d += 0.75) {
        const ray = h0 + d * rise;
        if (ray > 127) break;
        const xx = Math.round(x + sx * d), yy = Math.round(y + sy * d);
        if (xx < 0 || yy < 0 || xx >= VW || yy >= VH) break;
        const over = zRaw[yy * VW + xx] * heights.hScale - ray;
        if (over > 0) { lit = Math.min(lit, Math.max(0, 1 - over / 3)); if (lit === 0) break; }
      }
      ground[(y * VW + x) * 4 + 2] = Math.round(255 * lit);
    }
    groundTex.needsUpdate = true;
  }

  // Light shared by the terrain and the statics.
  const L = {
    uSunDir: { value: new THREE.Vector3(0, 1, 0) }, uSunCol: { value: new THREE.Vector3(1, 1, 1) },
    uAmbSky: { value: new THREE.Vector3(0.4, 0.45, 0.55) }, uAmbGround: { value: new THREE.Vector3(0.2, 0.18, 0.15) },
    uLampCol: { value: new THREE.Vector3(1.6, 0.85, 0.35) }, uLamp: { value: 0 },
    uTint: { value: new THREE.Vector3(1, 1, 1) }, uExposure: { value: 0.85 },
    uViewRot: { value: new THREE.Matrix3() },   // set by camera.js: the camera's turn, world -> view
    uMode: { value: 2 },                        // 0 tile art, 1 texmaps, 2 Modern, 3 Types (set by terrain.js)
    uZ: { value: zM }, uGround: { value: groundTex }, uVSize: { value: new THREE.Vector2(VW, VH) }, uTime: { value: 0 },
  };
  const GLSL = /* glsl */`
    uniform vec3 uSunDir; uniform vec3 uSunCol; uniform vec3 uAmbSky; uniform vec3 uAmbGround;
    uniform vec3 uLampCol; uniform float uLamp; uniform vec3 uTint; uniform float uExposure;
    uniform sampler2D uGround; uniform vec2 uVSize; uniform float uTime; uniform float uZ; uniform mat3 uViewRot;
    // A world (x, z) direction of the classic view, turned with the camera.
    vec2 turned(vec2 v) { return (transpose(uViewRot) * vec3(v.x, 0.0, v.y)).xz; }
    vec3 toLin(vec3 c) { return pow(c, vec3(2.2)); }
    vec3 toSrgb(vec3 c) { return pow(c, vec3(1.0 / 2.2)); }
    // Identity up to the shoulder: at full light a texture shows its own colour; only highlights roll off.
    vec3 aces(vec3 x) { x *= uExposure; vec3 hi = max(x - 0.85, 0.0); return min(x, vec3(0.85)) + 0.15 * (1.0 - exp(-hi / 0.15)); }
    vec4 groundAt(vec2 v) { return texture(uGround, (v + 0.5) / uVSize); }
    vec3 lightAt(vec3 n, vec4 g) {
      vec3 amb = mix(uAmbGround, uAmbSky, clamp(n.y * 0.5 + 0.5, 0.0, 1.0));
      float sun = max(dot(n, uSunDir), 0.0) * g.b;
      return amb * g.r + uSunCol * sun * mix(0.6, 1.0, g.r) + uLampCol * g.g * uLamp;
    }`;

  // Time of day: the sun rises in the east (+x), crosses the south (+y) and sets in
  // the west; at night a cool moon lights the land and torches come on.
  const lerp3 = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  function lightFor(h) {
    const a = (h - 6) / 12 * Math.PI;
    const e = Math.sin(a);
    const day = sstep(-0.12, 0.3, e), sunI = sstep(-0.04, 0.12, e), warm = 1 - sstep(0.05, 0.45, e);
    const sunDir = new THREE.Vector3(Math.cos(a), Math.max(e, 0.05) * 1.1, 0.45).normalize();
    const moonDir = new THREE.Vector3(-0.35, 0.85, 0.4).normalize();
    let sunCol = lerp3([1.0, 0.95, 0.85], [1.0, 0.5, 0.22], warm).map(v => v * 2.2 * sunI);
    const moonI = 1 - sstep(-0.15, 0.02, e);
    const night = moonI > sunI;
    if (night) sunCol = [0.16, 0.22, 0.42].map(v => v * moonI);
    const sky = lerp3([0.05, 0.075, 0.15], lerp3([0.32, 0.38, 0.5], [0.42, 0.33, 0.32], warm * 0.6), day);
    const gnd = sky.map((v, i) => v * [0.55, 0.5, 0.42][i]);
    return { dir: night ? moonDir : sunDir, sunCol, sky, gnd, lamp: 1 - sstep(-0.02, 0.22, e) };
  }
  const flatLight = (l) => l.sky.map((v, i) => v + l.sunCol[i] * Math.max(l.dir.y, 0));
  const noonFlat = flatLight(lightFor(12));
  let shadowTimer = 0, lastTime = 13;
  function setTime(h) {
    const l = lightFor(h);
    L.uSunDir.value.copy(l.dir);
    L.uSunCol.value.set(...l.sunCol); L.uAmbSky.value.set(...l.sky); L.uAmbGround.value.set(...l.gnd);
    L.uLamp.value = l.lamp;
    const lvl = +$('lvl').value; $('lval').textContent = lvl;
    L.uExposure.value = (1 / Math.max(...noonFlat)) * Math.pow(lvl / 30, 1.6);
    lastTime = h;
    const fl = flatLight(l);
    L.uTint.value.set(...fl.map((v, i) => Math.min(1.05, Math.pow(v / noonFlat[i], 1 / 2.2))));
    const hh = Math.floor(h) % 24, mm = Math.round((h % 1) * 60);
    $('tval').textContent = `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
    clearTimeout(shadowTimer);
    shadowTimer = setTimeout(() => castShadows(l.dir), 30);
  }

  return {
    uniforms: L, GLSL, setTime,
    refresh() { setTime(lastTime); },
  };
}

// Water: real geometry, not paint on the ground. Owner: water / coast thread.
//
//  - The sea has a real bed: carveBed() lowers the open-sea vertices (water_bed.png, exported by
//    export_water.py) when the data loads. Rivers, lakes and harbours already have one: the map's own
//    land sits about 10 z under the water static, so the bank is simply higher than the water.
//  - Each water cell is a flat quad at the cell's water level (water_cells.png, alpha = z + 128), plus a
//    ring of dry cells where the ground reaches up to that level, so the surface meets the bank inside
//    the cell instead of stopping at its edge. Corners share the mean level of the cells around them.
//  - The shader reads the real depth (level minus the terrain the viewer shows, from a height texture)
//    and drives colour, clarity, foam and the shoreline with it. The waterline is the true contour of
//    banks, cliffs and slopes, and nothing depends on the camera, so it holds when the view turns.
//  - Look: the client's Water.fx (sea, harbour / lake and clear river water, waves, caustics, glints,
//    foam, UO's crisp shore line) with its painted shore distance replaced by depth.
//
// ctx: { THREE, scene, data, light, mood, heights }. main.js adds `mesh` to the scene, calls update(seconds)
// every frame and setHeights() when the height scale or smoothing changes.
// The ground shader still calls simpleWater() (used when "Custom water" is off) and overWater()
// (now a pass-through) from GLSL; with the water mesh on it swaps class water for seabed (uWaterStyle).
import * as THREE from 'three';
import { $ } from './util.js';

// Lowers the sea-bed vertices of zRaw in place. Returns how many it changed.
export function carveBed(zRaw, bedImg, VW, VH) {
  if (!bedImg || bedImg.width !== VW || bedImg.height !== VH) return 0;
  let n = 0;
  for (let i = 0; i < VW * VH; i++) {
    const c = bedImg.data[i * 4];
    if (c) { zRaw[i] = Math.max(-128, zRaw[i] - c); n++; }
  }
  return n;
}

const VERT = /* glsl */`
  uniform float uZ;
  out vec3 vPos; out float vLevel;
  void main() {
    vLevel = position.y * uZ;
    vPos = vec3(position.x, vLevel, position.z);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(vPos, 1.0);
  }`;

const FRAG = (lightGLSL, moodGLSL) => /* glsl */`
  precision highp float; precision highp int;
  in vec3 vPos; in float vLevel;
  ${lightGLSL}
  ${moodGLSL}
  uniform sampler2D uWaterField; uniform sampler2D uHeights;
  uniform vec2 uHSize; uniform float uSub; uniform float uCell;
  out vec4 outColor;

  // Terrain height (m) at cell coordinates c: bilinear over the height texture.
  float terrainH(vec2 c) {
    vec2 f = clamp(c * uSub, vec2(0.0), uHSize - 1.001);
    ivec2 i = ivec2(floor(f)); vec2 t = fract(f);
    float a = texelFetch(uHeights, i, 0).r, b = texelFetch(uHeights, i + ivec2(1, 0), 0).r;
    float d = texelFetch(uHeights, i + ivec2(0, 1), 0).r, e = texelFetch(uHeights, i + ivec2(1, 1), 0).r;
    return mix(mix(a, b, t.x), mix(d, e, t.x), t.y);   // metres, already scaled
  }

  const vec4 SHORE_FADE = vec4(0.10, 0.22, 1.818, 2.35);   // -, foam amount, foam falloff, foam speed
  const vec4 SHORE_RIM = vec4(0.10, 0.04, 0.10, 0.68);     // crisp UO foam line: amount, -, -, wobble
  const vec4 SURF = vec4(1.0, 0.75, 1.0, 1.0);             // opacity, waves, caustics, specular
  const vec2 SURF2 = vec2(1.0, 0.75);                      // sky reflection, rim brightness
  const float DEEP_M = 2.2;                                 // depth (m) at which the water reads as deep

  vec2 wWave(vec2 p, vec2 dir, float freq, float speed, float amp) {
    float ph = dot(dir, p) * freq + uTime * speed;
    return dir * (cos(ph) * (1.0 + 0.35 * sin(ph)) * amp * freq);
  }
  vec2 wGradient(vec2 p) {
    vec2 warp = vec2(
      sin(p.y * 1.9 + uTime * 0.70) + 0.40 * sin(p.x * 3.1 - uTime * 0.95),
      cos(p.x * 1.7 - uTime * 0.60) + 0.40 * cos(p.y * 2.9 + uTime * 0.85));
    p += warp * 0.28;
    vec2 g = vec2(0.0);
    g += wWave(p, vec2( 0.939,  0.342), 2.30, 1.25, 0.065);
    g += wWave(p, vec2(-0.380,  0.925), 3.50, 1.65, 0.045);
    g += wWave(p, vec2( 0.766, -0.643), 5.20, 2.10, 0.030);
    g += wWave(p, vec2(-0.924, -0.383), 8.00, 2.65, 0.018);
    g += wWave(p, vec2( 0.383,  0.924), 12.0, 3.30, 0.012);
    return g;
  }
  float wCaustic(vec2 p) {
    vec2 q = p * 1.8;
    float a = sin(q.x * 2.0 + uTime * 1.10) + sin(q.y * 1.8 - uTime * 0.90)
            + sin((q.x + q.y) * 1.4 + uTime * 0.75) + sin((q.x - q.y) * 2.2 - uTime * 0.60);
    return pow(clamp(1.0 - abs(sin(a * 1.05)), 0.0, 1.0), 7.0);
  }

  void main() {
    vec2 p = vPos.xz / uCell;
    float depth = vLevel - terrainH(p);               // metres of water above the ground here
    if (depth <= 0.0) discard;

    ivec2 ci = ivec2(floor(p));
    vec4 wf = texture(uWaterField, (p + 0.5) / uVSize);
    float clearWater = wf.g;
    float shadow = wf.b;
    float sunlit = texture(uGround, (p + 0.5) / uVSize).b;

    float d01 = clamp(depth / DEEP_M, 0.0, 1.0);       // 0 at the bank, 1 in deep water
    float depth01 = smoothstep(0.0, 1.0, d01);

    vec2 g = wGradient(p) * SURF.y;
    vec3 N = normalize(vec3(-g.x, -g.y, 1.0));
    const vec3 V = vec3(0.5121, 0.5121, 0.6891);
    vec3 L = normalize(vec3(-0.45, -0.30, 0.84));   // fixed in the map's own frame, so it holds when the camera turns
    float fresnel = 0.04 + 0.35 * pow(1.0 - clamp(dot(N, V), 0.0, 1.0), 3.0);
    float diffuse = 0.82 + 0.30 * dot(N, L);

    // Three kinds of water, blended continuously: sea, harbour / lake statics, clear rivers.
    vec3 mapColor = mix(vec3(0.040, 0.280, 0.440), vec3(0.032, 0.210, 0.360), clamp(depth01 * 1.4, 0.0, 1.0));
    mapColor = mix(mapColor, vec3(0.024, 0.145, 0.280), clamp(depth01 * 1.4 - 0.4, 0.0, 1.0)) * diffuse;
    float mapAlpha = mix(0.88, 0.98, smoothstep(0.04, 0.35, d01));
    vec3 tradColor = mix(vec3(0.045, 0.310, 0.460), vec3(0.030, 0.220, 0.360), smoothstep(0.0, 0.75, d01)) * diffuse;
    float tradAlpha = mix(0.88, 0.96, smoothstep(0.04, 0.40, d01));
    vec3 clearColor = mix(vec3(0.055, 0.380, 0.480), vec3(0.036, 0.270, 0.400), smoothstep(0.0, 0.70, d01)) * diffuse;
    float clearAlpha = mix(0.80, 0.92, smoothstep(0.04, 0.40, d01));

    vec2 uvn = vec2(
      sin(p.x * 0.45 + p.y * 0.35 + uTime * 0.25) * 0.08 + sin(p.y * 0.9 - uTime * 0.35) * 0.03,
      cos(p.x * 0.35 - p.y * 0.45 - uTime * 0.20) * 0.08 + cos(p.x * 0.8 + uTime * 0.30) * 0.03);
    float cw = clamp(clearWater + uvn.x + uvn.y, 0.0, 1.0);
    vec3 color; float alpha;
    if (cw < 0.5) { float t = smoothstep(0.0, 1.0, cw * 2.0); color = mix(mapColor, tradColor, t); alpha = mix(mapAlpha, tradAlpha, t); }
    else { float t = smoothstep(0.0, 1.0, (cw - 0.5) * 2.0); color = mix(tradColor, clearColor, t); alpha = mix(tradAlpha, clearAlpha, t); }

    // Caustics dance on the bed in shallow water.
    float causticMask = clamp(cw * 0.85 + (1.0 - depth01) * 0.5, 0.0, 1.0);
    color += wCaustic(p) * causticMask * 0.09 * SURF.z * mix(vec3(0.50, 0.80, 0.95), vec3(0.70, 0.99, 0.95), cw);
    shadow = clamp(shadow + (1.0 - sunlit) * 0.35, 0.0, 1.0);
    color *= 1.0 - 0.70 * shadow;

    vec3 R = reflect(-L, N);
    float specBase = pow(clamp(dot(R, V), 0.0, 1.0), 90.0);
    float sparkleN = sin(p.x * 12.0 + uTime * 2.0) * cos(p.y * 12.0 - uTime * 1.7);
    float sparkle = pow(clamp(sparkleN * 0.5 + 0.5, 0.0, 1.0), 5.0) * specBase;
    float spec = (specBase * 0.40 + sparkle * 0.60) * 0.45 * SURF.w * (1.0 - 0.85 * shadow);
    color = mix(color, vec3(0.55, 0.76, 0.95), clamp(fresnel * (0.35 + 0.65 * depth01) * SURF2.x, 0.0, 1.0));

    // The bed shows through shallow water: clarity grows with depth (Beer-Lambert), and the
    // surface fades to nothing exactly where it meets the ground.
    alpha = clamp(alpha * SURF.x, 0.0, 1.0) * (1.0 - exp(-depth / 0.42)) * smoothstep(0.0, 0.035, depth);

    // Soft foam where the water is thin, plus UO's crisp shore line a hand's width out.
    float foamT = uTime * SHORE_FADE.w;
    float foamNoise = sin(foamT * 1.5 + p.x * 2.8 + sin(p.y * 3.0)) * cos(foamT * 1.2 + p.y * 2.9);
    float foam = exp(-depth * 5.5) * SHORE_FADE.y * 1.6 * clamp(foamNoise * 0.5 + 0.6, 0.0, 1.0);
    color = mix(color, vec3(0.92, 0.96, 0.98), clamp(foam * (1.0 - 0.5 * shadow), 0.0, 1.0));
    float wob = (sin(p.x * 3.1 + foamT * 0.9 + sin(p.y * 2.3)) * cos(p.y * 2.7 - foamT * 0.7)) * SHORE_RIM.w * 0.03;
    float rimD = abs(depth - (0.07 + wob));
    float rim = clamp((1.0 - smoothstep(0.015, 0.045, rimD)) * SHORE_RIM.x * 3.0 * (1.0 - 0.5 * shadow), 0.0, 1.0);

    vec3 rgb = color * alpha + spec * vec3(1.0, 0.96, 0.85) * alpha;
    rgb = rgb * (1.0 - rim) + vec3(0.88, 0.94, 0.98) * SURF2.y * rim;
    alpha = alpha * (1.0 - rim) + rim;

    rgb = rgb * uTint + uLampCol * uLamp * 0.04 * alpha;
    // applyMood works on straight colour; water stays premultiplied for the blend.
    vec3 straight = rgb / max(alpha, 1e-3);
    straight = applyMood(straight, p, vLevel, 0.0);
    outColor = vec4(straight * alpha, alpha);
  }`;


export function createWater({ scene, data, light, mood, heights }) {
  const { waterFieldImg, waterCellsImg, W, H, VW, VH, cellM, zRaw } = data;
  const hasWater = !!(waterFieldImg && waterCellsImg);
  const uniforms = { uWaterStyle: { value: hasWater ? 1 : 0 } };
  const SUB = 4;                                   // height samples per cell for the depth test
  const HW = W * SUB + 1, HH = H * SUB + 1;

  // Plain fallback: the ground shader's own water when "Custom water" is off.
  const GLSL = /* glsl */`
      uniform int uWaterStyle;
      // The plain water used when "Custom water" is off (Modern look, linear light).
      vec3 simpleWater(vec2 c, vec3 alb, vec4 g, bool shore, float near) {
        float tm = uTime;
        vec2 w = vec2(0.0);
        w += vec2(1.0, 0.6) * cos(dot(c, vec2(1.0, 0.6)) * 2.1 + tm * 1.1) * 0.10;
        w += vec2(-0.7, 1.0) * cos(dot(c, vec2(-0.7, 1.0)) * 3.7 + tm * 1.6) * 0.07;
        w += vec2(0.4, -1.0) * cos(dot(c, vec2(0.4, -1.0)) * 7.3 + tm * 2.4) * 0.05;
        w += (vec2(vnoise(c * 3.0 + tm * 0.4), vnoise(c * 3.0 + 31.0 - tm * 0.4)) - 0.5) * 0.25;
        vec3 wn = normalize(vec3(-w.x, 1.0, -w.y));
        vec2 vr = turned(vec2(1.0));
      vec3 V = normalize(vec3(vr.x, 1.1, vr.y));
        float fres = 0.04 + 0.96 * pow(1.0 - max(dot(wn, V), 0.0), 5.0);
        vec3 deep = vec3(0.004, 0.018, 0.035);
        vec3 body = mix(deep, alb * 0.35, 0.25) * (uAmbSky + uSunCol * 0.25);
        vec3 hv = normalize(uSunDir + V);
        float spec = pow(max(dot(wn, hv), 0.0), 90.0) * g.b;
        vec3 land = body + uAmbSky * 0.5 * fres + uSunCol * spec * 1.2 + uLampCol * g.g * uLamp * 0.15;
        if (shore) land += (uAmbSky + uSunCol * 0.4) * near * (0.55 + 0.45 * sin(c.x * 9.0 + c.y * 7.0 + uTime * 1.5)) * 0.5;   // foam on the waterline
      return land;
      }
      vec3 overWater(vec3 col, vec2 c, ivec2 ci, vec3 gn, vec4 g) { return col; }`;

  if (!hasWater) { $('waterStyle').disabled = true; return { uniforms, GLSL, mesh: null, update() {}, setHeights() {} }; }

  const cells = waterCellsImg.data;
  // Which cells carry a quad, and at what level (see the header).
  const level = new Float32Array(W * H), has = new Uint8Array(W * H);
  for (let i = 0; i < W * H; i++) if (cells[i * 4]) { has[i] = 1; level[i] = cells[i * 4 + 3] - 128; }
  const top = (x, y) => Math.max(zRaw[y * VW + x], zRaw[y * VW + x + 1], zRaw[(y + 1) * VW + x], zRaw[(y + 1) * VW + x + 1]);
  let frontier = has.slice();
  for (let r = 0; r < 2; r++) {
    const next = frontier.slice(), lv = level.slice();
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const i = y * W + x;
      if (has[i]) continue;
      let sum = 0, n = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const xx = x + dx, yy = y + dy;
        if (xx < 0 || yy < 0 || xx >= W || yy >= H) continue;
        const j = yy * W + xx;
        if (frontier[j]) { sum += level[j]; n++; }
      }
      if (!n) continue;
      const l = sum / n;
      if (top(x, y) >= l - 1) { next[i] = 1; lv[i] = l; }
    }
    for (let i = 0; i < W * H; i++) if (next[i] && !has[i]) { has[i] = 1; level[i] = lv[i]; }
    frontier = next;
  }
  // Corner level: mean of the original water cells around it, else of the spread cells.
  const sum = new Float32Array(VW * VH), cnt = new Uint8Array(VW * VH);
  const sumS = new Float32Array(VW * VH), cntS = new Uint8Array(VW * VH);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = y * W + x;
    if (!has[i]) continue;
    const orig = cells[i * 4] > 0;
    for (const [dx, dy] of [[0, 0], [1, 0], [0, 1], [1, 1]]) {
      const v = (y + dy) * VW + x + dx;
      if (orig) { sum[v] += level[i]; cnt[v]++; } else { sumS[v] += level[i]; cntS[v]++; }
    }
  }
  const pos = new Float32Array(VW * VH * 3);
  for (let y = 0; y < VH; y++) for (let x = 0; x < VW; x++) {
    const v = y * VW + x;
    pos[v * 3] = x * cellM; pos[v * 3 + 1] = cnt[v] ? sum[v] / cnt[v] : (cntS[v] ? sumS[v] / cntS[v] : 0); pos[v * 3 + 2] = y * cellM;
  }
  let nq = 0;
  for (let i = 0; i < W * H; i++) if (has[i]) nq++;
  const idx = new Uint32Array(nq * 6);
  let k = 0;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!has[y * W + x]) continue;
    const a = y * VW + x, b = a + 1, c = a + VW, d = c + 1;
    idx[k++] = a; idx[k++] = c; idx[k++] = d; idx[k++] = a; idx[k++] = d; idx[k++] = b;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(W * cellM / 2, 0, H * cellM / 2), W * cellM);
  geo.boundingBox = new THREE.Box3(new THREE.Vector3(0, -50, 0), new THREE.Vector3(W * cellM, 50, H * cellM));

  const fieldTex = new THREE.DataTexture(new Uint8Array(waterFieldImg.data.buffer), waterFieldImg.width, waterFieldImg.height, THREE.RGBAFormat, THREE.UnsignedByteType);
  fieldTex.minFilter = fieldTex.magFilter = THREE.LinearFilter; fieldTex.colorSpace = THREE.NoColorSpace; fieldTex.needsUpdate = true;
  const hUniforms = { uHeights: { value: null }, uHSize: { value: new THREE.Vector2(HW, HH) }, uSub: { value: SUB }, uCell: { value: cellM } };
  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    uniforms: { ...light.uniforms, ...mood.uniforms, ...hUniforms, uWaterField: { value: fieldTex } },
    vertexShader: VERT, fragmentShader: FRAG(light.GLSL, mood.GLSL),
    transparent: true, depthWrite: false, depthTest: true, side: THREE.DoubleSide,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
    blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 2;

  // The terrain the viewer shows (height scale and smoothing included), in metres, for the depth test.
  function setHeights() {
    const hs = new Float32Array(HW * HH);
    for (let j = 0; j < HH; j++) for (let i = 0; i < HW; i++) hs[j * HW + i] = heights.heightAt(i / SUB * cellM, j / SUB * cellM);
    const t = new THREE.DataTexture(hs, HW, HH, THREE.RedFormat, THREE.FloatType);
    t.minFilter = t.magFilter = THREE.NearestFilter; t.generateMipmaps = false; t.needsUpdate = true;
    const old = hUniforms.uHeights.value;
    hUniforms.uHeights.value = t;
    if (old) old.dispose();
  }
  setHeights();
  $('waterStyle').onchange = (e) => { uniforms.uWaterStyle.value = e.target.checked ? 1 : 0; mesh.visible = e.target.checked; };

  return { uniforms, GLSL, mesh, update() {}, setHeights };
}

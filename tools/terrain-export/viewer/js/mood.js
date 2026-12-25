// Mood of each area. Owner: regional mood thread.
//   applyMood(col, cell, height, lampGlow)  last step of everything drawn (land, water, statics).
//     col = sRGB colour, cell = region cell coordinates (map cell = region origin + cell),
//     height = metres above z 0, lampGlow = 0..1 torch and fire light reaching the point.
//   update(cellX, cellY)  called every frame with the cell at the centre of the view.
//
// Which area gets which mood lives in ../felucca_moods.json (map cells, so it is the same
// for any renderer; ../../bake_moods.py turns it into textures). Here it is baked over the
// viewer's region into four layers and applied by world position, so it holds at any angle.
import * as THREE from 'three';
import { $ } from './util.js';

const STEP = 2;                                   // map cells per mood texel
const FIELDS = ['tint', 'exposure', 'shadow', 'saturation', 'mist', 'mistAmount', 'contrast', 'lamp', 'vignette'];
const vector = (m) => FIELDS.flatMap(f => m[f]);
const AT = { vignette: 14 };                      // offset of a field in vector()

function noise(x, y) {
  const h = (ix, iy) => {
    let n = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263)) >>> 0;
    n = Math.imul(n ^ (n >>> 13), 1274126177) >>> 0;
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  };
  const ix = Math.floor(x), iy = Math.floor(y);
  let fx = x - ix, fy = y - iy;
  fx *= fx * (3 - 2 * fx); fy *= fy * (3 - 2 * fy);
  const a = h(ix, iy), b = h(ix + 1, iy), c = h(ix, iy + 1), d = h(ix + 1, iy + 1);
  return (a + (b - a) * fx) * (1 - fy) + (c + (d - c) * fx) * fy;
}

// 0..1 of a region at a map cell: 0.5 on its edge, fading over `feather` cells.
// The same maths as weight() in bake_moods.py.
function weight(r, x, y) {
  const f = r.feather ?? 48;
  if (f) {   // bend the outline so borders do not read as rectangles
    const nx = x + (noise(x / 37, y / 37) - 0.5) * f * 0.8;
    y += (noise(x / 37 + 19, y / 37 + 7) - 0.5) * f * 0.8;
    x = nx;
  }
  let d = 1e9;
  for (const [rx, ry, rw, rh] of r.rects || []) {
    const qx = Math.abs(x - (rx + rw / 2)) - rw / 2, qy = Math.abs(y - (ry + rh / 2)) - rh / 2;
    d = Math.min(d, Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0));
  }
  for (const [cx, cy, rad] of r.circles || []) d = Math.min(d, Math.hypot(x - cx, y - cy) - rad);
  if (!f) return d <= 0 ? 1 : 0;
  const t = Math.min(1, Math.max(0, 0.5 - d / f));
  return t * t * (3 - 2 * t);
}

// Regions that can reach the rectangle (x0, y0)..(x1, y1).
function near(regions, x0, y0, x1, y1) {
  return regions.filter(r => {
    const pad = (r.feather ?? 48) * 1.6;
    const boxes = [...(r.rects || []).map(([x, y, w, h]) => [x, y, x + w, y + h]),
      ...(r.circles || []).map(([x, y, q]) => [x - q, y - q, x + q, y + q])];
    return boxes.some(([a, b, c, d]) => a - pad < x1 && c + pad > x0 && b - pad < y1 && d + pad > y0);
  });
}

export function createMood(data) {
  const { R } = data;
  const mw = Math.ceil(R.w / STEP), mh = Math.ceil(R.h / STEP);
  const half = new Uint16Array(mw * mh * 4 * 4);
  const vig = new Float32Array(mw * mh);
  const tex = new THREE.DataArrayTexture(half, mw, mh, 4);
  tex.format = THREE.RGBAFormat;
  tex.type = THREE.HalfFloatType;
  tex.minFilter = tex.magFilter = THREE.LinearFilter;
  tex.colorSpace = THREE.NoColorSpace;

  const uniforms = {
    uMoodTex: { value: tex }, uMoodSize: { value: new THREE.Vector2(mw * STEP, mh * STEP) },
    uMoodOrigin: { value: new THREE.Vector2(R.x, R.y) },
    uMoodAmount: { value: 0 },                     // 0 until the mood file has loaded
    uMoodSplit: { value: 0 },                      // device px: left of this the mood is off (compare)
  };
  const GLSL = /* glsl */`
    uniform highp sampler2DArray uMoodTex; uniform vec2 uMoodSize; uniform vec2 uMoodOrigin;
    uniform float uMoodAmount; uniform float uMoodSplit;
    float moodHash(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
    float moodNoise(vec2 p) {
      vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
      return mix(mix(moodHash(i), moodHash(i + vec2(1.0, 0.0)), f.x), mix(moodHash(i + vec2(0.0, 1.0)), moodHash(i + 1.0), f.x), f.y);
    }
    vec3 applyMood(vec3 col, vec2 cell, float height, float lampGlow) {
      if (uMoodAmount <= 0.0 || gl_FragCoord.x < uMoodSplit) return col;
      vec2 uv = cell / uMoodSize;
      vec4 a = texture(uMoodTex, vec3(uv, 0.0));   // tint, exposure
      vec4 b = texture(uMoodTex, vec3(uv, 1.0));   // shadow, saturation
      vec4 c = texture(uMoodTex, vec3(uv, 2.0));   // mist colour, mist amount
      vec4 d = texture(uMoodTex, vec3(uv, 3.0));   // contrast, lamp, vignette
      float night = uLamp;
      const vec3 LUM = vec3(0.299, 0.587, 0.114);
      // Moods are daylight grades; the night is dark enough already, so ease the darkening
      // and the contrast (which would crush what little light is left), keeping the hue.
      vec3 m = col * mix(a.a, max(a.a, 1.0), 0.8 * night);
      m = mix(vec3(dot(m, LUM)), m, b.a);
      m = (m - 0.4) * mix(d.r, min(d.r, 0.97), night) + 0.4;
      m *= a.rgb;
      float k = clamp(1.0 - dot(m, LUM), 0.0, 1.0);
      m = max(m + b.rgb * k * k, 0.0);
      // Torch light keeps its own warmth through a sombre grade.
      m += col * vec3(0.9, 0.55, 0.22) * lampGlow * max(d.g - 1.0, 0.0);
      if (c.a > 0.001) {                           // ground mist drifting over the map
        vec2 w = (uMoodOrigin + cell) * 0.11 + vec2(uTime * 0.05, uTime * 0.02);
        float n = moodNoise(w) * 0.65 + moodNoise(w * 2.7 - uTime * 0.07) * 0.35;
        m = mix(m, c.rgb * mix(1.0, 0.35, night), c.a * smoothstep(0.3, 0.8, n));
      }
      return clamp(mix(col, m, uMoodAmount), 0.0, 1.0);
    }`;

  let file = null, forced = '', vigNow = 0.45, shown = null, dirty = false;

  function bake() {
    const { moods, regions } = file;
    const base = vector(moods[forced || file.default]);
    const list = forced ? [] : near(regions, R.x, R.y, R.x + R.w, R.y + R.h);
    const vecs = list.map(r => vector(moods[r.mood]));
    const v = new Array(base.length);
    for (let j = 0; j < mh; j++) for (let i = 0; i < mw; i++) {
      const x = R.x + (i + 0.5) * STEP, y = R.y + (j + 0.5) * STEP;
      for (let q = 0; q < base.length; q++) v[q] = base[q];
      list.forEach((r, n) => {
        const k = weight(r, x, y);
        if (k > 0) for (let q = 0; q < base.length; q++) v[q] += (vecs[n][q] - v[q]) * k;
      });
      const at = j * mw + i;
      // v: tint 0-2, exposure 3, shadow 4-6, saturation 7, mist 8-10, amount 11, contrast 12, lamp 13, vignette 14
      for (let q = 0; q < 15; q++) half[((q >> 2) * mw * mh + at) * 4 + (q & 3)] = THREE.DataUtils.toHalfFloat(v[q]);
      vig[at] = v[AT.vignette];
    }
    tex.needsUpdate = true;
    dirty = true;
  }

  // ---- panel: the area under the view, and the controls to compare and try moods.
  const style = document.createElement('style');
  style.textContent = `
    #moodCard { top: calc(12px + env(safe-area-inset-top, 0px)); right: max(16px, env(safe-area-inset-right, 0px));
      width: min(250px, calc(100vw - 32px)); padding: 12px 14px; display: grid; gap: 10px; }
    #moodZone { font-family: var(--display); color: var(--gold); font-size: 15px; letter-spacing: 0.04em; }
    #moodName { font-size: 12px; color: var(--muted); }
    #moodCard details > div { display: grid; gap: 9px; margin-top: 9px; }
    #moodCard select { width: 100%; }
    #moodLine { position: fixed; top: 0; bottom: 0; left: 50%; width: 1px; background: var(--gold); pointer-events: none; z-index: 1; }
    @media (max-width: 720px) { #moodCard { top: auto; bottom: calc(84px + env(safe-area-inset-bottom, 0px)); width: 210px; } }
    @media (max-width: 520px) { #moodCard details { display: block; } }`;
  document.head.appendChild(style);
  const card = document.createElement('section');
  card.className = 'card'; card.id = 'moodCard'; card.setAttribute('aria-label', 'Regional mood');
  card.innerHTML = `
    <div><div id="moodZone">Felucca</div><div id="moodName">loading moods…</div></div>
    <details ${innerWidth > 720 ? 'open' : ''}><summary>Regional mood</summary><div>
      <label class="check"><input id="moodOn" type="checkbox" checked> Mood by area (M)</label>
      <label class="check"><input id="moodSplit" type="checkbox"> Compare: left half off</label>
      <div class="row"><div class="rangehead"><span class="label">Strength</span><span class="val" id="moodAmtVal">100%</span></div>
        <input id="moodAmt" type="range" min="0" max="150" step="5" value="100" aria-label="Mood strength"></div>
      <div class="row"><span class="label">Try a mood here</span><select id="moodSel" aria-label="Try a mood here"><option value="">By the map</option></select></div>
      <div class="row" id="moodGo"><span class="label">Go to</span><select id="moodPlace" aria-label="Go to a place"><option value="">Choose…</option></select></div>
    </div></details>`;
  document.body.appendChild(card);
  const line = document.createElement('div');
  line.id = 'moodLine'; line.hidden = true;
  document.body.appendChild(line);

  const params = new URLSearchParams(location.search);
  if (params.get('mood') === '0') $('moodOn').checked = false;
  if (params.has('split')) $('moodSplit').checked = true;
  $('moodSel').onchange = (e) => { forced = e.target.value; bake(); };
  addEventListener('keydown', (e) => {
    if (e.key.toLowerCase() !== 'm' || e.ctrlKey || e.metaKey || e.altKey || e.target.closest('select, input[type=text]')) return;
    $('moodOn').checked = !$('moodOn').checked;
  });

  fetch('felucca_moods.json').then(r => r.json()).then((json) => {
    file = json;
    for (const [id, m] of Object.entries(file.moods)) $('moodSel').add(new Option(m.label, id));
    // Places inside the exported region, to jump to.
    const centre = (r) => r.rects ? [r.rects[0][0] + r.rects[0][2] / 2, r.rects[0][1] + r.rects[0][3] / 2] : r.circles[0];
    for (const r of file.regions) {
      const [x, y] = centre(r);
      if (x > R.x && y > R.y && x < R.x + R.w && y < R.y + R.h) $('moodPlace').add(new Option(r.name, `${x},${y}`));
    }
    $('moodGo').hidden = $('moodPlace').options.length < 2;
    $('moodPlace').onchange = (e) => {
      if (e.target.value && window.__uo) window.__uo.goto(...e.target.value.split(',').map(Number), 1);
      e.target.value = '';
    };
    bake();
  }).catch((err) => { $('moodName').textContent = 'moods not loaded'; console.error(err); });

  function update(cellX, cellY) {
    const on = !!file && $('moodOn').checked && $('modeTyp').getAttribute('aria-pressed') !== 'true';
    const amount = +$('moodAmt').value / 100;
    uniforms.uMoodAmount.value = on ? amount : 0;
    $('moodAmtVal').textContent = `${Math.round(amount * 100)}%`;
    const split = on && $('moodSplit').checked;
    uniforms.uMoodSplit.value = split ? Math.round(innerWidth / 2 * Math.min(devicePixelRatio, 2)) : 0;
    line.hidden = !split;
    if (!file) return;
    const i = Math.min(mw - 1, Math.max(0, Math.floor(cellX / STEP))), j = Math.min(mh - 1, Math.max(0, Math.floor(cellY / STEP)));
    // Screen-edge darkness follows the area at the centre of the view, easing across borders.
    const hour = +$('tod').value;
    const night = Math.min(1, Math.max(0, Math.abs(hour - 12.5) - 5));   // 0 by day, 1 late at night
    const goal = 0.5 + (vig[j * mw + i] * Math.min(1, amount) - 0.5) * (on && !split ? 1 - 0.6 * night : 0);
    if (dirty || Math.abs(goal - vigNow) > 0.002) {
      vigNow += dirty ? goal - vigNow : (goal - vigNow) * 0.08;
      $('vignette').style.background = `radial-gradient(ellipse at center, transparent ${Math.round(68 - 36 * vigNow)}%, rgba(0, 0, 0, ${vigNow.toFixed(3)}) 100%)`;
    }
    const x = R.x + cellX, y = R.y + cellY;
    let zone = null;
    for (const r of file.regions) if (weight(r, x, y) > 0.5) zone = r;
    const key = `${zone ? zone.id : ''}|${forced}|${on}`;
    if (key !== shown || dirty) {
      shown = key;
      $('moodZone').textContent = zone ? zone.name : 'Felucca';
      $('moodName').textContent = !on ? 'mood off' : file.moods[forced || (zone ? zone.mood : file.default)].label + (forced ? ' (trying)' : '');
    }
    dirty = false;
  }

  return { uniforms, GLSL, update };
}

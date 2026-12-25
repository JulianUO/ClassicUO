// Puts the parts together. Owner: camera / integration thread. Each part lives in its own
// module and builds its own uniforms and shader chunks, so threads rarely touch this file.
import * as THREE from 'three';
import { $ } from './util.js';
import { loadData } from './data.js';
import { createHeights } from './heights.js';
import { createLight } from './light.js';
import { createWater } from './water.js';
import { createMood } from './mood.js';
import { createTerrain } from './terrain.js';
import { createStatics } from './statics.js';
import { createVolumes } from './volumes.js';
import { createCamera } from './camera.js';

async function main() {
  const data = await loadData();
  const { R } = data;
  const heights = createHeights(data);
  const light = createLight(data, heights);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x12100d);
  const mood = createMood(data);
  const water = createWater({ THREE, scene, data, light, mood, heights });
  const terrain = createTerrain(data, { light, water, mood });
  light.setTime(13);

  const canvas = $('view');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const ground = new THREE.Mesh(heights.geometry, terrain.material);
  ground.frustumCulled = false;
  heights.attach(ground);
  scene.add(ground);
  if (water.mesh) scene.add(water.mesh);

  const statics = createStatics({ data, scene, renderer, light, mood, heights });
  let camera = null, volumes = null, volumeApi = null, volumesOn = false;

  // Volumes (volumes.js) stand in for the sprites, which face one way only, once the view is
  // turned. They load the first time statics are drawn and also answer "how big is this?".
  function syncVolumes() {
    const on = !!volumeApi && $('statics').checked && camera.yaw !== 0;
    if (on === volumesOn) return;
    volumesOn = on;
    volumes.setVisible(on);
    statics.hide(on ? volumes.covers : () => false);
  }
  statics.onToggle(async (checked) => {
    if (checked && !volumes) {
      volumes = createVolumes({ THREE, scene, renderer, data, light, mood, heights, statics, camera });
      try { volumeApi = await volumes.ready; volumes.update(); }
      catch (err) { console.warn('No 3D volumes, statics stay as sprites:', err); }
    }
    if (!checked && volumeApi) volumeApi.select(null);
    syncVolumes();
  });

  // Click: the tile on the ground and, with statics drawn, the measures of what stands there.
  const escape = (s) => String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  function readout(point, ray) {
    const hit = volumeApi && $('statics').checked ? volumeApi.pick(ray) : null;
    if (volumeApi) volumeApi.select(hit ? hit.index : null);
    // With a static picked, the tile line is the one it stands on, not the ground seen past it.
    if (hit) point = { x: (hit.x + 0.5) * data.cellM, z: (hit.y + 0.5) * data.cellM };
    let html = point ? terrain.describe(point.x, point.z) : '';
    if (hit) {
      const [x0, y0, z0, x1, y1, z1] = hit.box, m = (v) => v.toFixed(2);
      html = `<b>Static</b> 0x${hit.graphic.toString(16).toUpperCase().padStart(4, '0')} · ${escape(hit.name || 'unnamed')} · X ${R.x + hit.x} Y ${R.y + hit.y} Z ${hit.z}<br>` +
        `<b>Width</b> ${m((x1 - x0) * data.cellM)} m  <b>Depth</b> ${m((y1 - y0) * data.cellM)} m  <b>Height</b> ${m((z1 - z0) * data.zM)} m` +
        (html ? '<br>' + html : '');
    }
    if (html) $('readout').innerHTML = html;
  }

  camera = createCamera({
    data, canvas, heights, viewRot: light.uniforms.uViewRot.value,
    onTurn: syncVolumes,
    onClick: readout,
  });

  // Britain's town centre.
  camera.lookAt(1480 - R.x, 1640 - R.y, 20);
  // Optional deep link: ?at=<cellX>,<cellY>(,<zoom>) in region cells.
  { const q = new URLSearchParams(location.search).get('at'); if (q) { const [ax, ay, az] = q.split(',').map(Number); camera.lookAt(ax, ay, 0); if (az) camera.setZoom(az); } }

  function resize() {
    renderer.setSize(innerWidth, innerHeight, false);
    camera.update();
  }
  addEventListener('resize', resize); resize();

  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => {
    if (!reduce) light.uniforms.uTime.value = clock.getElapsedTime();
    camera.tick();
    water.update(light.uniforms.uTime.value);
    mood.update(...camera.centre);
    renderer.render(scene, camera.three);
  });
  $('status').hidden = true;

  // Controls shared by several parts; each part wires its own.
  $('hscale').oninput = (e) => {
    heights.setScale(+e.target.value);
    $('hval').textContent = heights.hScale.toFixed(1) + '×';
    light.uniforms.uZ.value = data.zM * heights.hScale;
    statics.place(); if (volumeApi) { volumes.update(); volumeApi.select(null); } water.setHeights(); light.setTime(+$('tod').value);
  };
  $('smooth').onchange = (e) => { heights.setSmooth(e.target.checked); water.setHeights(); };
  $('tod').oninput = (e) => light.setTime(+e.target.value);
  $('lvl').oninput = () => light.refresh();

  // Hook for deep links and scripted checks: window.__uo.goto(x, y, zoom) in map cells.
  window.__uo = {
    goto(x, y, zoom = 1) { camera.lookAt(x - R.x, y - R.y, 0); camera.setZoom(zoom); },
    rotate(deg) { camera.setYaw(deg); },
    setMode: terrain.setMode, setTime: light.setTime,
  };
  const q = new URLSearchParams(location.search);
  if (q.has('x') && q.has('y')) window.__uo.goto(+q.get('x'), +q.get('y'), +(q.get('zoom') || 1));
  if (q.has('mode')) terrain.setMode(+q.get('mode'));
  if (q.has('lvl')) $('lvl').value = q.get('lvl');
  if (q.has('t')) { $('tod').value = q.get('t'); light.setTime(+q.get('t')); }
  if (q.has('rot')) camera.setYaw(+q.get('rot'));
}

main().catch((err) => {
  $('status').textContent = 'Could not load the terrain data: ' + err.message;
  console.error(err);
});

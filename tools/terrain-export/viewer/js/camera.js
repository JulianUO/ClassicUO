// Camera: the classic UO projection, plus turning about the vertical axis. Owner: camera / integration thread.
// The world is turned around `target` and then projected exactly like the client draws it,
// so at 0 degrees the picture is the classic one.
import * as THREE from 'three';
import { $ } from './util.js';
import { projection } from './projection.js';

const STEP = 45;          // degrees per button press or Q / E
const TURN_MS = 260;

export function createCamera({ data, canvas, heights, viewRot, onTurn, onClick }) {
  const { W, H, cellM, zM, zRaw } = data;
  const { K, KZ, DEPTH_Y } = projection(cellM, zM);
  const camera = new THREE.Camera();
  const target = new THREE.Vector3();    // world point (metres) at the centre of the screen
  const rot = new THREE.Matrix4(), shift = new THREE.Matrix4();
  let zoom = 1, yaw = 0, cos = 1, sin = 0, turn = null;
  let minZ = 127, maxZ = -128;
  for (const z of zRaw) { if (z < minZ) minZ = z; if (z > maxZ) maxZ = z; }
  minZ -= 30; maxZ += 30;                  // the mountain relief reaches past the map's own heights
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Ground-plane offset (x, z metres) that lands (sx, sy) screen px from the centre at zoom 1, y up.
  function toWorld(sx, sy) {
    const x = (sx - sy) / (2 * K), z = (-sx - sy) / (2 * K);
    return [cos * x + sin * z, -sin * x + cos * z];
  }

  function update() {
    const a = (zoom * 2) / innerWidth, b = (zoom * 2) / innerHeight;
    const depth = (W + H) * cellM * 1.2 + 300;
    camera.projectionMatrix.set(
      a * K, 0, -a * K, 0,
      -b * K, b * KZ, -b * K, 0,
      -1 / depth, -DEPTH_Y / depth, -1 / depth, 0,
      0, 0, 0, 1,
    ).multiply(rot.set(cos, 0, -sin, 0, 0, 1, 0, 0, sin, 0, cos, 0, 0, 0, 0, 1))
      .multiply(shift.makeTranslation(-target.x, -target.y, -target.z));
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  }

  // First ground the viewer sees at (sx, sy) screen px from the centre (zoom 1, y up), or null.
  // Walks the view ray over the heights, far cheaper than testing millions of triangles.
  function groundAt(sx, sy) {
    const [ox, oz] = toWorld(sx, sy);
    const x0 = target.x + ox, y0 = target.y, z0 = target.z + oz;
    const vx = cos + sin, vz = cos - sin;                  // toward the viewer, per DEPTH_Y of height
    const lift = zM * heights.hScale;
    const top = (maxZ * lift - y0) / DEPTH_Y + 0.5, bottom = (minZ * lift - y0) / DEPTH_Y - 0.5;
    const under = (s) => y0 + DEPTH_Y * s <= heights.heightAt(x0 + vx * s, z0 + vz * s);
    const inside = (x, z) => x >= 0 && z >= 0 && x <= W * cellM && z <= H * cellM;
    for (let s = top, prev = top; s >= bottom; prev = s, s -= 0.2) {
      if (!inside(x0 + vx * s, z0 + vz * s) || !under(s)) continue;
      let lo = s, hi = prev;
      for (let i = 0; i < 8; i++) { const m = (lo + hi) / 2; if (under(m)) lo = m; else hi = m; }
      return new THREE.Vector3(x0 + vx * lo, y0 + DEPTH_Y * lo, z0 + vz * lo);
    }
    return null;
  }

  // The view ray under a screen point, for picking things that stand on the ground.
  function rayAt(clientX, clientY) {
    const x = (clientX / innerWidth) * 2 - 1, y = -(clientY / innerHeight) * 2 + 1;
    const from = new THREE.Vector3(x, y, -1).applyMatrix4(camera.projectionMatrixInverse);
    const to = new THREE.Vector3(x, y, 1).applyMatrix4(camera.projectionMatrixInverse);
    return new THREE.Ray(from, to.sub(from).normalize());
  }

  // Turn around the ground under the centre of the screen. Sliding the target along the
  // view ray does not move the picture.
  function pivot() {
    const p = groundAt(0, 0);
    if (p) target.copy(p);
  }

  function setYaw(deg) {
    yaw = ((deg % 360) + 360) % 360;
    cos = Math.cos(yaw * Math.PI / 180); sin = Math.sin(yaw * Math.PI / 180);
    if (yaw === 0) { cos = 1; sin = 0; }
    viewRot.set(cos, 0, -sin, 0, 1, 0, sin, 0, cos);
    $('yawVal').textContent = yaw === 0 ? 'classic' : `${Math.round(yaw)}°`;
    update();
    onTurn(yaw);
  }

  // Animated turn to an angle, the short way round.
  function turnTo(deg) {
    if (!turn) pivot();
    const d = ((deg - yaw) % 360 + 540) % 360 - 180;
    if (reduce) { turn = null; setYaw(deg); return; }
    turn = { from: yaw, d, to: deg, t0: performance.now() };
  }
  const stepTurn = (dir) => {
    const goal = turn ? turn.to : yaw;
    turnTo((dir > 0 ? Math.floor(goal / STEP + 1e-6) + 1 : Math.ceil(goal / STEP - 1e-6) - 1) * STEP);
  };

  function tick() {
    if (!turn) return;
    const t = Math.min(1, (performance.now() - turn.t0) / TURN_MS);
    const { from, d, to } = turn;
    if (t === 1) turn = null;
    setYaw(t === 1 ? to : from + d * t * (2 - t));
  }

  function lookAt(cellX, cellY, z) { target.set(cellX * cellM, z * zM, cellY * cellM); update(); }
  function setZoom(z) { zoom = z; update(); }

  function move(sx, sy) {
    const [x, z] = toWorld(sx, sy);
    target.x += x; target.z += z;
    update();
  }
  function zoomAt(x, y, factor) {
    const nz = Math.min(6, Math.max(0.2, zoom * factor));
    const ox = x - innerWidth / 2, oy = innerHeight / 2 - y;
    const [dx, dz] = toWorld(ox / zoom - ox / nz, oy / zoom - oy / nz);
    target.x += dx; target.z += dz;
    zoom = nz;
    update();
  }

  // Pan with drag or arrow keys, zoom with the wheel or pinch (toward the pointer).
  // Turn with right-drag (or Ctrl / Alt drag), a two-finger twist, or Q and E.
  const pointers = new Map();
  let pinch = 0, angle = null, twist = 0, turning = false, down = null;
  canvas.addEventListener('contextmenu', (e) => e.preventDefault());
  canvas.addEventListener('pointerdown', (e) => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    turning = e.button === 2 || e.ctrlKey || e.altKey;
    if (turning) { turn = null; pivot(); }
    down = e.button === 0 && !turning && pointers.size === 1 ? [e.clientX, e.clientY] : null;
  });
  canvas.addEventListener('pointermove', (e) => {
    const prev = pointers.get(e.pointerId);
    if (!prev) return;
    pointers.set(e.pointerId, [e.clientX, e.clientY]);
    if (pointers.size === 2) {
      const [p, q] = [...pointers.values()];
      const d = Math.hypot(p[0] - q[0], p[1] - q[1]);
      const a = Math.atan2(q[1] - p[1], q[0] - p[0]) * 180 / Math.PI;
      if (pinch) zoomAt((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, d / pinch);
      if (angle !== null) {
        const da = ((a - angle) % 360 + 540) % 360 - 180;
        twist += da;
        // A pinch always twists a little: only turn once it is clearly meant.
        if (Math.abs(twist) > 12) { if (!turning) { turning = true; turn = null; pivot(); } setYaw(yaw + da); }
      }
      pinch = d; angle = a;
      return;
    }
    if (turning) { setYaw(yaw - (e.clientX - prev[0]) * 0.4); return; }
    move(-(e.clientX - prev[0]) / zoom, (e.clientY - prev[1]) / zoom);
  });
  const endPointer = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) { pinch = 0; angle = null; twist = 0; }
    if (!pointers.size) turning = false;
  };
  canvas.addEventListener('pointerup', (e) => {
    endPointer(e);
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    down = null;
    const p = groundAt((e.clientX - innerWidth / 2) / zoom, (innerHeight / 2 - e.clientY) / zoom);
    onClick(p, rayAt(e.clientX, e.clientY));
  });
  canvas.addEventListener('pointercancel', endPointer);
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
  addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest('input, button, select')) return;
    const key = e.key.toLowerCase();
    if (key === 'q' || key === 'e') { stepTurn(key === 'e' ? 1 : -1); return; }
    const step = 60 / zoom;
    const moves = { arrowleft: [-step, 0], arrowright: [step, 0], arrowup: [0, step], arrowdown: [0, -step] };
    if (moves[key]) move(...moves[key]);
  });
  $('turnLeft').onclick = () => stepTurn(-1);
  $('turnRight').onclick = () => stepTurn(1);
  $('turnReset').onclick = () => turnTo(0);

  return {
    three: camera, lookAt, setZoom, update, tick, turnTo,
    setYaw(deg) { turn = null; pivot(); setYaw(deg); },
    get yaw() { return yaw; },
    get centre() { return [target.x / cellM, target.z / cellM]; },   // cell at the centre of the view
  };
}

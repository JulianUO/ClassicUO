"""A page to check and move the joints by hand: the mesh from the side and from the front,
with a dot on each joint to drag. It saves marks.json. Standard library only."""

import json

LABELS = {
    "hips": "cadera", "back": "lomo", "shoulders": "hombros", "neck_low": "cuello abajo", "neck_mid": "cuello medio",
    "neck_top": "cuello arriba", "skull": "cráneo (nuca)", "snout": "punta del hocico", "tail1": "cola 1",
    "tail2": "cola 2", "tail3": "cola 3", "tail4": "cola 4", "tail5": "cola 5", "tail_tip": "punta de la cola",
    "f_shoulder": "pata delantera: hombro", "f_elbow": "pata delantera: codo", "f_wrist": "pata delantera: muñeca",
    "f_foot": "pata delantera: pie", "h_knee": "pata trasera: rodilla", "h_ankle": "pata trasera: tobillo",
    "h_foot": "pata trasera: pie", "w_elbow": "ala: codo", "w_wrist": "ala: muñeca (arriba)",
    "w_mid": "ala: medio del dedo largo", "w_tip": "ala: punta", "w_web": "ala: membrana interior",
    "chest": "pecho", "neck0": "cuello abajo", "neck1": "cuello medio", "neck2": "cuello arriba", "muzzle": "hocico",
    "tail0": "cola: nacimiento", "f_knee": "pata delantera: rodilla", "f_fetlock": "pata delantera: nudo",
    "f_hoof": "pata delantera: casco", "h_hip": "pata trasera: cadera", "h_stifle": "pata trasera: babilla",
    "h_hock": "pata trasera: corvejón", "h_fetlock": "pata trasera: nudo", "h_hoof": "pata trasera: casco",
}


def label(name):
    if name in LABELS:
        return LABELS[name]
    stem, side = name[:-2], name[-1]
    return f"{LABELS.get(stem, stem)} ({'izquierda' if side == 'l' else 'derecha'})"


def page(path, name, points, marks, rig):
    stride = max(1, len(points) // 9000)
    cloud = [[round(c, 1) for c in p] for p in points[::stride]]

    def above(node):
        parent = rig.NODES[node][0]
        while parent is not None and parent not in marks:
            parent = rig.NODES[parent][0]
        return parent

    data = {"name": name, "cloud": cloud, "marks": marks, "labels": {n: label(n) for n in marks},
            "parents": {n: above(n) for n in marks}}
    path.write_text(PAGE.replace("__DATA__", json.dumps(data, separators=(",", ":"))), encoding="utf-8")


PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Articulaciones</title>
<style>
 body{margin:0;background:#222;color:#eee;font:14px system-ui,sans-serif}
 header{padding:10px 14px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
 button{font:inherit;padding:6px 14px}
 #what{min-width:22em;color:#ffd75e}
 main{display:flex;gap:10px;padding:0 10px 10px;flex-wrap:wrap}
 canvas{background:#6a6453;touch-action:none;cursor:grab}
</style>
<header>
 <b>Arrastrá cada punto hasta su articulación.</b>
 <span>Costado (la cabeza mira a la izquierda) y frente. Naranja: lado izquierdo de la criatura. Celeste: derecho.</span>
 <span id="what">Pasá el mouse sobre un punto.</span>
 <button id="save">Descargar marks.json</button>
</header>
<main><canvas id="side" width="760" height="640"></canvas><canvas id="front" width="520" height="640"></canvas></main>
<script>
const D = __DATA__;
const all = D.cloud.concat(Object.values(D.marks));
const range = i => [Math.min(...all.map(p => p[i])), Math.max(...all.map(p => p[i]))];
const [xr, yr, zr] = [range(0), range(1), range(2)];
function view(id, axis, sign, r) {
  const c = document.getElementById(id), g = c.getContext('2d');
  const k = Math.min((c.width - 40) / (r[1] - r[0]), (c.height - 40) / (yr[1] - yr[0]));
  const mid = (r[0] + r[1]) / 2;
  const to = p => [c.width / 2 + sign * (p[axis] - mid) * k, c.height - 20 - (p[1] - yr[0]) * k];
  const back = (px, py) => [mid + sign * (px - c.width / 2) / k, yr[0] + (c.height - 20 - py) / k];
  return {c, g, axis, to, back};
}
const views = [view('side', 2, -1, zr), view('front', 0, 1, xr)];
let held = null;
const colour = n => n.endsWith('_l') ? '#ff9d2e' : n.endsWith('_r') ? '#5fd3ff' : '#ffffff';
function draw() {
  for (const v of views) {
    v.g.clearRect(0, 0, v.c.width, v.c.height);
    v.g.fillStyle = 'rgba(240,232,208,.5)';
    for (const p of D.cloud) { const [x, y] = v.to(p); v.g.fillRect(x, y, 1.6, 1.6); }
    for (const [n, p] of Object.entries(D.marks)) {
      const up = D.parents[n];
      if (up) { v.g.strokeStyle = colour(n); v.g.globalAlpha = .6; v.g.beginPath(); v.g.moveTo(...v.to(D.marks[up])); v.g.lineTo(...v.to(p)); v.g.stroke(); v.g.globalAlpha = 1; }
    }
    for (const [n, p] of Object.entries(D.marks)) {
      const [x, y] = v.to(p);
      v.g.fillStyle = colour(n); v.g.beginPath(); v.g.arc(x, y, held && held.n === n ? 7 : 4, 0, 7); v.g.fill();
      v.g.strokeStyle = '#000'; v.g.stroke();
    }
  }
}
function nearest(v, x, y) {
  let best = null, far = 12;
  for (const [n, p] of Object.entries(D.marks)) { const [a, b] = v.to(p), d = Math.hypot(a - x, b - y); if (d < far) [best, far] = [n, d]; }
  return best;
}
for (const v of views) {
  v.c.onpointerdown = e => { const n = nearest(v, e.offsetX, e.offsetY); if (n) { held = {n, v}; v.c.setPointerCapture(e.pointerId); draw(); } };
  v.c.onpointermove = e => {
    if (held && held.v === v) {
      const [a, y] = v.back(e.offsetX, e.offsetY), p = D.marks[held.n];
      p[v.axis] = Math.round(a * 100) / 100; p[1] = Math.round(y * 100) / 100; draw();
    }
    const n = held ? held.n : nearest(v, e.offsetX, e.offsetY);
    document.getElementById('what').textContent = n ? D.labels[n] : 'Pasá el mouse sobre un punto.';
  };
  v.c.onpointerup = () => { held = null; draw(); };
}
document.getElementById('save').onclick = () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(D.marks, null, 1)], {type: 'application/json'}));
  a.download = 'marks.json'; a.click();
};
draw();
</script>
"""

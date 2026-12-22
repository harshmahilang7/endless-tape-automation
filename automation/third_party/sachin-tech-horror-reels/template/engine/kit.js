// Horror cast kit: every face, hand, cloth and set piece is generated in code (no photos, no AI images).
import * as T from './vendor/three.module.js';
export { T };
export const rng = (s) => () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
const g = (x, y, cx, cy, sx, sy) => Math.exp(-(((x - cx) / sx) ** 2 + ((y - cy) / sy) ** 2));
const ss = (a, b, x) => { x = Math.min(1, Math.max(0, (x - a) / (b - a))); return x * x * (3 - 2 * x); };
const lerp = (a, b, t) => a + (b - a) * t;
const cv = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; };
const tex = (c, rep, srgb = true) => {
  const t = new T.CanvasTexture(c); if (srgb) t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8;
  if (rep) { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(rep[0], rep[1]); } return t;
};
const mesh = (geo, mat, p) => { const m = new T.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; if (p) m.position.set(...p); return m; };
export const add = (o, ...k) => { o.add(...k); return o; };

/* ---------- materials ---------- */
export function cloth(color, { rep = [3, 3], motif = null, seam = true, seed = 1 } = {}) {
  const r = rng(seed), [c, x] = cv(512, 512), [b, y] = cv(512, 512);
  x.fillStyle = color; x.fillRect(0, 0, 512, 512); y.fillStyle = '#888'; y.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 512; i += 3) {
    x.fillStyle = `rgba(0,0,0,${0.05 + r() * 0.14})`; x.fillRect(0, i, 512, 1); x.fillRect(i, 0, 1, 512);
    x.fillStyle = `rgba(255,255,255,${r() * 0.07})`; x.fillRect(0, i + 1, 512, 1); x.fillRect(i + 1, 0, 1, 512);
    y.fillStyle = 'rgba(0,0,0,.5)'; y.fillRect(0, i, 512, 1); y.fillRect(i, 0, 1, 512);
  }
  for (let i = 0; i < 90; i++) { x.fillStyle = `rgba(${r() < 0.5 ? '0,0,0' : '255,240,210'},${r() * 0.05})`; x.beginPath(); x.ellipse(r() * 512, r() * 512, 20 + r() * 70, 10 + r() * 40, r() * 3, 0, 7); x.fill(); }
  if (seam) for (const k of [x, y]) { k.strokeStyle = 'rgba(0,0,0,.5)'; k.lineWidth = 3; k.beginPath(); k.moveTo(256, 0); k.lineTo(256, 512); k.stroke(); k.setLineDash([9, 7]); k.strokeStyle = 'rgba(255,240,210,.45)'; k.lineWidth = 2; for (const q of [246, 266]) { k.beginPath(); k.moveTo(q, 0); k.lineTo(q, 512); k.stroke(); } k.setLineDash([]); }
  if (motif) for (const [px, py] of [[120, 120], [390, 370]]) { x.strokeStyle = motif; x.lineWidth = 5; for (let a = 0; a < 6; a++) { x.beginPath(); x.ellipse(px + 22 * Math.cos(a * 1.047), py + 22 * Math.sin(a * 1.047), 15, 7, a * 1.047, 0, 7); x.stroke(); } }
  return new T.MeshStandardMaterial({ map: tex(c, rep), bumpMap: tex(b, rep, false), bumpScale: 1.6, roughness: 0.92, side: T.DoubleSide });
}
export const flat = (color, o = {}) => new T.MeshStandardMaterial({ color, roughness: 0.6, ...o });
export const gold = () => flat('#d79a2b', { metalness: 0.55, roughness: 0.35 });

/* join many small meshes that share a material (hair, plait) into one draw call */
export function merge(G) {
  G.updateMatrixWorld(true); const inv = G.matrixWorld.clone().invert(), by = new Map();
  G.traverse((o) => { if (o.isMesh) { const k = o.material.uuid; if (!by.has(k)) by.set(k, []); by.get(k).push(o); } });
  for (const L of by.values()) {
    if (L.length < 3) continue; const P = [], N = [], U = [], I = [], v = new T.Vector3(), m = new T.Matrix4(), nm = new T.Matrix3(); let n = 0;
    for (const o of L) { const a = o.geometry.attributes, ix = o.geometry.index; m.multiplyMatrices(inv, o.matrixWorld); nm.getNormalMatrix(m); for (let i = 0; i < a.position.count; i++) { v.fromBufferAttribute(a.position, i).applyMatrix4(m); P.push(v.x, v.y, v.z); v.fromBufferAttribute(a.normal, i).applyMatrix3(nm).normalize(); N.push(v.x, v.y, v.z); U.push(a.uv ? a.uv.getX(i) : 0, a.uv ? a.uv.getY(i) : 0); } for (let i = 0; i < (ix ? ix.count : a.position.count); i++) I.push((ix ? ix.getX(i) : i) + n); n += a.position.count; o.parent.remove(o); o.geometry.dispose(); }
    const q = new T.BufferGeometry(); q.setAttribute('position', new T.Float32BufferAttribute(P, 3)); q.setAttribute('normal', new T.Float32BufferAttribute(N, 3)); q.setAttribute('uv', new T.Float32BufferAttribute(U, 2)); q.setIndex(I); G.add(mesh(q, L[0].material));
  }
  return G;
}
/* ---------- face ----------
 p: skin, age 0..1, brow (worry -1..1 angry), open (eyes 0..1.3), mouth 0..1, smile -1..1, gaze [x,y], jaw width, witch, lipc, brows, tears, blind */
const EX = 0.41, EY = 0.2, MY = -0.63;
export function face(p = {}) {
  p = { skin: '#c98d68', age: 0, brow: 0, open: 1, mouth: 0, smile: 0, gaze: [0, 0], jaw: 1, witch: false, lipc: '#8d4338', brows: 1, tears: false, stache: 0, beard: 0, child: false, blank: false, horns: false, freckle: 1, seed: 5, iris: '#2a1308', ...p };
  if (p.child) { p.age = 0; p.freckle = Math.min(p.freckle, 0.3); }
  if (p.blank) { p.brows = 0; p.open = 0; p.mouth = 0; }
  const r = rng(p.seed), W = 1024, H = 1400, G = new T.Group();
  const X = (x) => (x / 2.2 + 0.5) * W, Y = (y) => (0.5 - y / 3.0) * H, S = W / 2.2;
  const mw = 0.27 + 0.07 * Math.max(0, p.smile) + (p.witch ? 0.12 : 0), mh = 0.012;
  const kd = p.child ? 1.12 : 1, eh = (p.witch ? 0.15 : 0.125) * kd * p.open, ew = (p.witch ? 0.225 : 0.215) * (p.child ? 1.04 : 1), nk = p.child ? 0.62 : 1;
  const cheekLift = 0.05 * Math.max(0, p.smile);
  /* geometry */
  const N = 150, M = 210, pos = [], uv = [], idx = [];
  const width = (y) => { const t = y; let w = t > 0.1 ? lerp(1, 0.86, ss(0.1, 1.3, t)) : lerp(1, 0.4 * p.jaw + 0.03, ss(-0.15, -1.38, t) ** 0.95); return w * (p.witch ? 1 - 0.08 * ss(0, -0.5, t) : 1); };
  const relief = (x, y) => {
    let z = 0; const a = Math.abs(x), old = p.age;
    if (p.blank) return 0.1 * g(a, y, 0.4, 0.47, 0.27, 0.085) - 0.1 * g(a, y, 0.38, 0.2, 0.2, 0.13) + 0.12 * g(x, y, 0, -0.1, 0.12, 0.25) + 0.05 * g(a, y, 0.57, -0.06, 0.2, 0.17) - 0.05 * g(x, y, 0, MY, 0.3, 0.05);
    z += 0.085 * g(a, y, 0.4, 0.47, 0.27, 0.085) - (0.12 + 0.05 * old + (p.witch ? 0.13 : 0)) * g(a, y, 0.38, 0.2, 0.2, 0.13);
    const t = (0.36 - y) / 0.6;
    if (t > 0) { const h = t <= 0.92 ? lerp(0.06, 0.27, (t / 0.92) ** 1.2) : 0.27 * (1 - ss(0.92, 1.3, t)); z += nk * h * Math.exp(-((x / (0.085 + 0.06 * Math.min(1, t) ** 2)) ** 2)); }
    z += 0.11 * g(a, y, 0.13, -0.24, 0.065, 0.06);
    z += (0.09 + cheekLift + (p.witch ? 0.1 : 0)) * g(a, y, 0.57, -0.06 + cheekLift, 0.2, 0.17) - (0.05 * old + (p.witch ? 0.17 : 0)) * g(a, y, 0.55, -0.48, 0.17, 0.24);
    z -= (0.008 + 0.06 * old) * g(a, y, 0.33 + 0.15 * (-0.3 - y), -0.42, 0.045, 0.2);
    z += 0.1 * g(x, y, 0, MY, 0.34, 0.24);
    const c = MY + p.smile * 0.35 * (x * x);
    z += 0.075 * g(x, y, 0, c + mh + 0.05, mw * 0.8, 0.042) + 0.075 * g(x, y, 0, c - mh - 0.06, mw * 0.72, 0.068) - 0.012 * g(x, y, 0, c - mh - 0.2, 0.2, 0.06) - 0.03 * g(x, y, 0, -0.42, 0.03, 0.06);
    z += 0.13 * g(x, y, 0, -1.08 , 0.2, 0.14);
    z += 0.07 * g(a, y, EX, EY + eh * 0.9, 0.2, 0.05) + 0.05 * g(a, y, EX, EY - eh * 1.05, 0.19, 0.045) + 0.03 * old * g(a, y, 0.4, 0.0, 0.17, 0.04);
    if (p.brow < 0) z -= 0.03 * g(a, y, 0.08, 0.5, 0.03, 0.12) * -p.brow;
    z += (0.02 * old + (p.witch ? 0.03 : 0.004)) * Math.sin(y * 34 + Math.cos(x * 5) * 1.5) * ss(0.52, 0.7, y) * (1 - ss(0.95, 1.2, y));
    return z;
  };
  const pt = (u, v) => { const an = u * 1.42, y = v * 1.42, cap = Math.sqrt(Math.max(0, 1 - Math.max(0, Math.abs(v) - 0.72) ** 2 / 0.095)); const w = width(y); const x = w * Math.sin(an) * (0.55 + 0.45 * cap); return [x, y, w * 0.92 * Math.cos(an) * cap ** 0.8 - 0.12 * ss(0.4, 1.4, y) + relief(x, y) * Math.cos(an) ** 0.5]; };
  /* The grid is cut along the lip line (row J0 exists twice), so the mouth opens as real lips. Morph 0 = jaw open, 1 = rounded (negative = wide), 2 = brows up. */
  const J0 = Math.round(((1 - MY / 1.42) / 2) * M), Y0 = (1 - (J0 / M) * 2) * 1.42, lc = (q) => MY + p.smile * 0.35 * Math.min(q * q, mw * mw * 1.3), JD = p.witch ? 0.46 : 0.32, UP = p.witch ? 0.13 : 0.06;
  const mo = [[], [], []], row = N + 1, edgeU = [], edgeL = [];
  const morph = (x, y, low, m = mo) => {
    const l = lc(x), t = Math.abs(y - l), q = Math.min(1, Math.abs(x) / mw), P = Math.pow(1 - q * q, 0.62), dy = low ? -lerp(JD * P, JD * 0.86 * Math.exp(-((x / 0.62) ** 2)), ss(0, 0.32, t)) : UP * P * Math.exp(-((t / 0.13) ** 2));
    const n1 = Math.exp(-((t / 0.24) ** 2)) * Math.exp(-((Math.abs(x) / (mw * 1.75)) ** 4));
    m[0].push(-0.13 * x * n1, dy, low ? 0.22 * dy * ss(0.05, 0.6, t) : 0.02 * P * Math.exp(-((t / 0.13) ** 2)));
    m[1].push(-0.44 * x * n1, 0, 0.12 * Math.exp(-((x / (mw * 0.95)) ** 2) - (t / 0.17) ** 2));
    const b = g(Math.abs(x), y, 0.36, 0.48, 0.34, 0.16); m[2].push(0, 0.075 * b, 0.015 * b);
  };
  const vert = (i, j, low) => { const u = (i / N) * 2 - 1; let v = 1 - (j / M) * 2; const q0 = pt(u, v), y1 = q0[1] + (lc(q0[0]) - Y0) * Math.exp(-(((q0[1] - Y0) / 0.3) ** 2)), q = pt(u, y1 / 1.42); pos.push(...q); uv.push(q[0] / 2.2 + 0.5, q[1] / 3 + 0.5); morph(q[0], q[1], low); };
  for (let j = 0; j <= J0; j++) for (let i = 0; i <= N; i++) vert(i, j, false);
  for (let j = J0; j <= M; j++) for (let i = 0; i <= N; i++) vert(i, j, true);
  const quads = (a0, n) => { for (let j = 0; j < n; j++) for (let i = 0; i < N; i++) { const a = a0 + j * row + i, b = a + row; idx.push(a, b, a + 1, b, b + 1, a + 1); } }; quads(0, J0); quads((J0 + 1) * row, M - J0);
  /* lips roll inwards, so they have thickness */
  if (!p.blank) for (const [e0, d] of [[J0 * row, 1], [(J0 + 1) * row, -1]]) { let prev = null; for (let i = 0; i <= N; i++) { const k = e0 + i, x = pos[k * 3]; if (Math.abs(x) > mw * 0.99) { prev = null; continue; } const ring = [k]; for (const [dy, dz] of [[-0.006, -0.03], [0.012, -0.075], [0.04, -0.11]]) { ring.push(pos.length / 3); pos.push(x, pos[k * 3 + 1] + d * dy * (1 - (x / mw) ** 2), pos[k * 3 + 2] + dz); uv.push(uv[k * 2], uv[k * 2 + 1] + d * 0.004); for (const m of mo) m.push(m[k * 3], m[k * 3 + 1], m[k * 3 + 2]); } if (prev) for (let c = 0; c < 3; c++) { const [a, b, e, f] = [prev[c], ring[c], prev[c + 1], ring[c + 1]]; d > 0 ? idx.push(a, e, b, e, f, b) : idx.push(a, b, e, e, b, f); } prev = ring; } }
  const norms = (P) => { const q = new T.BufferGeometry(); q.setAttribute('position', new T.Float32BufferAttribute(P, 3)); q.setIndex(idx); q.computeVertexNormals(); const n = q.attributes.normal; for (let i = 0; i <= N; i++) { const a = J0 * row + i, b = a + row; if (Math.abs(pos[a * 3]) < mw * 0.985 && !p.blank) continue; const v = new T.Vector3(n.getX(a) + n.getX(b), n.getY(a) + n.getY(b), n.getZ(a) + n.getZ(b)).normalize(); n.setXYZ(a, v.x, v.y, v.z); n.setXYZ(b, v.x, v.y, v.z); } return n; };
  const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); geo.setIndex(idx); geo.setAttribute('normal', norms(pos));
  geo.morphTargetsRelative = true; geo.morphAttributes.position = mo.map((m) => new T.Float32BufferAttribute(m, 3)); geo.morphAttributes.normal = mo.map((m) => { const n = norms(pos.map((v, i) => v + m[i])), a = geo.attributes.normal, o = new Float32Array(n.array.length); for (let i = 0; i < o.length; i++) o[i] = n.array[i] - a.array[i]; return new T.Float32BufferAttribute(o, 3); });
  /* paint */
  const [c, x] = cv(W, H), [b, y] = cv(W, H);
  const sk = () => p.skin;
  x.fillStyle = sk(1); x.fillRect(0, 0, W, H); y.fillStyle = '#808080'; y.fillRect(0, 0, W, H);
  const blob = (px, py, rx, ry, colr) => { x.save(); x.translate(X(px), Y(py)); x.scale(rx * S, ry * S); const gr = x.createRadialGradient(0, 0, 0, 0, 0, 1); gr.addColorStop(0, colr); gr.addColorStop(1, colr.replace(/[\d.]+\)$/, '0)')); x.fillStyle = gr; x.fillRect(-1, -1, 2, 2); x.restore(); };
  for (let i = 0; i < 500; i++) blob(r() * 2.2 - 1.1, r() * 3 - 1.5, 0.03 + r() * 0.13, 0.03 + r() * 0.1, r() < 0.5 ? 'rgba(90,30,15,.07)' : 'rgba(255,215,170,.07)');
  for (let i = 0; i < 14000; i++) { const a = r() * W, d = r() * H; y.fillStyle = `rgba(0,0,0,${r() * 0.22})`; y.beginPath(); y.arc(a, d, 0.8 + r() * 1.3, 0, 7); y.fill(); if (i % 3 === 0) { x.fillStyle = `rgba(60,25,10,${r() * 0.12})`; x.fillRect(a, d, 2, 2); } }
  if (!p.witch && !p.blank) { for (const s of [-1, 1]) { blob(0.55 * s, -0.16, 0.32, 0.26, 'rgba(170,50,30,.3)'); blob(EX * s, EY - 0.17, 0.26, 0.12, 'rgba(70,25,30,.45)'); blob(EX * s, EY + 0.17, 0.27, 0.13, 'rgba(80,35,25,.4)'); blob(0.085 * s, -0.315, 0.05, 0.024, 'rgba(35,8,2,.9)'); blob(0.95 * s, -0.4, 0.3, 0.9, 'rgba(60,20,10,.4)'); } blob(0, -0.2, 0.17, 0.13, 'rgba(180,60,40,.3)'); blob(0, -0.86, 0.26, 0.07, 'rgba(70,25,15,.4)'); blob(0, -0.43, 0.05, 0.1, 'rgba(80,30,20,.35)'); blob(0, 0.85, 0.5, 0.3, 'rgba(255,215,170,.16)'); for (let i = 0; i < 90 * p.freckle; i++) { x.fillStyle = `rgba(95,42,18,${0.12 + r() * 0.33})`; x.beginPath(); x.arc(X((r() - 0.5) * 1.5), Y(-0.05 + (r() - 0.5) * 0.7), 1 + r() * 2.4, 0, 7); x.fill(); } }
  const line = (pts, w, a, bump = true) => { for (const [k, colr] of bump ? [[x, `rgba(55,20,10,${a})`], [y, `rgba(0,0,0,${Math.min(1, a * 1.8)})`]] : [[x, `rgba(55,20,10,${a})`]]) { k.strokeStyle = colr; k.lineWidth = w; k.lineCap = 'round'; k.beginPath(); k.moveTo(X(pts[0][0]), Y(pts[0][1])); for (let i = 1; i < pts.length - 1; i++) { const m = [(pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2]; k.quadraticCurveTo(X(pts[i][0]), Y(pts[i][1]), X(m[0]), Y(m[1])); } const e = pts[pts.length - 1]; k.lineTo(X(e[0]), Y(e[1])); k.stroke(); } };
  const wr = Math.max(p.age, p.witch ? 1.2 : 0);
  if (!p.blank) for (const s of [-1, 1]) {
    line([[0.17 * s, -0.24], [0.3 * s, -0.4], [0.37 * s, -0.62]], 5, 0.07 + 0.42 * wr);
    line([[0.22 * s, 0.05], [0.4 * s, -0.03], [0.58 * s, 0.05]], 4, 0.2 + 0.3 * wr);
    line([[(EX - ew) * s, EY + eh * 0.55 + 0.03], [EX * s, EY + eh * 1.05 + 0.055], [(EX + ew) * s, EY + eh * 0.5 + 0.02]], 5, 0.5);
    if (wr > 0.3) { for (let i = 0; i < 5; i++) line([[0.66 * s, 0.2 - i * 0.025], [0.75 * s, 0.24 - i * 0.055], [0.84 * s, 0.27 - i * 0.085]], 3, 0.3 * wr); for (let i = 0; i < 4; i++) line([[0.24 * s, 0.02 - i * 0.045], [0.42 * s, -0.05 - i * 0.045], [0.6 * s, 0.01 - i * 0.04]], 3, 0.22 * wr); line([[0.36 * s, -0.72], [0.4 * s, -0.85], [0.35 * s, -1.0]], 4, 0.35 * wr); }
    if (p.brow < -0.2) line([[0.05 * s, 0.4], [0.075 * s, 0.5], [0.05 * s, 0.6]], 4, 0.45);
  }
  if (wr > 0.3 || p.brow < -0.3) for (let i = 0; i < 5; i++) line([[-0.55, 0.68 + i * 0.09], [-0.2, 0.73 + i * 0.09 + r() * 0.03], [0.15, 0.69 + i * 0.09], [0.55, 0.7 + i * 0.09]], 3, 0.12 + 0.24 * wr);
  /* lips */
  const lipPath = (k, up, lo) => { k.beginPath(); for (let i = 0; i <= 40; i++) { const q = -mw + (2 * mw * i) / 40, n = q / mw, bow = 1 - 0.22 * Math.exp(-((n / 0.13) ** 2)); k.lineTo(X(q), Y(lc(q) + up * Math.pow(1 - n * n, 0.75) * bow)); } for (let i = 40; i >= 0; i--) { const q = -mw + (2 * mw * i) / 40, n = q / mw; k.lineTo(X(q), Y(lc(q) - lo * Math.pow(1 - n * n, 0.6))); } k.closePath(); };
  if (!p.witch && !p.blank) { x.save(); x.filter = 'blur(3px)'; lipPath(x, mh + 0.05, mh + 0.075); x.fillStyle = p.lipc; x.globalAlpha = 0.8 - 0.25 * p.age; x.fill(); x.filter = 'blur(6px)'; lipPath(x, mh + 0.03, mh + 0.008); x.fillStyle = 'rgba(60,12,14,.55)'; x.fill(); x.restore(); for (let i = 0; i < 22; i++) { const q = (r() * 2 - 1) * mw * 0.8; line([[q, lc(q) + mh + 0.05 * r()], [q * 1.02, lc(q) + mh + 0.055], [q * 1.03, lc(q) - mh - 0.06 * r()]], 1.2, 0.08); } blob(0, MY - mh - 0.05, 0.12, 0.025, 'rgba(255,200,180,.28)'); }
  if (!p.blank) line(Array.from({ length: 9 }, (_, i) => { const q = -mw * 1.08 + (mw * 2.16 * i) / 8; return [q, lc(q)]; }), p.witch ? 7 : 4, 0.6);
  /* brows */
  if (p.brows && !p.witch) for (const s of [-1, 1]) for (let i = 0; i < 420; i++) { const t = r(), bx = 0.15 + t * 0.52, arch = 0.4 + 0.1 * Math.sin(t * 2.3) - 0.05 * t + (p.brow < 0 ? -p.brow * 0.13 * (1 - t) ** 1.4 : -p.brow * 0.11 * (1 - t)), th = 0.052 * (1 - t * 0.7), by = arch + (r() - 0.5) * th, L = 0.055 + r() * 0.03; x.strokeStyle = p.age > 0.6 ? ((v) => `rgba(${v + 8},${v},${v - 8},.65)`)(95 + r() * 60) : `rgba(${20 + r() * 22},9,4,.62)`; x.lineWidth = 2.2; x.beginPath(); x.moveTo(X(bx * s), Y(by)); x.lineTo(X((bx + L * (0.4 + t * 0.6)) * s), Y(by + L * (0.75 - t * 0.95))); x.stroke(); }
  if (p.witch) {
    for (let i = 0; i < 260; i++) blob(r() * 2.2 - 1.1, r() * 3 - 1.5, 0.04 + r() * 0.16, 0.03 + r() * 0.1, r() < 0.55 ? 'rgba(12,12,16,.3)' : 'rgba(190,200,190,.16)');
    for (const s of [-1, 1]) { for (let k = 0; k < 4; k++) blob(EX * s, EY + 0.01, 0.4, 0.33, 'rgba(0,0,0,.75)'); blob(0.1 * s, -0.31, 0.09, 0.07, 'rgba(0,0,0,.95)'); blob(0.56 * s, -0.5, 0.25, 0.34, 'rgba(0,0,0,.6)'); }
    blob(0, MY, mw * 1.35, mh + 0.16, 'rgba(30,2,2,.75)');
    const crack = (a, d, an, L, w) => { let q = [a, d]; for (let i = 0; i < L; i++) { an += (r() - 0.5) * 1.1; const n = [q[0] + Math.cos(an) * 0.045, q[1] + Math.sin(an) * 0.045]; line([q, n, n], w, 0.65); q = n; if (r() < 0.18 && w > 1.5) crack(...q, an + (r() - 0.5) * 2.2, L * 0.5, w * 0.6); w *= 0.94; } };
    for (let i = 0; i < 34; i++) crack((r() - 0.5) * 1.8, (r() - 0.5) * 2.4, r() * 6.3, 12, 4);
  }
  /* moustache + beard, hair by hair */
  {
    const hc = p.age > 0.6 ? () => `rgba(${165 + r() * 60},${158 + r() * 55},${148 + r() * 50},.75)` : () => `rgba(${14 + r() * 26},${8 + r() * 8},5,.7)`;
    const hr = (a, d, an, L) => { x.strokeStyle = hc(); x.lineWidth = 2.6; x.beginPath(); x.moveTo(X(a), Y(d)); x.quadraticCurveTo(X(a + Math.cos(an) * L * 0.6), Y(d + Math.sin(an) * L * 0.6), X(a + Math.cos(an + 0.4) * L), Y(d + Math.sin(an + 0.4) * L)); x.stroke(); y.strokeStyle = 'rgba(255,255,255,.35)'; y.lineWidth = 2; y.beginPath(); y.moveTo(X(a), Y(d)); y.lineTo(X(a + Math.cos(an) * L), Y(d + Math.sin(an) * L)); y.stroke(); };
    if (p.beard) for (let i = 0; i < 5200 * p.beard; i++) { const a = (r() - 0.5) * 1.9, d = -0.35 - r() * 1.1, edge = -0.42 - 0.35 * (1 - Math.min(1, Math.abs(a) / 0.62)) ** 0.7; if (d > edge || (Math.abs(a) < mw * 1.08 && d > MY - mh - 0.15)) continue; hr(a, d, -Math.PI / 2 + a * 0.5, 0.06 + r() * 0.06); }
    if (p.stache) for (const s of [-1, 1]) for (let i = 0; i < 620 * p.stache; i++) { const t = r(), a = t * (0.3 + 0.12 * p.stache), d = -0.43 - 0.04 * t - 0.09 * t * t + (r() - 0.5) * 0.09 * (1 - t * 0.6) + (t > 0.75 && p.stache > 1 ? (t - 0.75) * 0.5 : 0); hr(a * s, d, s > 0 ? -0.35 : Math.PI + 0.35, 0.07); }
  }
  /* eye + mouth cut-outs */
  const almond = (k, s, m = 1) => { const o = (0.02 + 0.02 * p.age) * s; k.beginPath(); for (let i = 0; i <= 30; i++) { const n = -1 + i / 15; k.lineTo(X(EX * s + n * ew * s * m), Y(EY + 0.012 * n + eh * m * Math.pow(1 - n * n, 0.62))); } for (let i = 30; i >= 0; i--) { const n = -1 + i / 15; k.lineTo(X(EX * s + n * ew * s * m), Y(EY + 0.012 * n - eh * 0.82 * m * Math.pow(1 - n * n, 0.75))); } k.closePath(); };
  if (!p.blank) for (const s of [-1, 1]) {
    if (p.open > 0.12) { x.save(); x.filter = 'blur(2px)'; almond(x, s, 1.12); x.fillStyle = p.witch ? '#000' : 'rgba(45,12,8,.8)'; x.fill(); x.restore(); }
    else { line([[(EX - ew) * s, EY - 0.01], [EX * s, EY - 0.08], [(EX + ew) * s, EY]], 9, 0.95); for (let i = 0; i < 16; i++) { const n = -0.9 + i / 9; line([[(EX + n * ew) * s, EY - 0.055 + 0.045 * n * n], [(EX + n * ew * 1.08) * s, EY - 0.11], [(EX + n * ew * 1.13) * s, EY - 0.115]], 2.5, 0.8, false); } }
    if (p.tears) for (const [ox, len, w] of p.tears === 2 ? [[0.05, 0.95, 1], [-0.09, 0.42, 0.7]] : [[0.04, 0.85, 1]]) { const tx = (EX + ox) * s, y0 = EY - eh * 0.8, y1 = y0 - len, gr = x.createLinearGradient(0, Y(y0), 0, Y(y1)); gr.addColorStop(0, 'rgba(255,236,224,.5)'); gr.addColorStop(0.6, 'rgba(255,236,224,.2)'); gr.addColorStop(0.93, 'rgba(255,240,232,.5)'); gr.addColorStop(1, 'rgba(255,240,232,0)'); for (const [dx, st, lw] of [[4, 'rgba(70,24,14,.14)', 7], [0, gr, 4.5]]) { x.strokeStyle = st; x.lineWidth = lw * w; x.lineCap = 'round'; x.beginPath(); x.moveTo(X(tx) + dx, Y(y0)); x.bezierCurveTo(X(tx + 0.05 * s) + dx, Y(y0 - len * 0.35), X(tx - 0.01 * s) + dx, Y(y0 - len * 0.7), X(tx - 0.03 * s) + dx, Y(y1)); x.stroke(); } }
  }
  for (const k of [x]) { k.globalCompositeOperation = 'destination-out'; k.fillStyle = '#000'; if (p.open > 0.12) for (const s of [-1, 1]) { almond(k, s); k.fill(); } k.globalCompositeOperation = 'source-over'; }
  const skinM = new T.MeshPhysicalMaterial({ map: tex(c), bumpMap: tex(b, null, false), bumpScale: p.witch ? 5 : 2.2, roughness: p.witch ? 0.6 : 0.52, alphaTest: 0.5, side: T.DoubleSide, sheen: 0.3, sheenColor: new T.Color('#ff7755'), sheenRoughness: 0.5 });
  const skin = mesh(geo, skinM); skin.frustumCulled = false; G.add(skin);
  /* eyes */
  G.userData.eyes = []; G.userData.lids = [];
  if (p.open > 0.12) for (const s of [-1, 1]) {
    const [e, k] = cv(8, 512); const R = (deg) => (deg / 180) * 512;
    k.fillStyle = p.witch ? '#050303' : p.blind ? '#dfe6ec' : '#efe4da'; k.fillRect(0, 0, 8, 512);
    if (p.witch) { k.fillStyle = p.glow || '#ffd76a'; k.fillRect(0, 0, 8, R(16)); k.fillStyle = '#100400'; k.fillRect(0, 0, 8, R(5)); }
    else { const gr = k.createLinearGradient(0, R(26), 0, R(75)); gr.addColorStop(0, 'rgba(190,90,70,0)'); gr.addColorStop(1, 'rgba(170,60,50,.8)'); k.fillStyle = gr; k.fillRect(0, R(26), 8, 512); const ir = k.createLinearGradient(0, R(8), 0, R(27)); ir.addColorStop(0, p.iris); ir.addColorStop(0.6, '#6b3517'); ir.addColorStop(1, '#170703'); k.fillStyle = ir; k.fillRect(0, 0, 8, R(27)); k.fillStyle = '#020101'; k.fillRect(0, 0, 8, R(11)); }
    const eg = new T.SphereGeometry(0.235, 40, 40); eg.rotateX(Math.PI / 2);
    const eb = new T.Mesh(eg, new T.MeshPhysicalMaterial({ map: tex(e), roughness: 0.16, clearcoat: 1, emissive: p.witch ? p.glow || '#ffb52e' : '#554a44', emissiveMap: tex(e), emissiveIntensity: p.witch ? 1.6 : 0.55 }));
    const base = pt(Math.asin(Math.min(1, EX / 1.0)) / 1.42, EY / 1.42)[2]; eb.position.set(EX * s, EY, base - 0.165);
    eb.rotation.set(-p.gaze[1] * 0.55, p.gaze[0] * 0.6, 0); eb.userData.r0 = [eb.rotation.x, eb.rotation.y]; G.add(eb); G.userData.eyes.push(eb);
    if (!p.witch) { const lid = new T.Mesh(new T.SphereGeometry(0.243, 30, 14, 0, 7, 0, 1.25), flat(new T.Color(p.skin).multiply(new T.Color('#f3cdb8')), { roughness: 0.6 })); lid.position.copy(eb.position); lid.rotation.x = -0.42; G.add(lid); G.userData.lids.push(lid); }
    if (!p.witch) { const hl = new T.Mesh(new T.SphereGeometry(0.02, 8, 8), new T.MeshBasicMaterial({ color: '#fff' })); hl.position.set(EX * s - 0.045 + p.gaze[0] * 0.1, EY + 0.055 + p.gaze[1] * 0.08, base + 0.066); hl.userData.hl = true; G.add(hl); (G.userData.hls ||= []).push(hl); }
  }
  /* mouth: dark inside, gums, two rows of close-set teeth, tongue. rig(open 0..1, round -.5..1, brow) moves all of it together */
  if (!p.blank) {
    const z = pt(0, MY / 1.42)[2], In = new T.Group(), Lo = new T.Group(); G.add(In); In.add(Lo);
    const inn = new T.Mesh(new T.SphereGeometry(1, 28, 24), new T.MeshBasicMaterial({ color: p.witch ? '#080101' : '#120303', side: T.BackSide })); { const P = inn.geometry.attributes.position; for (let i = 0; i < P.count; i++) { const a = P.getX(i), b = P.getY(i); P.setX(i, a * (1 - 0.34 * Math.max(0, -b) ** 1.3)); P.setZ(i, P.getZ(i) - (a * mw * 1.3) ** 2 * 1.6 / 0.36); } } inn.scale.set(mw * 1.3, 0.52, 0.36); inn.position.set(0, MY - 0.14, z - 0.46); In.add(inn);
    const box = (w, h, d, pw) => { const q = new T.SphereGeometry(1, 14, 12), P = q.attributes.position, f = (v, e) => Math.sign(v) * Math.abs(v) ** e; for (let i = 0; i < P.count; i++) { const yy = P.getY(i), k = pw && yy < 0 ? 1 - pw * Math.abs(yy) ** 1.3 : 1; P.setXYZ(i, f(P.getX(i), 0.36) * w * k, f(yy, 0.4) * h, f(P.getZ(i), 0.7) * d); } q.computeVertexNormals(); return q; };
    const cols = (p.witch ? ['#a3946c', '#857450', '#b0a27c', '#645536'] : ['#d9ccb6', '#d2c3aa', '#dfd4c0']).map((c) => flat(c, { roughness: 0.32 })), gum = flat(p.witch ? '#2c0a0c' : '#6d2a2c', { roughness: 0.4 });
    const rowOf = (up) => { const n = p.witch ? 10 : 10, span = mw * (p.witch ? 1.62 : 1.45) * (up ? 1 : 0.88), Q = up ? In : Lo; for (let i = 0; i < n; i++) { const k = (i + 0.5) / n - 0.5, a = Math.abs(k) * 2, x = span * k, fang = p.witch && Math.abs(a - 0.5) < 0.12, h = p.witch ? (up ? 0.1 : 0.075) * (0.75 + r() * 0.5) + (fang ? 0.06 : 0) : (up ? 0.072 - 0.014 * a : 0.056), w = (span / n) * (p.witch ? 0.5 + r() * 0.08 : 0.54), t = mesh(box(w, h, 0.035, fang ? 0.7 : p.witch ? 0.25 * r() : 0.12), cols[Math.floor(r() * cols.length)]), top = up ? 0.105 : -0.085; if (!up) t.rotation.z = Math.PI; t.rotation.y = x * 1.5; if (p.witch) t.rotation.z += (r() - 0.5) * 0.16; t.position.set(x, lc(x) + (up ? top + (p.witch ? 0.05 : 0) - h : top - (p.witch ? 0.03 : 0) + h), z - (up ? 0.15 : 0.18) - x * x * 1.05); t.castShadow = false; Q.add(t); }
      for (let i = 0; i < 14; i++) { const x = span * ((i + 0.5) / 14 - 0.5) * 1.06, t = mesh(new T.SphereGeometry(up ? 0.045 : 0.032, 10, 8), gum, [x, lc(x) + (up ? 0.115 + (p.witch ? 0.05 : 0) : -0.08 - (p.witch ? 0.03 : 0)), z - (up ? 0.165 : 0.235) - x * x * 1.05]); t.castShadow = false; Q.add(t); } };
    rowOf(true); rowOf(false);
    const tg = mesh(new T.SphereGeometry(1, 24, 16), flat(p.witch ? '#3a0f12' : '#8a3d3c', { roughness: 0.35 }), [0, MY - 0.115, z - 0.34]); tg.scale.set(mw * 0.62, 0.055, 0.16); tg.rotation.x = 0.18; tg.castShadow = false; Lo.add(tg);
    G.userData.rig = (o, rd = 0, bw = 0) => { const m = skin.morphTargetInfluences; m[0] = o; m[1] = rd; m[2] = bw; Lo.position.y = -JD * 0.97 * o; Lo.position.z = -0.03 * o; In.scale.x = 1 - 0.13 * o - 0.36 * Math.max(0, rd); In.position.z = 0.07 * Math.max(0, rd); }; G.userData.rest = p.mouth * 1.05; G.userData.rig(G.userData.rest, 0, 0);
  }
  /* ears */
  for (const s of [-1, 1]) { const e = mesh(new T.SphereGeometry(0.2, 16, 16), flat(p.skin, { roughness: 0.6 }), [0.97 * s, 0.02, 0.0]); e.scale.set(0.35, 1, 0.65); G.add(e); }
  if (p.horns) for (const s of [-1, 1]) {
    const c = new T.CatmullRomCurve3([[0.5 * s, 0.9, 0.5], [0.75 * s, 1.35, 0.6], [0.95 * s, 1.8, 0.35], [0.8 * s, 2.25, 0.1]].map((v) => new T.Vector3(...v))), hg = new T.TubeGeometry(c, 40, 0.17, 14), P = hg.attributes.position;
    for (let i = 0; i < P.count; i++) { const q = Math.floor(i / 15), w = (1 - q / 41) * (1 + 0.1 * Math.sin(q * 1.6)), o = c.getPointAt(Math.min(1, q / 40)); P.setXYZ(i, o.x + (P.getX(i) - o.x) * w, o.y + (P.getY(i) - o.y) * w, o.z + (P.getZ(i) - o.z) * w); } hg.computeVertexNormals(); G.add(mesh(hg, flat('#231812', { roughness: 0.5 })));
  }
  if (p.pin) { const n = mesh(new T.SphereGeometry(0.035, 12, 12), gold(), [0.17, -0.25, pt(0.17 / 1.42, -0.25 / 1.42)[2] + 0.02]); G.add(n); }
  if (p.bindi) { const n = mesh(new T.SphereGeometry(0.05, 16, 16), flat('#a40f14'), [0, 0.47, pt(0, 0.47 / 1.42)[2]]); n.scale.z = 0.3; G.add(n); }
  G.userData.z = (px, py) => pt(Math.asin(Math.max(-1, Math.min(1, px / width(py)))) / 1.42, py / 1.42)[2];
  return G;
}

/* ---------- hand / foot: smooth-union SDF turned into a mesh (surface nets) ---------- */
function nets(f, lo, hi, h) {
  const n = lo.map((l, i) => Math.ceil((hi[i] - l) / h) + 1), id = (i, j, k) => i + n[0] * (j + n[1] * k), F = new Float32Array(n[0] * n[1] * n[2]);
  for (let k = 0; k < n[2]; k++) for (let j = 0; j < n[1]; j++) for (let i = 0; i < n[0]; i++) F[id(i, j, k)] = f(lo[0] + i * h, lo[1] + j * h, lo[2] + k * h);
  const V = new Int32Array(F.length).fill(-1), pos = [], ix = [];
  for (let k = 0; k < n[2] - 1; k++) for (let j = 0; j < n[1] - 1; j++) for (let i = 0; i < n[0] - 1; i++) {
    let c = 0, s = [0, 0, 0]; const C = []; for (let q = 0; q < 8; q++) C.push(F[id(i + (q & 1), j + ((q >> 1) & 1), k + (q >> 2))]);
    for (let a = 0; a < 8; a++) for (const d of [1, 2, 4]) if (!(a & d)) { const b = a | d; if (C[a] < 0 !== C[b] < 0) { const t = C[a] / (C[a] - C[b]); s[0] += (a & 1) + (d === 1 ? t : 0); s[1] += ((a >> 1) & 1) + (d === 2 ? t : 0); s[2] += (a >> 2) + (d === 4 ? t : 0); c++; } }
    if (c) { V[id(i, j, k)] = pos.length / 3; pos.push(lo[0] + (i + s[0] / c) * h, lo[1] + (j + s[1] / c) * h, lo[2] + (k + s[2] / c) * h); }
  }
  const quad = (a, b, c, d, fl) => (fl ? ix.push(a, b, c, a, c, d) : ix.push(a, c, b, a, d, c));
  for (let k = 1; k < n[2] - 1; k++) for (let j = 1; j < n[1] - 1; j++) for (let i = 1; i < n[0] - 1; i++) {
    const a = F[id(i, j, k)] < 0;
    if (a !== F[id(i + 1, j, k)] < 0) quad(V[id(i, j - 1, k - 1)], V[id(i, j, k - 1)], V[id(i, j, k)], V[id(i, j - 1, k)], a);
    if (a !== F[id(i, j + 1, k)] < 0) quad(V[id(i - 1, j, k - 1)], V[id(i - 1, j, k)], V[id(i, j, k)], V[id(i, j, k - 1)], a);
    if (a !== F[id(i, j, k + 1)] < 0) quad(V[id(i - 1, j - 1, k)], V[id(i, j - 1, k)], V[id(i, j, k)], V[id(i - 1, j, k)], a);
  }
  const g0 = new T.BufferGeometry(); g0.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g0.setIndex(ix); g0.computeVertexNormals(); return g0;
}
const cap = (x, y, z, a, b, ra, rb) => { const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], w = [x - a[0], y - a[1], z - a[2]], t = Math.max(0, Math.min(1, (w[0] * u[0] + w[1] * u[1] + w[2] * u[2]) / (u[0] ** 2 + u[1] ** 2 + u[2] ** 2))); return Math.hypot(w[0] - u[0] * t, w[1] - u[1] * t, w[2] - u[2] * t) - lerp(ra, rb, t); };
const smin = (a, b, k) => { const h = Math.max(0, k - Math.abs(a - b)) / k; return Math.min(a, b) - h * h * k * 0.25; };
/* fingers up +y, palm faces +z, thumb on +x (side=1). missing: index of the lost finger (0=index .. 3=little) */
export function hand({ curl = 0.15, spread = 0.12, missing = -1, skin = '#c98d68', side = 1, old = false, claw = 0, curls = null, thumb = 0.5 } = {}) {
  const segs = [], joints = [], tips = [], base = [[0.285, 0.47], [0.098, 0.53], [-0.092, 0.5], [-0.268, 0.41]], L = [0.74, 0.83, 0.77, 0.6], th = old ? 0.071 : 0.08, fat = [1, 1.03, 0.98, 0.86];
  base.forEach(([bx, by], i) => {
    const lost = missing === i, cu = curls ? curls[i] : curl * (1 + i * 0.12); let q = [bx, by, 0], a = -cu * 0.5; const sp = (1.5 - i) * spread, LL = (L[i] + claw * 0.25) * (lost ? 0.2 : 1);
    for (let s = 0; s < (lost ? 1 : 3); s++) { const l = LL * [0.45, 0.31, 0.24][s] * (lost ? 2 : 1); a += cu * [0.95, 1.2, 0.8][s]; const e = [q[0] + Math.sin(sp) * Math.cos(a) * l, q[1] + Math.cos(sp) * Math.cos(a) * l, q[2] + Math.sin(a) * l], w = th * fat[i]; segs.push([q, e, w * (1.1 - s * 0.13), w * (0.99 - s * 0.13)]); joints.push([...q, w * ((old ? 1.09 : 1.07) - s * 0.125)]); q = e; }
    if (!lost) tips.push([q, a, sp, th * fat[i] * 0.73]);
  });
  const t0 = [0.17, -0.1, 0.05], t1 = [0.25 + 0.3 * Math.sin(thumb + 0.3), 0.14, 0.13], t2 = [t1[0] + 0.23 * Math.sin(thumb), t1[1] + 0.25, 0.16], t3 = [t2[0] + 0.15 * Math.sin(thumb * 0.7), t2[1] + 0.21, 0.17]; segs.push([t0, t1, 0.15, 0.108], [t1, t2, 0.1, 0.086], [t2, t3, 0.088, 0.066]); joints.push([...t2, 0.092]);
  const f = (x, y, z) => { let d = smin(cap(x, y, z, [0.19, 0.4, 0], [0.1, -0.22, 0], 0.115, 0.13), cap(x, y, z, [-0.18, 0.34, 0], [-0.09, -0.22, 0], 0.11, 0.125), 0.16); d = smin(d, cap(x, y, z, [0, 0.42, -0.005], [0, -0.15, 0], 0.115, 0.125), 0.14); d = smin(d, cap(x, y, z, [-0.17, 0.12, 0.05], [-0.1, -0.12, 0.04], 0.1, 0.1), 0.1); d = smin(d, cap(x, y, z, [0, -0.2, 0], [0, -1.15, 0], 0.142, 0.17), 0.18);
    let e = 9; for (const s of segs) e = smin(e, cap(x, y, z, ...s), 0.022); for (const j of joints) e = smin(e, Math.hypot(x - j[0], y - j[1], z - j[2]) - j[3], 0.03); d = smin(d, e, 0.075);
    if (z < 0 && y < 0.5 && y > -0.35) for (const b of base) { const t = (y + 0.35) / 0.85, tx = b[0] * (0.35 + 0.65 * t); d -= (old ? 0.017 : 0.006) * Math.exp(-(((x - tx) / 0.026) ** 2)) * Math.sin(Math.PI * Math.min(1, Math.max(0, t))); }
    return d; };
  const geo = nets(f, [-0.8, -1.2, -0.32], [0.95, 1.75, 0.98], 0.0255), G = new T.Group();
  const [c, x] = cv(512, 512), r = rng(4); x.fillStyle = '#808080'; x.fillRect(0, 0, 512, 512); for (let i = 0; i < 7000; i++) { x.fillStyle = `rgba(0,0,0,${r() * 0.22})`; x.fillRect(r() * 512, r() * 512, 2, 2); } if (old) for (let i = 0; i < 260; i++) { const a = r() * 512, b = r() * 512; x.strokeStyle = `rgba(0,0,0,${0.1 + r() * 0.2})`; x.lineWidth = 1.5; x.beginPath(); x.moveTo(a, b); x.quadraticCurveTo(a + 14, b + 5 * (r() - 0.5), a + 26 + r() * 20, b + 8 * (r() - 0.5)); x.stroke(); }
  const P = geo.attributes.position, uv = [], cl = [], k0 = new T.Color(skin), k1 = k0.clone().multiply(new T.Color('#b9705c')), k2 = k0.clone().multiply(new T.Color('#8d5a4c')), k = new T.Color();
  for (let i = 0; i < P.count; i++) { const px = P.getX(i), py = P.getY(i), pz = P.getZ(i); uv.push(px, py); let kn = 0; for (const j of joints) kn = Math.max(kn, Math.exp(-((px - j[0]) ** 2 + (py - j[1]) ** 2 + (pz - j[2]) ** 2) / 0.012)); let tp = 0; for (const [q] of tips) tp = Math.max(tp, Math.exp(-((px - q[0]) ** 2 + (py - q[1]) ** 2 + (pz - q[2]) ** 2) / 0.02)); k.copy(k0).lerp(k1, Math.min(0.75, 0.5 * kn + 0.45 * tp)); if (pz > 0.03 && !claw) k.lerp(k1, 0.18); if (old) k.lerp(k2, 0.35 * Math.max(0, Math.sin(px * 23 + 2 * Math.sin(py * 9)) * Math.sin(py * 19)) ** 2); cl.push(k.r, k.g, k.b); }
  geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); geo.setAttribute('color', new T.Float32BufferAttribute(cl, 3));
  G.add(mesh(geo, new T.MeshPhysicalMaterial({ vertexColors: true, bumpMap: tex(c, [2, 2], false), bumpScale: old ? 2.2 : 1.2, roughness: 0.55, side: T.DoubleSide })));
  for (const [q, a, sp, w] of tips) { const o = new T.Group(); o.position.set(...q); o.rotation.set(a, 0, -sp); if (claw) { const n = mesh(new T.ConeGeometry(w * 0.85, 0.36, 10), flat('#17110d', { roughness: 0.3 })); n.position.y = 0.17; n.scale.z = 0.7; o.add(n); } else { const n = mesh(new T.SphereGeometry(w * 0.72, 16, 12), flat(old ? '#b79a80' : '#dba692', { roughness: 0.28 })); n.scale.set(1, 1.35, 0.32); n.position.set(0, 0.012, -w * 0.86); o.add(n); } G.add(o); }
  { const o = new T.Group(), a = Math.atan2(t3[0] - t2[0], t3[1] - t2[1]); o.position.set(...t3); o.rotation.z = -a; const n = mesh(new T.SphereGeometry(0.052, 16, 12), flat(claw ? '#17110d' : old ? '#b79a80' : '#dba692', { roughness: 0.28 })); n.scale.set(1, 1.35, 0.35); n.position.set(0.012, 0.01, -0.052); o.add(n); G.add(o); }
  G.scale.x = side; return G;
}
export function bangles(n = 3, r = 0.24, color) { const G = new T.Group(); for (let i = 0; i < n; i++) { const t = mesh(new T.TorusGeometry(r, 0.032, 10, 40), color ? flat(color, { roughness: 0.25 }) : gold(), [0, -0.36 - i * 0.075, 0]); t.rotation.x = Math.PI / 2 + (i % 2 ? 0.08 : -0.06); G.add(t); } return G; }
/* sleeve from a to b (stuffed-cloth look with creases) */
export function sleeve(a, b, r0, r1, mat, cuff) {
  const A = new T.Vector3(...a), B = new T.Vector3(...b), L = A.distanceTo(B), geo = new T.CylinderGeometry(r1, r0, L, 40, 40, true), P = geo.attributes.position;
  for (let i = 0; i < P.count; i++) { const y = P.getY(i) / L + 0.5, an = Math.atan2(P.getZ(i), P.getX(i)), k = 1 + 0.045 * Math.sin(y * 34 + 2 * Math.sin(an)) + 0.1 * Math.sin(y * Math.PI); P.setX(i, P.getX(i) * k); P.setZ(i, P.getZ(i) * k); } geo.computeVertexNormals();
  const G = new T.Group(); G.add(mesh(geo, mat)); if (cuff) for (let i = 0; i < 3; i++) { const t = mesh(new T.TorusGeometry(r1 * 1.04, 0.035, 8, 36), cuff, [0, L / 2 - 0.05 - i * 0.1, 0]); t.rotation.x = Math.PI / 2; G.add(t); }
  G.position.copy(A).add(B).multiplyScalar(0.5); G.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), B.clone().sub(A).normalize()); return G;
}
/* ---------- body + dupatta ---------- */
export function person({ f = {}, dress = '#8a1846', veil = '#a51d55', trim = '#e0a13a', hair = '#0b0706', motif = 'rgba(240,190,90,.5)', veiled = true, back = false, arms = true, strands = 26, wild = 0, head = null, hatC = '#b8792a', scarf = true, name = '', talk = false, tilt = [0, 0, 0], seed = 3 } = {}) {
  if (head) { veiled = false; if (head !== 'long') strands = 0; }
  const G = new T.Group(), r = rng(seed), dm = cloth(dress, { rep: [5, 4], motif, seed }), vm = cloth(veil, { rep: [5, 3], motif, seam: false, seed: seed + 1 }), tm = cloth(trim, { rep: [1, 14], seam: false }), hm = flat(hair, { roughness: 0.45 });
  const lathe = (prof, m, ph0 = 0, ph = Math.PI * 2, fold = 0.03, k = 9, seg = 160) => { const geo = new T.LatheGeometry(new T.SplineCurve(prof.map((q) => new T.Vector2(q[0], q[1]))).getPoints(90), seg, ph0, ph), P = geo.attributes.position; for (let i = 0; i < P.count; i++) { const x = P.getX(i), z = P.getZ(i), y = P.getY(i), a = Math.atan2(x, z), q = 1 + fold * Math.min(1, Math.max(0, (-1.2 - y) / 2 + (m === vm ? 0.9 : 0))) * Math.sin(a * k + y * 0.7) + 0.02 * Math.sin(y * 7 + 3 * Math.cos(a)); P.setX(i, x * q); P.setZ(i, z * q * 0.86); } geo.computeVertexNormals(); return mesh(geo, m); };
  G.add(lathe([[0.01, -1.05], [0.6, -1.1], [1.0, -1.45], [1.45, -1.95], [1.55, -2.8], [1.4, -4.2], [1.75, -7.5], [2.0, -9]], dm, 0, 7, 0.07, 14));
  /* wrapped scarf folds on the chest */
  if (scarf) { const U = 90, V = 150, ps = [], uv = [], ix = []; for (let j = 0; j <= V; j++) for (let i = 0; i <= U; i++) { const a = (i / U - 0.5) * 4.4, v = j / V, sag = 0.75 * Math.cos(a * 0.75) + 0.12 * Math.sin(a * 2.3 + seed), y = -1.36 - v * 1.75 - sag * (0.25 + v * 0.75) + 0.5, ph = v * 17 + 0.9 * Math.sin(a * 1.7 + v * 5 + seed), rg = Math.abs(Math.sin(ph / 2)), R = lerp(0.98, 1.72, ss(0, 0.5, v)) + 0.17 * Math.pow(rg, 0.6) * ss(0, 0.12, v) + 0.02 * Math.sin(a * 21 + v * 30) - 0.12 * ss(0.94, 1, v); ps.push(R * Math.sin(a), y, R * Math.cos(a) * 0.84); uv.push(a * 0.4, v); } for (let j = 0; j < V; j++) for (let i = 0; i < U; i++) { const a = j * (U + 1) + i, b = a + U + 1; ix.push(a, b, a + 1, b, b + 1, a + 1); } const e = new T.BufferGeometry(); e.setAttribute('position', new T.Float32BufferAttribute(ps, 3)); e.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); e.setIndex(ix); e.computeVertexNormals(); const m = mesh(e, vm); if (back) m.rotation.y = Math.PI; G.add(m); }
  else { /* kurta: neck, stand collar, placket with buttons */
    G.add(mesh(new T.CylinderGeometry(0.44, 0.55, 0.9, 30), flat(f.skin || '#c98d68'), [0, -1.35, -0.15])); const col = mesh(new T.TorusGeometry(0.62, 0.13, 12, 50), vm, [0, -1.47, 0]); col.rotation.x = Math.PI / 2 + 0.12; col.scale.set(1, 0.95, 1.7); G.add(col);
    const front = (y) => lerp(0.8, 1.42, ss(-1.5, -2.6, y)), pl = mesh(new T.PlaneGeometry(0.34, 2.1, 1, 24), tm), P = pl.geometry.attributes.position; for (let i = 0; i < P.count; i++) { const y = P.getY(i) - 2.65; P.setY(i, y); P.setZ(i, front(y) + 0.14); } pl.geometry.computeVertexNormals(); G.add(pl);
    for (let i = 0; i < 4; i++) G.add(mesh(new T.SphereGeometry(0.065, 12, 10), gold(), [0, -1.9 - i * 0.42, front(-1.9 - i * 0.42) + 0.17]));
  }
  const H = new T.Group(); H.rotation.set(...tilt); G.add(H);
  const FC = [];
  if (!back) { const base = face(f); H.add(base); FC.push([f.mouth || 0, base]); }
  const sk = mesh(new T.SphereGeometry(1.13, 48, 36, 0, 7, 0, back ? 3.2 : veiled ? 1.12 : 1.2), hm, [0, 0.33, -0.18]); sk.scale.set(0.97, 1.05, 0.98); if (!back) sk.rotation.x = -0.3; if (head !== 'bald') H.add(sk); if (!veiled && !back && (!head || head === 'long')) for (let i = 0; i < 70; i++) { const a = (i / 69 - 0.5) * 2.7, c = new T.CatmullRomCurve3([[0.06 * Math.sin(a), 1.5, 0.05], [0.72 * Math.sin(a), 1.4, 0.72 * Math.cos(a) - 0.1], [1.03 * Math.sin(a), 0.98 - 0.2 * a * a - r() * 0.1, 1.0 * Math.cos(a) - 0.05], [1.1 * Math.sin(a) + 0.12 * Math.sign(a), 0.55 - 0.35 * Math.abs(a) - r() * 0.3, 0.9 * Math.cos(a) - 0.02]].slice(0, Math.abs(a) > 0.55 ? 4 : 3).map((v) => new T.Vector3(...v))); H.add(mesh(new T.TubeGeometry(c, 18, 0.045, 5), hm)); }
  const bk = mesh(new T.SphereGeometry(1.05, 40, 30), hm, [0, 0.1, -0.42]); bk.scale.set(1, 1.2, 0.8); if (veiled && !back) { bk.scale.set(0.95, 0.95, 0.72); bk.position.set(0, 0.3, -0.5); } H.add(bk);
  if (head === 'bald') { bk.material = flat(f.skin || '#c98d68', { roughness: 0.55 }); bk.scale.set(0.95, 1.2, 0.5); bk.position.z = -0.5; const d = mesh(new T.SphereGeometry(1.02, 40, 30, 0, 7, 0, 1.6), bk.material, [0, 0.42, -0.2]); d.scale.set(0.9, 1.22, 0.95); d.rotation.x = -0.25; H.add(d); }
  if (head === 'short' || head === 'topi' || head === 'pagdi') for (const s of [-1, 1]) { const b = mesh(new T.SphereGeometry(0.3, 16, 14), hm, [0.93 * s, 0.38, 0.05]); b.scale.set(0.35, 1.25, 0.8); H.add(b); }
  if (head === 'short') { const hc = mesh(new T.SphereGeometry(1.1, 40, 24, 0, 7, 0, 1.35), hm, [0, 0.42, -0.16]); hc.rotation.x = -0.36; hc.scale.set(0.98, 1.1, 1); H.add(hc); const hs = new T.Group(); for (let i = 0; i < 520; i++) { const a = r() * 6.28, q = 0.1 + r(), st = [1.08 * Math.sin(q) * Math.cos(a), 0.42 + 1.2 * Math.cos(q), -0.16 + 1.1 * Math.sin(q) * Math.sin(a)]; if (st[2] > 0.5 && st[1] < 0.95) continue; const c = new T.CatmullRomCurve3([st, [st[0] * 1.08 + 0.05, st[1] + 0.09, st[2] + 0.1], [st[0] * 1.12 + 0.14, st[1] + 0.04, st[2] + 0.24]].map((v) => new T.Vector3(...v))); hs.add(mesh(new T.TubeGeometry(c, 6, 0.035, 5), hm)); } H.add(merge(hs)); }
  if (head === 'topi') { const tm2 = cloth(hatC, { rep: [6, 1], motif: 'rgba(120,100,70,.4)', seam: false }), tp = mesh(new T.CylinderGeometry(0.92, 1.05, 0.62, 50, 6), tm2, [0, 1.22, -0.14]), tt = mesh(new T.SphereGeometry(0.92, 40, 12, 0, 7, 0, 1.57), tm2, [0, 1.51, -0.18]); tt.scale.y = 0.28; tt.rotation.x = tp.rotation.x = -0.14; H.add(tp, tt); }
  if (head === 'pagdi') { const pm = cloth(hatC, { rep: [14, 1], seam: false, seed: seed + 5 }); for (let i = 0; i < 7; i++) { const t = mesh(new T.TorusGeometry(1.02 - Math.abs(i - 2) * 0.05, 0.2, 16, 70), pm, [(i % 2 - 0.5) * 0.05, 0.86 + i * 0.17, -0.12]); t.rotation.set(Math.PI / 2 - 0.12 + (i % 2 ? 0.13 : -0.1), (i % 3 - 1) * 0.14, 0); H.add(t); } const tp = mesh(new T.SphereGeometry(0.85, 30, 16), pm, [0, 1.62, -0.14]); tp.scale.y = 0.55; H.add(tp); }
  const HS = new T.Group(); H.add(HS);
  for (const s of [-1, 1]) for (let i = 0; i < strands; i++) { const q = i / strands, x0 = 0.93 + 0.12 * r(), z0 = 0.42 - q * 0.75, w = wild; const c = new T.CatmullRomCurve3([[0.5 * s, 1.18, 0.42 - q * 0.5], [x0 * s * 0.98, 0.72, z0 + 0.1], [(x0 + 0.06 + w * r() * 0.5) * s, -0.2, z0 + 0.1], [(x0 + w * r() * 0.9 - 0.05) * s, -1.3 - r() * 0.3, z0 + 0.32], [(x0 + w * r() * 1.3 - 0.1 * r()) * s, -2.0 - r() * (0.7 + w * 2.5), z0 + 0.55 + r() * 0.2]].map((v) => new T.Vector3(...v))); HS.add(mesh(new T.TubeGeometry(c, 26, 0.028 + r() * 0.03, 5), hm)); }
  merge(HS);
  if (veiled) {
    const gap = back ? 0 : 0.98, prof = [[0.01, 1.72], [0.6, 1.62], [1.08, 1.25], [1.3, 0.6], [1.34, -0.3], [1.5, -1.3], [1.95, -2.1], [2.05, -3.6], [2.2, -6]];
    const v = lathe(prof, vm, gap, Math.PI * 2 - 2 * gap, 0.05, 11); v.position.z = -0.12; G.add(v);
    if (!back) { const pts = new T.SplineCurve(prof.map((q) => new T.Vector2(...q))).getPoints(70); for (const s of [-1, 1]) { const ps = [], ix = [], uv = []; pts.forEach((q, i) => { for (const [a, o] of [[gap - 0.02, 0.05], [gap + 0.2, 0.06]]) { const R = q.x + o; ps.push(s * R * Math.sin(a), q.y + 0.01, R * Math.cos(a) * 0.86 - 0.1); uv.push(o * 9, i / 70); } if (i) { const b = i * 2; ix.push(b - 2, b, b - 1, b, b + 1, b - 1); } }); const e = new T.BufferGeometry(); e.setAttribute('position', new T.Float32BufferAttribute(ps, 3)); e.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); e.setIndex(ix); e.computeVertexNormals(); G.add(mesh(e, tm)); }
      /* front hem over the forehead */
      const c = new T.CatmullRomCurve3(Array.from({ length: 21 }, (_, i) => { const a = (i / 20 - 0.5) * 2.1; return new T.Vector3(1.14 * Math.sin(a), 1.2 - 0.28 * (a * a) / 1.1 + 0.08, 0.96 * Math.cos(a) - 0.08); })); const hood = mesh(new T.SphereGeometry(1.2, 60, 30, 0, 7, 0, 0.9), vm, [0, 0.42, -0.1]); hood.rotation.x = 0.2; hood.scale.set(1.02, 1.08, 0.98); H.add(hood); H.add(mesh(new T.TubeGeometry(c, 40, 0.07, 10), tm)); }
  }
  G.userData = { person: true, name, head: H, tilt, faces: FC, hair: HS, seed, talk }; return G;
}
/* arm + hand together: shoulder a -> elbow e -> wrist w ; rot = hand euler */
export function arm(a, e, w, rot, mat, hopt = {}, bang = 3, cuff = null, bcol) {
  const G = new T.Group(), h = new T.Group(); h.position.set(...w); h.rotation.set(...rot); h.scale.setScalar(0.85); h.add(hand(hopt)); if (bang) h.add(bangles(bang, 0.2, bcol)); G.add(h);
  const at = (y) => new T.Vector3(0, y * 0.85, 0).applyEuler(h.rotation).add(h.position), c0 = at(-0.62), c1 = at(-1.02), el = new T.Vector3(...e), S0 = new T.Vector3(...a);
  /* one soft sleeve tube: shoulder, elbow, in line with the wrist, open cuff */
  const cu = new T.CatmullRomCurve3([S0, S0.clone().lerp(el, 0.55), el, el.clone().lerp(c1, 0.6), c1, c0], false, 'centripetal'), N = 90, K = 36, geo = new T.TubeGeometry(cu, N, 1, K, false), P = geo.attributes.position;
  for (let i = 0; i <= N; i++) { const t = i / N, o = cu.getPointAt(t), R = lerp(0.48, 0.25, ss(0, 0.93, t)) + 0.05 * ss(0.94, 1, t); for (let k = 0; k <= K; k++) { const n = i * (K + 1) + k, an = (k / K) * 6.283, q = R * (1 + 0.05 * Math.sin(t * 46 + 2 * Math.sin(an)) * (1 - ss(0.9, 0.97, t)) + 0.03 * Math.sin(an * 3 + t * 9)); P.setXYZ(n, o.x + (P.getX(n) - o.x) * q, o.y + (P.getY(n) - o.y) * q, o.z + (P.getZ(n) - o.z) * q); } }
  geo.computeVertexNormals(); { const n = geo.attributes.normal; for (let i = 0; i <= N; i++) { const a0 = i * (K + 1), b0 = a0 + K, v = new T.Vector3(n.getX(a0) + n.getX(b0), n.getY(a0) + n.getY(b0), n.getZ(a0) + n.getZ(b0)).normalize(); n.setXYZ(a0, v.x, v.y, v.z); n.setXYZ(b0, v.x, v.y, v.z); } } const uvA = geo.attributes.uv; for (let i = 0; i < uvA.count; i++) uvA.setXY(i, uvA.getY(i), uvA.getX(i) * 1.6); G.add(mesh(geo, mat));
  const hem = mesh(new T.TorusGeometry(0.3, 0.03, 10, 40), cuff || mat, [0, 0, 0]); hem.position.copy(c0); hem.quaternion.setFromUnitVectors(new T.Vector3(0, 0, 1), c0.clone().sub(c1).normalize()); G.add(hem); return G;
}

/* plait hanging down -y, with n red knots */
export function braid(n = 6, len = 14, { hair = '#120a07', thread = '#c4151c' } = {}) {
  const G = new T.Group(), hm = flat(hair, { roughness: 0.42 }), tm = flat(thread, { roughness: 0.7 }), r = rng(8);
  for (let i = 0; i < len; i++) for (const s of [-1, 1]) for (let k = 0; k < 9; k++) { const o = (k - 4) * 0.036, c = new T.CatmullRomCurve3([[s * 0.34, 0.3 + o, -0.04], [s * 0.3, 0.02 + o, 0.15 + 0.02 * Math.cos(k)], [s * 0.05, -0.2 + o, 0.22], [-s * 0.12, -0.35 + o, 0.05]].map((v) => new T.Vector3(...v))); const m = mesh(new T.TubeGeometry(c, 12, 0.036, 6), hm, [0, -i * 0.34 - (s > 0 ? 0.17 : 0), 0]); const w = 1 - 0.35 * (i / len); m.scale.set(w, 1, w); G.add(m); }
  for (let i = 0; i < n; i++) { const y = -0.75 - i * ((len * 0.34 - 1.0) / 7), w = 1 - 0.35 * (-y / (len * 0.34)); for (let k = 0; k < 5; k++) { const t = mesh(new T.TorusGeometry(0.37 * w, 0.035, 8, 40), tm, [0, y + (k - 2) * 0.05, 0.03]); t.rotation.set(Math.PI / 2 + (r() - 0.5) * 0.25, (r() - 0.5) * 0.2, 0); t.scale.y = 0.75; G.add(t); } const b = mesh(new T.SphereGeometry(0.1, 12, 12), tm, [0, y, 0.33 * w]); G.add(b); for (const s of [-1, 1]) { const c = new T.CatmullRomCurve3([[0, y, 0.34 * w], [0.14 * s, y - 0.06, 0.42 * w], [0.2 * s, y - 0.3, 0.38 * w]].map((v) => new T.Vector3(...v))); G.add(mesh(new T.TubeGeometry(c, 14, 0.022, 6), tm)); } }
  return merge(G);
}

/* ---------- sets ---------- */
const bump = (c, rep) => tex(c, rep, false);
export function wallMat(tint = '#7d5a43', rep = [2, 2], seed = 9) {
  const r = rng(seed), [c, x] = cv(1024, 1024), [b, y] = cv(1024, 1024); x.fillStyle = tint; x.fillRect(0, 0, 1024, 1024); y.fillStyle = '#999'; y.fillRect(0, 0, 1024, 1024);
  const brick = (cx, cy, R) => { x.save(); y.save(); for (const k of [x, y]) { k.beginPath(); for (let i = 0; i < 18; i++) { const a = i / 2.865, q = R * (0.65 + r() * 0.0 + 0.35 * Math.abs(Math.sin(i * 2.3 + cx))); k.lineTo(cx + Math.cos(a) * q * 1.4, cy + Math.sin(a) * q); } k.closePath(); k.clip(); } x.fillStyle = '#2e1a12'; x.fillRect(0, 0, 1024, 1024); y.fillStyle = '#222'; y.fillRect(0, 0, 1024, 1024); for (let j = 0; j < 26; j++) for (let i = -1; i < 12; i++) { const a = i * 96 + (j % 2) * 48, d = j * 40, l = 0.7 + r() * 0.5; x.fillStyle = `rgb(${120 * l},${58 * l},${36 * l})`; x.fillRect(a + 4, d + 4, 88, 32); y.fillStyle = '#777'; y.fillRect(a + 5, d + 5, 86, 30); } x.restore(); y.restore(); };
  brick(230, 260, 170); brick(800, 700, 210); brick(120, 860, 120);
  for (let i = 0; i < 600; i++) { x.fillStyle = `rgba(${r() < 0.6 ? '20,8,4' : '230,190,140'},${r() * 0.07})`; x.beginPath(); x.ellipse(r() * 1024, r() * 1024, 10 + r() * 90, 8 + r() * 50, r() * 3, 0, 7); x.fill(); } for (let i = 0; i < 9000; i++) { y.fillStyle = `rgba(0,0,0,${r() * 0.3})`; y.fillRect(r() * 1024, r() * 1024, 3, 3); }
  return new T.MeshStandardMaterial({ map: tex(c, rep), bumpMap: bump(b, rep), bumpScale: 6, roughness: 0.95 });
}
export function woodMat(tint = '#5a2c17', rep = [1, 1], planks = 5, seed = 2) {
  const r = rng(seed), [c, x] = cv(1024, 1024), [b, y] = cv(1024, 1024), pw = 1024 / planks; x.fillStyle = tint; x.fillRect(0, 0, 1024, 1024); y.fillStyle = '#aaa'; y.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < planks; i++) { x.fillStyle = `rgba(${r() < 0.5 ? '0,0,0' : '255,200,140'},${r() * 0.16})`; x.fillRect(i * pw, 0, pw, 1024); for (let k = 0; k < 60; k++) { const q = i * pw + r() * pw, a = r() * 0.28; for (const [z, w] of [[x, a], [y, a * 2]]) { z.strokeStyle = `rgba(0,0,0,${w})`; z.lineWidth = 1 + r() * 2; z.beginPath(); z.moveTo(q, 0); z.bezierCurveTo(q + r() * 18, 340, q - r() * 18, 680, q + r() * 9, 1024); z.stroke(); } } x.fillStyle = 'rgba(0,0,0,.85)'; x.fillRect(i * pw - 3, 0, 6, 1024); y.fillStyle = '#000'; y.fillRect(i * pw - 4, 0, 8, 1024); }
  return new T.MeshStandardMaterial({ map: tex(c, rep), bumpMap: bump(b, rep), bumpScale: 5, roughness: 0.8 });
}
/* double door centred on x=0, floor y=0. ajar 0..1 opens the right leaf inwards */
export function door({ ajar = 0, w = 6, h = 11, tint = '#145a55' } = {}) {
  const G = new T.Group(), wm = woodMat(tint, [1, 1], 4), fm = woodMat('#4a2413', [1, 1], 2), im = flat('#2a2520', { metalness: 0.6, roughness: 0.5 });
  for (const s of [-1, 1]) { const L = new T.Group(); L.position.set((s * w) / 2, 0, 0); L.name = s > 0 ? 'leaf' : 'leafL'; if (s > 0) L.rotation.y = ajar * 1.1; const o = new T.Group(); o.position.x = (-s * w) / 4; L.add(o); o.add(mesh(new T.BoxGeometry(w / 2 - 0.03, h, 0.3), wm, [0, h / 2, 0])); for (const y of [1.7, h / 2, h - 1.6]) { o.add(mesh(new T.BoxGeometry(w / 2 - 0.1, 0.5, 0.1), im, [0, y, 0.2])); for (let i = 0; i < 4; i++) { const n = mesh(new T.SphereGeometry(0.11, 14, 10), gold(), [-w / 4 + 0.35 + i * (w / 2 - 0.7) / 3, y, 0.27]); o.add(n); } } const k = mesh(new T.TorusGeometry(0.34, 0.07, 10, 30), gold(), [-s * (w / 4 - 0.5), h / 2 - 1.1, 0.3]); o.add(k); G.add(L); }
  for (const s of [-1, 1]) G.add(mesh(new T.BoxGeometry(0.8, h + 0.8, 0.9), fm, [s * (w / 2 + 0.4), h / 2, 0])); G.add(mesh(new T.BoxGeometry(w + 2.4, 0.9, 1.1), fm, [0, h + 0.45, 0]));
  for (let i = 0; i < 13; i++) { const a = i / 12 - 0.5, b = mesh(new T.SphereGeometry(0.21, 14, 12), flat(i % 2 ? '#c8641a' : '#d79a2b', { roughness: 0.9 }), [a * (w + 0.6), h - 0.15 - 1.1 * (1 - 4 * a * a) * 0.7, 0.75]); G.add(b); }
  return G;
}
export function lantern(int = 60) { const G = new T.Group(); const im = flat('#3b2a1c', { metalness: 0.6, roughness: 0.4 }); G.add(mesh(new T.CylinderGeometry(0.42, 0.5, 0.25, 20), im), mesh(new T.CylinderGeometry(0.2, 0.42, 0.3, 20), im, [0, 1.35, 0])); const gl = new T.Mesh(new T.CylinderGeometry(0.34, 0.38, 1.05, 20), new T.MeshBasicMaterial({ color: '#ffd48a' })); gl.position.y = 0.66; G.add(gl); for (let i = 0; i < 4; i++) G.add(mesh(new T.CylinderGeometry(0.03, 0.03, 1.1), im, [0.43 * Math.cos(i * 1.57), 0.66, 0.43 * Math.sin(i * 1.57)])); const h = mesh(new T.TorusGeometry(0.4, 0.035, 8, 30, Math.PI), im, [0, 1.45, 0]); G.add(h); const l = new T.PointLight('#ff8a35', int, 40, 1.7); l.position.y = 0.8; l.userData.flick = int; G.add(l); return G; }
export function room({ wall = '#6e4a36', ajar = 0, doorX = 0, z = -7, noDoor = false, tint } = {}) {
  const G = new T.Group(); const w = mesh(new T.PlaneGeometry(44, 22), wallMat(wall, [3, 1.5]), [0, 11, z - 0.3]);
  if (ajar > 0) { const m = w.material; for (const [x, ww] of [[-13 + doorX - 3, 26], [13 + doorX + 3, 26]]) G.add(mesh(new T.PlaneGeometry(ww, 22), m, [x, 11, z - 0.3])); G.add(mesh(new T.PlaneGeometry(6, 11), m, [doorX, 16.5, z - 0.3])); } else G.add(w);
  const f = mesh(new T.PlaneGeometry(44, 40), woodMat('#4e2816', [3, 2], 6), [0, 0, 5]); f.rotation.x = -Math.PI / 2; G.add(f);
  for (let i = -3; i < 4; i++) G.add(mesh(new T.BoxGeometry(0.7, 0.8, 30), woodMat('#2c170d', [1, 1], 1), [i * 5, 14.4, 4]));
  if (!noDoor) { const d = door({ ajar, tint }); d.position.set(doorX, 0, z); G.add(d); } return G;
}
export function charpai() { const G = new T.Group(), w = woodMat('#5a2f18', [1, 1], 1), m = cloth('#5c2030', { rep: [3, 6], motif: 'rgba(230,170,80,.4)', seam: false }); G.add(mesh(new T.BoxGeometry(6, 0.5, 11), w, [0, 2, 0])); const q = mesh(new T.BoxGeometry(5.7, 0.5, 10.6, 30, 1, 30), m, [0, 2.45, 0]); G.add(q); for (const x of [-2.9, 2.9]) for (const z of [-5.3, 5.3]) G.add(mesh(new T.CylinderGeometry(0.22, 0.3, 3.4, 16), w, [x, 1.6, z])); return G; }

export { g, ss, lerp, cv, tex, mesh, nets, cap, smin };

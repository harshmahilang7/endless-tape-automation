// Paanchvi Thaali: the family, their floor-seat kitchen and the plates. Shared by cast.js and shots.js (and by later parts).
import * as K from './engine/horror.js';
const T = K.T, PI = Math.PI;
export const FL = -5; // floor height when the head of a seated person is at y 0
export const put = (o, x = 0, y = 0, z = 0, ry = 0, s = 1) => { o.position.set(x, y, z); o.rotation.y = ry; o.scale.setScalar(s); return o; };
const mk = (base, bf) => (f = {}, o = {}) => K.person({ ...base, ...o, f: { ...bf, ...f } });
export const MAA = { name: 'maa', dress: '#1d5548', veil: '#27705d', trim: '#d9b45a', seed: 6 };
export const maa = mk(MAA, { skin: '#b97f5c', age: 0.5, pin: true, bindi: true, seed: 12, freckle: 0.4, jaw: 1.1 });
export const baba = mk({ name: 'baba', head: 'pagdi', hatC: '#7d2f1c', dress: '#b9a887', veil: '#a89670', trim: '#8d7a55', motif: null, scarf: false, seed: 8 }, { skin: '#a5673f', age: 0.6, stache: 1.35, brow: -0.1, seed: 41, jaw: 1.2 });
const bhai0 = mk({ name: 'bhai', head: 'short', dress: '#2c4f7c', veil: '#355f92', trim: '#c9a24a', motif: null, scarf: false, seed: 11 }, { child: true, skin: '#c48a62', jaw: 1.2, seed: 43 });
export const bhai = (f, o) => { const p = bhai0(f, o), c = K.mesh(new T.SphereGeometry(1.12, 48, 28, 0, 7, 0, 0.98), K.flat('#0b0706', { roughness: 0.5 }), [0, 0.4, -0.13]); c.scale.set(0.97, 1.09, 0.98); c.rotation.x = -0.1; p.userData.head.add(c);
  /* short fringe over the hairline */
  const h = new T.Group(), r = K.rng(19), m = K.flat('#0b0706', { roughness: 0.5 }); for (let i = 0; i < 420; i++) { const a = -0.25 + r() * 3.64, q = 0.75 + r() * 0.62, e = (d, o) => new T.Vector3(1.05 * o * Math.sin(q + d) * Math.cos(a + 0.12 * d), 0.4 + 1.17 * o * Math.cos(q + d), -0.13 + 1.02 * o * Math.sin(q + d) * Math.sin(a)); h.add(K.mesh(new T.TubeGeometry(new T.CatmullRomCurve3([e(0, 1), e(0.1, 1.05), e(0.16 + r() * 0.12, 1.0)]), 5, 0.03, 5), m)); } p.userData.head.add(K.merge(h)); return p; };
export const GIRL = { dress: '#b8780f', veil: '#d0901c', trim: '#a3201c', motif: 'rgba(150,30,20,.55)', seed: 5 };
const gf = { bindi: true, skin: '#cf9670', jaw: 0.86, lipc: '#96404a', seed: 27 };
export const main = mk({ name: 'main', ...GIRL }, gf);           // the narrator
export const doosri = mk({ name: 'doosri', ...GIRL }, { ...gf }); // the one in her place: the very same face
export const bhookhi = mk({ name: 'main', ...GIRL, dress: '#6d5426', veil: '#7d6430', wild: 0.3, strands: 44 }, { ...gf, witch: true, skin: '#8d9088', mouth: 0.2, smile: 0.2 }); // what she really is
export const RED = '#c3161c', SKIN = '#cf9670';
const steel = () => K.flat('#c9c3b6', { metalness: 0.35, roughness: 0.32 });
/* one steel plate: rice, dal, sabzi, two rotis; food:false = licked clean */
export function thali({ food = true } = {}) {
  const G = new T.Group(), m = steel(); m.side = T.DoubleSide;
  const L = (p, mt) => K.mesh(new T.LatheGeometry(p.map((q) => new T.Vector2(...q)), 72), mt);
  const plate = new T.Group(); plate.add(L([[0.01, 0.04], [0.98, 0.04], [1.08, 0.08], [1.16, 0.24], [1.24, 0.25], [1.25, 0.21], [1.17, 0.18], [1.1, 0.02], [0.01, 0]], m));
  for (const [r, w] of [[0.9, 0.012], [0.4, 0.01]]) { const t = K.mesh(new T.TorusGeometry(r, w, 6, 72), m, [0, 0.045, 0]); t.rotation.x = PI / 2; plate.add(t); }
  const kt = [[-0.58, -0.42], [0.02, -0.68]]; for (const [x, z] of kt) { const k = L([[0.01, 0.02], [0.22, 0.02], [0.3, 0.1], [0.34, 0.32], [0.37, 0.32], [0.33, 0.08], [0.24, 0], [0.01, 0]], m); k.position.set(x, 0.05, z); plate.add(k); }
  G.add(plate);
  const F = new T.Group(); F.name = 'food'; F.visible = food; G.add(F); const r = K.rng(7), r0 = (a) => (r() - 0.5) * a;
  [['#d8961f', 0], ['#7a2413', 1]].forEach(([c, i]) => { const d = K.mesh(new T.CylinderGeometry(0.325, 0.3, 0.04, 40), K.flat(c, { roughness: 0.2 }), [kt[i][0], 0.3, kt[i][1]]); F.add(d); for (let k = 0; k < 7; k++) F.add(K.mesh(new T.SphereGeometry(0.03 + 0.02 * r(), 8, 6), K.flat(i ? '#b8481c' : '#f0bf4e'), [kt[i][0] + r0(0.4), 0.325, kt[i][1] + r0(0.4)])); });
  const rice = new T.Group(), rm = K.flat('#f1e8d2', { roughness: 0.75 }), base = K.mesh(new T.SphereGeometry(0.4, 30, 18), rm, [0.5, 0.05, 0.02]); base.scale.set(1.05, 0.72, 0.95); rice.add(base);
  const gg = new T.SphereGeometry(0.034, 7, 5); for (let i = 0; i < 420; i++) { const a = r() * 6.283, q = Math.acos(r()), n = K.mesh(gg.clone().scale(1, 1, 2.3), rm, [0.5 + 0.42 * Math.sin(q) * Math.cos(a), 0.05 + 0.29 * Math.cos(q), 0.02 + 0.38 * Math.sin(q) * Math.sin(a)]); n.rotation.set(r() * 3, r() * 3, r() * 3); rice.add(n); } F.add(K.merge(rice));
  for (let i = 0; i < 2; i++) { const g = new T.CylinderGeometry(0.47, 0.47, 0.035, 60, 1), [c, x] = K.cv(256, 256); x.fillStyle = '#c08a4a'; x.fillRect(0, 0, 256, 256); for (let k = 0; k < 60; k++) { x.fillStyle = `rgba(${r() < 0.6 ? '110,60,20' : '225,180,115'},${0.1 + r() * 0.35})`; x.beginPath(); x.ellipse(r() * 256, r() * 256, 4 + r() * 14, 3 + r() * 9, r() * 3, 0, 7); x.fill(); } const ro = K.mesh(g, new T.MeshStandardMaterial({ map: K.tex(c), roughness: 0.85 }), [-0.3 + i * 0.1, 0.09 + i * 0.045, 0.42 - i * 0.05]); ro.rotation.set(0.03 * i, r() * 3, 0.05 * i); F.add(ro); }
  return G;
}
/* light: warm = the family's lamp, cold = the truth */
export function lit(S, m = 'warm', k = 1) {
  const P = { warm: ['#ffbd85', 2.1, '#3f78ff', 3.4, 0.5], cold: ['#9dbbf0', 1.35, '#2f6bff', 3.6, 0.5], back: ['#ffa060', 1.6, '#3f78ff', 3.8, 0.36], dawn: ['#c9d6e8', 2.2, '#ffb48a', 1.2, 1.0] }[m];
  const l = new T.DirectionalLight(P[0], P[1] * k); l.position.set(5, 4.2, 8); l.castShadow = true; l.shadow.mapSize.set(2048, 2048); Object.assign(l.shadow.camera, { left: -9, right: 9, top: 8, bottom: -10, far: 50 }); l.shadow.bias = -0.0008; l.shadow.normalBias = 0.03; l.shadow.intensity = 0.82; S.add(l);
  S.add(new T.HemisphereLight('#6d86c0', '#3a1a10', P[4])); const r = new T.DirectionalLight(P[2], P[3]); r.position.set(-6, 3, -3); S.add(r);
}
/* kitchen seen from the floor seats; mat = the long eating mat */
export function rasoi(S, { tint = '#184a94', lamp = 55, lx = 3.3, ly = 1.6, lz = -5.2, mat = true, ...o } = {}) {
  const r = K.room({ z: -6, tint, ...o }); r.scale.setScalar(1.15); r.position.set(0, FL, 0); S.add(r); if (lamp) { const l = K.lantern(lamp); l.position.set(lx, ly, lz); S.add(l); }
  if (mat) { const q = K.mesh(new T.BoxGeometry(5.4, 0.08, 22), K.cloth('#5c2030', { rep: [2, 8], motif: 'rgba(230,170,80,.45)', seam: false }), [0, FL + 0.05, -2]); q.castShadow = false; S.add(q); }
}
/* seated on the floor: knees under the cloth */
export function sit(p, col, x, z, ry = 0, s = 1) {
  const c = K.cloth(col, { rep: [3, 2], seam: false }), k = new T.Group(); for (const q of [-1, 1]) { const b = K.mesh(new T.SphereGeometry(1, 34, 24), c, [1.35 * q, -4.55, 0.75]); b.scale.set(1.35, 0.62, 1.05); b.rotation.y = 0.5 * q; k.add(b); } const m = K.mesh(new T.SphereGeometry(1, 34, 24), c, [0, -4.6, 0.95]); m.scale.set(1.6, 0.5, 0.9); k.add(m); p.add(k);
  return put(p, x, FL * (1 - s), z, ry, s);
}
/* right arm reaching to the plate, as a child of the seated person */
export function khaate(p, col, skin, o = {}) { const a = K.arm([1.35, -2.1, 0.2], [2.0, -3.5, 0.9], [0.75, -4.05, 2.3], [PI / 2 + 0.35, 0, 0.35], K.cloth(col, { seam: false, rep: [2, 3] }), { skin, curl: 0.55, spread: 0.06, side: -1, ...o.hand }, o.bang ?? 0, null, o.bcol); a.name = 'haath'; p.add(a); return p; }

/* ---------- fear ---------- */
/* light from below: turns any face into a mask */
export const neeche = (S, c = '#ffb878', i = 12, x = 0, z = 3) => { const l = new T.PointLight(c, i, 9); l.position.set(x, -3.1, z); S.add(l); return l; };
/* lightning: bijli(S) in build, chamak(S, t, [1.2, ...]) in anim */
export const bijli = (S, x = 3, z = -12) => { const l = new T.DirectionalLight('#a9c8ff', 0); l.name = 'bijli'; l.position.set(x, 6, z); S.add(l); const h = new T.HemisphereLight('#a9c8ff', '#20304a', 0); h.name = 'bijli2'; S.add(h); };
export const chamak = (S, t, at) => { let k = 0; for (const a of at) { const d = t - a; if (d >= 0 && d < 0.55) k = Math.max(k, d < 0.06 ? 1 : d < 0.12 ? 0.15 : d < 0.2 ? 0.85 : 0.6 * (1 - (d - 0.2) / 0.35)); } S.getObjectByName('bijli').intensity = 4.2 * k; S.getObjectByName('bijli2').intensity = 1.3 * k; return k; };
/* night and rain outside an open door */
export const raat = (S, z = -15) => { const r = K.rain(420); r.position.z = z - 6; S.add(r); const l = new T.PointLight('#4f86ff', 60, 20); l.position.set(1, 2, z + 1); S.add(l); };
const dhundla = (g, k) => { g.traverse((o) => { const m = o.material; if (m && !m.emissiveMap && m.color) m.color.multiplyScalar(k); }); return g; };
/* the fifth in the dark: only the burning eyes and an outline (k = how much of her can be seen) */
export const chhaya = (k = 0.12, f = {}, o = {}) => { const g = dhundla(bhookhi(f, o), k); g.name = 'chhaya'; return g; };
export const panja = (a, e, w, rot, o = {}) => K.arm(a, e, w, rot, K.cloth('#4d3b1c', { seam: false, rep: [2, 3] }), { skin: '#7c8782', old: true, claw: 1, curl: 0.5, side: 1, ...o }, 3, null, '#5a0f12');
/* hanging head down from the ceiling, hair and long arms falling */
export const ulti = (k = 0.7) => {
  const G = new T.Group(), p = bhookhi({ mouth: 0.6, smile: 0.9, open: 1.1 }, { veiled: false, strands: 0, name: 'ulti' }); p.rotation.z = PI; G.add(p); const r = K.rng(33), h = new T.Group(), m = K.flat('#07070a', { roughness: 0.45 });
  for (let i = 0; i < 190; i++) { const a = r() * 6.283, x = 0.98 * Math.cos(a), z = 0.9 * Math.sin(a) - 0.15; if (z > 0.35 && Math.abs(x) < 0.62) continue; const L = 3.2 + r() * 2.6; h.add(K.mesh(new T.TubeGeometry(new T.CatmullRomCurve3([new T.Vector3(x * 1.02, 0.1 + r() * 0.3, z), new T.Vector3(x * 1.08, -0.7, z), new T.Vector3(x * 0.95 + (r() - 0.5) * 0.3, -1.7 - r() * 0.4, z * 0.9), new T.Vector3(x * 0.85 + (r() - 0.5) * 0.7, -L, z * 0.8 + (r() - 0.5) * 0.4)]), 22, 0.03 + r() * 0.025, 5), m)); }
  const hh = K.merge(h); hh.name = 'baal'; G.add(hh);
  G.add(panja([1.7, 2.6, 0.2], [2.5, 0.4, 0.9], [2.0, -2.2, 1.5], [0.1, PI, PI + 0.12], { side: 1 }), panja([-1.7, 2.6, 0.2], [-2.6, 0.5, 0.9], [-2.1, -1.8, 1.5], [0.1, PI, PI - 0.12], { side: -1 }));
  dhundla(G, k); G.name = 'latki'; return G;
};

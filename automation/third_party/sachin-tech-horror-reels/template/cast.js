import * as K from './engine/horror.js';
import * as Q from './people.js';
const P = (cap, mk, m = 'warm', o = {}) => ({ name: cap, cam: [0, 0.1, 10.6], at: [0, -0.55, 0], fov: 34, cap, capY: 1690, build(S) { Q.lit(S, m); Q.rasoi(S, { doorX: -1, mat: false }); S.add(mk()); }, ...o });
const small = (p) => { p.scale.setScalar(0.8); p.position.y = -0.4; return p; };
export const shots = [
  P('*Main  (jo kahani suna rahi hai)', () => Q.main({ brow: -0.7, open: 1.05, mouth: 0.15 })),
  P('Maa', () => Q.maa({ brow: -0.3 })), P('Baba', () => Q.baba()), P('Bhai', () => small(Q.bhai({ open: 1.05 }))),
  P('*Koi  (meri jagah baithi)', () => Q.doosri({ smile: 1, brow: 0.35, open: 1.15 }), 'back'),
  P('*Paanchvi', () => Q.bhookhi(), 'cold'),
  { name: 'thali', cap: 'Paanchvi *thaali', capY: 1690, cam: [0, 3.4, 4.6], at: [0, -0.1, 0], fov: 34, build(S) { Q.lit(S, 'warm', 1.2); S.add(K.mesh(new K.T.BoxGeometry(30, 0.1, 30), K.cloth('#5c2030', { rep: [9, 9], motif: 'rgba(230,170,80,.45)', seam: false }), [0, -0.06, 0]), Q.thali()); } },
  { name: 'parivar', cap: 'Khaane ki *jagah', capY: 1690, cam: [0, 1.6, 17], at: [0, -2.2, -3], fov: 44, fog: [20, 46], build(S) { Q.lit(S); Q.rasoi(S, { ajar: 0.5, z: -9, lamp: 70, lx: 3.6, ly: 2, lz: -8.5 });
    S.add(Q.sit(Q.baba({ gaze: [0.3, -0.6] }), '#b9a887', -2.7, 0, 0.7), Q.sit(Q.maa({ gaze: [-0.3, -0.6] }), '#1d5548', 2.7, 0, -0.7), Q.sit(Q.bhai({ gaze: [0.3, -0.6] }), '#2c4f7c', -2.6, -4.6, 0.6, 0.75), Q.sit(Q.main({ gaze: [0, 0] }), '#b8780f', 2.6, -4.6, -0.6, 0.95));
    for (const [x, z] of [[-1.15, 1.6], [1.15, 1.6], [-1.0, -2.8], [1.0, -2.8], [0, -7]]) S.add(Q.put(Q.thali(), x, Q.FL + 0.1, z)); } },
];

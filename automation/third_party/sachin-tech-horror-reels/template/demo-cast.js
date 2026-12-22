// Demo cast: every kind of person, ghost, foot and place the kit has. Copy a line and change its options.
import * as K from './engine/horror.js';
const T = K.T;
const light = (S, c = '#ffc08a', i = 2.5) => {
  const l = new T.DirectionalLight(c, i); l.position.set(5, 12, 9); l.target.position.set(0, 9, 0); l.castShadow = true; l.shadow.mapSize.set(2048, 2048);
  Object.assign(l.shadow.camera, { left: -12, right: 12, top: 12, bottom: -14, far: 60 }); l.shadow.bias = -0.0008; l.shadow.normalBias = 0.03; S.add(l, l.target);
  S.add(new T.HemisphereLight('#6d86c0', '#3a1a10', 0.9)); const r = new T.DirectionalLight('#5f8dff', 2); r.position.set(-6, 3, -3); S.add(r);
};
const P = (cap, mk, c) => ({ name: cap, cam: [0, 9.1, 11], at: [0, 8.5, 0], fov: 34, bg: '#141019', cap, capY: 1690, build(S) { light(S, c); S.add(mk()); } });
const set = (n, o = {}) => ({ name: n, cam: [0, 5.5, 17], at: [0, 5.5, -6], fov: 42, cap: n, capY: 1700, fog: [22, 60], build(S) { light(S, '#8fb0e0', 1.1); K.SETS[n](S, o); } });
const COLD = '#9dbbe6', st = K.stand;
export const shots = [
  P('Kisan', () => st(K.person({ head: 'pagdi', hatC: '#c4551f', dress: '#b9a887', veil: '#a89670', trim: '#8d7a55', motif: null, scarf: false, f: { skin: '#a8673f', age: 0.4, stache: 1.3, brow: -0.3, seed: 41 } }))),
  P('Buzurg', () => st(K.person({ head: 'topi', hatC: '#e8e2d2', dress: '#3b5a4a', veil: '#47695a', motif: null, hair: '#bdb6aa', f: { skin: '#bd8660', age: 0.9, stache: 0.6, beard: 1, brow: 0.1, seed: 42 } }))),
  P('Ladka', () => st(K.person({ head: 'short', dress: '#2c4f7c', veil: '#355f92', trim: '#c9a24a', motif: null, scarf: false, f: { skin: '#c48a62', brow: -0.7, open: 1.15, mouth: 0.25, stache: 0.15, seed: 43 } }))),
  { ...P('Bachchi', () => st(K.person({ dress: '#c77a1c', veil: '#d9932b', trim: '#8a1846', f: { child: true, skin: '#d19a74', jaw: 1.3, brow: -0.5, open: 1.15, gaze: [0.4, 0], seed: 44 } }), 0, 0, 0, 0.62)), cam: [0, 5.7, 8], at: [0, 5.2, 0] },
  P('Baby', () => { const b = K.baby(); b.position.y = 10.4; b.scale.setScalar(1.35); return b; }),
  P('Chudail', () => st(K.GHOSTS.chudail()), COLD), P('Jinn', () => st(K.GHOSTS.jinn()), '#ff9a60'), P('Pishach', () => st(K.GHOSTS.pishach()), COLD),
  P('Be-chehra', () => st(K.GHOSTS.bechehra()), COLD), P('Saaya', () => st(K.GHOSTS.saaya()), COLD),
  { name: 'seedhe paon', cap: 'Seedhe paon', capY: 1690, cam: [1.6, 3.2, 8], at: [0, 1.6, 0], fov: 32, build(S) { light(S); S.add(K.room({ noDoor: true }), K.legs({})); } },
  { name: 'ultay paon', cap: '*Ultay paon', capY: 1690, cam: [1.6, 3.2, 8], at: [0, 1.6, 0], fov: 32, build(S) { light(S, COLD); S.add(K.room({ noDoor: true }), K.legs({ reversed: true, dress: '#1f5a48' })); } },
  set('haveli'), set('gali'), set('kuan'), set('jungle'), set('shamshan'), set('pul'),
];

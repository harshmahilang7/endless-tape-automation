# Kit: characters, places, shots, sounds

`import * as K from './engine/horror.js'`; `K.T` is Three.js. The project files:
- `people.js` this story's characters, props and places, used by the other two (and copied to later parts)
- `cast.js` one entry per character for the cast picture; `demo-cast.js` shows everything the kit can make: draw it with `node engine/capture.mjs stills demo-cast.js review/demo`
- `shots.js` the reel. `more-shots-example.js` has further pieces to copy (plait, hands on a shoulder, a door opening).

## Size and position
A person's origin is the **centre of the head**. Head is about 2.8 high, shoulders at y -1.9, floor at y -9. Faces look to +z.
- Close-ups: put the person at the origin and use a room helper like the example's `rasoi(S)` (people seated: floor at y -5; standing: y -9).
- `K.SETS.*` have the floor at y 0: use `K.stand(person, x, z, turn, size)`; the head is then at y = 9 x size.

## Person: `K.person({...})`
| option | |
|---|---|
| `name` | needed to animate it as `person.<name>` in `anim` |
| `talk: true` | real lip sync: the lips take the shape of every spoken sound (open aa, wide ee, round oo, closed p/b/m) from the voice timing. Set it only on the one who is seen speaking |
| `dress, veil, trim, hair, motif` | colours; `motif: null` = no flowers |
| `head` | none = dupatta (woman) · `'pagdi'` `'topi'` (with `hatC`) `'short'` `'bald'` `'long'` |
| `scarf: false` | kurta with buttons instead of a shawl |
| `back: true, veiled: false` | seen from behind, for plait shots |
| `wild` 0-1, `strands` | loose hair |
| `tilt: [x,y,z]` | head pose |
| `seed` | fixed look; keep it the same for a character |

`f: {...}` is the face: `skin, age` 0-1, `brow` -1 worried .. 1 angry, `open` eyes 0 closed .. 1.4 terror, `mouth` 0-1, `smile` -1..1, `gaze` [x,y] -1..1, `jaw` .8 thin .. 1.4 broad, `tears, bindi, pin, stache` 0-1.5, `beard` 0-1, `child: true` (with size about .62), `lipc, iris, freckle`.
Women look right with `jaw` .8-.9; older women 1.0-1.15.

## Ghosts: `K.GHOSTS.chudail() jinn() pishach() bechehra() saaya()`
Take the same options, e.g. `K.GHOSTS.jinn({ name: 'ghost', f: { mouth: 1 } })`. Any person becomes possessed with `f: { witch: true }`.

## Body parts and props
- `K.hand({ side: 1 right | -1 left, curl, curls:[4], spread, missing: 0 index .. 3 little, claw, old, skin, thumb })`: fingers +y, palm +z.
- `K.arm(shoulder, elbow, wrist, handRotation, clothMaterial, handOptions, bangles, null, bangleColour)`: the sleeve always ends in line with the wrist, so place `wrist` where the palm should be, and the elbow anywhere below or behind it
- `K.legs({ reversed: true, dress, trim, skin, payal, pants, claw })`: ultay paon with `reversed`. Floor y 0. Good camera: cam [1.6,3.2,8] at [0,1.6,0].
- `K.braid(knots, length)` · `K.baby({ wrap })` · `K.lantern(light)` · `K.mashaal()` · `K.flame()` · `K.rain()` · `K.mist()` · `K.charpai()` · `K.door({ ajar })` (its right leaf is named `leaf`)
- `K.cloth(colour, { motif, seam })`, `K.flat(colour)`, `K.gold()`, `K.woodMat()`, `K.wallMat()` for own props; `K.merge(group)` when a prop has many small meshes.

## Places: `K.SETS.<name>(S, options)`
`kamra` `haveli` `gali` `kuan` `jungle` `shamshan` `pul`. Outdoor sets take `{ moon: [x,y], top, low }`. Outdoor shots need `fog: [22, 60]` and usually one warm light near the person so the face is readable.

## A shot
```js
{ name: 'hook', line: 0,                     // script line it starts on; [line, 0.5] = half-way through it; 'end' = after the last line
  cam: [0,-.2,8.6], at: [0,-.55,0], fov: 32, // camera
  push: .09,                                 // slow push-in (default); negative pulls back; or cam2 / at2 for an own move, ease: true
  shake: [[0,.06,.5]], flash: true, fadeIn: .15, roll: 0, hand: 1, exp: 1.1,
  capY: 1420, endY: 1640, tag: '12 SAAL PEHLE',
  sfx: [[.1,'sting'], [0,'wind',.8,'shot']], // [seconds into the shot, type, loudness, length or 'shot']
  build(S, C) { ... S.add(...) },
  anim({ t, u, D, S, C, person, env, K }) { ... } } // each frame: t seconds, u 0-1; person.<name>; env = loudness of the voice
```
Also: `talkFrom: 'नूर'` = the talker's lips stay still until this word (use it when a line starts with the narrator); `dip: [[.8,.3]]` = the light flickers and dies at .8 s for .3 s (move or reveal the ghost inside it); `dread: 0-1.3` dark grade (default .85); `blink: false` for a frozen stare. `person.<name>.userData.mouth = [open 0-1, round -.5..1, brow 0-1]` inside `anim` drives a mouth by hand (screams, ghost jaws; ghosts open wide at 1).

Breathing, blinking, eye darts, hair sway, flame flicker, rain and mist move by themselves. `anim` must depend only on `t`/`u`, never on earlier frames or `Math.random()`: shots are rendered out of order.
Shots must be in line order. The mouth in a face close-up is at about 60 % of the height: keep `capY` 1380-1500 there, 1690+ in extreme close-ups, 330-420 when the lower half matters.

## Shot grammar of the style
Close-up of a face on every emotional line; insert of the clue object on the line that names it; wide only to set a place or show two characters; the ghost first as a hand, a shape or eyes, its face late; the clue turning = insert, then extreme close-up. Warm light = home and fake safety, cold blue = the truth. Never the same framing twice in a row.

## Sounds
`knock heart boom sting shock riser suck creak whisper breath scream growl crack plate scrape eat howl thunder box rain fire wind payal drip bell whoosh snap`
- `shock` = string stabs, `suck` = reversed swell into a scare, `crack` = neck bones, `plate`/`scrape` = steel and nails, `box` = broken music toy (false safety), `howl` = far dog.
- Few, soft effects do not frighten. Aim for 2-4 sounds per shot and rain, wind or heart under almost every shot. The score goes silent by itself just before `sting shock scream`.
- Phones cannot play deep bass: a scare needs energy at 250 Hz - 4 kHz. In the samples the gaps between words are never empty.
- In `script.json`: `"tension": [[second, 0-1], ...]` shapes the score; `"ghostvoice": [[from, to, at, gain, "whisper"|"low"|"echo"], ...]` reuses pieces of the user's own recording as ghost whispers; `"endDelay": .75` keeps the end card away during a black pause.
- After mixing, the voice should stay about 8 dB or more above the rest on each line. Try one effect alone: `python engine/mix.py --solo growl`.
`music`: `dread` (made by the engine), `none`, or the path of a track the user has the rights to.

## Fear on screen
Show the ghost early and often as an outline with burning eyes behind the family, a grey hand on an object, one 0.2 s flash of the ghost face with `shock`, one hanging upside down. Open doors with rain and blue night behind (`K.room({ tint: '#184a94', ajar: .8 })`), light from below on faces, lightning, a black pause before the last scare. Ready helpers in the example's `people.js`; keep them when you rewrite it: `neeche` light from below, `bijli` + `chamak` lightning, `raat` rain and night outside, `chhaya` the ghost as an outline, `panja` clawed arm, `ulti` ghost hanging head down (these build on `bhookhi`, the example's ghost: replace it with yours).
Check every scare on a `strip` frame at its exact second: a ghost behind a head or outside the frame frightens nobody. One of `person.g` / `person.main` visible at a time makes a face change; hide the swap in a `dip`.

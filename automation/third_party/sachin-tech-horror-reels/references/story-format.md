# Story and script format

## What the four sample videos do (measured)
- 80-90 s per part, one continuous story over 4 parts, about 110-130 spoken words per part (roughly 1.45 words per second including pauses).
- 12 to 33 cuts per part. Most of the screen time is big faces; inserts of feet, hands and objects carry the clues.
- First-person narrator, mixed with short direct speech from the others.
- Sentences of 2-7 words. One thought per sentence. Pauses do the work.
- On screen: Roman Hinglish captions, 2-6 words at a time, one key word in yellow, each speaker with an own soft colour.

## The shape of a series
1. **One strange rule** the world obeys, said in the first two lines.
2. **The danger is family.** The monster is loved, or the loved one is the monster. Horror plus emotion is what makes people wait for the next part.
3. **One clue the viewer can count or see** (feet, fingers, knots, a shadow, a bangle). Plant it early as an innocent detail; turn it later.
4. Each part answers one question and opens a worse one.
5. The last part closes with the first part's line or image, with a new meaning.

## One part, beat by beat (60-90 s)
| Time | Beat |
|---|---|
| 0-4 s | Hook: an impossible fact, said calmly. No greeting, no "ek baar ki baat hai". |
| 4-20 s | The rule, and the clue planted as a small detail |
| 20-40 s | Tonight something is different |
| 40-60 s | Fake safety: the narrator trusts the wrong one |
| 60-80 s | The clue turns (count, look, touch) |
| last 5 s | A line that changes who is dangerous. Cut. `PART 2` card |

30 s version: hook, rule + clue, turn, cliffhanger. 5-6 lines.

## Suggesting stories
Give 5 ideas, each: title, hook line, the rule, the clue that will turn, number of parts, one line on who the monster really is. Write each idea in 3-4 short lines in the user's language, so that it can be chosen in half a minute. Make them differ in place (ghar, kuan, jungle, haveli, gali, pul, shamshan) and in ghost type; new ideas every time, never the bundled example or the title used below. Recommend one and say why in a line.

## `script.json`
```json
{ "title": "Saatvi Gaanth", "part": 1, "parts": 4, "lead": 0.3, "outro": 2.6, "music": "dread",
  "endCard": "*PART *2\nkal raat",
  "colors": { "narrator": "#ffffff", "maa": "#eaf3b8", "ghost": "#ffb3a0" },
  "lines": [ { "who": "narrator", "text": "दादी को मरे हुए... सात दिन हो गए।", "cap": "Dadi ko mare hue / *saat *din ho gaye." } ] }
```
- `text`: what is spoken, in Devanagari, numbers as words. The voice timing is matched to this, so it must equal the recording.
- `cap`: the same words in Roman. `|` = next caption, `/` = line break, `*word` = yellow. At most 5 words per caption line, 2 lines.
- `who`: colour of the caption. One line = one speaker where possible.
- `tension`, `ghostvoice`, `endDelay` (optional, see Sounds in `kit-api.md`): times are in seconds of the finished reel, so write them only after the voice has arrived, and never leave the example's values in.
- The last part's `endCard`: `"*SAMAAPT"` or a question for the comments.

## Checklist before showing a script
- [ ] First line is impossible or wrong, and under 8 words
- [ ] Rule and clue both appear before the half-way point
- [ ] No sentence over 10 words; at least 4 places with `...`
- [ ] A listener who missed the captions still understands who is speaking
- [ ] Counts and details agree in every line (fingers, days, knots)
- [ ] The last line changes who is dangerous; it does not merely stop
- [ ] Nothing copied from the samples or the bundled example
- [ ] `timeline.py` total is within 10 % of the wanted duration

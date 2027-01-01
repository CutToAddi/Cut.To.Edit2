# Making new characters

## A new character

1. Search `assets.json` first. There are 208.
2. Add a drawing to `art_source/my_characters.js`. A working example (`syringe`) is there to copy.
3. `node art_source/draw.js` draws everything in that file and adds it to the library.
4. `python3 art_source/preview.py NAME` makes `preview.png`: the character on white and on all 8 slate colours. **Look at it.**
5. Use the name in a slate. Add it to `assets.json` so it can be found later.

`node art_source/draw.js --all` redraws the whole library, for example after changing a shared colour. Keep your own copy of `my_characters.js`: an update of Cut To Edit replaces the folder.

### Drawing rules

- Flat shapes, thick round corners, no gradients, no thin lines. It must read at 200 px.
- Colours from `C` in `lib.js`, plus skin and wood browns already in `lib.js`.
- Objects get a small face: `face(x, y, size, 'happy')`. Body parts being examined, and dangerous objects, do not need one.
- Stand it on y = 0 with x = 0 in the middle. Up is negative. Start with a soft shadow: `sh(0, 8, width)`.
- One small loop: blink, wave, wobble or steam. `TT` runs from 0 to 2 and must loop, so use only `sin(TT*PI)`, `sin(TT*PI*2)` and so on.
- Pale objects need a dark outline or a coloured part so they show on white.
- Skin tones match the existing baby, mother and doctors.
- Original drawings only. No famous characters, other channels' art, or real product packs and logos.

### Useful commands inside a drawing

| Command | Draws |
|---|---|
| `rr(x, y, w, h, corner, fill)` | rounded box (for an outlined one, use `P`) |
| `P('M…Z', fill, outline, thickness)` | any SVG path |
| `ln([[x,y],[x,y]], colour, thickness)` | round-ended line |
| `sh(x, y, width)` | ground shadow |
| `face(x, y, size, mood)` | eyes, mouth and cheeks |
| `at(x, y, size, turn, ()=>{…})` | move, resize or turn a group |

## Characters likely to be needed next

None of these exist yet. Draw them when a script calls for them.

| Topic | Characters |
|---|---|
| Vaccination | vial, plaster on arm, vaccine card, cold box, baby after a jab |
| Starting solids | bowl and spoon, high chair, mashed banana, dal and rice, khichdi, ragi, egg, sippy cup, baby eating |
| Allergies and choking | peanut, milk glass, rash, baby coughing on food, small objects |
| Breastfeeding | latch close-up, cradle hold, football hold, side-lying, nipple shield, breast pads, burping |
| Sleep | cot, empty safe cot, sleep sack, white-noise machine, parent and cot in one room |
| Growth | height chart, head tape, growth curve, sitting baby, crawling baby, first steps |
| Teeth | first tooth, teether, baby toothbrush |
| Stomach | loose motions, constipation, ORS packet, vomiting baby, dehydration signs |
| Skin | nappy rash, cradle cap, baby cream, heat rash, mosquito and net |
| Newborn care | phototherapy light, heel-prick test, hearing test, oxygen tube, feeding tube, CPAP |
| Home safety | plug cover, stair gate, hot cup, medicine out of reach, car seat, baby carrier |
| Mother's health | tired mother, sad mother, mother resting, water bottle, healthy plate, support group |
| Pregnancy | pregnant mother, scan, due-date calendar, hospital bag |
| People | father holding baby, grandmother, nurse, male paediatrician, mother without a sari, twins |
| Simple helpers | arrow, up and down arrows, percentage ring, phone call, map pin, speech bubble with question |

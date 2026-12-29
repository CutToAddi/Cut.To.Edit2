# Gaming Memes

Game on top, your faces below, white text boxes, meme sounds, WASTED, and a song that dies with you on every fail.
`gaming_memes.py` (in this folder) writes the whole Cut To Edit plan. It needs Python 3 and ffmpeg, nothing else.

## Steps for the AI
1. Ask for the game recording, the face video, and the funny moments the user remembers. Ask for the exact words of any joke line: speech recognition mishears Hindi and Hinglish.
2. Find the sync: how many seconds the face video started before the game video (compare the sound of both). Negative if the game started first.
3. Pick ONE stretch of play with a goal, a few fails and a win, 25-50 s. No compilation.
4. Join the two videos:
   `python3 gaming_memes.py stack GAME.mp4 FACE.mov --offset 12.4 --from 100 --to 140 -o stacked.mp4`
   `--from`/`--to` count on the video that started last. `--game-crop w:h:x:y` and `--face-crop w:h:x:y` are in each video's own pixels: both faces and hands visible, no black bars. Sound comes from the face video; use `--audio game` if the console recorded the voices more clearly.
5. If the stretch needs cuts, cut stacked.mp4 now, before writing any times.
6. Suggest 2-3 songs from `music/songs.json`, or take the user's own file (put its full path in `file`). One song only.
7. Write `moments.json` (below), then: `python3 gaming_memes.py plan moments.json --length 40 -o plan.json`
8. `start_project` with stacked.mp4 and `remove_pauses=false`, pass plan.json as the plan, show the storyboard, fix, render after the user's OK. The plan already holds the song (`music_file`): do not add other music.

## moments.json
Full sample: `example_moments.json`. All times are seconds in stacked.mp4.

```json
{"song": [{"file": "malhari", "at": 0, "until": 12.5, "hit": 51.3},
          {"file": "malhari", "at": 15, "until": 40, "hit": 63.3, "hit_at": 34}],
 "moments": [{"t": 0, "type": "text", "text": "POV: she has *ONE* job", "for": 2},
             {"t": 12.5, "type": "fail", "sound": "fart", "text": "*NOOO*", "big": true}]}
```

**Song pieces.** The song plays from `at` to `until` and is silent in between, so end each piece on a fail. Choose the part with `from` (second of the song to start at), or with `hit`: that second of the song lands on `until`, or on `hit_at` if given. `louder`: decibels up or down.

| type | what happens | options |
|---|---|---|
| `text` | white box between game and faces | `text`, `*word*` = coloured, `\n` = new line, `color` red/blue/green, `big`, `for`, `y`, `sound` |
| `fail` | meme sound + shake, with or without text | `sound`, and all text options |
| `wasted` | black and white + WASTED + its sound | `for` |
| `zoom` | crash zoom + vine boom | `scale`, `for`, `sound` |
| `card` | full-screen "later" card with its voice | `name`: 75-years-later, a-few-moments-later, a-few-moments-later-full-screen, eight-hours-later, five-minutes-later, later-that-same-evening, two-hours-later |
| `dog` | laughing dog + laugh | `x`, `y`, `w`, `sound` |
| `cat` | dancing cat | `x`, `y`, `w`, `for` |
| `boxing-cat` | boxing cat over the game half | `for` |
| `swear` | swearing emoji + bleep | `x`, `y` on the lips, `w`, `for`. The voice itself must be muted in stacked.mp4 first |
| `sound` | only a sound | `sound`, `vol` |

## Sounds
Fails: `fail`, `fart`, `fart-reverb`, `faah-short`, `spongebob-fail`, `bone-crack`, `disappear-scream`, `yeet`, `slap`, `bonk`
Drama: `vine-boom`, `deep-boom`, `dun-dun`, `undertaker-bell`, `metal-gear-alert`, `violin-speech`, `suspense-heartbeat`, `explosion`, `electric-zap`
Wins and jokes: `ding`, `anime-wow`, `rizz`, `party-popper`, `quack`, `crickets`, `laughing-dog-1` to `3`, `gta-wasted`, `gta-wasted-short`
Helpers: `whoosh`, `rewind`, `bleep`
Extra memes nobody has used yet are in `sounds/extra`; use the file name without `meme-`.
In any other Cut To Edit style they work as sound types too, for example `{"t": 3, "type": "meme-vine-boom", "vol": 0.6}`.

## Rules that made these Reels work
- Hook in the first second, then show the goal. Someone who never played must understand it.
- Whole tries, 4-6 seconds. Memes come after the fail, never over a face.
- Captions sound like the player ("She has ONE job"), use the real words that were said, and appear exactly when they are said.
- First player's words blue, second player's and wins green, drama red.
- Text stays between x 130 and 950: phones cut the sides.
- A different fail sound each time. WASTED once.
- Voices clear, song well below. End on the reaction.

`memes/green-screen/` holds the original green-screen clips for CapCut, Premiere or any other editor.

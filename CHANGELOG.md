# Changelog

## Unreleased

- Say "diagnose Cut To Edit" (or run `cuttoedit diagnose`) for a short problem report: version, system, setup and the last errors. File names, folders,
  links and quoted words are removed, and nothing is sent. 97 MCP tools.
- A bug report form on GitHub.
- The tests now run on Windows, macOS and Linux before every release.
- Faster final videos, with the same picture: graphics that did not change since the last frame are reused, and colour grading uses several cores.

## 2.12.1 (2027-01-01): Safe updates on Windows

**On Windows with Claude Code, Codex, Antigravity or ChatGPT, update by hand this one time.** Older versions still have the old updater. Quit those
apps completely, also from the system tray, open PowerShell and run:

```
uv tool install --python 3.12 --force --refresh git+https://github.com/prashdev/Cut.To.Edit
```

After that, "update Cut To Edit" works by itself. The Claude Desktop extension updates as usual.

- Windows: "update Cut To Edit" no longer breaks the installation. It used to delete the program folder while Cut To Edit was running from it. Now it
  replaces only its own files, and checks first that it can. If it can't, nothing is changed and you get the steps to do it by hand.
- Windows: the install scripts stop with a clear message while Cut To Edit is open, before changing anything, and when the install fails.

## 2.12.0 (2027-01-01): Horizontal videos and long YouTube videos

Say **Make a horizontal video from these** or **Edit this for YouTube**. From one minute to an hour.

- Four horizontal templates, 1920x1080: Travel Film, Clean Talk, Beauty Steps and Long Story.
- `find_story` listens to long footage and gives it back as numbered lines. Lines that were said twice are marked.
- `cut_wide` cuts from a story: a hook, parts that each answer one question, and graphics on the exact word. Pauses and fillers go, small zooms hide
  the jumps, b-roll plays over the voice, and vertical clips are shown whole.
- `review_wide` shows the finished pictures and asks an editor's questions. Rendering waits for it.
- `render_wide` writes the video, a `.srt` subtitles file and YouTube chapters. Only pictures with a graphic are written twice, so long videos stay possible.
- Kids Pop, a fifth horizontal style for kids and parenting videos: 208 moving cartoon characters, nine kinds of full-screen slates that open on the
  spoken word, stickers for the talking shot, and its own music. Titles can be Hindi or Marathi. `kids_pop_guide` explains it to the AI.
- Pacing was measured on six horizontal YouTube videos. Nothing from them is included. 96 MCP tools.

## 2.11.1 (2026-12-31): Official website

Visit [Cut To Edit](https://cuttoedit.pages.dev) for styles, examples and installation instructions. The plugin and installer now point to the same website.

## 2.11.0 (2026-12-29): One brain, and it can travel

Give Cut To Edit the clips of a trip, a day out or a whole year and say **Make a Reel from these**. Add a song if you have one.

- One way of thinking for every video. The AI sees what kind of footage it is; you never choose a mode.
- `find_shots` looks at every clip and returns the best stretches with pictures. It spots clips that were already edited.
- `cut_journey` starts from a feeling, not a list of places. Every shot needs a job and a reason, or the plan is sent back.
- Long and short shots are mixed, very short ones come in groups, and your best picture lands on the biggest hit of the song. Other cuts are not
  forced onto the beat. `cut_to_music` stays for beat montages of products, outfits and events.
- Real sound can come through the song, colours from different phones are pulled gently together, and faces stay in the 9:16 frame.
- The same self-review as reaction videos, with its own questions. Rendering waits for it.
- Taught by measuring eight travel films cut by cut. 91 MCP tools.

## 2.10.1 (2026-12-29): Indian memes, and funnier edits for everyone

- 22 Indian memes are built in: nine pictures (Kehna kya chahte ho, Baburao, Control Uday and others) and 13 sounds (Moye moye, dhol, shehnai and others).
  They are chosen by feeling for Hindi and Hinglish videos, big over the game with the face below.
- Reaction editing now uses the built-in memes for everyone. Before, a new user got its choices without the pictures and sounds.
- `find_reactions` also lists falls and restarts, found with the Gaming Memes detector.
- Raw gameplay starts with the story-first reaction workflow. The Gaming Memes preview stays for quick drafts and reference reels.
- The separate meme pack download is gone. Nothing extra to install.

## 2.10.0 (2026-12-29): Gaming Memes and reaction editing

Give Cut To Edit your gameplay and camera recordings and ask for a Gaming Memes preview. Add reference reels if you have them.

- Sync both recordings by sound, select attempts and frame reactions automatically.
- Preview slow motion, WASTED, captions, noise reduction, music and meme sounds. Review the chosen moments and ending before export.
- Use the built-in Gaming Memes style with 14 songs and 61 sounds. The first automatic preview downloads a speech cleanup model.
- Includes 89 MCP tools across Claude, Codex and Antigravity. The three Gaming Memes tools are `gaming_memes_preview`, `gaming_memes` and `direct_gaming_edit`.

### Reaction editing

- Give raw gaming, couple or vlog footage and get a directed Reel. No editing knowledge or feedback needed.
- `find_reactions` finds the moments and lines up a second camera by sound.
- `cut_reaction` starts from a story and its tension, then works out camera changes, close-ups, dead-time cuts, a cold open, sounds and
  where the song stops and lands.
- A sense of humour: the AI must find a truth viewers recognise and compare three ideas before it cuts. It learns from 13 approved videos
  and 11 rejected ideas with the reasons.
- Feelings instead of effects: name what a person feels in a beat (fed up, betrayed, smug) and the zoom, meme, sound and music stop follow.
- It listens for funny lines: a wrong word among repeated ones, and the line just before a laugh. The slip goes on screen, big. The tool warns
  when a cut loses one. `language="hi"` understands Hindi and Hinglish with an optional 564 MB model, downloaded only when
  the user agrees. Lines come back in Roman letters.
- Texts move down when they would cover a face.
- Captions that sound machine-written, too long or too many are flagged.
- `review_reaction` makes the AI look at its own cut shot by shot and fix it before the user sees it. Rendering waits for this.
- Memes bring their own sound: the laughing dog laughs. The song steps back while it plays.
- Endings keep only the strongest stretch of the last look and leave soon after the win.
- Reaction videos stop dead instead of fading out, so they loop. The faint dot grid over the footage is off (`dot_grid: 0` works in any plan).
- New Reaction & Gaming style, taught by three finished Reels taken apart and 19 single decisions.

## 2.9.1 (2026-12-21): Google Antigravity support

[Connect Cut To Edit to Google Antigravity](https://cuttoedit.pages.dev/?app=antigravity#install), share your footage and a reference, then say **Make mine like this.**

- Use the same 83 MCP tools for local editing, review and export in Antigravity.
- Register an existing installation with `cuttoedit setup-antigravity`. Setup backs up the configuration and preserves other servers.
- Use the new Windows and macOS/Linux installers, or generate an optional [local plugin](https://github.com/prashdev/Cut.To.Edit/blob/v2.9.1/README.md#google-antigravity) with starter prompts.

## 2.9.0 (2026-12-19): Reference effects and targeted repairs

- Inspect flashes and grid reveals frame by frame. Compare the timing of individual effects with the reference.
- Build layered montages and track two-panel comparisons through swaps and resizes.
- Lock shots in a template, preview a repair to one slot and reuse reviewed transition recipes.
- Optionally check grid effects in previews and encoded output before publishing. Storyboard approval is still required.
- Five new MCP tools bring the catalog to 83. See [Reference effects](https://github.com/prashdev/Cut.To.Edit/blob/v2.9.0/REFERENCE_EFFECTS.md) for supported workflows and limits.


## 2.8.1 (2026-12-19): Reference-first editing

Share your footage and a reference, then say **“Make mine like this.”** Cut To Edit skips the style questionnaire and checks the reference for a collage, a sequence of shots or a talking video.

- Detect recurring panel layouts across frames and choose distinct moments when footage is limited.
- Use face position to frame landscape clips and review individual shots in the storyboard.
- Keep final export under your control with storyboard approval.

## 2.8.0 (2026-12-19): Multi-clip composition and visual verification

- Build vertical collages from raw footage with role-aware moment selection and tracked reframing.
- Review individual panels, correct failing portraits and inspect encoded output after storyboard approval.
- Add 13 MCP tools for footage review, composition, tracking, corrections and quality reporting. The catalog now contains 78 tools.

## 2.7.0 (2026-12-18): Automatic editing with storyboard approval

> Automatically edit Raw.mp4 using Reference.mp4 and show me the final storyboard.

- **Start with two local files.** Cut To Edit studies the reference, trims pauses in your talking clip, transcribes speech, builds captions and keyword graphics, and checks selected frames. Ask for no music or to keep pauses if you prefer.
- **Review before export.** See the numbered storyboard and any unresolved matches. Ask for changes by frame number. Each revision needs fresh approval. Say “Approve and export” to save the vertical MP4 beside your original.
- **Correct captions across all 22 styles.** Balance two or three rows, adjust size and position, and check spacing, clipping and contrast. Shared row positioning can change decorative effects.
- **Match graphics and transitions.** Transfer movement from a selected graphic to an existing layer. Automatic edits try the first suitable reference title and match supported transitions to available pause cuts. Check the final composition because verification samples individual frames.
- **11 new MCP tools bring the total to 65.** Use `auto_edit`, `review_auto_edit` and `approve_and_export` for the automatic workflow. For individual adjustments use `list_caption_styles`, `inspect_motion_targets`, `learn_graphic_motion`, `extract_transition_styles`, `learn_transition_style`, `apply_animation_style`, `check_animation_style` and `correct_animation_style`.

## 2.6.0 (2026-12-18): Multi-line caption correction and camera motion matching

- **Match two or three caption rows.** Learn recurring lines from reference clips, balance timed words across rows and adjust each row's size and vertical position. Preview checks measure spacing, clipping and local contrast. Automatic layout uses the `lit` caption style without a separate accent layer.
- **Learn camera movement.** Save a reusable pattern of pans, pushes and pullbacks from one or more clips. Reanalyze older references to capture the new motion measurements.
- **Match the footage you have.** Cut To Edit measures existing movement before proposing a camera path. Adjust the strength, check the result and refine it after footage changes. Unreliable tracking and excessive crops stop automatic changes.
- **Review before saving.** Try changes on a preview, save a passing result against the same plan version and undo it if needed. Camera checks cover the base footage. Review overlays, transitions and final framing separately.
- **Five new MCP tools** bring the total to 54. Use `extract_motion_style`, `learn_motion_style`, `apply_motion_style`, `check_motion_style` and `correct_motion_style`. The existing caption tools now support multiple lines.

To try it, ask Cut To Edit to learn the two-line captions and camera movement from a reference clip and show you a preview.

## 2.5.0 (2026-12-18): Learn a reference style and check captions before export

- **Learn a reusable style.** Analyze one or more videos, inspect recurring caption positions and save a profile with caption measurements, pacing and visual preferences. Cut To Edit flags conflicting examples for review. Older references may need to be analyzed again.
- **Compare fonts.** Select a tight crop and supply the visible letters to rank five bundled fonts by appearance. The closest match is an estimate.
- **Check actual previews.** Measure single-line caption size, vertical placement and local contrast on three to ten frames. Missing, clipped, multi-line or low-contrast text needs review.
- **Try corrections before saving.** Preview changes to caption scale and position. Save only a passing result against the same plan version, then review the updated storyboard. Undo restores the previous plan.
- **Eight new MCP tools** bring the total to 49. Use `extract_text_styles`, `match_font`, `learn_style`, `list_learned_styles`, `get_learned_style`, `apply_style`, `check_style` and `correct_style`.

To get started, ask Cut To Edit to learn a style from a reference video and check the captions on your next edit. The checks cover sampled frames. Review the full storyboard before exporting.

## 2.4.0 (2026-12-17): Edit Critic + Fixer - closer clones, honest scores, all on your computer
- **One honest score (the Judge):** the same scorer runs while building and after render. It scores separately
  whether cuts are in the right place, whether each cut shows on screen (two look-alike moments hide a cut; that's
  footage, not timing), the pace, transitions, colour and text. Low scores no longer come from counting one problem
  twice. On the same Director's Cut remake, the old score said 66; the real result was 90.
- **Shot Picker 2.0:** every moment of the user's clips gets a look fingerprint and a shot size (close, medium, wide,
  detail). Close-ups go where the reel has close-ups, and two moments that look the same are never placed side by side.
- **`check_footage(ref_id, clips)` (new):** before a remake it gives a readiness score and plain advice, for example
  "the reel has 15 wide shots, your clips have none; add 2-3 wide clips".
- **Colour Matcher 2.0:** it copies the shape of the reel's tones (a full tone curve, not just averages) and protects
  skin tones. Clips land about 30% closer to the reel. The reel's vignette and film grain are copied too, without
  making the picture darker, and black bars stay pure black.
- **Transition Matcher:** whips go in the reel's direction (left, right, up or down) with its speed and length.
  Dissolves and wipes last as long as the reel's.
- **Type Matcher:** text colour, outline, boldness, a box behind the words, capitals, serif or sans, condensed,
  number of lines and how words appear (word by word, pop or cut) are read from the reel. New caption style `matched`
  draws them that way.
- **Fix loop:** after building, a cut that doesn't show gets new, more different footage, and a weak colour match gets
  stronger. Only the changed shots are rebuilt and the best version is kept. This runs for remakes, presets and
  `cut_to_music`, and presets and music edits now report their own score.
- **`rate_edit` (new):** the user's own 1-10 ratings are saved on their computer. After 20 ratings the score re-weights
  itself to their taste.
- **Test results** (same clips, same scorer): STRIDE clone went from 89 to 95 (transitions 57 to 92), Director's Cut
  clone from 90 to 94. Presets stay frame-exact (Digicam 935, Director 399, STRIDE 378 frames). No paid services and no
  extra tokens: everything runs on the user's computer.

## 2.3.0 (2026-12-17): Clone a reel WITH its music, from any link
- **Same music as the reel:** when a reel is cloned, its soundtrack is kept (only the sound; the video is still
  deleted). `remake_reel` plays it by default at the same timing, so the user's clips cut exactly where the reel cuts
  on the same song. In the test, all 28 STRIDE cuts were within half a frame of the reel's cuts and the sound matched
  the reel 99.9%. A different length moves the cuts onto that song's beats. Their own song (`song=`), an original
  track (`music="ours"`) or no music stay available. Under a talking video the reel's music ducks under the voice,
  unless the reel's sound is mostly the creator talking.
- **Any link works:** YouTube watch, Shorts, youtu.be, live and mobile links (regular YouTube links used to be
  refused), Instagram share links, all TikTok forms, Facebook, X, Vimeo and most other sites. For long videos the first
  3 minutes are used.
- **No more fake music:** music is now detected by a steady repeating beat, so a speech-only reel no longer reports a
  tempo and pushes beat-cuts onto it.

## 2.2.0 (2026-12-16): Music first - edits are built on the user's song, not laid under it
- **It listens before it edits:** the user's song is analysed first. It finds the tempo, moves every beat onto the real
  hit, and finds the bars, how loud each part is, the biggest hits and the drop. Then it picks the best stretch: a
  2-bar build, then the drop.
- **`cut_to_music(clips, song)` (new):** the clips are cut ON the beats. Calm parts get long shots, the peak gets cuts
  every 1-2 beats, and the 2 bars before the drop speed up (4 -> 2 -> 1 beat). The drop gets a hard cut, a white hit and
  a punch-in. There are zoom pulses on bar starts, whips into louder parts and soft blends into calm ones. The song is
  the soundtrack at full volume, trimmed and faded. In the test, every cut was within 16 ms of a beat and all 454
  frames were exact.
- **`fit_music(project_id, song)` (new), for talking videos:** the drop lands as the hook ends. B-roll, cards,
  transitions and freezes move onto the beats, with light pulses on bar starts. The song ducks under the voice.
- **Presets and reel remakes take `song=`:** the tool finds the stretch of the song where the cut map fits, and moves
  each cut onto a beat or half-beat (87% of the Director's Cut cuts). Text and transitions move with their cuts.
- **Footage that's already edited:** its own cuts are found frame-exactly, so they never show up off the beat.
- **The music question now comes right after the clips, not at the end as an "extra".** Render refuses a song file
  that was never listened to.

## 2.1.0 (2026-12-16): A smarter, frame-exact editing engine for every preset, style and reel remake
**Reliability**
- **Frame-exact:** edits now keep every frame. The Director's Cut has all 399 frames, where it used to come out at 397
  or 398. Two causes are fixed: the final assembly trimmed to the silent audio track, and the renderer rounded 13.3 s x 30
  down to 398 frames. All six presets were checked: the planned and built frame counts match.
- **Beat sync without dropped shots:** a cut only moves onto the beat when both shots around it keep their length
  (a flash stays a flash). Every shot keeps its own slot, so the transition cues stay on their cuts.
- **Short footage never shortens the edit:** a clip that is too short is slowed down (to half speed at most) and then
  holds its last frame. The tool says which shots it changed.

**Editing intelligence**
- **Reads the edit like an editor:** it tells real cuts from camera moves (pans, whips inside a shot, continuous
  zooms). It recognises jump cuts, punch-ins, dissolves, mask reveals and soft blends, and copies each one.
- **New transitions for every style:** dissolve, mask reveal (from a side, or an iris from the centre), soft blend
  and dip to black.
- **Action and reaction:** action shots get moments where something happens, and reaction shots get a calm face right
  after. Moments that look like the previous shot are avoided, so every cut reads as a cut.
- **Locks:** keep the shots and transitions the user likes and rebuild the rest (`locks` and `keep_from` on
  `remake_reel` and `use_preset`).
- **Honest similarity score:** each reel cut needs its own cut within about 3 frames, so one cut can't count twice.
  Missing 2 of 3 cuts now scores 33% timing, not 100%. Pace and transitions are scored too.

## 2.0.1 (2026-12-16): Reel remakes that match - and no more failed timing fixes
- **Self-check fixed**: the remake already cuts on the reel's timing to the frame, but the check used to guess the cuts
  again from the picture and missed the quiet ones (similar shots, slow zooms). It scored good remakes around 40/100 and
  said "cuts drift", so Claude tried to re-time the video by hand and failed. Now it confirms every cut it placed on the
  real frames (STRIDE remake: 43 -> 98, Director's Cut: 86), and tells Claude never to rebuild the timing itself.
- **Cinematic band copied**: when the reel shows its picture as a strip on black (letterboxed or landscape reels), the
  remake does too, framed around the person's face.
- **Moodier, closer colour**: black bars no longer count as part of the reel's look, and the colour match can now make
  a bright room as dark and moody as the reel (by a curve, so highlights don't clip).
- Clearer tips when a score part is low, with no advice to do what the tool already did.

## 2.0.0 (2026-12-16): Style Mixer
- **Six exact presets**: Digicam Recap, Director's Cut, STRIDE, One Day, Nested Photo Loop and Photo Portal (new
  `use_preset`). Your clips or photos are cut into the preset's exact cut map, with its transitions, text and colour.
- **Mix and match in any style** (new `style_mixer`): borrow a transition, a text style, a colour look or the music
  feel from another style, see each look on your own footage, and compare in the storyboard.
- **11 new transitions**: cut-out pop, punch-in, contact-sheet grid, spin blend, light streak, dark wipe, light sweep,
  photo-in-photo, portal, freeze flash and RGB split (now fixed).
- **5 new text styles**: Digicam title and chapters, thin capitals, serif heading, scattered words, clock and note.
  They use Helvetica Neue, Arial and Times New Roman when installed, free look-alikes otherwise.
- **7 new colour looks** (CCD 2004, Director amber, night blue and mono, STRIDE amber skin and steel, One Day muted),
  per-shot looks, an 18 fps digicam feel, a cinematic band and real 4:3 exports.
- **Music like this** (new `music_like`): measure a song you love and get an original track in its tempo and feel.
- **Fixes**: the RGB glitch effect no longer stops a render; reel study finds cuts inside letterboxed reels and keeps
  very short flash shots; long reels are no longer cut off at 80 shots; remake shot lengths are always positive and
  frame-exact; the closeness score drops when the reel's cuts are missed, and reports missed and extra cuts.

## 1.9.0 (2026-12-15): Describe your own style
- **New in the style menu: "Describe your own style".** Say the look you want in your own words ("big bold yellow
  captions, dark and moody, fast cuts") and Cut To Edit builds it with you: up to three quick questions (captions,
  colours and mood, pace and music), then it saves the style in your menu for every future video.
- Your style gets a menu picture straight away (a colour card with its name and colours), replaced by real frames
  from your first storyboard.
- Styles you describe count as your own, so after your video you can share them with everyone in Community styles.

## 1.8.0 (2026-12-15): Clone a reel, shot by shot
- **New starter: "Clone this reel"** next to "Edit my video". Paste an Instagram, TikTok or YouTube Shorts link, add
  your clips, and go.
- **Remake mode (new `remake_reel`).** Copies the reel's timeline onto your own clips: the length of every shot, where
  each cut, whip, zoom and flash falls, the camera move in each shot and when text appears. Works with any footage
  (travel, product, b-roll, mixed), not only talking-head reels; your best moments fill each shot, spread over all
  your clips.
- **True colour match.** Measures the reel's grade (highlight and shadow tint, colour strength, contrast) and grades
  every clip to it, instead of picking the nearest preset look.
- **Cuts on the beat** when the reel cuts on the beat, on our soundtrack's beat (or no music, to add a trending sound
  in the app).
- **Self-check with a score.** Before you see it, the remake is measured against the reel (shot lengths, cut timing,
  colour, caption position), the biggest gap is fixed automatically, and you get a 0-100 "how close is it" score with
  the side-by-side.
- Reel study is sharper: tracks every shot, on-screen text that stays put (not busy footage), and captions that sit
  over a face.

## 1.7.2 (2026-12-11): one-step updates in Claude Desktop
- **Claude Desktop updates itself now.** Say "update Cut To Edit" and it downloads the new version from GitHub, checks
  it and installs it; just quit and reopen Claude Desktop. No more downloading the file again. (Coming from 1.7.1 or
  older: install this version from the website once; every update after that is automatic.)
- **You're told about updates in the chat** the first time Cut To Edit is used in a session, not only when an edit
  starts, with a one-line summary of what's new and an offer to install it.
- Safe by design: updates come only from the official GitHub repo over HTTPS, are size-checked, unpacked only into
  ~/.cuttoedit/app, must start cleanly before they're used, and the built-in version is the automatic fallback if an
  update ever fails to load. If an update needs brand-new packages, you're asked to reinstall the file instead.
- Updated the website address for installation instructions.

## 1.7.1 (2026-12-11): Claude Desktop fix and privacy hardening
- **Fixed for Claude Desktop:** the "Edit my video with Cut To Edit" starter was blocked with "prompt
  "edit_my_video" content validation failed ... prompt injection". Newer Claude Desktop versions check that the
  starter text a tool sends is exactly what its extension declared; ours differed. The two are now identical, the
  starter is plain words from you (no hidden instructions to the AI), and the build now refuses to package if the
  prompt or tool list ever drift apart again.
- **Privacy:** tool results and error messages no longer show your full folder paths (which include your computer
  account name) - your home folder appears as `~`. Paths still work everywhere.
- **Install help:** Claude Desktop moved Extensions to Settings > Desktop app > Manage. The website, README and
  in-app help now show the new path.
- Security review: no API keys, tokens or personal paths in the code, the extension file or the GitHub history.

## 1.7.0 (2026-12-10): two new styles from the editor playbook
- **Six styles now:** Lime Spotlight and Paper & Gold join Infotainment, Premium Launch, Split Screen and Notebook
  Explainer. Both come from the Cut To Edit editor playbook (a 7+ year video editor's Style board).
- **Lime Spotlight:** dark, warm talking-head reels. One huge lime keyword between small white words, red glass warning
  pop-ups, a glowing ring with a name pill, a red hand-drawn strike-through on the wrong word, a sliding step timeline,
  neon tick/cross verdict cards and an amber spotlight on black for the big moment. New: `lime` captions, `strike`,
  `timeline`, `verdict` (`spotlight.js`).
- **Paper & Gold:** airy, natural-light reels with a hand-made editorial feel. Rounded white words with one gold italic
  serif word, a huge soft-grey word behind the head, printed paper cards held up to camera, a die-cut sticker of you on
  green felt with hand-drawn stars, and a crinkled film-wrap sweep between scenes. New: `gold` captions, `ghost_word`,
  `serif_number`, `paper_card`, `doodle_stars` (`papergold.js`).
- Engine: `shrink` cut-outs can have a sticker border, a felt or paper texture and a soft spotlight glow; new
  `film_wrap` transition.
- Website: the styles section shows all six, hover (or tap) to watch.

## 1.6.0 (2026-12-08): four focused styles, plus Infotainment
- **The style menu is now four styles:** Infotainment (new), Premium Launch, Split Screen and Notebook Explainer. The
  other ten styles were removed. Their building blocks (text-behind captions, beat cuts, paper-collage cards and so on)
  are still in the engine. Want another look? Clone a reel or use Community styles.
- **Website:** a new styles section. Hover over a style (or tap it on a phone) to watch it, with a "which one should I
  pick?" guide.
- **New style: Infotainment.** Made from a Codex-built edit by the Cut To Edit team: explainer reels with real footage, the
  presenter cut out bottom-left, heavy cream Inter Display headlines paired with a yellow or coral Instrument Serif italic
  word, deep-teal fact boards, and clean sentence-case subtitles.
- New components (`infotainment.js`): `info_title`, `giant_word`, `big_number` (counts up, Indian or Western commas),
  `info_board`, `compare_glasses`, `torn_header`, `logo_badge`, `comment_bubble`, `pointer`, `qmarks`, and the `info`
  caption style.
- `shrink` with `shape: "cutout"` can now sit over the b-roll (`over_footage: true`).
- Bundled font: Inter Display (SIL OFL 1.1).

## 1.5.1 (2026-12-08): Codex desktop fix
- **Fixes "Cut To Edit couldn't connect" in the Codex desktop app.** New one-line Codex installer
  (`install/codex.ps1`, `install/codex.sh`) and `cuttoedit setup-codex`. They install or update Cut To Edit and
  register it in `~/.codex/config.toml` by the program's full path. Previously the entry used `uvx`, which desktop
  apps often can't find and which re-downloaded from GitHub at every start, and Codex's 60-second start-up limit cut
  it off. Older Cut To Edit entries are replaced, the rest of the file is kept, a backup is saved and the result is
  validated.
- The main installers now start Cut To Edit by its full path for Claude Code, Claude Desktop and Codex too. The
  ChatGPT starter also connects the Codex desktop app if it's installed.
- Docs: Codex section, a troubleshooting row in the ChatGPT guide and the website's Codex tab.

## 1.5.0 (2026-12-08): fewer tokens, auto update check, quick mode
- **Small edits instead of re-sending the plan:** the plan is saved on your computer with version history. Changes are
  tiny operations (`edit_plan`), and you can say "#3" to mean whatever storyboard frame 3 shows. `get_plan` reads one
  piece, and `quick_change(undo)` goes back a version.
- **Ready-made changes:** `quick_change` handles bigger / smaller / higher / lower text, louder / quieter / no music,
  louder / quieter / no sound effects, more / less zoom, no shake, colour look, accent colour, remove frame N and undo.
  No plan writing needed. Text size and position work for every caption style (new `text_scale` / `text_shift_y`).
- **Smaller, fewer pictures:** after a change only the affected storyboard frames are redrawn
  (`storyboard(frames=[...])`), and the tool says which ones. Previews and storyboards use smaller tiles.
- **Quick mode for returning users:** "same as last time" reuses their last style, font, colours, footage and extras.
  New users still get the full step-by-step questions.
- **The storyboard is compulsory:** render refuses unless every frame changed since the last storyboard has been
  redrawn and shown.
- **Fewer turns:** `render_status` waits for progress itself, and `render()` / `preview()` / `compare_with_reel()` use
  the saved plan.
- **Update check:** `begin_edit` (the first call of every edit) checks GitHub for a newer version and tells the user
  what's new. "Update Cut To Edit" → `update_cut_to_edit` updates ChatGPT, Codex and Claude Code installs itself, and
  gives Claude Desktop users the download link.

## 1.4.0 (2026-12-07): community styles
- **Community styles:** say "community styles" to see styles shared by other editors (picture menu with names and
  credits); pick one and it's added to your styles (`community_styles`, `use_community_style`).
- **Share your style:** say "share my style" after making or cloning one. Cut To Edit packs only the style recipe and a
  preview picture into a zip in Downloads and gives a link to the "Share a style" form on GitHub (`share_style`).
- **Review before publishing:** the maintainer adds the `approved-style` label and a GitHub Action validates the zip
  again and publishes it to `community/` with the sharer's credit.
- Shared styles are checked twice (when shared and when installed): no scripts, event handlers, links, web addresses
  or file paths; fonts that aren't bundled are swapped for Inter Tight; preview pictures are re-encoded.

## 1.3.0 (2026-12-07): clone a reel from a link
- **Clone a reel:** paste an Instagram reel link (TikTok / YouTube Shorts too) and Cut To Edit fetches it to your
  computer, studies it, saves the look as your own style with a menu picture, shows a side-by-side of the reel and
  your clip in that style, then deletes the download. New tools `clone_reel` and `compare_with_reel`.
- **Much deeper reference study** (also for `analyze_reference` with a file): each cut's transition type (cut,
  punch-in with scale, whip direction, zoom, flash, dip to black, dissolve), camera move per shot, face share and
  framing, split-screen divider, caption position / size / colours / change rate, words per second and per caption,
  music tempo and cuts-on-beat share, SFX density, nearest Cut To Edit look. New sheets: transitions (before | cut |
  after) and caption close-ups.
- If Instagram needs a login, the AI asks before using the browser's Instagram login (one download only, never
  saved); otherwise the user drops the file in. The downloader updates itself once if Instagram changes something.
- `save_template(..., ref_id)` gives cloned styles a preview picture and records where they came from.

## 1.2.0 (2026-12-07): works in ChatGPT
- **ChatGPT app support.** `cuttoedit chatgpt` (or the one-line ChatGPT starter in `install/`) serves the same tools
  over streamable HTTP, opens a free Cloudflare quick tunnel and prints a private https address to add in ChatGPT
  (developer mode > Apps > Create). The editing still runs on your computer.
- Safety in ChatGPT mode: a long random secret in the address (other paths get 404), only the tunnel's host name and
  ChatGPT's origins are accepted, file access limited to Downloads, Desktop, Movies, Videos, Documents, Pictures and
  Cut To Edit's own folder (paths inside plans are checked too), and project ids are validated.
- `cuttoedit http --port N` for a plain local HTTP server; `--public-url` to use your own tunnel (ngrok, named
  Cloudflare tunnel); `--new-secret` to change the address.
- Installers leave a "Cut To Edit for ChatGPT" launcher on the Desktop.

## 1.1.0 (2026-12-07): four new styles
- **Talking Head + Motion**: captions drawn behind the speaker when they stay readable (each line is checked against
  the person cut-out; otherwise it moves or comes in front), never on the face (new face detection) or on a pop-up;
  a camera that never sits still (wide/tight switches, drift, handheld sway, whip zooms); new pop-ups: head ring,
  chat bubble, warning pill, viewfinder, glass pill, red strike-through; blinds wipe.
- **Split Screen**: speaker on the bottom half, kept centred on the face; b-roll, screenshots, app windows (terminal,
  table, list, image), flowcharts, counters and headlines on the top half; captions on the seam; hook-then-split.
- **Creative Podcast**: cuts and transitions snapped to the music beat (new beat detection), whip / zoom / spin
  transitions, 2-up and 3-up split panels, freeze frames, b-roll speed ramps, name tag, thin captions with a bold
  word coloured from the speaker's clothes, full-screen type slams, chunky headlines over b-roll.
- **Vox Explainer**: voiceover-led paper collage - pinned polaroids, red string, torn halftone clippings, cut-out
  stickers, title plates, a magnifier, a retro TV, red circles, ink-blot exits, serif captions.
- Fix: music no longer fails for plans without full-screen cards.

## 1.0.0 (2026-12-04): public launch as Cut To Edit
- Renamed from EditAgent to **Cut To Edit**. The data folder moves from `~/.editagent` to `~/.cuttoedit`
  automatically, keeping downloaded models.
- The guided questionnaire is enforced in code, in this order: style, clips and script, storyboard, fonts, brand
  colours, footage (only when the script needs it), extras, final storyboard, render. `save_choices` tracks the
  answers. `render` refuses until every step is done, and asks for the storyboard again if anything changed after it.
- The storyboard is always shown before the full video.
- New `how_to_use` tool (install, connect, use) and an "Edit my video with Cut To Edit" starter prompt.
- New `watermark` overlay for a logo. Extras step for your own music, logo or photos.
- Pause removal adapts to each room's background noise. Soft word starts are kept.
- 9 styles, including Gen Z Chaos and Premium Launch. New `stack` caption style (editorial word-by-word build).
- Readable source in the extension bundle. Source-available licence. Third-party notices, including OFL font licences.

## 0.1 – 0.6 (December 2026): private betas as EditAgent
- Template library, reference-style cloning, storyboard, b-roll, brand colours, multi-take joining.

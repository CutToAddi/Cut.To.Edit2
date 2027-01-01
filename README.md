<p align="center"><img src="bundle/icon.png" width="120" alt="Cut To Edit"></p>

<h1 align="center">Cut To Edit</h1>

<p align="center"><b>Your editor takes two days. Cut To Edit takes one sentence.</b><br>
Turn a raw talking-to-camera clip into a finished short, inside Claude, ChatGPT, Codex or Google Antigravity.</p>

<p align="center">
  <a href="https://cuttoedit.pages.dev/">Website</a> ·
  <a href="#install">Install</a> ·
  <a href="CHATGPT.md">ChatGPT setup</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="LICENSE">Licence</a>
</p>

---

Cut To Edit is an AI video editor that runs as an extension for **Claude Desktop**, **Claude Code**, the
**ChatGPT app** (developer mode) and **Codex**. You give it a clip. It gives you back a vertical 1080×1920 MP4 for
Reels, Shorts and TikTok, with:

- pauses and retakes cut out, and several takes joined in script order
- word-timed captions in the style you choose
- motion graphics designed from what you actually say: counters, comparisons, checklists, app walkthroughs, logo
  reveals and more
- an original, copyright-free soundtrack and sound effects timed to every graphic
- colour grade, punch-ins, transitions and a person cut-out, so words can sit behind your head

It's free, needs no API keys and no new subscription, and **your footage never leaves your computer**.

## Reference edits

> Here's the reference. Make mine like this.

Treat 'make mine like this', 'replicate as is', 'same edit' or footage plus a reference as a complete editing request. Use supplied files. Ask only for missing footage, a missing reference or unclear file roles. Skip style, music, script and technical questions. For local files call auto_edit(video_path, reference_path). For a link use clone_reel then remake_reel with the supplied clips. Inspect the storyboard against the reference for shot intent, timing, crop, headroom, captions and motion. Fix weak moments and unintended face cuts before presenting it. Keep intentional detail shots. Disclose unresolved differences and wait for storyboard approval. Respect explicit guided or analysis-only requests.

Use `begin_edit(reference=true)` for this workflow. A single clip can be a path or a one-item list. Supply multiple clips as a list. The engine checks for a recurring panel layout before deciding between a collage, a speech edit and a shot sequence. For a collage, use the returned quality report and storyboard. For a shot sequence check the proposed text slots and add relevant wording from the brief or transcript before approval. When a linked reference returns a composition storyboard, use its approval ID. Use the standard storyboard and render flow for other linked remakes.

## Optional composition controls

Supply a local reference video for timing and optionally a still as `layout_reference`. A still alone as `reference_path` defaults to eight seconds. Choose `music="none"`, `"auto"` or `"reference"` for permitted reference audio. The composition workflow fits shots to panel durations at 1080 × 1920 and 30 fps. The following tools are for internal review and optional overrides.

1. Use `analyze_composition` and `identify_panel_roles` to inspect a static collage with dark gutters. Check the detected rectangles and order. Available roles are profile, close, portrait, outfit, detail, action, product and wide. Supply a roles array in panel order to override inference.
2. For precise control use `analyze_footage`, `find_best_moments`, `detect_subjects` and `track_subject`. Inspect the contact sheets for gestures, expression, outfit, products and continuity. Local analysis estimates primary face position, sharpness, colour and movement. The MCP client provides visual judgment. Confirm ambiguous choices with the editor.
3. Run `select_best_shots` on the indexed project. Optional choices such as `[{"panel":0,"clip":1,"start":1.2,"end":3.5}]` lock a source window. Indices start at zero. The automatic path selects shots together, discourages overlap, smooths crops and tries alternate crops or shots for failed portrait checks.
4. Use `verify_framing`, `verify_composition` and `review_edit_quality`. Compare actual storyboard images against the reference. Report sampling coverage, missed faces, repeated footage and uncertain details separately. Selection is a ranking estimate. Leave missing measurements unknown.
5. Preview `auto_reframe`, `replace_weak_shots` or `correct_composition`. A normalized anchor box [left, top, right, bottom] tracks a textured object on the selected shot. Apply a trial with commit=true and expected_version from the trial. Run `review_auto_edit` for a fresh storyboard after changes.
6. Show the storyboard, describe limitations and wait for explicit approval of that revision. Use `approve_and_export`, then `render_status` for the encoded panel audit. Use `rate_edit` for local movement and sharpness preferences by role.

This mode handles a fixed layout with staggered entrances. Review complex transitions, multiple people and intentional detail crops manually. It does not infer a complete motion sequence from a still or add the speech workflow's captions.

## How it works

### Automatic edit from a reference

Put a raw talking clip and a reference video in Downloads. Use your own file names in this request.

> Automatically edit Raw.mp4 using Reference.mp4 and show me the final storyboard.

Cut To Edit trims pauses, transcribes speech, creates timed captions and keyword graphics, and tries to match the reference's camera moves, title animation and transitions. It checks selected frames and flags uncertain matches. You can ask it to keep pauses or leave out music.

Review the numbered storyboard. Ask for changes by frame number, then review the revised storyboard. Say **Approve and export** to save the MP4 beside your original. Each revision needs fresh approval.

### Guided edit

Start with this request.

> **Edit my video with Cut To Edit**

You can also pick **Edit my video with Cut To Edit** from Claude's **+** menu. Cut To Edit then asks a short
questionnaire, one question at a time, each with a recommended default so you can reply with a number:

| # | Step | What you do |
|---|------|-------------|
| 1 | **Style** | Pick one of 6 styles from a picture menu. You can also say *"help me choose"* and it recommends one from your script and clips, paste an Instagram reel link you love and it copies the look ([how](#clone-a-reel)), or describe the look you want and it builds your own style ([how](#make-your-own-style)). |
| 2 | **Clips and script** | Put your clip(s) in Downloads and say the names. Several takes are joined in order. It checks every line against your script. |
| 3 | **Storyboard** | Before anything renders, you see a numbered frame for every key moment (about 1 minute). Ask for changes: *"#3 bigger"*, *"faster"*. |
| 4 | **Fonts** | Keep the style's font or use your own font from Downloads. |
| 5 | **Brand colours** | Keep the style's colours, send hex codes, or give it your logo and it picks the colours. |
| 6 | **Your footage** | Only if your script shows real things (a place, a product, a surgery, a historical event) it asks for your stock clips or photos and suggests which lines they fit. Otherwise it draws illustrations. |
| 7 | **Extras** | Your own music, a logo watermark, more photos, or nothing. |
| 8 | **Your video** | A final storyboard if anything changed, then the finished MP4 is saved next to your original clip (10 to 30 minutes on a laptop). |

The order is built into the extension, not just suggested to the AI: the render tool refuses until every step is done
and the storyboard has been approved.

## Install

Installation steps for every app are on the website: **[cuttoedit.pages.dev/#install](https://cuttoedit.pages.dev/#install)**.
The first run downloads about 700 MB of speech and video models, once.

### Claude Desktop (Windows / macOS)

1. Open the website's [Install section](https://cuttoedit.pages.dev/#install) and follow the **Claude Desktop** steps.
2. In Claude Desktop the extension is installed from **Settings › Desktop app › Manage** (next to Extensions) **›
   Advanced settings › Install Extension…**. Older Claude Desktop versions: **Settings › Extensions**.
3. Click **Install** and make sure the switch is on.
4. Start a new chat and say *"Edit my video with Cut To Edit"*. Choose **Allow always** when asked.

### Claude Code

Needs [uv](https://docs.astral.sh/uv/) (Python package manager). Then:

```bash
claude mcp add cut-to-edit -s user -- uvx --python 3.12 --from git+https://github.com/prashdev/Cut.To.Edit cuttoedit
```

### ChatGPT

> **Full step-by-step guide with safety tips and troubleshooting: [CHATGPT.md](CHATGPT.md)**

Works in the ChatGPT app on the web with a Plus, Pro, Business, Enterprise or Edu plan, through developer mode.
ChatGPT can only reach tools on a public https address, so Cut To Edit starts on your computer and opens a private,
temporary tunnel to it. Your video still never leaves your computer.

1. Follow the **ChatGPT** steps in the website's [Install section](https://cuttoedit.pages.dev/#install) to start
   Cut To Edit. It shows an address like `https://some-words.trycloudflare.com/<secret>/mcp`. Keep that window open.
2. In ChatGPT: **Settings › Security and login › Developer mode** (on some accounts **Settings › Apps › Advanced
   settings**), switch it on.
3. **Settings › Apps › Create** (or chatgpt.com/plugins › **+** › *Add custom MCP server*). Name it *Cut To Edit*,
   paste the address, choose **No authentication**, tick *I understand*, then **Create**.
4. Start a new chat, pick **Cut To Edit** from the **+** menu and say *"Edit my video with Cut To Edit"*.

The free tunnel address changes every time you start it, so paste the new one into the app's settings in ChatGPT
(or use `cuttoedit chatgpt --public-url https://your-tunnel` with your own fixed ngrok or Cloudflare tunnel).

What keeps it safe: the address carries a long random secret (any other path gets 404), only the tunnel's host name is
accepted, it can only open files in Downloads, Desktop, Movies, Videos, Documents and Pictures, and it switches off when
you close the window. `cuttoedit chatgpt --new-secret` makes a new address if you ever shared the old one.

### Google Antigravity

With Cut To Edit installed, run `cuttoedit setup-antigravity`. Restart Antigravity and check **MCP Servers** for **cut-to-edit**. Share your footage and reference and say **Make mine like this**. The same local server handles clip selection, storyboard review and approval.

For a new installation run `install/antigravity.ps1` on Windows or `bash install/antigravity.sh` on macOS or Linux from a checkout. Setup writes an absolute executable path to `~/.gemini/config/mcp_config.json`, backs up an existing file and preserves other servers. The connection uses local stdio. No ChatGPT tunnel is required. To disconnect, disable or remove the server in Antigravity.

**Optional native plugin**. Choose this instead of direct registration if you want starter prompts and the `/cut-to-edit` skill. With Cut To Edit and the Antigravity CLI already installed, run the following on the target machine in a writable folder.

```sh
cuttoedit setup-antigravity --plugin-dir ./cut-to-edit
agy plugin validate --strict ./cut-to-edit
agy plugin install ./cut-to-edit
```

The generated folder contains the local executable path. Regenerate it if the executable moves. Use one setup method at a time. See [Google's MCP instructions](https://antigravity.google/docs/mcp/) and [local plugin guide](https://antigravity.google/docs/build-plugins/).

### Codex

Works in the Codex desktop app, the Codex CLI and the IDE extension (they share one settings file). Follow the
**Codex** steps in the website's [Install section](https://cuttoedit.pages.dev/#install), then quit Codex completely
and open it again.

Codex starts Cut To Edit straight from your computer, with no tunnel or web address. To set it up by hand, add this to
`~/.codex/config.toml` (put the full path to Cut To Edit on your computer in `command`) and restart Codex:

```toml
[mcp_servers.cut-to-edit]
command = '<full path to cuttoedit on your computer>'
args = []
startup_timeout_sec = 180
tool_timeout_sec = 600
```

**"Cut To Edit couldn't connect" in the Codex desktop app?** Repeat the Codex setup steps from the website, then quit
and reopen Codex. If Codex also lists a *Cut To Edit* app marked **created by me**, that's the ChatGPT tunnel version
synced from your ChatGPT account. It only works while the ChatGPT window is open, so switch it off in Codex (keep it on
in ChatGPT on the web). Then put your clip in Downloads and say *"Edit my video with Cut To Edit, my clip is
myclip.mp4"*. You don't need to attach the clip to the chat.

## Updating

When a new version is out, Cut To Edit tells you in the chat, with a one-line summary of what's new. Say
**"update Cut To Edit"** and it updates itself. Then restart the app (Claude Desktop: quit it completely and open it
again). If a rare update needs brand-new parts, it tells you to reinstall from the website instead.

Your saved styles and projects are kept.

## Something not working?

Say **"diagnose Cut To Edit"**. You get a short report with your version, system, setup and the last errors. File names, folders, links and quoted
words are taken out, and nothing is sent: read it first, then paste it into the
[bug form](https://github.com/prashdev/Cut.To.Edit/issues/new?template=bug.yml). If your AI app can't connect at all, run `cuttoedit diagnose` in a
terminal.

## Styles

| Style | Looks like | Best for |
|---|---|---|
| Infotainment | Real footage with you cut out in the corner, big cream headlines with a yellow or coral italic word, deep-teal fact boards | Explainers with a presenter: places, local stories, science, facts and figures |
| Premium Launch | App windows, checklists, logo reveal, chat-app walkthrough, comment call to action | Product launches, founders, AI tools |
| Split Screen | You on the bottom half; b-roll, app windows, terminals and big text on the top half | Tech news, screen recordings, walkthroughs |
| Notebook Explainer | You in a photo card on paper, highlighter, hand-drawn circles and arrows | Calm teaching, podcast clips |
| Lime Spotlight | Huge lime keyword between small white words, red warning pop-ups, a glowing ring, a red strike-through, an amber spotlight | Opinions, myth-busting, creator tips |
| Paper & Gold | Airy natural light, one gold italic word per line, printed paper cards, a sticker of you on green felt, film-wrap sweeps | Lifestyle, study, calm storytelling |

Want a different look? Paste an Instagram reel link and Cut To Edit clones its style, or pick one from
[Community styles](#community-styles).

### Make your own style

Pick **"Describe your own style"** in the style menu, or just say what you want:

> **My own style: big bold yellow captions, dark and moody colours, fast cuts with hype music**

Cut To Edit asks up to three quick questions about anything you left out (captions, colours and mood, pace and music),
builds the style from proven building blocks, names it, and saves it. It's in your style menu for every future video,
first with a colour card, then with real frames from your first storyboard. You can also send a reference video and
Cut To Edit saves its pacing, captions, graphics and sound as a new style. Love how it turned out? Share it with
everyone (see below).

## Style Mixer (new in 2.0)

Keep the style you love and borrow one thing at a time from another: a transition, a text style, a colour look or the
feel of the music. Lime Spotlight with STRIDE's thin capitals? One Day's clock text on the CCD 2004 look? Just ask.
After you pick a style, say **"mix"** and Cut To Edit shows every option, with each colour look on your own footage,
then a storyboard so you can compare before anything renders.

**Six exact presets.** For montages of clips or photos, pick one by name and your footage is cut into its exact cut map,
with its transitions, text and colour:

| Preset | What it is |
|---|---|
| **Digicam Recap** | A year or a trip in 30 seconds: half-beat glimpses, a red title, flash cut-outs, contact-sheet grids, compact-camera colour at 18 fps. |
| **Director's Cut** | "POV: you hired a videographer and got a director": a cinematic band under a serif heading, warm to night blue, flashes, a held amber portrait. |
| **STRIDE** | A 4:3 fashion-film opener: a light sweep reveals an eye, pose jumps, steel and amber, thin capitals word by word. |
| **One Day** | A day in your life: quick teasers under six scattered words, then moments stamped with a mint clock time and a note. |
| **Nested Photo Loop** | Twelve photos, each one zooming out of a little picture inside the next, looping back to the start. |
| **Photo Portal** | Each shot flies into a surface of the next one on a choppy 18 fps beat. |

**New building blocks for every style:**

- Transitions: cut-out pop, punch-in, contact-sheet grid, spin blend, light streak, dark wipe, light sweep,
  photo-in-photo, portal, freeze flash, RGB split.
- Text: Digicam title and chapters, thin capitals, serif heading, scattered words, clock and note.
- Colour: CCD 2004, Director amber, night blue and mono, STRIDE amber skin and steel grey, One Day muted.
- Picture: a choppy 18 fps feel, a cinematic band, real 4:3 files.

**Music like this.** Love a song you can't publish, like a trend sound? Give it to Cut To Edit and it measures the
tempo, energy and feel, then makes an **original** track to match. Nothing from the song is copied. You can also cut
on the beat of your own song, or export without music and add a sound in the app.

**Fonts.** The text styles use Helvetica Neue, Arial and Times New Roman when they're on your computer (Mac and
Windows have them), and free look-alikes otherwise. You can name any font installed on your computer.

## Reaction editing

For gaming, couples, friends, fails and funny vlogs. Give Cut To Edit the raw footage, even hours of it, and say
*"make a funny Reel from this"*. You do not need to know anything about editing. It looks for the story between the people,
decides whose face matters at each moment, cuts faster as the tension grows, stops the song on a fail and lands it on the win.
A separate face video can sit below the gameplay; the two are lined up by their sound. It then reviews its own cut and fixes
weak moments before showing you a storyboard. Telling it what made you laugh still helps.

## Community styles

Styles made and shared by other Cut To Edit editors, ideal if you're new and not sure what to ask for.

- **Use one:** say *"show me community styles"*. You get a picture menu with each style's name and who made it. Pick a
  number and it's added to your styles.
- **Share yours:** made or cloned a style you love? Say *"share my style"*. Cut To Edit prepares the style recipe and a
  preview picture (never your video, voice, script or files) and gives you a link to the
  [Share a style](https://github.com/prashdev/Cut.To.Edit/issues/new?template=share-style.yml) form. Once it's reviewed
  it appears in everyone's menu with your name.

How the library works, and how to review submissions: [community/README.md](community/README.md).

## Clone a reel

Love how another creator edits? Pick **Clone this reel** from the Cut To Edit starters (next to *Edit my video*), or
just paste the link:

> **Clone this reel onto my clips: https://www.instagram.com/reel/…**

TikTok and YouTube Shorts links work too, and so does a video file. It works with **any footage**, not just talking to
camera: travel clips, product shots, b-roll, a mix of everything.

### Remake it shot by shot (new in 1.8)

Give it your clips and Cut To Edit copies the reel's edit, not just its look:

- **Same rhythm, shot by shot.** Each shot is as long as the reel's, every cut, whip, zoom and flash falls in the same
  place, the camera moves the same way, and text shows up when it does in the reel. Your best moments (sharp, steady,
  faces where the reel has faces) fill each shot, spread across all your clips.
- **True colour match.** It measures the reel's grade (highlight and shadow tint, colour strength, contrast) and
  adjusts every clip to it, so your clips match the reel and each other.
- **Cuts on the beat.** If the reel cuts to the beat, so does yours, on the beat of the soundtrack.
- **Same shot sizes, no look-alikes.** Close-ups go where the reel has close-ups and wide shots where it has wide
  shots, and two moments that look the same are never put side by side (a cut between them wouldn't show).
- **Transitions that move the same way.** Whips go in the reel's direction, at its speed and length. Dissolves and
  wipes last as long as the reel's.
- **Text drawn the reel's way.** Colour, outline, boldness, a box behind the words, capitals, and how the words
  appear (word by word, a pop, or a hard cut).
- **Checks and fixes itself.** Before you see anything it scores the result against the reel, gives cuts that don't
  show new footage, strengthens the colour if it's off, and keeps the best version. You get a "how close is it" score
  out of 100 with the side-by-side. Ask *"are my clips right for this reel?"* first and it tells you what footage
  would get closer. Tell it how good an edit is (*"that's an 8"*) and after 20 ratings the score learns your taste.
  All of this runs on your computer.
- Talking to camera? It keeps your words and copies the reel's cut rhythm, zooms, colour and caption position instead.

### Or copy the style only

Cut To Edit then:

1. **Fetches the reel to your computer** (nothing goes through our servers).
2. **Studies it:** every cut and what kind of transition it is (hard cut, punch-in, whip, zoom, flash, fade), camera
   moves, how much of it is the speaker vs b-roll, split screens, where the captions sit, how big they are, their
   colours and how many words they show, talking speed, music tempo and whether cuts land on the beat, sound
   effects, and the colour grade.
3. **Tells you in five plain lines** what makes that style, then saves it as a new style of your own ("Cloned: …"),
   with a picture in the style menu so you can reuse it.
4. **Shows a side-by-side:** the reel on top, your clip in that style underneath. Say what to change, or "looks good".
5. **Deletes the downloaded reel.** Only the style and the reel's music are kept.

**Same music as the reel.** A remake plays the reel's own song at the same timing, so your clips cut exactly where
the reel cuts. Prefer something else? Give it your own song, ask for an original track, or none. The creator's
footage and logo are never used: your clips replace every shot.

**Any link works:** Instagram, YouTube (watch, Shorts, youtu.be, mobile links), TikTok, Facebook, X, Vimeo and most
other video sites. Long videos: the first 3 minutes are used.

**If Instagram asks for a login:** Instagram often only shows reels to logged-in visitors. Cut To Edit tries without a
login first. If that fails, it asks you before using the Instagram login from your web browser, and only for that one
download. You can always say no and save the reel yourself instead: in the Instagram app tap **Share › Download**, put
it in Downloads and say the file name. Private accounts only work that way. Automated downloading isn't something
Instagram's terms allow, so use it for the occasional reference reel, not in bulk.

## Requirements

- Windows 10/11, macOS 12+ or Linux, 8 GB RAM, about 2 GB free disk
- Claude Desktop, Claude Code, ChatGPT (Plus or higher, developer mode), Codex or Google Antigravity
- A vertical clip of you talking (MP4/MOV, 15 to 90 seconds works best)

## Privacy

Cutting, transcription (NVIDIA Parakeet), the person cut-out (MediaPipe) and rendering (Chromium + FFmpeg) all run
locally. The AI model only sees the transcript and the preview frames you see in the chat, under your normal plan's
terms. Nothing is sent to us. Tool results show your home folder as `~`, so your computer's account name isn't shared.

## Repository

```
cuttoedit/            the MCP server and editing engine (Python)
  server.py           tools: questionnaire, storyboard, render, styles, media, fonts
  playbook.md         the guided questionnaire and plan format the AI follows
  engine/             cut, transcribe, compose, music, sfx + HTML/JS graphics (templates/*.js)
  templates/          the 6 styles (template.json, example plan, preview)
bundle/               Claude Desktop extension manifest and build script
docs/                 the website (published at cuttoedit.pages.dev)
install/              setup scripts used by the website's install steps
```

## Licence

**Copyright © 2026 Prasheek Kamble. All rights reserved.**

Cut To Edit is **free to use, for personal and commercial videos**, under the
[Cut To Edit Source-Available License](LICENSE). The videos you make are yours.

The code is public so you can see exactly what runs on your computer. That is not permission to copy it: copying its
code into other projects, publishing modified versions or forks, reselling it, offering it as a service, or building a
competing product from it is not allowed without written permission. Infringing copies will be reported for takedown.

Third-party models, fonts and libraries keep their own licences: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Made by [Prasheek Kamble](https://github.com/prashdev). Questions and
bug reports go in [Issues](https://github.com/prashdev/Cut.To.Edit/issues).

## Horizontal and long videos

Attach your footage and say **Edit this for YouTube** or **Make a horizontal video from these**. Cut To Edit listens to everything, finds the hook, drops
pauses and repeats, cuts it into parts, and shows you the pictures before it renders. You get a 1920x1080 video, a subtitles file and YouTube chapters.

| Template | For |
|---|---|
| **Travel Film** | Trips and places. Wide cinema bars, one small title, long quiet shots, then a fast run on the song. |
| **Clean Talk** | Talking head and tips. Small zooms, big words beside your face, cards between points. |
| **Beauty Steps** | Makeup and get ready with me. Numbered steps, product names with shade, soft captions. |
| **Kids Pop** | Kids, parenting and hospital videos. Full-screen cartoon slates with 208 characters, bouncy letters and its own ukulele track. |
| **Long Story** | YouTube essays, tutorials and vlogs, 5 to 60 minutes. Cold open, chapters, numbers and quotes. |

English works out of the box. Hindi and Marathi need the optional language model.

## Trips and recaps

Attach the clips of a trip, a day out or a whole year, add a song if you like, and say **Make a Reel from these**. Cut To Edit looks at every clip, finds
the feeling, picks the shots that help it, and puts your best picture on the biggest moment of the song. You do not need to know anything about editing.

## Gaming Memes

Attach gameplay and a reaction camera recording. Say **Make a Gaming Memes preview** and optionally attach reference reels. The first preview needs internet for the speech cleanup model. If the recordings have no common audio, supply the offset in seconds (positive when the camera started first). Review the sync, words, reactions and ending before export. Scene changes can resemble falls or wins.

The same workflow is available as `cuttoedit-gaming game.mp4 camera.mov --reference reel.mp4`. Repeat `--reference` for multiple examples. Your preview and decision list stay local.

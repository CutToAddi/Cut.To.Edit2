"""MCP tools for reaction footage: find the story, direct it, then review the cut before anyone sees it."""
import json
import time
import uuid

import cv2
import numpy as np

from cuttoedit import env
from cuttoedit.engine import comedy
from cuttoedit.engine import direct as dr
from cuttoedit.engine import lines
from cuttoedit.engine import reactions as rx

STORY = dict(want="what they are trying to do", obstacle="what keeps going wrong",
             turn="the moment it changes", payoff="what the viewer waits for")
QUESTIONS = dict(
    funny="Cover every effect in your mind. Is it still funny, and would a viewer send it to one person and say 'this is us'?",
    voice="Read every text aloud. Would the people on screen say it like that, or does it sound like an advert or an AI?",
    hook="Watching only the first 3 seconds, would a stranger stay, and what do they now want to know?",
    clear="Can someone who has never seen this say who wants what, and why it went wrong?",
    drag="Which shot is the least interesting? Would the video be better without it?",
    faces="At every hit, is the face on screen the one that makes it funnier? Who should it have been?",
    timing="Does each sound, zoom and text land on the hit, not before it? Is there a beat of quiet before the biggest one?",
    repeat="Does any trick, sound or framing repeat without getting bigger or shorter?",
    ending="Does it end on the best reaction, soon after the payoff, with nothing left to explain? It stops dead, no fade: does it make you want to watch again?")
SOUNDS = {s for v in comedy.FEELS.values() for s in v[3] or []} | {s for v in comedy.DESI.values() for s in v[1]}
JOURNEY = dict(
    feeling="Watching without sound, could a stranger say in one sentence what this felt like?",
    hook="Would the first 2 seconds stop a thumb? Is somebody in them, or is it one more nice view?",
    people="Do we get to know somebody, or only see places?",
    weakest="Which shot is only pretty? Would the video be better without it?",
    links="Does every cut have a reason: same shape, same colour, a look and what it sees, or a deliberate jump?",
    rhythm="Is there a real burst and a real rest, or does everything last the same?",
    moment="Is the picture on the song's biggest hit truly the best one?",
    framing="Is every face whole and every horizon calm in 9:16?",
    voice="Read every text. Would these people write that, or a travel agency?",
    ending="Does the last frame make you want to see the first one again?")
ACTIONS = {"cut_beat", "trim", "change_who", "change_hit", "change_move", "change_sound", "change_text", "change_music", "reorder", "other"}


def examples():
    return json.loads((env.PKG / "reaction_examples.json").read_text(encoding="utf-8"))


def humour():
    return json.loads((env.PKG / "comedy.json").read_text(encoding="utf-8"))


def frame(path, t):
    cap = cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0, t) * 1000)
        ok, im = cap.read()
        return im if ok else None
    finally:
        cap.release()


def sheet(server, frames, cols, width):
    """Contact sheet that keeps the footage's own shape."""
    tiles = []
    for im, label in frames:
        im = cv2.resize(im, (width, round(width * im.shape[0] / im.shape[1])), interpolation=cv2.INTER_AREA)
        im = cv2.copyMakeBorder(im, 24, 0, 0, 4, cv2.BORDER_CONSTANT)
        cv2.putText(im, label, (4, 17), cv2.FONT_HERSHEY_SIMPLEX, .42, (235, 235, 235), 1, cv2.LINE_AA)
        tiles.append(im)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    return server.Image(data=cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tobytes(), format="jpeg")


def find(server, video, start, end, limit, face_video, offset, language=None):
    path = server._resolve_file(video, server.VIDEO_EXT, "video")
    face = server._resolve_file(face_video, server.VIDEO_EXT, "face video") if face_video else None
    total = env.duration(path)
    if not 0 <= start < total or (end is not None and end <= start):
        raise ValueError("Choose a start and end inside the video")
    conf = None
    if face and offset is None:
        offset, conf = dr.sync(path, face)
        if conf < 1.3:
            raise ValueError("The two videos could not be lined up by sound. Ask when both recordings started, or for a clap, and pass offset.")
    if face:                                                  # only where both cameras were running
        start = max(start, -offset)
        end = min(end or total, total, env.duration(face) - offset)
        if end - start < 5:
            raise ValueError("These two videos do not overlap")
    rows = rx.listen(path, start, end, max(1, min(int(limit), 40)))
    drops = rx.falls(path, start, end if end is not None else total)
    said, slips = lines.clues(path, start, end if end is not None else total, rows, language)
    shots = []
    for r in rows:
        label = f"{int(r['t'] // 60)}:{r['t'] % 60:04.1f}"
        a = frame(path, r["t"] + .4)
        b = frame(face, r["t"] + .4 + offset) if face else None
        if a is None:
            continue
        if b is not None:                                     # game above, players below, as the edit will show them
            k = a.shape[1] / b.shape[1]
            b = cv2.resize(b, (a.shape[1], round(b.shape[0] * k)))
            top = max(0, (b.shape[0] - a.shape[1]) // 2)
            a = np.vstack([a, b[top:top + a.shape[1]]])
        shots.append((a, label))
    hint = None
    if language and language != "en" and not env.languages_ok():
        hint = "These words come from an English model. Offer the user the optional language model (564 MB, one time). Only if they agree: setup_cuttoedit(other_languages=True), then call this again."
    info = dict(video=str(path), **(dict(language_model=hint) if hint else {}), duration=round(total, 1), **(dict(offset=offset, sync_confidence=conf) if face else {}), moments=rows, screen_went_black=drops, funny_lines=slips, said=[f"{s['t0']:.1f} {s['say']}" + (f" ({s['script']})" if 'script' in s else '') for s in said][:80],
                examples=examples(), humour=humour(), feelings={k: v[0] for k, v in comedy.FEELS.items()}, next=(
        "Think like the editor before touching anything. 1) Look at every picture and read the examples: they show how whole Reels were built. "
        "2) Find a STORY, not loud moments: someone wants something, it goes wrong more than once, it turns. Use find_reactions again with a "
        "narrow start and end to see what led to a moment and what came right after. 3) The user may know nothing about editing: do not ask them "
        "how to edit. Choose, and offer at most two stories in one plain sentence each. 4) Read humour: what was approved, and what the same "
        "creator rejected and why. Prefer scenes where the people are loud and moving, not where the game is clever. 5) Write three different "
        "angles, each with a truth about people that a viewer recognises from their own life, and score them honestly. 6) Call cut_reaction. "
        "screen_went_black lists likely falls and restarts in a game (a scene change can look the same: check the picture). Several close "
        "together is often the story: tries that keep failing. The fall itself is just before t. "
        "Read funny_lines first: a wrong word or the line just before a laugh is often the whole joke. If the people do not speak English, "
        "call this with language, such as 'hi' for Hindi or Hinglish. Fast shouting is still misheard: when a line will go on screen, ask the user ONE short question, such as "
        "'At 5:02 it sounds like jam instead of jump. What was really said?' before you put it on screen. "
        "For each beat name what the person feels (feel): zooms, memes, sounds and music stops follow from it."))
    out = [json.dumps(info, ensure_ascii=False)]
    if shots:
        out.append(sheet(server, shots, 6, 200))
    return out


def story_check(story):
    if not isinstance(story, dict):
        raise ValueError("Give the story first: " + "; ".join(f"{k} = {v}" for k, v in STORY.items()))
    return [f"story.{k} is missing: {v}" for k, v in STORY.items() if len(str(story.get(k, "")).strip()) < 8]


def pixels(crop, path):
    if not crop:
        return None
    w, h, x, y = map(int, crop.split(":"))
    cap = cv2.VideoCapture(str(path))
    W, H = cap.get(3), cap.get(4)
    cap.release()
    if x + w > W or y + h > H or not w or not h:
        raise ValueError(f"crop {crop} is outside the {W:.0f}x{H:.0f} picture")
    return [x / W, y / H, w / W, h / H]


def build(server, video, story, angles, beats, song, song_hit, song_start, face_video, offset, scene_crop, face_crop, audio, pace, cold_open, dry_run, memes="auto"):
    problems = story_check(story)
    angle, weak = comedy.choose(angles)
    problems += weak
    have = env.sfx_names()
    taste = ("indian" if lines.SPOKEN.get(str(scene)) == "hi" else "global") if memes == "auto" else memes
    beats, felt = comedy.feel(beats, have, {n: env.duration(env.sfx_path(n)) for n in have & SOUNDS}, taste, rx.pictures()) if isinstance(beats, list) else (beats, [])
    scene = server._resolve_file(video, server.VIDEO_EXT, "video")
    face = server._resolve_file(face_video, server.VIDEO_EXT, "face video") if face_video else None
    clean, more, notes = rx.check(beats, env.duration(scene))
    problems += more
    notes += comedy.captions(clean)
    if angle and not any(b["text"] for b in clean[:2]):       # the idea has to be on screen, or nobody knows it
        clean[0]["text"] = str(angle["line"]).strip()[:90]
    if problems:
        return json.dumps(dict(status="decide_again", problems=problems, notes=notes), ensure_ascii=False)
    mid = sorted(b["start"] for b in clean)[len(clean) // 2]
    if face and offset is None:
        offset, conf = dr.sync(scene, face, mid)
        if conf < 1.3:
            raise ValueError("The two videos could not be lined up by sound. Pass offset.")
    offset = offset or 0
    lo, hi = min(b["start"] for b in clean), max(b["end"] for b in clean)
    level, _ = rx.features(face if audio == "face" and face else scene, lo + (offset if audio == "face" and face else 0), hi + .2 + (offset if audio == "face" and face else 0))
    if hi - lo <= 600:                                        # did the cut lose the line everybody laughed at?
        notes += lines.missed(lines.recall(scene, max(0, lo - 3), min(env.duration(scene), hi + 4)), clean)
    for i, b in enumerate(clean, 1):
        if b["feel"] == "wrong_word" and not b["text"]: notes.append(f"Beat {i}: feel is wrong_word, but the word is not on screen. Add it as text.")
    persons, ratio = [], 9 / 16
    cam = face or scene
    if env.FACE_MODEL.is_file():
        from cuttoedit.engine import composition
        persons, ratio = dr.people(cam, [(b["start"] + (offset if face else 0), b["end"] + (offset if face else 0)) for b in clean], composition.detector())
        if face:
            persons = [{t - offset: v for t, v in p.items()} for p in persons]
    if not persons:
        notes.append("No faces were found, so there are no close-ups. Use footage where the players' faces are visible.")
    ss = dr.shots(clean, level, lo, persons, ratio, bool(face), pace, pixels(face_crop, cam), cold_open)
    total = dr.lay(clean, ss)
    cues, track = None, None
    if song:
        from cuttoedit.engine import beatmap
        track = server._resolve_file(song, {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}, "song")
        m = beatmap.analyse(track)
        if song_hit is None:
            song_hit = m.get("drop") if m.get("drop") is not None else (m.get("accents") or [None])[0]
            notes.append(f"Song moment measured at {song_hit} s. Pass song_hit for a chorus or lyric that comments on the story.")
        cues = rx.song_cues(clean, song_hit, song_start)
        if cues and ss[0].get("teaser"):                      # the song starts with the story, after the cold open
            cues = [(max(a, clean[0]["t0"]), z, s) for a, z, s in cues]
        dr.on_beat(ss, cues, m["beats"])
        for b, i in ((b, i) for i, b in enumerate(clean)):    # picture changes moved a little; hits did not
            mine = [s for s in ss if s["beat"] == i and not s.get("teaser")]
            b["t0"], b["t1"] = mine[0]["t0"], mine[-1]["t1"]
    teaser = sum(s["t1"] - s["t0"] for s in ss if s.get("teaser"))
    plan = rx.plan(clean, have, None, bool(face), teaser, lambda t0, t1, w, h, text, big: dr.clear_spot(ss, persons, t0, t1, w, h, bool(face), text, big),
                   lambda t0, t1, w, h: dr.text_height(ss, persons, t0, t1, w, h, bool(face)))
    rhythm = dr.measure(ss, plan["sfx"], [o["t0"] + .3 for o in plan["overlays"]])
    win = next((b["h"] for b in reversed(clean) if b["job"] == "payoff"), None)
    if win is not None and total - win > 3:
        notes.append(f"The video runs {total - win:.1f} s after the win. Cut to the one best look and leave.")
    for b in clean:
        if b["meme"] and (rx.MEMES / "sprites.json").exists() and b["sound"] in (None, "none") and not rx.own_sound(b["meme"], have):
            notes.append(f"The meme '{b['meme']}' has no sound of its own here. Give that beat a sound, or it will feel empty.")
    if pace == "fast" and rhythm["cuts_per_10s"] < 3.5:
        notes.append("This will feel slow. Choose shorter stretches with more happening, or more tries.")
    report = dict(angle=angle["truth"], feelings=felt, length_s=round(total, 2), rhythm=rhythm, notes=notes, sounds=[(s["t"], s["type"]) for s in plan["sfx"]],
                  song=[dict(at=round(a, 2), until=round(z, 2), song_second=round(s, 2)) for a, z, s in cues or []],
                  shots=[f"{s['t0']:.1f}-{s['t1']:.1f} beat {s['beat'] + 1} {'cold open ' if s.get('teaser') else ''}{s['view']}"
                         + ("" if s["who"] is None or not s["view"].endswith("close") else f" {['left', 'right'][min(1, s['who'])] if len(persons) > 1 else ''}") for s in ss])
    if dry_run:
        return json.dumps(dict(status="checked", **report), ensure_ascii=False)
    pid = uuid.uuid4().hex[:8]
    d = env.PROJECTS / pid
    d.mkdir(parents=True)
    swap = dr.best_mic(clean, scene, face, offset) if face and audio == "scene" else set()
    if swap:
        notes.append(f"Beats {[i + 1 for i in sorted(swap)]} use the face camera's sound: the main microphone missed the reaction.")
    dr.cut(ss, scene, d / "cut.mp4", face, offset, pixels(scene_crop, scene), audio, swap)
    gains = dr.balance(d / "cut.mp4", [(b["t0"], b["t1"]) for b in clean])
    quiet = [i + 1 for i, g in enumerate(gains) if g >= 14]
    if quiet:
        notes.append(f"Beats {quiet}: almost no voice was recorded there. If someone is laughing or talking, try audio='face', or let the picture carry it.")
    if cues:
        rx.music(track, cues, total, d / "reaction_music.wav", [(b["t0"], b["t1"]) for b in clean if b["hold"] or b["meme"] or b["sound"] == "none"])
        plan.update(music_file=str(d / "reaction_music.wav"), music_vol=1.0)
    (d / "words.json").write_text("[]")
    (d / "meta.json").write_text(json.dumps(dict(source=str(scene), clips=[str(scene)] + ([str(face)] if face else []),
                                                 duration=round(total, 2), width=rx.W, height=rx.H, removed_pause_s=0, words=0)))
    (d / "reaction.json").write_text(json.dumps(dict(story=story, angle=angle, beats=clean, shots=ss, rhythm=rhythm, notes=notes), ensure_ascii=False, default=float))
    (d / "choices.json").write_text(json.dumps(dict(style="reaction", font="template", colors=[], media="none", extras="none",
                                                    music="own song" if cues else "none", plan_at=time.time(), reaction_review="open")))
    server._plan_arg(d, plan, "reaction decisions")
    return json.dumps(dict(status="cut", project_id=pid, **report, next=(
        "Do not show this yet. Call review_reaction(project_id), look at every frame as a viewer who does not know these people, and be hard on it.")), ensure_ascii=False)


def review(server, pid, findings):
    d, meta = server._project(pid)
    f = d / "reaction.json"
    if not f.exists():
        raise ValueError("This project was not made with cut_reaction or cut_journey")
    J = json.loads(f.read_text())
    questions = JOURNEY if J.get("kind") == "journey" else QUESTIONS; tool = "cut_journey" if J.get("kind") == "journey" else "cut_reaction"
    if findings is None:
        plan, _ = server._plan_arg(d, None)
        p, _ = server._prepare_plan(plan, [], d)
        pp = d / "plan_review.json"
        pp.write_text(json.dumps(p))
        times = []
        for s in J["shots"]:                                  # one frame per shot, on its strongest moment
            b = J["beats"][s["beat"]]
            t = b["h"] + .45 if not s.get("teaser") and s["t0"] <= b["h"] + .45 < s["t1"] else (s["t0"] + s["t1"]) / 2
            times.append(round(min(t, meta["duration"] - .05), 2))
        out = d / "review"
        server.shutil.rmtree(out, ignore_errors=True)
        pick = times if len(times) <= 40 else [times[i] for i in np.linspace(0, len(times) - 1, 40).astype(int)]
        server._run("compose", d / "cut.mp4", pp, out, env_extra={"CUTTOEDIT_STILLS": ",".join(map(str, pick))})
        ims = [(im, f"{t:.1f}s") for q, t in zip(sorted(out.glob("still_*.png")), sorted(pick)) if (im := cv2.imread(str(q))) is not None]
        info = dict(story=J["story"], angle=J.get("angle"), rhythm=J["rhythm"], notes=J["notes"],
                    beats=[dict(beat=i + 1, at=f"{b['t0']:.1f}-{b['t1']:.1f}", hit=round(b["h"], 1), job=b["job"], tension=b["tension"], why=b["why"]) for i, b in enumerate(J["beats"])],
                    questions=questions, next=(
            "Answer every question honestly from the pictures. Then either fix it and call " + tool + " again, or call "
            "review_reaction(project_id, findings=[{question, answer, beat, action}]) with one row per question. action is 'keep' or one of: "
            + ", ".join(sorted(ACTIONS)) + ". Most first cuts need one or two fixes. Only a cut where everything is 'keep' can be shown and rendered."))
        return [json.dumps(info, ensure_ascii=False), sheet(server, ims, 8, 170)]
    if not isinstance(findings, list) or any(not isinstance(x, dict) for x in findings):
        raise ValueError("findings must be a list of rows")
    seen = {x.get("question") for x in findings}
    missing = [q for q in questions if q not in seen or any(x.get("question") == q and len(str(x.get("answer", "")).strip()) < 12 for x in findings)]
    if missing:
        return [json.dumps(dict(status="answer_first", missing={q: questions[q] for q in missing}))]
    bad = [x for x in findings if x.get("action") not in ACTIONS | {"keep"}]
    if bad:
        raise ValueError("action must be keep or one of " + ", ".join(sorted(ACTIONS)))
    fixes = [x for x in findings if x["action"] != "keep"]
    J["review"] = findings
    f.write_text(json.dumps(J, ensure_ascii=False))
    c = json.loads((d / "choices.json").read_text())
    c["reaction_review"] = "open" if fixes else "passed"
    (d / "choices.json").write_text(json.dumps(c))
    if fixes:
        return [json.dumps(dict(status="fix_and_recut", fixes=fixes, next=f"Change that, call {tool} again, then review the new cut."), ensure_ascii=False)]
    return [json.dumps(dict(status="passed", next="Call storyboard(project_id), show it in plain words, and render after their OK."))]


def register(server):
    @server.mcp.tool()
    def find_reactions(video: str, start: float = 0, end: float | None = None, limit: int = 24, face_video: str | None = None,
                       offset: float | None = None, language: str | None = None):
        """Start here for raw gaming, couple, friends or vlog footage (hours are fine). Returns loud, laugh-like and suddenly quiet
        moments with pictures, plus finished Reels taken apart shot by shot. face_video = a second camera on the players; the two are
        lined up by their sound. language = what they speak, "hi" for Hindi or Hinglish (needs the optional model). Call again on a narrow start and end to study what led to a moment. May return a pending task_id."""
        return server._bounded("listening for reactions", find, server, video, start, end, limit, face_video, offset, language)

    @server.mcp.tool()
    def cut_reaction(video: str, story: dict, angles: list[dict], beats: list[dict], song: str | None = None, song_hit: float | None = None,
                     song_start: float = 0, face_video: str | None = None, offset: float | None = None,
                     scene_crop: str | None = None, face_crop: str | None = None, audio: str = "scene", pace: str = "fast",
                     cold_open: bool = True, dry_run: bool = False, memes: str = "auto"):
        """Direct and cut a reaction video. You decide the story; the camera changes, close-ups, dead-time cuts, cold open, sounds and
        song timing follow from it.
        story: {"want", "obstacle", "turn", "payoff"}, one plain sentence each.
        angles: at least 3 different ideas, best one is used: {"truth": "the one giving advice is the one who fails", "line": "POV: ...",
        "scores": {"relatable": 4, "clear": 5, "faces": 4, "grows": 4, "bare": 4}}. truth is about people, never about the game.
        beats, in story order: {"start": 61.2, "end": 65.0, "hit": 63.4, "job": "fail", "tension": 7, "who": "left",
        "happens": "she misses the last jump", "why": "she was sure of it", "text": "*NOOO*"}. Times are seconds in video; hit is the exact
        moment it lands. job: hook, setup, try, fail, reaction, payoff, breather. tension 0-10 sets how fast the shots change and must peak
        at the payoff. who: left, right or both = the face that makes this moment; leave out to follow whoever is livelier.
        feel: what that person feels; it picks the zoom, meme, sound and music stop, so prefer it to setting them by hand: disappointed,
        overconfident, again, disaster, shocked, fed_up, laughing_at, laughing_together, betrayed, awkward, blank, smug, confused, trouble_coming (just before the fail), wrong_word (put the word in text as it sounded), angry, nervous, proud, relieved.
        Set by hand only to override. move: none, crash_zoom (the face changes), push_in (it dawns on them), slow_motion (a look or a last run), wasted (best fail, once).
        hold=true leaves a great line or laugh uncut. Optional: speed, sound (name or "none"), music auto/on/off, color red/blue/green,
        memes: "indian" for people who speak Hindi or Hinglish or an Indian audience, "global" otherwise; auto follows the language heard.
        meme (laughing-dog, dancing-cat, boxing-cat, and Indian ones: akshay-laugh, bhai-kya-kar-raha-hai, control-uday, gadbad-hai,
        kehna-kya-chahte-ho, baburao-shock, maza-aayega, sarak-udhar, utha-le-re-baba; its own sound plays with it, even when sound is "none").
        song_hit = second of the song that must land on the payoff. pace: fast or calm. Crops are "w:h:x:y" in pixels.
        Then call review_reaction. May return a pending task_id."""
        if audio not in ("scene", "face") or pace not in dr.PACE:
            raise ValueError("audio must be scene or face; pace must be fast or calm")
        if memes not in ("auto", "indian", "global"):
            raise ValueError("memes must be auto, indian or global")
        for crop in (scene_crop, face_crop):
            if crop and (crop.count(":") != 3 or not all(p.isdigit() for p in crop.split(":"))):
                raise ValueError('Crops look like "940:888:110:882"')
        return server._bounded("directing the cut", build, server, video, story, angles, beats, song, song_hit, song_start, face_video,
                               offset, scene_crop, face_crop, audio, pace, cold_open, dry_run, memes)

    @server.mcp.tool()
    def review_reaction(project_id: str, findings: list[dict] | None = None):
        """Watch your own cut before the user does. Without findings: one finished frame per shot, the rhythm, and the questions an editor
        asks. With findings: your honest answers; anything that is not 'keep' sends the cut back. Required before rendering."""
        return server._bounded("reviewing the cut", review, server, project_id, findings)

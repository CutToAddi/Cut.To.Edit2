"""MCP tools for reaction footage: find the moments, then cut from reasoned decisions."""
import json
import time
import uuid

import cv2

from cuttoedit import director, env
from cuttoedit.engine import reactions as rx


def frame(path, t):
    cap = cv2.VideoCapture(str(path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, im = cap.read()
        return im if ok else None
    finally:
        cap.release()


def examples():
    return json.loads((env.PKG / "reaction_examples.json").read_text(encoding="utf-8"))


def find(server, video, start, end, limit):
    path = server._resolve_file(video, server.VIDEO_EXT, "video")
    total = env.duration(path)
    if not 0 <= start < total or (end is not None and end <= start):
        raise ValueError("Choose a start and end inside the video")
    rows = rx.listen(path, start, end, max(1, min(int(limit), 40)))
    shots = [(im, f"{int(r['t'] // 60)}:{r['t'] % 60:04.1f}") for r in rows
             if (im := frame(path, min(total - .1, r["t"] + .4))) is not None]
    tiles = []
    for im, label in shots:                       # keep wide footage readable inside the 9:16 tiles
        h, w = im.shape[:2]
        side = max(0, (round(w * 16 / 9) - h) // 2)
        tiles.append((cv2.copyMakeBorder(im, side, side, 0, 0, cv2.BORDER_CONSTANT) if side else im, label))
    info = dict(video=str(path), duration=round(total, 1), moments=rows, examples=examples(), next=(
        "These are clues, not verdicts. Look at the pictures, ask the user what they remember as funny and the exact words, "
        "choose one situation, then call cut_reaction with one decision per beat. Read 'Reaction editing' in get_playbook."))
    out = [json.dumps(info, ensure_ascii=False)]
    if tiles:
        out.append(director.sheet(server, tiles, 6, 180))
    return out


def pane(im, size, crop):
    """The picture exactly as the cut shows it: cropped, then filled into its part of the screen."""
    if crop:
        w, h, x, y = map(int, crop.split(":"))
        im = im[y:y + h, x:x + w]
    k = max(size[0] / im.shape[1], size[1] / im.shape[0])
    im = cv2.resize(im, None, fx=k, fy=k)
    y, x = (im.shape[0] - size[1]) // 2, (im.shape[1] - size[0]) // 2
    return im[y:y + size[1], x:x + size[0]]


def nearest(faces, at):
    """The face closest to where the editor pointed; without a pointer, the largest. Nothing near: keep the pointer."""
    if not faces:
        return at
    if at is None:
        return list(max(faces, key=lambda f: f[2])[:2])
    x, y, _ = min(faces, key=lambda f: (f[0] - at[0]) ** 2 + (f[1] - at[1]) ** 2)
    return [x, y] if abs(x - at[0]) < .25 else at


def aim(beats, scene, face, offset, crop):
    """Lock face zooms onto a real face at the hit, so nobody loses the top of their head."""
    todo = [b for b in beats if b["look"] == "face" and b["move"] != "none"]
    if not todo or not env.FACE_MODEL.is_file():
        return
    from cuttoedit.engine import composition
    model = composition.detector()
    size = (rx.W, rx.H - rx.TOP) if face else (rx.W, rx.H)
    for b in todo:
        im = frame(face or scene, b["hit"] + (offset if face else 0) + .2)
        if im is None:
            continue
        im = pane(im, size, crop)
        h, w = im.shape[:2]
        small = cv2.resize(im, None, fx=.5, fy=.5)
        model.setInputSize(small.shape[1::-1])
        found = model.detect(small)[1]
        faces = [((f[0] + f[2] / 2) * 2 / w, (f[1] + f[3] / 2) * 2 / h, f[2] * 2 / w) for f in map(lambda r: r.astype(float), found if found is not None else [])]
        b["at"] = nearest(faces, b["at"])


def build(server, video, beats, song, song_hit, song_start, face_video, offset, scene_crop, face_crop, audio, dry_run):
    scene = server._resolve_file(video, server.VIDEO_EXT, "video")
    face = server._resolve_file(face_video, server.VIDEO_EXT, "face video") if face_video else None
    clean, problems, notes = rx.check(beats, env.duration(scene))
    if problems:
        return json.dumps(dict(status="decide_again", problems=problems, notes=notes), ensure_ascii=False)
    sfx = {p.stem for p in server.env.SFX.glob("*.wav")}
    sounds = rx.pick_sounds(clean, sfx)
    cues = None
    if song:
        track = server._resolve_file(song, {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}, "song")
        if song_hit is None:
            from cuttoedit.engine import beatmap
            m = beatmap.analyse(track)
            song_hit = m.get("drop")
            if song_hit is None and m.get("accents"):
                song_hit = m["accents"][0]
            notes.append(f"Song moment measured at {song_hit} s. Pass song_hit for a chorus or lyric you prefer.")
        cues = rx.song_cues(clean, song_hit, song_start)
    table = [dict(beat=i + 1, at=round(b["t0"], 2), hit=round(b["h"], 2), job=b["job"], move=b["move"], why=b["why"])
             for i, b in enumerate(clean)]
    report = dict(length_s=round(clean[-1]["t1"], 2), notes=notes, decisions=table, sounds=sounds,
                  song=[dict(at=round(a, 2), until=round(z, 2), song_second=round(s, 2)) for a, z, s in cues or []])
    if dry_run:
        return json.dumps(dict(status="checked", **report), ensure_ascii=False)
    aim(clean, scene, face, offset, face_crop if face else scene_crop)
    pid = uuid.uuid4().hex[:8]
    d = env.PROJECTS / pid
    d.mkdir(parents=True)
    length = rx.cut(clean, scene, d / "cut.mp4", face, offset, scene_crop, face_crop, audio)
    track_file = None
    if cues:
        track_file = d / "reaction_music.wav"
        rx.music(track, cues, length, track_file)
    (d / "words.json").write_text("[]")
    (d / "meta.json").write_text(json.dumps(dict(source=str(scene), clips=[str(scene)] + ([str(face)] if face else []),
                                                 duration=round(length, 2), width=rx.W, height=rx.H, removed_pause_s=0, words=0)))
    (d / "decisions.json").write_text(json.dumps(clean, ensure_ascii=False, indent=1))
    (d / "choices.json").write_text(json.dumps(dict(style="reaction", font="template", colors=[], media="none", extras="none",
                                                    music="own song" if cues else "none", plan_at=time.time())))
    server._plan_arg(d, rx.plan(clean, sfx, track_file, bool(face)), "reaction decisions")
    return json.dumps(dict(status="ready", project_id=pid, **report, next=(
        "Call storyboard(project_id) and show it with one line per beat. Collect all feedback before changing anything. "
        "For new cuts or times call cut_reaction again; for text or sound use edit_plan. Render only after their OK.")), ensure_ascii=False)


def register(server):
    @server.mcp.tool()
    def find_reactions(video: str, start: float = 0, end: float | None = None, limit: int = 24):
        """Listen to raw gaming, couple, friends or vlog footage (hours are fine) and return loud, laugh-like and suddenly
        quiet moments with a picture of each, plus example editing decisions. Clues only: you judge what is funny.
        May return a pending task_id: then call check_task."""
        return server._bounded("listening for reactions", find, server, video, start, end, limit)

    @server.mcp.tool()
    def cut_reaction(video: str, beats: list[dict], song: str | None = None, song_hit: float | None = None,
                     song_start: float = 0, face_video: str | None = None, offset: float = 0,
                     scene_crop: str | None = None, face_crop: str | None = None, audio: str = "scene", dry_run: bool = False):
        """Cut reaction footage from your decisions and create a project ready for storyboard.
        One beat: {"start": 61.2, "end": 65.0, "hit": 63.4, "job": "fail", "happens": "she misses the last jump",
        "move": "none", "why": "she was sure of it", "look": "face", "at": [0.7, 0.4], "text": "*NOOO*"}.
        Times are seconds in video. job: hook, setup, try, fail, reaction, payoff, breather. move: none, crash_zoom, push_in,
        slow_motion, wasted. Optional: speed 0.25-2, zoom 1-2.8, sound (a name or "none"), music auto/on/off, color red/blue/green.
        at = where the zoom aims, 0 to 1 inside that picture; with look=face it locks onto the nearest face. The song stops on every fail and its song_hit second lands on the
        payoff. face_video goes below the scene; offset = seconds it started before the scene video. Crops are "w:h:x:y".
        audio: scene or face. dry_run checks the decisions without cutting. May return a pending task_id."""
        if audio not in ("scene", "face"):
            raise ValueError("audio must be scene or face")
        for crop in (scene_crop, face_crop):
            if crop and not all(p.isdigit() for p in crop.split(":")) or crop and crop.count(":") != 3:
                raise ValueError('Crops look like "940:888:110:882"')
        return server._bounded("cutting reactions", build, server, video, beats, song, song_hit, song_start, face_video,
                               offset, scene_crop, face_crop, audio, dry_run)

"""The travel side of the brain: trips, days out, recaps, any set of clips that share a feeling.
The AI decides what the trip felt like and what every shot is for. This file turns that into lengths, music timing and framing.
Measured in eight travel films: long and short shots are mixed, very short ones come in groups, and only the moments that matter
sit on the beat (cutting everything on the beat is what makes a montage feel automatic)."""
import math
import re
from pathlib import Path

import cv2
import numpy as np

from cuttoedit import env
from cuttoedit.engine import direct as dr
from cuttoedit.engine import reactions as rx

JOBS = dict(place="where we are", person="somebody, small in the place or a face", detail="hands, food, a sign, a texture",
            movement="running, driving, water, a window going past", breath="a still, quiet picture")
PACE = dict(flash=.26, short=.8, normal=1.25, hold=2.2)
OPENINGS = dict(quiet="one calm picture, then a burst", mystery="dark or very close: the place is shown later", hello="somebody looks at us")
ENDINGS = dict(faces="fast faces between places, then one person alone", object="one thing that holds the whole trip", circle="the first picture again, now it means something",
               look="somebody looking at it all")
SCORES = dict(feeling="can you feel it in one sentence, without naming a place?", people="are there people we want to be with?",
              pictures="do these clips really show it, or is it only a nice idea?", surprise="would a friend who saw the photos still be surprised?",
              ending="is there a last picture that makes us want to see the first one again?")
STALE = re.compile(r"wander ?lust|not all who|take only|travel is the only|life is (short|a journey)|adventure awaits|good vibes|paradise|bucket ?list|making memories|catch flights|lost in|find yourself", re.I)


# ------------------------------------------------------------------ looking
def jumps(frames):
    """Positions where a hard cut sits inside footage that was already edited."""
    h = [cv2.normalize(cv2.calcHist([cv2.cvtColor(f, cv2.COLOR_BGR2HSV)], [0, 1], None, [12, 6], [0, 180, 0, 256]), None, 1, 0, cv2.NORM_L1) for f in frames]
    d = np.array([cv2.compareHist(a, b, cv2.HISTCMP_BHATTACHARYYA) for a, b in zip(h, h[1:])]); usual = float(np.median(d)) if len(d) else 0
    g = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (24, 42), interpolation=cv2.INTER_AREA).astype(float) for f in frames]      # same colours, another picture
    far = np.array([np.abs(a - b).mean() for a, b in zip(g, g[1:])]); like = np.array([np.corrcoef(a.ravel() + 1e-6 * np.arange(a.size), b.ravel() + 1e-6 * np.arange(b.size))[0, 1] for a, b in zip(g, g[1:])])
    near = lambda i: float(np.median(np.r_[far[max(0, i - 4):i], far[i + 1:i + 5], 0]))
    return [i + 1 for i, x in enumerate(d) if (x > .42 and x > usual * 2.5) or (far[i] > 32 and like[i] < .45 and x > .2 and far[i] > 1.8 * near(i))]


def look(path, detector=None, most=5):
    """Measure one clip and offer its usable stretches: {start, end, kind, sharp, moving, faces, face_size, light, colour}."""
    cap = cv2.VideoCapture(str(path)); wide = cap.get(3) > cap.get(4); cap.release(); dur = env.duration(path); step = 5 if dur <= 90 else 2
    fr, _ = dr.small(path, 0, min(dur, 600), step, 320)
    if not len(fr): return dict(clip=str(path), seconds=round(dur, 1), wide=wide, stretches=[])
    g = [cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) for im in fr]; sharp = np.array([cv2.Laplacian(x, cv2.CV_64F).var() for x in g]); light = np.array([x.mean() for x in g])
    move = np.r_[0, [float(np.abs(a.astype(np.int16) - b).mean()) for a, b in zip(g, g[1:])]]; shift = [(0, 0)]
    for a, b in zip(g, g[1:]): shift.append(cv2.phaseCorrelate(np.float32(cv2.resize(a, (96, 96))), np.float32(cv2.resize(b, (96, 96))))[0])
    shift = np.array(shift); shake = np.hypot(*np.diff(shift, axis=0, prepend=shift[:1]).T); faces = []
    for im in fr:
        f = None
        if detector is not None: h, w = im.shape[:2]; detector.setInputSize((w, h)); f = detector.detect(im)[1]
        f = [r for r in (f if f is not None else []) if r[-1] > .7]; faces.append((len(f), max((r[3] / im.shape[0] for r in f), default=0)))
    faces = np.array(faces, float); q = sharp / max(1e-6, np.percentile(sharp, 80)); n = max(2, round(1.2 * step)); rows = []
    for i in range(0, max(1, len(fr) - n + 1), max(1, n // 2)):
        s = slice(i, i + n); size = float(faces[s, 1].max()); m = float(np.median(move[s]))
        steady = 1 / (1 + float(np.median(shake[s])) * 1.5); dark = float(light[s].mean()) < 18
        score = float(np.median(np.minimum(q[s], 1.3))) * steady * (.4 if dark else 1) + min(.5, size * 1.5) + min(.4, m / 25)
        hsv = cv2.cvtColor(fr[min(len(fr) - 1, i + n // 2)], cv2.COLOR_BGR2HSV).reshape(-1, 3); c = hsv[(hsv[:, 1] > 80) & (hsv[:, 2] > 60)]
        hue = "" if len(c) < len(hsv) * .12 else ["red", "orange", "yellow", "green", "green", "teal", "blue", "blue", "purple", "pink", "red", "red"][int(np.bincount(c[:, 0] // 15, minlength=12).argmax())]
        rows.append(dict(start=round(i / step, 2), end=round(min(dur, (i + n) / step), 2), score=round(score, 2), faces=int(round(float(np.median(faces[s, 0])))), face_size=round(size, 2),
                         moving="a lot" if m > 14 else "some" if m > 5 else "still", light="dark" if light[s].mean() < 55 else "bright" if light[s].mean() > 165 else "", colour=hue))
    inside = [i / step for i in jumps(fr)]; rows = [r for r in rows if not any(r["start"] < c < r["end"] - .02 for c in inside)] or rows; pick = []
    for r in sorted(rows, key=lambda r: -r["score"]):
        if all(r["end"] <= p["start"] + .1 or r["start"] >= p["end"] - .1 for p in pick): pick.append(r)
        if len(pick) >= most: break
    return dict(clip=str(path), seconds=round(dur, 1), wide=wide, **(dict(already_cut_at=[round(c, 1) for c in inside][:20]) if inside else {}), stretches=sorted(pick, key=lambda r: r["start"]))


# ------------------------------------------------------------------ deciding
def check(shots, lengths, feeling, opening, ending, most=80):
    """-> (clean shots, problems, notes). Problems send it back; notes are questions for the editor."""
    if not isinstance(shots, list) or not 5 <= len(shots) <= most: raise ValueError(f"Give 5 to {most} shots")
    bad, notes, out = [], [], []
    if len(str(feeling or "").split()) < 3: bad.append("Say what this felt like in one sentence. Everything that does not help it is cut.")
    if opening not in OPENINGS: bad.append("opening must be one of: " + "; ".join(f"{k} = {v}" for k, v in OPENINGS.items()))
    if ending not in ENDINGS: bad.append("ending must be one of: " + "; ".join(f"{k} = {v}" for k, v in ENDINGS.items()))
    for i, s in enumerate(shots, 1):
        if not isinstance(s, dict): raise ValueError(f"shot {i} must be an object")
        c = s.get("clip")
        if c not in lengths: raise ValueError(f"shot {i}: clip must be one of the clips you gave")
        a = rx._num(s.get("start"), f"shot {i} start", 0, max(0, lengths[c] - .1)); job, pace = s.get("job"), s.get("pace", "normal")
        if job not in JOBS: raise ValueError(f"shot {i}: job must be one of " + "; ".join(f"{k} = {v}" for k, v in JOBS.items()))
        if pace not in PACE: raise ValueError(f"shot {i}: pace must be one of {', '.join(PACE)}")
        if len(str(s.get("why", "")).strip()) < 6: bad.append(f"shot {i}: why is it here? What does it add to the feeling, or how does it link to the shot before?")
        speed = rx._num(s.get("speed", 1), f"shot {i} speed", .25, 3); focus = s.get("focus")
        if focus is not None:
            if not isinstance(focus, (list, tuple)) or len(focus) != 2: raise ValueError(f"shot {i}: focus must be [x, y] from 0 to 1")
            focus = [rx._num(v, f"shot {i} focus", 0, 1) for v in focus]
        out.append(dict(clip=c, start=a, job=job, pace=pace, speed=speed, moment=bool(s.get("moment")), sound=bool(s.get("sound")), focus=focus, text=str(s.get("text") or "").strip()[:60], why=str(s.get("why", ""))))
    jobs = [s["job"] for s in out]; n = len(out)
    if sum(s["moment"] for s in out) != 1: bad.append("Mark exactly one shot as moment: the picture the whole video is waiting for. The biggest hit of the song lands on it.")
    elif [s["moment"] for s in out].index(True) < n * .35: notes.append("The moment comes early. What is left to wait for after it?")
    if "person" not in jobs: bad.append("There is nobody in it. Without a person this is stock footage. Find one, even small in the picture.")
    if len({s["pace"] for s in out}) < 3: bad.append("Every shot has a similar length. Mix hold, normal, short and a group of flash.")
    if not any(s["pace"] == "hold" for s in out[:2]) and opening != "hello": notes.append("The opening is not calm. A burst only feels fast after something slow.")
    i = 0
    while i < n:
        j = i
        while j < n and out[j]["pace"] == "flash": j += 1
        if 0 < j - i < 3: notes.append(f"Shot {i + 1}: a flash on its own looks like a mistake. Use 3 to 6 together, or make it short.")
        if j - i > 7: notes.append(f"Shots {i + 1}-{j}: {j - i} flashes in a row. After 6 nobody sees them.")
        if j > i and j < n and out[j]["pace"] == "short": notes.append(f"Shot {j + 1}: rest after the burst, best on a face.")
        i = max(j, i + 1)
    for i in range(n - 2):
        if jobs[i] == jobs[i + 1] == jobs[i + 2] and jobs[i] in ("place", "breath") and out[i + 1]["pace"] != "flash": notes.append(f"Shots {i + 1}-{i + 3} are all {jobs[i]}. Give a person or a detail."); break
    same = [i + 1 for i in range(n - 1) if out[i]["clip"] == out[i + 1]["clip"] and abs(out[i + 1]["start"] - out[i]["start"]) < PACE[out[i]["pace"]] * 2 + .6]
    if same: notes.append(f"Shot {same[0]} and the next are the same picture twice. Go somewhere else in between, or take a very different moment.")
    if ending == "circle" and out[-1]["clip"] not in {s["clip"] for s in out[:2]}: notes.append("A circle ends on the opening clip. The last shot comes from another one.")
    if ending == "look" and jobs[-1] != "person": notes.append("The ending should be somebody looking at it all.")
    texts = [s["text"] for s in out if s["text"]]
    if len(texts) > 3: notes.append(f"{len(texts)} texts. A title and maybe one more. The pictures do the talking.")
    for t in texts:
        if STALE.search(t): bad.append(f"'{t}' is on a thousand travel posts. Use the name of the place, a date, or words somebody said.")
        if len(t.split()) > 6: notes.append(f"'{t}' is long. One to four words.")
    if sum(s["speed"] < .8 for s in out) > max(2, n * .25): notes.append("A lot of slow motion. Keep it for one or two pictures.")
    return out, bad, notes


def lay(shots, lengths, beats=(), hit=None, pace=PACE):
    """Give every shot its length and place (t0, t1, end). Only the moment and the start and end of each burst sit on the beat.
    -> (length, second of the song at 0). hit = the second of the song that must land on the moment."""
    wave = (1.0, .86, 1.12, .93, 1.07); d = []; grid = np.asarray(beats, float); gap = float(np.median(np.diff(grid))) if len(grid) > 2 else 0
    for i, s in enumerate(shots):
        x = pace[s["pace"]] * wave[i % 5]
        if i == 0 and s["pace"] == "hold" and pace is PACE: x = 1.5
        if s["moment"]: x = max(x, 1.7)
        if i == len(shots) - 1: x = max(x, 1.6)
        s["room"] = (lengths[s["clip"]] - s["start"]) / s["speed"]; d.append(max(.2, min(x, s["room"])))
    m = next(i for i, s in enumerate(shots) if s["moment"]); offset = 0.0
    if hit is not None: offset = hit - sum(d[:m])
    if gap:
        flash = [s["pace"] == "flash" for s in shots]
        key = sorted({m} | {i for i in range(1, len(shots)) if flash[i] != flash[i - 1]}); near = lambda t: float(grid[int(np.abs(grid - t).argmin())])
        want = {m: hit if hit is not None else near(offset + sum(d[:m])) - offset}
        if hit is not None: want[m] = hit - offset
        for i in key:
            t = sum(d[:i]); b = near(offset + t) - offset
            if i != m and abs(b - t) <= gap * .55: want[i] = b
        last_i, last_t = 0, 0.0
        for i in sorted(want):                                # stretch or squeeze the shots between two key cuts, never beyond what the clip has
            part = d[last_i:i]; k = (want[i] - last_t) / max(.05, sum(part))
            if part and .72 <= k <= 1.35 and all(x * k <= shots[last_i + j]["room"] + .02 for j, x in enumerate(part)): d[last_i:i] = [x * k for x in part]
            last_i, last_t = i, sum(d[:i])
        if hit is not None: offset = hit - sum(d[:m])
    frame = lambda x: math.floor(x * rx.FPS + .5) / rx.FPS; t = 0.0
    for s, x in zip(shots, d): s["t0"] = frame(t); t += x; s["t1"] = frame(t); s["end"] = round(s["start"] + (s["t1"] - s["t0"]) * s["speed"], 3)
    return frame(t), offset


def frame_up(s, persons, ratio, moving):
    """A 9:16 window for this shot, on the faces when there are some, and a slow push when the picture is still."""
    target = rx.W / rx.H; ps = [dr.where(p, s["start"], s["end"]) for p in persons]
    if s["focus"]: r = dr.rect(*s["focus"], 1, ratio, target)
    elif ps:
        l, h = min(p[0] - p[2] / ratio for p in ps), max(p[0] + p[2] / ratio for p in ps); w = min(1, target / ratio)
        big = max(ps, key=lambda p: p[2]); r = dr.rect((l + h) / 2 if h - l < w * .9 else big[0], .5, 1, ratio, target)
    else: r = dr.rect(.5, .5, 1, ratio, target)
    still = not moving and s["t1"] - s["t0"] > .7; s.update(r0=r, r1=dr.tighter(r, 1.05) if still else r, ease="push" if still else "hold", view="full")


# ------------------------------------------------------------------ cutting
def tone(im): x = im[::8, ::8].reshape(-1, 3).astype(np.float32); return np.median(x, 0) + 1


def cut(shots, paths, out, loud=(), music=True):
    """Write the picture and the real sound. Clips from different phones and days are pulled a little towards one colour feeling."""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    tmp = Path(out).with_suffix(""); firsts = []
    for s in shots:
        fr, _ = dr.small(paths[s["clip"]], s["start"], s["start"] + .4, 5, 160); firsts.append(tone(fr[0]) if len(fr) else np.full(3, 100, np.float32))
    bal = np.array([f / f.mean() for f in firsts]); mid = np.median(bal, 0)
    def one(i):
        s = shots[i]; need = round(s["t1"] * rx.FPS) - round(s["t0"] * rx.FPS); f = Path(f"{tmp}.{i:03d}.mp4"); src = dr._read(paths[s["clip"]], s["start"], s["end"] - s["start"] + .1)
        cur = next(src, None); pos = 0
        if cur is None: raise ValueError(f"shot {i + 1}: no picture at {s['start']:.1f} s")
        gain = np.clip((mid / bal[i]) ** .3, .93, 1.07).astype(np.float32)
        enc = subprocess.Popen([env.ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{rx.W}x{rx.H}", "-r", str(rx.FPS), "-i", "-",
                                "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p", str(f)], stdin=subprocess.PIPE)
        for k in range(need):
            want = int(k / rx.FPS * s["speed"] * 60)
            while pos < want: nx = next(src, None); cur = cur if nx is None else nx; pos += 1
            im = dr._show(cur, dr._at(s, k / rx.FPS), (rx.W, rx.H)); enc.stdin.write(np.clip(im * gain, 0, 255).astype(np.uint8).tobytes())
        enc.stdin.close(); src.close()
        if enc.wait(): raise RuntimeError("could not write a shot")
        return f
    with ThreadPoolExecutor(3) as ex: files = list(ex.map(one, range(len(shots))))
    sr = 48000; total = shots[-1]["t1"]; mix = np.zeros((round(total * sr) + sr, 2), np.float32)
    for s in shots:                                           # the real sound: a bed under the song, up front where it matters
        n = round((s["t1"] - s["t0"]) * sr)
        try: x = rx._pcm(paths[s["clip"]], s["start"], s["end"] - s["start"] + .05, sr=sr, ch=2)
        except ValueError: continue                           # a clip without sound
        if len(x) < 480: continue
        if s["speed"] != 1: x = np.stack([np.interp(np.arange(n) * s["speed"], np.arange(len(x)), x[:, c]) for c in (0, 1)], 1).astype(np.float32)
        x = x[:n].copy(); g = 10 ** ((-19 if s["sound"] else -36 if music else -24) / 20) / max(.002, float(np.sqrt((x ** 2).mean()))); x *= min(g, 12 if s["sound"] else 4)
        k = min(len(x) // 2, 960); x[:k] *= np.linspace(0, 1, k)[:, None]; x[-k:] *= np.linspace(1, 0, k)[:, None]; a = round(s["t0"] * sr); mix[a:a + len(x)] += x
    lst = Path(f"{tmp}.txt"); lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "-", "-map", "0:v", "-map", "1:a",
                    "-t", f"{total:.4f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", str(out)], input=np.tanh(mix[:round(total * sr)]).tobytes(), check=True)
    for f in (*files, lst): f.unlink()
    return total


def title(t0, t1, text, y=960):
    """One quiet title that belongs to the picture, not a caption box."""
    import html
    p = .3; size = 118 if len(text) <= 12 else 76
    return dict(type="html", layer="front", t0=round(t0 - p, 3), t1=round(t1 + p, 3), html=(
        f'<div style="position:absolute;inset:0;opacity:calc(clamp(0,(var(--t) - {p - .005:.3f})*1000,1)*clamp(0,({p + t1 - t0 - .5 / rx.FPS:.3f} - var(--t))*1000,1))">'
        f'<div style="position:absolute;left:130px;width:820px;top:{y}px;translate:0 -50%;text-align:center;color:#FFF6DF;text-shadow:0 2px 18px rgba(0,0,0,.45);'
        f"font:italic {size}px/1.02 Serif\">{html.escape(text.replace('*', ''))}</div></div>"))

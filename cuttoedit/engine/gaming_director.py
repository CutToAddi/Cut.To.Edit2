"""Editorial choices for an aligned 9:16 gameplay / reaction cut. No network or source writes."""
import json
import subprocess

import cv2
import numpy as np

from cuttoedit import env

HZ = 20


def measure(src):
    """Sample both panels and the voice track on the same clock."""
    def decode(*options):
        return subprocess.check_output([env.ffmpeg(), "-v", "error", "-i", str(src), *options, "-"])
    raw = decode("-an", "-vf", f"fps={HZ},scale=96:172:flags=area,format=gray", "-f", "rawvideo")
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 172, 96)
    top = frames[:, :80].mean((1, 2))
    lower = frames[:, 80:]
    motion = np.r_[0., np.abs(np.diff(lower.astype(np.int16), axis=0)).mean((1, 2))]
    audio = decode("-vn", "-ac", "1", "-ar", "16000", "-f", "f32le")
    samples = np.frombuffer(audio, "<f4")
    block = 16000 // HZ
    samples = np.pad(samples[:len(top)*block], (0, max(0, len(top)*block-len(samples))))
    rms = np.sqrt(np.mean(samples.reshape(-1, block)**2, axis=1))
    return top, lower.mean((1, 2)), motion, rms


def detect(top, lower, motion, rms):
    """Short gameplay blackouts with an uninterrupted camera are possible respawns."""
    events = []
    dark = top < 22
    edges = np.flatnonzero(np.diff(np.r_[False, dark, False])).reshape(-1, 2)
    for a, b in edges:
        if a < HZ or b+4 >= len(top) or not 3 <= b-a <= 3*HZ:
            continue
        before = np.median(top[a-HZ:a-3])
        if before < 30 or top[a:b].min() > before*.43 or max(top[b:b+8]) < 30:
            continue
        if min(lower[a:b]) < max(15, np.median(lower[a-HZ:a])*.6):
            continue
        if events and a/HZ - events[-1]["t"] < 1.4:
            continue
        sl = slice(a-3, b+HZ)
        voice = np.percentile(rms[sl], 92) / max(.01, np.median(rms))
        movement = np.percentile(motion[sl], 85) / max(.5, np.median(motion))
        # Reward sustained reactions and escalating retries over an isolated cut.
        score = min(4, voice) + min(3, movement)*.65 + min(1.6, len(events)*.32)
        events.append(dict(t=round(a/HZ-.15, 3), end=round(b/HZ, 3),
                           score=round(float(score), 2), source="gameplay fade with live camera"))
    # A recovery needs a sustained change after the retries and an audible response.
    finish = None
    if events:
        choices = []
        for i in range(max(int(events[-1]["end"]*HZ)+HZ, int(len(top)*.72)), len(top)-HZ):
            rise = np.median(top[i:i+HZ]) - np.median(top[i-HZ:i])
            if rise > 20 and np.max(rms[i:i+2*HZ]) > max(.03, np.median(rms)*1.6):
                choices.append((float(rise), i))
        if choices:
            finish = max(choices)[1] / HZ
    return events, finish


def direct(src, captions=None, failures=None, win=None, intensity="bold", music=True):
    length = env.duration(src)
    if not 3 <= length <= 180:
        raise ValueError("Use a 3–180 second aligned Gaming Memes cut")
    if intensity not in ("subtle", "bold"):
        raise ValueError("Use subtle or bold intensity")
    caps = captions or []
    if any(m.get("type") != "text" or not 0 <= float(m["t"]) < length for m in caps):
        raise ValueError("Use text moments in cut seconds. Use manual plan for custom effects.")
    events, inferred = detect(*measure(src))
    if failures is not None:
        events = [dict(t=t, end=min(length, t+1.1), score=i, source="editor mark")
                  for i, t in enumerate(sorted(set(failures)))]
    if win is None:
        win = inferred if failures is None else None
        origin = "possible recovery and audio peak, confirm in storyboard"
    else:
        origin = "editor mark"
    if any(not .2 <= e["t"] < length-.2 for e in events) or (win is not None and not 0 < win < length):
        raise ValueError("Event outside the cut")
    if any(b["t"]-a["t"] < 1.2 for a, b in zip(events, events[1:])):
        raise ValueError("Leave at least 1.2 seconds between fails")
    if events and win is not None and win < events[-1]["end"]+.4:
        raise ValueError("Place the win after the last retry")
    bold = intensity == "bold"
    moments = [dict(m) for m in caps]
    decisions, shots, replays, pieces = [], [], [], []

    def sound(t, name, gain):
        moments.append(dict(type="sound", t=t, sound=name, vol=gain*(1 if bold else .63)))

    def zoom(t, duration, scale, panel="reaction"):
        end = min(length, t+duration)
        if end-t > .15:
            shots.append(dict(t0=round(t, 3), t1=round(end, 3), panel=panel,
                              scale=round(1+(scale-1)*(1 if bold else .55), 3)))

    zoom(.05, min(1.75, events[0]["t"] if events else length), 1.29)
    sound(.09, "rizz", .48)
    decisions.append(dict(t=.05, action="reaction push-in + rizz", why="open on the players"))
    strongest = max(events, key=lambda e: e["score"], default=None)
    cues = ["bonk", "quack", "pew", "lego-die", "vine-boom", "fail", "slap"]
    cursor = 0.
    catalog = json.loads((env.GAMING / "music/songs.json").read_text(encoding="utf-8"))
    track_id = "repeat" if len(events) >= 3 else ("chak-de-india" if win else "patty-no-theme")
    track = next(x for x in catalog if x["file"] == track_id)
    intro, hit = [c["second"] for c in (track["cue_points"][0], track["cue_points"][-1])]
    available = env.duration(env.GAMING / "music" / (track_id+".mp3")) if music else 0
    if music and available < 2:
        raise ValueError("Missing or incomplete Gaming Memes song")

    def bed(start, end, payoff=False):
        if not music or end-start < .55:
            return
        # Place the catalog hit exactly on the payoff, leaving a quiet breath before the run.
        pos = max(0, hit-(win-start)) if payoff else intro + (start % 7 if track_id == "repeat" else start)
        if pos >= available-.55:
            pos = 0.
        if end-start > available-pos:
            split = start+available-pos
            pieces.append({"file": track_id, "at": round(start, 3), "until": round(split, 3),
                           "from": round(pos, 3), "louder": 1 if bold else -2})
            bed(split, end)
            return
        pieces.append({"file": track["file"], "at": round(start, 3), "until": round(end, 3),
                       "from": round(pos, 3), "louder": (0 if payoff else 2) if bold else -2})

    for i, e in enumerate(events):
        t = e["t"]
        next_t = events[i+1]["t"] if i+1 < len(events) else (win or length)
        stop = min(e["end"]+.05, next_t-.12, length)
        bed(cursor, t)
        big = e is strongest and t+.85 < next_t
        name = "gta-wasted-short" if big else cues[i % len(cues)]
        if big:
            moments.append({"type": "wasted", "t": t, "for": min(2.15, next_t-t-.1),
                            "vol": .58 if bold else .38})
        else:
            sound(t, name, .56)
        zoom(t, min(next_t-t-.1, 2.15 if big else 1.3), 1.36 if big else 1.24)
        zoom(max(0., t-.58), .58, 1.16, "game")
        if stop-t >= .68 and t > 1:
            replays.append(dict(t0=t, t1=stop, start=round(t-.85, 3), speed=round(min(.64, .67/(stop-t)), 3)))
        cursor = min(length, max(stop, t+(3.1 if big else .85)))
        decisions.append(dict(**e, action=name, why="strongest reaction" if big else "missed attempt",
                              replay=bool(replays and replays[-1]["t0"] == t)))
    if win is not None:
        run = max(cursor, win-6.)
        bed(cursor, run-.42)
        if run < win-.5:
            sound(run, "suspense-heartbeat", .34)
            zoom(run, win-run, 1.19, "game")
        bed(run, length, True)
        sound(win, "party-popper", .46)
        zoom(win, 2.1, 1.34)
        decisions.append(dict(t=win, action="payoff + reaction", why=origin))
    else:
        bed(cursor, length)
    for m in caps:
        words = m["text"].lower().replace("*", "").replace(",", "").split()
        if len(words) >= 3 and words[0] == words[1]:
            t = float(m["t"])
            step = min(.38, float(m.get("for", 1.2))/3)
            for k in range(3):
                zoom(t+step*k, step, 1.12+.055*k, "game")
            decisions.append(dict(t=t, action="three game punches", why="repeated instruction"))
    protect_faces(src, shots)
    direction = dict(duration=length, track=track_id if music else None, decisions=sorted(decisions, key=lambda x:x["t"]), shots=shots, replays=replays,
                     review="Check inferred events against the footage. A fade can also be a scene change.")
    return moments, pieces, direction



def protect_faces(src, shots):
    """Bound reaction crops using the union of faces across each punch."""
    if not env.FACE_MODEL.exists():
        return  # renderer uses a conservative fallback
    detector = cv2.FaceDetectorYN.create(str(env.FACE_MODEL), "", (540, 510), .55)
    cap = cv2.VideoCapture(str(src))
    try:
        for shot in shots:
            if shot["panel"] != "reaction":
                continue
            boxes = []
            for t in np.linspace(shot["t0"], shot["t1"]-.04, 5):
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0., t*1000))
                ok, frame = cap.read()
                if not ok:
                    continue
                panel = cv2.resize(frame[round(len(frame)*900/1920):], (540, 510))
                faces = detector.detect(panel)[1]
                if faces is not None:
                    boxes.extend(faces[:, :4])
            if boxes:
                x, y, w, h = np.array(boxes).T
                left, right = max(0., min(x-w*.45)/540), min(1., max(x+w*1.45)/540)
                top, bottom = max(0., min(y-h*.85)/510), min(1., max(y+h*1.5)/510)
                shot["center"] = [float((left+right)/2), float((top+bottom)/2)]
                shot["scale"] = float(min(shot["scale"], 1/max(.1, right-left, bottom-top)))
    finally:
        cap.release()


class PanelMotion:
    """Replay only the game. Live reactions and voice keep their original clock."""
    def __init__(self, src, direction):
        self.shots = direction["shots"]
        self.replays = direction["replays"]
        self.reader = cv2.VideoCapture(str(src)) if self.replays else None
        self.last = -2
        self.cached = None

    def close(self):
        if self.reader is not None:
            self.reader.release()

    def frame(self, image, t):
        game, reaction = image[:900], image[900:]
        for r in self.replays:
            if not r["t0"] <= t < r["t1"]:
                continue
            i = max(0, round((r["start"]+(t-r["t0"])*r["speed"])*30))
            if i != self.last:
                if i != self.last+1:
                    self.reader.set(cv2.CAP_PROP_POS_FRAMES, i)
                ok, source = self.reader.read()
                if not ok:
                    raise ValueError("Gaming replay exceeds the source cut")
                self.cached = cv2.resize(source, (1080, 1920))[:900].copy()
                self.last = i
            game = self.cached
            break
        result = []
        for name, panel in (("game", game), ("reaction", reaction)):
            z, center = 1., (.5, .5)
            for shot in self.shots:
                if shot["panel"] != name or not shot["t0"] <= t < shot["t1"]:
                    continue
                duration = shot["t1"]-shot["t0"]
                attack = min(.14, duration*.3)
                if name == "game" and duration > 2:
                    attack = duration*.88
                k = min(1., (t-shot["t0"])/attack, (shot["t1"]-t)/min(.24, duration*.32))
                scale = min(1.65, shot["scale"])
                if name == "reaction" and "center" not in shot:
                    scale = min(1.09, scale)
                value = 1+(scale-1)*k*k*(3-2*k)
                if value > z:
                    z, center = value, shot.get("center", (.5, .5))
            if z > 1:
                h, w = panel.shape[:2]
                dw, dh = round(w/z), round(h/z)
                x = max(0, min(w-dw, round(center[0]*w-dw/2)))
                y = max(0, min(h-dh, round(center[1]*h-dh/2)))
                panel = cv2.resize(panel[y:y+dh, x:x+dw], (w, h))
            result.append(panel)
        return np.vstack(result)


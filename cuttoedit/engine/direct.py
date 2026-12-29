"""The director: turns story beats into shots.

What it knows, learned from finished Reels:
- shots get shorter as tension rises, and the moment after the hit is held a little longer
- show the action until the hit; the instant it stops mattering, go to the face it happened to, or the one laughing
- a cut on continuous sound feels like a second camera; a cut through dead time feels like energy
- open with a flash of the trouble, then go back and earn it
- a cut lands on a voice or a beat, never at a random time
"""
import math, subprocess
import cv2, numpy as np
from cuttoedit import env
from cuttoedit.engine import reactions as rx

TENSION = dict(hook=5, setup=3, **{"try": 6}, fail=8, reaction=6, payoff=9, breather=2)
# measured on 17 finished Reels: 2.1 to 7.0 cuts per 10 s, 4.6 on average, median shot 1.9 s
PACE = dict(fast=1.0, calm=1.7)


# ------------------------------------------------------------------ lining up two recordings
def sync(scene, face, near=None):
    """Seconds the face video started before the scene video, from the sound both recorded. -> (offset, confidence)"""
    def env_(x, sr, hz):
        n = sr // hz; x = x[:len(x) // n * n].reshape(-1, n); e = np.log(np.sqrt((x ** 2).mean(1)) + 1e-4)
        d = np.maximum(0, np.diff(e, prepend=e[:1])); k = np.ones(hz * 2) / (hz * 2)
        return d - np.convolve(d, k, "same")
    def xc(a, b):                                    # lag where b best sits inside a
        n = 1 << math.ceil(math.log2(len(a) + len(b))); A, B = np.fft.rfft(a, n), np.fft.rfft(b, n)
        c = np.fft.irfft(A * np.conj(B), n); return c
    hz = 100; a = env_(rx._pcm(face, sr=8000), 8000, hz); b = env_(rx._pcm(scene, sr=8000), 8000, hz)
    c = xc(a, b); n = len(c); i = int(c.argmax()); peak = c[i]; m = c.copy()
    for j in range(-hz, hz + 1): m[(i + j) % n] = -1e9
    conf = float(peak / max(1e-9, m.max())); off = (i if i < n // 2 else i - n) / hz
    lo, hi = max(0, -off), min(env.duration(scene), env.duration(face) - off)            # fine tune: several places vote
    mid = near if near is not None else (lo + hi) / 2; sr = 8000; votes = []
    for t in sorted({min(max(lo, mid + d), max(lo, hi - 32)) for d in (-240, -160, -80, -15, 60, 140, 220)}):
        pad = min(1.0, t + off); m = int((pad + 1) * sr); x, y = rx._pcm(face, t + off - pad, 31 + pad, sr), rx._pcm(scene, t, 30, sr); total = 0
        w = min(len(x) - m, len(y))
        if w < sr * 8: continue
        n = 1 << math.ceil(math.log2(w + m)); C = np.fft.rfft(x[:w + m], n) * np.conj(np.fft.rfft(y[:w], n)); f = np.fft.rfftfreq(n, 1 / sr)
        C[(f < 200) | (f > 3000)] = 0; q = np.convolve(np.abs(np.fft.irfft(C / (np.abs(C) + 1e-9), n)[:m]), np.ones(9) / 9, "same")
        i = int(q.argmax()); votes.append((i / sr - pad, float(q[i] / np.median(q))))
    if votes:
        best = max(votes, key=lambda v: sum(s for d, s in votes if abs(d - v[0]) < .04)); near_ = [d for d, s in votes if abs(d - best[0]) < .04]
        if len(near_) > 1 or len(votes) == 1: off += float(np.median(near_))
    return round(off, 3), round(conf, 2)


# ------------------------------------------------------------------ seeing people
def small(path, a, b, fps, width=480):
    cap = cv2.VideoCapture(str(path)); w, h = cap.get(3), cap.get(4); cap.release()
    if not w: raise ValueError("cannot read the video")
    H = round(width * h / w / 2) * 2; n = width * H * 3
    r = subprocess.run([env.ffmpeg(), "-v", "error", "-ss", f"{max(0, a):.3f}", "-t", f"{b - a:.3f}", "-i", str(path), "-an", "-vf",
                        f"fps={fps},scale={width}:{H}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    return np.frombuffer(r[:len(r) // n * n], np.uint8).reshape(-1, H, width, 3), w / h


def people(path, spans, model, fps=3):
    """-> (list of people left to right, picture shape). A person: {t: (x, y, height, how much they move)} in 0..1 of the picture."""
    found, ratio = [], 9 / 16
    for a, b in spans:
        fr, ratio = small(path, a, b, fps, 640); prev = None
        for k, im in enumerate(fr):
            h, w = im.shape[:2]; model.setInputSize((w, h)); f = model.detect(im)[1]; g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            for x, y, fw, fh in ([] if f is None else [r[:4] for r in f.astype(float) if r[-1] > .6]):
                x0, y0, x1, y1 = (int(max(0, v)) for v in (x - fw * .4, y - fh * .3, x + fw * 1.4, y + fh * 1.5)); mv = 0.0
                if prev is not None and y1 > y0 and x1 > x0: mv = float(cv2.absdiff(g[y0:y1, x0:x1], prev[y0:y1, x0:x1]).mean())
                found.append((a + k / fps, (x + fw / 2) / w, (y + fh / 2) / h, fh / h, mv))
            prev = g
    if not found: return [], ratio
    big = np.median([f[3] for f in found]); found = [f for f in found if f[3] > big * .5]; xs = np.sort([f[1] for f in found]); gap = np.diff(xs)
    cut = xs[int(gap.argmax())] + gap.max() / 2 if len(gap) and gap.max() > .07 else None
    groups = [found] if cut is None else [[f for f in found if f[1] < cut], [f for f in found if f[1] >= cut]]
    return [{f[0]: f[1:] for f in g} for g in groups if len(g) >= max(2, len(found) * .08)], ratio


def where(person, a, b):
    """Median position while the shot runs, so the frame does not chase noise."""
    p = [v for t, v in person.items() if a - .35 <= t <= b + .35] or [person[min(person, key=lambda t: abs(t - a))]]
    return tuple(float(np.median([q[i] for q in p])) for i in range(4))


def liveliest(persons, a, b):
    mv = [max([v[3] for t, v in p.items() if a <= t <= b] or [0]) for p in persons]
    return int(np.argmax(mv)) if mv else None


# ------------------------------------------------------------------ framing: every view is a rectangle (x, y, w, h) in 0..1
def rect(cx, cy, h, ratio, target):
    """Rectangle of height h with the target shape, moved inside the picture."""
    w = h * target / ratio
    if w > 1: h, w = h / w, 1.0
    if h > 1: w, h = w / h, 1.0
    return [min(max(cx - w / 2, 0), 1 - w), min(max(cy - h / 2, 0), 1 - h), w, h]


def close(p, ratio, target, tight=1.0):
    x, y, fh, _ = p; tall = target < .8; h = fh * (6.0 if tall else 2.9) / tight
    h = max(h, (1 / 2.6) * (ratio / target if target > ratio else 1))                    # never softer than 2.6x
    return rect(x, y + fh * (1.0 if tall else .3), h, ratio, target)


def group(ps, ratio, target, crop=None):
    if crop and target > .8: return list(crop)
    if not ps: return rect(.5, .5, 1, ratio, target)
    l, r = min(p[0] - p[2] / ratio for p in ps), max(p[0] + p[2] / ratio for p in ps); top = min(p[1] for p in ps); fh = max(p[2] for p in ps)
    h = max((r - l) * 1.15 * ratio / target, fh * (4.6 if target > .8 else 7.5))
    return rect((l + r) / 2, top - fh * 1.0 + h / 2, h, ratio, target)


def tighter(r, k): x, y, w, h = r; return [x + w * (1 - 1 / k) / 2, y + h * (1 - 1 / k) / 2.6, w / k, h / k]


# ------------------------------------------------------------------ the decisions
def lively(b, level, t0):
    """Cut dead time out of a beat. Voices, the run-up to the hit and what follows it are never touched."""
    a, e, hit = b["start"], b["end"], b["hit"]
    if b["job"] in ("reaction", "payoff") or b["hold"] or b["speed"] < 1 or e - a < 2.2: return [(a, e)]
    x = level[int((a - t0) / .05):int((e - t0) / .05)]
    if len(x) < 20: return [(a, e)]
    quiet = x < np.percentile(level, 45); keep, i, out = a, 0, []
    while i < len(x):
        j = i
        while j < len(x) and quiet[j]: j += 1
        s, z = a + i * .05 + .12, a + j * .05 - .12
        if b["job"] == "fail" or b["job"] == "try" or b["job"] == "hook": z = min(z, hit - .9) if s < hit else z
        if s > hit - .9: break
        if z - s >= .45 and s - keep >= .5: out.append((keep, s)); keep = z
        i = max(j, i + 1)
    return out + [(keep, e)]


def goodbye(b, level, t0):
    """-> (start, end) of the last beat. Leave while they are still laughing: only the strongest stretch of the last look stays."""
    a, e, k = b["start"], b["end"], b["speed"]
    if b["job"] not in ("reaction", "payoff") or b["hold"]: return a, e
    x = level[int((a - t0) / .05):int((e - t0) / .05)]; loud = np.where(x > np.percentile(level, 70))[0]
    last = a + (loud[-1] + 1) * .05 if len(loud) else a
    e = min(e, max(last + .3 * k, a + 1.2 * k, b["hit"] + .8 * k)); n = len(x)
    def dip(c, lo, hi, first=True):                          # the nearest real pause around c, so no word is cut in half
        q = np.arange(max(lo, c - .25), min(hi, c + .25) + .001, .05); i = np.clip(((q - a) / .05).astype(int), 0, n - 1)
        if not len(q) or not n: return c
        calm = q[x[i] <= x[i].min() + 4]; return float(calm[0] if first else calm[-1])
    if b["job"] == "payoff":                                 # the win itself needs its run-up; only what follows is trimmed
        far = b["hit"] + 1.8 * k
        return a, dip(far, b["hit"] + 1.2 * k, e) if e > far + .25 else e
    room = (1.4 if k == 1 else 2.2) * k
    if e - a <= room + .3 or not n: return a, e
    # the window with the most voice in it; a hit the editor chose always stays inside
    lo, hi = (a, e - room) if b["hit"] <= a + .01 else (max(a, b["hit"] + .4 * k - room), min(e - room, b["hit"]))
    y = np.convolve(np.clip(x, np.percentile(level, 30), None), np.ones(max(1, int(room / .05))), "valid")
    c = [s for s in np.arange(lo, max(lo, hi) + .001, .05) if int((s - a) / .05) < len(y)] or [lo]
    s = float(max(c, key=lambda s: y[int((s - a) / .05)])); z = dip(s + room, max(s + room - .25, b["hit"] + .3 * k), e)
    return dip(s, a, max(a, min(s + .25, b["hit"] if b["hit"] > a + .01 else s + .25)), False), z


def points(a, z, n, level, t0):
    """n-1 cut points, each moved to where a voice or sound starts."""
    out = []
    for k in range(1, n):
        c = a + (z - a) * k / n; r = min(.35, (z - a) / n * .3); q = np.arange(max(a + .45, c - r), min(z - .45, c + r), .05)
        if not len(q): continue
        i = ((q - t0) / .05).astype(int); i = i[(i > 2) & (i < len(level) - 2)]
        if len(i): c = t0 + .05 * int(i[np.argmax(level[i + 1] - level[i - 2])])
        if not out or c - out[-1] > .4: out.append(round(c, 3))
    return out


def shots(beats, level, t0, persons, ratio, stacked, pace="fast", crop=None, opening=True):
    """beats (checked) -> shots [{beat, start, end, speed, view, r0, r1, ease}] in playing order."""
    pane = rx.W / (rx.H - rx.TOP) if stacked else rx.W / rx.H; tall = rx.W / rx.H; out = []; turn = seen = 0; slow = PACE[pace]
    def spot(who, a, b): return where(persons[who], a, b)
    def pick(b, a, z):
        if b["who"] == "left": return 0
        if b["who"] == "right": return len(persons) - 1
        risk = [x["who"] for x in beats if x["job"] in ("try", "fail") and x["who"] in ("left", "right")]
        if b["job"] in ("try", "fail", "payoff", "hook") and risk:      # stay with whoever has something to lose
            return 0 if max(set(risk), key=risk.count) == "left" else len(persons) - 1
        return liveliest(persons, a, z)
    def add(i, a, z, view, who=None, ease="hold", tight=1.0, gain=1.0):
        if z - a < .12: return
        b = beats[i]; full = view.startswith("full"); tg = tall if full or not stacked else pane; ps = [spot(k, a, z) for k in range(len(persons))]
        wide = group(ps, ratio, tg, None if full or not stacked else crop)
        if not persons: view = view.replace("close", "both"); r = wide
        else: r = close(ps[who], ratio, tg, tight) if view.endswith("close") else wide
        q = tighter(r, gain) if gain > 1 else r
        if ease == "crash" and persons: r, q = wide, close(ps[who], ratio, tg, tight)
        out.append(dict(beat=i, start=round(a, 3), end=round(z, 3), speed=b["speed"], view=view, who=who, r0=r, r1=q, ease=ease))
    z = beats[-1]; z["start"], z["end"] = goodbye(z, level, t0); z["hit"] = min(max(z["hit"], z["start"]), z["end"])
    for i, b in enumerate(beats):
        full = "full" if stacked and not (b["meme"] and rx.talks(b["meme"])) else "split"; T = b["tension"]; L = max(.95, (2.5 - .15 * T)) * slow * b["speed"]
        if b["hold"]: L = 99
        after = b["hit"] + .3 * b["speed"]
        for a, z in lively(b, level, t0):
            turn += 1
            if b["job"] == "reaction" or b["job"] == "breather" or (b["job"] == "hook" and b["look"] == "face"):
                who = pick(b, a, z) if persons else None; h = min(max(b["hit"], a), z)
                if b["move"] == "crash_zoom":
                    if h - a > .5: add(i, a, h, ("full" if stacked else "split") + "_both"); a = h
                    add(i, a, z, full + "_close", who, "crash", 1.1); continue
                n = max(1, round((z - a) / (L * 1.35))); c = [a, *points(a, z, n, level, t0), z]
                for k in range(len(c) - 1):              # faces answer each other: one, then the other
                    w = who if k % 2 == 0 or len(persons) < 2 else 1 - who
                    if b["who"] in ("left", "right"): w = who      # a named face is the point: do not leave it
                    both = b["who"] == "both" or (b["move"] == "none" and not b["who"] and k == 0)
                    add(i, c[k], c[k + 1], full + ("_both" if both else "_close"), w, "push", 1.0, 1.0 + .22 * min(1, (c[k + 1] - c[k]) / 2.5) * (1.6 if b["move"] in ("push_in", "slow_motion") else .6))
                continue
            hit = b["hit"]; tail = None
            if b["job"] in ("fail", "payoff") and a < hit < z and z - after > .55: tail = (after, z); z = after
            n = max(1, round((z - a) / L)); c = [a, *points(a, z, n, level, t0), z]
            for k in range(len(c) - 1):                  # the action stays on screen; the camera on the players changes
                last = k == len(c) - 2 and tail is not None
                face = persons and (k + turn) % 2 == 1 and not (last and k > 0 and len(c) > 3)
                who = pick(b, c[k], c[k + 1]) if face else None; seen += bool(face)
                if face and seen % 4 == 3 and len(persons) > 1 and not b["who"]: who = 1 - who       # now and then, the one watching
                add(i, c[k], c[k + 1], "split_close" if face else "split_both", who, "push", 1.0, 1.05)
            if tail:                                     # the game stopped mattering: go to people
                who = pick(b, *tail) if persons else None
                if tail[1] - tail[0] > 2.4 and len(persons) > 1:
                    m = tail[0] + (tail[1] - tail[0]) * .5; add(i, tail[0], m, full + "_both", None, "push", 1, 1.12); add(i, m, tail[1], full + "_close", who, "push", 1, 1.12)
                else: add(i, *tail, full + ("_both" if b["job"] == "payoff" or b["move"] == "wasted" else "_close"), who, "push", 1.0, 1.15)
    for p, q in zip(out, out[1:]):                       # the same frame twice in a row would look like a mistake: step in
        if p["view"] == q["view"] and p["who"] == q["who"]: q["r0"], q["r1"] = tighter(q["r0"], 1.16), tighter(q["r1"], 1.16)
    if opening: out = cold_open(beats, out) + out
    return out


def cold_open(beats, out):
    """A flash of the trouble before the story starts. Never the win: that has to be earned."""
    if len(beats) > 1 and beats[0]["start"] > beats[1]["start"]: return []
    fails = [i for i, b in enumerate(beats) if b["job"] == "fail" and i > 1]
    if not fails: return []
    i = max(fails, key=lambda k: (beats[k]["tension"], k)); b = beats[i]
    base = next(s for s in reversed(out) if s["beat"] == i and s["start"] <= b["hit"]); a = max(b["start"], b["hit"] - .7)
    first = dict(base, start=round(a, 3), end=round(min(b["end"], b["hit"] + .3), 3), teaser=True)
    # the face that raises a question beats the face that answers it
    odd = next((s for s in out if beats[s["beat"]]["move"] == "crash_zoom" and s["ease"] == "crash"), None)
    face = odd or next((s for s in out if s["beat"] in (i, i + 1) and s["start"] >= b["hit"] - .05 and s["view"].endswith("close")), None)
    return [first] + ([dict(face, end=round(min(face["end"], face["start"] + .9), 3), teaser=True)] if face else [])


def lay(beats, ss):
    """Give every shot its place in the finished video, and every beat its new times."""
    t, frame = 0.0, lambda x: math.floor(x * rx.FPS + .5) / rx.FPS             # every change sits exactly on a frame
    for s in ss: s["t0"] = frame(t); t += (s["end"] - s["start"]) / s["speed"]; s["t1"] = frame(t)
    t = frame(t)
    for i, b in enumerate(beats):
        mine = [s for s in ss if s["beat"] == i and not s.get("teaser")]; b["t0"], b["t1"] = mine[0]["t0"], mine[-1]["t1"]
        s = next((s for s in mine if s["start"] - .001 <= b["hit"] <= s["end"] + .001), None) or min(mine, key=lambda s: abs(s["start"] - b["hit"]))
        b["h"] = min(s["t1"], s["t0"] + max(0, b["hit"] - s["start"]) / s["speed"])
    return t


def on_beat(ss, cues, beats_s):
    """Move camera changes (not time jumps) onto the song's beats. The sound does not move, only the picture."""
    grid = [a + b - s for a, z, s in cues for b in beats_s if s <= b < s + z - a]; n = 0
    for p, q in zip(ss, ss[1:]):
        if abs(p["end"] - q["start"]) > .002 or p["speed"] != q["speed"] or q["ease"] == "crash" or not grid: continue
        g = math.floor(min(grid, key=lambda x: abs(x - q["t0"])) * rx.FPS + .5) / rx.FPS; d = g - q["t0"]
        if .01 < abs(d) < .22 and q["t0"] + d - p["t0"] > .4 and q["t1"] - q["t0"] - d > .4:
            p["t1"] = q["t0"] = g; p["end"] = q["start"] = round(p["end"] + d * p["speed"], 3); n += 1
    return n


def measure(ss, sounds=(), texts=()):
    """The rhythm a viewer feels."""
    L = [s["t1"] - s["t0"] for s in ss]; T = sum(L); ev = sorted({round(s["t"], 1) for s in sounds} | {round(t, 1) for t in texts})
    return dict(length_s=round(T, 1), shots=len(ss), cuts_per_10s=round((len(ss) - 1) / T * 10, 1), median_shot_s=round(float(np.median(L)), 2), longest_shot_s=round(max(L), 1),
                cuts_in_first_5s=sum(0 < s["t0"] < 5 for s in ss), close_ups=sum(s["view"].endswith("close") for s in ss),
                sounds_and_texts_per_10s=round(len(ev) / T * 10, 1), finished_reels="4.6 cuts per 10 s on average, fast ones 6 to 7; median shot 1.9 s; 2.7 cuts in the first 5 s")


# ------------------------------------------------------------------ cutting
def _read(path, a, length, fps=60):
    cap = cv2.VideoCapture(str(path)); w, h = cap.get(3), cap.get(4); cap.release(); k = min(1, 1620 / min(w, h)); W, H = round(w * k / 2) * 2, round(h * k / 2) * 2
    p = subprocess.Popen([env.ffmpeg(), "-v", "error", "-ss", f"{max(0, a):.3f}", "-t", f"{length + .25:.3f}", "-i", str(path), "-an", "-vf",
                          f"fps={fps},scale={W}:{H},setsar=1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    try:
        while len(buf := p.stdout.read(W * H * 3)) == W * H * 3: yield np.frombuffer(buf, np.uint8).reshape(H, W, 3)
    finally: p.kill(); p.wait(); p.stdout.close()


def _show(im, r, size):
    h, w = im.shape[:2]; x, y, rw, rh = r[0] * w, r[1] * h, r[2] * w, r[3] * h; sx, sy = size[0] / rw, size[1] / rh
    return cv2.warpAffine(im, np.float32([[sx, 0, -x * sx], [0, sy, -y * sy]]), size, flags=cv2.INTER_AREA if sx < .7 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _at(s, t):
    d = max(.05, s["t1"] - s["t0"]); k = min(1, t / d)
    if s["ease"] == "crash": q = min(1, t / .2); k = .9 * (1 - (1 - q) ** 3) + .1 * k
    elif s["ease"] == "hold": k = 0
    return [a + (b - a) * k for a, b in zip(s["r0"], s["r1"])]


def on_face(ss, persons, stacked, t, x, y, w, h, seam=True):
    """Would a box at x, y cover a face (or, with seam, lie across the two pictures) at time t of the finished video?"""
    s = next((s for s in ss if s["t0"] - 1e-6 <= t < s["t1"]), None)
    if s is None: return False
    split = stacked and not s["view"].startswith("full"); oy, ph = (rx.TOP, rx.H - rx.TOP) if split else (0, rx.H); r = _at(s, t - s["t0"])
    if seam and split and y + h > rx.TOP - 20 and y < rx.TOP: return True
    for p in persons:
        cx, cy, fh, _ = where(p, *(2 * [s["start"] + (t - s["t0"]) * s["speed"]])); fx, fy, f = (cx - r[0]) / r[2] * rx.W, oy + (cy - r[1]) / r[3] * ph, fh / r[3] * ph
        if not 0 <= fx <= rx.W: continue                                          # only a slice of them is in the picture
        if x < fx + f * .42 and x + w > fx - f * .42 and y < fy + f * (.75 if seam else .55) and y + h > max(oy, fy - f * .9): return True
    return False


def text_height(ss, persons, t0, t1, w, h, stacked):
    """Middle of the text box: its usual place, or lower when a face is there. One height for as long as the text stays."""
    usual = rx.TOP if stacked else 1400
    for y in (usual, usual + 130, usual + 260, usual + 390):
        if y + h / 2 > 1540: break                                                # Instagram's own text starts here
        if not any(on_face(ss, persons, stacked, t, (rx.W - w) / 2, y - h / 2, w, h, False) for t in np.arange(t0 + .04, t1, .1)): return y
    return usual


def clear_spot(ss, persons, t0, t1, w, h, stacked, text=0, big=False):
    """-> (left, top, until, size): a place for a meme picture that never touches a face, for as long as that is true. text = height of a text box shown with it."""
    low = rx.TOP - 60 if stacked else 860; spots = [(x, y, k) for k in (1, .8, .65) for x, y in ((135, low - h * k), (945 - w * k, low - h * k), (135, 230), (945 - w * k, 230))]
    if big: spots = [(540 - w / 2, low + 38 - h, 1), *spots]       # standing on the line between game and faces
    hit = lambda x, y, t, w, h: (text and y < text + 70 and y + h > text - 55) or on_face(ss, persons, stacked, t, x, y, w, h)
    best = None
    for x, y, k in spots:
        until = next((t for t in np.arange(t0 + .04, t1, .1) if hit(x, y, t, w * k, h * k)), t1)
        if until >= t1 - 1e-6: return x, y, t1, k
        cut = max([s["t1"] for s in ss if s["t1"] <= until + .101] or [t0]) if until > t0 else t0       # leave on a cut, not in the middle of a shot
        cut = cut if cut - t0 >= .6 else until
        if best is None or cut > best[2] + .3: best = (x, y, cut, k)
    return best


def balance(path, spans):
    """Bring quiet voices up beat by beat, gently and never by more than 14 dB. Returns the gains used."""
    x = rx._pcm(path, sr=48000, ch=2).copy(); g = np.ones(len(x) // 2400 + 2, np.float32); used = []
    for a, z in spans:
        y = x[int(a * 48000):int(z * 48000)]; n = len(y) // 2400
        if n < 4: used.append(0.0); continue
        r = np.sqrt((y[:n * 2400].reshape(n, -1) ** 2).mean(1)); db = 20 * np.log10(np.percentile(r, 85) + 1e-6)
        k = float(np.clip(-17 - db, -6, 14)); used.append(round(k, 1)); g[int(a * 20):int(z * 20) + 1] = 10 ** (k / 20)
    g = np.convolve(np.pad(g, 3, "edge"), np.ones(7) / 7, "valid"); x *= np.interp(np.arange(len(x)) / 2400, np.arange(len(g)), g)[:, None]
    x = np.tanh(x * 1.0) if np.abs(x).max() > .98 else x; tmp = str(path) + ".voice.mp4"
    p = subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(path), "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "256k", tmp], input=x.astype("<f4").tobytes(), capture_output=True)
    if p.returncode: raise RuntimeError("could not level the voices")
    import os; os.replace(tmp, path); return used


def best_mic(beats, scene, face, offset):
    """People laugh away from the microphone. Where the main sound missed a reaction, use the other camera's sound (never both)."""
    def db(path, a, n):
        x = rx._pcm(path, max(0, a), n); k = len(x) // 1600
        return 20 * np.log10(np.percentile(np.sqrt((x[:k * 1600].reshape(k, -1) ** 2).mean(1)), 85) + 1e-6) if k > 3 else -99
    return {i for i, b in enumerate(beats) if b["job"] == "reaction" and (m := db(scene, b["start"], b["end"] - b["start"])) < -26
            and db(face, b["start"] + offset, b["end"] - b["start"]) > m + 8}


def cut(ss, scene, out, face=None, offset=0.0, scene_rect=None, audio="scene", other_mic=()):
    from pathlib import Path
    from concurrent.futures import ThreadPoolExecutor
    stacked = face is not None; tmp = Path(out).with_suffix(""); cap = cv2.VideoCapture(str(scene)); ratio = cap.get(3) / cap.get(4); cap.release()
    top = scene_rect or rect(.5, .5, 1, ratio, rx.W / rx.TOP)
    def one(i):
        s = ss[i]; need = round(s["t1"] * rx.FPS) - round(s["t0"] * rx.FPS); f = Path(f"{tmp}.{i:03d}.mp4"); full = s["view"].startswith("full"); L = s["end"] - s["start"]
        src = [_read(face, s["start"] + offset, L)] if stacked else [_read(scene, s["start"], L)]
        if stacked and not full: src.append(_read(scene, s["start"], L))
        cur = [next(x, None) for x in src]; pos = 0
        if any(c is None for c in cur): raise ValueError(f"no picture at {s['start']:.1f} s of the main video. Check the times and the offset.")
        enc = subprocess.Popen([env.ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{rx.W}x{rx.H}", "-r", str(rx.FPS), "-i", "-",
                                "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p", str(f)], stdin=subprocess.PIPE)
        for k in range(need):
            want = int(k / rx.FPS * s["speed"] * 60)
            while pos < want: cur = [n if (n := next(x, None)) is not None else c for x, c in zip(src, cur)]; pos += 1
            r = _at(s, k / rx.FPS)
            im = _show(cur[0], r, (rx.W, rx.H)) if full or not stacked else np.vstack([_show(cur[1], top, (rx.W, rx.TOP)), _show(cur[0], r, (rx.W, rx.H - rx.TOP))])
            enc.stdin.write(np.ascontiguousarray(im).tobytes())
        enc.stdin.close(); [x.close() for x in src]
        if enc.wait(): raise RuntimeError("could not write a shot")
        return f
    with ThreadPoolExecutor(3) as ex: files = list(ex.map(one, range(len(ss))))
    runs = []                                             # sound: camera changes share one unbroken piece
    for s in ss:
        mic = (audio == "face") != (s["beat"] in other_mic)
        if runs and abs(runs[-1][1] - s["start"]) < .002 and runs[-1][2] == s["speed"] and runs[-1][5] == mic: runs[-1][1] = s["end"]; runs[-1][3] = s["t1"]
        else: runs.append([s["start"], s["end"], s["speed"], s["t1"], s["t0"], mic])
    args, ch = [], []
    for i, (s, e, v, z, t, mic) in enumerate(runs):
        a, d = (face, offset) if mic and face else (scene, 0.0); n = z - t; args += ["-ss", f"{max(0, s + d):.3f}", "-t", f"{e - s:.3f}", "-i", str(a)]
        ch.append(f"[{i + 1}:a:0]aresample=48000,aformat=channel_layouts=stereo,{rx._tempo(v)},apad,atrim=0:{n:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.01,afade=t=out:st={max(0, n - .01):.4f}:d=0.01[a{i}]")
    lst = Path(f"{tmp}.txt"); lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files)); n = len(runs); total = ss[-1]["t1"]
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), *args, "-filter_complex", ";".join(ch) + ";" + "".join(f"[a{i}]" for i in range(n)) +
                    f"concat=n={n}:v=0:a=1[o]", "-map", "0:v", "-map", "[o]", "-t", f"{total:.4f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", str(out)], check=True)
    for f in (*files, lst): f.unlink()
    return total

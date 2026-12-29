"""Reaction editing: hear where something happens, check the editor's decisions, and cut them into a video.

The AI decides (what happens, who to look at, one move, why). This file does the measuring and the cutting:
crash zooms, push-ins, slow motion, a different sound on each fail, and a song that stops on every fail and lands its
big moment on the payoff.
"""
import html, json, math, re, subprocess
from pathlib import Path
import cv2, numpy as np
from cuttoedit import env

SR, HOP = 16000, 800                     # features every 50 ms
W, H, FPS, TOP = 1080, 1920, 30, 900     # TOP = height of the scene when a separate face video sits below it
JOBS = ("hook", "setup", "try", "fail", "reaction", "payoff", "breather")
MOVES = ("none", "crash_zoom", "push_in", "slow_motion", "wasted")
SOUNDS = dict(
    fail=["meme-fail", "meme-fart", "meme-faah-short", "meme-spongebob-fail", "meme-bone-crack", "boing", "scratch", "thud"],
    crash_zoom=["meme-vine-boom", "boom"], wasted=["meme-gta-wasted-short", "boom"], payoff=["meme-ding", "ding"])
COLORS = dict(red="#EB3C32", blue="#0078FF", green="#00A84A")


# ------------------------------------------------------------------ hearing
def _pcm(path, start=0, length=None, sr=SR, ch=1):
    cmd = [env.ffmpeg(), "-v", "error", "-ss", str(start), "-i", str(path)] + (["-t", str(length)] if length else [])
    r = subprocess.run(cmd + ["-map", "0:a:0", "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if r.returncode: raise ValueError(f"no readable sound in {Path(path).name}")
    x = np.frombuffer(r.stdout, np.float32)
    return x if ch == 1 else x.reshape(-1, ch)


def features(path, start=0, end=None):
    """Loudness of the voice band (dB) and how laugh-like its rhythm is, every 50 ms. Reads 10 minutes at a time."""
    total = env.duration(path); end = min(total, end or total); level, laugh = [], []; t = start
    win = np.hanning(1024).astype(np.float32); f = np.fft.rfftfreq(1024, 1 / SR); band = (f > 300) & (f < 4000)
    while t < end - .1:
        n = min(600, end - t); x = _pcm(path, t, n)
        if len(x) < 2048: break
        k = np.arange(0, len(x) - 1024, 160); fast = np.empty(len(k), np.float32)            # 10 ms steps
        for a in range(0, len(k), 6000):
            idx = k[a:a + 6000, None] + np.arange(1024)
            fast[a:a + 6000] = np.sqrt((np.abs(np.fft.rfft(x[idx] * win, axis=1))[:, band] ** 2).mean(1))
        m = len(fast) // 5; level.append(20 * np.log10(fast[:m * 5].reshape(m, 5).mean(1) + 1e-6))
        # laughter = bursts 3.5-7 times a second for over a second
        e = np.log(fast + 1e-4); w = 128; h = np.hanning(w); fr = np.fft.rfftfreq(w, .01); L = np.zeros(m, np.float32)
        c = np.arange(m) * 5; ok = (c > w // 2) & (c + w // 2 < len(e)); ii = np.where(ok)[0]
        for a in range(0, len(ii), 4000):
            q = ii[a:a + 4000]; s = e[c[q][:, None] + np.arange(-w // 2, w // 2)]
            s = s - s.mean(1, keepdims=True); P = np.abs(np.fft.rfft(s * h, axis=1)) ** 2
            L[q] = P[:, (fr >= 3.5) & (fr <= 7)].sum(1) / (P[:, (fr > .7) & (fr < 25)].sum(1) + 1e-6) * np.minimum(1, s.std(1))
        laugh.append(L); t += n
    if not level: raise ValueError("this part of the video has no sound to listen to")
    return np.concatenate(level), np.concatenate(laugh)


def _median(x, n):
    pts = np.arange(0, len(x), max(1, n // 10))
    return np.interp(np.arange(len(x)), pts, [np.median(x[max(0, p - n // 2):p + n // 2 + 1]) for p in pts])


def listen(path, start=0, end=None, limit=24):
    """-> moments [{t, t0, t1, kind, score}] in time order. Clues for the editor, never a verdict on what is funny."""
    level, laugh = features(path, start, end); n = len(level); base = _median(level, 1200); rise = level - base
    spread = max(3.0, float(np.percentile(rise, 90))); smooth = lambda x, k: np.convolve(x, np.ones(k) / k, "same")
    loud = smooth(rise, 6) / spread; lg = smooth(laugh, 12); lg = lg / max(1e-6, float(np.percentile(lg, 97)))
    before = np.array([rise[max(0, i - 40):i + 1].max() for i in range(n)])
    after = np.array([np.percentile(rise[i:i + 20], 80) for i in range(n)])
    hush = np.maximum(0, before - after) / (3 * spread) * (before > spread)
    tracks = dict(loud=np.maximum(0, loud), laugh_like=np.maximum(0, lg) * (rise > 0), sudden_quiet=hush)
    found = []
    for kind, s in tracks.items():
        s = s.copy()
        for _ in range(limit):
            i = int(s.argmax()); v = float(s[i])
            if v < .8: break
            a = b = i
            while a > 0 and s[a - 1] > v * .5: a -= 1
            while b < n - 1 and s[b + 1] > v * .5: b += 1
            found.append(dict(t=start + i * .05, t0=start + a * .05, t1=start + (b + 1) * .05, kind=kind, score=min(v, 3)))
            s[max(0, a - 60):b + 60] = 0
    found.sort(key=lambda m: -m["score"]); out = []
    for m in found:                                            # several clues at one moment make it stronger
        near = next((o for o in out if abs(o["t"] - m["t"]) < 4), None)
        if near is None: out.append(dict(m, kinds=[m["kind"]]))
        elif m["kind"] not in near["kinds"]: near["kinds"].append(m["kind"]); near["score"] += m["score"] * .5
    out = sorted(sorted(out, key=lambda m: -m["score"])[:limit], key=lambda m: m["t"])
    return [dict(t=round(m["t"], 2), from_=round(m["t0"], 2), to=round(m["t1"], 2), heard=m["kinds"], score=round(m["score"], 2)) for m in out]


def falls(path, start, end, most=1800):
    """-> [{t, back, view}] where the game went black for a moment and came back: usually a fall and a restart. view = the half of a split screen."""
    from cuttoedit.engine.gaming_auto import decode
    from cuttoedit.engine.gaming_director import detect
    length = min(end - start, most); raw = decode(path, "-an", "-vf", "fps=20,scale=64:36:flags=fast_bilinear,format=gray", "-f", "rawvideo", start=start, length=length)
    f = np.frombuffer(raw[:len(raw) // 2304 * 2304], np.uint8).reshape(-1, 36, 64); v = _pcm(path, start, length, sr=2000); n = min(len(f), len(v) // 100); out = []
    if n < 60: return out
    f = f[:n]; rms = np.sqrt((v[:n * 100].reshape(-1, 100) ** 2).mean(1)); half = {"left": f[:, 3:33, :32], "right": f[:, 3:33, 32:]}
    for view, other in (("left", "right"), ("right", "left"), ("full", None)):
        x = f[:, 3:33] if other is None else half[view]; move = np.r_[0., np.abs(np.diff(x[:, ::3, ::3].astype(np.int16), axis=0)).mean((1, 2))]
        for e in detect(x.mean((1, 2)), np.full(n, 100.) if other is None else half[other].mean((1, 2)), move, rms)[0]:
            if not any(abs(e["t"] + start - o["t"]) < 1 for o in out): out.append(dict(t=round(start + e["t"], 2), back=round(start + e["end"], 2), view=view))
    return sorted(out, key=lambda e: e["t"])


# ------------------------------------------------------------------ deciding
def _num(v, name, lo, hi):
    try: v = float(v)
    except (TypeError, ValueError): raise ValueError(f"{name} must be a number")
    if not math.isfinite(v) or not lo <= v <= hi: raise ValueError(f"{name} must be between {lo} and {hi}")
    return v


def check(beats, duration):
    """-> (clean beats, problems, notes). Problems stop the edit; notes are questions for the editor."""
    if not isinstance(beats, list) or not 2 <= len(beats) <= 60: raise ValueError("Give 2 to 60 beats")
    out, bad, notes, clock = [], [], [], 0.0
    for i, b in enumerate(beats, 1):
        if not isinstance(b, dict): raise ValueError(f"beat {i} must be an object")
        s, e = _num(b.get("start"), f"beat {i} start", 0, duration), _num(b.get("end"), f"beat {i} end", 0, duration)
        if e - s < .3: raise ValueError(f"beat {i} is shorter than 0.3 s")
        job, move = b.get("job"), b.get("move", "none")
        if job not in JOBS: raise ValueError(f"beat {i}: job must be one of {', '.join(JOBS)}")
        if move not in MOVES: raise ValueError(f"beat {i}: move must be one of {', '.join(MOVES)}")
        for k in ("happens", "why"):
            if len(str(b.get(k, "")).strip()) < 4: bad.append(f"beat {i}: say '{k}' in plain words. No reason means no edit.")
        speed = _num(b.get("speed", .5 if move == "slow_motion" else 1), f"beat {i} speed", .25, 2)
        hit = _num(b.get("hit", s), f"beat {i} hit", s, e)
        zoom = _num(b.get("zoom", {"crash_zoom": 1.9, "push_in": 1.35, "slow_motion": 1.25}.get(move, 1)), f"beat {i} zoom", 1, 2.8)
        at = b.get("at")
        if at is not None:
            if not isinstance(at, (list, tuple)) or len(at) != 2: raise ValueError(f"beat {i}: at must be [x, y] from 0 to 1")
            at = [_num(v, f"beat {i} at", 0, 1) for v in at]
        if b.get("look", "scene") not in ("scene", "face"): raise ValueError(f"beat {i}: look must be scene or face")
        if b.get("music", "auto") not in ("auto", "on", "off"): raise ValueError(f"beat {i}: music must be auto, on or off")
        who = b.get("who")
        if who not in (None, "left", "right", "both"): raise ValueError(f"beat {i}: who must be left, right or both")
        tension = _num(b.get("tension", dict(hook=5, setup=3, fail=8, reaction=6, payoff=9, breather=2).get(job, 6)), f"beat {i} tension", 0, 10)
        d = (e - s) / speed
        out.append(dict(start=s, end=e, hit=hit, job=job, move=move, speed=speed, zoom=zoom, at=at, look=b.get("look", "scene"),
                        music=b.get("music", "auto"), sound=b.get("sound"), text=str(b.get("text") or "").strip()[:90],
                        color=b.get("color", "red"), who=who, tension=tension, hold=bool(b.get("hold")), meme=b.get("meme"), feel=b.get("feel"), happens=str(b.get("happens", "")), why=str(b.get("why", "")),
                        t0=clock, t1=clock + d, h=clock + (hit - s) / speed)); clock += d
    jobs = [b["job"] for b in out]; n = len(out)
    if "payoff" not in jobs: bad.append("There is no payoff. Find the win, the laugh or the last line this story ends on.")
    if sum(b["move"] == "wasted" for b in out) > 1: bad.append("WASTED works once. Keep it for the best fail.")
    if "payoff" in jobs:
        k = n - 1 - jobs[::-1].index("payoff")
        if out[k]["tension"] < max(b["tension"] for b in out): notes.append("Something earlier feels bigger than the payoff. Move the ending, or lower what comes before it.")
        rise = [b["tension"] for b in out[:k] if b["job"] in ("try", "fail")]
        if len(rise) > 2 and rise[-1] <= rise[0]: notes.append("Tension does not grow from the first try to the last. Reorder nothing: cut the weaker middle tries.")
        if k > 1 and max(b["tension"] for b in out[max(0, k - 2):k]) > 8.5 and not any(b["music"] == "off" or b["job"] == "breather" for b in out[max(0, k - 2):k]): notes.append("Take something away just before the payoff: music off, or a breath. Quiet makes it bigger.")
    if any(b["start"] < a["start"] - .01 for a, b in zip(out[1:], out[2:])): notes.append("Beats are out of order. Only the hook should jump ahead.")
    for i, b in enumerate(out):
        if b["job"] == "fail" and b["end"] - b["hit"] < .5 and not (i + 1 < n and jobs[i + 1] in ("reaction", "payoff")):
            notes.append(f"Beat {i + 1}: the fail has no reaction. Show a face, or hold the shot longer.")
    used = [b["sound"] for b in out if b["sound"] and b["sound"] != "none"]
    for s in {s for s in used if used.count(s) > 1 and "bleep" not in s}: notes.append(f"'{s}' plays {used.count(s)} times. Use a different sound.")
    if sum(b["move"] == "crash_zoom" for b in out) > max(2, n * .4): notes.append("Too many crash zooms. Keep the ones where the face changes.")
    if sum(b["move"] != "none" for b in out) > max(2, n * .6): notes.append("Most beats have a move. Let more of them play untouched.")
    if out[0]["t1"] > 4 and not out[0]["text"]: notes.append("The first beat is long and has no text. Can a stranger tell what the goal is?")
    if not 12 <= clock <= 75: notes.append(f"The edit is {clock:.0f} s long. 25 to 50 s usually works.")
    return out, bad, notes


def runs(beats):
    """When the song plays: it stops dead on a fail and comes back on the next beat."""
    out = []
    for b in beats:
        if b["music"] == "off": continue
        stop = b["music"] == "auto" and (b["job"] == "fail" or b["move"] == "wasted")
        a, z = b["t0"], b["h"] if stop else b["t1"]
        if z - a < .15: continue
        if out and abs(out[-1][1] - a) < .02: out[-1][1] = z
        else: out.append([a, z])
    return out


def song_cues(beats, song_hit, song_start=0.0):
    """-> [(from, to, second of the song)]. The run with the payoff is placed so the song's big moment lands on it."""
    pay = next((b["h"] for b in reversed(beats) if b["job"] == "payoff"), None); pos = song_start; out = []
    for a, z in runs(beats):
        if song_hit is not None and pay is not None and a <= pay <= z:
            src = song_hit - (pay - a)
            if src < 0: a, src = a - src, 0.0
            out.append((a, z, src))
        else: out.append((a, z, pos)); pos += z - a
    return out


def own_sound(meme, have, used=()):
    """A meme is half sound: laughing-dog brings its laugh. Music is left out, the video has one song."""
    pool = sorted(x for x in have if meme and x.startswith("meme-" + meme) and not x.endswith("-music"))
    return min(pool, key=lambda x: (list(used).count(x), pool.index(x))) if pool else None


def pick_sounds(beats, have, teaser=0):
    used, out = [], []
    if teaser:                                       # the cold open: a hit, then a rewind into the real start
        boom, back = next((x for x in ("meme-vine-boom", "boom") if x in have), None), next((x for x in ("meme-rewind", "whoosh") if x in have), None)
        if boom: out.append(dict(t=.7, type=boom, vol=.55 if boom.startswith("meme-") else .4)); used.append(boom)
        if back: out.append(dict(t=round(max(0, teaser - .25), 3), type=back, vol=.35))
    for b in beats:
        s = b["sound"]; own = own_sound(b["meme"], have, used) if s in (None, "none") else None
        if own: used.append(own); out.append(dict(t=round(b["h"], 3), type=own, vol=.7)); continue
        if s == "none": continue
        if s:
            s = s if s in have else "meme-" + s
            if s not in have: raise ValueError(f"no sound called '{b['sound']}'. Available: {', '.join(sorted(have))}")
        else:
            kind = b["move"] if b["move"] in SOUNDS else b["job"] if b["job"] in SOUNDS else None
            pool = [x for x in SOUNDS.get(kind, []) if x in have]
            if not pool: continue
            s = min(pool, key=lambda x: (used.count(x), pool.index(x)))
        used.append(s); out.append(dict(t=round(b["h"], 3), type=s, vol=.6 if s.startswith("meme-") else .35))
    return out


def box(text, color, big=False):
    c = COLORS.get(color, COLORS["red"]); plain = text.replace("*", ""); size = (150 if big else 84) if len(plain) <= 14 else 48
    size = min(size, int(740 / max(1, max(map(len, plain.split("\n")))) / .58)); rows = ""
    for line in text.split("\n"):
        parts = [p for p in re.split(r"(\*[^*]+\*)", line) if p]
        rows += (f'<div style="background:#fff;border-radius:{size * .31:.0f}px;padding:{size * .2:.0f}px {size * .48:.0f}px;margin-top:-{size * .12:.0f}px;white-space:pre">' +
                 "".join(f'<span style="color:{c if p[0] == p[-1] == "*" and len(p) > 2 else "#0E0E10"}">{html.escape(p.strip("*"))}</span>' for p in parts) + "</div>")
    return rows, size


def overlay(t0, t1, text, color, y=TOP, big=False):
    """Overlays fade in softly; start early and switch on hard so the words land exactly on the hit."""
    rows, size = box(text, color, big); p = .3; pop = f"scale:calc(1 + .35*(1 - min(1,max(0,var(--t) - {p})/.12)));" if big else ""      # a shouted word lands
    return dict(type="html", layer="front", t0=round(t0 - p, 3), t1=round(t1 + p, 3), html=(
        f'<div style="position:absolute;inset:0;opacity:calc(clamp(0,(var(--t) - {p - .005:.3f})*1000,1)*clamp(0,({p + t1 - t0 - .5 / FPS:.3f} - var(--t))*1000,1))">'
        f'<div style="position:absolute;left:130px;width:820px;top:{y}px;translate:0 -50%;{pop}display:flex;flex-direction:column;align-items:center;'
        f"font:700 {size}px/1.17 'Avenir Next','Montserrat','Inter Tight',sans-serif\">{rows}</div></div>"))


MEMES = env.GAMING / "memes"         # built in: pictures and lines that talk back


def picture(t0, t1, body):
    p = .3
    return dict(type="html", layer="front", t0=round(t0 - p, 3), t1=round(t1 + p, 3), html=
                f'<div style="position:absolute;inset:0;opacity:calc(clamp(0,(var(--t) - {p - .005:.3f})*1000,1)*clamp(0,({p + t1 - t0 - .5 / FPS:.3f} - var(--t))*1000,1))">{body}</div>')


def pictures():
    try: return set(json.loads((MEMES / "sprites.json").read_text(encoding="utf-8")))
    except (OSError, ValueError): return set()


def talks(name):
    """A meme that says a line needs room: it plays big over the game, with the face below."""
    try: return bool(json.loads((MEMES / "sprites.json").read_text(encoding="utf-8")).get(name, {}).get("once"))
    except (OSError, ValueError, AttributeError): return False


def sprite(name, t0, t1, stacked, place=None):
    """An animated meme in a free corner, never over a face. None when no corner is free for long enough to read it."""
    all_ = json.loads((MEMES / "sprites.json").read_text())
    if name not in all_: raise ValueError(f"no meme called '{name}'. Available: {', '.join(all_)}")
    s = all_[name]; c, r = s["cols"], s["rows"]; f = f"mod(round(down,max(0,var(--t) - .3)*{s['fps']},1),{s['frames']})"
    if s.get("once"): t1 = min(t1, t0 + s["frames"] / s["fps"])          # a spoken line ends when it is said
    big = bool(s.get("once")) and stacked; w = 560 if big else 300; h = w * s["h"] / s["w"]; x, y, t1, k = place(t0, t1, w, h, big) if place else (135, (TOP - 60 if stacked else 860) - h, t1, 1); w, h = w * k, h * k
    if t1 - t0 < .6: return None
    return picture(t0, t1, f'<div style="--f:{f};position:absolute;left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px;background-image:url(\'{(MEMES / s["file"]).as_uri()}\');background-repeat:no-repeat;'
                   f'background-size:{c * 100}% {r * 100}%;background-position:calc(mod(var(--f),{c})*{100 / (c - 1):.4f}%) calc(round(down,var(--f)/{c},1)*{100 / (r - 1):.4f}%)"></div>')


def plan(beats, have, music_file=None, stacked=False, teaser=0, place=None, height=None):
    pics = {}
    for i, b in enumerate(beats):                             # no room for the picture means no sound of it either
        if b["meme"] and (MEMES / "sprites.json").exists(): pics[i] = sprite(b["meme"], max(b["h"], b["t0"]), min(b["t1"], b["h"] + (2.2 if "laughing-dog" == b["meme"] or b["meme"].endswith("-cat") else 3.2)), stacked, place and (lambda *a, b=b: place(*a[:4], (TOP if stacked else 1400) if b["text"] else 0, a[4])))
    beats = [dict(b, meme=None) if i in pics and not pics[i] else b for i, b in enumerate(beats)]
    p = dict(template="reaction", captions=[], cards=[], overlays=[], sfx=pick_sounds(beats, have, teaser), shake=[], fx=[], music_choice="none")
    for i, b in enumerate(beats):
        if b["job"] == "fail": p["shake"].append(dict(t=round(b["h"], 3), amp=16))
        if b["move"] == "wasted":
            p["fx"].append(dict(t0=round(b["h"], 3), t1=round(b["t1"] - .5 / FPS, 3), type="bw"))
            if (MEMES / "wasted.png").exists(): p["overlays"].append(picture(b["h"] + .3, b["t1"], f'<img src="{(MEMES / "wasted.png").as_uri()}" style="position:absolute;left:140px;width:800px;top:{TOP - 60 if stacked else 1300}px;translate:0 -50%;scale:calc(1 + .5*(1 - min(1,max(0,var(--t) - .3)/.12)))">'))
            elif not b["text"]: b = dict(b, text="*WASTED*")
        if pics.get(i): p["overlays"].append(pics[i])
        if b["text"]:
            slip = b.get("feel") == "wrong_word"; a = b["h"] if b["job"] in ("fail", "payoff") or b["move"] == "wasted" or slip else b["t0"]
            z = b["t1"] if b["t1"] - a > .8 or i + 1 == len(beats) or beats[i + 1]["text"] else min(beats[i + 1]["t1"], a + 1.2)
            big = slip and len(b["text"].replace("*", "")) <= 8; rows, size = box(b["text"], b["color"], big); lines_ = b["text"].replace("*", "").split("\n")
            y = height(a, z, min(820, size * (.62 * max(map(len, lines_)) + 1)), size * 1.6 * len(lines_)) if height else TOP if stacked else 1400
            p["overlays"].append(overlay(a, z, b["text"], b["color"], y, big))
    p["moments"] = [dict(t=round(min(b["h"] + .7, b["t1"] - .1), 2), label=f"{b['job']} / {b['move']}: {b['happens']}"[:90]) for b in beats]
    if music_file: p.update(music_file=str(music_file), music_vol=1.0)
    return p


# ------------------------------------------------------------------ cutting
def _tempo(speed):
    out = []
    while speed < .5: out.append("atempo=0.5"); speed /= .5
    return ",".join(out + [f"atempo={speed:.4f}"])


def music(song, cues, length, out, dips=(), level=-24):
    """One track with real silence between the pieces, at a level that stays under the voices."""
    import wave
    sr = 48000; x = _pcm(song, sr=sr, ch=2); m = np.zeros((int(length * sr), 2), np.float32)
    act = np.sqrt((x[:len(x) // 4800 * 4800].reshape(-1, 9600) ** 2).mean(1)); act = act[act > act.max() * .05]
    g = 10 ** (level / 20) / max(1e-6, float(np.sqrt((act ** 2).mean())))
    for a, z, s in cues:
        i, n = int(a * sr), int((min(z, length) - a) * sr); p = x[int(s * sr):int(s * sr) + n] * g
        if not len(p): continue
        p = p * min(1, 10 ** (level / 20) / max(1e-6, float(np.sqrt((p ** 2).mean()))))      # a loud chorus stays under the voices too
        p = p.copy(); f = min(len(p), int(.03 * sr)); q = min(len(p), 1440)
        p[-f:] *= np.linspace(1, 0, f)[:, None]; p[:q] *= np.linspace(0, 1, q)[:, None]; m[i:i + len(p)] += p[:len(m) - i]
    v = np.ones(int(length * 20) + 3, np.float32)            # step back where a real laugh or line is the joke
    for a, z in dips: v[max(0, int(a * 20) - 2):int(z * 20) + 2] = .3
    v = np.convolve(np.pad(v, 3, "edge"), np.ones(7) / 7, "valid"); m *= np.interp(np.arange(len(m)) / (sr / 20), np.arange(len(v)), v)[:, None]
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(m, -1, 1) * 32767).astype(np.int16).tobytes())

"""Horizontal 16:9 videos, from a one minute talk to a one hour YouTube video.

The vertical renderer draws every frame in a browser, which is fine for 40 seconds and hopeless for 20 minutes. Here the picture is cut
with ffmpeg, graphics are drawn only while they move, and the video is finished in pieces side by side.

A cut is two lists that share one clock: pics (what you see) and sounds (what you hear). A cutaway changes the picture, never the voice.
"""
import difflib
import hashlib
import json
import math
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from cuttoedit import env
from cuttoedit.engine import direct as dr
from cuttoedit.engine import journey as jy
from cuttoedit.engine import lines as ln
from cuttoedit.engine import reactions as rx

W, H, FPS, SR = 1920, 1080, 30, 48000
TARGET = W / H
PICTURES = {".jpg", ".jpeg", ".png", ".webp"}
FILLERS = {"um", "uh", "erm", "uhm", "umm", "hmm", "mm"}
PACE = dict(flash=.45, short=1.5, normal=2.8, hold=5.0)          # seconds. Wide pictures need longer to be read than a phone screen
SECONDS = dict(title=3.2, lower=4.0, word=1.8, list=7.0, stat=3.0, quote=4.0, product=3.5, step=2.6, place=3.0, cutaway=3.0)
NEEDS = dict(title="text", lower="text", word="text", list="items", stat="value", quote="text", product="text", step="text", place="text", cutaway="file")
LIMIT = dict(title=44, lower=32, word=24, stat=14, quote=130, product=40, step=34, place=28)
frame = lambda t: math.floor(t * FPS + .5) / FPS


# ------------------------------------------------------------------ hearing
def heard(path, language=None):
    """-> [{w, t0, t1}]. Remembered, because listening to an hour of talking takes minutes."""
    p = Path(path); st = p.stat(); key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{st.st_mtime_ns}|{language or 'en'}|1".encode()).hexdigest()[:16]
    f = env.HOME / "heard" / f"{key}.json"
    if f.exists(): return json.loads(f.read_text(encoding="utf-8"))
    whole = [(0, env.duration(p))]
    if language and language != "en":
        if not env.languages_ok(): raise ValueError("This needs the optional language model (564 MB, one time). Ask the user, then call setup_cuttoedit(other_languages=True).")
        words = []
        for s in ln.hear_in(p, whole, language, most=100000):     # this model times lines, not words: share the time by length
            ws = s["say"].split(); size = sum(len(w) + 1 for w in ws) or 1; t = s["t0"]
            for w in ws: d = (s["t1"] - s["t0"]) * (len(w) + 1) / size; words.append(dict(w=w, t0=round(t, 2), t1=round(t + d, 2))); t += d
    else: words = ln.hear(p, whole)
    words.sort(key=lambda w: w["t0"])
    for a, b in zip(words, words[1:]): a["t1"] = round(max(a["t0"] + .04, min(a["t1"], b["t0"])), 2)
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    return words


def split(words, clip, first=0, gap=.7, most=26):
    """Words -> numbered lines. A line is what an editor keeps or drops as one thing."""
    out = []
    for w in words:
        last = out[-1] if out else None
        if last and w["t0"] - last["t1"] < gap and len(last["words"]) < most and not re.search(r"[.?!]$", last["words"][-1]["w"]): last["words"].append(w); last["t1"] = w["t1"]
        else: out.append(dict(n=first + len(out), clip=clip, t0=w["t0"], t1=w["t1"], words=[w]))
    for s in out: s["say"] = " ".join(w["w"] for w in s["words"])
    return out


def marks(lines):
    """-> {line: reason to look twice}: said again straight after, started and stopped, or nothing but a filler."""
    plain = [re.sub(r"[^\w ]", "", s["say"].lower()).split() for s in lines]; out = {}
    for i, a in enumerate(plain):
        if all(w in FILLERS for w in a): out[lines[i]["n"]] = "filler only"; continue
        for j in range(i + 1, min(i + 4, len(plain))):
            b = plain[j]
            if lines[j]["clip"] != lines[i]["clip"] or len(a) < 3: break
            same = difflib.SequenceMatcher(None, a, b[:len(a) + 2], autojunk=False).ratio()
            if same > .74 or (len(a) >= 4 and a[:4] == b[:4]): out[lines[i]["n"]] = f"said again in line {lines[j]['n']}: keep the better one, usually the later"; break
    return out


def numbers(spec, most):
    """'0-4, 7' or [0, 1, '3-5'] -> [0, 1, 2, 3, 4, 7]"""
    out = []
    for part in (spec if isinstance(spec, (list, tuple)) else str(spec).split(",")):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(part))
        if not m: raise ValueError(f"lines must look like '0-4, 7', not {part!r}")
        a, z = int(m[1]), int(m[2] or m[1])
        if z < a or z >= most: raise ValueError(f"lines {part}: this footage has lines 0 to {most - 1}")
        out += range(a, z + 1)
    return out


# ------------------------------------------------------------------ the voice: which pieces are kept
def pieces(ids, lines, pause=.6, fillers=True):
    """Kept lines -> [[clip, start, end, [line numbers]]]. Dead air, fillers and dropped lines go; a breath stays around every piece."""
    runs = []
    for n in ids:
        s = lines[n]
        for k, w in enumerate(s["words"]):
            if fillers and re.sub(r"\W", "", w["w"].lower()) in FILLERS and len(s["words"]) > 1: continue
            r = runs[-1] if runs else None; joined = r and r["at"] in ((n, k - 1), (n - 1, len(lines[n - 1]["words"]) - 1) if k == 0 and n else None)
            if joined and r["clip"] == s["clip"] and w["t0"] - r["t1"] < pause: r["t1"] = w["t1"]
            else: runs.append(dict(clip=s["clip"], t0=w["t0"], t1=w["t1"], ids=[])); r = runs[-1]
            r["at"] = (n, k)
            if n not in r["ids"]: r["ids"].append(n)
    every = {}
    for s in lines: every.setdefault(s["clip"], []).extend(s["words"])
    out = []
    for r in runs:                                                # never let half a dropped word in
        ws = every[r["clip"]]; before = max((w["t1"] for w in ws if w["t1"] <= r["t0"] + .001), default=0); after = min((w["t0"] for w in ws if w["t0"] >= r["t1"] - .001), default=1e9)
        out.append([r["clip"], round(max(0, r["t0"] - .12, (before + r["t0"]) / 2), 3), round(min(r["t1"] + .18, (after + r["t1"]) / 2), 3), r["ids"]])
    return out


def turns(piece, lines, limit):
    """Where the camera may change inside one unbroken piece of talking: at the start of a line, or of a word when a line is very long."""
    _, a, z, ids = piece; out = [a]
    starts = [lines[n]["t0"] for n in ids if a + .5 < lines[n]["t0"] < z - 1]; words = [w["t0"] for n in ids for w in lines[n]["words"] if a + .5 < w["t0"] < z - 1]
    while z - out[-1] > limit * 1.25:
        want = out[-1] + limit; ok = [t for t in starts if out[-1] + limit * .45 < t <= want + limit * .2] or [t for t in words if out[-1] + limit * .45 < t <= want + .6]
        if not ok: break
        out.append(min(ok, key=lambda t: abs(t - want)) - .06)
    return out + [z]


# ------------------------------------------------------------------ the picture: framing
def shape(path):
    im = still(path, .05)
    if im is None: raise ValueError(f"cannot read {Path(path).name}")
    return im.shape[1] / im.shape[0]


def still(path, t):
    if Path(path).suffix.lower() in PICTURES: return cv2.imread(str(path))
    for back in (0, .2, 1):
        r = subprocess.run([env.ffmpeg(), "-v", "error", "-ss", f"{max(0, t - back):.3f}", "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-c:v", "bmp", "-"], capture_output=True).stdout
        if r: return cv2.imdecode(np.frombuffer(r, np.uint8), cv2.IMREAD_COLOR)
    return None


def face(im, model):
    """-> (x, y, height) of the biggest face in 0..1, or None"""
    if im is None or model is None: return None
    h, w = im.shape[:2]; k = 640 / w; s = cv2.resize(im, (640, max(2, round(h * k)))); model.setInputSize((s.shape[1], s.shape[0])); f = model.detect(s)[1]
    f = [r for r in (f if f is not None else []) if r[-1] > .7]
    if not f: return None
    x, y, fw, fh = max(f, key=lambda r: r[3])[:4]
    return float((x + fw / 2) / s.shape[1]), float((y + fh / 2) / s.shape[0]), float(fh / s.shape[0])


def window(ratio, level=1.0, who=None):
    """16:9 window at this zoom. A face sits a little above the middle with room over the hair. None = a vertical clip, shown whole."""
    if ratio < 1.2: return None
    h = min(1, ratio / TARGET) / level
    if who is None: return dr.rect(.5, .5, h, ratio, TARGET)
    x, y, fh = who; h = max(h, min(1, fh * 1.9)); return dr.rect(x * .75 + .5 * .25 if level < 1.05 else x, y + h * .1, h, ratio, TARGET)


# ------------------------------------------------------------------ building a talking video
def talk(sections, hook, lines, looks, rules, persons=None, lead=0.0):
    """-> (pics, sounds, where, chapters, length). where(line, word) gives the second of the finished video."""
    limit = lambda t: rules["longest_open_s"] if t < 45 else rules["longest_s"]; pics, sounds, spans, chapters = [], [], [], []; t = frame(lead); step = 0
    persons = persons or {}; levels = rules["zooms"]
    def say(ids):
        nonlocal t, step
        for p in pieces(ids, lines):
            c = turns(p, lines, limit(t)); a0 = frame(t); first = len(pics)
            for a, z in zip(c, c[1:]):
                level = levels[step % len(levels)]; step += 1; s = frame(t); t += z - a
                pics.append(dict(t0=s, t1=frame(t), clip=p[0], start=a, speed=1, r=window(looks[p[0]], level, persons.get(p[0])), push=1.0, kind="talk"))
            if len(c) == 2 and c[1] - c[0] > 4 and rules.get("drift", True) and pics[first]["r"]: pics[first]["push"] = 1.045
            sounds.append(dict(t0=a0, t1=frame(t), clip=p[0], start=p[1], speed=1, db=-17)); spans.append((p[0], p[1], p[2], a0, tuple(p[3])))
    if lead: pics.append(dict(t0=0.0, t1=t, clip=None, kind="card", color=rules.get("back", "#000000")))
    if hook: say(hook)
    hook_spans = len(spans); long_ = len(sections) > 1
    for i, s in enumerate(sections):
        card = long_ and s.get("title") and rules["chapter"] == "card" and (i or hook)
        if s.get("title"): chapters.append(dict(t=0.0 if not chapters else frame(t), title=s["title"]))
        if card:
            a = frame(t); t = a + rules.get("card_s", 1.8); pics.append(dict(t0=a, t1=frame(t), clip=None, kind="card")); s["card"] = (a, frame(t))
        s["t0"] = frame(t); say(s["ids"]); s["t1"] = frame(t)
    def where(n, word=None):
        s = lines[n]; x = s["t0"]
        if word:
            want = re.sub(r"\W", "", str(word).lower()); hit = next((w for w in s["words"] if re.sub(r"\W", "", w["w"].lower()) == want), None)
            if hit is None: raise ValueError(f"line {n} does not contain the word '{word}'. It says: {s['say']}")
            x = hit["t0"]
        for c, a, z, o, ids in spans[hook_spans:] + spans[:hook_spans]:
            if n in ids and c == s["clip"] and a - .2 <= x <= z: return o + max(0, x - a)
        raise ValueError(f"line {n} is not in the cut, so nothing can be shown on it")
    return pics, sounds, where, chapters, frame(t)


def cutaways(pics, cuts):
    """Put other pictures over the talking. The voice goes on."""
    for c in sorted(cuts, key=lambda c: c["t0"]):
        out = []
        for p in pics:
            if p["t1"] <= c["t0"] or p["t0"] >= c["t1"] or p["kind"] != "talk": out.append(p); continue
            if p["t0"] < c["t0"] - 1e-6: out.append(dict(p, t1=c["t0"]))
            if p["t1"] > c["t1"] + 1e-6: out.append(dict(p, t0=c["t1"], start=p["start"] + (c["t1"] - p["t0"]) * p["speed"]))
        pics = sorted(out + [c], key=lambda p: p["t0"])
    return pics


def film(shots, paths, looks, beats=(), hit=None, people=None):
    """Chosen travel shots (already checked) -> (pics, sounds, length, second of the song at 0)."""
    total, offset = jy.lay(shots, {i: 1e4 if p.suffix.lower() in PICTURES else env.duration(p) for i, p in paths.items()}, beats, hit, PACE); pics, sounds = [], []
    for i, s in enumerate(shots):
        who = (s["focus"][0], s["focus"][1], .12) if s["focus"] else (people or {}).get(i)
        pics.append(dict(t0=s["t0"], t1=s["t1"], clip=s["clip"], start=s["start"], speed=s["speed"], r=window(looks[s["clip"]], 1.0, who), push=1.05 if s["pace"] in ("normal", "hold") else 1.0, kind="shot"))
        if paths[s["clip"]].suffix.lower() not in PICTURES: sounds.append(dict(t0=s["t0"], t1=s["t1"], clip=s["clip"], start=s["start"], speed=s["speed"], db=-19 if s["sound"] else -36))
    return pics, sounds, total, offset


# ------------------------------------------------------------------ graphics
def graphic(g, place, rules, end):
    """One decision -> one drawing with its time. Long words are sent back: nobody reads a paragraph over a voice."""
    kind = g.get("type")
    if kind not in NEEDS: raise ValueError(f"type must be one of {', '.join(NEEDS)}")
    if not g.get(NEEDS[kind]): raise ValueError(f"{kind} needs {NEEDS[kind]}")
    v = str(g[NEEDS[kind]])
    if kind in LIMIT and len(v) > LIMIT[kind]: raise ValueError(f"{kind} '{v[:30]}...' has {len(v)} letters. At most {LIMIT[kind]}.")
    t0 = frame(place); d = rx._num(g.get("for", SECONDS[kind]), f"{kind} for", .8, 20); out = dict(type=kind, t0=t0, t1=frame(min(end, t0 + d)))
    for k in ("text", "note", "value", "side", "number"):
        if g.get(k) is not None: out[k] = str(g[k])[:140]
    if kind == "list":
        items = g["items"]
        if not isinstance(items, list) or not 2 <= len(items) <= 6 or any(len(str(x.get("text", "") if isinstance(x, dict) else x)) > 42 for x in items): raise ValueError("a list has 2 to 6 items of at most 42 letters")
        out["items"] = [str(x["text"] if isinstance(x, dict) else x) for x in items]; out["at"] = [.35 + i * .5 for i in range(len(items))]
    return out


def clash(a, b):
    """Would these two cover each other? The number of a part sits top left and can stay while something else happens on the right."""
    for s, x in ((a, b), (b, a)):
        if s["type"] == "step": return x["type"] in ("title", "card", "step") or (x["type"] in ("product", "word") and x.get("side") == "left")
    return True


def captions(spans, lines, full, most=7):
    """-> caption graphics. spans = [(line number, where function)]"""
    out = []
    for n, where in spans if full else ():
        group = []
        for w in lines[n]["words"] + [None]:
            if w is not None and re.sub(r"\W", "", w["w"].lower()) in FILLERS: continue
            stop = w is None or len(group) >= most or (group and (w["t0"] - group[-1]["t1"] > .5 or re.search(r"[,;:]$", group[-1]["w"]) and len(group) > 3))
            if stop and group:
                try: a = where(n, None) + group[0]["t0"] - lines[n]["t0"]; z = a + group[-1]["t1"] - group[0]["t0"]
                except ValueError: a = None
                if a is not None: out.append(dict(type="caption", t0=frame(max(0, a - .03)), t1=frame(z + .12), text=" ".join(x["w"] for x in group)))
                group = []
            if w is not None: group.append(w)
    for a, b in zip(out, out[1:]):
        if a["t1"] > b["t0"] or b["t0"] - a["t1"] < .25: a["t1"] = max(a["t0"] + .1, b["t0"])
    return out


def busy(g):
    """Seconds (from the start of the drawing) when it moves. Everything between is one picture, drawn once."""
    d = g["t1"] - g["t0"]
    if g["type"] == "caption": return []
    first = dict(title=2.5, place=.85, card=.7).get(g["type"], .07 * len(g["text"].split()) + .4 if g["type"] == "quote" else .62)
    return [(0, first)] + [(a, a + .45) for a in g.get("at", [])] + [(d - .3, d)]


def draw(graphics, style, pick=None):
    """-> one list per graphic of (first frame, last frame, x, y, png). Kept packed: opened, the full cards of a long video would fill the memory. pick = {index: [frames]} draws only those."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=env.chrome(), args=["--force-color-profile=srgb", "--disable-background-networking", "--no-first-run"]); pg = b.new_page(viewport=dict(width=W, height=H))
        pg.goto((env.ENGINE / "templates" / "wide.html").as_uri()); own = env.HOME / "fonts"
        css = "".join(f"@font-face{{font-family:'{f.stem}';src:url('{f.as_uri()}')}}" for f in own.iterdir() if f.suffix.lower() in (".ttf", ".otf", ".woff", ".woff2")) if own.is_dir() else ""
        if css: pg.add_style_tag(content=css)
        pg.evaluate("s => window.look(s)", style)
        for i, g in enumerate(graphics):
            f0, f1 = round(g["t0"] * FPS), round(g["t1"] * FPS); n = f1 - f0; rows = []
            if pick is not None and i not in pick: out.append(rows); continue
            move = {k for a, z in busy(g) for k in range(max(0, math.floor(a * FPS)), min(n, math.ceil(z * FPS) + 1))}; ks = sorted(move | {0} | {k + 1 for k in move if k + 1 < n})
            if pick is not None: ks = sorted({max([k for k in ks if k <= f - f0] or [0]) for f in pick[i]})
            for j, k in enumerate(ks):
                last = (ks[j + 1] if j + 1 < len(ks) else n) - 1; box = pg.evaluate("([g, t]) => window.draw(g, t)", [g, k / FPS])
                if not box: continue
                x, y = max(0, math.floor(box[0])), max(0, math.floor(box[1])); w, h = min(W, math.ceil(box[2])) - x, min(H, math.ceil(box[3])) - y
                if w < 2 or h < 2: continue
                rows.append((f0 + k, f0 + last, x, y, pg.screenshot(omit_background=True, type="png", clip=dict(x=x, y=y, width=w, height=h))))
            out.append(rows)
        b.close()
    return out


def unpack(row):
    """-> x, y, colour already multiplied, 255 - alpha"""
    im = cv2.imdecode(np.frombuffer(row[4], np.uint8), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 3: im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    a = cv2.merge([im[..., 3]] * 3); return row[2], row[3], cv2.multiply(im[..., :3], a, scale=1 / 255), 255 - a


def put(im, drawn):
    x, y, c, a = drawn; h, w = c.shape[:2]; part = im[y:y + h, x:x + w]; cv2.add(cv2.multiply(part, a, scale=1 / 255), c, dst=part)


def bars(im, shape_):
    if shape_: n = round((H - W / shape_) / 2); im[:n] = 0; im[H - n:] = 0


# ------------------------------------------------------------------ one frame, for the review
def _blur(im):
    k = max(W / im.shape[1], H / im.shape[0]) * 1.1; s = cv2.resize(im, None, fx=k / 8, fy=k / 8, interpolation=cv2.INTER_AREA); y, x = (s.shape[0] - H // 8) // 2, (s.shape[1] - W // 8) // 2
    b = cv2.resize(cv2.GaussianBlur(s[y:y + H // 8, x:x + W // 8], (0, 0), 5), (W, H), interpolation=cv2.INTER_CUBIC); return (b * .55).astype(np.uint8)


def whole(im):
    """A vertical clip in a wide video: the whole clip, in front of itself out of focus."""
    b = _blur(im); w = round(im.shape[1] * H / im.shape[0] / 2) * 2; w = min(w, W); h = round(im.shape[0] * w / im.shape[1]); x, y = (W - w) // 2, max(0, (H - h) // 2)
    b[y:y + min(h, H), x:x + w] = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA)[:H]; return b


def _win(p, k): r = p["r"]; z = 1 + (p["push"] - 1) * k; return dr.tighter(r, z) if z > 1 else r


def view(pics, paths, t):
    p = next((p for p in pics if p["t0"] - 1e-6 <= t < p["t1"]), pics[-1])
    if p["clip"] is None: c = p.get("color", "#000000"); return np.full((H, W, 3), [int(c[i:i + 2], 16) for i in (5, 3, 1)], np.uint8)
    im = still(paths[p["clip"]], p["start"] + (t - p["t0"]) * p["speed"])
    if im is None: return np.zeros((H, W, 3), np.uint8)
    return whole(im) if p["r"] is None else dr._show(im, _win(p, (t - p["t0"]) / max(.05, p["t1"] - p["t0"])), (W, H)).copy()


def stills(cut, paths, times):
    fs = [round(t * FPS) for t in times]; gs = cut["graphics"]; pick = {i: [f for f in fs if round(g["t0"] * FPS) <= f < round(g["t1"] * FPS)] for i, g in enumerate(gs)}
    rows = draw(gs, cut["style"], {i: f for i, f in pick.items() if f})
    with ThreadPoolExecutor(4) as ex: ims = list(ex.map(lambda f: view(cut["pics"], paths, f / FPS), fs))
    from cuttoedit.engine import kids
    with kids.Painter(cut.get("slates") or [], (W, H)) as p: ims = [p.put(im, f / FPS) for f, im in zip(fs, ims)]
    for f, im in zip(fs, ims):
        bars(im, cut["style"].get("bars"))
        for r in rows:
            hit = [q for q in r if q[0] <= f <= q[1]]
            if hit: put(im, unpack(hit[-1]))
    return ims


# ------------------------------------------------------------------ the finished video
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-threads", "2"]


def _pipe(out, crf="16"):
    return subprocess.Popen([env.ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *ENC, "-crf", crf, str(out)], stdin=subprocess.PIPE)


def _close(p, what):
    p.stdin.close()
    if p.wait(): raise RuntimeError(f"could not write {what}")


def shoot(p, paths, out):
    """Write one picture of the cut, exactly as many frames as it needs."""
    n = round(p["t1"] * FPS) - round(p["t0"] * FPS)
    if p["clip"] is None:
        subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color=0x{p.get('color', '#000000')[1:]}:s={W}x{H}:r={FPS}", "-frames:v", str(n), *ENC, "-crf", "16", str(out)], check=True); return
    src = Path(paths[p["clip"]])
    if src.suffix.lower() in PICTURES:
        im = cv2.imread(str(src)); k = min(1, 3200 / max(im.shape[:2])); im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im; e = _pipe(out); fixed = whole(im) if p["r"] is None else None
        for i in range(n): e.stdin.write((fixed if fixed is not None else dr._show(im, _win(p, i / n), (W, H))).tobytes())
        return _close(e, "a picture")
    cmd = [env.ffmpeg(), "-v", "error", "-y", "-ss", f"{max(0, p['start']):.3f}", "-t", f"{(n / FPS + .3) * p['speed']:.3f}", "-i", str(src), "-an"]; tail = f"setpts=(PTS-STARTPTS)/{p['speed']},fps={FPS},tpad=stop_mode=clone:stop_duration=3"
    if p["r"] is None:
        vf = (f"[0:v]{tail},split[a][b];[a]scale={W // 8}:{H // 8}:force_original_aspect_ratio=increase,crop={W // 8}:{H // 8},gblur=sigma=5,scale={W}:{H}:flags=bicubic,lutyuv=y=val*0.55[c];"
              f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2[d];[c][d]overlay=(W-w)/2:(H-h)/2,setsar=1")
        subprocess.run(cmd + ["-filter_complex", vf, "-frames:v", str(n), *ENC, "-crf", "16", str(out)], check=True); return
    x, y, w, h = p["r"]
    if p["push"] == 1:
        vf = f"{tail},crop='floor(iw*{w:.5f}/2)*2':'floor(ih*{h:.5f}/2)*2':'iw*{x:.5f}':'ih*{y:.5f}',scale={W}:{H}:flags=bicubic,setsar=1"
        subprocess.run(cmd + ["-vf", vf, "-frames:v", str(n), *ENC, "-crf", "16", str(out)], check=True); return
    im = still(src, p["start"]); k = min(1, 2880 / im.shape[1]); w2, h2 = round(im.shape[1] * k / 2) * 2, round(im.shape[0] * k / 2) * 2; size = w2 * h2 * 3      # a slow push needs parts of a pixel
    r = subprocess.Popen(cmd + ["-vf", f"{tail},scale={w2}:{h2},setsar=1", "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE); e = _pipe(out); cur = im if k == 1 else cv2.resize(im, (w2, h2))
    try:
        for i in range(n):
            buf = r.stdout.read(size)
            if len(buf) == size: cur = np.frombuffer(buf, np.uint8).reshape(h2, w2, 3)
            e.stdin.write(dr._show(cur, _win(p, i / n), (W, H)).tobytes())
    finally: r.kill(); r.wait(); r.stdout.close()
    _close(e, "a picture")


def count(path):
    c = cv2.VideoCapture(str(path)); n = int(c.get(cv2.CAP_PROP_FRAME_COUNT)); c.release(); return n


def voice(sounds, paths, length, out):
    """All the real sound, each piece at an even level, written piece by piece so an hour fits in memory."""
    n = round(length * SR); pos = 0
    with wave.open(str(out), "wb") as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(SR)
        def quiet(k):
            while k > 0: f.writeframes(bytes(4 * min(k, SR * 10))); k -= min(k, SR * 10)
        for s in sounds:
            a, m = round(s["t0"] * SR), round((s["t1"] - s["t0"]) * SR); quiet(a - pos); pos = max(pos, a)
            try: x = rx._pcm(paths[s["clip"]], s["start"], m / SR * s["speed"] + .05, sr=SR, ch=2).copy()
            except ValueError: x = np.zeros((0, 2), np.float32)
            if s["speed"] != 1 and len(x): q = np.arange(m) * s["speed"]; x = np.stack([np.interp(q, np.arange(len(x)), x[:, c]) for c in (0, 1)], 1).astype(np.float32)
            x = x[:m]
            if len(x) > 960:
                k = len(x) // 2400; loud = np.percentile(np.sqrt((x[:k * 2400].reshape(k, -1) ** 2).mean(1)), 80) if k > 3 else .05
                x *= min(10 ** (s["db"] / 20) / max(.001, loud), 6); e = 480; x[:e] *= np.linspace(0, 1, e)[:, None]; x[-e:] *= np.linspace(1, 0, e)[:, None]
            f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()); pos += len(x); quiet(a + m - pos); pos = max(pos, a + m)
        quiet(n - pos)


def effects(cues, length, out):
    """Small sounds under the graphics, in one track."""
    n = round(length * SR) + SR; x = np.memmap(out, "<i2", "w+", shape=(n, 2)); have = {}
    for t, name, vol in cues:
        if name not in have:
            p = env.sfx_path(name); have[name] = rx._pcm(p, sr=SR, ch=2) if p.exists() else None
        s = have[name]
        if s is None: continue
        a = round(t * SR); part = x[a:a + len(s)]; part[:] = np.clip(part + s[:len(part)] * vol * 32767, -32767, 32767).astype("<i2")
    x.flush(); del x


def finish(cut, paths, work, out, say=lambda s: None):
    """Render a cut. work = a folder for the parts."""
    work = Path(work); work.mkdir(parents=True, exist_ok=True); pics, total = cut["pics"], cut["length"]; files = [work / f"p{i:04d}.mp4" for i in range(len(pics))]; done = [0]
    def one(i):
        shoot(pics[i], paths, files[i]); need = round(pics[i]["t1"] * FPS) - round(pics[i]["t0"] * FPS); got = count(files[i])
        if got != need: raise RuntimeError(f"picture {i + 1} has {got} frames instead of {need}")
        done[0] += 1; say(f"cutting {done[0]}/{len(pics)}")
    with ThreadPoolExecutor(3) as ex: list(ex.map(one, range(len(pics))))
    say("drawing graphics"); rows = sorted((r for g in draw(cut["graphics"], cut["style"]) for r in g), key=lambda r: r[0]); order = {id(r): i for i, r in enumerate(rows)}; frames = round(total * FPS); size = W * H * 3; done[0] = 0
    slates = cut.get("slates") or []
    def burn(i, painter):                                                 # only pictures that carry a graphic are written again
        a, z = round(pics[i]["t0"] * FPS), round(pics[i]["t1"] * FPS); mine = [r for r in rows if r[0] < z and r[1] >= a]; f = work / f"b{i:04d}.mp4"; drawn = {}
        if mine or any(s["t0"] * FPS < z and s["t1"] * FPS > a for s in slates) or cut["style"].get("bars"):
            r = subprocess.Popen([env.ffmpeg(), "-v", "error", "-i", str(files[i]), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE); e = _pipe(f, "18")
            try:
                for k in range(a, z):
                    buf = r.stdout.read(size)
                    if len(buf) < size: raise RuntimeError(f"picture {i + 1} ends early, at {k / FPS:.1f} s")
                    im = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy(); im = painter.put(im, k / FPS); bars(im, cut["style"].get("bars"))
                    now = sorted((q for q in mine if q[0] <= k <= q[1]), key=lambda q: order[id(q)]); drawn = {id(q): drawn.get(id(q)) or unpack(q) for q in now}
                    for q in now: put(im, drawn[id(q)])
                    e.stdin.write(im.tobytes())
            finally: r.kill(); r.wait(); r.stdout.close()
            _close(e, "a part"); files[i].unlink()
        else: f = files[i]
        done[0] += 1; say(f"adding graphics {done[0]}/{len(pics)}"); return f
    from cuttoedit.engine import kids
    parts = kids.each(len(pics), slates, (W, H), burn)
    lst = work / "list.txt"; lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in parts), encoding="utf-8"); say("mixing sound")
    voice(cut["sounds"], paths, total, work / "voice.wav"); effects(cut["cues"], total, work / "fx.raw")
    args = ["-i", str(work / "voice.wav"), "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", str(work / "fx.raw")]; talky = cut["kind"] == "talk"; song = cut.get("song")
    chain = ["[0:a]highpass=f=80,acompressor=threshold=-20dB:ratio=3:attack=5:release=80[v]" if talky else "[0:a]anull[v]"]; mix = "[v][1:a]"; k = 2
    if song:
        x = rx._pcm(song["file"], song["from"], 60, sr=16000); act = np.sqrt((x[:len(x) // 1600 * 1600].reshape(-1, 1600) ** 2).mean(1)) if len(x) >= 1600 else np.array([.1]); loud = 20 * math.log10(max(1e-4, float(np.percentile(act, 70))))
        args += (["-stream_loop", "-1"] if talky else []) + ["-ss", f"{song['from']:.3f}", "-i", str(song["file"])]; late = round(song["late"] * 1000)
        chain += [f"[2:a]aresample={SR},aformat=channel_layouts=stereo,volume={(-31 if talky else -17) - loud:.1f}dB,afade=t=in:d=0.4,adelay={late}|{late}[m0]"]
        if talky: chain = [chain[0].replace("[v]", "[v0];[v0]asplit=2[v][key]"), *chain[1:], "[m0][key]sidechaincompress=threshold=0.03:ratio=3:attack=60:release=900[m]"]
        mix = "[v][1:a]" + ("[m]" if talky else "[m0]"); k = 3
    pre = work / "mix.wav"
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", *args, "-filter_complex", ";".join(chain) + f";{mix}amix=inputs={k}:normalize=0:duration=first,afade=t=out:st={max(0, total - .5):.3f}:d=0.5[a]", "-map", "[a]", "-t", f"{total:.4f}", str(pre)], check=True)
    meas = subprocess.run([env.ffmpeg(), "-i", str(pre), "-af", "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True, text=True).stderr; found = re.findall(r"I:\s+(-?[\d.]+) LUFS", meas); gain = min(20.0, -14 - float(found[-1])) if found and float(found[-1]) > -60 else 0
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(pre), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false", "-ar", str(SR), "-c:a", "aac", "-b:a", "256k",
                    "-movflags", "+faststart", "-t", f"{total:.4f}", str(out)], check=True)
    import shutil; shutil.rmtree(work, ignore_errors=True); return count(out), frames


# ------------------------------------------------------------------ judging and handing over
def measure(pics, graphics, length, rules):
    """The rhythm a viewer feels, against finished videos of this kind."""
    cuts = [p["t0"] for p in pics[1:]]; ev = sorted({0.0, length, *cuts, *(g["t0"] for g in graphics if g["type"] != "caption"), *(g["t0"] + a for g in graphics for a in g.get("at", []))}); gaps = [(b - a, a) for a, b in zip(ev, ev[1:])]
    first = min(60, length); rate = lambda a, z: round(sum(a <= c < z for c in cuts) / max(1, z - a) * 60, 1); still_, at = max(gaps)
    out = dict(length_s=round(length, 1), pictures=len(pics), cuts_per_min_first_minute=rate(0, first), cuts_per_min_after=rate(first, length) if length > 75 else None, longest_without_change_s=round(still_, 1), at_s=round(at, 1), aim=rules["aim"]); notes = []
    lo, hi = rules["open_per_min"]
    if length > 20 and out["cuts_per_min_first_minute"] < lo: notes.append(f"The first minute has {out['cuts_per_min_first_minute']} cuts. Videos like this have {lo} to {hi}. Add cutaways or drop slow lines.")
    if still_ > rules["still_s"]: notes.append(f"Nothing changes for {still_:.0f} s at {clock(at)}. Show something there: a cutaway, a word, a list.")
    return out, notes


def clock(t): t = int(t); return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def chapter_text(chapters, length):
    """YouTube reads chapters from the description: the first at 0:00, at least three, each 10 seconds or longer."""
    ch = [c for i, c in enumerate(chapters) if (chapters[i + 1]["t"] if i + 1 < len(chapters) else length) - c["t"] >= 10]
    return "" if len(ch) < 3 else "\n".join(f"{clock(0 if not i else c['t'])} {c['title']}" for i, c in enumerate(ch)) + "\n"


def srt(caps):
    stamp = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{round(t % 1 * 1000) % 1000:03d}"
    return "".join(f"{i}\n{stamp(c['t0'])} --> {stamp(c['t1'])}\n{c['text']}\n\n" for i, c in enumerate(caps, 1))

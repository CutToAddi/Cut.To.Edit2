"""Kids Pop inside the horizontal engine: slates and stickers on the clock of the finished cut, drawn frame by frame while the video is written."""
import contextlib
import json
import os
import tempfile
import threading
from pathlib import Path

import cv2
import numpy as np

from cuttoedit import env
from cuttoedit.engine import kids_cards as kc
from cuttoedit.engine import kids_check

HOME = Path(kc.HERE)
MUSIC = HOME / "music" / "kids-ukulele-loop.ogg"
STICKERS = ("tag", "title", "bubble", "step", "name", "circle", "character")
NEEDS = dict(hero=("title", "art"), items=("items",), choice=("items",), number=("value",), timer=("to", "art"), chain=("items",), track=("moves",), speaker=("title",), tag=("text",), title=("text",), bubble=("text",),
             step=("art", "text"), name=("text",), circle=(), character=("art",))
FIELDS = """Every slate: {"type", "line": where it starts, "word": the exact word inside that line (optional), and its end: "for" seconds, or "to_line" (until the end of that line). Without an end it lasts as long as its line.
Full screen:
hero: title (text or 2 lines), art; optional tag, badge, badge_color, extras (up to 4 art names), rays, title_scale. One thing, a warning, a definition.
items: title, items = 2 to 8 of {art, label, at, color, mark}; mark is yes or no. A list, or do and don't.
choice: items = 2 of {art, label, at, color}; optional title, joiner ("or"), numbers false.
number: top, value, unit, at (3 times), and art or clock_hours.
timer: title, to, unit, art, from_at, to_at. Counts up.
chain: title, items = 2 to 4 of {art, label, at, color}; optional footer. First this, then that.
track: title, moves = list of {to: left, center, right, top or bottom, at, label}. A baby's eyes follow a card.
speaker: title, color; optional art, tags = list of {text, at, color}, window [x, y, w, h] from 0 to 1. The talking shot goes on in a rounded window; without window it finds the face.
On the talking shot: tag (text), step (art, number, text), bubble (text), title (text), name (text, role), circle (w, h), character (art). All take x and y from 0 to 1, size and color.
All full-screen slates: bg (sky, mint, peach, lilac, butter, pink, lime, sun), title_at, art_at.
Times (at, title_at, art_at, tag_at, badge_at ...) are "~soap" = when the word soap is said, or "~soap+0.3". Nothing may appear before it is said.
Colours: orange, red, blue, green, cyan, purple, yellow, navy, grey, white."""


def characters(search=None):
    """-> {category: [names]}, or only what matches the words"""
    cs = json.loads((HOME / "assets.json").read_text(encoding="utf-8"))["characters"]; out = {}; want = str(search or "").lower().replace(",", " ").split()
    for c in cs:
        if not want or any(w in f"{c['name']} {c['category']} {c['search']}".lower() for w in want): out.setdefault(c["category"], []).append(c["name"])
    return out


def window(r, who):
    """The rounded window of a speaker slate, around the face in this picture."""
    x = (who[0] - r[0]) / r[2] if who and r else .5; y = (who[1] - r[1]) / r[3] if who and r else .4; w = .31; return [round(min(.66, max(.03, x - w / 2)), 3), round(min(.25, max(.06, y - .32)), 3), w, .665]


def scenes(slates, where, lines, kept, view, title, logo, lead, total, end_s):
    """Decisions on lines -> scenes in seconds of the finished video. -> (scenes, problems)"""
    out, bad = [], []
    for i, s in enumerate(slates):
        try:
            if not isinstance(s, dict) or s.get("type") not in NEEDS: raise ValueError(f"type must be one of {', '.join(NEEDS)}")
            for k in NEEDS[s["type"]]:
                if s.get(k) in (None, "", []): raise ValueError(f"{s['type']} needs {k}")
            n = s.get("line"); m = s.get("to_line", n)
            for q in (n, m):
                if not isinstance(q, int) or not 0 <= q < len(lines): raise ValueError("line must be the number of a line")
                if q not in kept: raise ValueError(f"line {q} is not in the cut, so nothing can be shown on it")
            t0 = max(lead, where(n, s.get("word")) - .15); last = lines[m]; t1 = t0 + float(s["for"]) if s.get("for") else where(m) + last["t1"] - last["t0"] + .15
            if t1 - t0 < 1.2: t1 = t0 + 1.8
            x = {k: v for k, v in s.items() if k not in ("line", "word", "to_line", "for")}; x.update(t0=t0, t1=min(t1, total), number_in_list=i)
            if x["type"] == "speaker" and not x.get("window"): x["window"] = window(*view((t0 + t1) / 2))
            out.append(x)
        except (ValueError, TypeError) as e: bad.append(f"Slate {i}: {e}")
    out.sort(key=lambda s: s["t0"]); full = [s for s in out if s["type"] not in STICKERS]
    for a, b in zip(full, full[1:]):                             # slates that nearly touch must touch: a short look at the footage is a flash
        if b["t0"] - a["t1"] < .8: a["t1"] = b["t0"]
        if a["t1"] - a["t0"] < 1: bad.append(f"Slates {a['number_in_list']} and {b['number_in_list']} start {b['t0'] - a['t0']:.1f} s apart. Give each at least 2 s, or make them one slate.")
    if full and full[0]["t0"] - lead < .8: full[0]["t0"] = lead
    if full and total - full[-1]["t1"] < .8: full[-1]["t1"] = total
    for s in out:
        if s["type"] in STICKERS and any(f["t0"] < s["t1"] - .3 and s["t0"] < f["t1"] - .3 for f in full): bad.append(f"Slate {s['number_in_list']}: a {s['type']} belongs on the talking shot, but a full-screen slate is there.")
    mark = dict(type="logo", bg="sun", **(dict(image=logo) if logo else dict(title=title)))
    if lead: out = [dict(mark, t0=0.0, t1=lead, art=["doctor", "baby"]), *out, dict(mark, t0=total, t1=total + end_s, art=["mom_baby", "baby"])]
    return out, bad


def build(sc, words, logo=None):
    """-> (slates to draw, sounds, problems, notes)"""
    sc = [{k: v for k, v in s.items() if k != "number_in_list"} for s in sc]; data = dict(scenes=sc, lead_in=0, **(dict(logo=str(logo)) if logo else {}))
    try:
        found = kids_check.check(data, words)[0]; bad = [f"{int(t // 60)}:{t % 60:04.1f} {m}" for l, t, m in found if l == "FIX"]; notes = [f"{int(t // 60)}:{t % 60:04.1f} {m}" for l, t, m in found if l == "LOOK" and "no logo card" not in m]
        if bad: return [], [], bad, notes
        o = kc.build(json.loads(json.dumps(data)), words, "16:9")
    except SystemExit as e: return [], [], [str(e)], []
    except (KeyError, TypeError, IndexError, ValueError) as e: return [], [], [f"A slate has a missing or wrong field: {e!r}"], []
    full = [s for s in sc if s["type"] in kc.TYPES]; small = [s for s in sc if s["type"] not in kc.TYPES]; text = lambda s: " ".join(s["title"]) if isinstance(s.get("title"), list) else str(s.get("title") or s.get("text") or s.get("value") or "")
    both = [dict(c, card=True, solid=s["type"] != "speaker", type=s["type"], text=text(s)) for c, s in zip(o["cards"], full)] + [dict(c, card=False, solid=False, type=s["type"], text=text(s)) for c, s in zip(o["overlays"], small)]
    return both, [(f["t"], f["type"], f["vol"] * 2) for f in o["sfx"]], [], notes


PAGE = """<!DOCTYPE html><meta charset="utf-8"><body style="margin:0;overflow:hidden;background:transparent">%s<script>
const L=[...document.querySelectorAll(".L")];function go(t){for(const e of L){const a=+e.dataset.a,k=t>=a&&t<+e.dataset.b;e.style.display=k?"":"none";if(k)e.style.setProperty("--t",t-a)}}
async function warm(){await document.fonts.load("60px KidsPop");await document.fonts.load("60px KidsPopHi","\\u0905");await document.fonts.ready;const u=new Set([...document.querySelectorAll(".a")].map(e=>(e.style.backgroundImage.match(/url\\("?(.+?)"?\\)/)||[])[1]).filter(Boolean));await Promise.all([...u].map(s=>{const i=new Image();i.src=s;return i.decode()}))}</script>"""


class Painter:
    """One browser, for one thread. put(picture, second) draws whatever belongs there."""
    def __init__(self, slates, size): self.slates, self.size, self.pw, self.browser, self.file, self.now = slates, size, None, None, None, None
    def __enter__(self): return self
    def __exit__(self, *a):
        # The browser may never have started. Tidying up must not hide the real error, or leave Playwright running.
        for done in (self.browser and self.browser.close, self.pw and self.pw.stop, self.file and (lambda: os.unlink(self.file))):
            if done:
                with contextlib.suppress(Exception): done()

    def solid(self, t):
        """True when a slate hides the footage completely, so that nothing has to shine through."""
        return any(s["solid"] and s["t0"] + .55 < t < s["t1"] - .35 for s in self.slates)

    def put(self, im, t):
        near = [s for s in self.slates if s["t0"] - 1 < t < s["t1"] + 1]; here = [s for s in near if s["t0"] <= t < s["t1"]]
        if not here: return im
        if self.pw is None:
            from playwright.sync_api import sync_playwright
            self.pw = sync_playwright().start(); self.browser = self.pw.chromium.launch(executable_path=env.chrome(), args=["--force-color-profile=srgb", "--disable-background-networking", "--no-first-run"])
            self.page = self.browser.new_page(viewport=dict(width=self.size[0], height=self.size[1])); h, self.file = tempfile.mkstemp(suffix=".html"); os.close(h)
        if self.now is None or any(id(s) not in self.now for s in here):
            self.now = {id(s) for s in near}
            html = "".join(f'<div class="{"card " if s["card"] else ""}L" data-a="{s["t0"]}" data-b="{s["t1"]}" style="position:absolute;inset:0;display:none">{"<div class=abs></div>" * 2 if s["card"] else ""}{s["html"]}</div>' for s in sorted(near, key=lambda s: not s["card"]))
            Path(self.file).write_text(PAGE % html, encoding="utf-8"); self.page.goto(Path(self.file).as_uri()); self.page.evaluate("warm()")
        self.page.evaluate("go(%r)" % t)
        if self.solid(t): return cv2.imdecode(np.frombuffer(self.page.screenshot(type="jpeg", quality=96), np.uint8), cv2.IMREAD_COLOR)
        p = cv2.imdecode(np.frombuffer(self.page.screenshot(type="png", omit_background=True), np.uint8), cv2.IMREAD_UNCHANGED)
        if p.shape[2] == 3: return p
        a = cv2.merge([p[..., 3]] * 3); return cv2.add(cv2.multiply(p[..., :3], a, scale=1 / 255), cv2.multiply(im, 255 - a, scale=1 / 255))


def each(count, slates, size, work):
    """Run work(i, painter) for every i on three threads. Every thread keeps its own browser open."""
    todo, lock, out, wrong = list(range(count))[::-1], threading.Lock(), [None] * count, []
    def go():
        try:
            with Painter(slates, size) as p:
                while not wrong:
                    with lock:
                        if not todo: return
                        i = todo.pop()
                    out[i] = work(i, p)
        except Exception as e: wrong.append(e)
    ts = [threading.Thread(target=go, daemon=True) for _ in range(min(3, count))]; [t.start() for t in ts]; [t.join() for t in ts]
    if wrong: raise wrong[0]
    return out

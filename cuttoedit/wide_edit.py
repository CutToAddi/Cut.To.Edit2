"""MCP tools for horizontal 16:9 and long-form videos: read the footage as numbered lines, decide, review, render."""
import json
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from cuttoedit import env
from cuttoedit import journey_edit as je
from cuttoedit.engine import journey as jy
from cuttoedit.engine import kids
from cuttoedit.engine import wide as wd

PAGE = 220
QUESTIONS = dict(
    hook="Play the first 15 seconds in your head. What does a stranger want to know now, and did nothing polite come before it?",
    promise="Does every part answer one question? Which part could go without anybody missing it?",
    drag="Where would a bored viewer leave? What did you cut or show there?",
    sense="Read the kept lines in order. Does any sentence start in the middle, repeat, or point at something you removed?",
    graphics="Does every graphic show what is being said at that second, in the speaker's own words, and nothing anybody made up?",
    faces="Is every face whole, never under a word, a list or a caption?",
    rhythm="Is the first minute clearly quicker than the middle, and is there a place to breathe?",
    ending="Does it stop right after the last answer?")
FILM = dict(
    hook="Would the first 5 seconds make somebody stop? Is there a person, or a question?",
    feeling="Without sound, could a stranger say what this trip felt like?",
    people="Do we get to know somebody, or only see places?",
    weakest="Which shot is only pretty? Would the film be better without it?",
    links="Does every cut have a reason: same shape, same colour, a look and what it sees?",
    framing="Is every horizon calm and every face whole inside the wide frame and its bars?",
    text="Is there as little text as possible, and is every place name right?",
    ending="Does the last picture make you want to see the first one again?")


def styles(server): return {k: t for k, t in server._templates().items() if "wide" in t}


def style_of(server, tid):
    T = styles(server)
    if tid not in T: raise ValueError("template must be one of: " + "; ".join(f"{k} = {t['tagline']}" for k, t in T.items()))
    return T[tid]


def files(server, names):
    if isinstance(names, str): names = [names]
    return [server._resolve_file(n, server.VIDEO_EXT | server.IMAGE_EXT, "clip") for n in names]


def detector():
    if not env.FACE_MODEL.is_file(): return None
    from cuttoedit.engine import composition
    return composition.detector()


def read(paths, language=None):
    """All clips as one numbered script."""
    lines = []
    for i, p in enumerate(paths, 1):
        if p.suffix.lower() in wd.PICTURES: continue
        try: words = wd.heard(p, language)
        except ValueError as e:
            if "no readable sound" not in str(e): raise
            words = []
        lines += wd.split(words, i, len(lines))
    return lines


def sheet(server, ims, labels, cols=5, w=300):
    tiles = []
    for im, text in zip(ims, labels):
        t = np.zeros((round(w * 9 / 16) + 20, w, 3), np.uint8); k = min(w / im.shape[1], (t.shape[0] - 20) / im.shape[0]); s = cv2.resize(im, (round(im.shape[1] * k), round(im.shape[0] * k)), interpolation=cv2.INTER_AREA)
        x = (w - s.shape[1]) // 2; t[20:20 + s.shape[0], x:x + s.shape[1]] = s; cv2.putText(t, text, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, .42, (235, 235, 235), 1, cv2.LINE_AA); tiles.append(t)
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    return server.Image(data=cv2.imencode(".jpg", np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]), [cv2.IMWRITE_JPEG_QUALITY, 84])[1].tobytes(), format="jpeg")


def find(server, clips, extra, language, from_line):
    st = env.status()
    if not st["speech_model"]: raise RuntimeError("run setup_cuttoedit first")
    paths = files(server, clips); more = files(server, extra or []); lines = read(paths, language); say = wd.marks(lines); page = lines[from_line:from_line + PAGE]; model = detector()
    info = dict(clips=[dict(number=i, file=p.name, seconds=None if p.suffix.lower() in wd.PICTURES else round(env.duration(p), 1), vertical=wd.shape(p) < 1.2) for i, p in enumerate(paths, 1)],
                talking_s=round(sum(s["t1"] - s["t0"] for s in lines)), lines_total=len(lines), lines=[f"{s['n']} [{s['clip']} {wd.clock(s['t0'])}] {s['say']}" + (f"  <<{say[s['n']]}>>" if s["n"] in say else "") for s in page])
    if from_line + PAGE < len(lines): info["more"] = f"call find_story again with from_line={from_line + PAGE}"
    if from_line: return [json.dumps(info, ensure_ascii=False)]
    ims, labels = [], []; each = max(2, 15 // len(paths))
    for i, p in enumerate(paths, 1):
        d = 0 if p.suffix.lower() in wd.PICTURES else env.duration(p)
        for t in np.linspace(d * .04, d * .94, each) if d else [0]:
            im = wd.still(p, float(t))
            if im is not None: ims.append(im); labels.append(f"{i}: {wd.clock(t)}")
    if more:
        with ThreadPoolExecutor(3) as ex: seen = list(ex.map(lambda p: dict(stretches=[]) if p.suffix.lower() in wd.PICTURES else jy.look(p, most=3), more))
        info["extra"] = [dict(file=p.name, best=[r["start"] for r in s["stretches"]], picture=p.suffix.lower() in wd.PICTURES) for p, s in zip(more, seen)]
        for p, s in zip(more, seen):
            im = wd.still(p, s["stretches"][0]["start"] + .5 if s["stretches"] else 0)
            if im is not None: ims.append(im); labels.append(p.name[:34])
    info.update(templates={k: t["tagline"] for k, t in styles(server).items()}, learned=json.loads((env.PKG / "wide.json").read_text(encoding="utf-8")), graphics={k: f"needs {v}" + (f", at most {wd.LIMIT[k]} letters" if k in wd.LIMIT else "") for k, v in wd.NEEDS.items()}, next=(
        "Read every line before you decide. 1) Write in one sentence what this video gives the viewer. 2) Choose the hook: one or two lines from anywhere that raise the biggest question. "
        "3) Group the lines you keep into parts; each part answers one question and has a short title. Drop repeats, false starts, greetings and side roads. Lines marked << >> were probably said twice. "
        "4) Put graphics only on lines that name a thing, a number or a turn, in the speaker's own words. 5) Call cut_wide. Ask the user at most one question: what should people do or feel at the end? "
        "No talking in the clips? Use find_shots to see them, then cut_wide with shots and template wide-travel." if lines else
        "Nobody talks here. Use find_shots to look at the clips, then cut_wide with shots, feeling, opening and ending, template wide-travel. If somebody does talk in Hindi, Marathi or another language, pass language."))
    return [json.dumps(info, ensure_ascii=False)] + ([sheet(server, ims[:40], labels)] if ims else [])


FIELDS = ("template", "clips", "language", "sections", "hook", "visuals", "title", "captions", "song", "song_hit", "shots", "feeling", "opening", "ending", "accent", "slates", "logo")


def merge(old, new, change):
    """Keep every earlier decision that was not mentioned. Saves sending a long video's plan again for one small change."""
    r = dict(old); r.update({k: v for k, v in new.items() if v is not None}); key = "slates" if r.get("template") == "kids-pop" else "visuals"; vs = list(r.get(key) or [])
    if change:
        if not isinstance(change, dict) or set(change) - {"remove", "change", "add"}: raise ValueError('change_visuals looks like {"remove": [3], "change": {"5": {"text": "new"}}, "add": [{...}]}')
        bad = [i for i in [*change.get("remove", []), *map(int, change.get("change", {}))] if not 0 <= int(i) < len(vs)]
        if bad: raise ValueError(f"there is no visual {bad}. They are numbered 0 to {len(vs) - 1}")
        for i, c in change.get("change", {}).items(): vs[int(i)] = {**vs[int(i)], **c}
        vs = [v for i, v in enumerate(vs) if i not in {int(x) for x in change.get("remove", [])}] + list(change.get("add", [])); r[key] = vs
    return r


def plan(server, r):
    """Decisions -> (cut, paths, problems, notes). Nothing is written."""
    T = style_of(server, r.get("template")); rules = T["wide"]["rules"]; style = json.loads(json.dumps(T["wide"]["style"])); bad, notes = [], []
    if r.get("accent"):
        if not server._hex_bgr(r["accent"]): raise ValueError("accent must look like #FF5B2E")
        style["theme"]["accent"] = "#" + str(r["accent"]).lstrip("#"); b, g, x = server._hex_bgr(r["accent"]); style["theme"]["onAccent"] = "#111111" if .3 * x + .59 * g + .11 * b > 150 else "#ffffff"
    if not r.get("clips"): raise ValueError("clips are missing")
    paths = dict(enumerate(files(server, r["clips"]), 1)); looks = {i: wd.shape(p) for i, p in paths.items()}; track = m = None; loud = None; late = 0.0; start = 0.0; model = detector(); cues = []; chapters = []
    pop = r.get("template") == "kids-pop"; slates = []; logo = server._resolve_file(r["logo"], server.IMAGE_EXT, "logo").resolve().as_uri()[7:] if r.get("logo") else None
    if not pop and (r.get("slates") or logo): raise ValueError("slates and logo belong to template kids-pop")
    if pop and not r.get("slates"): raise ValueError("kids-pop needs slates. Call kids_pop_guide, then decide one for every idea.")
    if pop and r.get("shots"): raise ValueError("kids-pop needs somebody talking")
    if pop and any(v.get("type") != "cutaway" for v in r.get("visuals") or []): raise ValueError("In kids-pop words and pictures are slates. visuals may only hold cutaways.")
    if r.get("song") and r["song"] != "none": track, m, loud = je.hear_song(server, r["song"])
    elif pop and not r.get("song"): track = kids.MUSIC
    if r.get("shots"):
        clean, bad, more = jy.check(r["shots"], {i: 1e4 if p.suffix.lower() in wd.PICTURES else env.duration(p) for i, p in paths.items()}, r.get("feeling"), r.get("opening"), r.get("ending"), 300)
        notes += [n for n in more if "15 to 40" not in n]
        if bad: return None, paths, bad, notes
        who = {i: wd.face(wd.still(paths[s["clip"]], s["start"] + .4), model) for i, s in enumerate(clean) if s["job"] == "person"}
        pics, sounds, total, offset = wd.film(clean, paths, looks, m["beats"] if m else (), (loud if r.get("song_hit") is None else float(r["song_hit"])) if track else None, {k: v for k, v in who.items() if v})
        late, start = max(0.0, -offset), max(0.0, offset); graphics = [wd.graphic(dict(type="place", text=s["text"]), s["t0"] + .3, rules, max(s["t1"], s["t0"] + 2)) for s in clean if s["text"]]; kind = "film"; moment = next(s["t0"] for s in clean if s["moment"])
        if r.get("title"): at = pics[1]["t0"] if len(pics) > 1 and pics[0]["t1"] < 2 else .6; graphics.append(wd.graphic(dict(r["title"] if isinstance(r["title"], dict) else dict(text=r["title"]), type="title"), at, rules, total))
        if r.get("visuals"): notes.append("visuals belong to talking videos. In a film, give a shot its text instead.")
        lines = []; labels = [(s["t0"] + .7 * (s["t1"] - s["t0"]), f"{s['job']} {s['pace']}") for s in clean]; where = None; caps = []; extra = dict(moment_at=round(moment, 1))
    else:
        if not r.get("sections"): raise ValueError("Give sections (a talking video) or shots (a film without talking)")
        lines = read(list(paths.values()), r.get("language"))
        if not lines: raise ValueError("No words were heard in these clips. Pass language, or use shots.")
        sections = []; seen = {}
        for i, s in enumerate(r["sections"], 1):
            ids = wd.numbers(s.get("lines", ""), len(lines)); title = str(s.get("title") or "").strip()
            if len(title) > 40: bad.append(f"Section {i}: '{title[:30]}...' is too long for a chapter. At most 40 letters.")
            if len(r["sections"]) > 1 and not title: bad.append(f"Section {i} has no title.")
            if len(str(s.get("why", "")).strip()) < 8: bad.append(f"Section {i}: why does it stay? Which question does it answer?")
            for n in ids:
                if n in seen: bad.append(f"Line {n} is in section {seen[n]} and section {i}."); break
                seen[n] = i
            sections.append(dict(ids=ids, title=title))
        hook = wd.numbers(r["hook"], len(lines)) if r.get("hook") not in (None, "", []) else []; twice = wd.marks(lines)
        for n, why in twice.items():
            other = int(why.split("line ")[1].split(":")[0]) if "line " in why else None
            if n in seen and other in seen: notes.append(f"Lines {n} and {other} say the same thing twice. Keep one.")
        if bad: return None, paths, bad, notes
        mids = {}                                                # where the speaker sits, once per clip and not once per cut: the frame must not wander
        for i, p in paths.items():
            if p.suffix.lower() in wd.PICTURES or model is None: continue
            ts = [(lines[n]["t0"] + lines[n]["t1"]) / 2 for n in seen if lines[n]["clip"] == i]; ts = [ts[k] for k in np.linspace(0, len(ts) - 1, min(7, len(ts))).astype(int)] if ts else []
            fs = [f for t in ts if (f := wd.face(wd.still(p, t), model))]
            if fs: mids[i] = tuple(float(np.median([f[k] for f in fs])) for k in range(3))
        for i, f in mids.items():
            if f[2] > .5 and not pop: notes.append(f"In {paths[i].name} the face fills the picture, so there is no free side. Prefer cutaways, product, lower and captions over word, stat and list.")
        lead = float(rules["lead_s"]) if pop and (logo or r.get("title")) else 0.0
        pics, sounds, where, chapters, total = wd.talk(sections, hook, lines, looks, rules, mids, lead); kind = "talk"; graphics = []; cuts = []
        opens = sum(p["t1"] - p["t0"] for p in pics if p["t0"] < sections[0]["t0"] and p["kind"] == "talk")
        if opens > 20: notes.append(f"The hook lasts {opens:.0f} s. 5 to 15 s raises a question; longer answers it.")
        if total > 180 and not hook: notes.append("No hook. Is the very first line really the strongest way in?")
        if total > 300 and len(sections) < 3: notes.append("A video this long needs at least three parts, so that people see where they are.")
        for i, s in enumerate(sections, 1):
            if "card" in s: graphics.append(dict(type="card", t0=s["card"][0], t1=s["card"][1], text=s["title"], number=str(i)))
            elif s["title"] and len(sections) > 1 and rules["chapter"] == "tag": graphics.append(wd.graphic(dict(type="step", text=s["title"][:34], number=str(i)), s["t0"] + .15, rules, s["t1"]))
        if r.get("title") and not pop: t = r["title"] if isinstance(r["title"], dict) else dict(text=r["title"]); graphics.append(wd.graphic(dict(t, type="title"), .2 if opens > 2.5 else sections[0]["t0"] + .2, rules, total))
        for i, v in enumerate(r.get("visuals") or []):
            try:
                n = v.get("line")
                if not isinstance(n, int) or not 0 <= n < len(lines): raise ValueError("line must be the number of a line")
                t = where(n, v.get("word")); a = wd.graphic(v, t, rules, total)
                if v["type"] == "cutaway":
                    f = files(server, [v["file"]])[0]; k = next((k for k, p in paths.items() if p == f), None) or max(paths) + 1; paths[k] = f; looks.setdefault(k, wd.shape(f)); pic = f.suffix.lower() in wd.PICTURES
                    room = 1e9 if pic else env.duration(f) - float(v.get("start", 0)); d = min(a["t1"] - a["t0"], room)
                    if d < .6: raise ValueError(f"{f.name} has no picture at {v.get('start')} s")
                    cuts.append(dict(t0=a["t0"], t1=wd.frame(a["t0"] + d), clip=k, start=float(v.get("start", 0)), speed=1, r=wd.window(looks[k], float(v.get("zoom", 1)), (*v["focus"], .1) if v.get("focus") else None), push=1.06 if pic else 1.0, kind="cutaway")); continue
                if v["type"] == "list":                          # an item appears when it is said
                    for j, x in enumerate(v["items"]):
                        if isinstance(x, dict) and "line" in x: a["at"][j] = round(max(0, where(x["line"], x.get("word")) - a["t0"]), 2)
                    if a["at"] != sorted(a["at"]): raise ValueError("list items must be in the order they are said")
                    a["t1"] = wd.frame(min(total, max(a["t1"], a["t0"] + a["at"][-1] + 2.5)))
                if "side" not in a and looks[lines[n]["clip"]] >= 1.2: x = mids.get(lines[n]["clip"], (.5,))[0]; a["side"] = "left" if x > .54 else "right"
                a["visual"] = i; graphics.append(a)
            except (ValueError, KeyError, TypeError) as e: bad.append(f"Visual {i}: {e}")
        if bad: return None, paths, bad, notes
        cuts.sort(key=lambda c: c["t0"])
        for a, b in zip(cuts, cuts[1:]):
            if b["t0"] < a["t1"]: a["t1"] = b["t0"]
        pics = wd.cutaways(pics, [c for c in cuts if c["t1"] - c["t0"] > .2]); graphics.sort(key=lambda g: g["t0"])
        for j, b in enumerate(graphics):
            for a in graphics[:j]:
                if b["t0"] < a["t1"] - .05 and wd.clash(a, b):
                    if b["type"] == "step" and a["type"] == "title": b["t0"] = a["t1"]; b["t1"] = wd.frame(min(total, b["t0"] + 2.6)); continue
                    a["t1"] = max(a["t0"] + .5, b["t0"]); notes.append(f"Two graphics at {wd.clock(b['t0'])}. The first one leaves early.")
        caps = []
        for s in [dict(ids=hook, t0=lead, t1=opens)] * bool(hook) + sections:  # a hook line may be heard twice: each time with its own words
            off = {}; t = s["t0"]
            for p in wd.pieces(s["ids"], lines):
                for n in p[3]: off.setdefault(n, (t, p[1]))
                t += p[2] - p[1]
            own = lambda n, w=None, off=off: off[n][0] + max(0, lines[n]["t0"] - off[n][1])
            caps += wd.captions([(n, own) for n in s["ids"] if n in off], lines, True)
        caps.sort(key=lambda c: c["t0"]); show = r.get("captions") or rules["captions"]
        if show not in ("full", "none"): raise ValueError("captions must be full or none")
        if show == "full": graphics = [c for c in caps if not any(g["t0"] < c["t1"] and c["t0"] < g["t1"] and g["type"] in ("card", "quote", "lower", "title") for g in graphics)] + graphics
        if rules["sounds"]: cues = [(g["t0"], dict(card="whoosh", word="pop", stat="tick", product="pop", step="pop").get(g["type"]), dict(card=.10).get(g["type"], .07)) for g in graphics if g["type"] in ("card", "word", "stat", "product", "step")]
        if pop:
            kept = {*seen, *hook}; said = []
            for s in [dict(ids=hook, t0=lead)] * bool(hook) + sections:
                t = s["t0"]
                for _, a, z, ids in wd.pieces(s["ids"], lines): said += [dict(w=w["w"], t0=round(t + w["t0"] - a, 3), t1=round(t + w["t1"] - a, 3)) for n in ids for w in lines[n]["words"] if a <= w["t0"] < z]; t += z - a
            def view(t): q = next((q for q in pics if q["t0"] <= t < q["t1"] and q["kind"] == "talk"), None); return (q["r"], mids.get(q["clip"])) if q else (None, None)
            name = r.get("title") or ""; name = name.get("text", "") if isinstance(name, dict) else str(name); words_ = name.split(); half = (len(words_) + 1) // 2
            sc, bad = kids.scenes(r["slates"], where, lines, kept, view, [" ".join(words_[:half]), " ".join(words_[half:])] if len(words_) > 1 else [name], logo, lead, total, rules["end_s"])
            if not bad: slates, cues, bad, more = kids.build(sc, said, logo); notes += more
            if bad: return None, paths, bad, notes
            if lead: pics.append(dict(t0=total, t1=wd.frame(total + rules["end_s"]), clip=None, kind="card", color=rules["back"])); total = pics[-1]["t1"]
        labels = []; extra = dict(kept_lines=len(seen), dropped_lines=len(lines) - len(seen))
    if track and kind == "talk": start = float(r.get("song_hit") or 0)
    rhythm, more = wd.measure(pics, graphics + slates, total, rules); notes += more
    if any(v is None for v in (p.get("r", 0) for p in pics if p["clip"])): notes.append("Some clips are vertical. They are shown whole, in front of a soft copy of themselves. Horizontal footage looks better here.")
    cut = dict(kind=kind, style=style, slates=slates, pics=pics, sounds=sounds, graphics=graphics, cues=cues, chapters=chapters, length=total, captions=caps, song=dict(file=str(track), **{"from": round(start, 3)}, late=round(late, 3)) if track else None, rhythm={**rhythm, **extra})
    return cut, paths, [], notes


def build(server, pid, new, change, dry_run):
    old = json.loads((server._project(pid)[0] / "wide.json").read_text(encoding="utf-8"))["request"] if pid else {}
    r = merge(old, new, change); cut, paths, bad, notes = plan(server, r)
    if bad: return json.dumps(dict(status="decide_again", problems=bad, notes=notes), ensure_ascii=False)
    report = dict(rhythm=cut["rhythm"], chapters=[f"{wd.clock(c['t'])} {c['title']}" for c in cut["chapters"]], visuals=[f"{g.get('visual', '-')}: {wd.clock(g['t0'])} {g['type']} {g.get('text') or g.get('value') or ''}" for g in cut["graphics"] if g["type"] != "caption"], **({"slates": [f"{wd.clock(s['t0'])} {s['type']} {s['text']}" for s in sorted(cut["slates"], key=lambda s: s["t0"])]} if cut["slates"] else {}), notes=notes)
    if dry_run: return json.dumps(dict(status="checked", **report), ensure_ascii=False)
    pid = pid or uuid.uuid4().hex[:8]; d = env.PROJECTS / pid; d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(dict(source=str(paths[1]), clips=[str(p) for p in paths.values()], duration=round(cut["length"], 2), width=wd.W, height=wd.H, removed_pause_s=0, words=0)))
    (d / "wide.json").write_text(json.dumps(dict(request=r, cut=cut, paths={str(k): str(p) for k, p in paths.items()}, notes=notes, review="open"), ensure_ascii=False, default=float), encoding="utf-8")
    return json.dumps(dict(status="cut", project_id=pid, **report, next="Call review_wide(project_id) and look at every picture before the user does."), ensure_ascii=False)


def load(server, pid):
    d, _ = server._project(pid); f = d / "wide.json"
    if not f.exists(): raise ValueError("This project was not made with cut_wide")
    J = json.loads(f.read_text(encoding="utf-8")); return d, f, J, {int(k): Path(p) for k, p in J["paths"].items()}


def moments(cut, most=30):
    """The seconds worth looking at: every graphic when it is complete, every cutaway, then the longest pictures."""
    t = [(min(g["t1"] - .35, g["t0"] + max([1.0, *(a + .5 for a in g.get("at", []))])), g["type"]) for g in cut["graphics"] if g["type"] != "caption"] + [(max(s["t0"] + .6, s["t1"] - .5), s["type"]) for s in cut.get("slates") or []]
    for p in sorted(cut["pics"], key=lambda p: (p["kind"] != "cutaway", p["t0"] > 1, p["t0"] - p["t1"])):
        x = (p["t0"] + p["t1"]) / 2
        if any(s["t0"] < x < s["t1"] for s in cut.get("slates") or []): continue
        if all(abs(x - a) > .8 for a, _ in t): t.append((x, p["kind"]))
    if len(t) > most: head, rest = t[:most * 2 // 3], t[most * 2 // 3:]; t = head + [rest[i] for i in np.linspace(0, len(rest) - 1, most - len(head)).astype(int)]
    return sorted((round(max(0, min(a, cut["length"] - .05)), 2), k) for a, k in t)


def review(server, pid, findings, times):
    d, f, J, paths = load(server, pid); cut = J["cut"]; asks = QUESTIONS if cut["kind"] == "talk" else FILM
    if findings is None:
        pick = sorted((float(t), "") for t in times) if times else moments(cut); ims = wd.stills(cut, paths, [t for t, _ in pick])
        info = dict(rhythm=cut["rhythm"], notes=J["notes"], chapters=cut["chapters"], questions=asks, next="Look at every picture. Then change it with cut_wide(project_id, only what changes), or answer every question with review_wide(project_id, findings=[{question, answer, action}]). "
                    "action is 'keep' or 'fix'. When all are 'keep', show the user this picture and the chapters in plain words and ask if they like it.")
        return [json.dumps(info, ensure_ascii=False), sheet(server, ims, [f"{i}. {wd.clock(t)} {k}" for i, (t, k) in enumerate(pick, 1)])]
    if not isinstance(findings, list) or any(not isinstance(x, dict) or x.get("action") not in ("keep", "fix") for x in findings): raise ValueError("findings is a list of {question, answer, action}; action is keep or fix")
    got = {x.get("question"): str(x.get("answer", "")).strip() for x in findings}; missing = {q: t for q, t in asks.items() if len(got.get(q, "")) < 12}
    if missing: return [json.dumps(dict(status="answer_first", missing=missing))]
    fixes = [x for x in findings if x["action"] == "fix"]; J["review"] = "open" if fixes else "passed"; f.write_text(json.dumps(J, ensure_ascii=False), encoding="utf-8")
    return [json.dumps(dict(status="fix_and_recut", fixes=fixes, next="Call cut_wide(project_id, only what changes), then review again.") if fixes else dict(status="passed", next="Show the user the pictures, the chapters and the length. After their OK call render_wide(project_id, approved=true)."), ensure_ascii=False)]


def job(server, jid, J, paths, d, out):
    B = server.JOBS[jid]
    try:
        cut = J["cut"]; got, want = wd.finish(cut, paths, d / "parts", out, lambda s: B.update(stage=s)); extra = []
        if cut["captions"]: p = out.with_suffix(".srt"); p.write_text(wd.srt(cut["captions"]), encoding="utf-8"); extra.append(str(p))
        if text := wd.chapter_text(cut["chapters"], cut["length"]): p = out.with_name(out.stem + "_chapters.txt"); p.write_text(text, encoding="utf-8"); extra.append(str(p))
        B.update(stage="done", output=str(out), also=extra, duration=round(cut["length"], 2), seconds=round(time.time() - B["started"]), frames=dict(expected=want, rendered=got), next="Tell the user where the video is. The .srt is for YouTube subtitles; paste the chapters into the description.")
    except Exception as e: server.diagnostics.note("render: " + str(B.get("stage")), e); B.update(stage="failed", error=str(e)[-3000:]); shutil.rmtree(d / "parts", ignore_errors=True)


def render(server, pid, approved, output_path):
    d, _, J, paths = load(server, pid)
    if J["review"] != "passed": return "NOT RENDERED - review_wide first, until every answer is 'keep'."
    if not approved: return "NOT RENDERED - show the user the pictures and wait for their OK. Then pass approved=true."
    src = paths[1]; out = server._guard(Path(output_path).expanduser()) if output_path else src.with_name(src.stem + "_wide.mp4"); server._guard(out)
    if out.suffix.lower() != ".mp4": raise ValueError("output_path must end in .mp4")
    if out.resolve() in {p.resolve() for p in paths.values()}: raise ValueError("That would overwrite the user's own footage. Choose another name.")
    jid = uuid.uuid4().hex[:6]; server.JOBS[jid] = dict(stage="queued", started=time.time()); threading.Thread(target=job, args=(server, jid, J, paths, d, out), daemon=True).start()
    return json.dumps(dict(job_id=jid, note="Call render_status(job_id). On a laptop this takes roughly as long as the video, or a little longer."))


def register(server):
    @server.mcp.tool()
    def find_story(clips: list[str], extra: list[str] | None = None, language: str | None = None, from_line: int = 0):
        """Start here for horizontal 16:9 or long-form video (YouTube, talking head, makeup, essay, vlog), from one minute to hours. Listens to
        the clips and returns what is said as numbered lines, with repeats marked, pictures, the horizontal templates and what good videos
        of each kind do. clips = footage with talking, in order. extra = b-roll and photos to show over it. language = "hi" for Hindi, "mr"
        for Marathi (needs the optional model). Then decide the story and call cut_wide. May return a pending task_id."""
        return server._bounded("listening to the footage", find, server, clips, extra, language, from_line)

    @server.mcp.tool()
    def cut_wide(template: str | None = None, clips: list[str] | None = None, sections: list[dict] | None = None, hook: str | None = None, visuals: list[dict] | None = None,
                 title: dict | None = None, captions: str | None = None, song: str | None = None, song_hit: float | None = None, language: str | None = None, accent: str | None = None,
                 shots: list[dict] | None = None, feeling: str | None = None, opening: str | None = None, ending: str | None = None,
                 slates: list[dict] | None = None, logo: str | None = None, project_id: str | None = None, change_visuals: dict | None = None, dry_run: bool = False):
        """Cut a horizontal 1920x1080 video. You choose the story; pauses, fillers, zooms, framing, chapters and sound follow.
        template: wide-travel, wide-talk, wide-makeup, wide-story or kids-pop. clips: the same list, in the same order, as in find_story.
        Talking video: sections, in order: {"title": "The mistake", "lines": "4-9, 12", "why": "answers what went wrong"}. hook: lines heard first, such as "41".
        visuals: {"line": 7, "word": "export", "type": "word", "text": "EXPORT"}; word = the exact moment inside the line, optional. types: word (1 to 3 words
        beside the face), stat (value "42%", text), list (text, items [{"text", "line"}]), quote (text, note), product (text, note = shade or price), step (number, text),
        lower (text = name, note = job), place (text), cutaway (file, start, focus, zoom). All take for (seconds) and side (left, right).
        title: {"text", "note"}. captions: full or none; a subtitles file is always written. song plays low under the voice.
        Film without talking: shots, feeling, opening and ending exactly as in cut_journey (from find_shots), with template wide-travel.
        Kids and parenting videos (kids-pop): call kids_pop_guide first, then give slates instead of visuals; logo = an image for the opening and closing; song "none" = no music.
        accent: brand colour. To change something later pass project_id and ONLY what changes; change_visuals (in kids-pop: for the slates) = {"remove": [3], "change": {"5": {"text": "..."}}, "add": [...]}.
        Then call review_wide. May return a pending task_id."""
        new = dict(zip(FIELDS, (template, clips, language, sections, hook, visuals, title, captions, song, song_hit, shots, feeling, opening, ending, accent, slates, logo)))
        return server._bounded("cutting the wide video", build, server, project_id, new, change_visuals, dry_run)

    @server.mcp.tool()
    def kids_pop_guide(search: str | None = None):
        """For kids, parenting and hospital videos with template kids-pop: how to edit in this style, every kind of cartoon slate, and the
        names of the 208 characters. search = words such as "soap hand" to find only matching characters. Call before cut_wide."""
        if search: return json.dumps(dict(characters=kids.characters(search), next="Nothing fits? Say so and ask. Never use a picture that means something else."), ensure_ascii=False)
        return [json.dumps(dict(guide=(kids.HOME / "STYLE_GUIDE.md").read_text(encoding="utf-8"), slates=kids.FIELDS, characters=kids.characters()), ensure_ascii=False), server.Image(data=(kids.HOME / "pictures" / "slates.jpg").read_bytes(), format="jpeg")]

    @server.mcp.tool()
    def review_wide(project_id: str, findings: list[dict] | None = None, times: list[float] | None = None):
        """Look at your own horizontal cut before the user does. Without findings: finished frames of every graphic and key picture, the rhythm
        and an editor's questions. times = look at chosen seconds. With findings: your honest answers. Required before render_wide."""
        return server._bounded("reviewing the wide cut", review, server, project_id, findings, times)

    @server.mcp.tool()
    def render_wide(project_id: str, approved: bool = False, output_path: str | None = None):
        """Render the finished horizontal video, its subtitles file (.srt) and YouTube chapters. Only after the user has seen review_wide's
        pictures and said yes (approved=true). Returns a job_id for render_status."""
        return render(server, project_id, approved, output_path)

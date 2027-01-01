# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Cut To Edit MCP server: gives any MCP-capable AI (Claude Code, Claude Desktop, Codex, Antigravity, ...) the tools to
turn a raw talking clip into a fully edited short: pause cutting, word-timed captions, motion graphics,
subject cut-out text, story cards, sound design, original music and a cinematic grade.
The AI client does the creative planning; everything renders locally on the user's machine."""
import sys, os, re, json, uuid, shutil, subprocess, threading, time, functools
from pathlib import Path
import cv2, numpy as np
from mcp.server.mcpserver import MCPServer, Image
from mcp.server.mcpserver.exceptions import ToolError
from cuttoedit import diagnostics, env
from cuttoedit.engine import effects, regional, layers

REFERENCE_BRIEF = "Treat 'make mine like this', 'replicate as is', 'same edit' or footage plus a reference as a complete editing request. Use supplied files. Ask only for missing footage, a missing reference or unclear file roles. Skip style, music, script and technical questions. For local files call auto_edit(video_path, reference_path). For a link use clone_reel then remake_reel with the supplied clips. Inspect the storyboard against the reference for shot intent, timing, crop, headroom, captions and motion. Fix weak moments and unintended face cuts before presenting it. Keep intentional detail shots. Disclose unresolved differences and wait for storyboard approval. Respect explicit guided or analysis-only requests."

INSTRUCTIONS = (
    "Cut To Edit edits short vertical videos (Reels/Shorts/TikTok) on the user's computer. When the user wants an edit, "
    "Call begin_edit first with reference=True for reference edits, then get_playbook. "
    + REFERENCE_BRIEF + " "
    "Poll check_task. Show the final storyboard and findings. Wait for explicit user approval of that storyboard. "
    "After changes use review_auto_edit. Only after approval call approve_and_export and poll render_status. "
    "For other edits, answer 'Edit my video with Cut To Edit' by "
    "starting the guided questionnaire, ALWAYS in this order, ONE question per message, plain friendly words, numbered "
    "options with a recommended default: (1) STYLE first - show_styles (picture menu + 'help me choose' + 'copy a reel I "
    "love: paste its Instagram link' + 'describe your own style'), and ask them to share clips (Downloads + file names, in script order) and the script; (2) clips -> "
    "start_project; (2b) MUSIC right away, before anything is cut: 'do you have a song you want this cut to?' - their song is "
    "LISTENED TO FIRST and the edit is built on its beats: a trip or recap -> find_shots(clips, song), a beat montage of products or outfits -> cut_to_music(clips, song) (instead of start_project), "
    "a talking video -> fit_music(project_id, song), a preset / reel remake -> pass song=; never lay a song under a finished edit; "
    "(3) STORYBOARD - always build the plan and show the storyboard before any full video, collect "
    "feedback; (4) FONTS - keep the style's or upload their own (add_font); (5) BRAND COLOURS - keep, hex codes, or from a "
    "logo (colors_from_image); (6) FOOTAGE - only if the script shows real things (history, places, medical, products, "
    "people, news) ask for stock clips/photos (find_media/add_media), otherwise say you'll use illustrations; (7) EXTRAS - "
    "'anything else to add? a logo watermark, photos'; (8) final storyboard if anything changed, then "
    "render. Record every answer with save_choices - it says what is left; render refuses until every step is done. "
    "Returning users may take QUICK MODE ('same as last time', see begin_edit) but the storyboard is always compulsory. "
    "Save tokens: full plan only on the first storyboard; then quick_change / edit_plan + storyboard(frames=[...]). "
    "For reusable measured styles use extract_text_styles, optionally match_font, then learn_style on analyzed references. "
    "For simultaneous caption rows use line_count=2 or 3 with any style from list_caption_styles. "
    "For animated layers use learn_graphic_motion. For transitions use extract_transition_styles and learn_transition_style. "
    "Use inspect_motion_targets, apply_animation_style, check_animation_style and correct_animation_style. "
    "For camera motion use extract_motion_style and learn_motion_style, then apply_motion_style and check_motion_style. "
    "Use correct_motion_style after footage changes. Camera verification covers base footage only. "
    "After storyboard use apply_style or correct_style in dry-run mode, then commit with expected_version only for a passing trial. "
    "Run check_style and redraw the storyboard after changes. A caption check does not approve the whole video. "
    "If the user asks how to install, connect or use it, call how_to_use. For a link use clone_reel. "
    "For gaming, couples, friends, fails or other reaction footage without a reference use find_reactions, cut_reaction, review_reaction. For a trip, a day out or a recap made of clips use find_shots, cut_journey, review_reaction. For horizontal 16:9, YouTube or any video longer than about 3 minutes (talking head, makeup, travel, essay, vlog) use find_story, cut_wide, review_wide, render_wide (kids and parenting: kids_pop_guide, template kids-pop). It is one way of thinking: read 'The brain' in the playbook, pick the kind of video yourself and never ask the user to. Make the editing choices yourself: the user may not know editing. "
    "For two local files use auto_edit unless the user wants the guided workflow or analysis only.")
mcp = MCPServer(name="cut-to-edit", instructions=INSTRUCTIONS)
_register_tool = mcp.tool


def _home_forms():
    """Every way the user's home folder can be spelled in our output (C:\\Users\\name, C:/Users/name, JSON-escaped,
    file:///C:/Users/name). Longest first so the most specific form is replaced."""
    h = str(Path.home()); forms = {h, h.replace("\\", "/"), json.dumps(h)[1:-1], Path.home().as_uri()}
    return sorted((f for f in forms if len(f) > 3), key=len, reverse=True)


_HOMES = _home_forms()


def _mask(v):
    """Replace the home folder with '~' so tool results and errors never reveal the user's account name or folder
    layout to the AI app. Paths still work: every place that takes a path expands '~' again."""
    if isinstance(v, str):
        for f in _HOMES:                                      # only whole folder names: C:\\Users\\al never eats C:\\Users\\alex
            if f in v: v = re.sub(re.escape(f) + r"(?=[\\/\"'\s,)\]}]|$)", "file://~" if f.startswith("file:") else "~", v)
        return v
    if isinstance(v, list): return [_mask(x) for x in v]
    if isinstance(v, tuple): return tuple(_mask(x) for x in v)
    if isinstance(v, dict): return {k: _mask(x) for k, x in v.items()}
    return v                                                  # pictures and other objects pass through untouched


_NOTICE = {"shown": False}
_NO_NOTICE = {"update_cut_to_edit", "begin_edit", "render_status", "check_task", "setup_cuttoedit"}


def _update_notice(name):
    """One line added to the first tool result of a session when a newer version is out (begin_edit has its own)."""
    if _NOTICE["shown"] or name in _NO_NOTICE: return ""
    try:
        c = json.loads((env.HOME / "update_check.json").read_text())
        from cuttoedit import __version__ as cur
        if c.get("current") != cur or not c.get("newer"): return ""
    except Exception:
        return ""
    _NOTICE["shown"] = True
    what = "; ".join(c.get("whats_new") or []) or "improvements"
    return (f"\n\nUPDATE AVAILABLE: Cut To Edit {c.get('latest')} is out ({what}). Mention this to the user in one line and "
            "offer to install it now - if they agree, call update_cut_to_edit (it installs itself; they just restart the app).")


def _with_notice(res, name):
    note = _update_notice(name)
    if not note: return res
    if isinstance(res, str): return res + note
    if isinstance(res, list):
        for i, x in enumerate(res):
            if isinstance(x, str): res = list(res); res[i] = x + note; return res
        return list(res) + [note.strip()]
    _NOTICE["shown"] = False                               # couldn't attach it here - try on the next tool
    return res


def _tool(*a, **k):
    """Like mcp.tool, but our error messages ("couldn't find 'clip.mp4'...") reach the AI instead of a bare
    "Error executing tool" - they tell it what to ask the user. Results and errors go through _mask (no home paths)."""
    deco = _register_tool(*a, **k)

    def reg(fn):
        @functools.wraps(fn)
        def wrapped(*x, **y):
            try:
                return _mask(_with_notice(fn(*x, **y), fn.__name__))
            except ToolError as e:
                diagnostics.note(fn.__name__, e)
                raise ToolError(_mask(str(e))) from e
            except Exception as e:
                diagnostics.note(fn.__name__, e)
                raise ToolError(_mask(str(e) or e.__class__.__name__)) from e
        return deco(wrapped)
    return reg


mcp.tool = _tool
PY = sys.executable
JOBS = {}
TASKS = {}
WAIT = float(os.environ.get("CUTTOEDIT_TOOL_WAIT", "40"))  # stay under AI apps' tool-call timeouts


def _bounded(label, fn, *a, **k):
    """Run fn in a thread; return its result if it finishes within WAIT seconds, else a pending ticket."""
    tid = uuid.uuid4().hex[:6]; box = {"label": label, "done": False}
    def run():
        try: box["result"] = fn(*a, **k)
        except Exception as e: diagnostics.note(label, e); box["error"] = str(e)[-3000:]
        box["done"] = True
    TASKS[tid] = box; threading.Thread(target=run, daemon=True).start()
    return _collect(tid, WAIT)


def _collect(tid, wait):
    box = TASKS.get(tid)
    if not box: return "unknown task_id"
    t0 = time.time()
    while not box["done"] and time.time() - t0 < wait: time.sleep(0.5)
    if not box["done"]:
        return json.dumps({"pending": True, "task_id": tid, "working_on": box["label"],
                           "next": f"call check_task(task_id='{tid}') to get the result"})
    if "error" in box:
        err = RuntimeError(box["error"]); err.noted = True      # already noted where it happened
        raise err
    return box["result"]


def _run(mod, *args, env_extra=None, stream=None):
    e = env.env_for_children(); e.update(env_extra or {})
    cmd = [PY, "-m", f"cuttoedit.engine.{mod}", *map(str, args)]
    if stream is None:
        r = subprocess.run(cmd, capture_output=True, text=True, env=e)
        if r.returncode: raise RuntimeError(f"{mod} failed:\n{r.stderr[-2500:]}")
        return r.stdout
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=e)
    tail = []
    for line in p.stdout:
        stream(line.strip()); tail = (tail + [line])[-40:]
    if p.wait(): raise RuntimeError(f"{mod} failed:\n{''.join(tail)[-2500:]}")


def _grid(paths, w=360, cols=4):
    ims = [cv2.imread(str(p)) for p in paths]; ims = [cv2.resize(i, (w, int(i.shape[0] * w / i.shape[1]))) for i in ims if i is not None]
    if not ims: raise RuntimeError("no frames rendered")
    h = max(i.shape[0] for i in ims); ims = [cv2.copyMakeBorder(i, 0, h - i.shape[0], 0, 0, cv2.BORDER_CONSTANT) for i in ims]
    while len(ims) % cols and len(ims) > cols: ims.append(np.zeros_like(ims[0]))
    rows = [np.hstack(ims[r:r + cols]) for r in range(0, len(ims), cols)]
    ok, buf = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return Image(data=buf.tobytes(), format="jpeg")


def _project(pid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(pid)): raise ValueError(f"unknown project_id {pid}")
    d = env.PROJECTS / pid
    if not (d / "meta.json").exists(): raise ValueError(f"unknown project_id {pid}; call start_project first")
    return d, json.loads((d / "meta.json").read_text())


WREF = re.compile(r"^@w(\d+)(\.end)?([+-]\d*\.?\d+)?$")
def _resolve(obj, words):
    """Turn word references like "@w17", "@w17.end", "@w17+0.3" into seconds on the transcript timeline."""
    if isinstance(obj, dict): return {k: _resolve(v, words) for k, v in obj.items()}
    if isinstance(obj, list): return [_resolve(v, words) for v in obj]
    if isinstance(obj, str):
        m = WREF.match(obj.strip())
        if m:
            i = int(m.group(1))
            if i >= len(words): raise ValueError(f"{obj}: transcript only has words 0..{len(words)-1}")
            base = words[i]["t1"] if m.group(2) else words[i]["t0"]
            return round(base + float(m.group(3) or 0), 3)
    return obj


DEFAULTS = {"renderer": "stellar.html", "look": "teal_orange", "bg_dim": 0.45, "bg_blur": 4, "grain": 0.01, "fade_out": 0.6}
def _templates():
    out = {}
    for base in (env.PKG / "templates", env.USER_TEMPLATES):
        if base.is_dir():
            for f in sorted(base.glob("*/template.json"), key=lambda p: (p.parent.name == "gaming-memes", p)):
                if base == env.USER_TEMPLATES and f.parent.name in ("gaming-memes", "kids-pop") and f.parent.name in out:
                    continue  # A legacy manual install must not shadow the bundled helper.
                try: t = json.loads(f.read_text(encoding="utf-8")); t["_dir"] = str(f.parent); out[t["id"]] = t
                except Exception: pass
    return out


def _media_refs(obj, md):
    """'media:name' -> absolute path for a "src" field (b-roll, photo stickers), file:// URI inside html."""
    if isinstance(obj, dict): return {k: (str(md / v[6:]) if k == "src" and isinstance(v, str) and v.startswith("media:") else _media_refs(v, md)) for k, v in obj.items()}
    if isinstance(obj, list): return [_media_refs(v, md) for v in obj]
    if isinstance(obj, str) and "media:" in obj:
        return re.sub(r"media:([A-Za-z0-9._-]+)", lambda m: (md / m.group(1)).as_uri(), obj)
    return obj

_PATHISH = re.compile(r"^(~|/|\\\\|[A-Za-z]:[\\/])")
_FILEURI = re.compile(r"file://[^\s\"'()<>]+")


_PATHKEYS = {"src", "music_file", "music", "file", "path", "logo", "image", "img", "video", "font", "sfx", "watermark"}


def _guard_plan(obj, key=None):
    """ChatGPT mode: every file path or file:// link inside a plan must sit in the allowed folders."""
    from urllib.parse import urlsplit
    from urllib.request import url2pathname

    def check(path):
        media = Path(path).resolve()
        if (key in {"src", "html"} and media.is_relative_to((env.GAMING / "memes").resolve())
                and media.suffix in (".mp4", ".webp", ".png") and media.is_file()):
            return
        _guard(path)

    if isinstance(obj, dict):
        for k, v in obj.items(): _guard_plan(v, k)
    elif isinstance(obj, list):
        for v in obj: _guard_plan(v, key)
    elif isinstance(obj, str):
        if key in _PATHKEYS and _PATHISH.match(obj.strip()): check(obj.strip())
        for u in _FILEURI.findall(obj): check(url2pathname(urlsplit(u).path))


def _expand_home(obj, key=None):
    """Turn '~/...' (or 'file://~/...') back into real paths in a plan - the AI only ever sees masked paths."""
    if isinstance(obj, dict): return {k: _expand_home(v, k) for k, v in obj.items()}
    if isinstance(obj, list): return [_expand_home(v, key) for v in obj]
    if isinstance(obj, str):
        if key == "html" and "file://~/" in obj:
            # MCP masks the home prefix even inside quoted image and sprite URLs.
            return obj.replace("file://~/", Path.home().as_uri() + "/")
        if obj.startswith("file://~"): return Path(obj[7:]).expanduser().as_uri()
        if key in _PATHKEYS and obj[:2] in ("~/", "~\\"): return str(Path(obj).expanduser())
    return obj


def _prepare_plan(plan, words, project_dir=None):
    if isinstance(plan, str): plan = json.loads(plan)
    plan = _expand_home(_resolve(plan, words))
    if project_dir is not None: plan = _media_refs(plan, Path(project_dir) / "media")
    if SANDBOX is not None: _guard_plan(plan)
    base = dict(DEFAULTS)
    tid = plan.get("template")
    if tid:
        T = _templates().get(tid)
        if not T: raise ValueError(f"unknown template '{tid}'. Call list_templates.")
        if "wide" in T: raise ValueError(f"{T['label']} is a horizontal 16:9 template. Use find_story, then cut_wide(template='{tid}').")
        d = json.loads(json.dumps(T.get("defaults", {})))
        theme = {**d.pop("theme", {}), **plan.get("theme", {})}
        base.update(d); base["theme"] = theme
    p = {**base, **{k: v for k, v in plan.items() if k != "theme"}}
    if "theme" in base: p["theme"] = base["theme"]
    elif "theme" in plan: p["theme"] = plan["theme"]
    effects.validate(p)
    if "layer_stack" in p:
        layers.validate(p["layer_stack"])
    warn = []
    for c in p.get("cards", []):
        if c.get("type") not in ("statement", "stat", "compare", "list", "custom", "counter", "collapse", "sun_city", "scale",
                                 "blackout", "strip", "paper_number", "map_route", "isotype", "newspaper", "bars", "graph", "orbit_chips",
                                 "fold_counter", "tower", "week_fail", "logo_reveal", "logo_end", "type_slam", "vox"):
            warn.append(f"unknown card type {c.get('type')}")
        if c.get("t1", 0) - c.get("t0", 0) < 1.0: warn.append(f"card at {c.get('t0')} is shorter than 1s - viewers can't read it")
    for c in p.get("captions", []):
        if not c.get("words") and str(c.get("text", "")).strip():          # plain-text caption (montages: nobody speaks)
            ws = str(c["text"]).split(); t0, t1 = float(c.get("t0", 0)), float(c.get("t1", 0))
            span = max(.1, t1 - t0) * .6 / max(1, len(ws))                  # words pop in over the first 60%
            c["words"] = [{"w": w, "t": round(t0 + k * span, 3)} for k, w in enumerate(ws)]
        elif not c.get("words"): warn.append(f"caption at {c.get('t0')} has no words or text - it won't show")
        if c.get("accent") and len(c["accent"].get("w", "")) > 26: warn.append(f"accent '{c['accent']['w']}' is long; keep accents under ~22 chars")
    return p, warn


def _plan_arg(d, plan, note="plan from the AI"):
    """plan given -> store it as the new current version; no plan -> use the stored one. Returns (plan, version)."""
    from cuttoedit import planstore as ps
    if isinstance(plan, str) and plan.strip(): plan = json.loads(plan)
    if plan:
        if "effect_version" in plan or "layer_stack" in plan:
            words = d / "words.json"
            _prepare_plan(plan, json.loads(words.read_text()) if words.exists() else [], d)
        cur = ps.load(d)
        if cur is not None and json.dumps(cur, sort_keys=True) == json.dumps(plan, sort_keys=True): return cur, ps.version(d)
        v = ps.save(d, plan, note); c = _choices(d); c["plan_at"] = time.time()
        if note != "storyboard": c["pending_frames"] = "all"
        (d / "choices.json").write_text(json.dumps(c, indent=1))
        return plan, v
    cur = ps.load(d)
    if cur is None: raise ValueError("no plan yet for this project - pass the full plan once; after that use edit_plan / quick_change")
    return cur, ps.version(d)


SETUP = {"running": False, "log": [], "error": None}

@mcp.tool()
def setup_cuttoedit(other_languages: bool = False) -> str:
    """One-time setup on this computer: downloads the speech and person-cutout models (~700 MB), a headless
    browser for graphics, and builds the sound-effects kit. Runs in the background: call it again every ~30 s
    until it reports ready:true (tell the user it can take 5-30 minutes on a slow connection).
    other_languages=true adds the optional speech model for Hindi, Hinglish and ~90 more languages (564 MB): only after the user agreed."""
    st = env.status()
    ready = all(st[k] for k in ("ffmpeg", "speech_model", "segmentation_model", "sfx_kit", "browser")) and (not other_languages or st["other_languages"])
    if not ready and not SETUP["running"]:
        SETUP.update(running=True, error=None)
        def go():
            try:
                env.setup(log=SETUP["log"].append)
                if other_languages: env.setup_languages(log=SETUP["log"].append)
            except Exception as e: diagnostics.note("setup", e); SETUP["error"] = str(e)[-2000:]
            SETUP["running"] = False
        threading.Thread(target=go, daemon=True).start(); time.sleep(3)
    return json.dumps({"ready": ready, "in_progress": SETUP["running"], "error": SETUP["error"],
                       "recent_log": SETUP["log"][-5:], "status": st}, indent=1)


@mcp.tool()
def check_task(task_id: str):
    """Fetch the result of a step that was still working (start_project, preview, analyze_reference, clone_reel,
    compare_with_reel)."""
    return _collect(task_id, WAIT)


@mcp.tool()
def get_playbook() -> str:
    """The editing playbook: workflow, plan JSON format, every component with examples, pacing and quality rules.
    Read it before planning an edit."""
    return (env.PKG / "playbook.md").read_text(encoding="utf-8") + "\n\n" + effects.playbook()


CLONE_STEPS = (
    "For a requested edit, use the supplied clips immediately with remake_reel. Ask only for missing inputs. "
    "For a composition project follow the returned storyboard and approval instructions. "
    "Only for explicit template creation or analysis follow the detailed steps below.\n"
    "1. Tell the user in plain words, 5 short lines max, what makes this reel's style: pace, captions (look, size, where, "
    "how many words), transitions, camera moves, graphics/b-roll, colour, music feel. Use the numbers above, the sheets, "
    "and what you see - the measurements are estimates, trust your eyes where they disagree.\n"
    "2. Build it as a Cut To Edit style: start from the closest built-in template (get_template), then save_template with "
    "id 'cloned-<short-name>', label like 'Cloned: <creator or topic>', and defaults built ONLY from existing building "
    "blocks (caption styles, transition_style, look, camera, punch, cards, music_mood/bpm, snap_to_beat, fonts). Pass "
    "ref_id so the style gets a preview picture. Then save_choices(style=<that id>).\n"
    "3. EXACT COPY (default when the user wants 'the same edits'): use their clips (any footage - phone, camera, "
    "b-roll, talking to camera; several files are fine) and call remake_reel(ref_id, clips). It copies the reel shot by "
    "shot (lengths, cuts, transitions, camera moves, when text shows), matches the colour, and plays THE REEL'S OWN MUSIC "
    "at the same timing (reel_sound above), so their clips cut exactly where the reel cuts on the same song. Self-checks "
    "and gives a closeness score. Follow its NEXT steps.\n"
    "   Music: the reel's own sound is the default - don't ask. Only if they want something else: their own song "
    "(song='<file>'), an original track (music='ours') or none (music='none').\n"
    "   STYLE ONLY (they want the look on a normal edit of their own talk): start_project as usual, then "
    "compare_with_reel(project_id, plan, ref_id) and ask 'Does this look like the reel?'.\n"
    "Never put the creator's own footage, logo or face in the user's video - their clips replace the reel's shots.")


def _study(video_path, ref_meta=None):
    rid = uuid.uuid4().hex[:8]; out = env.HOME / "refs" / rid
    res = json.loads(_run("study", video_path, out).strip().splitlines()[-1])
    meta = {"ref_id": rid, "duration": res["duration_s"], "stills": res.get("stills", []), **(ref_meta or {})}
    (out / "meta.json").write_text(json.dumps(meta))
    short = {k: v for k, v in res.items() if k not in ("images", "stills")}
    short["text"] = {k:v for k,v in res["text"].items() if k != "line_samples"}
    short["transitions"] = {"counts": res["transitions"]["counts"], "list": res["transitions"]["list"][:20]}
    short["camera"] = {"seconds_by_move": res["camera"]["seconds_by_move"]}
    timeline = res.get("timeline") or {}
    if "regional_clock" in timeline:
        short["regional"] = regional.summary(timeline)
        short["timeline"] = {k: v for k, v in timeline.items()
                             if k not in ("events_v2", "compounds_v2", "regional_clock")}
    return rid, res, short


def _keep_sound(rid, video):
    """Keep the reel's own soundtrack (audio only) with its study, listened to like any song: so a clone can use the
    SAME music at the SAME timing. -> short description for Claude, or None when the reel is silent."""
    from cuttoedit.engine import beatmap as BM
    rd = env.HOME / "refs" / rid; snd = rd / "sound.m4a"
    r = subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(video), "-vn", "-map", "0:a:0?", "-c:a", "aac", "-b:a", "192k", str(snd)],
                       capture_output=True)
    if r.returncode or not snd.exists() or snd.stat().st_size < 2000:
        snd.unlink(missing_ok=True); return None
    mp = BM.music_presence(snd); info = {"beat_music": mp["beat_music"], "music_strength": mp["strength"], "duration": env.duration(snd)}
    if mp["beat_music"]:
        try: info["map"] = BM.analyse(snd)
        except Exception: pass
    (rd / "sound.json").write_text(json.dumps(info))
    m = info.get("map")
    return ("the reel's own music is kept: " + (BM.summary(m) if m else "no steady beat (ambient / voice)") +
            " - remake_reel uses it by default, at the same timing as the reel")


def _save_layout(rid, video):
    # Keep measurements only, including when a downloaded reference is discarded.
    from cuttoedit.engine import composition
    if not env.FACE_MODEL.is_file():
        return
    try:
        info = composition.read_reference(None, video, composition.detector(), None, None)
    except (ValueError, cv2.error):
        return
    if len(info["panels"]) > 1:
        (env.HOME/"refs"/rid/"layout.json").write_text(json.dumps(info))


def _analyze_reference_impl(video_path: str) -> list:
    src = _resolve_video(video_path)
    rid, res, short = _study(src, {"source": str(src)})
    _save_layout(rid, src)
    snd = _keep_sound(rid, src)
    return [json.dumps({"ref_id": rid, "reel_sound": snd, **short}, indent=1) + "\n\n" + CLONE_STEPS] + [Image(path=p) for p in res["images"]]


def _clone_reel_impl(link: str, use_browser_login: bool = False, browser: str | None = None) -> list:
    from cuttoedit import reel
    try:
        got = reel.download(link, use_browser_login, browser)
    except reel.LoginNeeded:
        return ["LOGIN NEEDED - Instagram wants a logged-in account for this reel. Ask the user exactly this (one message):\n"
                "'Instagram needs you to be logged in to fetch this reel. Can I use the Instagram login from your web browser "
                "(Chrome, Edge, Firefox or Safari)? I only use it for this one download and don't save it. Or, if you prefer, "
                "download the reel on your phone (Share > Download), put it in Downloads and tell me the file name.'\n"
                "If they say yes: call clone_reel again with use_browser_login=true (and browser='firefox' etc. if they name "
                "one). If they send a file instead: analyze_reference(<file name>)."]
    try:
        rid, res, short = _study(got["path"], {"link": got["url"], "creator": got.get("creator"), "handle": got.get("handle")})
        _save_layout(rid, got["path"])
        snd = _keep_sound(rid, got["path"])
    finally:
        reel.forget(got["path"])          # the video itself is not kept - only its sound, for the user's remake
    head = {"ref_id": rid, "reel": {"link": got["url"], "creator": got.get("creator"), "used_browser_login": got["used_login"]},
            "reel_sound": snd}
    return [json.dumps({**head, **short}, indent=1) + "\n\n" + CLONE_STEPS] + [Image(path=p) for p in res["images"]]


WHIP = {"whip_left": "whip_left", "whip_right": "whip_right", "whip_up": "whip_up", "whip_down": "whip_down",
        "zoom_in": "zoom_in", "zoom_out": "zoom_out"}


def _remake_plan_bits(tl, bounds, words=None):
    """Transitions / flashes at the remake's cut points, copying how each reel shot starts, + caption placement."""
    trans, fx = [], []
    for b in bounds:                                       # (t, type) or (t, type, {dur, dir}) from the reel's shot list
        t, ty = b[0], b[1]; ex = b[2] if len(b) > 2 and b[2] else {}
        if ty in WHIP:                                     # Transition Matcher: same direction, length and force as the reel
            mo = ex.get("motion") or {}; d_ = float(np.clip((mo.get("length") or .32) / 2, .08, .3))
            tr = {"t": round(t - .05, 3), "type": WHIP[ty], "dur": round(d_, 3)}
            if ty.startswith("whip") and mo.get("speed"): tr["strength"] = round(float(np.clip(mo["speed"] / .3, .35, 1.2)), 2)
            trans.append(tr)
        elif ty == "flash": fx.append({"t0": round(t - .04, 3), "t1": round(t + .08, 3), "type": "flash", "strength": .8})
        elif ty in ("dissolve", "mask", "blend"):          # a mix or reveal: same length as the reel's, half each side
            tr = {"t": round(t, 3), "type": ty, "dur": round(float(np.clip((ex.get("dur") or .4) / 2, .06, .6)), 3)}
            if ty == "mask": tr["dir"] = ex.get("dir") or "from_left"
            trans.append(tr)
        elif ty == "dip_to_black": trans.append({"t": round(t, 3), "type": "dip", "dur": .2})
        elif ty == "punch_in": trans.append({"t": round(t, 3), "type": "punch_in"})
        elif ty == "punch_out": trans.append({"t": round(t, 3), "type": "zoom_out", "dur": .14})
    caps = [e for e in tl.get("text", []) if e.get("kind") == "caption"]
    rdur = max(1e-3, sum(x["d"] for x in tl.get("shots", [])) or 1)
    sure = caps and sum(e["t1"] - e["t0"] for e in caps) >= .25 * rdur      # only trust the height when captions are steady
    cap_y = int(np.median([e["y"] for e in caps]) * 1920 - np.median([e["line_px"] for e in caps]) * .6) if sure else None
    return trans, fx, cap_y


def _read_locks(locks, keep_from):
    """locks -> (footage pins {shot: {clip, in}}, transition pins {shot: type|'keep'}, previous build or None).
    {"shot": 3} keeps shot 3 exactly as in keep_from (footage and transition); {"shot": 3, "clip": "a.mp4", "at_s": 2}
    pins footage; {"shot": 5, "transition": "dissolve" | "cut" | "keep"} pins the transition INTO shot 5."""
    prev = None
    if keep_from:
        d_, _ = _project(keep_from); rp = d_ / "remake.json"
        if not rp.exists(): raise ValueError("keep_from must be a project made by remake_reel or use_preset")
        prev = json.loads(rp.read_text())
    foot, tl_ = {}, {}
    for L in locks or []:
        n = int(L.get("shot", 0))
        if n < 1: continue
        if L.get("clip"): foot[n] = {"clip": str(_resolve_file(L["clip"], IMAGE_EXT | VIDEO_EXT, "photo or video")), "in": float(L.get("at_s", 0) or 0)}
        elif prev and "transition" not in L and n <= len(prev.get("slots", [])) and prev["slots"][n - 1].get("clip"):
            ps = prev["slots"][n - 1]; foot[n] = {"clip": ps["clip"], "in": ps["in"]}
        if "transition" in L: tl_[n] = str(L["transition"])
        elif prev and not L.get("clip"): tl_[n] = "keep"
    return foot, tl_, prev


def _apply_transition_locks(trans, fx, starts, tlocks, prev):
    """Put the pinned transitions at the cut into each locked shot; nothing else moves."""
    for n, ty in tlocks.items():
        if n < 2 or n > len(starts): continue
        tc = starts[n - 1]
        trans[:] = [x for x in trans if abs(x["t"] - tc) > .12]; fx[:] = [x for x in fx if not (x.get("type") == "flash" and abs(x["t0"] - tc) < .12)]
        if ty == "keep" and prev:
            pst = prev.get("starts") or []; pc = pst[n - 1] if n - 1 < len(pst) else None
            if pc is not None:
                for x in prev.get("trans", []):
                    if abs(x["t"] - pc) <= .12: trans.append({**x, "t": round(x["t"] - pc + tc, 3)})
                for x in prev.get("fx", []):
                    if x.get("type") == "flash" and abs(x["t0"] - pc) < .12: fx.append({**x, "t0": round(x["t0"] - pc + tc, 3), "t1": round(x["t1"] - pc + tc, 3)})
        elif ty not in ("cut", "keep", "none"):
            t2, f2, _ = _remake_plan_bits({}, [(tc, ty, {})])
            if not t2 and not f2 and ty in MIX_DUR_TYPES: t2 = [{"t": round(tc, 3), "type": ty}]
            trans.extend(t2); fx.extend(f2)
    trans.sort(key=lambda x: x["t"])


MIX_DUR_TYPES = set(effects.MIX_DUR)


def _build_checked(slots, scans, base, work, tl, plan_bits, target=None, strength=.85):
    """Build a montage with the Fix loop and score it with the Judge. Returns (judge result, notes)."""
    from cuttoedit.engine import remake as R, judge as J
    planned = [round(float(x), 3) for x in np.cumsum([sl["d"] for sl in slots])[:-1]]

    def _score(v):
        g_ = R.measure_light(v, planned); r_ = J.judge(tl, plan_bits, planned, g_["cuts"], g_)
        r_["invisible_at"] = g_["invisible_at"]; return r_
    loop = R.fix_loop(slots, scans, str(base), str(work), target, strength, _score, rounds=2, budget_s=90)
    res = _score(str(base)); res.pop("invisible_at", None)
    notes = []
    if len(loop["history"]) > 1:
        notes.append(f"fix loop: score {loop['history'][0]} -> {loop['score']}" + (f" (new footage for {loop['repicked']} shot(s) whose cut didn't show)" if loop["repicked"] else ""))
    return res, notes


def _slot_bounds(tl, slots):
    """(cut time, how the next reel shot comes in, {dur, dir, motion}) at every cut of a montage."""
    t, bounds = 0.0, []
    for sl in slots[:-1]:
        t += sl["d"]; nx = slots[sl["i"] + 1]; rs = tl["shots"][nx["i"]] if nx["i"] < len(tl["shots"]) else {}
        bounds.append((round(t, 4), nx.get("in_type", "cut"), {"dur": nx.get("in_dur"), "dir": rs.get("in_dir"), "motion": rs.get("in_motion")}))
    return bounds


def _text_look(tl):
    """The reel's most-used text look (measured per text line in the study), for caption_style 'matched'."""
    looks = [e["style"] for e in tl.get("text", []) if e.get("style")]
    if not looks: return None
    try:
        from cuttoedit.engine.looks import merge_styles
        m = merge_styles(looks) or {}
    except Exception:
        return None
    anims = [l.get("anim") for l in looks if l.get("anim")]
    if anims: m["anim"] = max(set(anims), key=anims.count)
    return m


def _finish_like(tl, scans):
    """The reel's finish: corner darkening and film grain, beyond what the user's clips already have."""
    fin = (tl.get("colour_target") or {}).get("finish")
    if not fin: return {}
    try:
        from cuttoedit.engine.looks import finish
        mine = finish([f for sc in scans for f in sc["frames"][::max(1, len(sc["frames"]) // 6)]])["vignette"]
    except Exception:
        mine = 0.0
    out = {"grain": round(float(np.clip((fin.get("grain", .008) - .008) * 4, 0, .03)) + .002, 4)}
    v = float(np.clip((fin.get("vignette", 0) - mine) * .5, 0, .45))
    out["vignette"] = {"shape": "soft", "strength": round(v, 3), "neutral": True} if v > .04 else {"shape": "none"}
    return out


def _remake_impl(ref_id, clips, mode="auto", music="reel", colour_match=True, colour_strength=.85, length=None, locks=None, keep_from=None,
                 song=None, layered_grids=False):
    from cuttoedit.engine import remake as R, judge as J
    rd, rm = _ref(ref_id); a = json.loads((rd / "analysis.json").read_text()); tl = a.get("timeline")
    if not tl or not tl.get("shots"):
        raise ValueError("this reel was studied by an older version of Cut To Edit - study it again with clone_reel, then remake")
    if layered_grids:
        if mode == "talking" or locks or keep_from or song or length:
            raise ValueError("Layered grids require an unlocked montage at original reference timing")
        tl = layers.montage_timeline(tl)
        mode = "montage"
    names = clips if isinstance(clips, list) else [x for x in re.split(r"\s*\|\s*|\n", str(clips)) if x.strip()]
    srcs = [_resolve_video(n) for n in names]
    if not srcs: raise ValueError("tell me which clips to use (file names in Downloads)")
    foot, tlocks, prev = _read_locks(locks, keep_from)
    srcs += [Path(v["clip"]) for v in foot.values() if Path(v["clip"]) not in srcs]
    scans = [R.scan_clip(p_) for p_ in srcs]
    talking_reel = (a.get("people", {}).get("face_on_screen_share") or 0) >= .6 and (a.get("speech", {}).get("talking_share") or 0) >= .5
    user_talks = max(sc["speech_share"] for sc in scans) >= .45
    if mode == "auto": mode = "talking" if (talking_reel and user_talks) else "montage"
    bpm = tl.get("bpm") or a.get("suggest", {}).get("music_bpm") or 100
    snap = (a.get("sound", {}).get("cuts_on_beat_share") or 0) >= .4
    target = tl.get("colour_target") if colour_match else None
    work = env.HOME / "remakes" / uuid.uuid4().hex[:8]; work.mkdir(parents=True)
    fixes = []
    song_m = None; reel_sound = None
    if song:                                              # the user's own song: listen first
        from cuttoedit.engine import beatmap as BM
        song_p = _resolve_file(song, SONG_EXT, "song"); song_m = BM.analyse(song_p)
    elif music in ("reel", "auto") and (rd / "sound.m4a").exists():     # DEFAULT: the reel's own music, same timing
        sj = json.loads((rd / "sound.json").read_text()) if (rd / "sound.json").exists() else {}
        talky = float(a.get("speech", {}).get("talking_share") or 0) > .5 and not sj.get("beat_music")
        if mode == "talking" and talky:                    # someone else's voice under the user's voice: no
            fixes.append("the reel's sound is mostly the creator talking, so an original track plays under your voice instead")
            music = "ours"
        else:
            reel_sound = sj; song_p = rd / "sound.m4a"
            song_m = sj.get("map") or {"bpm": tl.get("bpm") or bpm, "beats": [], "downbeats": [], "accents": [], "drop": None,
                                       "beat_energy": [], "duration": sj.get("duration") or 999, "beat_s": .5}
    if reel_sound is not None and mode == "montage" and not length:
        song_st = 0.0                                      # the reel's cut map on the reel's own song: nothing moves
        fixes.append("the reel's own music plays at the same timing - your clips cut exactly where the reel cuts")
    elif mode == "montage" and song_m and (song_m.get("beats") or not reel_sound):   # cuts moved onto THEIR song's beats
        ds = [s_["d"] for s_ in tl["shots"]]
        if length: ds = [x * float(length) / max(1e-3, sum(ds)) for x in ds]
        song_st, new_d, song_share = align_cut_map(song_m, R.frame_exact(ds))
        tl = {**tl, "shots": [{**s_, "d": nd, "on_beat": False} for s_, nd in zip(tl["shots"], new_d)]}
        fixes.append(f"cuts moved onto {'the reel' if reel_sound is not None else 'your'} song's beats ({int(song_share * 100)}% on the beat)")
    elif reel_sound is not None and mode == "montage":     # a new length on a beatless reel sound: scale, start at 0
        song_st = 0.0
    if mode == "montage":
        slots = R.plan_slots(tl, scans, None if song_m or layered_grids else (bpm if (music != "none" or snap) else None), snap, None if song_m else length, locks=foot)
        fixes += slots[0].get("notes", [])
        base = work / "remake.mp4"; strength = float(colour_strength)
        planned = [round(float(x), 3) for x in np.cumsum([sl["d"] for sl in slots])[:-1]]   # where we cut, to the frame
        pre_plan = _remake_plan_bits(tl, _slot_bounds(tl, slots))
        jplan = {"transitions": pre_plan[0], "fx": pre_plan[1]}

        def _score(v):                                       # the Judge, on the real picture, every round of the Fix loop
            g_ = R.measure_light(v, planned); r_ = J.judge(tl, jplan, planned, g_["cuts"], g_)
            r_["invisible_at"] = g_["invisible_at"]; _score.last = (g_, r_); return r_
        loop = R.fix_loop(slots, scans, str(base), str(work), target, strength, _score)
        got = R.measure_light(base, planned); strength = loop["strength"]
        if len(loop["history"]) > 1:
            what = ([f"new footage for {loop['repicked']} shot(s) whose cut didn't show"] if loop["repicked"] else []) + \
                   (["stronger colour match"] if strength > colour_strength else [])
            fixes.append(f"fix loop: score {loop['history'][0]} -> {loop['score']} ({', '.join(what) or 'kept the first version - it was best'})")
        out = _start_project_impl(str(base), remove_pauses=False)
        pid = re.search(r"project_id: (\w+)", out).group(1); d, meta = _project(pid)
        meta["clips"] = [str(srcs[0])]; meta["remake_of"] = ref_id; (d / "meta.json").write_text(json.dumps(meta))
        bounds = _slot_bounds(tl, slots)
        trans, fx, cap_y = _remake_plan_bits(tl, bounds)
        _apply_transition_locks(trans, fx, [0.0] + [b[0] for b in bounds], tlocks, prev)
        chk = J.judge(tl, {"transitions": trans, "fx": fx, "text_look": _text_look(tl)}, planned, got["cuts"], got)
        text_slots = [{"t0": e["t0"], "t1": e["t1"], "kind": e["kind"], "y_px": int(e["y"] * 1920), "line_px": e["line_px"], "lines": e["lines"],
                       "size": int(e["line_px"] * (1.12 if (e.get("style") or {}).get("caps") else 1.0 if e["lines"] > 1 else 1.35)),
                       **({"look": e["style"]} if e.get("style") else {})}
                      for e in tl.get("text", []) if e["t0"] < got["dur"]]
        shots = [{"shot": s_["i"] + 1, "length_s": s_["d"], "from": Path(s_["clip"]).name, "at_s": s_["in"], "move": s_["move"],
                  **({"role": s_["role"]} if s_.get("role") in ("action", "reaction") else {}),
                  **({"speed": s_["speed"]} if s_.get("speed", 1) < 1 else {}), **({"locked": True} if s_.get("locked") else {})} for s_ in slots]
        shots_raw = slots
    else:
        graded = []
        for sc in scans:
            if target:
                lut = R.colour_lut(sc["colour"], target, str(work / f"lut_{len(graded)}.cube"), colour_strength)
                g_ = work / f"graded_{len(graded)}{Path(sc['path']).suffix or '.mp4'}"; R.grade_clip(sc["path"], lut, g_); graded.append(str(g_))
            else: graded.append(sc["path"])
        out = _start_project_impl(graded if len(graded) > 1 else graded[0], remove_pauses=True)
        pid = re.search(r"project_id: (\w+)", out).group(1); d, meta = _project(pid)
        meta["clips"] = [str(x) for x in srcs]; meta["remake_of"] = ref_id; (d / "meta.json").write_text(json.dumps(meta))
        words = json.loads((d / "words.json").read_text()); dur = float(meta["duration"]); rdur = sum(s_["d"] for s_ in tl["shots"])
        starts = [w["t0"] for w in words] or [0.0]; bounds, t = [], 0.0
        for s_ in tl["shots"][:-1]:
            t += s_["d"]; want = t / rdur * dur; nx = tl["shots"][len(bounds) + 1]
            near = min(starts, key=lambda x: abs(x - want)); bounds.append((round(near, 3), nx["in"], {"dur": nx.get("in_dur"), "dir": nx.get("in_dir"), "motion": nx.get("in_motion")}))
        bounds = [b for k, b in enumerate(bounds) if k == 0 or b[0] - bounds[k - 1][0] > .35]
        trans, fx, cap_y = _remake_plan_bits(tl, bounds)
        framings = [{"t": 0, "z": 1.0}] + [{"t": round(b[0] - .02, 3), "z": 1.12 if k % 2 == 0 else 1.0} for k, b in enumerate(bounds)]
        cut_pts = [b[0] for b in bounds]; got = R.measure_light(d / "cut.mp4", cut_pts)
        chk = J.judge(tl, {"transitions": trans, "fx": fx}, cut_pts, None, got, "talking")
        text_slots = None; shots = None; shots_raw = None
    # clips are already colour-matched to the reel: no extra look, and no talking-head background dim/blur on top
    plan = {"remake_of": ref_id, "transitions": trans, "fx": fx, "camera": {"drift": .015, "sway": 2},
            "look": "none" if target else "clean", "bg_dim": 0, "bg_blur": 0, "grain": .004}
    plan.update(_finish_like(tl, scans))
    tlook = _text_look(tl)
    if tlook: plan["text_look"] = tlook                    # Type Matcher: how the reel's words look and appear
    if mode == "talking": plan["camera"]["framings"] = framings
    if tl.get("band"):                                    # the reel shows its picture as a cinematic strip on black: so do we
        fys = ([sl.get("face_y") for sl in slots if sl.get("face_y") is not None] if mode == "montage" else
               [float(np.nanmedian(sc["face_y"])) for sc in scans if np.isfinite(sc["face_y"]).any()])
        src_y = float(np.clip(np.median(fys) + .02, .3, .7)) if fys else .5      # keep faces (eyes to chin) inside the band
        plan["frame"] = {"aspect": tl["band"]["aspect"], "y": tl["band"]["y"], "src_y": round(src_y, 3)}
    if song_m and mode == "montage":
        tot = sum(sl["d"] for sl in slots); info = _song_save(d, song_p, song_m, song_st, song_st + tot, lead=True, vol=1.0)
        plan["song"] = {k: info[k] for k in ("start", "end", "bpm", "lead", "vol")}
    elif reel_sound is not None:                           # talking remake: the reel's music under their voice, same start
        info = _song_save(d, song_p, song_m, 0.0, min(song_m["duration"], float(meta.get("duration", 60)) + .3), lead=False, vol=.3)
        plan["song"] = {k: info[k] for k in ("start", "end", "bpm", "lead", "vol")}
    elif song_m:
        _fit_music_impl(pid, song)
    elif music == "none": plan["music_choice"] = "none"
    else: plan["music_bpm"] = bpm
    if cap_y: plan["caption_y_hint"] = cap_y
    plan["cut_times"] = [b[0] for b in bounds]
    if layered_grids:
        plan["layer_stack"] = layers.montage_stack(tl, plan["cut_times"], got["dur"], slots=slots)
        chk["grid_layers"] = len(plan["layer_stack"]["layers"])
    ch = _choices(d)
    ch.update({"style": ch.get("style") or f"remake:{ref_id}", "font": ch.get("font") or "template",
               "colors": ch.get("colors", []), "media": ch.get("media") or "own clips", "extras": ch.get("extras") or "none"})
    if song_m: ch["music"] = "the reel's sound" if reel_sound is not None else "own song"
    (d / "choices.json").write_text(json.dumps(ch))
    if "regional_clock" in tl:
        chk["regional"] = regional.summary(tl)
        if layered_grids:
            chk["regional"]["scope"] = "Grid layers compiled. The plan score excludes their visual fidelity."
    (d / "remake.json").write_text(json.dumps({"ref_id": ref_id, "mode": mode, "work": str(work), "check": chk, "fixes": fixes,
                                              "music": music, "bpm": bpm, "cuts": [b[0] for b in bounds],
                                              "starts": [0.0] + [b[0] for b in bounds], "trans": trans, "fx": fx,
                                              "slots": [{k_: v for k_, v in sl.items() if k_ in ("clip", "in", "d", "speed", "hold")} for sl in (shots_raw or [])],
                                              "frames": R.count_frames(d / "cut.mp4")}))
    music_said = ("the reel's own music, same timing as the reel" if reel_sound is not None else
                  "their own song, cuts on its beats" if song_m else "none" if music == "none" else f"an original track at {bpm} BPM")
    if mode == "montage":
        try: chk["footage"] = R.check_footage(tl, scans)
        except Exception: pass
    head = {"project_id": pid, "mode": mode, "shots": len(tl["shots"]), "music": music_said, "self_check": chk, "fixed_automatically": fixes,
            "beat_synced": bool(snap and music != "none"), "colour_matched": bool(target), "plan_base": plan}
    if shots: head["shot_list"] = shots
    if text_slots: head["text_slots"] = text_slots
    steps = ("NEXT:\n1. Tell the user in 2-3 plain lines what you built: " + (
        "their clips cut into the reel's shots in the same order and lengths" if mode == "montage" else
        "their talking clip, with the reel's cut rhythm, transitions and colour") +
        f", and the reference similarity (framing unverified, {chk['score']}/100" + (f"; weakest: {chk['fix_first']}" if chk.get("fix_first") else "") + ")." +
        (" Their footage readiness is low - give self_check.footage.advice in one plain line (what clips would get closer)."
         if (chk.get("footage") or {}).get("ready", 100) < 70 else "") + "\n"
        "2. Build the plan from plan_base (keep remake_of, transitions, fx, camera, music, look, bg_dim/bg_blur 0 - the colour is already matched; keep frame when present - it is the reel's cinematic band). Pick the cloned style for "
        "captions/graphics if one was saved, else the closest template. Put captions where the reel's stills show them (caption_y_hint, when given, is the measured height - check it against the stills).\n" + (
        "3. TEXT: the reel shows text at text_slots (times, height, size, look). Use their supplied wording or draft "
        "short lines from their topic and put one caption per slot at those times - plain seconds work. Draw it the reel's "
        "way: caption style 'matched' with y = y_px, size = size and look = the slot's look (colour, outline, weight, plate, "
        "capitals, animation are measured) - unless a cloned style's own caption style fits better.\n"
        if mode == "montage" else "3. Captions follow the user's own words (transcript above) as usual.\n") +
        "4. Style, fonts, colours, footage and extras are pre-answered from the reel (change any with save_choices if "
        "they ask - e.g. their brand font, a logo or their own music). Then: storyboard -> their OK -> render. After render_status says done, call "
        "compare_with_reel(project_id, ref_id) - it shows the side-by-side with the final closeness score.\n"
        "Never put the reel's footage, logo or the creator's face in it - the user's clips replace every shot. The reel's own "
        "music plays by default (music='reel'); render with music='auto' and it is used - don't add it again.\n"
        "The transition score checks the plan. Inspect preview motion, timing and any skipped or unsupported "
        "effects before approval. Preserve locks and disclose unresolved differences. Use compare_with_reel "
        "after rendering to check the final file.")
    body = out.split("NEXT:")[0]
    body = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("{\"source\""))   # no internal file paths
    return json.dumps(head, indent=1) + "\n\n" + body + "\n" + steps


@mcp.tool()
def remake_reel(ref_id: str, clips: str | list[str], mode: str = "auto", music: str = "reel", colour_match: bool = True,
                colour_strength: float = 0.85, length_s: float | None = None, locks: list[dict] | None = None,
                keep_from: str | None = None, song: str | None = None, layered_grids: bool = False):
    """Remake a studied reel (clone_reel / analyze_reference first) on the user's OWN clips - any footage: phone, camera,
    drone, b-roll or talking to camera. Copies the reel's timeline shot by shot (each shot's length, how it starts -
    cut/whip/zoom/flash - the camera move, when text appears and where), matches the colour of every clip to the reel and
    to each other, and lines cuts up with the beat of our soundtrack like the reel does. Self-checks the result against
    the reel before you show anything and returns a 0-100 closeness score.
    layered_grids=True compiles detected grid reveals on an unlocked original-timing montage.
    clips = file names in Downloads (several allowed). mode = "auto" (talking-to-camera reels + a talking clip keep the
    user's speech; otherwise a montage that fills each shot with their best moments), "montage" or "talking".
    music = "reel" (DEFAULT: the reel's OWN music at the same timing - an exact clone: their clips cut where the reel cuts,
    on the same song), "ours" (an original soundtrack at the reel's tempo) or "none" (no music, they add a sound in the
    app). length_s = optional target length (the reel's rhythm is scaled to fit, cuts moved onto the song's beats).
    LOCKS (when the user likes a shot or transition and wants to rebuild the rest): keep_from = the earlier project_id,
    locks = [{"shot": 3}] keeps shot 3 exactly as before (footage + transition), {"shot": 3, "clip": "a.mp4", "at_s": 2.5}
    pins footage, {"shot": 5, "transition": "dissolve" | "mask" | "cut" | "keep" | any transition name} pins the
    transition into shot 5. Unlocked shots are picked again. song = the user's OWN song (file in Downloads): it is
    listened to first and the reel's cuts are moved onto its beats (pass it here - never add a song only at render).
    May return a pending task_id: then call check_task."""
    rd, _ = _ref(ref_id)
    if not layered_grids and (rd/"layout.json").exists() and mode=="auto" and not (locks or keep_from or song or length_s):
        info=json.loads((rd/"layout.json").read_text())
        names=clips if isinstance(clips,list) else [x.strip() for x in re.split(r"[|\n]",clips) if x.strip()]
        sound=rd/"sound.m4a" if music=="reel" and (rd/"sound.m4a").is_file() and SANDBOX is None else None
        track="reference" if sound else ("auto" if music=="ours" else "none")
        return _bounded("matching the panel layout", auto_edit.serialized, director.run,
                        sys.modules[__name__],names,None,None,None,track,None,None,(info,sound,None))
    return _bounded("remaking the reel on your clips", _remake_impl, ref_id, clips, mode, music, colour_match, colour_strength,
                    length_s, locks, keep_from, song, layered_grids)


def _check_footage_impl(ref_id, clips):
    from cuttoedit.engine import remake as R
    rd, rm = _ref(ref_id); tl = json.loads((rd / "analysis.json").read_text()).get("timeline")
    if not tl or not tl.get("shots"): raise ValueError("study the reel again with clone_reel first (older study)")
    names = clips if isinstance(clips, list) else [x for x in re.split(r"\s*\|\s*|\n", str(clips)) if x.strip()]
    scans = [R.scan_clip(_resolve_video(n)) for n in names]
    res = R.check_footage(tl, scans)
    return json.dumps(res, indent=1) + ("\n\nTell the user the readiness in one line and any advice in plain words. They can go "
                                        "ahead with remake_reel anyway - the advice only says what would score higher.")


@mcp.tool()
def check_footage(ref_id: str, clips: str | list[str]):
    """Before a remake: can these clips make this reel? Compares what the reel needs (close / medium / wide / detail
    shots, how many different-looking shots, length) with what the user's clips have, gives a 0-100 readiness and
    plain advice on what footage would get closer. Runs on the user's computer. clips = file names in Downloads.
    May return a pending task_id: then call check_task."""
    return _bounded("checking your footage against the reel", _check_footage_impl, ref_id, clips)


@mcp.tool()
def rate_edit(project_id: str, rating: float, note: str | None = None):
    """The user's own 1-10 rating of a finished edit. Saved on their computer next to the scorer's parts; after 20
    ratings the scorer re-weights itself to match their taste (what THEY call close). Call it when the user says how
    good an edit is ("that's a 9", "this is bad")."""
    from cuttoedit.engine import judge as J
    d, meta = _project(project_id)
    rj = json.loads((d / "remake.json").read_text()) if (d / "remake.json").exists() else {}
    if meta.get("composition"):return director.feedback(sys.modules[__name__],project_id,rating,note)
    parts = (rj.get("final_check") or rj.get("check") or {}).get("parts") or {}
    if not parts: return "Saved nothing: this project has no closeness score yet (render it and run compare_with_reel first)."
    out = J.rate(parts, max(1.0, min(10.0, float(rating))), note, rj.get("mode"))
    return json.dumps(out) + "\n\nThank the user in one line."


# ============================================================== Style Mixer: exact presets, mix-in menu, music like this
PRESETS_FILE = Path(__file__).parent / "presets.json"


def _presets():
    try: return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    except Exception: return {}


def _preset(pid):
    P = _presets(); key = str(pid).strip().lower().replace(" ", "-").replace("'", "")
    for k, v in P.items():
        if key in (k, v["label"].lower().replace(" ", "-").replace("'", ""), v.get("from_recipe")): return v
    raise ValueError(f"unknown preset '{pid}' - choose one of: " + ", ".join(v["label"] for v in P.values()))


def _music_like_impl(song):
    from cuttoedit.engine.musicmatch import match
    return match(_resolve_file(song, {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus", ".mpeg", ".mp4", ".mov"}, "song"))


def _clip_for_preset(path, work, k):
    """Photos become 4-second clips so every preset can take photos, videos or a mix."""
    if Path(path).suffix.lower() not in IMAGE_EXT: return str(path)
    out = work / f"photo_{k:02d}.mp4"
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-loop", "1", "-t", "4", "-i", str(path), "-vf",
                    "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out)], check=True)
    return str(out)


def _preset_captions(pr, texts):
    slots = dict(pr.get("slots") or {}); slots.update({k: v for k, v in (texts or {}).items() if v not in (None, "")})
    caps = []
    for tx in pr.get("text", []):
        c = {k: v for k, v in tx.items() if k not in ("slot", "example", "word_times", "footer_slot")}
        val = slots.get(tx.get("slot"), "")
        if tx["style"] == "clock":
            e = val if isinstance(val, dict) else {"note": str(val)}
            if not (e.get("time") or e.get("note")): continue
            c.update(time=str(e.get("time", "")), note=str(e.get("note", "")))
        else:
            if not str(val).strip(): continue
            c["text"] = str(val)
            if tx["style"] == "oneday" and tx.get("footer_slot"): c["footer"] = str(slots.get(tx["footer_slot"], ""))
            ws = str(val).split()
            if tx.get("word_times") and len(tx["word_times"]) == len(ws):
                c["words"] = [{"w": w, "t": round(c["t0"] + dt, 3)} for w, dt in zip(ws, tx["word_times"])]
        caps.append(c)
    return caps


def _preset_impl(preset, clips, texts=None, music="ours", music_like=None, locks=None, keep_from=None, song=None):
    from cuttoedit.engine import remake as R
    pr = _preset(preset)
    names = clips if isinstance(clips, list) else [x for x in re.split(r"\s*\|\s*|\n", str(clips)) if x.strip()]
    srcs = [_resolve_file(n, IMAGE_EXT | VIDEO_EXT, "photo or video") for n in names]
    if not srcs: raise ValueError("tell me which clips or photos to use (file names in Downloads)")
    work = env.HOME / "remakes" / uuid.uuid4().hex[:8]; work.mkdir(parents=True)
    foot, tlocks, prev = _read_locks(locks, keep_from)
    srcs += [Path(v["clip"]) for v in foot.values() if Path(v["clip"]) not in srcs]
    use = [_clip_for_preset(p_, work, k) for k, p_ in enumerate(srcs)]
    conv = {str(a_): str(b_) for a_, b_ in zip(srcs, use)}
    scans = [R.scan_clip(p_) for p_ in use]
    durs = R.frame_exact([s_["d"] for s_ in pr["shots"]])                # the cut map on whole frames, no drift
    song_m = song_p = None; song_share = None; old_edges = list(np.cumsum([0.0] + durs))
    if song:                                                 # the user's own song: listen first, then put the cuts on ITS beats
        from cuttoedit.engine import beatmap as BM
        song_p = _resolve_file(song, SONG_EXT, "song"); song_m = BM.analyse(song_p)
        song_st, durs, song_share = align_cut_map(song_m, durs)
    live_ix = [k for k, s_ in enumerate(pr["shots"]) if not s_.get("black")]
    live = [{"d": durs[k], "in": "cut", "move": "still", "face": None, "role": pr["shots"][k].get("role")} for k in live_ix]
    lk = {live_ix.index(n - 1) + 1: {**v, "clip": conv.get(v["clip"], v["clip"])} for n, v in foot.items() if n - 1 in live_ix}
    filled_l = R.plan_slots({"shots": live}, scans, None, False, locks=lk)
    notes = filled_l[0].get("notes", []) if filled_l else []
    filled = iter(filled_l)
    slots, t = [], 0.0
    for k, s_ in enumerate(pr["shots"]):                       # the preset's exact cut map; black slots stay black
        sl = {"i": k, "d": durs[k], "black": True, "move": "still"} if s_.get("black") else {**next(filled), "i": k, "d": durs[k]}
        slots.append(sl); t += sl["d"]
    base = work / "preset.mp4"
    ptl = {"shots": [{"d": durs[k], "in": "cut"} for k in range(len(durs))]}
    check, loop_notes = _build_checked(slots, scans, base, work, ptl, {})
    notes = (notes or []) + loop_notes
    out = _start_project_impl(str(base), remove_pauses=False)
    pid = re.search(r"project_id: (\w+)", out).group(1); d, meta = _project(pid)
    meta["clips"] = [str(srcs[0])]; meta["preset"] = pr["id"]; (d / "meta.json").write_text(json.dumps(meta))
    plan = json.loads(json.dumps(pr["plan"]))
    plan["captions"] = _preset_captions(pr, texts)
    starts, acc = [], 0.0
    for sl in slots: starts.append(round(acc, 3)); acc += sl["d"]
    if song_m:                                               # transitions, text and looks move with their cuts
        plan = _remap_times(plan, old_edges, list(np.cumsum([0.0] + durs)))
        info = _song_save(d, song_p, song_m, song_st, song_st + acc, lead=True, vol=1.0)
        plan["song"] = {k: info[k] for k in ("start", "end", "bpm", "lead", "vol")}
    plan["cut_times"] = starts[1:]; plan["preset"] = pr["id"]
    if tlocks: _apply_transition_locks(plan.setdefault("transitions", []), plan.setdefault("fx", []), starts, tlocks, prev)
    frames = R.count_frames(d / "cut.mp4")
    (d / "remake.json").write_text(json.dumps({"preset": pr["id"], "mode": "preset", "starts": starts, "cuts": starts[1:],
                                              "trans": plan.get("transitions", []), "fx": plan.get("fx", []), "frames": frames,
                                              "slots": [{k_: v for k_, v in sl.items() if k_ in ("clip", "in", "d", "speed", "hold", "black")} for sl in slots]}))
    for sl, st in zip(slots, starts):                          # black slots stay true black (no colour look on them)
        if sl.get("black"): plan.setdefault("look_segments", []).append({"t0": st, "t1": round(st + sl["d"] + .05, 3), "look": "none"})
    mus = dict(pr.get("music") or {}); why = None
    if music_like:
        m = _music_like_impl(music_like); mus = {"music_mood": m["music_mood"], "music_bpm": m["music_bpm"]}; why = m["why"]
    if music == "none" and not song_m: plan["music_choice"] = "none"
    elif not song_m: plan.update(mus)
    _plan_arg(d, plan, f"preset {pr['label']}")
    ch = _choices(d)
    ch.update({"style": f"preset:{pr['id']}", "font": "preset", "colors": [], "media": "own clips", "extras": "none"})
    if song_m: ch["music"] = "own song"
    (d / "choices.json").write_text(json.dumps(ch))
    used = sorted({Path(s_["clip"]).name for s_ in slots if s_.get("clip")})
    shown = {c.get("slot"): pr["slots"].get(c.get("slot")) for c in pr.get("text", []) if c.get("slot") and c.get("slot") not in (texts or {})}
    head = {"project_id": pid, "preset": pr["label"], "length_s": round(acc, 2), "shots": len(slots),
            "clips_used": len(used),
            "music": (f"THEIR song - {BM.summary(song_m, (song_st, song_st + acc))}; {int(song_share * 100)}% of the cuts land on its beats"
                      if song_m else "none" if music == "none" else f"original {mus.get('music_mood')} at {mus.get('music_bpm')} BPM"),
            "music_like": why, "example_text_still_in_use": {k: v for k, v in shown.items() if v} or None,
            "frames": {"expected": int(round(acc * 30)), "built": frames},
            "self_check": {"score": check["score"], "parts": check["parts"], "fix_first": check.get("fix_first")},
            "footage_notes": notes or None, "locked_shots": sorted(foot) or None}
    steps = ("NEXT:\n1. Tell the user in 2 plain lines: their clips are cut into the " + pr["label"] + " cut map exactly ("
             f"{len(slots)} shots, {round(acc, 1)} s), with its transitions, text and look.\n"
             "2. If example_text_still_in_use is not empty, ask for their words in ONE message (" + pr.get("ask", "the text") + ") - "
             "then edit_plan with the new caption text (keep t0/t1/style). Never leave example dates/times as if they were real.\n"
             "3. Show the storyboard (storyboard(project_id)) -> their OK -> render(project_id). Optional: mix in another look, "
             "text style or transition first (style_mixer shows the menu).")
    return json.dumps(head, indent=1) + "\n\n" + steps


@mcp.tool()
def use_preset(preset: str, clips: str | list[str], texts: dict | None = None, music: str = "ours", music_like: str | None = None,
               locks: list[dict] | None = None, keep_from: str | None = None, song: str | None = None):
    """Edit the user's clips or photos with one of the six exact Style Mixer presets - the same cut map, timing,
    transitions, text and colour as the original: 'Digicam Recap', "Director's Cut", 'STRIDE', 'One Day',
    'Nested Photo Loop', 'Photo Portal'. clips = file names in Downloads (videos and/or photos, in story order).
    texts = the user's words for the preset's text slots (e.g. {"title": "2026", "chapter1": "jan", "ending": "thank you"},
    Director {"title": "line one\nline two"}, One Day {"words": "six title words here", "footer": "...",
    "entry1": {"time": "07:10", "note": "coffee"}}). music = "ours" (an original track in the preset's tempo and feel),
    "none" (add a sound in the app later). music_like = a song file the user likes: Cut To Edit measures it and makes
    an ORIGINAL track with the same tempo and feel (nothing is copied). locks / keep_from: keep shots or transitions the
    user liked while rebuilding the rest - same as remake_reel ([{"shot": 3}] with keep_from=<earlier project_id>,
    {"shot": 3, "clip": "a.mp4", "at_s": 2}, {"shot": 5, "transition": "dissolve"}). Clips shorter than a shot are slowed
    down / held - the preset keeps its exact length. song = the user's OWN song (file in Downloads) to use as the
    soundtrack: it is listened to first, the best stretch is found and the preset's cuts land on its beats.
    May return a pending task_id: call check_task."""
    return _bounded("building the preset on your clips", _preset_impl, preset, clips, texts, music, music_like, locks, keep_from, song)


@mcp.tool()
def music_like(song: str) -> str:
    """Measure a song the user likes (a trend sound, a track they can't publish) and suggest the closest ORIGINAL
    Cut To Edit music: same tempo, similar energy, brightness and mood. Returns music_mood + music_bpm to put in the
    plan (or pass music_like to use_preset). The song is only measured on the user's computer; nothing is copied."""
    m = _music_like_impl(song)
    return json.dumps(m, indent=1) + ("\n\nNEXT: tell the user in one line what you measured and that the new track is original. "
                                      "Put music_mood and music_bpm in the plan (edit_plan), or pass music_like to use_preset.")


# ------------------------------------------------------------------ MUSIC FIRST: the user's own song drives the edit
SONG_EXT = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus", ".mpeg", ".mp4", ".mov"}


def _song_cut(src, dst, t0, t1, fade_out=.6):
    """The chosen stretch of the song, with a tiny fade in and a clean fade out (no click, no abrupt stop)."""
    L = max(.5, t1 - t0)
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-ss", f"{t0:.4f}", "-t", f"{L + .05:.4f}", "-i", str(src), "-vn", "-ac", "2",
                    "-ar", "48000", "-af", f"afade=t=in:d=0.015,afade=t=out:st={max(0, L - fade_out):.3f}:d={fade_out:.3f}",
                    str(dst)], check=True)


def _song_save(d, src, m, t0, t1, lead, vol):
    """Keep the analysed song with the project: song.wav (the chosen stretch) + song.json (its beats on the video's clock)."""
    _song_cut(src, d / "song.wav", t0, t1)
    rel = lambda xs: [round(x - t0, 4) for x in xs if t0 - 1e-3 <= x < t1]
    info = {"start": round(t0, 4), "end": round(t1, 4), "bpm": m["bpm"], "lead": bool(lead), "vol": float(vol),
            "beats": rel(m["beats"]), "downbeats": rel(m["downbeats"]), "accents": rel(m["accents"]),
            "drop": (round(m["drop"] - t0, 4) if m.get("drop") is not None and t0 <= m["drop"] < t1 else None),
            "beat_energy": [e for b, e in zip(m["beats"], m["beat_energy"]) if t0 - 1e-3 <= b < t1]}
    (d / "song.json").write_text(json.dumps(info)); return info


def align_cut_map(m, durs, energy_weight=.3):
    """Use the user's song for a FIXED cut map (a preset, a reel's rhythm): find where in the song the map's cuts fall
    on the most beats, then move each cut onto the nearest beat (within 0.12 s, never shorter than 2 frames).
    Returns (song_start, new_durations, share_of_cuts_on_beat)."""
    from cuttoedit.engine.remake import frame_exact
    B = np.array(m["beats"]); L = float(sum(durs)); cuts = np.cumsum(durs)[:-1]
    best = (-1, 0.0)
    for st in [b for b in B if b + L <= m["duration"] - .05]:
        rel = B - st; sc = 0.0
        for c in cuts:
            dd = float(np.min(np.abs(rel - c))); sc += 1.0 if dd < .04 else max(0.0, 1 - (dd - .04) / .08)
        sc = sc / max(1, len(cuts))
        e = [x for b, x in zip(m["beats"], m["beat_energy"]) if st <= b < st + L]
        sc += energy_weight * (float(np.mean(e)) if e else 0)
        if m.get("drop") is not None and st <= m["drop"] < st + L: sc += .1
        if sc > best[0]: best = (sc, float(st))
    st = best[1]; rel = B - st; ends = list(cuts); mn = 2 / 30
    half = np.sort(np.concatenate([rel, rel[:-1] + np.diff(rel) / 2]))     # beats and the "and" between them
    for k, c in enumerate(cuts):
        j = int(np.argmin(np.abs(rel - c))); q = float(rel[j])
        if abs(q - c) > .06:
            h = float(half[int(np.argmin(np.abs(half - c)))])
            if abs(h - c) < abs(q - c): q = h
        prev = ends[k - 1] if k else 0.0; nxt = cuts[k + 1] if k + 1 < len(cuts) else L
        if abs(q - c) <= .12 and q - prev >= mn and nxt - q >= mn: ends[k] = q
    new = frame_exact(np.diff([0.0] + ends + [L]))
    on = sum(1 for c in np.cumsum(new)[:-1] if float(np.min(np.abs(half - c))) < .035)
    return round(st, 4), new, round(on / max(1, len(cuts)), 2)


def _remap_times(obj, old_edges, new_edges):
    """Move every t / t0 / t1 in a plan along with its cuts (piecewise between the old and the new cut points)."""
    def f(t):
        return round(float(np.interp(t, old_edges, new_edges)), 4) if isinstance(t, (int, float)) and not isinstance(t, bool) else t
    if isinstance(obj, dict):
        return {k: (f(v) if k in ("t", "t0", "t1") else _remap_times(v, old_edges, new_edges)) for k, v in obj.items()}
    if isinstance(obj, list): return [_remap_times(v, old_edges, new_edges) for v in obj]
    return obj


def _cut_to_music_impl(clips, song, length=None, start=None, look=None, locks=None, keep_from=None):
    from cuttoedit.engine import remake as R, beatmap as BM
    names = clips if isinstance(clips, list) else [x for x in re.split(r"\s*\|\s*|\n", str(clips)) if x.strip()]
    srcs = [_resolve_video(n) for n in names]
    if not srcs: raise ValueError("tell me which clips to use (file names in Downloads)")
    song_p = _resolve_file(song, SONG_EXT, "song")
    m = BM.analyse(song_p)                                # 1) listen to the music first
    foot, tlocks, prev = _read_locks(locks, keep_from)
    srcs += [Path(v["clip"]) for v in foot.values() if Path(v["clip"]) not in srcs]
    scans = [R.scan_clip(p_) for p_ in srcs]              # 2) then read the clips
    total = sum(sc["dur"] for sc in scans)
    want = float(length) if length else float(np.clip(total * .6, 8, 30))
    if start is not None:
        db = np.array(m["downbeats"]); t0 = float(db[int(np.argmin(np.abs(db - float(start))))])
        bar = 4 * m["beat_s"]; t1 = min(m["duration"], t0 + max(2, round(want / bar)) * bar)
    else:
        t0, t1 = BM.window(m, want)
    cm = BM.plan_cuts(m, t0, t1)                          # 3) cut points from the music
    slots = R.plan_slots({"shots": cm["shots"]}, scans, None, False, locks=foot)
    notes = slots[0].get("notes", [])
    work = env.HOME / "remakes" / uuid.uuid4().hex[:8]; work.mkdir(parents=True)
    base = work / "music_cut.mp4"
    check, loop_notes = _build_checked(slots, scans, base, work, {"shots": [{"d": sl["d"], "in": "cut"} for sl in slots]}, {})
    notes = (notes or []) + loop_notes
    out = _start_project_impl(str(base), remove_pauses=False)
    pid = re.search(r"project_id: (\w+)", out).group(1); d, meta = _project(pid)
    meta["clips"] = [str(srcs[0])]; meta["cut_to_music"] = True; (d / "meta.json").write_text(json.dumps(meta))
    info = _song_save(d, song_p, m, t0, t1, lead=True, vol=1.0)
    starts = [0.0] + [round(float(x), 4) for x in np.cumsum([sl["d"] for sl in slots])[:-1]]
    trans, fx = list(cm["transitions"]), list(cm["fx"])
    if tlocks: _apply_transition_locks(trans, fx, starts, tlocks, prev)
    energy = float(np.mean(info["beat_energy"])) if info["beat_energy"] else .5
    plan = {"transitions": trans, "fx": fx, "camera": {"drift": .012, "sway": 1.5}, "bg_dim": 0, "bg_blur": 0, "grain": .004,
            "look": look or ("lens_pop" if energy >= .5 else "film_warm"), "song": {k: info[k] for k in ("start", "end", "bpm", "lead", "vol")},
            "cut_times": starts[1:], "captions": []}
    ch = _choices(d)
    ch.update({"style": ch.get("style") or "cut to music", "font": ch.get("font") or "template", "colors": ch.get("colors", []),
               "media": ch.get("media") or "own clips", "extras": ch.get("extras") or "none", "music": "own song"})
    (d / "choices.json").write_text(json.dumps(ch))
    (d / "remake.json").write_text(json.dumps({"mode": "music", "starts": starts, "cuts": starts[1:], "trans": trans, "fx": fx,
                                              "frames": R.count_frames(d / "cut.mp4"),
                                              "slots": [{k_: v for k_, v in sl.items() if k_ in ("clip", "in", "d", "speed", "hold")} for sl in slots]}))
    shots = [{"shot": s_["i"] + 1, "length_s": round(s_["d"], 3), "beats": max(1, round(s_["d"] / m["beat_s"])), "from": Path(s_["clip"]).name,
              "at_s": s_["in"], **({"on_the_drop": True} if info["drop"] is not None and abs(starts[s_["i"]] - info["drop"]) < .02 else {}),
              **({"role": s_["role"]} if s_.get("role") == "action" else {}), **({"speed": s_["speed"]} if s_.get("speed", 1) < 1 else {})}
             for s_ in slots]
    head = {"project_id": pid, "song": BM.summary(m, (t0, t1)), "length_s": round(t1 - t0, 2), "shots": len(slots),
            "cuts_on_beat": "all", "drop_at_s": info["drop"], "pulses": sum(1 for x in fx if x["type"] == "pulse"),
            "flashes": sum(1 for x in fx if x["type"] == "flash"), "footage_notes": notes or None,
            "self_check": {"score": check["score"], "parts": check["parts"], "fix_first": check.get("fix_first")},
            "shot_list": shots, "plan_base": plan}
    steps = ("NEXT:\n1. Tell the user in 2-3 plain lines: you listened to their song first (tempo, where the drop is, which part "
             "you used) and cut their clips ON its beats - long shots in the calm part, faster into the drop, a hit on the drop.\n"
             "2. Build the plan from plan_base - keep song, transitions, fx and cut_times exactly (they sit on the beat). Add text "
             "only if they want it (short lines that change on cut_times look best).\n3. Storyboard -> their OK -> render "
             "(music='auto' plays THEIR song at full volume, already trimmed and faded).\nNever re-time the cuts by hand, and "
             "never add the song again at render - it is already part of the project.")
    return json.dumps(head, indent=1) + "\n\n" + steps


@mcp.tool()
def cut_to_music(clips: str | list[str], song: str, length_s: float | None = None, start_s: float | None = None,
                 look: str | None = None, locks: list[dict] | None = None, keep_from: str | None = None):
    """BEAT MONTAGE: every cut on the beat of their song, for products, outfits, events and promos, or when the user asks for cuts
    on the beat. For a trip, a day out or a recap use find_shots and cut_journey instead: they start from a feeling. Listens to the song FIRST (tempo,
    every beat moved onto the real hit, bars, energy, the drop, the big hits), reads the clips (sharp moments, motion,
    faces, where the action is), then cuts the clips ON the beats: long shots in calm parts, every 1-2 beats at the
    peak, a build that speeds up into the drop, a hit + punch-in on the drop, zoom pulses on bar starts, whips into
    louder parts. song = file name in Downloads. length_s = how long the video should be (default: fits the footage,
    8-30 s, the best part of the song with the drop in it). start_s = use the song from about here instead. locks /
    keep_from as in remake_reel. May return a pending task_id: then call check_task."""
    return _bounded("listening to the song and cutting your clips to it", _cut_to_music_impl, clips, song, length_s, start_s,
                    look, locks, keep_from)


def _fit_music_impl(project_id, song, start=None, vol=.3):
    """A song under a TALKING video: the words decide the length, the song is placed so its drop lands right after
    the hook, and the plan's edit points (b-roll, cards, transitions, freezes) move onto its beats at render."""
    from cuttoedit.engine import beatmap as BM
    d, meta = _project(project_id); dur = float(meta["duration"])
    song_p = _resolve_file(song, SONG_EXT, "song"); m = BM.analyse(song_p)
    words = json.loads((d / "words.json").read_text()) if (d / "words.json").exists() else []
    lo_h, hi_h = 1.5, max(2.0, min(5.0, dur * .4))       # the hook: first sentence end in the opening seconds
    hook = next((w["t1"] for w in words if lo_h <= w["t1"] <= hi_h and str(w.get("w", w.get("word", ""))).rstrip().endswith((".", "?", "!", ","))), None)
    if hook is None:                                      # no punctuation there: the longest pause in that range
        gaps = [(words[i + 1]["t0"] - words[i]["t1"], words[i]["t1"]) for i in range(len(words) - 1) if lo_h <= words[i]["t1"] <= hi_h]
        hook = max(gaps)[1] if gaps else min(3.0, dur * .3)
    if start is not None: t0 = float(start)
    elif m.get("drop") is not None and m["drop"] - hook >= 0 and m["drop"] - hook + dur <= m["duration"]:
        t0 = m["drop"] - hook                            # the drop lands right as the hook ends
    else:
        t0 = BM.window(m, min(dur, m["duration"] - .1))[0]
    t1 = min(m["duration"], t0 + dur + .3)
    info = _song_save(d, song_p, m, t0, t1, lead=False, vol=float(vol))
    ch = _choices(d); ch["music"] = "own song"; ch["changed_at"] = time.time(); (d / "choices.json").write_text(json.dumps(ch))
    return {"project_id": project_id, "song": BM.summary(m, (t0, t1)), "drop_lands_at_s": info["drop"], "hook_ends_at_s": round(hook, 2),
            "NEXT": "Tell the user in one line where the song sits (the drop lands as the hook ends). Edit points snap to its beats "
                    "and beat pulses are added at render; the song plays under their voice and ducks when they talk. Show the "
                    "storyboard, then render with music='auto' (it uses THEIR song)."}


@mcp.tool()
def fit_music(project_id: str, song: str, start_s: float | None = None, volume: float = 0.3):
    """MUSIC FIRST for a TALKING video (start_project already done): the user gave their own song. Listens to it first
    (beats, bars, energy, the drop), places it so the drop lands as the hook ends, and makes the edit move with it:
    b-roll, cards, transitions and freezes snap onto its beats, plus small zoom pulses on bar starts at the loud parts.
    Call this as soon as they give the song - before the storyboard. volume = how loud under the voice (it also ducks
    when they speak)."""
    return json.dumps(_fit_music_impl(project_id, song, start_s, volume), indent=1)


MIX_MENU = {
    "transitions": [("cutout_pop", "Cut-out pop (Digicam Recap): cream flash, red with a black-and-white cut-out of the person, outline over the last shot"),
                    ("dissolve", "Dissolve: the two shots mix for a moment (dur = each side of the cut)"),
                    ("mask", "Mask reveal: the new shot wipes in from a side or opens from the centre (dir: from_left/from_right/from_top/from_bottom/iris)"),
                    ("blend", "Soft blend: a gentle mix with a small push and blur"), ("dip", "Dip to black and back"),
                    ("punch_in", "Punch-in: a hard zoom that settles in 3 frames"), ("grid", "Contact-sheet grid (Digicam Recap): 3x3 or 2x2 tiles appear corners first"),
                    ("spin_blend", "Spin blend (Director's Cut): curved, rotating blend between two shots"),
                    ("streak", "Light streak (Director's Cut): warm sideways smear"), ("dark_wipe", "Dark wipe (Director's Cut): reveal from black, left to right"),
                    ("light_sweep", "Light sweep (STRIDE): a band of light reveals the shot"), ("nest", "Photo-in-photo (Nested Photo Loop): the last shot sits inside this one, zoom out"),
                    ("portal", "Portal (Photo Portal): the last shot flies into a surface of this one"), ("freeze_flash", "Freeze flash: hold the frame with a white hit"),
                    ("rgb", "RGB split hit"), ("whip_left / whip_right / zoom_in / zoom_out / spin / film_wrap", "the classic transitions")],
    "text": [("digicam", "Digicam title: huge red bold title, small white chapter labels, small sign-off"),
             ("thin_caps", "Thin capitals (STRIDE): thin, widely spaced words on the centre line as they're spoken"),
             ("serif_header", "Serif heading (Director's Cut): two short lines above the picture"),
             ("oneday", "Scattered words (One Day): six small words that jump to new heights at every cut"),
             ("clock", "Clock + note (One Day): a mint time above a one-line note"),
             ("matched", "Matched (Clone a reel): the reel's own text look - colour, outline, weight, plate, capitals, animation")],
    "looks": [("ccd_2004", "CCD 2004: compact digital camera, sharp + grain + vintage curve"), ("director_amber", "Director amber"),
              ("director_blue", "Director night blue"), ("director_mono", "Director mono"), ("amber_skin", "STRIDE amber skin"),
              ("steel", "STRIDE steel grey"), ("diary_muted", "One Day muted")],
    "picture": [("cadence_fps: 18", "choppy 18 fps digicam feel"), ("frame: {aspect: 1.4343}", "cinematic band on black (Director's Cut)"),
                ("frame: {aspect: 1.3333, export: 'band'}", "a real 4:3 file (STRIDE, Nested)")],
    "music": [("music_like", "an original track in the tempo and feel of a song they love"), ("music_mood + music_bpm", "pick a mood and tempo"),
              ("snap_to_beat + their song", "cuts on the beat of their own song"), ("music_choice: none", "no music - add a trending sound in the app")]}


@mcp.tool()
def style_mixer(project_id: str | None = None):
    """The mix-in menu: borrow ONE piece from another style while keeping the user's template (e.g. Lime Spotlight with
    STRIDE's thin capitals, or One Day's clock text with the CCD 2004 look). Lists every transition, text style, colour
    look, picture option and music option, and - when project_id is given - a picture of each colour look on the user's
    OWN footage. Apply a choice with edit_plan (plan keys shown), then storyboard to compare before rendering."""
    from cuttoedit.engine.mixfx import look_mixer, LOOK_NAMES
    lines = ["STYLE MIXER - keep your style, borrow one thing at a time:"]
    for sec, items in MIX_MENU.items():
        lines.append(f"\n{sec.upper()}:"); lines += [f"- {k}: {v}" for k, v in items]
    lines.append("\nPRESETS (the six originals, exact): " + ", ".join(v["label"] for v in _presets().values()) + " - use_preset")
    lines.append("\nHOW: transitions -> plan.transitions [{t, type}] at a cut; grid -> plan.grids [{t0, t1, n}]; text -> plan.caption_style "
                 "or style on one caption; looks -> plan.look or plan.look_segments [{t0, t1, look}]; picture -> plan.cadence_fps / plan.frame. "
                 "Fonts: Helvetica Neue / Arial / Times New Roman are used when installed, free look-alikes otherwise.")
    out = ["\n".join(lines)]
    if project_id:
        d, meta = _project(project_id); cap = cv2.VideoCapture(str(d / "cut.mp4"))
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) * .4)); ok, fr = cap.read(); cap.release()
        if ok:
            fr = cv2.resize(fr, (270, 480)); f = fr.astype(np.float32) / 255; tiles = []
            for name, label in [("original", "Your footage")] + list(LOOK_NAMES.items()):
                g = fr if name == "original" else (np.clip(look_mixer(f, name), 0, 1) * 255).astype(np.uint8)
                g = cv2.copyMakeBorder(g, 0, 40, 4, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255))
                cv2.putText(g, label[:26], (8, 506), cv2.FONT_HERSHEY_SIMPLEX, .5, (20, 20, 20), 1, cv2.LINE_AA); tiles.append(g)
            grid = np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, 8, 4)])
            ok2, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok2: out.append(Image(data=buf.tobytes(), format="jpeg"))
    return out


@mcp.tool()
def save_style(name: str, spec: dict) -> str:
    """Save a style description (palette, fonts, caption treatment, card types, pacing, sound) to reuse later."""
    env.STYLES.mkdir(parents=True, exist_ok=True)
    (env.STYLES / f"{re.sub(r'[^a-z0-9_-]+', '-', name.lower())}.json").write_text(json.dumps(spec, indent=1))
    return f"saved style '{name}'"


@mcp.tool()
def list_templates() -> str:
    """The template library: each template's name, one-line look, what it's best for / not for, energy (1-5) and tags.
    Use it to recommend a template from the user's script and goal (explain your pick in one line), or to show
    the user the options. Then call get_template for the chosen one before planning."""
    rows = []
    for t in _templates().values():
        rows.append({"id": t["id"], "name": t["label"], "look": t["tagline"], "best_for": t["best_for"], "avoid_for": t.get("avoid_for", []),
                     "energy": t.get("energy"), "tags": t.get("tags", []), "source": "yours" if str(env.USER_TEMPLATES) in t["_dir"] else "built-in"})
    return json.dumps(rows, indent=1, ensure_ascii=False)


@mcp.tool()
def get_template(template_id: str) -> str:
    """Full card for one template: palette, fonts, caption/big-word styles, card types, pacing targets, signature moves
    (when and how to use each), what it never does, and a worked example plan. Put "template": "<id>" in your plan to
    inherit its look; anything you set explicitly in the plan overrides the template."""
    T = _templates().get(template_id)
    if not T: return f"unknown template '{template_id}'. Options: {', '.join(_templates())}"
    ex = Path(T["_dir"]) / "example_plan.json"
    card = {k: v for k, v in T.items() if not k.startswith("_")}
    if template_id == "gaming-memes":
        card["songs"] = json.loads((env.GAMING / "music/songs.json").read_text(encoding="utf-8"))
        card["sounds"] = sorted(p.stem for p in (env.GAMING / "sounds").rglob("meme-*.wav"))
        card["example_moments"] = json.loads((env.GAMING / "example_moments.json").read_text(encoding="utf-8"))
    if ex.exists(): card["example_plan"] = json.loads(ex.read_text(encoding="utf-8"))
    uf = sorted(p.stem for p in env.FONTS.glob("*") if p.suffix.lower() in (".ttf", ".otf", ".woff", ".woff2")) if env.FONTS.exists() else []
    card["your_fonts"] = uf
    return json.dumps(card, indent=1, ensure_ascii=False)


@mcp.tool()
def gaming_memes(action: str, game: str = "", face: str = "", offset: float = 0,
                 start: float = 0, end: float | None = None, audio: str = "face",
                 game_crop: str = "", face_crop: str = "", project_id: str = "",
                 moments: list[dict] | None = None, song: list[dict] | None = None,
                 failures: list[float] | None = None, win: float | None = None,
                 intensity: str = "bold", music: bool = True) -> str:
    """stack: join game and face files, offset positive if face started first, optional start/end seconds,
    crops w:h:x:y, audio face or game. Use start_project on the result with remove_pauses=false.
    auto: direct a stacked project automatically. Optional text moments, failure seconds, win and intensity.
    plan: give project_id, moments and song pieces from get_template('gaming-memes'). Returns a plan
    for storyboard. Times are seconds in the cut. Use one track and stop each piece on a fail."""
    def build(moments=moments, song=song):
        direction = None
        if action == "auto":
            from cuttoedit.engine.gaming_director import direct
            d, _ = _project(project_id)
            if song is not None:
                raise ValueError("Use plan for manually timed music")
            moments, song, direction = direct(d / "cut.mp4", moments, failures, win, intensity, music)
        command = "plan" if direction else action
        args = [sys.executable, str(env.GAMING / "gaming_memes.py"), command]
        if action == "stack":
            if not game or not face or start < 0 or (end is not None and end <= start):
                raise ValueError("Provide both recordings and a valid time range")
            args += [str(_resolve_video(game).resolve()), str(_resolve_video(face).resolve()),
                     "--offset", str(offset), "--from", str(start), "--audio", audio]
            if end is not None:
                args += ["--to", str(end)]
            for flag, crop in (("--game-crop", game_crop), ("--face-crop", face_crop)):
                if crop:
                    if not re.fullmatch(r"\d+:\d+:\d+:\d+", crop):
                        raise ValueError("Use crop width:height:x:y in pixels")
                    args += [flag, crop]
            out = env.HOME / "gaming" / uuid.uuid4().hex / "stacked.mp4"
            out.parent.mkdir(parents=True)
        elif command == "plan":
            d, _ = _project(project_id)
            out = d / "gaming" / uuid.uuid4().hex / "plan.json"
            tracks = {s["file"] for s in song or []}
            if len(tracks) > 1:
                raise ValueError("Choose one song for all attempts")
            catalog = {s["file"] for s in json.loads((env.GAMING / "music/songs.json").read_text(encoding="utf-8"))}
            pieces = []
            for piece in song or []:
                track = piece["file"]
                if track not in catalog:
                    track = str(_resolve_file(track, SONG_EXT, "song").resolve())
                pieces.append({**piece, "file": track})
            for m in moments or []:
                for key in ("x", "y", "w", "scale", "vol"):
                    if key in m:
                        float(m[key])
                if not re.fullmatch(r"blue|green|red|black|#[0-9a-fA-F]{6}", m.get("color", "red")):
                    raise ValueError("Use a palette colour or #RRGGBB")
                if m.get("type") == "card" and not re.fullmatch(r"[\w-]+", m["name"]):
                    raise ValueError("Use a bundled card name")
            out.parent.mkdir(parents=True)
            spec = out.with_name("moments.json")
            spec.write_text(json.dumps(dict(moments=moments or [], song=pieces)), encoding="utf-8")
            args += [str(spec), "--length", str(env.duration(d / "cut.mp4"))]
        else:
            raise ValueError("Choose stack, auto or plan")
        result = subprocess.run(args + ["-o", str(out)], env={**env.env_for_children(), "PYTHONUTF8": "1"},
                                capture_output=True, encoding="utf-8", errors="replace", timeout=900)
        if result.returncode:
            raise ValueError(result.stderr[-1500:])
        if direction:
            plan = json.loads(out.read_text(encoding="utf-8"))
            plan["gaming_direction"] = direction
            if not music:
                plan["music_choice"] = "none"
            out.write_text(json.dumps(plan, indent=1), encoding="utf-8")
        return str(out) if action == "stack" else out.read_text(encoding="utf-8")

    return _bounded("Gaming Memes " + action, build)



@mcp.tool()
def gaming_memes_preview(game: str, camera: str, references: list[str] | None = None,
                         offset: float | None = None) -> str:
    """Quick automatic draft from raw gameplay plus camera, or when the user supplies reference reels. For the best result use find_reactions.
    Sync, choose attempts, clean dialogue and make a local Gaming Memes preview.
    Offset is seconds camera began before gameplay. Poll check_task until ready.
    Return preview for review. Never post or publish."""
    def make():
        from cuttoedit.engine.gaming_auto import run
        def video(name):
            if not name.strip():
                raise ValueError("Provide a video filename")
            path = _resolve_video(name).resolve()
            if path.suffix.lower() not in VIDEO_EXT or not path.is_file():
                raise ValueError("Use a local video")
            return path
        return json.dumps(run(video(game), video(camera), [video(v) for v in references or []], offset))
    return _bounded("Gaming Memes preview", make)


@mcp.tool()
def direct_gaming_edit(project_id: str, captions: list[dict] | None = None,
                       failures: list[float] | None = None, win: float | None = None,
                       intensity: str = "bold", music: bool = True) -> str:
    """Default Gaming Memes planner after stacking and trimming. Detect likely respawns and payoff,
    vary sounds, music stops, replay speed and face-aware panel zooms. Optional type=text captions
    in cut seconds. Review gaming_direction.decisions before storyboard. Override with verified failures
    ([] disables detection), win time, subtle intensity or music=false. Returns a plan, never exports."""
    return gaming_memes("auto", project_id=project_id, moments=captions, failures=failures,
                        win=win, intensity=intensity, music=music)


@mcp.tool()
def save_template(template: dict, ref_id: str | None = None) -> str:
    """Save a NEW template you built from a reference video (after analyze_reference): same fields as get_template returns
    (id, label, tagline, best_for, avoid_for, tags, energy, pace, look, palette, fonts, captions, big, cards, sound,
    signature_moves, never, defaults). Its defaults must only use caption styles, big styles, cards, looks and fonts that
    exist (see get_playbook). Saved templates appear in list_templates for every future edit."""
    tid = re.sub(r"[^a-z0-9-]+", "-", str(template.get("id") or template.get("label", "my-template")).lower()).strip("-")
    d = env.USER_TEMPLATES / tid; d.mkdir(parents=True, exist_ok=True)
    if ref_id:
        try:
            _, rm = _ref(ref_id)
            if rm.get("link") or rm.get("creator"): template.setdefault("cloned_from", {"link": rm.get("link"), "creator": rm.get("creator")})
            st = [x["path"] for x in rm.get("stills", []) if Path(x["path"]).exists()]
            if len(st) >= 2:
                a, b = cv2.imread(st[1]), cv2.imread(st[-2])
                pv = np.hstack([cv2.resize(a, (270, 480)), cv2.resize(b, (270, 480))]); cv2.imwrite(str(d / "preview.jpg"), pv)
        except Exception:
            pass
    if not (d / "preview.jpg").exists():               # described style: a colour card now, real frames after the 1st storyboard
        try:
            cv2.imwrite(str(d / "preview.jpg"), _style_card(template)); template["preview_kind"] = "card"
        except Exception:
            pass
    template.setdefault("source", "yours")
    template["id"] = tid; (d / "template.json").write_text(json.dumps(template, indent=1, ensure_ascii=False), encoding="utf-8")
    return f"saved template '{tid}'" + (" with a preview picture" if (d / "preview.jpg").exists() else "")


def _hex_bgr(h):
    h = str(h).strip().lstrip("#")
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)) if re.fullmatch(r"[0-9a-fA-F]{6}", h) else None


def _style_card(t):
    """Preview card for a style made from a description: its name, its colours and a sample caption."""
    cols = [c for c in (_hex_bgr(v) for v in (t.get("palette") or {}).values()) if c][:6] or [(60, 60, 60), (255, 255, 255)]
    dark = min(cols, key=sum); light = max(cols, key=sum)
    acc = max(cols, key=lambda c: max(c) - min(c))                  # most colourful = accent
    im = np.full((480, 540, 3), dark if sum(dark) < 200 else (24, 24, 24), np.uint8)
    cv2.putText(im, str(t.get("label", "My style"))[:22], (30, 95), cv2.FONT_HERSHEY_DUPLEX, 1.25, light if sum(light) > 300 else (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(im, "YOUR", (30, 230), cv2.FONT_HERSHEY_DUPLEX, 2.4, (255, 255, 255), 5, cv2.LINE_AA)
    cv2.putText(im, "STYLE", (30, 310), cv2.FONT_HERSHEY_DUPLEX, 2.4, acc, 5, cv2.LINE_AA)
    sw = [c for c in cols if c != dark or sum(dark) >= 200] or cols         # the background colour needs no swatch
    w = 480 // len(sw)
    for k, c in enumerate(sw): cv2.rectangle(im, (30 + k * w, 380), (30 + (k + 1) * w - 8, 440), c, -1)
    return im


COMMUNITY_DIR = env.HOME / "community"


@mcp.tool()
def community_styles(search: str = ""):
    """The COMMUNITY STYLE menu: styles made and shared by other Cut To Edit editors (reviewed before they're listed).
    Shows a numbered picture + list (name, look, best for, made by). Use it when the user says 'community styles',
    'what do other editors use', or is a beginner unsure what to ask for. Then use_community_style(<id>) on their pick.
    search filters by words in the name / look / tags."""
    from cuttoedit import community as cm
    try:
        idx = cm.index(COMMUNITY_DIR)
    except Exception as e:
        return f"Couldn't reach the community style library right now ({str(e)[:80]}). Check the internet and try again, or pick a built-in style (show_styles)."
    st = [x for x in idx.get("styles", []) if isinstance(x, dict) and cm.ID_RE.match(str(x.get("id", "")))]
    q = search.lower().strip()
    if q: st = [x for x in st if q in json.dumps(x, ensure_ascii=False).lower()]
    if not st:
        return ("No community styles yet" + (f" matching '{search}'" if q else "") + ". Tell the user: built-in styles are "
                "below (show_styles), and once they make a style they love they can share it with everyone - just say "
                "'share my style'.")
    st = st[:24]; tiles, rows = [], []
    for i, x in enumerate(st, 1):
        b = cm.preview(x["id"], COMMUNITY_DIR)
        im = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR) if b else None
        if im is None: im = np.full((480, 540, 3), 40, np.uint8)
        if im.shape[1] / im.shape[0] > 1.5: p = round((im.shape[1] / 540 * 480 - im.shape[0]) / 2); im = cv2.copyMakeBorder(im, p, p, 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 20))     # horizontal styles keep their shape
        im = cv2.resize(im, (540, 480)); bar = np.full((70, 540, 3), 20, np.uint8)
        cv2.putText(bar, f"{i}. {str(x.get('label', x['id']))[:26]}", (12, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(np.vstack([bar, im]))
        rows.append(f"{i}. {x.get('label')} by {x.get('author', 'a Cut To Edit editor')} - {x.get('tagline', '')} "
                    f"Best for: {', '.join((x.get('best_for') or [])[:3])}. (id: {x['id']})")
    cols = min(4, len(tiles))
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[r:r + cols]) for r in range(0, len(tiles), cols)])
    grid = cv2.resize(grid, (grid.shape[1] * 3 // 4 // 2 * 2, grid.shape[0] * 3 // 4 // 2 * 2))
    ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return ["COMMUNITY STYLES - made by other editors. Show the picture and the list, then ask which one they'd like "
            "(a number). Recommend one in one line if you know their script.\n" + "\n".join(rows),
            Image(data=buf.tobytes(), format="jpeg")]


@mcp.tool()
def use_community_style(style_id: str) -> str:
    """Download a community style (id from community_styles), check it, and add it to the user's styles as
    'community-<id>'. Then save_choices(style='community-<id>') and get_template('community-<id>') before planning."""
    from cuttoedit import community as cm
    sid = str(style_id).strip().removeprefix("community-")
    t, pv = cm.fetch(sid)
    tid = f"community-{sid}"; d = env.USER_TEMPLATES / tid; d.mkdir(parents=True, exist_ok=True)
    t["id"] = tid; t["source"] = "community"
    (d / "template.json").write_text(json.dumps(t, indent=1, ensure_ascii=False), encoding="utf-8")
    if pv: (d / "preview.jpg").write_bytes(pv)
    return (f"Added '{t['label']}' by {t.get('author', 'a Cut To Edit editor')} as style id '{tid}'. Now: "
            f"save_choices(style='{tid}') and get_template('{tid}'), then carry on with the normal steps.")


@mcp.tool()
def share_style(template_id: str, author: str, description: str = "") -> str:
    """Share one of the user's OWN saved styles (from save_template / a cloned reel) with every Cut To Edit user.
    ASK first: the name to credit (author) and one line on what it's good for (description). Makes a small file in
    their Downloads (the style recipe + preview picture only: no video, voice, script, file paths or font files) and
    returns a link to the sharing form. Tell them: open the link, sign in to GitHub (free), drag the file into the
    'Style file' box, Submit. Prasheek reviews it, then it appears in everyone's Community styles."""
    from cuttoedit import community as cm
    T = _templates().get(template_id)
    if not T: return f"unknown style '{template_id}'. Their own styles: " + ", ".join(k for k, v in _templates().items() if str(env.USER_TEMPLATES) in v["_dir"])
    if str(env.USER_TEMPLATES) not in T["_dir"]: return "That's a built-in style - everyone already has it. Share a style the user made (save_template) instead."
    if T.get("source") == "community": return "That style came from the community library already - it's shared."
    pvf = Path(T["_dir"]) / "preview.jpg"
    zp, sid, warn = cm.package(T, pvf.read_bytes() if pvf.exists() else None, author, description,
                               Path.home() / "Downloads" if (Path.home() / "Downloads").is_dir() else env.HOME / "share")
    author = re.sub(r"[<>\n\r]", "", str(author or "")).strip()[:40] or "anonymous"
    link = cm.share_link(T["label"], author, description)
    return json.dumps({"file": str(zp), "share_link": link, "style_id": sid, "warnings": warn,
                       "tell_the_user": "Your style is packed in Downloads as " + zp.name + ". To share it: 1) open the link, "
                       "2) sign in to GitHub (free account), 3) drag that file into the 'Style file' box, 4) tick the box "
                       "and press Submit. Once it's approved it shows up in everyone's Community styles with your name."},
                      indent=1, ensure_ascii=False)


@mcp.tool()
def add_font(font_path: str, name: str | None = None) -> str:
    """Add the user's own font file (.ttf/.otf/.woff/.woff2) so templates and plans can use it by name
    (e.g. theme.capsFont = "MyBrandFont"). font_path can be a full path or just the file name (searched in Downloads,
    Desktop, Documents). Only for fonts the user owns or has a licence for (Google Fonts downloads are fine)."""
    src = _resolve_file(font_path, FONT_EXT, "font")
    if src.suffix.lower() not in FONT_EXT: raise ValueError("fonts must be .ttf, .otf, .woff or .woff2 files")
    env.FONTS.mkdir(parents=True, exist_ok=True); fam = re.sub(r"[^A-Za-z0-9 _-]+", "", name or src.stem)
    shutil.copy(src, env.FONTS / f"{fam}{src.suffix.lower()}")
    return f"font added as '{fam}' - use it in a plan as theme.capsFont / accentFont / bigFont / headFont = \"{fam}\""


@mcp.tool()
def list_styles() -> str:
    """Built-in looks plus styles the user saved."""
    saved = {p.stem: json.loads(p.read_text()) for p in env.STYLES.glob("*.json")} if env.STYLES.exists() else {}
    builtin = {"stellar": "deep-space navy + cyan/gold accents, word-lit captions with italic serif accent words, chrome-gradient words behind the head, story cards",
               "charcoal": "use card bg 'charcoal' + themes cyan/mint: dark fluted glass, silver condensed headlines",
               "paper": "use card bg 'paper': warm documentary paper look"}
    return json.dumps({"builtin": builtin, "saved": saved}, indent=1)


def _prepare_footage(video_path, remove_pauses=True, pause_threshold_db=None):
    """Start editing a raw clip: removes dead-air pauses, transcribes with word-level timings, and finds where the
    speaker's head sits. Returns project_id and the numbered transcript. In plans, refer to words as "@w<index>"
    (start), "@w<index>.end", or "@w<index>+0.2"."""
    names = video_path if isinstance(video_path, list) else [x for x in re.split(r"\s*\|\s*|\n", str(video_path)) if x.strip()]
    srcs = [_resolve_video(n) for n in names] or [_resolve_video("latest")]
    st = env.status()
    if not (st["speech_model"] and st["segmentation_model"]): raise RuntimeError("run setup_cuttoedit first")
    pid = uuid.uuid4().hex[:8]; d = env.PROJECTS / pid; d.mkdir(parents=True)
    if len(srcs) == 1: src = srcs[0]
    else:                                   # several takes: normalise each to 1080x1920/30fps and join them in order
        parts = []
        for i, sp in enumerate(srcs):
            o = d / f"part{i}.mp4"; parts.append(o)
            subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(sp), "-vf",
                            "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1",
                            "-af", "aresample=48000", "-ac", "2", "-c:v", "libx264", "-crf", "15", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", str(o)], check=True)
        (d / "parts.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
        src = d / "joined.mp4"
        subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(d / "parts.txt"), "-c", "copy", str(src)], check=True)
        for p_ in parts: p_.unlink()
    if remove_pauses: _run("cut", src, d, "auto" if pause_threshold_db is None else pause_threshold_db, 0.3)
    else: subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(src), "-vf", "fps=30", "-c:v", "libx264", "-crf", "14", "-c:a", "aac", str(d / "cut.mp4")], check=True)
    _run("words", d / "cut.mp4", d / "words.json")
    words = json.loads((d / "words.json").read_text())
    cap = cv2.VideoCapture(str(d / "cut.mp4")); W, H = int(cap.get(3)), int(cap.get(4))
    dur = env.duration(d / "cut.mp4")
    removed = json.loads((d / "cutmap.json").read_text())["removed_s"] if (d / "cutmap.json").exists() else 0
    meta = {"source": str(src), "clips": [str(x) for x in srcs], "duration": round(dur, 2), "width": W, "height": H, "removed_pause_s": removed, "words": len(words)}
    (d / "meta.json").write_text(json.dumps(meta))
    return pid,meta,words


def _start_project_impl(video_path, remove_pauses: bool = True, pause_threshold_db: int | None = None) -> str:
    pid,meta,words = _prepare_footage(video_path,remove_pauses,pause_threshold_db)
    lines = " ".join(f"[{i}]{w['w']}@{w['t0']:.2f}" for i, w in enumerate(words))
    return (f"project_id: {pid}\n{json.dumps(meta)}\nOutput canvas is 1080x1920; the speaker's head top is usually near y≈560 "
            f"(check with look_at).\nTRANSCRIPT (index, word, start s):\n{lines}\n\nNEXT: tell the user the clips are ready (length, pauses cut, any "
            f"misheard/missing line vs their script). If they haven't picked a STYLE yet, show_styles now (or recommend one if they "
            f"said 'help me choose'); record it with save_choices(project_id, style=...). Then ask about the storyboard.")


VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
FONT_EXT = {".ttf", ".otf", ".woff", ".woff2"}
SEARCH_DIRS = ["Downloads", "Desktop", "Movies", "Videos", "Documents", "Pictures", "OneDrive/Desktop", "OneDrive/Documents"]


def _scan_files(exts, limit=400):
    home = Path.home(); found = []
    for sub in SEARCH_DIRS:
        base = home / sub
        if not base.is_dir(): continue
        for root, dirs, files in os.walk(base):
            if len(Path(root).relative_to(base).parts) >= 3: dirs[:] = []
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                p = Path(root) / f
                if p.suffix.lower() in exts and "_edited" not in p.stem:
                    try: st = p.stat()
                    except OSError: continue
                    found.append((st.st_mtime, st.st_size, p))
            if len(found) > limit: break
    return sorted(found, reverse=True)


SANDBOX = None   # set in ChatGPT/HTTP mode: the only folders tools may read or write


def enable_http_sandbox():
    """Limit file access to the usual media folders + Cut To Edit's data folder (used when served over the internet)."""
    global SANDBOX
    home = Path.home()
    roots = [home / d for d in SEARCH_DIRS] + [home / "CutToEdit", env.HOME]
    extra = os.environ.get("CUTTOEDIT_ALLOW_DIRS", "")
    roots += [Path(x).expanduser() for x in extra.split(os.pathsep) if x.strip()]
    SANDBOX = [r.resolve() for r in roots]


def _guard(p):
    """In ChatGPT mode, refuse paths outside the allowed folders (symlinks and .. resolved first)."""
    p = Path(p)
    if SANDBOX is None: return p
    rp = p.expanduser().resolve()
    if any(rp == r or r in rp.parents for r in SANDBOX): return p
    raise ValueError(f"'{p}' is outside the folders Cut To Edit may use from ChatGPT (Downloads, Desktop, Movies, Videos, "
                     "Documents, Pictures). Ask the user to move the file into Downloads and tell you its name.")


def _resolve_file(name, exts, what="file"):
    """Full path, ~ path, or just a file name searched in Downloads/Desktop/Documents/Pictures/Videos."""
    raw = str(name).strip().strip('"').strip("'"); p = Path(raw).expanduser()
    if p.exists(): return _guard(p)
    fs = _scan_files(exts); key = p.name.lower()
    exact = [f for f in fs if f[2].name.lower() == key]
    if exact: return _guard(exact[0][2])
    part = [f for f in fs if key and key.rsplit(".", 1)[0] in f[2].name.lower()]
    if len(part) == 1: return _guard(part[0][2])
    if part: raise ValueError(f"several {what}s match: " + "; ".join(str(f[2]) for f in part[:8]) + " - ask the user which one")
    raise ValueError(f"couldn't find the {what} '{raw}'. Ask the user to put it in Downloads and tell you its name.")


def _scan_videos(limit=400):
    home = Path.home(); found = []
    for sub in SEARCH_DIRS:
        base = home / sub
        if not base.is_dir(): continue
        for root, dirs, files in os.walk(base):
            depth = Path(root).relative_to(base).parts
            if len(depth) >= 3: dirs[:] = []
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                p = Path(root) / f
                if p.suffix.lower() in VIDEO_EXT and "_edited" not in p.stem:
                    try: st = p.stat()
                    except OSError: continue
                    found.append((st.st_mtime, st.st_size, p))
            if len(found) > limit: break
    return sorted(found, reverse=True)


def _resolve_video(name: str) -> Path:
    """Accept a full path, a path with ~, a bare file name, or 'latest'."""
    raw = name.strip().strip('"').strip("'")
    p = Path(raw).expanduser()
    if p.exists(): return _guard(p)
    vids = _scan_videos()
    if raw.lower() in ("", "latest", "newest", "last", "my latest video", "most recent"):
        if vids: return _guard(vids[0][2])
        raise ValueError("no videos found in Downloads, Desktop, Movies, Videos or Documents")
    key = p.name.lower()
    exact = [v for v in vids if v[2].name.lower() == key]
    if exact: return _guard(exact[0][2])
    partial = [v for v in vids if key and key.rsplit(".", 1)[0] in v[2].name.lower()]
    if len(partial) == 1: return _guard(partial[0][2])
    if partial: raise ValueError("several videos match: " + "; ".join(str(v[2]) for v in partial[:8]) + " - ask the user which one")
    raise ValueError(f"couldn't find '{raw}'. Call find_videos to show the user their recent videos and let them pick.")


@mcp.tool()
def find_videos(name_contains: str = "", limit: int = 12) -> str:
    """List the user's most recent video files (Downloads, Desktop, Movies, Videos, Documents), newest first.
    Use this when the user doesn't give a full path ("edit my latest video", "the clip I just recorded", a file name)
    - show them the list (name, folder, when, size) and confirm which one before editing."""
    import datetime
    vids = [v for v in _scan_videos() if name_contains.lower() in v[2].name.lower()][:max(1, min(limit, 40))]
    if not vids: return "No videos found in Downloads, Desktop, Movies, Videos or Documents. Ask the user to move the clip into Downloads (e.g. AirDrop / WhatsApp / Google Drive from their phone) and try again."
    rows = [f"{i+1}. {v[2].name} | {v[2].parent} | {datetime.datetime.fromtimestamp(v[0]):%d %b %H:%M} | {v[1]/1e6:.0f} MB | path: {v[2]}" for i, v in enumerate(vids)]
    return "Most recent videos (newest first):\n" + "\n".join(rows)


@mcp.tool()
def look_at(project_id: str, times: list[float]) -> Image:
    """See raw frames of the (pause-cut) clip at given seconds - check framing, where the face is, what's in shot."""
    d, meta = _project(project_id); out = d / "look"; out.mkdir(exist_ok=True); paths = []
    cap = cv2.VideoCapture(str(d / "cut.mp4"))
    for i, t in enumerate(times[:12]):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if ok: p = out / f"f{i}.png"; cv2.imwrite(str(p), fr); paths.append(p)
    return _grid(paths)


def _preview_impl(project_id: str, plan: dict | None, times: list[float]) -> list:
    d, meta = _project(project_id)
    if (d / "wide.json").exists(): raise ValueError("This is a horizontal project. Use review_wide, then render_wide.")
    words = json.loads((d / "words.json").read_text())
    if meta.get("composition"):
        if plan:raise ValueError("Use auto_reframe or select_best_shots for a composition")
        return [director.preview(sys.modules[__name__],d,meta,json.loads((d/"plans/current.json").read_text()),times)]
    plan, _ = _plan_arg(d, plan, "preview")
    p, warn = _prepare_plan(plan, words, d); pp = d / "plan_preview.json"; pp.write_text(json.dumps(p))
    out = d / "stills"; shutil.rmtree(out, ignore_errors=True)
    _run("compose", d / "cut.mp4", pp, out, env_extra={"CUTTOEDIT_STILLS": ",".join(str(t) for t in times[:8])})
    return [json.dumps({"warnings": warn}), _grid(sorted(out.glob("still_*.png")), w=270)]


@mcp.tool()
def analyze_reference(video_path: str):
    """Study a reference video FILE the user wants to imitate (full path or file name): every cut and its transition
    type, camera moves, faces/framing, split screen, on-screen text (position, size, colours, how often it changes),
    words per second and per caption, music tempo and beat-sync, SFX, colour grade. Returns the numbers plus sheets to
    look at (contact sheet, transitions, caption close-ups, key frames) and a ref_id for save_template /
    compare_with_reel. For an Instagram/TikTok/Shorts LINK use clone_reel instead. May return a pending task_id: then
    call check_task."""
    return _bounded("studying the reference video", _analyze_reference_impl, video_path)


@mcp.tool()
def clone_reel(link: str, use_browser_login: bool = False, browser: str | None = None):
    """The user pasted a reel / video link - Instagram, YouTube (any link: watch, shorts, youtu.be, mobile), TikTok,
    Facebook, X, Vimeo or most other sites - and wants their video edited like it. Downloads it to THEIR computer, studies
    it in depth (same as analyze_reference), keeps the reel's MUSIC for the remake (same song, same timing), deletes the
    video, and returns the measurements, sheets to look at and a ref_id. Use it the moment a link appears - no need to ask
    first. Leave use_browser_login false: if Instagram needs a login, this tells you to ASK the user, and only after a
    clear yes call again with use_browser_login=true.
    May return a pending task_id: then call check_task."""
    return _bounded("fetching and studying the reel", _clone_reel_impl, link, use_browser_login, browser)


def _ref(ref_id):
    if not re.fullmatch(r"[a-f0-9]{8}", str(ref_id)): raise ValueError("unknown ref_id")
    d = env.HOME / "refs" / ref_id
    if not (d / "meta.json").exists(): raise ValueError("unknown ref_id - study the reel again (clone_reel / analyze_reference)")
    return d, json.loads((d / "meta.json").read_text())


@mcp.tool()
def inspect_reference_events(ref_id: str, offset: int = 0, limit: int = 50) -> str:
    """Read native-frame flash and grid observations. No edit or render. End frames are exclusive."""
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Use a nonnegative offset and limit between 1 and 100")
    folder, _ = _ref(ref_id)
    timeline = json.loads((folder / "analysis.json").read_text()).get("timeline") or {}
    if "regional_clock" not in timeline:
        return json.dumps(dict(status="unavailable", reason="Study the reference again for native-frame evidence."))
    rows = sorted(timeline["events_v2"] + timeline["compounds_v2"], key=lambda e: e["frame"])
    end = offset + limit
    return json.dumps(dict(status="analyzed", summary=regional.summary(timeline),
                           events=rows[offset:end], total=len(rows), next_offset=end if end < len(rows) else None))


def _compare_impl(project_id: str, plan: dict | None, ref_id: str) -> list:
    d, meta = _project(project_id); rd, rm = _ref(ref_id); plan, _ = _plan_arg(d, plan, "compare with reel")
    stills = [s for s in rm.get("stills", []) if Path(s["path"]).exists()]
    if not stills: raise ValueError("no reference stills saved for that ref_id")
    pick = [stills[k] for k in sorted(set(int(round(x)) for x in np.linspace(0, len(stills) - 1, 4)))]
    total = float(meta.get("duration") or 30); rdur = float(rm.get("duration") or 30)
    times = [round(min(total - 0.2, max(0.2, s["t"] / rdur * total)), 2) for s in pick]
    words = json.loads((d / "words.json").read_text())
    p, warn = _prepare_plan(plan, words, d); pp = d / "plan_compare.json"; pp.write_text(json.dumps(p))
    out = d / "compare"; shutil.rmtree(out, ignore_errors=True)
    _run("compose", d / "cut.mp4", pp, out, env_extra={"CUTTOEDIT_STILLS": ",".join(str(t) for t in times)})
    mine = sorted(out.glob("still_*.png"))
    W, H = 300, 533; bar = 34

    def tile(path, text):
        im = cv2.imread(str(path)); im = cv2.resize(im, (W, H)) if im is not None else np.zeros((H, W, 3), np.uint8)
        top = np.full((bar, W, 3), 20, np.uint8)
        cv2.putText(top, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (255, 255, 255), 1, cv2.LINE_AA)
        return np.vstack([top, im])
    row1 = np.hstack([tile(s["path"], f"REEL {s['t']:.1f}s") for s in pick])
    row2 = np.hstack([tile(mine[k] if k < len(mine) else "", f"YOURS {times[k]:.1f}s") for k in range(len(pick))])
    gap = np.full((10, row1.shape[1], 3), 255, np.uint8)
    ok, buf = cv2.imencode(".jpg", np.vstack([row1, gap, row2]), [cv2.IMWRITE_JPEG_QUALITY, 86])
    score = None
    if (d / "remake.json").exists():                       # self-check: measure the finished video against the reel
        try:
            from cuttoedit.engine import remake as R
            rj = json.loads((d / "remake.json").read_text()); tl = json.loads((rd / "analysis.json").read_text())["timeline"]
            outp = Path(rj.get("output", ""))
            planned = rj.get("cuts") if rj.get("mode", "montage") == "montage" else None     # older remakes: detect
            from cuttoedit.engine import judge as J
            vid = outp if outp.is_file() else d / "cut.mp4"
            if planned:
                got = R.measure_light(vid, planned, win=4 if outp.is_file() else 3); vis = got["cuts"]
            else:
                got = R.measure(vid); vis = None
                planned = [f["t"] for f in (p.get("camera", {}).get("framings") or [])[1:]] if rj.get("mode") == "talking" else got["cuts"]
            if rj.get("ref_id") == ref_id and (rj.get("check") or {}).get("grid_layers"):
                tl = layers.montage_timeline(tl)
            score = J.judge(tl, p, planned, vis, got, rj.get("mode", "montage"))
            if "regional_clock" in tl:
                score["regional"] = regional.summary(tl)
                if p.get("layer_stack"):
                    score["regional"]["scope"] = "Source observations only. Layer fidelity is not scored."
            score["measured_on"] = "final video" if outp.is_file() else "prepared clips (render for the final score)"
            rj["final_check"] = {k_: score[k_] for k_ in ("score", "parts", "transition_report")}; (d / "remake.json").write_text(json.dumps(rj))
        except Exception as e:
            score = {"error": str(e)[:120]}
    checks = out / "effect_checks.json"
    preview = json.loads(checks.read_text()) if checks.is_file() else None
    return [json.dumps({"preview_effects": preview, "warnings": warn, "closeness": score, "visual_quality": None, "verification_coverage": None, "note": "Top: the reel. Bottom: the user's clip with your plan at the same "
                        "points. Compare caption look/size/position, framing, graphics density, colour. Show it and ask "
                        "'Does this look like the reel? Anything to change?'"}), Image(data=buf.tobytes(), format="jpeg")]


@mcp.tool()
def compare_with_reel(project_id: str, ref_id: str, plan: dict | None = None):
    """Side-by-side check after cloning a reel: 4 moments of the reel (top) next to the user's clip rendered with your
    plan at the same points (bottom). Show it and ask if it looks right before the storyboard/render.
    May return a pending task_id: then call check_task."""
    return _bounded("rendering the side-by-side", _compare_impl, project_id, plan, ref_id)  # plan: omit to use the saved one


@mcp.tool()
def start_project(video_path: str | list[str], remove_pauses: bool = True, pause_threshold_db: int | None = None):
    """Start editing a raw clip: removes dead-air pauses, transcribes with word-level timings, and finds where the
    speaker's head sits. video_path can be a full path, just a file name, or "latest" (newest video in
    Downloads/Desktop/Movies/Videos). Several takes/clips? Pass a list of names IN SCRIPT ORDER (or one string with
    names separated by |): they are joined into one clip first. Compare the transcript with the user's script and
    tell them if a line seems missing or repeated. Returns project_id and the numbered transcript. In plans, refer to words as
    "@w<index>" (start), "@w<index>.end", or "@w<index>+0.2". May return a pending task_id: then call check_task."""
    return _bounded("transcribing", _start_project_impl, video_path, remove_pauses, pause_threshold_db)


@mcp.tool()
def preview(project_id: str, times: list[float], plan: dict | None = None):
    """Finished-looking stills of the plan at chosen seconds. Leave plan out to use the saved plan (after edit_plan /
    quick_change); pass a full plan only to replace it. May return a pending task_id: then call check_task."""
    return _bounded("rendering preview stills", _preview_impl, project_id, plan, times)


# The starter prompt. Claude Desktop checks that what the server sends is EXACTLY what the extension declared in
# bundle/manifest.json ("prompts") and blocks it as a possible prompt injection otherwise - so keep these two strings
# identical to the manifest (bundle/build.sh refuses to build if they differ). Plain words from the user only:
# no tool names or instructions to the AI here - the server INSTRUCTIONS already say to start with begin_edit.
PROMPT_NAME = "edit_my_video"
PROMPT_DESCRIPTION = "Edit my video with Cut To Edit \u2013 start the guided questionnaire (style, clips, storyboard, fonts, colours, footage, extras)."
PROMPT_TEXT = "Edit my video with Cut To Edit. Start the guided questionnaire: show me the style menu first, then guide me one question at a time."


@mcp.prompt(name=PROMPT_NAME, title="Edit my video with Cut To Edit", description=PROMPT_DESCRIPTION)
def edit_my_video() -> str:
    return PROMPT_TEXT


CLONE_PROMPT_NAME = "clone_this_reel"
CLONE_PROMPT_DESCRIPTION = "Clone this reel with Cut To Edit \u2013 paste an Instagram, TikTok or YouTube Shorts link and get the same edits on your own clips."
CLONE_PROMPT_TEXT = "Clone this reel with Cut To Edit. I'll paste a reel link (Instagram, TikTok or YouTube Shorts) - ask me for the link, then for my clips, and copy its edits onto my clips shot by shot."


@mcp.prompt(name=CLONE_PROMPT_NAME, title="Clone this reel", description=CLONE_PROMPT_DESCRIPTION)
def clone_this_reel() -> str:
    return CLONE_PROMPT_TEXT


HOW_TO_USE = """CUT TO EDIT - HOW TO USE (show this to the user in plain words)

AUTOMATIC EDIT
Share your footage and reference, then say "Make mine like this."
I'll pick moments, check the framing and timing, and show you a storyboard before export.
You can ask for changes or approve it.

What it is: an AI video editor that lives inside Claude, ChatGPT, Codex or Antigravity. Give it a raw
talking-to-camera clip and it hands back a finished vertical short: pauses cut, word-timed captions, motion graphics
that match what you say, music, sound effects and colour grade. Everything renders on your own computer.

CONNECT IT
- Claude Desktop (Windows / Mac): double-click CutToEdit.mcpb (Mac: right-click > Open With > Claude, or drag it onto
  Settings > Desktop app > Manage next to Extensions > Advanced settings > Install Extension...; older versions:
  Settings > Extensions) > Install > switch it on > start a new chat. First use asks permission: choose "Allow always".
- Claude Code: install uv, unzip CutToEdit.mcpb to a folder, then
  claude mcp add cut-to-edit -s user -- uv run --directory "<folder>" src/server.py
- ChatGPT app (Plus/Pro/Business/Enterprise/Edu, on the web): run the ChatGPT starter once
    Mac:     curl -fsSL https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/chatgpt.sh | bash
    Windows: irm https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/chatgpt.ps1 | iex
  It prints a private https address ending in /mcp. In ChatGPT: Settings > turn on Developer mode, then
  Settings > Apps > Create > paste the address, Authentication "No authentication" > Create. Keep the window open while
  you edit; next time double-click "Cut To Edit for ChatGPT" on your Desktop (the free address changes each start -
  update it in ChatGPT if so). From ChatGPT, Cut To Edit can only open files in Downloads, Desktop, Movies, Videos,
  Documents and Pictures.
- Google Antigravity: run cuttoedit setup-antigravity on the computer with Cut To Edit installed.
  Restart Antigravity, check MCP Servers for cut-to-edit, then say "Edit my video with Cut To Edit."
- Codex (desktop app, CLI, IDE): run once, then quit and reopen Codex
    Windows: irm https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/codex.ps1 | iex
    Mac:     curl -fsSL https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main/install/codex.sh | bash
  "Cut To Edit couldn't connect" in the Codex desktop app? Run the same line - it updates Cut To Edit and connects it
  to Codex directly (no tunnel). If Codex also shows a 'Cut To Edit' app marked 'created by me' (the ChatGPT tunnel
  version), switch that one off in Codex.

USE IT - just say: "Edit my video with Cut To Edit"
  (or pick "Edit my video with Cut To Edit" from the + menu). Then answer a few quick questions:
  1. Style - pick a number from the style menu, say "help me choose", or paste an Instagram reel link whose look
     you love ("Clone this reel: instagram.com/reel/...") - it studies the reel and copies the style
     ... or describe the look you want ("my own style: bold yellow captions, dark and moody, fast") and it builds
     your own style ... or say "community styles" to use a style shared by other editors (and "share my style" to share yours)

Updating: when a new version is out, Cut To Edit tells you in the chat. Say "update Cut To Edit" and it installs
itself - in Claude Desktop, ChatGPT, Codex, Antigravity and Claude Code - then restart the app (Claude Desktop: quit it fully and
reopen). Only a rare update that needs brand-new parts asks you to download the file again. Styles and projects are kept.
Something wrong? Say "diagnose Cut To Edit": you get a short report without file names or folders, and the link to report it.
Coming back? Say "same as last time" to reuse your last style, font, colours and extras - you still get a storyboard.
  2. Your clips + script - put the clip(s) in Downloads and say the names (several takes? list them in order)
  3. Storyboard - a numbered preview of every key moment in about a minute; ask for changes here
  4. Fonts - keep the style's or drop your own .ttf/.otf in Downloads
  5. Brand colours - keep, send hex codes, or a logo
  6. Your footage - stock clips/photos only if your script shows real things
  7. Extras - your own music, a logo watermark, photos
  8. The finished video is saved next to your original clip (10-30 minutes on a laptop)

PRIVACY: your video never leaves your computer; Claude only sees the transcript and a few preview frames.
FIRST RUN: a one-time ~700 MB download (speech model, cut-out model, renderer), 5-30 minutes."""


def _profile():
    f = env.HOME / "profile.json"
    try: return json.loads(f.read_text())
    except Exception: return {}


def _install_kind():
    """How this copy was installed: desktop_extension | uv_tool | uvx | source."""
    if os.environ.get("CUTTOEDIT_EXTENSION_DIR"): return "desktop_extension"      # set by the extension launcher
    here = Path(__file__).resolve()
    where = " ".join(str(x).replace("\\", "/").lower() for x in (sys.prefix, sys.executable, here))
    if (here.parent.parent / "manifest.json").exists() or (here.parent.parent.parent / "manifest.json").exists(): return "desktop_extension"
    if "/uv/tools/" in where: return "uv_tool"
    if "archive-v" in where or "/builds-v" in where or "/uv/cache/" in where or "/.cache/uv/" in where: return "uvx"
    return "source"


UPDATE_CACHE = {}
WINDOWS = os.name == "nt"
RAW = "https://raw.githubusercontent.com/prashdev/Cut.To.Edit/main"
DOWNLOAD_MCPB = "https://cuttoedit.pages.dev/download/CutToEdit.mcpb"


def _vt(v): return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def _check_update(max_age=6 * 3600):
    """-> dict(current, latest, newer, whats_new) - cached; never raises."""
    from cuttoedit import __version__ as cur
    cf = env.HOME / "update_check.json"
    try:
        c = json.loads(cf.read_text())
        if time.time() - c.get("at", 0) < max_age and c.get("current") == cur: return c
    except Exception:
        pass
    res = {"current": cur, "latest": cur, "newer": False, "whats_new": [], "at": time.time()}
    try:
        import urllib.request
        def get(u): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cut-to-edit"}), timeout=6).read().decode("utf-8", "replace")
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', get(f"{RAW}/pyproject.toml"))
        if m:
            res["latest"] = m.group(1); res["newer"] = _vt(m.group(1)) > _vt(cur)
            if res["newer"]:
                log = get(f"{RAW}/CHANGELOG.md"); items = []
                for sec in re.split(r"(?m)^## ", log)[1:]:
                    head = sec.split("\n", 1)[0]; vm = re.match(r"([\d.]+)", head)
                    if not vm or _vt(vm.group(1)) <= _vt(cur): continue
                    title = head.split(":", 1)[1].strip() if ":" in head else head
                    items.append(title)
                res["whats_new"] = items[:5]
        cf.write_text(json.dumps(res))
    except Exception as e:
        res["error"] = str(e)[:80]
    return res


@mcp.tool()
def begin_edit(reference: bool = False) -> str:
    """CALL FIRST when the user wants to edit a video ('Edit my video with Cut To Edit'). Checks for a newer Cut To Edit
    version and setup. Pass reference=true whenever the user supplies or mentions an edit to copy."""
    up = _check_update(); prof = _profile(); st = env.status(); out = []
    if up.get("newer"): _NOTICE["shown"] = True
    if up.get("newer"):
        what = "; ".join(up["whats_new"]) or "new features"
        out.append(f"UPDATE: tell the user in one line: 'A new version of Cut To Edit is out ({up['latest']}: {what}). Say "
                   "\"update Cut To Edit\" and I'll install it for you - you just restart the app afterwards - or we can carry on now.' "
                   "If they say update: update_cut_to_edit.")
    if not (st.get("speech_model") and st.get("segmentation_model")):
        out.append("SETUP: models aren't downloaded yet - call setup_cuttoedit now (one time, a few minutes) before editing.")
    if reference:
        return "\n".join(out+[REFERENCE_BRIEF])
    out.append("If a reference was supplied, skip everything below. " + REFERENCE_BRIEF)
    last = prof.get("last_choices") or {}
    if prof.get("renders", 0) >= 1 and last.get("style"):
        out.append("RETURNING USER (" + str(prof["renders"]) + " videos made). Offer QUICK MODE in ONE message: 'Same as last time? "
                   f"Style: {last.get('style')}, font: {'the style' if last.get('font', 'template') == 'template' else last.get('font')}'s, colours: {last.get('colors') or 'the style'}'s, "
                   f"footage: {last.get('media', 'illustrations')}, extras: {last.get('extras', 'none')}. Reply \"same\" and send "
                   "your clip names + script, or tell me what to change (or say \"show me the styles\").' If they say same: after "
                   "start_project call save_choices(same_as_last=true). The STORYBOARD is still compulsory before rendering.")
    else:
        out.append("NEW USER: run the full guided questionnaire, one question per message: show_styles (style first, and ask for "
                   "clips in Downloads + script) -> start_project -> STORYBOARD (compulsory) -> fonts -> brand colours -> footage "
                   "-> extras -> final storyboard if anything changed -> render.")
    out.append("TOKEN RULES: pass the full plan only on the FIRST storyboard; after that change it with quick_change / edit_plan and "
               "redraw only the frames they name (storyboard(frames=[...])). Never re-send the whole plan. render() without a plan "
               "renders the saved one.")
    return "\n".join(out)


@mcp.tool()
def update_cut_to_edit() -> str:
    """Update Cut To Edit to the newest version when the user says 'update Cut To Edit' (or agrees to an update notice).
    Updates itself everywhere: ChatGPT, Codex, Antigravity, Claude Code and the Claude Desktop extension (downloads the new version;
    the user then restarts Claude Desktop). Only if an update needs brand-new packages does it return manual steps."""
    up = _check_update(max_age=0); kind = _install_kind(); repo = "git+https://github.com/prashdev/Cut.To.Edit"
    if not up.get("newer") and "error" not in up: return f"Already on the newest version ({up['current']})."
    if kind == "desktop_extension":
        from cuttoedit import selfupdate
        ok, msg = selfupdate.update(up.get("latest"), up.get("current"))
        if ok:
            try: (env.HOME / "update_check.json").unlink()
            except OSError: pass
            return (f"Updated to {msg}. Tell the user: 'Cut To Edit {msg} is downloaded. Quit Claude Desktop completely (right-click "
                    "the Claude icon in the taskbar / menu bar > Quit) and open it again to finish - your styles and projects are kept.'")
        manual = (f"1) download {DOWNLOAD_MCPB} 2) in Claude Desktop open Settings > Desktop app > Manage (next to Extensions), "
                  "remove Cut To Edit, then Advanced settings > Install Extension... and pick the file 3) start a new chat")
        if msg == "NEEDS_REINSTALL":
            return ("This update needs new parts that only a fresh install can add. Tell the user, in plain steps: " + manual +
                    ". Their styles and projects are kept.")
        return f"Couldn't update automatically ({msg}). Tell the user they can try again later, or update by hand: {manual}."
    uv = shutil.which("uv") or next((str(p) for p in [Path.home() / ".local/bin/uv", Path.home() / ".cargo/bin/uv",
                                                         Path.home() / ".local/bin/uv.exe"] if p.exists()), None)
    if not uv: return "Couldn't find 'uv' on this computer. Tell the user to run the installer line again (see how_to_use)."
    if kind == "uvx":
        cmd = [uv, "tool", "run", "--refresh", "--python", "3.12", "--from", repo, "cuttoedit", "--help"]
        after = "Restart Claude Code / Codex / Antigravity (or the app you're using) to load it."
    elif kind == "uv_tool":
        cmd = [uv, "tool", "install", "--python", "3.12", "--force", "--refresh", repo]
        after = ("If they use ChatGPT: close the Cut To Edit window and double-click 'Cut To Edit for ChatGPT' again (paste the "
                 "new address into ChatGPT if it changed). Otherwise restart the AI app.")
    else:
        return "This is a developer copy - update it with 'git pull' in the Cut To Edit folder."
    done = up.get("latest")
    if kind == "uv_tool" and WINDOWS:                         # can't replace a folder that programs are running from
        from cuttoedit import uvupdate
        ok, done = uvupdate.update(uv, repo)
        if not ok: return f"Update failed. {done}\nTell the user, in plain steps: {uvupdate.by_hand(uv, repo)}. Their styles and projects are kept."
    elif (r := subprocess.run(cmd, capture_output=True, text=True, timeout=900)).returncode != 0:
        return ("Update failed: " + (r.stderr or r.stdout)[-400:] + "\nTell the user: close the Cut To Edit window / AI app, "
                "then run the installer line again (how_to_use) - it installs the newest version.")
    try: (env.HOME / "update_check.json").unlink()
    except OSError: pass
    return f"Updated to {done}. Tell the user: {after} Their styles and projects are kept."


@mcp.tool()
def diagnose() -> str:
    """When something in Cut To Edit fails or the user wants to report a problem: a short report with the version, system, setup and last errors.
    File names, folders, links and quoted words are removed. Nothing is sent; the user decides whether to share it."""
    return ("Explain in plain words what looks wrong and what to try first (anything MISSING: setup_cuttoedit; an old version: update_cut_to_edit). If it still "
            "fails, show the user the report below in a code block so they can read and copy it, and give them the bug form: " + diagnostics.FORM +
            " . It is public. Never post it for them.\n\n" + diagnostics.report(_install_kind(), JOBS))


@mcp.tool()
def how_to_use() -> str:
    """How to install, connect (Claude Desktop, Claude Code, ChatGPT, Codex or Antigravity) and use Cut To Edit, in plain words. Call it
    when the user asks how it works, how to set it up, or what to say to start."""
    return HOW_TO_USE


@mcp.tool()
def show_styles():
    """Show the user the style menu: one picture with every template (2 sample frames each, numbered) plus a plain-words
    list - name, what it looks like, what it's best for. Use this when asking "which style do you want?". Then recommend
    the one that fits their script best in one sentence and let them pick a number or name."""
    T = list(_templates().values()); tiles, rows = [], []
    for i, t in enumerate(T, 1):
        pv = Path(t["_dir"]) / "preview.jpg"
        im = cv2.imread(str(pv)) if pv.exists() else None
        if im is None: im = np.full((480, 540, 3), 40, np.uint8)
        if im.shape[1] / im.shape[0] > 1.5: p = round((im.shape[1] / 540 * 480 - im.shape[0]) / 2); im = cv2.copyMakeBorder(im, p, p, 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 20))     # horizontal styles keep their shape
        im = cv2.resize(im, (540, 480)); bar = np.full((70, 540, 3), 20, np.uint8)
        cv2.putText(bar, f"{i}. {t['label']}", (12, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.05, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(np.vstack([bar, im]))
        rows.append(f"{i}. {t['label']} - {t['tagline']} Best for: {', '.join(t['best_for'][:3])}. (id: {t['id']})")
    cols = 3 if len(tiles) in (5, 6, 9) else 4                 # 6 styles = 2 tidy rows of 3
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[r:r + cols]) for r in range(0, len(tiles), cols)])
    grid = cv2.resize(grid, (grid.shape[1] // 2 * 2 * 3 // 4 // 2 * 2, grid.shape[0] * 3 // 4 // 2 * 2))
    ok, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return ["STYLE MENU - show the picture, then ask exactly this (plain words, one short line per style):\n"
            "'Which editing style do you like for this video?'\n" + "\n".join(rows) +
            "\nOr:\n- Not sure? Say 'help me choose' - I'll pick the best one from your script and clips.\n"
            "- Love another creator's look? Paste the Instagram reel link (or send the video) and I'll copy its style.\n"
            "- Want your own style? Describe the look you want (captions, colours, pace, music) and I'll build it for you.\n"
            "- Want to see styles other editors made? Say 'community styles'.\n"
            "- Montage of clips or photos, no talking? Try an exact Style Mixer preset: Digicam Recap, Director's Cut, STRIDE, "
            "One Day, Nested Photo Loop or Photo Portal.\n"
            "If you already have their script/clips, add ONE line recommending a number and why. Save the answer with save_choices(style=...).",
            Image(data=buf.tobytes(), format="jpeg")]


def _beats(p, words, limit):
    """-> [(t, what, said, [plan paths shown])]"""
    """Pick the storyboard moments: hook, every card, every sticker/overlay, big words, the ending."""
    def said(t):
        near = [w["w"] for w in words if t - 1.2 <= w["t0"] <= t + .4]
        return " ".join(near[-8:])
    cand = [(min(1.2, words[-1]["t1"] * .1) if words else .5, "Hook: opening caption", [])]
    if p.get("remake_of") and p.get("cut_times"):
        times = [0.0, *sorted(set(p["cut_times"]))]
        cand = [((t + times[i+1])/2 if i+1<len(times) else t+.25, f"Shot {i+1}", [])
                for i,t in enumerate(times)]
    if p.get("moments"): cand = [(float(m["t"]), str(m["label"]), []) for m in p["moments"]]      # reaction edits: one frame per decision
    for i, c in enumerate(p.get("cards", []) if not p.get("moments") else []):
        cand.append((c["t0"] + min(1.0, (c["t1"] - c["t0"]) * .65), f"Full-screen card '{c.get('type')}'" + (f": {c.get('headline')}" if c.get("headline") else ""), [f"cards[{i}]"]))
    for i, o in enumerate(p.get("overlays", []) if not p.get("moments") else []):
        lab = o.get("label") or o.get("text") or o.get("title") or o.get("icon") or ""
        cand.append((o["t0"] + min(.7, (o["t1"] - o["t0"]) * .6), f"Graphic '{o.get('type', 'html')}'" + (f": {lab}" if lab else ""), [f"overlays[{i}]"]))
    for i, b in enumerate(p.get("big", [])): cand.append((b["t0"] + .6, f"Big word: {b.get('word') or b.get('words', [{}])[0].get('w', '')}", [f"big[{i}]"]))
    for i, c in enumerate(p.get("captions", [])):        # the caption's key moment: its big / accent word landing
        ws = c.get("words") or []
        key = [w for w in ws if w.get("k") in ("b", "i") or w.get("hl")] or ([{"t": c.get("accent", {}).get("t")}] if c.get("accent") else [])
        if key and key[-1].get("t") is not None:
            tk = min(float(key[-1]["t"]) + .7, float(c.get("t1", key[-1]["t"])) - .05)
            cand.append((tk, "Caption: " + " ".join(str(w.get("w", "")) for w in ws)[:48], [f"captions[{i}]"]))
    for i, b in enumerate(p.get("broll", [])): cand.append((b["t0"] + .5, f"Your footage/photo: {Path(str(b.get('src', ''))).name}", [f"broll[{i}]"]))
    if p.get("template") == "gaming-memes" and p.get("gaming_direction"):
        direction = p["gaming_direction"]
        for i, event in enumerate(direction["decisions"]):
            label = event["action"] + " — " + event["why"]
            offset = .55 if event["action"] == "gta-wasted-short" else .22
            sample = min(event["t"] + offset, direction["duration"] - .05)
            cand.append((sample, label, [f"gaming_direction.decisions[{i}]"]))
    if words: cand.append((words[-1]["t1"] - .03, "Ending", []))
    cand.sort(key=lambda x: x[0]); out = []
    for t, what, paths in cand:
        if out and t - out[-1][0] < .6 and not what.startswith("Shot "): out[-1] = (out[-1][0], out[-1][1] + " + " + what, out[-1][2] + paths); continue
        out.append((t, what, list(paths)))
    if len(out) > limit:
        keep = [out[0]] + sorted(sorted(out[1:-1], key=lambda x: -len(x[1]))[:limit - 2], key=lambda x: x[0]) + [out[-1]]; out = sorted(keep, key=lambda x: x[0])
    if p.get("layer_stack"):
        items = p["layer_stack"]["layers"]
        first = min(item["start"] for item in items)
        last = max(item["end"] for item in items if item["start"] == first)
        samples = sorted({first, (first+last-1)//2, last-1})
        extra = [(f/30, "Layer preview", ["layer_stack"]) for f in samples]
        out = sorted(extra + [b for b in out if round(b[0]*30) not in samples][:limit-len(extra)])
    return [(round(t, 2), w, said(t), paths) for t, w, paths in out]


def _storyboard_impl(project_id: str, plan: dict | None, max_frames: int = 12, frames: list[int] | None = None) -> list:
    d, meta = _project(project_id); words = json.loads((d / "words.json").read_text())
    if meta.get("composition"):
        if plan or frames:raise ValueError("Use review_auto_edit for the complete composition.")
        return director.review(sys.modules[__name__],project_id)
    plan, ver = _plan_arg(d, plan, "storyboard")
    p, warn = _prepare_plan(plan, words, d); pp = d / "plan_storyboard.json"; pp.write_text(json.dumps(p))
    layer_hashes = layers.fingerprints(p["layer_stack"], d) if "layer_stack" in p else None
    if frames and layer_hashes and _choices(d).get("layer_hashes") != layer_hashes:
        raise ValueError("Layer media changed. Review a full storyboard.")
    beats = _beats(p, words, max(4, min(16, max_frames)))
    if (d/"automatic.json").exists():
        end=max(0,meta["duration"]-1/30)
        beats=[(min(end,max(0,t)),label,said,paths) for t,label,said,paths in beats]
    mapf = d / "storyboard_map.json"
    if frames:                                    # redraw only some frames, at the times of the last full storyboard
        old = json.loads(mapf.read_text()) if mapf.exists() else {}
        times = old.get("times") or [b[0] for b in beats]
        nums = [n for n in sorted(set(int(x) for x in frames)) if 1 <= n <= len(times)]
        if not nums: raise ValueError(f"frames must be between 1 and {len(times)}")
        sel = [(n, times[n - 1]) for n in nums]
    else:
        sel = [(i + 1, b[0]) for i, b in enumerate(beats)]
    out = d / "storyboard"; shutil.rmtree(out, ignore_errors=True)
    _run("compose", d / "cut.mp4", pp, out, env_extra={"CUTTOEDIT_STILLS": ",".join(str(t) for _, t in sel)})
    stills = sorted(out.glob("still_*.png"))
    if not frames and len(stills) >= 2:                  # a described style gets real frames as its menu picture
        try:
            T = _templates().get(_choices(d).get("style", ""))
            if T and T.get("preview_kind") == "card" and str(env.USER_TEMPLATES) in T["_dir"]:
                a, b = cv2.imread(str(stills[1 if len(stills) > 2 else 0])), cv2.imread(str(stills[-2 if len(stills) > 2 else -1]))
                cv2.imwrite(str(Path(T["_dir"]) / "preview.jpg"), np.hstack([cv2.resize(a, (270, 480)), cv2.resize(b, (270, 480))]))
                tj = Path(T["_dir"]) / "template.json"; tt = json.loads(tj.read_text(encoding="utf-8")); tt["preview_kind"] = "storyboard"
                tj.write_text(json.dumps(tt, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    if not stills or len(stills)!=len(sel):
        raise ValueError("Storyboard incomplete. Retry before approving export.")
    for (n, t), f in zip(sel, stills):
        im = cv2.imread(str(f)); cv2.rectangle(im, (0, 0), (300, 120), (20, 20, 20), -1)
        cv2.putText(im, f"#{n}  {t:.1f}s", (18, 85), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 4, cv2.LINE_AA)
        cv2.imwrite(str(f), im)
    ch = _choices(d); ch["storyboard_at"] = time.time(); ch["storyboard_version"] = ver
    if layer_hashes:
        ch["layer_hashes"] = layer_hashes
    if not frames: ch["storyboard_full_at"] = ch["storyboard_at"]; ch["pending_frames"] = []
    elif isinstance(ch.get("pending_frames"), list):
        ch["pending_frames"] = [n for n in ch["pending_frames"] if n not in [x for x, _ in sel]]
    (d / "choices.json").write_text(json.dumps(ch, indent=1))
    if not frames:
        mapf.write_text(json.dumps({"times": [b[0] for b in beats], "paths": {str(i + 1): b[3] for i, b in enumerate(beats)}}))
        lines = [f"#{i + 1} {t:.1f}s | \"{s_}\" | {w}" for i, (t, w, s_, _) in enumerate(beats)]
        dur = meta["duration"]
        head = ("STORYBOARD v%d. Show the picture, walk through each frame in one short line, then ask: 'Anything to change "
                "before I render? e.g. \"#3 bigger\", \"remove #5\", \"faster\".' For changes use quick_change / edit_plan "
                "(never re-send the whole plan), then storyboard(frames=[...]) for just the frames they touched.\n" % ver)
        tail = f"\nFull render: roughly {int(dur * 20 / 60) + 1}-{int(dur * 60 / 60) + 1} min on a typical laptop."
        cols = 4
    else:
        lines = [f"#{n} {t:.1f}s redrawn" for n, t in sel]
        head = f"UPDATED FRAMES (plan v{ver}) - show them and ask if it's right now.\n"; tail = ""; cols = min(4, len(sel))
    evidence = out / "effect_checks.json"
    if evidence.is_file():
        report = json.loads(evidence.read_text())
        tail += "\n" + report["scope"] + " — " + json.dumps(report["counts"])
    return [head + "\n".join(lines) + tail + ("\nwarnings: " + "; ".join(warn) if warn else ""), _grid(stills, w=240, cols=cols)]


@mcp.tool()
def storyboard(project_id: str, plan: dict | None = None, max_frames: int = 12, frames: list[int] | None = None):
    """Storyboard BEFORE rendering: renders one finished-looking frame for every key moment of the plan (hook, each card,
    each graphic/sticker, b-roll, ending), numbered, with what is being said at that moment. Takes ~1 minute instead of the
    10+ minutes of a full render, so the user can give feedback cheaply. Show it, collect feedback, edit the plan, and
    storyboard again if the changes were big. Pass the full plan the FIRST time; afterwards leave plan out (the saved plan
    is used) and pass frames=[3,5] to redraw only the frames a change touched (much cheaper). MANDATORY before every
    render: render refuses if the plan changed after the last storyboard. May return a pending task_id: call check_task."""
    return _bounded("drawing storyboard", _storyboard_impl, project_id, plan, max_frames, frames)


def _affected_frames(d, words, old, new, paths):
    """Storyboard frame numbers whose moment overlaps what a change touched (None = all)."""
    from cuttoedit import planstore as ps
    mapf = d / "storyboard_map.json"
    if not mapf.exists(): return None
    times = json.loads(mapf.read_text()).get("times") or []
    spans = []
    for pl in (old, new):
        sp = ps.touched_times(_resolve(json.loads(json.dumps(pl)), words), paths)
        if sp is None: return list(range(1, len(times) + 1))
        spans += sp
    hit = [i + 1 for i, t in enumerate(times) if any(a - .3 <= t <= b + .3 for a, b in spans)]
    return hit or []


def _edit(project_id, changes, note):
    from cuttoedit import planstore as ps
    d, meta = _project(project_id); words = json.loads((d / "words.json").read_text())
    if meta.get("composition"):raise ValueError("Use auto_reframe, replace_weak_shots or select_best_shots, then review_auto_edit.")
    cur = ps.load(d)
    if cur is None: raise ValueError("no saved plan yet - draw the storyboard with the full plan first")
    mapf = d / "storyboard_map.json"
    fmap = json.loads(mapf.read_text()).get("paths") if mapf.exists() else None
    new, notes = ps.apply(cur, changes, fmap)
    _prepare_plan(new, words, d)                       # validate before saving
    v = ps.save(d, new, note)
    c = _choices(d); c["plan_at"] = time.time(); (d / "choices.json").write_text(json.dumps(c, indent=1))
    paths = []
    for ch in (changes if isinstance(changes, list) else [changes]):
        for k in ("set", "merge", "remove", "add", "scale", "shift"):
            if k in ch:
                p_ = str(ch[k])
                paths += (fmap or {}).get(re.sub(r"\D", "", p_), []) if p_.startswith("#") else [p_]
    fr = _affected_frames(d, words, cur, new, paths)
    c = _choices(d); pend = c.get("pending_frames") or []
    if pend != "all": pend = "all" if fr is None else sorted(set(pend) | set(fr))
    c["pending_frames"] = pend; (d / "choices.json").write_text(json.dumps(c, indent=1))
    nxt = ("storyboard(project_id) - full redraw" if fr is None else
           f"storyboard(project_id, frames={fr})" if fr else "nothing visible changed on the storyboard frames; preview(times=[...]) to check")
    if (d/"automatic.json").exists():
        nxt = "review_auto_edit(project_id) and wait for fresh approval"
    return json.dumps({"plan_version": v, "done": notes, "next": "show the change: " + nxt}, ensure_ascii=False)


@mcp.tool()
def edit_plan(project_id: str, changes: list[dict]) -> str:
    """Change the SAVED plan with small operations instead of re-sending the whole plan (saves a lot of tokens).
    Paths: "theme.accent", "captions[3].words[1].w", "overlays[-1]", "sfx[*].vol", or "#5" = what storyboard frame 5
    shows. Ops (one per change):
      {"set": path, "value": v}  {"merge": path, "value": {...}}  {"remove": path}  {"add": "overlays", "value": {...}, "at": 2}
      {"scale": "punch[*].scale", "by": 1.2}  {"shift": "cards[1].t0", "by": 0.3}
    Returns the new plan version and which storyboard frames to redraw. Undo: quick_change(change="undo")."""
    return _edit(project_id, changes, "edit_plan")


@mcp.tool()
def get_plan(project_id: str, part: str = "") -> str:
    """Read the saved plan (or one part of it, e.g. "captions[2]", "theme", "overlays") instead of keeping it in the
    conversation. Empty part = a short summary + version history."""
    from cuttoedit import planstore as ps
    d, _ = _project(project_id); cur = ps.load(d)
    if cur is None: return "no saved plan yet"
    if part:
        tg = ps._targets(json.loads(json.dumps(cur)), ps.parse(part))
        return json.dumps([c[k] if (isinstance(c, list) or k in c) else None for c, k in tg][0] if len(tg) == 1 else [c[k] for c, k in tg], ensure_ascii=False, separators=(",", ":"))
    summ = {k: (f"{len(v)} items" if isinstance(v, list) else v) for k, v in cur.items() if k not in ("theme",)}
    summ["theme"] = cur.get("theme"); summ["_versions"] = [f"v{h['v']}: {h['note']}" for h in ps.history(d)[-8:]]
    return json.dumps(summ, ensure_ascii=False, separators=(",", ":"))


QUICK = {
    "bigger_text": "captions 15% bigger", "smaller_text": "captions 15% smaller", "text_higher": "captions 80px higher",
    "text_lower": "captions 80px lower", "louder_music": "music louder", "quieter_music": "music quieter",
    "no_music": "no music", "music_on": "music back on", "louder_sfx": "sound effects louder",
    "quieter_sfx": "sound effects quieter", "no_sfx": "no sound effects", "more_zoom": "stronger punch-in zooms",
    "less_zoom": "gentler punch-in zooms", "no_shake": "no camera shake", "look": "colour look (value: warm, clean, "
    "teal_orange, film_warm, dark_contrast, lens_pop)", "accent": "accent colour (value: #hex)",
    "remove": "remove what storyboard frame N shows (frame: N)", "undo": "go back one version (or value: version number)"}


@mcp.tool()
def quick_change(project_id: str, change: str, value: str = "", frame: int | None = None) -> str:
    """One-word fixes for the most common feedback - no plan writing needed (cheapest way to edit). change =
    bigger_text | smaller_text | text_higher | text_lower | louder_music | quieter_music | no_music | music_on |
    louder_sfx | quieter_sfx | no_sfx | more_zoom | less_zoom | no_shake | look (value) | accent (value #hex) |
    remove (frame N) | undo (value = version, optional). Several? Call once per change, then redraw the frames it
    names. Anything else: edit_plan."""
    from cuttoedit import planstore as ps
    d, _ = _project(project_id); cur = ps.load(d)
    if cur is None: raise ValueError("no saved plan yet - draw the storyboard with the full plan first")
    ch = change.strip().lower().replace(" ", "_").replace("-", "_")
    if ch == "undo":
        hist = ps.history(d)
        target = int(value) if str(value).strip().isdigit() else (hist[-2]["v"] if len(hist) > 1 else None)
        if not target: return "nothing to undo"
        _, v = ps.restore(d, target); c = _choices(d); c["plan_at"] = time.time(); c["pending_frames"] = "all"; (d / "choices.json").write_text(json.dumps(c, indent=1))
        return json.dumps({"plan_version": v, "done": [f"back to version {target}"], "next": "show the change: storyboard(project_id) - full redraw"})
    k = float(cur.get("text_scale", 1))
    ops = {
        "bigger_text": [{"set": "text_scale", "value": round(min(1.8, k * 1.15), 3)}],
        "smaller_text": [{"set": "text_scale", "value": round(max(0.6, k / 1.15), 3)}],
        "text_higher": [{"set": "text_shift_y", "value": float(cur.get("text_shift_y", 0)) - 80}],
        "text_lower": [{"set": "text_shift_y", "value": float(cur.get("text_shift_y", 0)) + 80}],
        "louder_music": [{"set": "music_vol", "value": round(min(0.8, float(cur.get("music_vol", 0.32)) * 1.35), 3)}],
        "quieter_music": [{"set": "music_vol", "value": round(max(0.05, float(cur.get("music_vol", 0.32)) / 1.35), 3)}],
        "no_music": [{"set": "music_choice", "value": "none"}],
        "music_on": [{"set": "music_choice", "value": "auto"}],
        "louder_sfx": [{"scale": "sfx[*].vol", "by": 1.35}] if cur.get("sfx") else [],
        "quieter_sfx": [{"scale": "sfx[*].vol", "by": 1 / 1.35}] if cur.get("sfx") else [],
        "no_sfx": [{"set": "sfx", "value": []}],
        "no_shake": [{"set": "shake", "value": []}],
        "look": [{"set": "look", "value": value}] if value else None,
        "accent": ([{"set": "theme.accent", "value": value}] + ([{"set": "caption_accent", "value": value}]
                   if str(cur.get("caption_accent", "")).startswith("#") or (cur.get("template") and str(_templates().get(cur["template"], {}).get("defaults", {}).get("caption_accent", "")).startswith("#")) else []))
                  if re.fullmatch(r"#[0-9a-fA-F]{6}", value or "") else None,
        "remove": [{"remove": f"#{frame}"}] if frame else None,
    }
    if ch in ("more_zoom", "less_zoom"):
        f_ = 1.5 if ch == "more_zoom" else 0.6
        pl = json.loads(json.dumps(cur)); n = 0
        for p_ in pl.get("punch", []) or []:
            if isinstance(p_.get("scale"), (int, float)): p_["scale"] = round(1 + (p_["scale"] - 1) * f_, 3); n += 1
        if not n: return "This plan has no punch-in zooms to change. To add some: edit_plan add to 'punch' {t0,t1,scale:1.08} on key words."
        ops[ch] = [{"set": "punch", "value": pl["punch"]}]
    if ch not in ops and ch not in ("more_zoom", "less_zoom"):
        return "unknown change. Options: " + "; ".join(f"{a} = {b}" for a, b in QUICK.items()) + ". For anything else use edit_plan."
    if ops.get(ch) is None: return f"'{ch}' needs " + ("a value" if ch in ("look", "accent") else "frame=N")
    if not ops[ch]: return "nothing to change for that (no sound effects in this plan)"
    return _edit(project_id, ops[ch], f"quick: {ch} {value or frame or ''}".strip())


@mcp.tool()
def find_media(name_contains: str = "", kind: str = "any", limit: int = 20) -> str:
    """List the user's recent photos and video clips (Downloads, Desktop, Pictures, Videos, Documents) - for stock
    footage, b-roll, product shots, logos, historical photos they want in the edit. kind: any | image | video."""
    import datetime
    ex = IMAGE_EXT if kind == "image" else VIDEO_EXT if kind == "video" else IMAGE_EXT | VIDEO_EXT
    fs = [f for f in _scan_files(ex) if name_contains.lower() in f[2].name.lower()][:max(1, min(limit, 60))]
    if not fs: return "No matching photos or videos found. Ask the user to put them in Downloads (any names) and try again."
    return "Recent media (newest first):\n" + "\n".join(
        f"{i + 1}. {f[2].name} | {'video' if f[2].suffix.lower() in VIDEO_EXT else 'image'} | {datetime.datetime.fromtimestamp(f[0]):%d %b %H:%M} | {f[1] / 1e6:.1f} MB | path: {f[2]}"
        for i, f in enumerate(fs))


@mcp.tool()
def add_media(project_id: str, files: list[str]):
    """Bring the user's own stock photos / video clips into a project (full paths or just file names). Returns, for each,
    the "media:<name>" reference to use in the plan plus its size/length, and a contact sheet so you can SEE them and
    match each one to the line of the script it illustrates. Use them as:
      - full-screen b-roll: "broll": [{"t0","t1","src":"media:x.mp4","start":0,"zoom":1.08,"speaker":false}]
        (speaker:true keeps the cut-out speaker in front of the footage, like a green screen)
      - a die-cut photo sticker: overlay {"type":"photo","src":"media:x.jpg","x","y","w","label","t0","t1"}
      - inside custom card html: <img src="media:x.jpg">.
    Only use media the user owns or has a licence for."""
    d, meta = _project(project_id); md = d / "media"; md.mkdir(exist_ok=True); rows, thumbs = [], []
    for n in files:
        src = _resolve_file(n, IMAGE_EXT | VIDEO_EXT, "photo or video")
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", src.name); dst = md / name; shutil.copy(src, dst)
        if dst.suffix.lower() in VIDEO_EXT:
            cap = cv2.VideoCapture(str(dst)); n_ = cap.get(7); fps = cap.get(5) or 30; cap.set(1, n_ // 2); ok, fr = cap.read()
            info = f"video {int(cap.get(3))}x{int(cap.get(4))}, {n_ / fps:.1f}s"
        else:
            fr = cv2.imread(str(dst)); ok = fr is not None; info = f"image {fr.shape[1]}x{fr.shape[0]}" if ok else "image"
        rows.append(f"media:{name} | {info}")
        if ok:
            t_ = d / "media" / f"_thumb_{len(thumbs)}.jpg"; h = 360; fr = cv2.resize(fr, (int(fr.shape[1] * h / fr.shape[0]), h))
            cv2.putText(fr, str(len(thumbs) + 1), (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 255, 255), 3); cv2.imwrite(str(t_), fr); thumbs.append(t_)
    out = ["Added:\n" + "\n".join(f"{i + 1}. {r}" for i, r in enumerate(rows))]
    if thumbs: out.append(_grid(thumbs, w=300, cols=4))
    return out


@mcp.tool()
def colors_from_image(image_path: str, count: int = 5) -> str:
    """Pull the main brand colours (hex) out of a logo, brand sheet or screenshot (full path or file name). Show the user
    the hex codes, confirm, then put them in the plan's "theme" (accent / ink / card / highlight)."""
    src = _resolve_file(image_path, IMAGE_EXT, "image")
    im = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if im is None: raise ValueError("couldn't open that image")
    if im.ndim == 3 and im.shape[2] == 4: px = im[im[..., 3] > 128][:, :3]
    else: px = im.reshape(-1, im.shape[-1])[:, :3] if im.ndim == 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR).reshape(-1, 3)
    px = px[::max(1, len(px) // 40000)].astype(np.float32)
    k = max(2, min(8, count + 2))
    _, lab, cen = cv2.kmeans(px, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1.0), 3, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lab.ravel(), minlength=k) / len(lab)
    cols, kept = [], []
    for i in np.argsort(-share):
        if any(np.linalg.norm(cen[i] - cen[j]) < 60 for j in kept): continue   # skip edge/antialias shades
        kept.append(i)
        b, g, r = cen[i]; mx, mn = max(r, g, b), min(r, g, b); sat = (mx - mn) / (mx + 1e-6)
        hx = "#%02x%02x%02x" % (int(r), int(g), int(b))
        kind = "near-white (background?)" if mn > 225 else "near-black (text?)" if mx < 40 else "colour" if sat > .25 else "grey"
        cols.append(f"{hx}  {share[i] * 100:.0f}%  {kind}")
    return "Main colours (most used first):\n" + "\n".join(cols[:count + 2]) + "\nSuggest: the strongest 'colour' as accent, a second one as card/highlight; keep text white or near-black for readability."


def _render_job(jid, d, p, holds, music, output, gate=None):
    J = JOBS[jid]
    try:
        src, plan_path = d / "cut.mp4", d / "plan.json"; plan_path.write_text(json.dumps(p))
        if p.get("end_at"):                     # drop a stray word / outtake after the last line ("end_at": "@w78.end+0.25")
            J["stage"] = "trimming the end"; tr = d / "cut_trim.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(src), "-t", str(float(p["end_at"])), "-c:v", "libx264", "-crf", "14",
                            "-preset", "veryfast", "-af", f"afade=t=out:st={max(0, float(p['end_at']) - 0.06):.3f}:d=0.06", "-c:a", "aac", "-b:a", "192k", str(tr)], check=True)
            src = tr
        if holds:
            J["stage"] = "adding pauses"; (d / "holds.json").write_text(json.dumps(holds))
            _run("extend", src, plan_path, d / "holds.json", d / "ext")
            src, plan_path = d / "ext" / "ext.mp4", d / "ext" / "plan_ext.json"; p = json.loads(plan_path.read_text())
        dur = env.duration(src)
        sj = d / "song.json"
        timed_song = p.get("template") == "gaming-memes" and p.get("music_file")
        if timed_song and music == "none":
            p.pop("music_file")
        elif timed_song and music == "auto":
            music = "song"  # Preserve the silence between attempts.
        if not timed_song and music != "none" and sj.exists() and (d / "song.wav").exists():     # the user's own song, analysed at the start
            S = json.loads(sj.read_text()); music = "song"
            p.update(music_file=str(d / "song.wav"), music_vol=1.0 if S.get("lead") else float(S.get("vol", .3)))
            if not S.get("lead"):                         # talking video: the edit moves with the song
                J["stage"] = "putting the edit on the beat"
                from cuttoedit.engine.beats import snap
                p = snap(p, S["beats"], .2)
                busy = [(x["t0"], x.get("t1", x["t0"] + .12)) for x in p.get("fx", [])]
                E = S.get("beat_energy", []); B = S["beats"]
                for k, db in enumerate(S["downbeats"]):
                    j = min(range(len(B)), key=lambda i: abs(B[i] - db)) if B else None
                    if j is None or k % 2 or (E and E[j] < .55) or db > dur - .3: continue
                    if any(a - .1 <= db <= b + .1 for a, b in busy): continue
                    p.setdefault("fx", []).append({"t0": round(db, 3), "t1": round(db + .2, 3), "type": "pulse", "strength": .03})
                if S.get("drop") is not None and S["drop"] < dur - .2:
                    p.setdefault("fx", []).append({"t0": round(S["drop"] - .02, 3), "t1": round(S["drop"] + .12, 3), "type": "flash", "strength": .5})
        if music == "auto":
            J["stage"] = "composing music"
            relief = [c for c in p.get("captions", []) if c.get("music_relief")]
            if relief and "music_relief_at" not in p: p["music_relief_at"] = relief[0]["t0"]
            plan_path.write_text(json.dumps(p)); _run("music", plan_path, dur, d / "music.wav")
            p.update(music_file=str(d / "music.wav"), music_vol=p.get("music_vol", 0.32))
        elif music and music not in ("none", "song"):
            p.update(music_file=str(Path(music).expanduser()), music_vol=p.get("music_vol", 0.25))
        if p.get("snap_to_beat") and p.get("music_file"):          # podcast style: cuts land on the music beat
            J["stage"] = "finding the beat"
            from cuttoedit.engine.beats import beat_times, snap
            try: p = snap(p, beat_times(p["music_file"], dur), p.get("snap_window", 0.15))
            except Exception as e: J.setdefault("notes", []).append(f"beat snap skipped: {e}")
        plan_path.write_text(json.dumps(p))
        J["stage"] = "rendering frames"; total = int(dur * 30)
        def prog(line):
            if line.startswith("effect_checks "):
                J["compositor_visibility"] = json.loads(line.split(" ", 1)[1])
            m = re.match(r"frame (\d+)/(\d+)", line)
            if m: J["progress"] = f"{m.group(1)}/{m.group(2)} frames"
        _run("compose", src, plan_path, d / "master.mp4", stream=prog)
        J["stage"] = "encoding for upload"
        encoded = output if gate is None else output.with_name(".review-" + uuid.uuid4().hex + ".mp4")
        subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-i", str(d / "master.mp4"), "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                        "-maxrate", "14M", "-bufsize", "28M", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(encoded)], check=True)
        if gate is not None:
            J["stage"] = "verifying encoded grid"
            J["staged_file"] = str(encoded)
            reference_gate.publish(sys.modules[__name__],d,gate,encoded,output,J)
            J.pop("staged_file")
        J.update(stage="done", output=str(output), duration=round(env.duration(output), 2), seconds=round(time.time() - J["started"]))
        try:                                     # frame-accuracy check for cut-map edits (remakes, presets)
            rj = json.loads((d / "remake.json").read_text()) if (d / "remake.json").exists() else {}
            if rj.get("frames") and not holds and not p.get("end_at"):
                from cuttoedit.engine.remake import count_frames
                got_f = count_frames(output); J["frames"] = {"expected": rj["frames"], "rendered": got_f}
                if got_f is not None and got_f != rj["frames"]: J.setdefault("notes", []).append(f"frame count {got_f} vs {rj['frames']} planned")
        except Exception:
            pass
        try:                                     # remember the user's choices for 'same as last time' next edit
            prof = _profile(); prof["renders"] = prof.get("renders", 0) + 1
            prof["last_choices"] = {k: v for k, v in _choices(d).items() if k in ("style", "font", "colors", "media", "extras", "notes", "music")}
            (env.HOME / "profile.json").write_text(json.dumps(prof, indent=1))
        except Exception:
            pass
    except Exception as e:
        diagnostics.note("render: " + str(J.get("stage")), e)
        J.update(stage="failed", error=str(e)[-3000:])


def _choices(d):
    f = d / "choices.json"
    return json.loads(f.read_text()) if f.exists() else {}


@mcp.tool()
def save_choices(project_id: str, style: str = "", font: str = "", colors: list[str] | None = None, media: str = "",
                 extras: str = "", notes: str = "", same_as_last: bool = False, music: str = "") -> str:
    """Record the user's answers from the guided questionnaire (call after each answer; empty fields stay as they were).
    style: template id they picked, or "auto:<id>" when they asked you to choose. font: "template" or the font name.
    colors: hex list, or [] to keep the style's. media: "illustrations", "none" or the media:<names> you added.
    music: "ours" (an original track), "none" (they'll add a sound in the app), or "own song" - their own song is never
    just an extra: cut_to_music / fit_music / song= LISTEN to it first and build the edit on its beats.
    extras: "none" or what they added (e.g. "watermark: media:logo.png").
    same_as_last=true (returning users who said 'same as last time') fills every answer from their last video.
    The storyboard is tracked automatically when you call storyboard. Returns what is still left to ask, in order."""
    d, meta = _project(project_id); c = _choices(d); changed = False
    if same_as_last:                     # returning user said "same as last time": fill everything from their last video
        last = _profile().get("last_choices") or {}
        if not last: return "No previous edit saved for this user - run the full questionnaire."
        for k in ("style", "font", "media", "extras", "music"):
            if last.get(k) and not c.get(k) and not (k == "music" and str(last[k]).startswith("own")): c[k] = last[k]
        if "colors" in last and "colors" not in c: c["colors"] = last["colors"]
        c["quick_mode"] = True
    defaults = {"font": "template", "media": "illustrations", "extras": "none"}
    if music == "own song" and not (d / "song.json").exists():
        return ("Not saved: their song hasn't been listened to yet. Call fit_music(project_id, song) for a talking video, or "
                "cut_to_music(clips, song) for a montage - the edit is built on its beats, not laid underneath.")
    for k, v in (("style", style), ("font", font), ("media", media), ("extras", extras), ("notes", notes), ("music", music)):
        if not v: continue
        if k == "style" and c.get("style") not in (None, v): changed = True           # restyled after a storyboard
        if k in defaults and v not in (defaults[k], "none"): changed = True          # their own font / footage / extras
        c[k] = v
    if colors is not None:
        if colors and colors != c.get("colors"): changed = True
        c["colors"] = colors
    if changed: c["changed_at"] = time.time()
    (d / "choices.json").write_text(json.dumps(c, indent=1))
    todo = _todo(c)
    return "Saved: " + json.dumps(c) + ("\nStill to do, in this order (one question per message):\n- " + "\n- ".join(todo) if todo else "\nAll answered - render now.")


def _todo(c):
    todo = []
    if not c.get("style"): todo.append("STYLE: show_styles - pick a number / 'help me choose' / send a video to copy / describe their own style")
    if not c.get("music"): todo.append("MUSIC (ask right after the clips, BEFORE the storyboard): 'Do you have a song you want this cut to? "
                                       "Put it in Downloads and tell me the name - or I make an original track, or none (add a sound in the app).' "
                                       "Their song -> cut_to_music (montage of clips) / fit_music (talking video) / song= (preset, remake) FIRST, "
                                       "then save_choices(music='own song'); otherwise save_choices(music='ours' or 'none')")
    if c.get("reaction_review") == "open": todo.append("REVIEW YOUR CUT: review_reaction - look at every shot as a stranger, answer its questions, fix and cut again until it passes")
    if not c.get("storyboard_at"): todo.append("STORYBOARD: write the plan, call storyboard, walk through it and get their OK")
    if not c.get("font"): todo.append("FONTS: keep the style's font or upload their own .ttf/.otf (add_font)")
    if "colors" not in c: todo.append("BRAND COLOURS: keep the style's, hex codes, or from a logo (colors_from_image)")
    if not c.get("media"): todo.append("FOOTAGE: if the script shows real things ask for stock clips/photos (find_media/add_media); otherwise tell them you'll use illustrations and save media='illustrations'")
    if not c.get("extras"): todo.append("EXTRAS: 'Anything else to add? A logo watermark, photos - put them in Downloads and tell me the names, or say no.'")
    if c.get("storyboard_at") and c.get("changed_at", 0) > c["storyboard_at"]: todo.append("FINAL STORYBOARD: fonts/colours/footage/extras changed after the last storyboard - show it again and get their OK")
    elif c.get("storyboard_at") and c.get("pending_frames"):
        pf = c["pending_frames"]
        todo.append("STORYBOARD: the plan changed after the last storyboard - " + ("draw the whole storyboard again" if pf == "all" else
                    f"redraw frames {pf} with storyboard(project_id, frames={pf})") + " and get their OK")
    return todo


@mcp.tool()
def render(project_id: str, plan: dict | None = None, holds: list[dict] | None = None, music: str = "auto", output_path: str | None = None) -> str:
    """Render the final 1080x1920 MP4 in the background. holds = breathing pauses [{"at": "@w17.end", "dur": 1.2}]
    placed INSIDE cards so reveals land (freeze + silence; music swells). music = "auto" (original score, see
    music_mood in the playbook), "none", or a path to a licensed track. Leave plan out to render the saved plan (the one
    on the last storyboard). Returns a job_id; then call render_status (it waits for progress itself)."""
    d, meta = _project(project_id)
    if (d/"automatic.json").exists():
        raise ValueError("Automatic project. Show review_auto_edit and wait for user approval before approve_and_export.")
    if (d/"wide.json").exists():
        raise ValueError("This is a horizontal project. Use review_wide, then render_wide.")
    plan, _ = _plan_arg(d, plan, "render")
    return _queue_render(d,meta,plan,holds,music,output_path)


def _queue_render(d,meta,plan,holds,music,output_path):
    words = json.loads((d / "words.json").read_text())
    missing = _todo(_choices(d))
    if missing:
        return ("NOT RENDERED - the guided questionnaire isn't finished. Do these first, one question per message, and "
                "record each answer with save_choices:\n- " + "\n- ".join(missing))
    p, warn = _prepare_plan(plan, words, d); hl = _resolve(holds or [], words)
    if "layer_stack" in p and hl:
        return "NOT RENDERED - Review the retimed cut before adding frame-based layers."
    if "layer_stack" in p and layers.fingerprints(p["layer_stack"], d) != _choices(d).get("layer_hashes"):
        return "NOT RENDERED - Layer media changed. Review a full storyboard before exporting."
    try:
        gate = reference_gate.check(sys.modules[__name__],d,plan,p)
    except (ValueError, OSError, KeyError) as exc:
        return "NOT RENDERED - " + str(exc)
    if music == "auto" and p.get("music_choice") == "none": music = "none"
    if music not in ("auto", "none") and not (d / "song.json").exists():
        return ("NOT RENDERED - that's the user's own song, and Cut To Edit must LISTEN to it before editing, not lay it "
                "underneath at the end. Call fit_music(project_id, song) for a talking video (or cut_to_music(clips, song) "
                "for a montage of clips), show the storyboard again, then render with music='auto'.")
    if music not in ("auto", "none"): music = "auto"          # the analysed song in the project is used
    for h in hl:
        h["at"] = float(h["at"]); h["exact"] = True
        if not any(c["t0"] < h["at"] < c["t1"] for c in p.get("cards", [])) and h["at"] < meta["duration"] - 0.1:
            warn.append(f"hold at {h['at']:.2f}s is not inside a card - the speaker will freeze on screen")
    src = Path((meta.get("clips") or [meta["source"]])[0]); output = _guard(Path(output_path).expanduser()) if output_path else src.with_name(src.stem + "_edited.mp4")
    if music not in ("auto", "none", "", None): _guard(Path(music).expanduser())
    jid = uuid.uuid4().hex[:6]; JOBS[jid] = {"stage": "queued", "started": time.time(), "warnings": warn}
    if (d / "remake.json").exists():                       # remember where the remake lands, for its final self-check
        rj = json.loads((d / "remake.json").read_text()); rj["output"] = str(output); (d / "remake.json").write_text(json.dumps(rj))
        if rj.get("ref_id"): JOBS[jid]["after"] = "This is a reel remake: when done, call compare_with_reel(project_id, ref_id) for the final side-by-side and closeness score."
    threading.Thread(target=_render_job, args=(jid, d, p, hl, music, output, gate), daemon=True).start()
    return json.dumps({"job_id": jid, "warnings": warn, "note": "rendering takes roughly 20-60 s per second of video; call render_status(job_id) - it waits up to ~40 s for progress, so call it again only when it says so"})


@mcp.tool()
def render_status(job_id: str) -> str:
    """Progress of a render job; waits up to ~40 s for it to finish before answering. When done, gives the file path."""
    J = JOBS.get(job_id)
    if not J: return "unknown job_id (jobs are lost if the server restarted)"
    t0 = time.time()
    while J.get("stage") not in ("done", "failed") and time.time() - t0 < WAIT: time.sleep(1)
    return json.dumps({k: v for k, v in J.items() if k != "started"} | {"elapsed_s": round(time.time() - J["started"])})


from cuttoedit import animation_match, auto_edit, director, learned_style, motion_match
director.register(sys.modules[__name__])
from cuttoedit import slots
slots.register(sys.modules[__name__])
from cuttoedit import reference_review
reference_review.register(sys.modules[__name__])
from cuttoedit import recipes
recipes.register(sys.modules[__name__])
from cuttoedit import reaction_edit
reaction_edit.register(sys.modules[__name__])
from cuttoedit import journey_edit
journey_edit.register(sys.modules[__name__])
from cuttoedit import wide_edit
wide_edit.register(sys.modules[__name__])
from cuttoedit import reference_gate
reference_gate.register(sys.modules[__name__])
auto_edit.register(sys.modules[__name__])
animation_match.register(sys.modules[__name__])
learned_style.register(sys.modules[__name__])
motion_match.register(sys.modules[__name__])


def main():
    """cuttoedit            -> stdio (Claude Desktop, Claude Code, Codex, Antigravity)
    cuttoedit chatgpt    -> HTTPS connector for the ChatGPT app (tunnel + secret address)
    cuttoedit http       -> plain local HTTP server on 127.0.0.1 (bring your own tunnel)
    cuttoedit setup-antigravity -> register a local MCP server or generate a plugin
    cuttoedit setup-codex -> register with Codex (desktop app / CLI / IDE) to run from this computer
    cuttoedit setup      -> download the models (one time)
    cuttoedit diagnose   -> a report for a bug: version, system, setup, last errors (nothing is sent)"""
    args = sys.argv[1:]
    if not args or args[0] in ("chatgpt", "http", "--http"):        # quietly look for a newer version in the background
        threading.Thread(target=_check_update, daemon=True).start()
    if args and args[0] in ("chatgpt", "http", "--http"):
        from cuttoedit import chatgpt
        rest = args[1:] + (["--no-tunnel"] if args[0] != "chatgpt" else [])
        return chatgpt.main(rest)
    if args and args[0] in ("setup", "setup-models"):
        print(env.setup()); return
    if args and args[0] == "diagnose":
        print(diagnostics.report(_install_kind()) + "\n\nReport a problem: " + diagnostics.FORM); return
    if args and args[0] in ("setup-antigravity", "antigravity"):
        from cuttoedit import antigravitycfg
        return antigravitycfg.main(args[1:])
    if args and args[0] in ("setup-codex", "codex"):
        from cuttoedit import codexcfg
        return codexcfg.main(args[1:])
    if args and args[0] in ("-h", "--help", "help"):
        print(main.__doc__); return
    mcp.run()


if __name__ == "__main__":
    main()

# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Step 3: render the Cut To Edit timeline.
usage: python3 compose.py work/cut.mp4 plan.json out.mp4 [start_s end_s]
Layers per frame: graded footage -> 'back' graphics -> person cut-out -> dot grid -> 'front' graphics/cards,
then whip-blur transitions, punch-in zooms, and an audio mix of voice + SFX."""
from cuttoedit.env import FACE_MODEL as _FACE, FACE_URL as _FACE_URL, ffmpeg as _ff, duration as _dur, HOME as _HOME, PARAKEET_DIR as _PK, SEG_MODEL as _SEG, SFX as _SFXDIR, sfx_path, chrome as _chrome
FF = _ff()
from cuttoedit.engine.layers import Compositor
from cuttoedit.engine.graphics import Graphics
from cuttoedit.engine.effects import MIX_DUR, REGISTRY, Visibility, schedule
import sys, json, subprocess, numpy as np, cv2, os
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright
from ai_edge_litert.interpreter import Interpreter

HERE = os.path.dirname(os.path.abspath(__file__))
SEG = str(_SEG)
W, H, FPS = 1080, 1920, 30
src, plan_path, out = sys.argv[1:4]
plan = json.load(open(plan_path))
dur = _dur(src)
T0 = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
T1 = float(sys.argv[5]) if len(sys.argv) > 5 else dur

# ---------- segmentation ----------
it = Interpreter(model_path=SEG); it.allocate_tensors()
I, O = it.get_input_details()[0], it.get_output_details()[0]
def person_mask(rgb):
    x = cv2.resize(rgb, (256, 256)).astype(np.float32) / 255.
    it.set_tensor(I["index"], x[None]); it.invoke()
    return cv2.resize(it.get_tensor(O["index"])[0, ..., 0], (rgb.shape[1], rgb.shape[0]))

# ---------- face (YuNet): keeps captions off the face; optional, falls back to the body outline ----------
_FD = {"det": None, "tried": False, "box": None, "miss": 0}
def face_box(bgr, fi):
    """Smoothed face box [x, y, w, h] in 1080x1920 frame pixels, or None."""
    if not _FD["tried"]:
        _FD["tried"] = True
        try:
            if not _FACE.exists():
                import urllib.request; _FACE.parent.mkdir(parents=True, exist_ok=True); urllib.request.urlretrieve(_FACE_URL, str(_FACE))
            _FD["det"] = cv2.FaceDetectorYN.create(str(_FACE), "", (270, 480), 0.6, 0.3, 20)
        except Exception: _FD["det"] = None
    if _FD["det"] is None: return None
    if fi % 2 == 0 or _FD["box"] is None:
        _, faces = _FD["det"].detect(cv2.resize(bgr, (270, 480), interpolation=cv2.INTER_AREA))
        if faces is not None and len(faces):
            f = max(faces, key=lambda r: r[2] * r[3]); b = np.array(f[:4], np.float32) * 4
            _FD["box"] = b if _FD["box"] is None else _FD["box"] * .5 + b * .5; _FD["miss"] = 0
        else:
            _FD["miss"] += 1
            if _FD["miss"] > 15: _FD["box"] = None
    return None if _FD["box"] is None else [round(float(v)) for v in _FD["box"]]

# ---------- look ----------
LOOKS = {  # (contrast, saturation, (B,G,R) gains, black lift, shadow tint BGR)
    "warm":          (1.06, 1.08, (0.88, 1.00, 1.07), 0.035, (0, 0, 0)),
    "teal_orange":   (1.06, 1.08, (0.95, 1.00, 1.04), 0.035, (0.06, 0.015, -0.02)),
    "film_warm":     (1.14, 0.95, (0.78, 0.96, 1.14), 0.03, (-0.02, 0.0, 0.03)),
    "lens_pop":      (1.10, 1.18, (0.96, 1.02, 1.03), 0.02,  (0.05, 0.03, -0.02)),
    "clean":         (1.03, 1.04, (0.99, 1.00, 1.01), 0.01,  (0, 0, 0)),
    "none":          (1.00, 1.00, (1.00, 1.00, 1.00), 0.0,   (0, 0, 0)),     # already graded (reel remakes)
    "burgundy":      (1.09, 1.05, (0.93, 0.92, 1.09), 0.02,  (0.0, -0.01, 0.03)),
    "dark_contrast": (1.16, 0.92, (1.03, 1.00, 0.96), -0.03, (0.03, 0.01, 0.0)),
}
from cuttoedit.engine.mixfx import look_mixer, _grid, MIXER_LOOKS  # Style Mixer grades (plan.look / plan.look_segments)
_LOOK_T = [0.0, 0]
def look_now():
    """plan.look_segments = [{t0, t1, look}] switches the grade per shot (e.g. Director: amber, then blue, mono flashes)."""
    t = _LOOK_T[0]
    for sg in plan.get("look_segments", []):
        if sg["t0"] <= t < sg["t1"]: return sg["look"]
    return plan.get("look", "warm")

_VIG = {}
def vignette_map(h, w):
    key = (h, w)
    if key not in _VIG:
        v = plan.get("vignette") or {"shape": "soft", "strength": 0.28}
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        if v.get("shape") == "none": m = np.ones((h, w), np.float32)
        elif v.get("shape") == "tunnel":
            d = ((xx - w / 2) / (w * .56)) ** 2 + ((yy - h * .47) / (h * .52)) ** 2
            e = np.clip((d - .55) / .6, 0, 1); m = 1 - v.get("strength", .85) * (e * e * (3 - 2 * e))
        else:
            m = 1 - v.get("strength", .28) * (((xx - w / 2) / (w / 1.4)) ** 2 + ((yy - h / 2.2) / (h / 1.3)) ** 2)
        m = np.clip(m, 0, 1)
        if v.get("neutral"): m = np.clip(m / max(float(m.mean()), .5), 0, 1.25)   # colour already matched: keep the brightness
        _VIG[key] = m[..., None]
    return _VIG[key]

_ROWS = ThreadPoolExecutor(4)
def grade(bgr):
    """Every pixel is graded by itself, so the frame is worked out in bands on several cores."""
    lk = look_now()
    if lk in MIXER_LOOKS: return look_mixer(bgr.astype(np.float32) / 255., lk, _LOOK_T[1])
    con, sat, gains, lift, tint = LOOKS.get(lk, LOOKS["warm"])
    h, w = bgr.shape[:2]; out = np.empty((h, w, 3), np.float32)
    vig = vignette_map(h, w) if (plan.get("vignette") or {}).get("shape") != "tunnel" else None
    def band(y0, y1):
        f = bgr[y0:y1].astype(np.float32) / 255.
        f = f * (1 - abs(lift) * 2) + max(lift, 0)
        if lift < 0: f = np.clip(f + lift, 0, 1)
        f = np.clip((f - .5) * con + .5, 0, 1)
        lum0 = f.mean(2, keepdims=True); sh = np.clip(1 - lum0 * 1.6, 0, 1)
        f = f + sh * np.array(tint, np.float32)
        f = f * np.array(gains, np.float32)
        lum = f.mean(2, keepdims=True); f = lum + (f - lum) * sat
        if vig is not None: f = f * vig[y0:y1]
        out[y0:y1] = np.clip(f, 0, 1)
    edges = [h * i // 8 for i in range(9)]
    list(_ROWS.map(band, edges, edges[1:]))
    return out

_PAPER = {}
def paper_canvas(h, w):
    if "c" not in _PAPER:
        col = (plan.get("layout") or {}).get("paper", "#f4ebe3").lstrip("#")
        rgb = np.array([int(col[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
        noise = cv2.GaussianBlur(np.random.default_rng(3).normal(0, 1, (h, w)).astype(np.float32), (0, 0), 1.2) * 0.012
        _PAPER["c"] = np.clip(np.ones((h, w, 3), np.float32) * rgb + noise[..., None], 0, 1)
    return _PAPER["c"].copy()

def _segs():
    L = dict(plan.get("layout") or {}); out = []
    for sg in plan.get("layout_segments", []): d = dict(L); d.update(sg); out.append(d)
    return L, out

def _card_pose(L):
    side = L.get("side", "right")
    dx = {"right": .74, "left": .27, "center": .5}.get(side, .5); dr = {"right": 4, "left": -4, "center": -1.5}.get(side, 0)
    return np.array([L.get("x", dx), L.get("y", .45), L.get("rot", dr)], np.float32)

def layout_at(t):
    """Current layout plus a pose that glides (0.5 s) from the previous segment's pose - deterministic in t."""
    L, segs = _segs(); cur = None; prev = None
    for i, sg in enumerate(segs):
        if sg["t0"] <= t < sg["t1"]: cur = sg; prev = segs[i - 1] if i else None
    if not cur: return L, _card_pose(L)
    pose = _card_pose(cur)
    if prev is not None:
        k = min(1.0, max(0.0, (t - cur["t0"]) / .5)); k = 1 - (1 - k) ** 3
        pose = _card_pose(prev) + (pose - _card_pose(prev)) * k
    return cur, pose

_prev_card = {}
def photo_card(g, t):
    """Notebook layout: footage as a rounded, tilted photo card on paper."""
    h, w = g.shape[:2]; L, cur = layout_at(t); canvas = paper_canvas(h, w)
    cw = int(w * L.get("w", .40)); ch = int(cw * L.get("aspect", 1.25))
    src_h, src_w = g.shape[:2]; crop_h = int(src_w * L.get("aspect", 1.25)); y0 = int(src_h * L.get("crop_top", .12))
    crop = g[y0:y0 + crop_h] if y0 + crop_h <= src_h else g[-crop_h:]
    card = cv2.resize(crop, (cw, ch), interpolation=cv2.INTER_AREA)
    cur = np.array([cur[0] * w, cur[1] * h, cur[2]], np.float32)
    r = int(cw * .07); mask = np.zeros((ch, cw), np.float32)
    cv2.rectangle(mask, (r, 0), (cw - r, ch), 1, -1); cv2.rectangle(mask, (0, r), (cw, ch - r), 1, -1)
    for cx, cy in ((r, r), (cw - r, r), (r, ch - r), (cw - r, ch - r)): cv2.circle(mask, (cx, cy), r, 1, -1, cv2.LINE_AA)
    M = cv2.getRotationMatrix2D((cw / 2, ch / 2), -float(cur[2]), 1.0); M[0, 2] += cur[0] - cw / 2; M[1, 2] += cur[1] - ch / 2
    wc = cv2.warpAffine(card, M, (w, h), flags=cv2.INTER_LINEAR); wm = cv2.warpAffine(mask, M, (w, h), flags=cv2.INTER_LINEAR)[..., None]
    sh = cv2.GaussianBlur(np.roll(np.roll(wm[..., 0], 18, 0), 6, 1), (0, 0), 16)[..., None] * .35
    canvas = canvas * (1 - sh)
    return canvas * (1 - wm) + wc * wm

_RRM = {}
def _rounded(cw, ch, r):
    key = (cw, ch, r)
    if key not in _RRM:
        m = np.zeros((ch, cw), np.float32)
        cv2.rectangle(m, (r, 0), (cw - r, ch), 1, -1); cv2.rectangle(m, (0, r), (cw, ch - r), 1, -1)
        for cx, cy in ((r, r), (cw - r, r), (r, ch - r), (cw - r, ch - r)): cv2.circle(m, (cx, cy), r, 1, -1, cv2.LINE_AA)
        _RRM[key] = m[..., None]
    return _RRM[key]

_WIN = {}
_TEX = {}
def _texture(kind, h, w):
    """Multiplicative grain for flat backdrops: 'felt' (soft fibres) or 'paper' (fine tooth). Cached per size."""
    key = (kind, h, w)
    if key not in _TEX:
        rng = np.random.default_rng(7)
        lo = cv2.resize(cv2.GaussianBlur(rng.normal(0, 1, (h // 16, w // 16)).astype(np.float32), (0, 0), 1.2), (w, h))
        hi = rng.normal(0, 1, (h // 2, w // 2)).astype(np.float32)
        if kind == "felt": hi = cv2.resize(cv2.GaussianBlur(hi, (0, 0), .8), (w, h)); m = 1 + .05 * lo + .09 * hi
        else: hi = cv2.resize(hi, (w, h)); m = 1 + .025 * lo + .035 * hi
        _TEX[key] = np.clip(m, .75, 1.25)[..., None].astype(np.float32)
    return _TEX[key]

_WRAP = {}
def _wrap_sheet(h, w):
    """Crinkled clear-film sheet (highlight map) used by the 'film_wrap' transition."""
    if (h, w) not in _WRAP:
        rng = np.random.default_rng(11); sh, sw = h // 4, w // 4
        n = cv2.GaussianBlur(rng.normal(0, 1, (sh, sw)).astype(np.float32), (0, 0), 6)
        n2 = cv2.GaussianBlur(rng.normal(0, 1, (sh, sw)).astype(np.float32), (0, 0), 2.2)
        ridge = np.abs(np.sin(n * 9 + n2 * 3)); ridge = np.clip((ridge - .82) / .18, 0, 1) ** 2
        sheen = np.clip(n * .5 + .5, 0, 1) * .35
        _WRAP[(h, w)] = cv2.resize(ridge * .9 + sheen, (w, h))[..., None].astype(np.float32)
    return _WRAP[(h, w)]

def shrink_at(g, t, mk=None, footage=None):
    """The speaker as a small element over full-screen graphics (graphics come from 'back' overlays and are drawn UNDER it).
    plan.shrink: [{t0, t1, scale: .62, x: .5, y: .40, radius: 36, bg: '#0b0b12', ease: .45,
                   shape: 'rect' | 'circle' | 'cutout', border: '#ffffff', border_w: 8, crop_y: .10}]
      rect   - rounded window (scale = fraction of the frame)
      circle - round portrait of the face area (scale = diameter as a fraction of the frame width)
      cutout - just the person (background removed), scaled and placed at x, y (y = centre of the figure).
    over_footage: true -> the canvas is the b-roll playing at that moment instead of the flat colour (presenter
      cut-out in a corner over the footage, Infotainment style)."""
    _WIN.clear()
    for f in plan.get("shrink", []):
        if not (f["t0"] <= t <= f["t1"]): continue
        e = f.get("ease", .45); ei, eo_ = f.get("ease_in", e), f.get("ease_out", e)
        k = min(1, (t - f["t0"]) / ei if ei > 0 else 1, (f["t1"] - t) / eo_ if eo_ > 0 else 1); k = max(0, k); k = 1 - (1 - k) ** 3
        h, w = g.shape[:2]; shape = f.get("shape", "rect")
        col = f.get("bg", "#0b0b12").lstrip("#"); rgb = np.array([int(col[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        canvas = np.ones((h, w, 3), np.float32) * rgb * (1.12 - .2 * yy)
        if f.get("texture"): canvas = canvas * _texture(f["texture"], h, w)      # felt / paper grain on the flat colour
        if f.get("glow"):                                                      # spotlight: a warm glow behind the head
            gc = f["glow"].lstrip("#"); grgb = np.array([int(gc[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
            xx = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
            gx, gy, gr = f.get("glow_x", f.get("x", .5)), f.get("glow_y", .3), f.get("glow_size", .42)
            d2 = ((xx - gx) / gr) ** 2 + ((yy - gy) * h / w / gr) ** 2
            canvas = canvas + grgb * (f.get("glow_strength", .85) * np.exp(-d2 * 1.6))
        if f.get("over_footage") and footage is not None: canvas = footage      # presenter cut-out over the b-roll
        cx = w / 2 + (f.get("x", .5) * w - w / 2) * k
        cy = h / 2 + (f.get("y", .40) * h - h / 2) * k
        if shape == "circle":
            d_full = w; d = int(w * (1 - (1 - f.get("scale", .42)) * k)) // 2 * 2
            y0c = int(h * f.get("crop_y", .12)); sq = g[y0c:y0c + w] if y0c + w <= h else g[-w:]
            card = cv2.resize(sq, (d, d), interpolation=cv2.INTER_AREA); cw = ch = d
            m = np.zeros((d, d), np.float32); cv2.circle(m, (d // 2, d // 2), d // 2 - 1, 1, -1, cv2.LINE_AA); m = m[..., None]
        elif shape == "cutout" and mk is not None:
            sc = 1 - (1 - f.get("scale", .55)) * k; cw, ch = int(w * sc) // 2 * 2, int(h * sc) // 2 * 2
            card = cv2.resize(subject_grade(g), (cw, ch), interpolation=cv2.INTER_AREA)
            m = cv2.resize(mk[..., 0] if mk.ndim == 3 else mk, (cw, ch), interpolation=cv2.INTER_AREA)[..., None]
        else:
            sc = 1 - (1 - f.get("scale", .62)) * k; cw, ch = int(w * sc) // 2 * 2, int(h * sc) // 2 * 2
            card = cv2.resize(g, (cw, ch), interpolation=cv2.INTER_AREA)
            m = _rounded(cw, ch, max(1, int(f.get("radius", 36) * k)))
        x0, y0 = int(cx - cw / 2), int(cy - ch / 2)
        if shape == "cutout": y0 = int(cy - ch / 2)
        full_c = np.zeros((h, w, 3), np.float32); full_m = np.zeros((h, w, 1), np.float32)
        ys, ye = max(0, y0), min(h, y0 + ch); xs, xe = max(0, x0), min(w, x0 + cw)
        if ye > ys and xe > xs:
            full_c[ys:ye, xs:xe] = card[ys - y0:ye - y0, xs - x0:xe - x0]; full_m[ys:ye, xs:xe] = m[ys - y0:ye - y0, xs - x0:xe - x0]
        if f.get("border"):                                    # a cut-out with a border = die-cut sticker
            bc_ = f["border"].lstrip("#"); brgb = np.array([int(bc_[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
            bw = int(f.get("border_w", 8) * k)
            if bw > 0:
                dil = cv2.dilate(full_m[..., 0], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * bw + 1, 2 * bw + 1)))[..., None]
                ring = np.clip(dil - full_m, 0, 1)
                full_c = full_c * (1 - ring) + brgb * ring; full_m = np.maximum(full_m, dil)
        sh = cv2.GaussianBlur(np.roll(full_m[..., 0], 22, 0), (0, 0), 26)[..., None] * (.45 if shape != "cutout" else .3)
        _WIN.update(c=full_c, m=full_m, sh=sh)
        return canvas
    return None

def background(g, mk):
    d = plan.get("bg_dim", 0)
    if not d and not plan.get("bg_tint"): return g
    inv = np.clip(1 - mk * 1.4, 0, 1); sg = plan.get("bg_blur", 4)       # blur only background pixels (no subject halo)
    b = cv2.GaussianBlur(g * inv, (0, 0), sg) / (cv2.GaussianBlur(inv, (0, 0), sg)[..., None] + 1e-4)
    lum = b.mean(2, keepdims=True); b = lum + (b - lum) * 0.45            # desaturate
    b = b * (1 - d); b[..., 0] *= 1.10; b[..., 2] *= 0.92                   # darker + cooler (BGR)
    tint = plan.get("bg_tint")
    if tint:                                                                 # recolour the room (e.g. a wine-red studio)
        col = tint["color"].lstrip("#"); rgb = np.array([int(col[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
        lum = b.mean(2, keepdims=True); st = tint.get("strength", .7)
        b = b * (1 - st) + np.clip(lum * 2.2, 0, 1.4) * rgb * st
    return np.clip(b, 0, 1)

def subject_grade(g):
    if not plan.get("bg_dim"): return g
    x = np.clip(g * 1.04, 0, 1); x = x * x * (3 - 2 * x) * 0.35 + x * 0.65    # gentle S-curve for punch
    x[..., 2] *= 1.03; x[..., 0] *= 0.97                                     # warm skin
    return np.clip(x, 0, 1)

def zoom_at(t):
    z = 1.0
    for p in plan.get("punch", []):
        if p["t0"] <= t <= p["t1"]:
            k = min(1, (t - p["t0"]) / max(1e-3, p.get("ease", 0.12)))  # fast punch in (ease 0 = hard cut zoom), hold
            if p.get("drift"): k = k + p["drift"] * (t - p["t0"])   # slow push while held
            z = max(z, 1 + (p.get("scale", 1.07) - 1) * k)
    return z

def camera_at(t):
    """Talking-head camera: the shot is never still. plan.camera = {
      framings: [{t, z}]   hard switches between wide (1.0) and tight (~1.2) crops, e.g. on sentence starts,
      drift: .04          slow push-in across each framing (alternates in / out),
      sway: 7             handheld drift in px,
      whips: [t]          fast zoom-in hit (with blur) on a moment}.  Returns (zoom, dx, dy)."""
    cam = plan.get("camera")
    if not cam: return 1.0, 0.0, 0.0
    fr = sorted(cam.get("framings", []), key=lambda f: f["t"]); z0, ta, tb, idx = 1.0, 0.0, dur, 0
    for i, f in enumerate(fr):
        if f["t"] <= t: z0, ta, idx = f.get("z", 1.0), f["t"], i
    for f in fr:
        if f["t"] > t: tb = f["t"]; break
    k = (t - ta) / max(.5, tb - ta); dr = cam.get("drift", .04)
    z = z0 * (1 + dr * (k if idx % 2 == 0 else (1 - k)))
    for w in cam.get("whips", []):
        q = t - w
        if -.12 <= q < .22: z *= 1 + .16 * (1 - abs(q - .02) / .2) ** 2 if abs(q - .02) < .2 else 1
    sw = cam.get("sway", 7)
    dx = sw * (np.sin(t * .83) + .45 * np.sin(t * 2.07 + 1.3)); dy = sw * .7 * (np.sin(t * .61 + .7) + .4 * np.sin(t * 1.73))
    return z, dx, dy

def fx_footage(g, t):
    """Black & white on the footage only, so stickers and captions keep their colour on top."""
    for f in plan.get("fx", []):
        if f.get("type") == "bw" and f.get("layer", "footage") == "footage" and f["t0"] <= t <= f.get("t1", f["t0"] + .12):
            lum = (g * np.array([.114, .587, .299], np.float32)).sum(2, keepdims=True)
            lum = np.clip((lum - .5) * f.get("contrast", 1.25) + .5, 0, 1); ramp = min(1, (t - f["t0"]) / .06)
            g = g * (1 - ramp) + lum * ramp
    return g

def fx_post(comp, t, fi):
    """Gen Z finishing fx: white flash frames, black & white 'sad' moments, RGB split hits."""
    for index, f in enumerate(plan.get("fx", [])):
        a, b, ty = f["t0"], f.get("t1", f["t0"] + .12), f.get("type", "flash")
        if not (a <= t <= b): continue
        k = (t - a) / max(.001, b - a)
        if ty == "flash":
            before = comp
            comp = comp + (1 - comp) * f.get("strength", .85) * (1 - k) ** 2
            visibility.observe("fx", index, fi, before, comp)
        elif ty == "pulse": comp = transform(comp, 1 + f.get("strength", .05) * (1 - k) ** 2, .5)   # zoom kick on the beat
        elif ty == "bw" and f.get("layer") == "all":
            lum = (comp * np.array([.114, .587, .299], np.float32)).sum(2, keepdims=True)
            lum = np.clip((lum - .5) * f.get("contrast", 1.25) + .5, 0, 1); ramp = min(1, (t - a) / .06)
            comp = comp * (1 - ramp) + lum * ramp
        elif ty == "rgb": comp = glitch(comp, f.get("strength", .6) * (1 - k * .5), fi)
        elif ty == "invert": comp = 1 - comp
        elif ty == "dim": comp = comp * (1 - f.get("strength", .36))
        elif ty == "blinds":                                                     # vertical blinds wipe
            cov = np.sin(np.pi * k); n = f.get("stripes", 34); sw = comp.shape[1] / n
            xs = (np.arange(comp.shape[1]) % sw) / sw
            col = np.array([1, 1, 1] if f.get("color", "white") == "white" else [0, 0, 0], np.float32)
            on = (xs < cov)[None, :, None]
            comp = np.where(on, col, comp * (1 - .25 * cov))
    if plan.get("transition_style") == "flash":
        for bd in boundaries():
            q = t - bd
            if 0 <= q < .1: comp = comp + (1 - comp) * .7 * (1 - q / .1) ** 2
    return np.clip(comp, 0, 1)

def glitch(comp, s, fi):
    """RGB split + a few torn horizontal slices. s = strength 0..1."""
    if s < .02: return comp
    w = comp.shape[1]; out = comp.copy()
    out[..., 2] = np.roll(comp[..., 2], int(32 * s * w / 1080), 1)                  # red right
    out[..., 0] = np.roll(comp[..., 0], -int(26 * s * w / 1080), 1)                 # blue left
    rng = np.random.default_rng(fi)
    for _ in range(int(2 + 5 * s)):
        y = int(rng.integers(0, comp.shape[0] - 40)); hgt = int(rng.integers(8, 60))
        out[y:y + hgt] = np.roll(out[y:y + hgt], int(rng.integers(-70, 70) * s), 1)
    return out

def shake_at(t):
    dx = dy = 0.0
    for sk in plan.get("shake", []):
        q = t - sk["t"]
        if 0 <= q < 0.4:
            a = sk.get("amp", 14) * np.exp(-q * 9)
            dx += a * np.sin(q * 95); dy += a * np.cos(q * 77)
    return dx, dy

def transform(img, z, cy=0.38, dx=0.0, dy=0.0):
    if z == 1.0 and dx == 0 and dy == 0: return img
    h, w = img.shape[:2]; M = cv2.getRotationMatrix2D((w / 2, h * cy), 0, z); M[0, 2] += dx; M[1, 2] += dy
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

def boundaries():
    return [b for c in plan.get("cards", []) + plan.get("broll", []) for b in (c["t0"], c["t1"])]

# ---------- the user's own stock footage / photos (b-roll) ----------
_BR = {}
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
def _cover(img, w, h):
    ih, iw = img.shape[:2]; s = max(w / iw, h / ih); r = cv2.resize(img, (int(iw * s + .5), int(ih * s + .5)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    y0, x0 = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2; return r[y0:y0 + h, x0:x0 + w]
def _broll_frame(i, b, t, w, h):
    """Frame of b-roll entry i at time t, cover-fitted to w x h with a slow push (BGR uint8), or None."""
    src = b["src"]; st = _BR.setdefault(i, {})
    k = (t - b["t0"]) / max(.01, b["t1"] - b["t0"])
    if src.lower().endswith(IMG_EXT):
        if "img" not in st: st["img"] = cv2.imread(src)
        if st["img"] is None: return None
        fr = st["img"]
    else:
        if "cap" not in st: st["cap"] = cv2.VideoCapture(src); st["fps"] = st["cap"].get(5) or 30; st["n"] = int(st["cap"].get(7)) or 1; st["last"] = -9
        el = t - b["t0"]
        if b.get("ramp"):                                                    # speed ramp: fast -> slow-mo -> fast
            L = max(.01, b["t1"] - b["t0"]); a = b.get("ramp_amount", .6); el = L * (k + a * np.sin(2 * np.pi * k) / (2 * np.pi))
        fi_ = int((b.get("start", 0) + el * b.get("speed", 1)) * st["fps"]) % st["n"]
        if fi_ != st["last"] + 1: st["cap"].set(cv2.CAP_PROP_POS_FRAMES, fi_)
        ok, fr = st["cap"].read(); st["last"] = fi_
        if not ok: return None
    fr = _cover(fr, w, h); z = 1 + (b.get("zoom", 1.08) - 1) * k       # slow Ken Burns push
    return transform(fr, z, .5, b.get("pan", 0) * k * 60, 0)

def broll_at(t):
    """(frame BGR 1080x1920 uint8, spec) of the full-screen b-roll covering time t, or (None, None)."""
    for i, b in enumerate(plan.get("broll", [])):
        if b.get("area") == "top" or not (b["t0"] <= t < b["t1"]): continue
        fr = _broll_frame(i, b, t, W, H)
        return (fr, b) if fr is not None else (None, None)
    return None, None

# ---------- split screen: speaker on the bottom half, b-roll / graphics / text on the top half ----------
SPLIT_H = H // 2
_SP = {"c": None}
def split_compose(g, fr, t, fi):
    """plan.split = {t0: when the split starts (before it: full-screen speaker hook), t1, zoom: 1.0, top_bg: '#0b0b0d',
    seam: '#000000'}.  Top-half media: plan.broll entries with area:'top' (+ enter: 'cut'|'slide'|'zoom').  Returns the
    graded frame, or None when the split is off at time t."""
    sp = plan.get("split")
    if not sp: return None
    t0, t1 = sp.get("t0", 0), sp.get("t1", 1e9)
    if not (t0 <= t < t1): return None
    h, w = g.shape[:2]
    # bottom: the speaker, cropped to the face and shoulders, kept centred on the face
    fb = face_box(fr, fi); sz = sp.get("zoom", 1.0)
    cw, ch = int(w / sz), int(SPLIT_H / sz)
    cx, cy = (fb[0] + fb[2] / 2, fb[1] + fb[3] * .62) if fb else (w / 2, h * .40)
    tgt = np.array([cx, cy], np.float32); _SP["c"] = tgt if _SP["c"] is None else _SP["c"] * .85 + tgt * .15
    x0 = int(np.clip(_SP["c"][0] - cw / 2, 0, w - cw)); y0 = int(np.clip(_SP["c"][1] - ch / 2, 0, h - ch))
    bottom = cv2.resize(g[y0:y0 + ch, x0:x0 + cw], (w, h - SPLIT_H), interpolation=cv2.INTER_AREA if sz <= 1 else cv2.INTER_LINEAR)
    # top: b-roll for this moment, else the panel colour (graphics and text are drawn on it by the html layers)
    col = sp.get("top_bg", "#0b0b0d").lstrip("#"); rgb = np.array([int(col[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
    top = np.ones((SPLIT_H, w, 3), np.float32) * rgb
    for i, b in enumerate(plan.get("broll", [])):
        if b.get("area") != "top" or not (b["t0"] <= t < b["t1"]): continue
        bf = _broll_frame(i, b, t, w, SPLIT_H)
        if bf is None: break
        bf = grade(bf); k = (t - b["t0"]) / .3; e = 1 - (1 - min(1, max(0, k))) ** 3; en = b.get("enter", sp.get("enter", "slide"))
        if en == "slide" and e < 1:
            off = int((1 - e) * SPLIT_H); top[off:] = bf[:SPLIT_H - off]
        elif en == "zoom" and e < 1:
            top = top * (1 - e) + transform(bf, 1.15 - .15 * e, .5) * e
        else: top = bf
        break
    out = np.concatenate([top, bottom], 0)
    seam = sp.get("seam", "#000000").lstrip("#"); sc = np.array([int(seam[i:i + 2], 16) for i in (4, 2, 0)], np.float32) / 255.
    out[SPLIT_H - 3:SPLIT_H + 3] = sc
    shade = np.linspace(.35, 0, 40, dtype=np.float32)[:, None, None]; out[SPLIT_H + 3:SPLIT_H + 43] *= (1 - shade)
    k = (t - t0) / .3                                                      # the top panel slides down over the hook shot
    if t0 > 0.05 and k < 1:
        e = 1 - (1 - max(0, k)) ** 3; off = int(e * SPLIT_H); hook = g.copy()
        if off > 0: hook[:off] = out[SPLIT_H - off:SPLIT_H]; hook[max(0, off - 3):off + 3] = sc
        out = hook
    return out

# ---------- podcast edit: split panels, hip-hop transitions ----------
def _cell_speaker(g, fr, fi, cw, ch):
    fb = face_box(fr, fi); h, w = g.shape[:2]
    s = min(w / cw, h / ch) * .92; sw, sh = int(cw * s), int(ch * s)
    cx, cy = (fb[0] + fb[2] / 2, fb[1] + fb[3] * .55) if fb else (w / 2, h * .38)
    x0 = int(np.clip(cx - sw / 2, 0, w - sw)); y0 = int(np.clip(cy - sh / 2, 0, h - sh))
    return cv2.resize(g[y0:y0 + sh, x0:x0 + sw], (cw, ch), interpolation=cv2.INTER_AREA)

_PANEL = {}
def panels_at(g, fr, t, fi):
    """plan.panels = [{t0, t1, layout: '2v'|'2h'|'3v'|'3h', cells: [{src: 'speaker' | media path, start, zoom}],
    gap: 10, stagger: .12, enter: 'slide'|'snap'}]: the frame becomes 2-3 panels that snap in one after another."""
    for pi, P in enumerate(plan.get("panels", [])):
        if not (P["t0"] <= t < P["t1"]): continue
        h, w = g.shape[:2]; lay = P.get("layout", "2v"); n = 3 if lay.startswith("3") else 2; gap = P.get("gap", 10)
        vert = lay.endswith("v")
        out = cv2.GaussianBlur(cv2.resize(g, (w // 8, h // 8)), (0, 0), 3); out = cv2.resize(out, (w, h)) * .35   # dark blur behind empty slots
        for ci, cell in enumerate((P.get("cells") or [{"src": "speaker"}] * n)[:n]):
            if vert: ch = (h - gap * (n - 1)) // n; cw = w; x, y = 0, ci * (ch + gap)
            else: cw = (w - gap * (n - 1)) // n; ch = h; x, y = ci * (cw + gap), 0
            if cell.get("src", "speaker") == "speaker": im = _cell_speaker(g, fr, fi, cw, ch)
            else:
                spec = {**cell, "t0": P["t0"], "t1": P["t1"]}
                bf = _broll_frame(("panel", pi, ci), spec, t, cw, ch); im = grade(bf) if bf is not None else np.zeros((ch, cw, 3), np.float32)
            k = 1.0 if ci == 0 else (t - P["t0"] - ci * P.get("stagger", .12)) / .22          # first panel is there on the cut
            if k <= 0: continue
            e = 1 - (1 - min(1, k)) ** 3
            if P.get("enter", "slide") == "slide" and e < 1:                      # slide in from alternate sides
                off = int((1 - e) * (cw if vert else ch)) * (1 if ci % 2 else -1); sh_ = np.zeros_like(im)
                if vert:
                    if off > 0: sh_[:, off:] = im[:, :cw - off]
                    else: sh_[:, :cw + off] = im[:, -off:]
                else:
                    if off > 0: sh_[off:] = im[:ch - off]
                    else: sh_[:ch + off] = im[-off:]
                im = sh_
            out[y:y + ch, x:x + cw] = im
        return out
    return None

def _radial(img, z, s):
    if s < .05: return transform(img, z) if z != 1 else img
    acc = np.zeros_like(img)
    for i in range(4): acc += transform(img, z * (1 + i * .025 * s), .5)
    return acc / 4

_LK = {"cap": None, "cache": {}}
def other_frame(time):
    """A graded picture of the edit at another moment (the other side of a cut, grid tiles, insets)."""
    fi = max(0, int(round(time * FPS)))
    if fi not in _LK["cache"]:
        if _LK["cap"] is None: _LK["cap"] = cv2.VideoCapture(src)
        _LK["cap"].set(cv2.CAP_PROP_POS_FRAMES, fi); ok, im = _LK["cap"].read()
        if not ok: return None
        keep = _LOOK_T[:]; _LOOK_T[0] = fi / FPS
        g = grade(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)); _LOOK_T[:] = keep
        if len(_LK["cache"]) > 24: _LK["cache"].clear()
        _LK["cache"][fi] = g
    return _LK["cache"][fi]

SCHEDULE = schedule(plan, round(dur * FPS), FPS)
visibility = Visibility(plan)
_TRS = {}
def mixer_transition(comp, t, tr, q, mk, fi):
    """Style Mixer transitions. q = (t - cut) / dur. Most run after the cut (0 <= q <= 1); spin_blend spans both sides."""
    ty = tr["type"]; h, w = comp.shape[:2]; key = (ty, tr["t"])
    if ty in ("dissolve", "mask", "blend"):                       # read from the reel: a mix or a reveal across the cut
        d_ = tr.get("dur", MIX_DUR[ty]); u = (q + 1) / 2; u = u * u * (3 - 2 * u)
        other = other_frame(t + d_) if q < 0 else other_frame(t - d_)   # the other shot keeps moving, time-shifted
        if other is None: return comp
        A, B = (comp, other) if q < 0 else (other, comp)
        if ty == "mask":                                          # the new shot is revealed from one side (or the centre)
            yy, xx = _grid(h, w); dr = tr.get("dir", "from_left"); e = .18
            ramp = {"from_left": xx, "from_right": -xx, "from_top": yy, "from_bottom": -yy}.get(dr)
            if ramp is None: ramp = np.sqrt(xx * xx + yy * yy) / 1.42 * 2 - 1           # iris: centre first
            m = np.clip((u * (2 + 2 * e) - 1 - e - ramp) / (2 * e) + .5, 0, 1)[..., None]
            return A * (1 - m) + B * m
        out = A * (1 - u) + B * u
        if ty == "blend":                                         # a soft stylised move: tiny push and a touch of blur
            qq = np.sin(np.pi * u); out = transform(out, 1 + .05 * qq, .5)
            if qq > .2: out = cv2.GaussianBlur(out, (0, 0), 1 + 3 * qq * w / 1080)
        return out
    if ty == "dip":                                               # dip to black and back
        return comp * min(1.0, abs(q)) ** 1.5
    if ty == "spin_blend":                                        # Director's Cut: curved rotating blend between two shots
        u = (q + 1) / 2; qq = np.sin(np.pi * u)
        other = other_frame(tr["t"] + .02 if q < 0 else tr["t"] - 1 / FPS)
        if other is None: return comp
        yy, xx = _grid(h, w); m = np.clip(.5 + ((u - .5) * 3.25 - .66 * yy + .36 * xx ** 2 - .18 * xx) * 1.35, 0, 1)[..., None]
        f = comp * (1 - m) + other * m if q < 0 else comp * m + other * (1 - m)
        sw, sh = w // 2, h // 2; sm = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA); acc = np.zeros_like(sm)
        for r in np.linspace(-1, 1, 17):
            M = cv2.getRotationMatrix2D((sw * .48, sh * .5), float((r * 10 + 4) * qq), float(1 + qq * (.17 + .06 * r))); M[1, 2] += r * qq * 26 * sw / 720
            acc += cv2.warpAffine(sm, M, (sw, sh), borderMode=cv2.BORDER_REFLECT)
        acc /= 17
        if qq > .05: acc = cv2.GaussianBlur(acc, (0, 0), .8 + qq * 6 * sw / 720)
        return cv2.resize(acc, (w, h), interpolation=cv2.INTER_LINEAR)
    if q < 0 or q > 1: return comp
    if ty == "cutout_pop":                                        # Digicam Recap: cream, red + mono cut-out, outline on the last shot
        if key not in _TRS:
            m0 = mk if mk is not None else np.zeros((h, w, 1), np.float32)
            _TRS[key] = (comp.copy(), m0.copy())
        first, m0 = _TRS[key]
        if m0.mean() < .01: return comp + (1 - comp) * .85 * (1 - q) ** 2          # nobody to cut out: flash instead
        ph = min(3, int(q * 4))
        if ph == 0: bg = np.full_like(comp, 0); bg[:] = np.array([231, 245, 254], np.float32) / 255; fg = first
        elif ph == 1:
            bg = np.full_like(comp, 0); bg[:] = np.array([19, 20, 221], np.float32) / 255
            fg = np.repeat((first * np.array([.114, .587, .299], np.float32)).sum(2, keepdims=True), 3, 2)
        else:
            prev = other_frame(tr["t"] - 1 / FPS); bg = cv2.GaussianBlur(prev if prev is not None else comp, (31, 31), 9) * .55
            ring = cv2.dilate((m0[..., 0] > .5).astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
            bg[ring] = np.array([227, 243, 253], np.float32) / 255; fg = first
        return bg * (1 - m0) + fg * m0
    if ty == "streak":                                            # Director's Cut: warm sideways light smear
        M = np.float32([[1, 0, (190 - 380 * q) * w / 720], [0, 1, 0]])
        g = cv2.blur(cv2.warpAffine(comp, M, (w, h), borderMode=cv2.BORDER_REFLECT), (int(25 * w / 720) | 1, int(201 * w / 720) | 1))
        return np.clip(g * np.array([.21, .57, 1.16], np.float32) * (.34 + .86 * np.sin(q * np.pi) ** 2), 0, 1)
    if ty == "dark_wipe":                                         # Director's Cut: reveal from black, left to right
        yy, xx = _grid(h, w); return comp * np.clip((q * 2.65 - .95 - xx) * 2, 0, 1)[..., None]
    if ty == "light_sweep":                                       # STRIDE: a band of light reveals the shot
        yy, xx = _grid(h, w); dd = xx - (-.9 + 1.64 * q + .12 * np.sin(4 * yy + .6) + .11 * yy)
        out = comp * (.047 + 1.92 * np.exp(-dd * dd / .023) + .26 * np.exp(-dd * dd / .21))[..., None] + np.exp(-dd * dd / .058)[..., None] * np.array([5, 25, 55], np.float32) / 255
        return np.clip(out * min(1, q * tr.get("dur", 1.2) * FPS / 6), 0, 1)
    if ty == "nest":                                              # Nested Photo Loop: the last shot sits inside this one, zoom out
        prev = other_frame(tr["t"] - 1 / FPS)
        if prev is None: return comp
        x, y, z = tr.get("x", .5), tr.get("y", .5), float(tr.get("size", .3))
        iw, ih = int(w * z), int(h * z); l = int(np.clip(x * w - iw / 2, 0, w - iw)); tp = int(np.clip(y * h - ih / 2, 0, h - ih))
        f = comp.copy(); f[tp:tp + ih, l:l + iw] = cv2.resize(prev, (iw, ih), interpolation=cv2.INTER_AREA)
        e = q * q * (3 - 2 * q); S = (1 / z) ** (1 - e) * (1 + .03 * (1 - e)); cx, cy = l + iw / 2, tp + ih / 2
        M = np.float32([[S, 0, w / 2 - S * cx + (cx - w / 2) * e], [0, S, h / 2 - S * cy + (cy - h / 2) * e]])
        return cv2.warpAffine(f, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    if ty == "portal":                                            # Photo Portal: the last shot flies into a surface of this one
        prev = other_frame(tr["t"] - 1 / FPS)
        if prev is None: return comp
        ez = lambda x: (lambda y: y * y * (3 - 2 * y))(min(1, max(0, x)))
        quad = np.float32(tr.get("quad") or [[.30, .33], [.71, .30], [.73, .61], [.28, .65]]) * np.float32([w, h])
        full = np.float32([[0, 0], [w, 0], [w, h], [0, h]]); cen = quad.mean(0)
        Z = float(tr.get("zoom", min(4.0, w / max(1, float(np.ptp(quad[:, 0])))))); e = ez(q); z = Z ** (1 - e)
        off = np.clip(np.array([w / 2, h / 2]) - cen * z, np.array([w, h]) * (1 - z), 0)
        bg = cv2.warpAffine(comp, np.float32([[z, 0, off[0]], [0, z, off[1]]]), (w, h), borderMode=cv2.BORDER_REPLICATE)
        st = ez(q * 1.7); pts = (full * (1 - st) + (quad * z + off) * st).astype(np.float32)
        fg = cv2.warpPerspective(prev, cv2.getPerspectiveTransform(full, pts), (w, h), borderMode=cv2.BORDER_REPLICATE)
        m = np.zeros((h, w), np.float32); cv2.fillPoly(m, [np.int32(pts)], 1.0); m = cv2.GaussianBlur(m, (11, 11), 2.4)
        a = (m * (1 - ez((q - .6) / .4)))[..., None]
        return fg * a + bg * (1 - a)
    if ty == "punch_in":                                          # Digicam Recap: a hard zoom that settles in 3 frames
        return transform(comp, 1 + .24 * (1 - q) ** 2, .5)
    if ty == "freeze_flash":                                      # hold the first frame with a white hit and a small punch
        if key not in _TRS: _TRS[key] = (comp.copy(), None)
        f = transform(_TRS[key][0], 1 + .06 * (1 - q), .5)
        return np.clip(f + (1 - f) * .8 * (1 - q) ** 3, 0, 1)
    return comp

def transitions_post(comp, t, mk=None, fi=0):
    out = transition_effects(comp,t,mk,fi)
    if STILLS and os.environ.get("CUTTOEDIT_MEASURE_TRANSITIONS") == "1":
        delta = np.abs(out-comp).max(axis=2)
        transition_checks.append([t,float(delta.mean()),float((delta>.03).mean())])
    return out


def transition_effects(comp, t, mk=None, fi=0):
    """plan.transitions = [{t, type: 'whip_left'|'whip_right'|'zoom_in'|'zoom_out'|'spin'|'film_wrap'|Style Mixer types, dur}]."""
    for index, tr, window in SCHEDULE:
        if window is not None and not window.contains(fi):
            continue
        if tr.get("type") in MIX_DUR:
            d = tr.get("dur", MIX_DUR[tr["type"]])
            q = (fi-window.cut)/window.post if window else (t - tr["t"]) / d
            if -1 <= q <= 1 and (q >= 0 or REGISTRY[tr["type"]].timing == "symmetric"):
                before = comp
                comp = mixer_transition(comp, t, tr, q, mk, fi)
                adapted = tr["type"] == "cutout_pop" and _TRS[("cutout_pop", tr["t"])][1].mean() < .01
                visibility.observe("transitions", index, fi, before, comp, adapted)
            continue
        d = tr.get("dur", .14)
        q = (fi-window.cut)/window.post if window else (t - tr["t"]) / d
        if not (-1 <= q <= 1): continue
        before = comp
        ty = tr.get("type", "whip_left"); s = 1 - abs(q); h, w = comp.shape[:2]
        if ty == "flash":
            comp = comp+(1-comp)*s*min(1.,tr.get("strength",.8))
        elif ty.startswith("whip"):
            st = float(tr.get("strength", 1.0)); vert = ty in ("whip_up", "whip_down")
            sign = -1 if ty in ("whip_left", "whip_up") else 1; size = h if vert else w
            off = sign * st * (size * .5 * (1 + q) ** 2 if q < 0 else -size * .5 * (1 - q) ** 2)
            comp = np.roll(comp, int(off), 0 if vert else 1); comp = motion_blur(comp, min(1, s * 1.3 * st), vertical=vert)
        elif ty == "zoom_in":
            z = 1 + .55 * (1 + q) ** 2 if q < 0 else 1 + .55 * (1 - q) ** 2
            comp = _radial(comp, z, s)
        elif ty == "zoom_out":
            z = 1 - .22 * (1 + q) ** 2 if q < 0 else 1 + .4 * (1 - q) ** 2
            comp = _radial(comp, z, s)
        elif ty == "film_wrap":                                              # crinkled clear film sweeping across
            sheet = _wrap_sheet(h, w); p = (q + 1) / 2                         # 0..1 over the whole transition
            xx = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
            band = np.clip(1 - np.abs((xx - (p * 1.6 - .3)) / .38), 0, 1) ** 1.5
            sh_ = np.roll(sheet, int(p * w * .25), 1)
            comp = comp * (1 - .12 * band) + (1 - comp) * np.clip(sh_ * band * 1.1, 0, .85) + band * .05
        elif ty == "spin":
            a = 14 * (1 + q) ** 2 if q < 0 else -14 * (1 - q) ** 2
            M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1 + .25 * s); comp = cv2.warpAffine(comp, M, (w, h), borderMode=cv2.BORDER_REFLECT)
            comp = motion_blur(comp, s * .8)
        visibility.observe("transitions", index, fi, before, comp)
    return comp

def grid_at(g, t):
    """plan.grids = [{t0, t1, n: 3|2, times: [..]}]: Digicam contact sheet, tiles appear corners first, the live shot in the middle."""
    for gd in plan.get("grids", []):
        if not (gd["t0"] <= t < gd["t1"]): continue
        n = 3 if gd.get("n", 3) == 3 else 2; k = n * n; h, w = g.shape[:2]; tw, th = w // n, h // n
        times = list(gd.get("times") or [])
        if len(times) < k:
            span = max(dur, 1); times += [(span * (j + .5) / k + gd["t0"] * .37) % span for j in range(k - len(times))]
        live = 4 if n == 3 else 0; order = [0, 8, 2, 6, 4, 3, 5, 7, 1] if n == 3 else [0, 3, 2, 1]
        board = np.zeros_like(g); hold = (gd["t1"] - gd["t0"]) * .48
        for step, ix in enumerate(order):
            if t - gd["t0"] < step * hold / k: continue
            tile = g if ix == live else other_frame(times[ix])
            if tile is None: continue
            r, c = divmod(ix, n)
            board[r * th + 3:(r + 1) * th - 3, c * tw + 3:(c + 1) * tw - 3] = cv2.resize(tile, (tw - 6, th - 6), interpolation=cv2.INTER_AREA)
        return board
    return None

def band_frame(comp):
    """plan.frame = {aspect: 1.4343 | 1.3333, y: .5}: the picture as a band on black (Director's Cut, 4:3 looks)."""
    fr = plan.get("frame") or {}
    if not fr.get("aspect"): return comp
    h, w = comp.shape[:2]; bh = int(round(w / float(fr["aspect"]))) // 2 * 2
    y0 = int(np.clip(fr.get("y", .5) * h - bh / 2, 0, h - bh)); s0 = int(np.clip(fr.get("src_y", .5) * h - bh / 2, 0, h - bh))
    out = np.zeros_like(comp); out[y0:y0 + bh] = comp[s0:s0 + bh]
    return out

def whip_strength(t):
    s = 0.0
    for w in (plan.get("camera") or {}).get("whips", []):
        s = max(s, .55 * max(0, 1 - abs(t - w - .02) / .12))
    if plan.get("transition_style", "whip") not in ("whip", "paper"): return s
    for c in plan.get("cards", []):
        for b in (c["t0"], c["t1"]):
            s = max(s, max(0, 1 - abs(t - b) / 0.2))
    for b in plan.get("blur_pops", []):
        s = max(s, 0.6 * max(0, 1 - abs(t - b) / 0.12))
    return s

def motion_blur(img, s, vertical=False):
    if s < 0.05: return img
    k = int(9 + s * 120) | 1
    ker = np.zeros((k, k), np.float32)
    if vertical: ker[:, k // 2] = 1 / k
    else: ker[k // 2, :] = 1 / k
    out = cv2.filter2D(img, -1, ker)
    return transform(out, 1 + 0.06 * s)

dot = np.zeros((H, W), np.float32)
dot[7::14, 7::14] = 1; dot = cv2.GaussianBlur(dot, (0, 0), 1.0); dot = dot / dot.max() * float(plan.get("dot_grid", 0.10))      # 0 = leave the footage clean

# ---------- render ----------
cap = cv2.VideoCapture(src)
STILLS = [float(x) for x in os.environ.get("CUTTOEDIT_STILLS", "").split(",") if x.strip()]
start_f, end_f = int(round(T0 * FPS)), int(round(T1 * FPS))   # round, not floor: 13.3 s * 30 = 398.9999 -> 399 frames
if STILLS: os.makedirs(out, exist_ok=True)
cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
tmpv = out + ".video.mp4"
REUSE = os.environ.get("REUSE_VIDEO")
if REUSE:
    subprocess.run([FF, "-v", "error", "-y", "-i", REUSE, "-an", "-c:v", "copy", tmpv], check=True)
enc = None if (REUSE or STILLS) else subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
                        "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p", tmpv],
                       stdin=subprocess.PIPE)
prev_m = None
_FREEZE = {}
MASK_JS = plan.get("caption_style") in ("th", "pod") or any(c.get("style") in ("th", "pod") for c in plan.get("captions", [])) \
    or any(o.get("type") == "ring" for o in plan.get("overlays", [])) or plan.get("mask_js")
from contextlib import nullcontext
stack = plan.get("layer_stack")
gaming_camera = None
if plan.get("template") == "gaming-memes" and plan.get("gaming_direction"):
    from cuttoedit.engine.gaming_director import PanelMotion
    gaming_camera = PanelMotion(src, plan["gaming_direction"])
layer_context = Compositor(stack, src, FPS) if stack is not None else nullcontext()
with layer_context as compositor, (nullcontext() if REUSE else sync_playwright()) as pw:
  if not REUSE:
    br = pw.chromium.launch(executable_path=_chrome(), args=["--force-color-profile=srgb","--disable-sync","--no-first-run","--disable-background-networking","--disable-component-update"])
    pg = br.new_page(viewport={"width": W, "height": H})
    pg.goto((__import__("pathlib").Path(HERE) / "templates" / plan.get("renderer", "stellar.html")).as_uri()); pg.wait_for_timeout(300)
    ufd = _HOME / "fonts"
    if ufd.is_dir():
        faces = "".join(f"@font-face{{font-family:'{f.stem}';src:url('{f.as_uri()}')}}" for f in ufd.iterdir() if f.suffix.lower() in (".ttf", ".otf", ".woff", ".woff2"))
        if faces: pg.add_style_tag(content=faces)
    pg.evaluate("() => document.fonts.ready"); pg.wait_for_timeout(200)
    if "cut_times" not in plan:                               # where the cuts are, for text that reacts to cuts (One Day)
        plan["cut_times"] = sorted({round(float(x), 3) for x in [tr["t"] for tr in plan.get("transitions", [])] + boundaries()
                                    + [sg["t0"] for sg in plan.get("look_segments", [])] if x > 0})
    pg.evaluate("p=>{window.PLAN=p}", plan)
    layer = Graphics(pg)
    transition_checks = []
    frame_ids = [int(round(x * FPS)) for x in STILLS] if STILLS else range(start_f, end_f); si = 0
    CAD = float(plan.get("cadence_fps") or 0); last_key = None; last_bytes = None   # 18 fps "digicam" feel
    for fi in frame_ids:
        if CAD and not STILLS and 0 < CAD < FPS:
            key = int(fi * CAD / FPS)
            if key == last_key and last_bytes is not None:
                cap.grab(); enc.stdin.write(last_bytes); continue
            last_key = key
        if STILLS: cap.set(cv2.CAP_PROP_POS_FRAMES, fi); prev_m = None
        ok, fr = cap.read()
        if not ok: break
        t = fi / FPS; _LOOK_T[0] = t; _LOOK_T[1] = fi
        for zi, fz in enumerate(plan.get("freeze", [])):                     # freeze frame: hold the picture, voice runs on
            if fz["t0"] <= t < fz["t1"]:
                fr = _FREEZE.setdefault(zi, fr.copy()); break
        fr = cv2.resize(fr, (W, H), interpolation=cv2.INTER_CUBIC)
        if gaming_camera is not None:
            fr = gaming_camera.frame(fr, t)
        cz, cdx, cdy = camera_at(t)
        z = zoom_at(t) * cz
        if cdx or cdy: z = max(z, 1 + 2.2 * (abs(cdx) + abs(cdy)) / W)          # never show the frame edge
        fr = transform(fr, z, 0.38, cdx, cdy)
        if plan.get("motion_path"):
            from cuttoedit.engine.motion_style import at
            pose = at(plan["motion_path"],t)
            fr = transform(fr,pose["z"],.5,pose["x"]*W,pose["y"]*H)
        if STILLS and os.environ.get("CUTTOEDIT_MEASURE_CAMERA") == "1":
            cv2.imwrite(os.path.join(out,f"camera_{si:02d}.png"),
                        cv2.resize(fr,(360,640),interpolation=cv2.INTER_AREA))
            si += 1
            continue
        g = fx_footage(grade(fr), t)
        m = person_mask(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
        m = m if prev_m is None else 0.6 * m + 0.4 * prev_m; prev_m = m   # temporal smoothing
        mk = cv2.GaussianBlur(np.clip((m - .4) / .25, 0, 1), (0, 0), 1.6)[..., None]
        if plan.get("caption_accent") == "wardrobe" and not _FD.get("wardrobe") and not REUSE:
            fb_ = face_box(fr, fi)
            if fb_ is not None:                                               # caption colour from the speaker's clothes
                y1 = int(min(H - 2, fb_[1] + fb_[3] * 1.35)); reg = mk[y1:, :, 0] > .6
                if reg.sum() > 2000:
                    px = fr[y1:][reg].reshape(-1, 3).astype(np.uint8)[None]
                    hsv = cv2.cvtColor(px, cv2.COLOR_BGR2HSV)[0].astype(np.float32); hh = np.median(hsv[:, 0]); ss = max(150, np.median(hsv[:, 1])); vv = 235
                    b_, g_, r_ = cv2.cvtColor(np.uint8([[[hh, min(255, ss), vv]]]), cv2.COLOR_HSV2BGR)[0, 0]
                    _FD["wardrobe"] = f"#{int(r_):02x}{int(g_):02x}{int(b_):02x}"
                    pg.evaluate("c=>{window.PLAN.caption_accent=c;window.PLAN.theme=Object.assign(window.PLAN.theme||{},{podAccent:c})}", _FD["wardrobe"])
                    layer.forget()
        if MASK_JS:
            gm = cv2.resize(mk[..., 0], (54, 96), interpolation=cv2.INTER_AREA)
            pg.evaluate("([m,f])=>{window.MASK=m;window.FACE=f}", [np.round(gm, 2).tolist(), face_box(fr, fi)])
        if STILLS and os.environ.get("CUTTOEDIT_MEASURE_LAYER") == "1":
            for name in ("back","front"):
                found = pg.evaluate("""([t,l])=>{
                    window.render(window.PLAN,t,l);
                    const node=document.querySelector('#stage > [data-measure-motion]');
                    if(!node) return false;
                    document.getElementById('stage').replaceChildren(node);
                    return true
                }""",[t,name])
                if found:
                    pg.screenshot(path=os.path.join(out,f"layer_{si:02d}.png"),omit_background=True)
                    break
            si += 1
            continue
        bc, ba = layer(t, "back")
        in_card = any(c["t0"] <= t <= c["t1"] for c in plan.get("cards", []))
        photo = (plan.get("layout") or {}).get("mode") == "photo_card" and not in_card
        bfr, bsp = broll_at(t)
        shr = shrink_at(g, t, mk, fx_footage(grade(bfr), t) if bfr is not None else None)
        spl = split_compose(g, fr, t, fi) if shr is None and bfr is None else None
        pan = panels_at(g, fr, t, fi) if spl is None and shr is None else None
        if pan is None and spl is None and shr is None: pan = grid_at(g, t)
        if pan is not None:
            mk = np.zeros_like(mk); g = bgd = subj = pan
        elif spl is not None:
            mk = np.zeros_like(mk); g = bgd = subj = spl
        elif shr is not None:
            mk = np.zeros_like(mk); g = bgd = subj = shr
        elif bfr is not None:
            bg_ = fx_footage(grade(bfr), t)
            if bsp.get("dim"): bg_ = bg_ * (1 - bsp["dim"])
            if bsp.get("speaker"): bgd = bg_; subj = subject_grade(g)                  # speaker cut out in front of the footage
            else: mk = np.zeros_like(mk); bgd = subj = bg_                             # full-screen cutaway
        elif photo:
            g = photo_card(g, t); mk = np.zeros_like(mk); bgd = subj = g          # paper collage: no room dimming
        else:
            bgd = background(g, mk); subj = subject_grade(g)
        comp = bgd if ba is None else bgd * (1 - ba) + bc * ba
        if shr is not None and _WIN:                          # speaker window sits ON the graphics
            comp = comp * (1 - _WIN['sh']) ; comp = comp * (1 - _WIN['m']) + _WIN['c'] * _WIN['m']
        comp = comp * (1 - mk) + subj * mk                    # person stays in front of 'back' graphics
        comp = np.clip(comp + dot[..., None] * (1 - mk) * (0.5 if plan.get("bg_dim") else 1), 0, 1)
        if compositor is not None:
            comp = compositor.render(comp, fi)
        BAND = bool((plan.get("frame") or {}).get("aspect"))
        if BAND: comp = band_frame(transitions_post(fx_post(comp, t, fi), t, mk, fi))      # flashes/negatives stay inside the band
        fc, fa = layer(t, "front")
        if STILLS and os.environ.get("CUTTOEDIT_MEASURE_CAPTIONS") == "1":
            if pg.evaluate("() => [...document.querySelectorAll('[data-cte-caption] [data-fit]')].some(e=>+e.dataset.fit < .75)"):
                raise ValueError("Caption too wide. Split the cue into fewer words before matching.")
            isolate = pg.add_style_tag(content="""
                #stage * {visibility:hidden!important}
                #stage [data-cte-caption], #stage [data-cte-caption] * {
                  visibility:visible!important; text-shadow:none!important; box-shadow:none!important;
                  background-color:transparent!important
                }""")
            try:
                pg.screenshot(path=os.path.join(out, f"ink_{si:02d}.png"), omit_background=True)
            finally:
                isolate.evaluate("node => node.remove()")
        if fa is not None: comp = comp * (1 - fa) + fc * fa
        if (plan.get("vignette") or {}).get("shape") == "tunnel" and not in_card:
            comp = comp * vignette_map(*comp.shape[:2])
        comp = motion_blur(comp, whip_strength(t))
        ts = plan.get("transition_style", "whip")
        if ts == "glitch":
            gs = max([max(0, 1 - abs(t - b) / .12) for b in boundaries() + plan.get("glitches", [])] + [0])
            comp = glitch(comp, gs, fi)
        elif ts == "fade_black":
            for b in boundaries():
                if abs(t - b) < .25: comp = comp * (abs(t - b) / .25)
        if not BAND: comp = transitions_post(fx_post(comp, t, fi), t, mk, fi)
        sx, sy = shake_at(t)
        if sx or sy: comp = transform(comp, 1.03, 0.5, sx, sy)
        if plan.get("grain"):                         # film grain lives in the picture: pure black (bars, night) stays black
            gn = np.random.default_rng(fi).normal(0, plan["grain"], comp.shape[:2]).astype(np.float32)
            comp = np.clip(comp + (gn * np.clip(comp.mean(2) * 6, 0, 1))[..., None], 0, 1)
        fo = plan.get("fade_out", 0)
        if fo and t > dur - fo: comp = comp * max(0, (dur - t) / fo)
        if STILLS:
            cv2.imwrite(os.path.join(out, f"still_{si:02d}.png"), (comp * 255).astype(np.uint8)); si += 1; continue
        last_bytes = (comp * 255).astype(np.uint8).tobytes(); enc.stdin.write(last_bytes)
        if fi % 60 == 0: print(f"frame {fi}/{end_f}", flush=True)
    if transition_checks:
        with open(os.path.join(out,"motion_checks.json"),"w") as report:
            json.dump(transition_checks,report)
    if visibility.rows:
        summary = visibility.report(complete=not STILLS and start_f == 0 and end_f == round(dur * FPS))
        if STILLS:
            with open(os.path.join(out, "effect_checks.json"), "w") as report:
                json.dump(summary, report)
        else:
            print("effect_checks " + json.dumps(summary["counts"]), flush=True)
    br.close()
if gaming_camera is not None: gaming_camera.close()
if enc: enc.stdin.close(); enc.wait()
if STILLS: print("stills done"); sys.exit(0)

# ---------- audio: voice chain + SFX ----------
sfx = [s for s in plan.get("sfx", []) if T0 <= s["t"] < T1]
if any(not sfx_path(s["type"]).exists() for s in sfx):
    subprocess.run([sys.executable, "-m", "cuttoedit.engine.sfx", str(_SFXDIR)], check=True)
args = [FF, "-v", "error", "-y", "-ss", str(T0), "-t", str(T1 - T0), "-i", src]
for s in sfx: args += ["-i", str(sfx_path(s["type"]))]
voice = "[0:a]highpass=f=80,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,volume=1.0[v]"
chains = [voice]
for i, s in enumerate(sfx):
    d = int((s["t"] - T0 - s.get("lead", 0)) * 1000)
    chains.append(f"[{i+1}:a]volume={s.get('vol', 0.35)},adelay={max(0,d)}|{max(0,d)}[s{i}]")
if plan.get("music_file"):
    args += ["-ss", str(T0), "-i", plan["music_file"]]; mi = len(sfx) + 1
    chains[0] = chains[0].replace("[v]", "[vv];[vv]asplit=2[v][key]")
    chains.append(f"[{mi}:a]volume={plan.get('music_vol', 0.2)}[m0];[m0][key]sidechaincompress=threshold=0.06:ratio=2.5:attack=40:release=500[m]")
    sfx_inputs_extra = "[m]"
elif plan.get("music"):
    import wave as _w
    SR = 48000; n = int((T1 - T0 + 1) * SR); tt = np.arange(n) / SR
    chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66], [164.81, 207.65, 246.94]]
    pad = np.zeros(n)
    for ci in range(int((T1 - T0) / 4) + 2):
        a0 = int(ci * 4 * SR); seg = slice(a0, min(n, a0 + int(4.6 * SR)))
        ts = tt[seg] - ci * 4; envl = np.clip(ts / 1.2, 0, 1) * np.clip((4.6 - ts) / 1.2, 0, 1)
        for f0 in chords[ci % 4]:
            pad[seg] += envl * (np.sin(2*np.pi*f0*tt[seg]) + .35*np.sin(2*np.pi*f0*2.003*tt[seg]) + .2*np.sin(2*np.pi*f0/2*tt[seg]))
    pad += 0.15 * np.sin(2*np.pi*55*tt) * (0.6 + 0.4*np.sin(2*np.pi*tt/8))
    pulse = (np.sin(2*np.pi*tt*(112/60)) > 0.97).astype(float)                     # soft heartbeat tick
    pad += 0.25 * np.convolve(pulse, np.exp(-np.arange(2400)/300), "same") * np.sin(2*np.pi*90*tt)
    pad = pad / np.abs(pad).max() * 0.8
    with _w.open(out + ".music.wav", "wb") as wv:
        wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(SR); wv.writeframes((pad * 32767).astype(np.int16).tobytes())
    args += ["-i", out + ".music.wav"]; mi = len(sfx) + 1
    chains[0] = chains[0].replace("[v]", "[vv];[vv]asplit=2[v][key]")
    chains.append(f"[{mi}:a]lowpass=f=2500,volume={plan.get('music_vol', 0.22)}[m0];[m0][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[m]")
    sfx_inputs_extra = "[m]"
else:
    sfx_inputs_extra = ""
mix = "[v]" + sfx_inputs_extra + "".join(f"[s{i}]" for i in range(len(sfx))) + f"amix=inputs={len(sfx)+1+(1 if sfx_inputs_extra else 0)}:normalize=0:duration=first,apad[a]"   # apad: the picture sets the length
vin = len(sfx) + 1 + (1 if sfx_inputs_extra else 0)
args += ["-i", tmpv, "-filter_complex", ";".join(chains) + ";" + mix, "-map", f"{vin}:v", "-map", "[a]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out]
args[-1] = out + ".pre.mp4"
subprocess.run(args, check=True); os.remove(tmpv)
# linear loudness: measure, then one gain change + limiter (keeps the voice/SFX/music balance intact)
import re as _re
meas = subprocess.run([FF, "-i", out + ".pre.mp4", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True, text=True).stderr
I = float(_re.findall(r"I:\s+(-?[\d.]+) LUFS", meas)[-1]); gain = min(20.0, -14.0 - I)
subprocess.run([FF, "-v", "error", "-y", "-i", out + ".pre.mp4", "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false" + (f",afade=t=out:st={T1-T0-plan['fade_out']}:d={plan['fade_out']}" if plan.get("fade_out") and T1 >= dur - 0.05 and T1 - T0 > plan["fade_out"] + 1 else ""),
                "-c:a", "aac", "-b:a", "192k", out], check=True); os.remove(out + ".pre.mp4")
for f in (out + ".music.wav",):
    if os.path.exists(f): os.remove(f)
_fr = plan.get("frame") or {}
if _fr.get("aspect") and _fr.get("export") == "band":            # deliver only the picture band (e.g. a real 4:3 file)
    bh = int(round(W / float(_fr["aspect"]))) // 2 * 2; y0 = int(np.clip(_fr.get("y", .5) * H - bh / 2, 0, H - bh))
    os.replace(out, out + ".full.mp4")
    subprocess.run([FF, "-v", "error", "-y", "-i", out + ".full.mp4", "-vf", f"crop={W}:{bh}:0:{y0}", "-c:v", "libx264", "-crf", "17",
                    "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", out], check=True); os.remove(out + ".full.mp4")
print("done", out)

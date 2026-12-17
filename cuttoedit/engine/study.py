# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Deep study of a reference reel so the AI can rebuild its STYLE (never its content).

Measures: every cut and what kind of transition it is (hard cut, punch-in, whip, zoom, flash, dip to black, dissolve),
camera movement per shot, how much of the reel shows a face and how tightly it's framed, split-screen layout, where the
on-screen text sits / how big it is / how often it changes / its colours, words per second and words per caption,
music tempo and whether cuts land on the beat, sound bed + SFX hits, colour grade -> nearest Cut To Edit look.
Writes sheets for the AI to look at: contact sheet, transitions (before | cut | after), caption close-ups, key frames,
and 6 stills used for the side-by-side check.

usage: python -m cuttoedit.engine.study ref.mp4 out_dir"""
import sys, os, re, json, subprocess, numpy as np, cv2
from cuttoedit.env import ffmpeg as _ff, duration as _dur, FACE_MODEL, PARAKEET_DIR
from cuttoedit.engine.beats import beat_times

FF = _ff()
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True); os.makedirs(f"{out}/stills", exist_ok=True)
dur = _dur(src)
LW, LH = 144, 256          # low-res motion frames
DW, DH = 360, 640          # detail frames (faces, text)


def hexc(bgr): b, g, r = [int(np.clip(v, 0, 255)) for v in bgr]; return "#%02x%02x%02x" % (r, g, b)


# ---------------------------------------------------------------- 1. one decoding pass
cap = cv2.VideoCapture(src); fps = cap.get(5) or 30; N = int(cap.get(7)) or int(dur * fps)
W0, H0 = int(cap.get(3)), int(cap.get(4)); portrait = H0 >= W0
lo_step = max(1, int(round(fps / 8))); de_step = max(1, int(round(fps / 4)))
lo, lo_t, de, de_t = [], [], [], []
fi = 0
while True:
    ok, fr = cap.read()
    if not ok: break
    if fr.shape[0] < fr.shape[1]:   # landscape: letterbox into a vertical canvas so positions mean the same thing
        h = int(fr.shape[1] * 16 / 9); pad = (h - fr.shape[0]) // 2
        fr = cv2.copyMakeBorder(fr, pad, h - fr.shape[0] - pad, 0, 0, cv2.BORDER_CONSTANT)
    if fi % lo_step == 0: lo.append(cv2.resize(fr, (LW, LH), interpolation=cv2.INTER_AREA)); lo_t.append(fi / fps)
    if fi % de_step == 0: de.append(cv2.resize(fr, (DW, DH), interpolation=cv2.INTER_AREA)); de_t.append(fi / fps)
    fi += 1
cap.release()
if not lo: raise SystemExit("couldn't read any frames from the video")
lo = np.stack(lo); lo_t = np.array(lo_t); lo_g = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in lo])
LF = len(lo) / max(dur, 1e-3)    # effective low-res fps
dur = max(dur, lo_t[-1])


def li(t): return int(np.clip(round(t * LF), 0, len(lo) - 1))


# ---------------------------------------------------------------- 2. cuts
from cuttoedit.engine.cuts import read_edit
EDIT = read_edit(src, dur)                           # real edit points only: camera moves are not cuts; dissolves/masks are one event
cuts = [e["t"] for e in EDIT["events"]]
bounds = [0.0] + cuts + [dur]; shots = np.diff(bounds)


def flow(a, b):
    return cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)


YY, XX = np.mgrid[0:LH, 0:LW].astype(np.float32); RX, RY = XX - LW / 2, YY - LH / 2; RR = (RX ** 2 + RY ** 2).sum()


def motion(a, b):
    """-> (mean speed px/frame at low res, dx, dy, zoom rate)"""
    f = flow(a, b); fx, fy = f[..., 0], f[..., 1]
    zoom = float((fx * RX + fy * RY).sum() / RR)
    return float(np.hypot(fx, fy).mean()), float(fx.mean()), float(fy.mean()), zoom


def ncc(a, b):
    a = a.astype(np.float32) - a.mean(); b = b.astype(np.float32) - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def crop_zoom(g, s):
    h, w = g.shape; ch, cw = int(h / s), int(w / s); y, x = (h - ch) // 2, (w - cw) // 2
    return cv2.resize(g[y:y + ch, x:x + cw], (w, h))


def kind_of_cut(t):
    i = li(t); a, b = max(0, i - 2), min(len(lo) - 1, i + 1)
    ga, gb = lo_g[a], lo_g[b]
    lum = [lo_g[j].mean() / 255 for j in range(max(0, i - 2), min(len(lo), i + 3))]
    edge = (lo_g[a].mean() + lo_g[b].mean()) / 510
    if max(lum) > edge + 0.22 and max(lum) > 0.75: return "flash", {}
    if min(lum) < 0.06 and edge > 0.15: return "dip_to_black", {}
    base = ncc(ga, gb); best, bs, direction = base, 1.0, None
    for s in np.arange(1.08, 1.62, 0.04):
        c1, c2 = ncc(crop_zoom(ga, s), gb), ncc(ga, crop_zoom(gb, s))
        if c1 > best: best, bs, direction = c1, s, "in"
        if c2 > best: best, bs, direction = c2, s, "out"
    if direction and best > 0.72 and best > base + 0.12:
        return ("punch_in" if direction == "in" else "punch_out"), {"scale": round(float(bs), 2)}
    m = [motion(lo_g[j], lo_g[j + 1]) for j in (max(0, i - 2), min(len(lo) - 2, i + 1))]
    sp = max(x[0] for x in m); dx = sum(x[1] for x in m); dy = sum(x[2] for x in m); z = sum(x[3] for x in m)
    if abs(z) > 0.035 and abs(z) * 60 > sp * 0.6: return ("zoom_in" if z > 0 else "zoom_out"), {}
    if sp > 5.5:
        d = ("left" if dx < 0 else "right") if abs(dx) >= abs(dy) else ("up" if dy < 0 else "down")
        return "whip_" + d, {}
    seq = [np.abs(lo_g[j + 1].astype(np.int16) - lo_g[j]).mean() for j in range(max(0, i - 4), min(len(lo) - 1, i + 4))]
    if len(seq) >= 6 and sum(x > 6 for x in seq) >= 4 and max(seq) < 2.2 * np.median(seq): return "dissolve", {}
    return "cut", {}


transitions = []
for ev in EDIT["events"]:
    t = ev["t"]
    if ev["type"] in ("cut", "blend"):                # a plain or soft change: is it a flash, dip, whip or zoom?
        k, extra = kind_of_cut(t)
        if k in ("cut", "dissolve"): k, extra = ev["type"], {}   # read_edit's frame-exact test wins over the coarse guess
        mo = ev.get("motion") or {}
        if k in ("cut", "blend") and mo.get("dir", "none") != "none" and mo.get("speed", 0) > .12:
            k, extra = "whip_" + mo["dir"], {"strength": round(min(1.0, mo["speed"] / .3), 2)}   # the picture flew: a whip
        elif k.startswith("whip_") and mo.get("dir", "none") != "none":
            k, extra = "whip_" + mo["dir"], {"strength": round(min(1.0, max(.3, mo.get("speed", 0) / .3)), 2)}
    else:
        k, extra = ev["type"], {}
    transitions.append({"t": t, "type": k, **extra, **({"dur": ev["dur"]} if ev.get("dur") else {}),
                        **({"dir": ev["dir"]} if ev.get("dir") else {}), **({"motion": ev["motion"]} if ev.get("motion") else {})})
tcount = {}
for tr in transitions: tcount[tr["type"]] = tcount.get(tr["type"], 0) + 1

# ---------------------------------------------------------------- 3. camera movement inside each shot
cam_shots = []
for s0, s1 in zip(bounds[:-1], bounds[1:]):
    i0, i1 = li(s0) + 1, li(s1) - 1
    if i1 - i0 < 3: continue
    zs, txs, tys = [], [], []
    for j in range(i0, i1, max(1, (i1 - i0) // 12)):
        sp, dx, dy, z = motion(lo_g[j], lo_g[j + 1]); zs.append(z); txs.append(dx); tys.append(dy)
    zr = float(np.mean(zs)) * LF; jitter = float(np.std(txs) + np.std(tys)) * 1080 / LW; drift = float(np.hypot(np.mean(txs), np.mean(tys))) * LF * 1080 / LW
    kind = ("push_in" if zr > 0.012 else "pull_out" if zr < -0.012 else
            "shaky" if jitter > 9 else "handheld" if jitter > 3.5 else "pan" if drift > 40 else "still")
    cam_shots.append({"t0": round(s0, 2), "t1": round(s1, 2), "move": kind, "zoom_per_s": round(zr, 3), "jitter_px": round(jitter, 1)})
cam_summary = {}
for c in cam_shots: cam_summary[c["move"]] = round(cam_summary.get(c["move"], 0) + c["t1"] - c["t0"], 1)

# ---------------------------------------------------------------- 4. faces (talking head vs b-roll, framing)
faces = []
try:
    det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (DW, DH), 0.6, 0.3, 20) if FACE_MODEL.exists() else None
except Exception:
    det = None
for f in de:
    if det is None: faces.append(None); continue
    _, fs = det.detect(f)
    if fs is None or not len(fs): faces.append(None); continue
    b = max(fs, key=lambda r: r[2] * r[3]); faces.append([float(b[0]) / DW, float(b[1]) / DH, float(b[2]) / DW, float(b[3]) / DH])
fv = [f for f in faces if f]
face_share = round(len(fv) / max(1, len(faces)), 2) if det is not None else None
framing = None
if fv:
    hgt = float(np.median([f[3] for f in fv])); framing = "tight (face fills the frame)" if hgt > .22 else "medium (chest up)" if hgt > .12 else "wide"
face_y = round(float(np.median([f[1] + f[3] / 2 for f in fv])), 2) if fv else None

# ---------------------------------------------------------------- 5. split screen
split = None
if len(lo_g) > 8:
    rows = np.stack([np.abs(np.diff(g.astype(np.int16), axis=0)).mean(1) for g in lo_g[::2]])   # (frames, LH-1)
    band = slice(int(LH * .3), int(LH * .7)); med = np.median(rows, axis=1, keepdims=True) + 1
    strong = (rows[:, band] / med) > 4
    persist = strong.mean(0)
    if persist.max() > 0.45:
        y = (int(np.argmax(persist)) + band.start) / LH
        split = {"divider_y": round(y, 2), "frames_with_divider": round(float(persist.max()), 2),
                 "speaker_in": ("bottom" if face_y and face_y > y else "top" if face_y else "unknown")}

# ---------------------------------------------------------------- 6. on-screen text (captions / titles)
K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)); KH = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 3))


def text_boxes(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    grad = cv2.morphologyEx(g, cv2.MORPH_GRADIENT, K)
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, KH)
    cs, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE); bx = []
    for c in cs:
        x, y, w, h = cv2.boundingRect(c)
        if h < 7 or h > 120 or w < 1.4 * h or w > DW * .97: continue
        fill = cv2.countNonZero(bw[y:y + h, x:x + w]) / (w * h)
        roi = g[y:y + h, x:x + w]
        if fill < 0.45 or roi.std() < 38: continue            # text = dense, high-contrast strokes
        bx.append((x, y, w, h))
    return bx


tframes = []
for t, f in zip(de_t, de):
    b = text_boxes(f)
    if face_share and faces[len(tframes)]:                       # drop "text" that is really a face
        fx, fy, fw, fh = faces[len(tframes)]
        def _in_face(q):                                          # mostly inside the face = glasses, mouth, beard
            ix = max(0, min(fx + fw, (q[0] + q[2]) / DW) - max(fx, q[0] / DW)); iy = max(0, min(fy + fh, (q[1] + q[3]) / DH) - max(fy, q[1] / DH))
            return ix * iy > .5 * (q[2] / DW) * (q[3] / DH)
        b = [q for q in b if not _in_face(q)]
    b = [q for q in b if q[1] > .015 * DH and q[1] + q[3] < .985 * DH]   # strips at the very edge = frame borders
    tframes.append((t, f, b))
with_text = [x for x in tframes if x[2]]
text_info = {"frames_with_text": round(len(with_text) / max(1, len(tframes)), 2)}
crops = []
if with_text:
    ys = [(q[1] + q[3] / 2) / DH for _, _, b in with_text for q in b]
    hs = [q[3] / DH * 1920 for _, _, b in with_text for q in b]
    hist, edges = np.histogram(ys, bins=10, range=(0, 1)); top = np.argsort(-hist)[:2]
    text_info.update({"main_text_y_px_of_1920": [int((edges[k] + .05) * 1920) for k in top if hist[k]],
                      "text_line_height_px_of_1920": int(np.median(hs)),
                      "lines_on_screen_typ": int(np.median([len(b) for _, _, b in with_text]))})
    # how often the text changes
    changes, prev = 0, None
    for _, f, b in tframes:
        m = np.zeros((DH, DW), np.uint8)
        for x, y, w, h in b: m[y:y + h, x:x + w] = 1
        if prev is not None and (prev.sum() or m.sum()):
            inter = (prev & m).sum(); uni = (prev | m).sum()
            if uni and inter / uni < 0.5: changes += 1
        prev = m
    text_info["text_changes_per_s"] = round(changes / max(dur, 1), 2)
    # colours inside the text boxes: two main tones + any strong highlight colour
    px, sat = [], []
    for _, f, b in with_text:
        for x, y, w, h in b:
            roi = f[y:y + h, x:x + w].reshape(-1, 3); px.append(roi)
            hsv = cv2.cvtColor(f[y:y + h, x:x + w], cv2.COLOR_BGR2HSV).reshape(-1, 3)
            sat.append(roi[(hsv[:, 1] > 140) & (hsv[:, 2] > 120)])
    px = np.concatenate(px).astype(np.float32)[::7]
    if len(px) > 20:
        _, lab, cen = cv2.kmeans(px, 2, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
        text_info["text_tones"] = [hexc(c) for c in cen[np.argsort(-np.bincount(lab.ravel(), minlength=2))]]
    sat = np.concatenate(sat) if sat else np.zeros((0, 3))
    if len(sat) > 60:
        hsv = cv2.cvtColor(sat.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2HSV).reshape(-1, 3)
        hue = int(np.median(hsv[:, 0])); pick = sat[np.abs(hsv[:, 0].astype(int) - hue) < 8]
        text_info["highlight_colour"] = hexc(np.median(pick, axis=0))
    # caption close-ups for the AI (biggest text block, spread across the reel)
    step = max(1, len(with_text) // 14); last = None
    for t, f, b in with_text[::step]:
        q = max(b, key=lambda r: r[2] * r[3])                    # the main text line, plus lines right next to it
        grp = [r for r in b if abs((r[1] + r[3] / 2) - (q[1] + q[3] / 2)) < 2.2 * q[3]]
        y0 = min(r[1] for r in grp) - 8; y1 = max(r[1] + r[3] for r in grp) + 8
        y0, y1 = max(0, y0), min(DH, max(y1, y0 + 24, y0 + int(DH * .05)))
        y1 = min(y1, y0 + int(DH * .22))
        if last is not None and abs(last - (y0 + y1) / 2) < 4 and len(crops) and t - crops[-1][0] < 1.2: continue
        last = (y0 + y1) / 2; crops.append((t, (y0 / DH, y1 / DH)))
    crops = crops[:12]

# ---------------------------------------------------------------- 7. speech, captions per phrase
speech = {}
if (PARAKEET_DIR / "encoder.int8.onnx").exists():
    try:
        wj = f"{out}/words.json"
        r = subprocess.run([sys.executable, "-m", "cuttoedit.engine.words", src, wj], capture_output=True, text=True, timeout=600)
        words = json.load(open(wj)) if r.returncode == 0 and os.path.exists(wj) else []
        if words:
            talk = sum(min(w["t1"] - w["t0"], 1) for w in words)
            span = words[-1]["t1"] - words[0]["t0"]
            speech = {"words": len(words), "words_per_s": round(len(words) / max(span, 1), 2), "talking_share": round(min(1, span / dur), 2)}
            if text_info.get("text_changes_per_s"):
                speech["words_per_caption_est"] = round(speech["words_per_s"] / max(text_info["text_changes_per_s"], .1), 1)
            speech["topic_hint"] = " ".join(w["w"] for w in words[:25]) + (" ..." if len(words) > 25 else "")
    except Exception as e:
        speech = {"error": str(e)[:120]}

# ---------------------------------------------------------------- 8. sound: bed, hits, tempo, beat-sync
log = subprocess.run([FF, "-hide_banner", "-i", src, "-af", "silencedetect=n=-38dB:d=0.25", "-f", "null", "-"], capture_output=True, text=True).stderr
silences = len(re.findall(r"silence_start", log))
raw = subprocess.run([FF, "-v", "error", "-i", src, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768; sr = 16000; w = int(.05 * sr)
sound = {}
if len(a) > sr:
    rms = np.array([np.sqrt(np.mean(a[i:i + w] ** 2)) + 1e-9 for i in range(0, len(a) - w, w)]); dbs = 20 * np.log10(rms)
    spec_hi = []
    for i in range(0, len(a) - 1024, 800):
        S = np.abs(np.fft.rfft(a[i:i + 1024] * np.hanning(1024))); spec_hi.append(S[300:].sum() / (S.sum() + 1e-9))
    spec_hi = np.array(spec_hi); thr = np.percentile(spec_hi, 97)
    hits = sorted(set(round(i * 800 / sr, 1) for i in np.where(spec_hi > thr)[0]))
    hits = [h for k, h in enumerate(hits) if k == 0 or h - hits[k - 1] > 0.3]
    floor = float(np.percentile(dbs, 10))
    try:                                              # music = a steady repeating beat, not just room noise under talking
        from cuttoedit.engine.beatmap import music_presence
        mp = music_presence(src)
    except Exception:
        mp = {"beat_music": floor > -42, "strength": None}
    sound = {"music_bed_likely": bool(mp["beat_music"]), "music_strength": mp.get("strength"), "loudness_floor_db": round(floor, 1),
             "speech_pauses_left_in": silences, "sfx_hits_s": hits[:30], "sfx_hits_per_10s": round(len(hits) / max(dur, 1) * 10, 1)}
    beats = []
    try:
        beats = beat_times(src, dur) if mp["beat_music"] else []
        if len(beats) > 4:
            per = float(np.median(np.diff(beats))); sound["music_bpm_est"] = int(round(60 / per))
            if cuts:
                B = np.array(beats); on = [min(abs(B - c)) <= min(0.08, per * .2) for c in cuts]
                sound["cuts_on_beat_share"] = round(sum(on) / len(cuts), 2)
    except Exception:
        pass

# ---------------------------------------------------------------- 9. colour grade -> nearest look
hsvs, warm, con = [], [], []
for f in de[::max(1, len(de) // 24)]:
    s = cv2.resize(f, (90, 160)); hsv = cv2.cvtColor(s, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
    hsvs.append(hsv); b, g, r = [s[..., k].astype(np.float32).mean() for k in range(3)]; warm.append((r - b) / 255)
    con.append(hsv[:, 2].std() / 255)
H = np.concatenate(hsvs); sat_m = float(H[:, 1].mean() / 255); val_m = float(H[:, 2].mean() / 255)
warm_m = float(np.mean(warm)); con_m = float(np.mean(con))
dark = H[H[:, 2] < 70]; light = H[H[:, 2] > 170]
teal_orange = len(dark) > 50 and len(light) > 50 and 80 <= np.median(dark[:, 0]) <= 110 and np.median(light[:, 0]) <= 25
look = ("dark_contrast" if con_m > .27 and sat_m < .38 and val_m < .42 else "teal_orange" if teal_orange else
        "film_warm" if warm_m > .08 and sat_m < .38 else "warm" if warm_m > .05 else "lens_pop" if sat_m > .45 else "clean")
colour = {"saturation": round(sat_m, 2), "brightness": round(val_m, 2), "contrast": round(con_m, 2), "warmth": round(warm_m, 3),
          "nearest_look": look}

# ---------------------------------------------------------------- 9b. shot-by-shot timeline (for "remake this reel")
def _picture_only(frames):
    """Crop away black bars (letterbox bands, or the padding added around landscape reels) so the colour look is
    measured on the picture only - otherwise the bars read as 'very dark' and remakes come out muddy."""
    st = np.stack(frames).max(axis=(0, 3))                     # brightest value each pixel ever reaches
    rows, cols = np.where(st.max(1) > 26)[0], np.where(st.max(0) > 26)[0]
    if len(rows) < 16 or len(cols) < 16: return frames
    y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    return [f[y0:y1, x0:x1] for f in frames]


def _distinct_looks(fps_):
    """How many different-LOOKING shots the reel is built from (a viewer would call two shots 'the same' above .6)."""
    try:
        from cuttoedit.engine.looks import alike
        reps = []
        for f in fps_:
            if not any(alike(f, r) > .6 for r in reps): reps.append(f)
        return len(reps)
    except Exception:
        return None


def _colour_target(frames):
    """The reel's colour, picture only: averages (old remakes), the full curve shape (Colour Matcher 2.0) and finish."""
    pic = _picture_only(frames); out = lab_stats(pic)
    try:
        from cuttoedit.engine.looks import lab_quantiles, finish
        out["q"] = lab_quantiles(pic); out["finish"] = finish(pic)
    except Exception:
        pass
    return out


def lab_stats(frames):
    """mean / std of L, a, b (OpenCV 0-255 Lab) over a few frames: the colour fingerprint we match clips to."""
    if not frames: return None
    px = np.concatenate([cv2.cvtColor(cv2.resize(f, (90, 160)), cv2.COLOR_BGR2LAB).reshape(-1, 3) for f in frames]).astype(np.float32)
    L, A, Bc = px[:, 0], px[:, 1] - 128, px[:, 2] - 128
    hi, lo = L >= np.percentile(L, 85), L <= np.percentile(L, 15)
    grade = {"hi_ab": [round(float(A[hi].mean()), 1), round(float(Bc[hi].mean()), 1)],
             "lo_ab": [round(float(A[lo].mean()), 1), round(float(Bc[lo].mean()), 1)],
             "chroma": round(float(np.hypot(A, Bc).mean()), 1), "L_std": round(float(L.std()), 1), "L_mean": round(float(L.mean()), 1)}
    return {"mean": [round(float(x), 1) for x in px.mean(0)], "std": [round(float(x), 1) for x in px.std(0)], "grade": grade}


try: B_ = np.array(beats, dtype=float)
except NameError: B_ = np.array([])
per_ = float(np.median(np.diff(B_))) if len(B_) > 4 else None
ttype = {round(tr["t"], 3): tr for tr in transitions}
de_ta = np.array(de_t)
timeline_shots = []; _shot_fps = []
for k, (s0, s1) in enumerate(zip(bounds[:-1], bounds[1:])):
    i0, i1 = li(s0) + 1, li(s1) - 1; move, zr, energy = "still", 0.0, 0.0
    if i1 - i0 < 3 and i1 >= i0 >= 0 and i0 + 1 < len(lo_g):
        energy = motion(lo_g[i0], lo_g[min(len(lo_g) - 1, i0 + 1)])[0]
    if i1 - i0 >= 3:
        zs, txs, tys, sps = [], [], [], []
        for j in range(i0, i1, max(1, (i1 - i0) // 8)):
            sp, dx, dy, z = motion(lo_g[j], lo_g[j + 1]); zs.append(z); txs.append(dx); tys.append(dy); sps.append(sp)
        energy = float(np.mean(sps)) if sps else 0.0
        zr = float(np.mean(zs)) * LF; jit = float(np.std(txs) + np.std(tys)) * 1080 / LW
        move = "push_in" if zr > 0.012 else "pull_out" if zr < -0.012 else "handheld" if jit > 3.5 else "still"
    sel = [de[j] for j in np.where((de_ta >= s0 + .05) & (de_ta <= s1 - .05))[0][:6]] or [de[int(np.argmin(np.abs(de_ta - (s0 + s1) / 2)))]]
    fidx = np.where((de_ta >= s0) & (de_ta <= s1))[0]
    has_face = bool(fidx.size and sum(1 for j in fidx if j < len(faces) and faces[j]) > fidx.size / 2)
    tr = ttype.get(round(s0, 3), {}) if k else {}
    fh = [faces[j][3] for j in fidx if j < len(faces) and faces[j]]
    try:                                               # shot size the way an editor names it: close / medium / wide / detail
        from cuttoedit.engine.looks import shot_size
        mid = sel[len(sel) // 2]; rows = np.where(mid.max(axis=(1, 2)) > 26)[0]
        pic = mid[rows[0]:rows[-1] + 1] if len(rows) > 20 else mid
        size = shot_size(pic, float(np.median(fh)) * DH / max(1, pic.shape[0]) if fh and has_face else None)
    except Exception:
        size = None
    try:
        from cuttoedit.engine.looks import fingerprint
        _shot_fps.append(fingerprint(sel[len(sel) // 2]))
    except Exception:
        pass
    timeline_shots.append({"size": size, "i": k, "t0": round(float(s0), 3), "t1": round(float(s1), 3), "d": round(float(s1 - s0), 4),
                           "in": tr.get("type", "start" if k == 0 else "cut"), "in_dur": tr.get("dur"), "in_dir": tr.get("dir"),
                           "in_motion": tr.get("motion"),
                           "move": move, "zoom_per_s": round(zr, 3), "energy": round(float(energy), 2),
                           "face": has_face, "on_beat": bool(k and per_ and len(B_) and min(abs(B_ - s0)) <= min(.08, per_ * .2)),
                           "colour": lab_stats(sel)})
# on-screen text moments. Overlay text is pinned to the screen while the footage moves, so a box only counts when the
# same strokes sit in the same place in the next or previous sample (busy footage - leaves, water - fails this)
def _edges(f, r):
    x, y, w, h = r; return cv2.Canny(cv2.cvtColor(f[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY), 80, 200) > 0


def _pinned(f, r, g):
    if g is None: return False
    a_ = _edges(f, r); b_ = _edges(g, r); n = a_.sum()
    return n > 20 and (a_ & b_).sum() / max(n, b_.sum()) > .55


def _slot(a, b):     # same caption slot in the next frame (word-by-word captions: place stays, words change)
    ca, cb = a[0] + a[2] / 2, b[0] + b[2] / 2
    return abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) < .25 * a[3] and .75 < a[3] / b[3] < 1.33 and abs(ca - cb) < .12 * DW


def _merge(bs):
    """join boxes on the same line (words of one caption)."""
    bs = sorted(bs, key=lambda r: (r[1], r[0])); out_ = []
    for r in bs:
        for k, q in enumerate(out_):
            if abs((r[1] + r[3] / 2) - (q[1] + q[3] / 2)) < .5 * max(r[3], q[3]) and r[0] < q[0] + q[2] + 2 * q[3] and q[0] < r[0] + r[2] + 2 * r[3]:
                x0, y0 = min(r[0], q[0]), min(r[1], q[1]); out_[k] = (x0, y0, max(r[0] + r[2], q[0] + q[2]) - x0, max(r[1] + r[3], q[1] + q[3]) - y0); break
        else: out_.append(r)
    return out_


_tf = []
for k, (t, f, b) in enumerate(tframes):
    prev = tframes[k - 1][1] if k else None; nxt = tframes[k + 1][1] if k + 1 < len(tframes) else None
    nb = (tframes[k - 1][2] if k else []) + (tframes[k + 1][2] if k + 1 < len(tframes) else [])
    keep = [r for r in b if _pinned(f, r, prev) or _pinned(f, r, nxt) or any(_slot(r, q) for q in nb)]
    _tf.append((t, f, _merge(keep)))
tframes_pinned = _tf
step_t = float(np.median(np.diff(de_t))) if len(de_t) > 1 else .25


def _iou(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1]); x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    i = max(0, x1 - x0) * max(0, y1 - y0); return i / float(a[2] * a[3] + b[2] * b[3] - i + 1e-6)


def _near(a, b):     # same line: same height band and overlapping horizontally (words pop in one by one)
    return abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) < .6 * max(a[3], b[3]) and .55 < a[3] / b[3] < 1.8 and a[0] < b[0] + b[2] and b[0] < a[0] + a[2]


tracks, live = [], []                       # follow every text box through time
for k, (t, f, b) in enumerate(tframes_pinned):
    nxt_live = []
    for r in b:
        tr = next((x for x in live if (_iou(x["box"], r) > .3 or _near(x["box"], r)) and x["last"] == k - 1), None)
        if tr is None: tr = {"t0": t, "k0": k, "boxes": []}; tracks.append(tr)
        if tr["boxes"] and tr["last"] == k: continue
        tr["boxes"].append(r); tr.setdefault("ks", []).append(k); tr["box"] = r; tr["last"] = k; tr["t1"] = t + step_t; nxt_live.append(tr)
    live = nxt_live
text_events = []
for tr in tracks:
    if len(tr["boxes"]) < 3: continue             # under ~3 samples = footage detail, not an overlay
    B = np.array(tr["boxes"], float); x0, y0 = np.median(B[:, 0]), np.median(B[:, 1]); w, h = np.median(B[:, 2]), np.median(B[:, 3])
    style = None
    try:                                           # Type Matcher: colour, outline, weight, plate, capitals, animation
        from cuttoedit.engine.looks import text_style, merge_styles
        pick = np.linspace(0, len(tr["boxes"]) - 1, min(3, len(tr["boxes"]))).round().astype(int)
        style = merge_styles([text_style(tframes_pinned[tr["ks"][i]][1], tr["boxes"][i]) for i in pick])
        if style:
            ws = B[:, 2]; hs = B[:, 3]
            style["anim"] = ("word" if len(ws) >= 3 and ws[min(2, len(ws) - 1)] > 1.3 * ws[0] else
                             "pop" if hs[0] > 1.15 * np.median(hs) else "cut")
    except Exception:
        style = None
    text_events.append({"t0": round(float(tr["t0"]), 2), "t1": round(float(tr["t1"]), 2), "y": round((y0 + h / 2) / DH, 3),
                        "x": round((x0 + w / 2) / DW, 3), "w": round(w / DW, 3), "line_px": int(h / DH * 1920), "lines": 1,
                        "style": style})
    if style and style.get("lines", 1) > 1:                  # a block of 2+ lines: per-line size, like the reel's type
        text_events[-1]["lines"] = style["lines"]; text_events[-1]["line_px"] = int(h / DH * 1920 / style["lines"])
text_events.sort(key=lambda e: e["t0"])
for e in text_events:                             # stacked lines shown together = one block
    e["lines"] = max(e.get("lines", 1), 1 + sum(1 for o in text_events if o is not e and abs(o["t0"] - e["t0"]) < .3 and 0 < abs(o["y"] - e["y"]) < .12))
text_events = text_events[:300]
for e in text_events: e["kind"] = "title" if (e["t1"] - e["t0"] > 2.5 or e["line_px"] > 110) else "caption"
# shot roles, the way an editor thinks: ACTION (something happens), REACTION (a calm face answering it), or a plain shot
_en = [x.get("energy", 0) for x in timeline_shots]; _med = float(np.median(_en)) if _en else 0
for k, x in enumerate(timeline_shots):
    if x["energy"] > max(1.2, 1.6 * _med): x["role"] = "action"
    elif x["face"] and x["energy"] <= max(.8, 1.1 * _med) and k and timeline_shots[k - 1].get("role") == "action": x["role"] = "reaction"
    else: x["role"] = "shot"
band = None                                       # cinematic band: the picture sits in a strip on black (or a landscape reel)
try:
    gs = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in de[::max(1, len(de) // 40)]])
    fill = np.median((gs > 20).mean(axis=2), axis=0) > .25       # rows that usually hold picture (not bars, not thin text)
    runs, st0 = [], None
    for y, on in enumerate(list(fill) + [False]):
        if on and st0 is None: st0 = y
        if not on and st0 is not None: runs.append((st0, y)); st0 = None
    if runs:
        y0, y1 = max(runs, key=lambda r: r[1] - r[0])
        if .2 * DH < y1 - y0 < .85 * DH:
            band = {"aspect": round(DW / (y1 - y0), 4), "y": round((y0 + y1) / 2 / DH, 3)}
except Exception:
    band = None
timeline = {"shots": timeline_shots[:600], "band": band, "camera_moves_not_cuts": EDIT["camera_moves"][:100], "beats": [round(float(b), 3) for b in B_[:400]],
            "bpm": sound.get("music_bpm_est"), "text": text_events, "colour_target": _colour_target(de[::max(1, len(de) // 24)]),
            "looks": _distinct_looks(_shot_fps)}

# ---------------------------------------------------------------- 10. sheets for the AI
subprocess.run([FF, "-v", "error", "-y", "-i", src, "-vf", "fps=2,scale=150:-2,tile=8x8", "-frames:v", "1", f"{out}/contact_sheet.jpg"], check=False)


def label(img, txt, scale=.5):
    cv2.rectangle(img, (0, 0), (img.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(img, txt, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA); return img


def frame_at(t, w=540):
    c = cv2.VideoCapture(src); c.set(cv2.CAP_PROP_POS_MSEC, max(0, t) * 1000); ok, f = c.read(); c.release()
    if not ok: return None
    if f.shape[0] < f.shape[1]:
        h = int(f.shape[1] * 16 / 9); pad = (h - f.shape[0]) // 2; f = cv2.copyMakeBorder(f, pad, h - f.shape[0] - pad, 0, 0, cv2.BORDER_CONSTANT)
    return cv2.resize(f, (w, int(w * 16 / 9)))


images = []
if os.path.exists(f"{out}/contact_sheet.jpg"): images.append(f"{out}/contact_sheet.jpg")
if transitions:   # before | at | after for up to 8 cuts, most unusual types first
    order = sorted(transitions, key=lambda x: (x["type"] == "cut", x["t"]))[:8]; rows = []
    for tr in sorted(order, key=lambda x: x["t"]):
        trip = [frame_at(tr["t"] + d, 180) for d in (-0.25, 0.02, 0.25)]
        if any(x is None for x in trip): continue
        trip[0] = label(trip[0], f"{tr['t']:.1f}s before"); trip[1] = label(trip[1], tr["type"]); trip[2] = label(trip[2], "after")
        rows.append(np.hstack(trip))
    if rows:
        pairs = [np.hstack([rows[k], rows[k + 1] if k + 1 < len(rows) else np.zeros_like(rows[k])]) for k in range(0, len(rows), 2)]
        cv2.imwrite(f"{out}/transitions.jpg", np.vstack(pairs), [cv2.IMWRITE_JPEG_QUALITY, 85]); images.append(f"{out}/transitions.jpg")
if crops:
    strips = []
    for t, (y0, y1) in crops:
        f = frame_at(t, 720)
        if f is None: continue
        H_ = f.shape[0]; s = f[int(y0 * H_):max(int(y1 * H_), int(y0 * H_) + 40)]
        strips.append(label(cv2.resize(s, (720, max(40, int(s.shape[0])))), f"{t:.1f}s"))
    if strips:
        wmax = 720; strips = [cv2.copyMakeBorder(s, 0, 6, 0, 0, cv2.BORDER_CONSTANT, value=(40, 40, 40)) for s in strips]
        sheet = np.vstack(strips)[:2400]; cv2.imwrite(f"{out}/captions.jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 88]); images.append(f"{out}/captions.jpg")
stills = []
for k, t in enumerate(np.linspace(0.08, 0.92, 6) * dur):
    f = frame_at(t)
    if f is not None: p = f"{out}/stills/ref_{k}.jpg"; cv2.imwrite(p, f, [cv2.IMWRITE_JPEG_QUALITY, 88]); stills.append({"t": round(float(t), 2), "path": p})
if stills:
    ims = [cv2.resize(cv2.imread(s["path"]), (240, 427)) for s in stills]
    cv2.imwrite(f"{out}/key_frames.jpg", np.hstack(ims), [cv2.IMWRITE_JPEG_QUALITY, 85]); images.append(f"{out}/key_frames.jpg")

# ---------------------------------------------------------------- 11. summary
cpm = round(len(cuts) / max(dur, 1) * 60, 1)
res = {
    "duration_s": round(dur, 2), "source": {"width": W0, "height": H0, "portrait": portrait},
    "pace": {"cuts": len(cuts), "cuts_per_min": cpm, "avg_shot_s": round(float(shots.mean()), 2),
             "shortest_shot_s": round(float(shots.min()), 2), "longest_shot_s": round(float(shots.max()), 2)},
    "transitions": {"counts": tcount, "list": transitions[:40]},
    "camera": {"seconds_by_move": cam_summary, "shots": cam_shots[:30]},
    "people": {"face_on_screen_share": face_share, "framing": framing, "face_centre_y": face_y,
               "broll_share_est": None if face_share is None else round(1 - face_share, 2)},
    "layout": {"split_screen": split},
    "text": text_info, "speech": speech, "sound": sound, "colour": colour,
    "suggest": {
        "transition_style": ("whip" if sum(v for k, v in tcount.items() if k.startswith("whip")) >= 2 else
                             "flash" if tcount.get("flash", 0) >= 2 else "fade_black" if tcount.get("dip_to_black", 0) >= 2 else "cut"),
        "punch_ins": tcount.get("punch_in", 0) >= 2, "snap_to_beat": sound.get("cuts_on_beat_share", 0) >= 0.5,
        "music_bpm": sound.get("music_bpm_est"), "look": look, "split_screen": bool(split and split["speaker_in"] == "bottom"),
        "camera": "never still (framings + drift + sway)" if cam_summary.get("still", 0) < dur * .4 else "mostly locked-off"},
    "images": images, "stills": stills, "timeline": timeline,
}
_j = lambda o: o.item() if hasattr(o, "item") else str(o)
json.dump(res, open(f"{out}/analysis.json", "w"), indent=1, default=_j); print(json.dumps(res, default=_j))

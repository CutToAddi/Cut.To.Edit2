# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Find the cuts in a video, looking only at the moving picture: black bars (letterbox bands, a title area above
the picture, 4:3 inside 9:16) are cropped away first, so changes inside a small picture band are not missed."""
import re, subprocess
from collections import Counter
from cuttoedit.env import ffmpeg as _ff

FF = _ff()


def active_crop(src, seconds=12):
    """ffmpeg crop filter for the picture area when the video has black borders, else ''."""
    log = subprocess.run([FF, "-hide_banner", "-t", str(seconds), "-i", str(src), "-vf", "cropdetect=limit=24:round=2:reset=0",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", log)
    dims = re.search(r"Stream.*Video.*?, (\d{2,5})x(\d{2,5})", log)
    if not found or not dims: return ""
    w, h, x, y = (int(v) for v in Counter(found[len(found) // 3:] or found).most_common(1)[0][0])
    W, H = int(dims.group(1)), int(dims.group(2))
    if w < 64 or h < 64 or w * h > .92 * W * H: return ""
    return f"crop={w}:{h}:{x}:{y},"


def scene_cuts(src, thr=0.28, dur=None, min_gap=0.06):
    """Times (s) of every hard cut. Keeps very short shots (down to 2 frames)."""
    log = subprocess.run([FF, "-hide_banner", "-i", str(src), "-vf", f"{active_crop(src)}select='gt(scene,{thr})',showinfo",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    cuts = sorted(set(round(float(x), 3) for x in re.findall(r"pts_time:([\d.]+)", log)))
    out = []
    for c in cuts:
        if c < .05 or (dur and c > dur - .05): continue
        if out and c - out[-1] < min_gap: continue
        out.append(c)
    return out


# ------------------------------------------------------------------ reading the edit, not just the pixels
def small_frames(src, width=96):
    """Every frame, grey, small, black borders cropped away -> (frames uint8 [n,h,w], fps)."""
    import numpy as np
    from cuttoedit.env import duration
    crop = active_crop(src)
    log = subprocess.run([FF, "-hide_banner", "-i", str(src), "-t", "0.1", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r"Stream.*Video.*?, (\d{2,5})x(\d{2,5})", log); W, H = (int(m.group(1)), int(m.group(2))) if m else (1080, 1920)
    c = re.match(r"crop=(\d+):(\d+)", crop); cw, ch = (int(c.group(1)), int(c.group(2))) if c else (W, H)
    w = width; h = max(16, int(round(w * ch / cw / 2)) * 2)
    raw = subprocess.run([FF, "-v", "error", "-i", str(src), "-an", "-vf", f"{crop}scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (w * h)
    fr = np.frombuffer(raw, np.uint8)[: n * w * h].reshape(n, h, w)
    return fr, (n / max(1e-3, duration(src)) if n else 30.0)


def _ncc(a, b):
    import numpy as np
    a = a.astype(np.float32) - a.mean(); b = b.astype(np.float32) - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def _aligned(A, B):
    """Can B be reached from A by moving/zooming the camera? -> (best match 0..1, scale, (dx, dy))."""
    import numpy as np, cv2
    h, w = A.shape; fa, fb = A.astype(np.float32), B.astype(np.float32)
    best = (_ncc(fa, fb), 1.0, (0.0, 0.0))
    for s in (1.06, 1.12, 1.2, 1.3, 1.45, 1.6):
        for x, y, sc in ((fa, fb, s), (fb, fa, 1 / s)):
            M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, s); z = cv2.warpAffine(x, M, (w, h), borderMode=cv2.BORDER_REFLECT)
            v = _ncc(z, y)
            if v > best[0]: best = (v, sc, (0.0, 0.0))
    (dx, dy), resp = cv2.phaseCorrelate(fa, fb)
    if abs(dx) < w * .45 and abs(dy) < h * .45:
        M = np.float32([[1, 0, dx], [0, 1, dy]]); z = cv2.warpAffine(fa, M, (w, h), borderMode=cv2.BORDER_REFLECT)
        mx, my = int(abs(dx)) + 1, int(abs(dy)) + 1
        v = _ncc(z[my:h - my, mx:w - mx], fb[my:h - my, mx:w - mx]) if h - 2 * my > 8 and w - 2 * mx > 8 else -1
        if v > best[0]: best = (v, 1.0, (float(dx) / w, float(dy) / h))
    return best


def read_edit(src, dur=None, thr=0.2):
    """Every edit point in a video, read the way an editor would:
      cut        - the picture changes completely in one frame
      jump       - one-frame change, same framing (a jump cut)
      punch_in / punch_out - one-frame change to a zoomed version of the same picture
      dissolve   - over several frames, the picture is a MIX of the two shots
      mask       - over several frames, part of the screen shows the new shot and that part grows (wipe/shape reveal)
      blend      - a soft stylised change between two different shots (spin, streak, light...) that is neither
    and what is NOT an edit: camera moves (pans, whips inside one shot, continuous zooms) that only made the pixels
    change a lot. Returns {"events": [{t, type, dur?, dir?}], "camera_moves": [{t, kind, dur}], "fps"}."""
    import numpy as np, cv2
    fr, fps = small_frames(src)
    n = len(fr)
    if n < 4: return {"events": [], "camera_moves": [], "fps": fps}
    f32 = fr.astype(np.float32)
    d = np.concatenate([[0.0], np.abs(np.diff(f32, axis=0)).mean(axis=(1, 2))])
    loc = np.array([float(np.median(d[max(1, i - 8):i + 9])) for i in range(n)])
    # 1) one-frame changes: cuts, jump cuts, punch-ins (and the scene detector's own hits, if sharp)
    trig = set(int(round(c * fps)) for c in scene_cuts(src, thr, dur, min_gap=0.03))
    sharp = []
    for i in range(1, n):
        nb = np.concatenate([d[max(1, i - 4):i], d[i + 1:i + 5]])
        ratio = d[i] / (float(np.median(nb)) + 1.0) if len(nb) else 0
        if d[i] >= d[max(1, i - 1):i + 2].max() and ratio > 3.0 and (d[i] > 9 or (i in trig and d[i] > 5)):
            sharp.append(i)
    events, moves, taken = [], [], np.zeros(n, bool)
    for i in sharp:
        A, B = f32[i - 1], f32[i]
        match, scale, shift = _aligned(A, B)
        ty = "cut"
        if match > .82:
            if abs(scale - 1) > .03: ty = "punch_in" if scale > 1 else "punch_out"
            elif max(map(abs, shift)) < .05: ty = "jump"
            else: moves.append({"t": round(i / fps, 3), "kind": "shake", "dur": round(1 / fps, 3)}); continue
        events.append({"t": round(i / fps, 3), "type": ty}); taken[max(0, i - 2):i + 3] = True
    # 2) gradual changes: the picture a few frames apart is different, but no single frame jumps
    k = max(3, int(round(.2 * fps))); tiny = np.stack([cv2.resize(x, (24, 24 * x.shape[0] // x.shape[1] or 24)) for x in f32])
    chg = np.zeros(n)
    for i in range(k, n - k): chg[i] = 1 - _ncc(tiny[i - k], tiny[i + k])
    i = k
    while i < n - k:
        if chg[i] > .45 and not taken[max(0, i - k):i + k + 1].any():
            j = i
            while j + 1 < n - k and chg[j + 1] > .45 and not taken[j + 1]: j += 1
            a0, a1 = max(1, i - k + 1), min(n - 2, j + k - 1)            # the transition sits inside this window
            while a0 < a1 and d[a0] < 1.3 * loc[a0] + .5: a0 += 1
            while a1 > a0 and d[a1] < 1.3 * loc[a1] + .5: a1 -= 1
            A, B = f32[max(0, a0 - 1)], f32[min(n - 1, a1 + 1)]
            span = a1 - a0 + 1; t_mid = (a0 + a1 + 1) / 2 / fps
            match, scale, shift = _aligned(A, B)
            if match > .72:                                  # same picture, moved: the camera moved, nobody cut
                moves.append({"t": round(a0 / fps, 3), "kind": "zoom" if abs(scale - 1) > .03 else "pan", "dur": round(span / fps, 3)})
            elif span >= 2:
                mids = [f32[q] for q in range(a0, a1 + 1)]
                AB = A - B; den = float((AB * AB).sum()) + 1e-6
                alphas, resid, cover, mixed = [], [], [], []
                for M in mids:
                    al = float(np.clip(((M - B) * AB).sum() / den, 0, 1)); alphas.append(al)
                    resid.append(float(np.abs(M - (al * A + (1 - al) * B)).mean() / (np.abs(AB).mean() + 1e-6)))
                    nearB = (np.abs(M - B) < np.abs(M - A)).astype(np.float32); cover.append(float(nearB.mean()))
                    bl = cv2.blur(nearB, (5, 5)); mixed.append(float(((bl > .2) & (bl < .8)).mean()))
                mono_a = bool(np.all(np.diff(alphas) <= .1)) and alphas[0] - alphas[-1] > .35
                mono_c = bool(np.all(np.diff(cover) >= -.1)) and cover[-1] - cover[0] > .35
                if mono_a and float(np.median(resid)) < .45 and float(np.mean(mixed)) > .1:
                    events.append({"t": round(t_mid, 3), "type": "dissolve", "dur": round(span / fps, 3)})
                elif mono_c and float(np.mean(mixed)) < .25:
                    q = int(np.argmin([abs(c - .5) for c in cover])); nb_ = np.abs(mids[q] - B) < np.abs(mids[q] - A)
                    ys, xs = np.nonzero(nb_); h, w = nb_.shape
                    cx, cy = (xs.mean() / w - .5, ys.mean() / h - .5) if len(xs) else (0, 0)
                    dr = "iris" if max(abs(cx), abs(cy)) < .08 else (("from_left" if cx < 0 else "from_right") if abs(cx) > abs(cy)
                                                                   else ("from_top" if cy < 0 else "from_bottom"))
                    events.append({"t": round(t_mid, 3), "type": "mask", "dur": round(span / fps, 3), "dir": dr})
                else:
                    events.append({"t": round(t_mid, 3), "type": "blend", "dur": round(span / fps, 3)})
            taken[a0:a1 + 1] = True; i = j + k
        i += 1
    events = sorted([e for e in events if (not dur or .04 < e["t"] < dur - .04)], key=lambda e: e["t"])
    for e in events: e["motion"] = edit_motion(f32, d, fps, e["t"], e.get("dur"))
    return {"events": events, "camera_moves": moves, "fps": round(fps, 3)}


def edit_motion(f32, d, fps, t, span=None):
    """How the picture MOVES through one edit point, so a remake can copy the feel and not only the name:
    dx/dy = total travel of the picture across the edit (share of frame width/height, + = right/down),
    dir = left/right/up/down/none, speed = peak travel per frame, length = seconds the change is busy,
    profile = how the change builds and fades (11 values, 1 = the busiest frame)."""
    import numpy as np, cv2
    n = len(f32); c = int(round(t * fps)); half = max(3, int(round(((span or 0) / 2) * fps)) + 3)
    a, b = max(1, c - half), min(n - 1, c + half)
    h, w = f32[0].shape; dx = dy = 0.0; peak = 0.0
    win = np.hanning(w).astype(np.float32)[None, :] * np.hanning(h).astype(np.float32)[:, None]
    for j in range(a, b):
        if abs(j - c) <= 0 and not span: continue          # the cut frame itself has no motion, only a swap
        (sx, sy), resp = cv2.phaseCorrelate(f32[j - 1] * win, f32[j] * win)
        if resp < .05 or abs(sx) > w * .45 or abs(sy) > h * .45: continue
        dx += sx; dy += sy; peak = max(peak, float(np.hypot(sx / w, sy / h)))
    prof = d[max(1, c - 5):c + 6]
    prof = np.pad(prof, (0, 11 - len(prof))) if len(prof) < 11 else prof
    m = float(prof.max()) or 1.0; base = float(np.median(d[max(1, c - 15):c + 16]))
    busy = int((d[a:b + 1] > max(base * 1.6, .35 * float(d[a:b + 1].max()))).sum())
    tx, ty = dx / w, dy / h
    dr = "none" if max(abs(tx), abs(ty)) < .08 else (("right" if tx > 0 else "left") if abs(tx) >= abs(ty) else ("down" if ty > 0 else "up"))
    return {"dx": round(float(tx), 3), "dy": round(float(ty), 3), "dir": dr, "speed": round(peak, 3),
            "length": round(busy / fps, 3), "profile": [round(float(v) / m, 2) for v in prof]}

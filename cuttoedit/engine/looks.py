# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""What a viewer SEES, measured on the user's own computer (no models to download, no tokens):

  fingerprint(frame)        -> a small vector of how a frame looks (colour layout, edges, hues)
  alike(a, b)               -> 0..1: how much two moments look the same to a viewer (1 = a cut between them is invisible)
  shot_size(frame, face_h)  -> 'close' | 'medium' | 'wide' | 'detail'
  lab_quantiles(frames)     -> the shape of the colour: L, a, b curves (not just averages)
  finish(frames)            -> vignette strength and film grain
  text_style(frame, box)    -> colour, outline, weight, background box, capitals, condensed - of on-screen text
"""
import numpy as np, cv2

QS = [2, 10, 25, 50, 75, 90, 98]


def fingerprint(f):
    """f: small BGR frame (any size). -> float32 vector (grid colour 48 + edges 32 + hues 12)."""
    f = cv2.resize(f, (72, 128), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB).astype(np.float32)
    grid = cv2.resize(lab, (4, 4), interpolation=cv2.INTER_AREA).reshape(-1) / 255.0          # where colours sit
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag, ang = np.hypot(gx, gy), (np.arctan2(gy, gx) % np.pi)
    edges = []
    for cy in range(2):
        for cx in range(2):
            m = mag[cy * 64:(cy + 1) * 64, cx * 36:(cx + 1) * 36].ravel(); a = ang[cy * 64:(cy + 1) * 64, cx * 36:(cx + 1) * 36].ravel()
            h = np.bincount(np.minimum(7, (a / np.pi * 8).astype(int)), weights=m, minlength=8)
            edges.append(h / (h.sum() + 1e-6))
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
    hue = np.bincount(np.minimum(11, (hsv[:, 0] / 180 * 12).astype(int)), weights=hsv[:, 1], minlength=12)
    hue = hue / (hue.sum() + 1e-6)
    return np.concatenate([grid, np.concatenate(edges), hue]).astype(np.float32)


def alike(a, b):
    """0..1, 1 = looks the same (same place, same framing). Calibrated so different scenes land well below .6."""
    if a is None or b is None: return 0.0
    dg = float(np.abs(a[:48] - b[:48]).mean()) * 255 / 22          # ~22 Lab units apart = clearly different
    de = float(np.abs(a[48:80] - b[48:80]).sum()) / 4 / .9          # edge layout
    dh = float(np.abs(a[80:] - b[80:]).sum()) / 1.2                 # colour palette
    d = .55 * min(dg, 1.5) + .25 * min(de, 1.5) + .2 * min(dh, 1.5)
    return float(np.clip(1 - d, 0, 1))


def shot_size(f, face_h=None):
    """Shot size the way an editor names it. face_h = face height / frame height (None = no face)."""
    if face_h is not None and face_h == face_h:                    # not NaN
        if face_h >= .26: return "close"
        if face_h >= .11: return "medium"
        return "wide"
    sm = cv2.resize(f, (72, 128), interpolation=cv2.INTER_AREA); g = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
    lap = np.abs(cv2.Laplacian(g, cv2.CV_32F))
    cells = np.array([[lap[r * 43:(r + 1) * 43, c * 24:(c + 1) * 24].mean() for c in range(3)] for r in range(3)])
    centre, rim = cells[1, 1], (cells.sum() - cells[1, 1]) / 8
    if centre > 2.2 * rim and rim < 6: return "detail"             # one sharp thing, soft around it
    lab = cv2.resize(cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).astype(np.float32), (4, 4), interpolation=cv2.INTER_AREA).reshape(-1, 3)
    lit = lab[lab[:, 0] > 20]                                       # ignore black areas (night, letterbox)
    if len(lit) >= 6:
        spread = float(np.hypot(lit[:, 1].std(), lit[:, 2].std())); edges = float(cv2.Canny(g, 60, 140).mean())
        if spread < 3 or (edges < 13 and spread < 7): return "detail"   # one surface fills the frame: skin, water, fabric
    return "wide"


def lab_quantiles(frames):
    px = np.concatenate([cv2.cvtColor(f, cv2.COLOR_BGR2LAB).reshape(-1, 3) for f in frames]).astype(np.float32)
    return {c: [round(float(v), 1) for v in np.percentile(px[:, i], QS)] for i, c in enumerate("Lab")}


def quantile_dist(q1, q2):
    """Average distance (Lab units) between two colour shapes; a/b count 1.5x (tints are what people notice)."""
    if not q1 or not q2: return None
    dl = float(np.mean(np.abs(np.array(q1["L"]) - np.array(q2["L"]))))
    dab = float(np.mean(np.abs(np.array(q1["a"]) - np.array(q2["a"])))) + float(np.mean(np.abs(np.array(q1["b"]) - np.array(q2["b"]))))
    return (dl + 1.5 * dab) / 2


def finish(frames):
    """Vignette (how much darker the corners are than the middle) and grain (fine noise in flat areas)."""
    vig, grain = [], []
    for f in frames:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32); h, w = g.shape
        c = g[int(h * .3):int(h * .7), int(w * .3):int(w * .7)].mean()
        k = max(2, int(min(h, w) * .12))
        corners = np.mean([g[:k, :k].mean(), g[:k, -k:].mean(), g[-k:, :k].mean(), g[-k:, -k:].mean()])
        if c > 25: vig.append(max(0.0, 1 - corners / c))
        hp = g - cv2.GaussianBlur(g, (0, 0), 1.2); gr = np.abs(cv2.Sobel(cv2.GaussianBlur(g, (0, 0), 2), cv2.CV_32F, 1, 1))
        flat = gr < np.percentile(gr, 30)
        if flat.sum() > 50: grain.append(float(hp[flat].std()) / 255)
    v = float(np.median(vig)) if vig else 0.0; gn = float(np.median(grain)) if grain else 0.0
    return {"vignette": round(v, 3), "grain": round(gn, 4)}


def text_style(f, box):
    """Style of one line of on-screen text. f = BGR frame, box = (x, y, w, h) in that frame's pixels."""
    x, y, w, h = [int(v) for v in box]; H, W = f.shape[:2]
    p = max(2, h // 4); x0, y0, x1, y1 = max(0, x - p), max(0, y - p), min(W, x + w + p), min(H, y + h + p)
    roi = f[y0:y1, x0:x1].astype(np.float32); inner = f[y:y + h, x:x + w].astype(np.float32)
    if inner.size == 0 or roi.size == 0: return None
    ring = np.concatenate([roi[:p].reshape(-1, 3), roi[-p:].reshape(-1, 3), roi[:, :p].reshape(-1, 3), roi[:, -p:].reshape(-1, 3)])
    bg = np.median(ring, 0)
    d = np.linalg.norm(inner - bg, axis=2)
    mask = (d > max(40, np.percentile(d, 60))).astype(np.uint8)
    if mask.sum() < 12: return None
    core = d >= np.percentile(d[mask > 0], 70)                     # the letters' middle: thin text edges blend with the background
    txt = np.median(inner[(mask > 0) & core], 0) if ((mask > 0) & core).sum() >= 6 else np.median(inner[mask > 0], 0)
    dil = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=max(1, h // 18)) - mask
    rim = inner[dil > 0]
    lum = lambda c: float(.114 * c[0] + .587 * c[1] + .299 * c[2])
    outline = None
    if len(rim) > 10:
        rc = np.median(rim, 0)
        if abs(lum(rc) - lum(txt)) > 90 and abs(lum(rc) - lum(bg)) > 25: outline = rc
    box_bg = None
    bgpix = inner[(mask == 0) & (dil == 0)]
    if len(bgpix) > 20 and float(bgpix.std(0).mean()) < 14 and float(np.linalg.norm(np.median(bgpix, 0) - np.median(ring, 0))) > 30:
        box_bg = np.median(bgpix, 0)                                # a solid plate behind the words
    dt = cv2.distanceTransform(mask, cv2.DIST_L2, 3); stroke = 2 * float(dt[mask > 0].mean()) / max(1, h)
    rows = mask.sum(1).astype(np.float32); top = rows[:max(1, h // 4)].mean(); mid = rows[h // 4: 3 * h // 4].mean() + 1e-6
    n, _, st, _ = cv2.connectedComponentsWithStats(mask)
    widths = [s[2] / max(1, s[3]) for s in st[1:] if s[3] > .5 * h]
    ridge = (dt > 0) & (dt >= cv2.dilate(dt, np.ones((3, 3), np.float32)) - 1e-6); rv = dt[ridge]
    serif = bool(len(rv) > 30 and np.percentile(rv, 90) / max(float(np.percentile(rv, 25)), .5) >= 1.7)   # thick/thin strokes
    prof = np.convolve(mask.mean(1).astype(np.float32), np.ones(3, np.float32) / 3, "same"); body = prof > .3 * max(float(prof.max()), 1e-6)
    runs, k, bands = 0, 0, []
    while k < len(body):                                           # lines of text = separate bands of ink, top to bottom
        if body[k]:
            e = k
            while e + 1 < len(body) and body[e + 1]: e += 1
            if e - k + 1 >= max(2, h // 12): runs += 1; bands.append((k, e))
            k = e + 1
        else: k += 1
    if len(bands) > 1:                                             # capitals or not: judge on the first line only
        ink = np.where(prof > .02 * max(float(prof.max()), 1e-6))[0]; a0 = int(ink[0]) if len(ink) else 0; a1 = bands[0][1]
        L1 = mask[a0:a1 + 1].sum(1).astype(np.float32); q = max(1, len(L1) // 4)
        top, mid = L1[:q].mean(), L1[q:3 * q].mean() + 1e-6
    hexc = lambda c: "#%02x%02x%02x" % (int(c[2]), int(c[1]), int(c[0]))
    return {"color": hexc(txt), "outline": hexc(outline) if outline is not None else None,
            "box": hexc(box_bg) if box_bg is not None else None,
            "weight": 800 if stroke > .16 else 600 if stroke > .11 else 400 if stroke > .075 else 300,
            "caps": bool(top / mid > .62), "condensed": bool(widths and np.median(widths) < .5), "serif": serif,
            "lines": int(max(1, min(4, runs)))}


def merge_styles(styles):
    """One look from several samples of the same text (majority / median)."""
    styles = [s for s in styles if s]
    if not styles: return None
    pick = lambda k: max(set(s[k] for s in styles), key=[s[k] for s in styles].count)
    return {"color": pick("color"), "outline": pick("outline"), "box": pick("box"),
            "weight": int(np.median([s["weight"] for s in styles])), "caps": pick("caps"), "condensed": pick("condensed"),
            "serif": pick("serif") if all("serif" in s for s in styles) else False,
            "lines": int(np.median([s.get("lines", 1) for s in styles]))}

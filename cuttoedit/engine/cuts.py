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

# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Style Mixer colour looks, shared by the renderer and the mix-in menu (which shows each look on the user's own frame).
look_mixer(f, name, fi): f = BGR float 0..1 straight from the camera -> graded BGR float 0..1 (None = not a mixer look)."""
import os
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
def _ccd_lut():
    rows = np.loadtxt(os.path.join(HERE, "templates", "ccd-2004.cube"), skiprows=2)          # 1D curve, RGB rows
    return np.uint8(np.clip(rows[:, ::-1] * 255 + .5, 0, 255)).reshape(256, 1, 3)
_MIX = {}
_YX = {}
def _grid(h, w):
    if (h, w) not in _YX: _YX[(h, w)] = np.mgrid[-1:1:complex(h), -1:1:complex(w)].astype(np.float32)
    return _YX[(h, w)]
def _bloom(f, thr, amt):
    h, w = f.shape[:2]; b = cv2.resize(np.maximum(f - thr, 0), (w // 6, h // 6), interpolation=cv2.INTER_AREA)
    return f + cv2.resize(cv2.GaussianBlur(b, (0, 0), 4), (w, h)) * amt
def look_mixer(f, name, fi=0):
    """f: BGR float 0..1 straight from the camera. Returns graded BGR float 0..1, or None for the classic looks."""
    if name == "ccd_2004":                                    # Digicam Recap: compact-camera sharpening, grain, CCD 2004 curve
        if "ccd" not in _MIX: _MIX["ccd"] = _ccd_lut()
        h, w = f.shape[:2]; u = (np.clip(f, 0, 1) * 255).astype(np.uint8)
        sm = cv2.resize(u, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        sm = cv2.addWeighted(sm, 1.4, cv2.GaussianBlur(sm, (5, 5), 1.2), -.4, 0)
        sm = cv2.add(sm, np.random.default_rng(fi).normal(0, 4, sm.shape[:2] + (1,)).astype(np.int16).repeat(3, 2), dtype=cv2.CV_8U)
        u = cv2.LUT(cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR), _MIX["ccd"])
        return np.clip(_bloom(u.astype(np.float32) / 255, .8, .25), 0, 1)
    if name in ("director_amber", "director_blue", "director_mono"):   # Director's Cut: split warm / night blue / mono
        d = f * 255; g = (d * np.array([.114, .587, .299], np.float32)).sum(2, keepdims=True)
        if name == "director_amber": d = (g + .74 * (d - g)) * np.array([.56, .74, .95], np.float32) + np.array([-6, -12, -12], np.float32)
        elif name == "director_blue": d = (g + .66 * (d - g)) * np.array([.94, .82, .71], np.float32) + np.array([8, -2, -13], np.float32)
        else: d = np.repeat(g * .91 - 8, 3, 2)
        yy, xx = _grid(*d.shape[:2]); d = d * (1 - .22 * xx ** 2 - .14 * yy ** 2)[..., None]
        d = _bloom(d, 143, .45); d = np.clip(d, 0, 255)
        d = cv2.addWeighted(d, .68, cv2.GaussianBlur(d, (0, 0), 2.5), .32, 0)
        return np.clip(d / 255, 0, 1)
    if name in ("amber_skin", "steel"):                       # STRIDE: amber skin / steel-grey details
        d = f * 255
        if name == "steel": d = ((d * np.array([.13, .6, .27], np.float32)).sum(2, keepdims=True) - 105) * np.array([1.065, 1.09, 1.08], np.float32) + 93
        else: d = (d - 80) * np.array([.92, 1.089, 1.23], np.float32) + np.array([51, 63, 77], np.float32)
        yy, xx = _grid(*d.shape[:2]); d = d * (1 - .19 * (xx ** 2 + yy ** 2))[..., None] + 3
        return np.clip(d / 255, 0, 1)
    if name == "diary_muted":                                 # One Day: lifted blacks, gentle curve, a little desaturated
        if "diary" not in _MIX:
            x = np.arange(256) / 255
            _MIX["diary"] = np.clip(255 * (.021 + .91 * x ** 1.2)[:, None] * np.array([.992, .967, 1.015]), 0, 255).astype(np.uint8).reshape(256, 1, 3)
        u = cv2.LUT((np.clip(f, 0, 1) * 255).astype(np.uint8), _MIX["diary"])
        u = cv2.addWeighted(u, .84, cv2.cvtColor(cv2.cvtColor(u, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR), .16, 0)
        return u.astype(np.float32) / 255
    return None
MIXER_LOOKS = ("ccd_2004", "director_amber", "director_blue", "director_mono", "amber_skin", "steel", "diary_muted")
LOOK_NAMES = {"ccd_2004": "CCD 2004 (Digicam Recap)", "director_amber": "Director amber", "director_blue": "Director night blue",
              "director_mono": "Director mono", "amber_skin": "STRIDE amber skin", "steel": "STRIDE steel grey", "diary_muted": "One Day muted"}

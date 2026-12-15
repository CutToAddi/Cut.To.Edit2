# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""'Music like this': measure a reference song the user likes (a trend sound, a track they can't publish) and pick
the closest ORIGINAL Cut To Edit music - same tempo, similar energy and mood. The reference is only measured on the
user's computer; nothing from it is copied into the new track.

match(path) -> {"music_mood", "music_bpm", "measured": {...}, "why": "..."}"""
import subprocess
import numpy as np
from cuttoedit.env import ffmpeg as _ff
from cuttoedit.engine.beats import beat_times

FF = _ff()
SR = 22050


def _audio(path, seconds=75):
    raw = subprocess.run([FF, "-v", "error", "-t", str(seconds), "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def _key_mode(a):
    """Rough major/minor from a chroma profile (Krumhansl). Good enough to choose between bright and dark moods."""
    n = 1 << 14; hop = n // 2; chroma = np.zeros(12)
    win = np.hanning(n); f = np.fft.rfftfreq(n, 1 / SR); ok = (f > 60) & (f < 2000)
    pc = (np.round(12 * np.log2(f[ok] / 440)) + 9) % 12
    for i in range(0, max(1, len(a) - n), hop * 4):
        mag = np.abs(np.fft.rfft(a[i:i + n] * win))[ok]
        chroma += np.bincount(pc.astype(int), mag, 12)
    if chroma.sum() == 0: return "minor", 0.0
    maj = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    mnr = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    best = max(((np.corrcoef(chroma, np.roll(p, k))[0, 1], m) for k in range(12) for p, m in ((maj, "major"), (mnr, "minor"))))
    return best[1], round(float(best[0]), 2)


def measure(path):
    a = _audio(path)
    if len(a) < SR * 3: raise ValueError("that song is too short to measure - use at least a few seconds")
    dur = len(a) / SR
    b = np.array(beat_times(str(path), dur))
    bpm = float(60 / np.median(np.diff(b))) if len(b) > 8 else 100.0
    while bpm < 70: bpm *= 2
    while bpm > 180: bpm /= 2
    fr = 2048; frames = a[: len(a) // fr * fr].reshape(-1, fr)
    rms = np.sqrt((frames ** 2).mean(1)) + 1e-9
    spec = np.abs(np.fft.rfft(frames * np.hanning(fr), axis=1)); f = np.fft.rfftfreq(fr, 1 / SR)
    centroid = float((spec * f).sum(1).mean() / (spec.sum(1).mean() + 1e-9))
    bass = float(spec[:, f < 150].sum() / (spec.sum() + 1e-9))
    flux = np.maximum(np.diff(spec, axis=0), 0).sum(1); punch = float(np.mean(flux > np.median(flux) * 2.2))
    mode, conf = _key_mode(a)
    loud = float(20 * np.log10(np.median(rms)))
    return {"bpm": round(bpm, 1), "brightness_hz": round(centroid), "bass_share": round(bass, 3), "punch": round(punch, 3),
            "loudness_db": round(loud, 1), "mode": mode, "mode_confidence": conf, "seconds": round(dur, 1)}


def match(path):
    m = measure(path); bpm = m["bpm"]
    energetic = m["punch"] > .16 or m["loudness_db"] > -16
    bright = m["brightness_hz"] > 2300; heavy = m["bass_share"] > .3
    if bpm >= 128 and heavy and energetic: mood, why = "hype", "fast with heavy bass and hard hits"
    elif energetic and bright: mood, why = ("electronic", "driving, bright and punchy") if m["mode"] == "minor" else ("uplifting", "bright and energetic")
    elif energetic: mood, why = "premium", "steady drive with a polished, darker sound"
    elif bpm < 95 and not bright: mood, why = ("lofi", "slow, warm and soft") if m["mode"] == "major" else ("melancholic", "slow and soft")
    elif m["mode"] == "minor": mood, why = ("tense", "restrained") if not bright else ("mysterious", "with an airy top")
    else: mood, why = "documentary", "calm, open and major"
    if mood == "hype": bpm = bpm if bpm >= 120 else bpm * 2
    return {"music_mood": mood, "music_bpm": round(bpm), "measured": m,
            "why": f"{round(bpm)} BPM, {m['mode']}, {why} - an original track in that feel (nothing is copied from the song)"}

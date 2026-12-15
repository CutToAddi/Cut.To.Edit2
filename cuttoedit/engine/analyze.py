# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Measure a reference video so the AI can describe its style: cuts & pacing, pauses, music bed, SFX hits,
colour, plus a contact sheet and key frames for the AI to look at.
usage: python -m cuttoedit.engine.analyze ref.mp4 out_dir"""
import sys, os, re, json, subprocess, numpy as np, cv2
from cuttoedit.env import ffmpeg as _ff, duration as _dur
FF = _ff()
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
dur = _dur(src)

# cuts
from cuttoedit.engine.cuts import scene_cuts
cuts = scene_cuts(src, .28, dur)
bounds = [0.0] + cuts + [dur]; shots = np.diff(bounds)

# speech pauses + loudness floor (music bed indicator)
log = subprocess.run([FF, "-hide_banner", "-i", src, "-af", "silencedetect=n=-38dB:d=0.25", "-f", "null", "-"], capture_output=True, text=True).stderr
silences = len(re.findall(r"silence_start", log))
raw = subprocess.run([FF, "-v", "error", "-i", src, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768; sr = 16000; w = int(.05 * sr)
rms = np.array([np.sqrt(np.mean(a[i:i + w] ** 2)) + 1e-9 for i in range(0, len(a) - w, w)]); dbs = 20 * np.log10(rms)
floor, peak = float(np.percentile(dbs, 10)), float(np.percentile(dbs, 95))
# high-band transients ~ SFX hits / whooshes
spec_hi = []
for i in range(0, len(a) - 1024, 800):
    S = np.abs(np.fft.rfft(a[i:i + 1024] * np.hanning(1024))); spec_hi.append(S[300:].sum() / (S.sum() + 1e-9))
spec_hi = np.array(spec_hi); thr = np.percentile(spec_hi, 97)
hits = sorted(set(round(i * 800 / sr, 1) for i in np.where(spec_hi > thr)[0]))
hits = [h for k, h in enumerate(hits) if k == 0 or h - hits[k - 1] > 0.3]

# colour
cap = cv2.VideoCapture(src); n = int(cap.get(7)); hs, ss, vs = [], [], []
for f in np.linspace(0, n - 1, 24).astype(int):
    cap.set(1, int(f)); ok, fr = cap.read()
    if not ok: continue
    hsv = cv2.cvtColor(cv2.resize(fr, (90, 160)), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hs.append(np.median(hsv[:, 0]) * 2); ss.append(hsv[:, 1].mean() / 255); vs.append(hsv[:, 2].mean() / 255)

# contact sheet (2 fps) + 8 key frames
subprocess.run([FF, "-v", "error", "-y", "-i", src, "-vf", "fps=2,scale=150:-1,tile=8x8", "-frames:v", "1", f"{out}/contact_sheet.png"], check=True)
sel = "+".join(f"eq(n\\,{int(x * n)})" for x in np.linspace(0.05, 0.95, 8))
subprocess.run([FF, "-v", "error", "-y", "-i", src, "-vf", f"select='{sel}',scale=320:-1,tile=4x2", "-frames:v", "1", f"{out}/key_frames.png"], check=True)

res = {"duration_s": round(dur, 2), "cuts_s": cuts, "shots": len(shots), "avg_shot_s": round(float(shots.mean()), 2),
       "shortest_shot_s": round(float(shots.min()), 2), "speech_pauses_left_in": silences,
       "loudness_floor_db": round(floor, 1), "loudness_peak_db": round(peak, 1),
       "music_bed_likely": floor > -42, "sfx_transients_s": hits[:40],
       "colour": {"avg_hue_deg": round(float(np.median(hs)), 0), "saturation": round(float(np.mean(ss)), 2), "brightness": round(float(np.mean(vs)), 2)},
       "images": [f"{out}/contact_sheet.png", f"{out}/key_frames.png"]}
json.dump(res, open(f"{out}/analysis.json", "w"), indent=1); print(json.dumps(res))

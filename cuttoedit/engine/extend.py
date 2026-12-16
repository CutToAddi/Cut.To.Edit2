# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Insert 'breathing' pauses: freeze-frame + silent audio holds at chosen points, snapped to the quietest
moment nearby, then shift every time in the plan so graphics stay in sync.
usage: python3 extend.py cut.mp4 plan.json holds.json out_dir
holds.json: [{"at": 4.9, "dur": 1.4}, ...]  (times on the cut timeline)"""
from cuttoedit.env import ffmpeg as _ff, duration as _dur, HOME as _HOME, PARAKEET_DIR as _PK, SEG_MODEL as _SEG, SFX as _SFXDIR, chrome as _chrome
FF = _ff()
import sys, json, subprocess, numpy as np, cv2, os, wave
src, plan_p, holds_p, out = sys.argv[1:5]
os.makedirs(out, exist_ok=True)
holds = sorted(json.load(open(holds_p)), key=lambda h: h["at"])
SR, FPS = 48000, 30

raw = subprocess.run([FF, "-v", "error", "-i", src, "-ac", "2", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True).stdout
aud = np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.float32)
mono = aud.mean(1)
def quietest(t, win=0.15):
    a, b = int((t - win) * SR), int((t + win) * SR); hop = int(0.01 * SR)
    best = min(range(a, b - hop, hop), key=lambda i: np.sqrt(np.mean(mono[i:i + hop] ** 2)))
    return round(best / SR, 3)
for h in holds:
    if not h.get("exact"): h["at"] = quietest(h["at"])
    h["at"] = round(round(h["at"] * FPS) / FPS, 4)   # snap to a frame boundary so audio and video stay locked

# --- video: copy frames, repeat the frame at each hold point
cap = cv2.VideoCapture(src); W, H = int(cap.get(3)), int(cap.get(4))
enc = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                        "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p", f"{out}/ext_v.mp4"], stdin=subprocess.PIPE)
fi, hi, last = 0, 0, None
while True:
    ok, fr = cap.read()
    if not ok: break
    t = fi / FPS
    while hi < len(holds) and holds[hi]["at"] <= t:
        for _ in range(int(round(holds[hi]["dur"] * FPS))): enc.stdin.write((last if last is not None else fr).tobytes())
        hi += 1
    enc.stdin.write(fr.tobytes()); last = fr; fi += 1
while hi < len(holds):  # holds at the very end
    for _ in range(int(round(holds[hi]["dur"] * FPS))): enc.stdin.write(last.tobytes())
    hi += 1
enc.stdin.close(); enc.wait()

# --- audio: insert silence with 15 ms fades either side (no clicks)
parts, prev, f = [], 0, int(0.015 * SR)
ramp = np.linspace(1, 0, f)[:, None]
for h in holds:
    i = int(h["at"] * SR); seg = aud[prev:i].copy()
    if len(seg) > f: seg[-f:] *= ramp
    parts += [seg, np.zeros((int(round(h["dur"] * FPS)) * SR // FPS, 2), np.float32)]
    prev = i
tail = aud[prev:].copy(); parts.append(tail)
for k in range(2, len(parts), 2):  # fade-in after each hold
    if len(parts[k]) > f: parts[k][:f] *= ramp[::-1]
a = np.concatenate(parts).clip(-32768, 32767).astype(np.int16)
with wave.open(f"{out}/ext_a.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(a.tobytes())
subprocess.run([FF, "-v", "error", "-y", "-i", f"{out}/ext_v.mp4", "-i", f"{out}/ext_a.wav", "-c:v", "copy", "-af", "apad",
                "-c:a", "aac", "-b:a", "192k", "-shortest", f"{out}/ext.mp4"], check=True)     # audio padded: video sets the length

# --- remap every time value in the plan
def shift(t):
    return round(t + sum(h["dur"] for h in holds if h["at"] < t), 3)
TIME_KEYS = {"t", "t0", "t1", "head_at", "head1_at", "sub_at", "city_at", "mountain_at", "count_from", "count_to",
             "collapse_from", "collapse_to", "squeeze_from", "squeeze_to", "glow_at", "music_relief_at", "fold_at", "grow_from", "grow_to", "stamp_at", "accent_at"}
def walk(o):
    if isinstance(o, dict): return {k: (shift(v) if k in TIME_KEYS and isinstance(v, (int, float)) else walk(v)) for k, v in o.items()}
    if isinstance(o, list): return [walk(x) if not isinstance(x, (int, float)) else x for x in o]
    return o
plan = json.load(open(plan_p)); new = walk(plan)
new["blur_pops"] = [shift(x) for x in plan.get("blur_pops", [])]
new["glitches"] = [shift(x) for x in plan.get("glitches", [])]
new["holds"] = [{"at": shift(h["at"] - 1e-6) , "dur": h["dur"]} for h in holds]
json.dump(new, open(f"{out}/plan_ext.json", "w"), indent=1)
dur = _dur(f"{out}/ext.mp4")
print("holds at", [(h["at"], h["dur"]) for h in holds], "-> new length", round(dur, 2), "s")

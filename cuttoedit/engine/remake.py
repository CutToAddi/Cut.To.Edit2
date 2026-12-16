# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Remake a reel on the user's own clips: copy its rhythm shot by shot, match its colour, cut on the beat, and score
how close the result is.

Inputs: the reel's analysis.json timeline (from study.py: shots with length / how they start / camera move / colour,
beats, on-screen text moments, overall colour) and the user's clips. Nothing from the reel itself is reused - only
its measurements.

  scan_clip(path)            -> quality per moment (sharpness, motion, brightness, faces, speech) for picking shots
  plan_slots(tl, scans, ...) -> which part of which clip fills each of the reel's shots (best moments, no repeats)
  colour_lut(src, dst, ...)  -> a .cube colour transfer that makes a clip look like the reel (Reinhard, in Lab)
  build_montage(slots, out)  -> one 1080x1920/30fps video: graded shots in the reel's order and lengths, camera moves
  grade_clip(src, lut, out)  -> the same colour match applied to a whole clip (talking-to-camera remakes)
  measure(video)             -> cuts + colour of a finished video
  closeness(tl, measured, plan) -> 0-100 score per part (rhythm, cut timing, text, colour) + what to fix first"""
import json, os, re, subprocess
import numpy as np, cv2
from cuttoedit.env import ffmpeg as _ff, duration as _dur, FACE_MODEL

FF = _ff()
SW, SH = 90, 160            # scan size (9:16)


def _cover(f, w, h):
    """Scale + centre-crop a frame to w x h (any source orientation)."""
    H, W = f.shape[:2]; s = max(w / W, h / H)
    f = cv2.resize(f, (max(w, int(round(W * s))), max(h, int(round(H * s)))), interpolation=cv2.INTER_AREA)
    y, x = (f.shape[0] - h) // 2, (f.shape[1] - w) // 2
    return f[y:y + h, x:x + w]


def _lab_stats(frames):
    px = np.concatenate([cv2.cvtColor(f, cv2.COLOR_BGR2LAB).reshape(-1, 3) for f in frames]).astype(np.float32)
    L, A, Bc = px[:, 0], px[:, 1] - 128, px[:, 2] - 128
    hi, lo = L >= np.percentile(L, 85), L <= np.percentile(L, 15)
    grade = {"hi_ab": [round(float(A[hi].mean()), 1), round(float(Bc[hi].mean()), 1)],
             "lo_ab": [round(float(A[lo].mean()), 1), round(float(Bc[lo].mean()), 1)],
             "chroma": round(float(np.hypot(A, Bc).mean()), 1), "L_std": round(float(L.std()), 1), "L_mean": round(float(L.mean()), 1)}
    return {"mean": [round(float(x), 1) for x in px.mean(0)], "std": [round(float(x), 1) for x in px.std(0)], "grade": grade}


def _speech_share(path, dur):
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    if len(a) < 16000: return 0.0, []
    w = 1600; rms = np.array([np.sqrt(np.mean(a[i:i + w] ** 2)) + 1e-9 for i in range(0, len(a) - w, w)]); db = 20 * np.log10(rms)
    loud = db > max(-40, np.percentile(db, 20) + 10)
    return round(float(loud.mean()), 2), loud.tolist()


def scan_clip(path, rate=4.0):
    """Sample the clip `rate` times a second at low resolution and score every moment."""
    cap = cv2.VideoCapture(str(path)); fps = cap.get(5) or 30; dur = _dur(path)
    step = max(1, int(round(fps / rate))); fr, ts, i = [], [], 0
    while True:
        ok = cap.grab()
        if not ok: break
        if i % step == 0:
            ok, f = cap.retrieve()
            if ok: fr.append(_cover(f, SW, SH)); ts.append(i / fps)
        i += 1
    cap.release()
    if not fr: raise ValueError(f"couldn't read any frames from {os.path.basename(str(path))}")
    g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in fr]
    sharp = np.array([cv2.Laplacian(x, cv2.CV_32F).var() for x in g])
    motion = np.array([0.0] + [float(np.abs(g[k].astype(np.int16) - g[k - 1]).mean()) for k in range(1, len(g))])
    bright = np.array([float(x.mean()) / 255 for x in g])
    cuts = [ts[k] for k in range(1, len(g)) if motion[k] > max(28, 4 * np.median(motion) + 8)]   # scene changes inside the clip
    face = np.zeros(len(fr), bool); face_y = np.full(len(fr), np.nan)
    try:
        if FACE_MODEL.exists():
            det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (180, 320), 0.6, 0.3, 20)
            for k in range(0, len(fr), 2):
                _, fs = det.detect(cv2.resize(fr[k], (180, 320)))
                face[k:k + 2] = fs is not None and len(fs) > 0
                if fs is not None and len(fs): big = max(fs, key=lambda q: q[2] * q[3]); face_y[k:k + 2] = (big[1] + big[3] / 2) / 320
    except Exception:
        pass
    speech, _ = _speech_share(path, dur)
    return {"path": str(path), "dur": float(dur), "t": np.array(ts), "sharp": sharp, "motion": motion, "bright": bright,
            "face": face, "face_y": face_y, "cuts": cuts, "speech_share": speech, "frames": fr,
            "colour": _lab_stats(fr[::max(1, len(fr) // 16)])}


def _z(x):
    s = float(np.std(x)); return (x - float(np.mean(x))) / (s if s > 1e-6 else 1.0)


def snap_to_beats(shots, bpm, on_beat_all=False):
    """Move cut points onto our soundtrack's beat grid (beat k at k*60/bpm) where the reel's cut was on the beat."""
    if not bpm: return [s["d"] for s in shots]
    beat = 60.0 / float(bpm); t, out, ends = 0.0, [], np.cumsum([s["d"] for s in shots])
    for k, s in enumerate(shots):
        end = float(ends[k]); nxt = shots[k + 1] if k + 1 < len(shots) else None
        if nxt is not None and (on_beat_all or nxt.get("on_beat")):
            q = round(end / beat) * beat
            if abs(q - end) <= beat * .5 and q - t >= .25: end = q
        out.append(round(end - t, 3)); t = end
    fixed, carry = [], 0.0                              # never a zero or negative shot: fold it into the next one
    for d in out:
        d += carry; carry = 0.0
        if d < 1 / 30: carry = d; continue
        fixed.append(round(d, 3))
    if carry and fixed: fixed[-1] = round(fixed[-1] + carry, 3)
    return fixed


def plan_slots(tl, scans, bpm=None, snap=False, length=None):
    """Fill each of the reel's shots with the best unused moment from the user's clips.
    Score = sharp + steady/active as the shot needs + face when the reel shows one + brightness, minus reuse."""
    shots = [s for s in tl["shots"] if s["d"] >= 1 / 30 - 1e-6]              # keep every shot, even 1-2 frame flashes
    if length:                                            # target length: scale the reel's rhythm to fit
        k = float(length) / max(1e-3, sum(s["d"] for s in shots)); shots = [{**s, "d": s["d"] * k} for s in shots]
    durs = snap_to_beats(shots, bpm, snap) if bpm else [s["d"] for s in shots]
    if len(durs) < len(shots): shots = shots[:len(durs)]
    assert all(d > 0 for d in durs), "shot lengths must be positive"
    for sc in scans:
        sc["score"] = _z(np.log1p(sc["sharp"])) - .6 * np.clip(np.abs(sc["bright"] - .5) * 4 - 1, 0, None)
        sc["used"] = []
    slots, prev_clip = [], None
    fair = max(1, int(np.ceil(len(shots) / max(1, len(scans)))))
    for k, (s, d) in enumerate(zip(shots, durs)):
        best = None
        for ci, sc in enumerate(scans):
            if sc["dur"] < d + .05: continue
            T = sc["t"]; rate = len(T) / max(sc["dur"], 1e-3)
            for st in np.arange(0, sc["dur"] - d, .25):
                a, b = int(st * rate), max(int(st * rate) + 1, int((st + d) * rate))
                if any(st < u1 and st + d > u0 for u0, u1 in sc["used"]): continue
                if any(st + .08 < c < st + d - .08 for c in sc["cuts"]): continue       # don't straddle a scene change
                q = float(sc["score"][a:b].mean())
                mo = float(sc["motion"][a:b].mean())
                q += (-.04 * mo) if s.get("move") in ("still", "push_in", "pull_out") else (.02 * min(mo, 20))
                if s.get("face") is not None: q += .6 if bool(sc["face"][a:b].mean() > .5) == bool(s.get("face")) else -.3
                if ci == prev_clip and len(scans) > 1: q -= .35                         # vary the clips
                q -= .3 * max(0, len(sc["used"]) - fair + 1)                              # spread shots fairly over all clips
                q += .15 * (1 - st / max(sc["dur"], 1))                                    # slight bias to story order
                if best is None or q > best[0]: best = (q, ci, float(st))
        if best is None:                                  # ran out of fresh footage: allow re-use of the longest clip
            ci = int(np.argmax([sc["dur"] for sc in scans])); sc = scans[ci]
            st = float((k * 1.7) % max(.01, sc["dur"] - d)) if sc["dur"] > d else 0.0
            best = (-9, ci, st); d = min(d, sc["dur"])
        _, ci, st = best; scans[ci]["used"].append((st, st + d)); prev_clip = ci
        sc = scans[ci]; T = sc["t"]; rate = len(T) / max(sc["dur"], 1e-3); fy = sc["face_y"][int(st * rate):max(int(st * rate) + 1, int((st + d) * rate))]
        fy = float(np.nanmedian(fy)) if np.isfinite(fy).any() else None
        slots.append({"i": k, "d": round(float(d), 3), "clip": scans[ci]["path"], "in": round(st, 3), "out": round(st + d, 3),
                      "move": s.get("move", "still"), "in_type": s.get("in", "cut"), "on_beat": bool(s.get("on_beat")), "face_y": fy})
    return slots


def colour_lut(src, dst, path, strength=.85, size=17):
    """Write a 3D LUT (.cube) that gives a clip the reel's GRADE, not its content colours: highlight tint, shadow tint,
    colour strength (saturation) and contrast. These hardly depend on what was filmed, so a green garden clip gets the
    reel's warm highlights and punch without turning the whole picture yellow. Falls back to plain mean/std transfer."""
    g = np.linspace(0, 1, size, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")                 # .cube order: red changes fastest
    rgb = np.stack([r, gg, b], -1).reshape(-1, 1, 3)
    lab = cv2.cvtColor((rgb[..., ::-1] * 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    sg, dg = src.get("grade"), dst.get("grade")
    if sg and dg:
        L, A, B = lab[..., 0], lab[..., 1] - 128, lab[..., 2] - 128
        cr = float(np.clip(dg["chroma"] / max(sg["chroma"], 1), .7, 1.6))
        lr = float(np.clip(dg["L_std"] / max(sg["L_std"], 1), .75, 1.35))
        # brightness by a curve (gamma), so a bright room can become a moody reel without clipping highlights or
        # flattening shadows; then contrast around the new middle
        gam = float(np.clip(np.log(max(dg["L_mean"], 8) / 255) / np.log(min(max(sg["L_mean"], 8), 247) / 255), .55, 2.3))
        Lg = 255 * (L / 255) ** gam; mid = 255 * (sg["L_mean"] / 255) ** gam
        Ln = (Lg - mid) * lr + mid
        w = np.clip((L - 60) / 140, 0, 1); w = w * w * (3 - 2 * w)  # 0 in shadows -> 1 in highlights
        dhi = np.clip(np.array(dg["hi_ab"]) - np.array(sg["hi_ab"]) * cr, -22, 22)
        dlo = np.clip(np.array(dg["lo_ab"]) - np.array(sg["lo_ab"]) * cr, -16, 16)
        An = A * cr + w * dhi[0] + (1 - w) * dlo[0]; Bn = B * cr + w * dhi[1] + (1 - w) * dlo[1]
        out = np.stack([Ln, An + 128, Bn + 128], -1)
    else:
        sm, ss = np.array(src["mean"], np.float32), np.maximum(np.array(src["std"], np.float32), 1)
        dm, ds = np.array(dst["mean"], np.float32), np.array(dst["std"], np.float32)
        ratio = np.clip(ds / ss, .6, 1.6); shift = np.clip(dm - sm, [-45, -18, -18], [45, 18, 18])
        out = (lab - sm) * ratio + sm + shift
    out = lab + (out - lab) * strength
    res = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)[..., ::-1].reshape(-1, 3).astype(np.float32) / 255
    with open(path, "w") as fh:
        fh.write(f"LUT_3D_SIZE {size}\n")
        for row in res: fh.write(f"{row[0]:.5f} {row[1]:.5f} {row[2]:.5f}\n")
    return path


def _move_filter(move, d):
    """Camera move inside a shot, like the reel's: slow push in / pull out."""
    n = max(2, int(round(d * 30)))
    if move == "push_in": return f",zoompan=z='1+0.06*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    if move == "pull_out": return f",zoompan=z='1.06-0.06*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    return ""


def build_montage(slots, out, work, target=None, strength=.85, scans=None):
    """Cut every slot from its clip, colour-match it to the reel (and so to each other), add the camera move, join."""
    os.makedirs(work, exist_ok=True); parts = []
    stats = {sc["path"]: sc["colour"] for sc in (scans or [])}
    acc = 0.0; nf = {}
    for s in slots:                                        # frames from the running total, so cuts never drift
        a0 = int(round(acc * 30)); acc += s["d"]; nf[s["i"]] = max(1, int(round(acc * 30)) - a0)
    for s in slots:
        if s.get("black"):                                 # a black slot (e.g. Digicam Recap's black tail)
            o = os.path.join(work, f"shot_{s['i']:03d}.mp4"); parts.append(o)
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30", "-frames:v", str(nf[s["i"]]),
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", o], check=True)
            continue
        lut = None
        if target and s["clip"] in stats:
            lut = colour_lut(stats[s["clip"]], target, os.path.join(work, f"lut_{s['i']}.cube"), strength)
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"
        if lut: vf += f",lut3d=file='{lut.replace(os.sep, '/').replace(':', chr(92) + ':')}'"
        vf += _move_filter(s["move"], s["d"])
        o = os.path.join(work, f"shot_{s['i']:03d}.mp4"); parts.append(o)
        subprocess.run([FF, "-v", "error", "-y", "-ss", f"{s['in']:.3f}", "-t", f"{s['d'] + .1:.3f}", "-i", s["clip"], "-an", "-vf", vf,
                        "-frames:v", str(nf[s["i"]]), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                        "-pix_fmt", "yuv420p", o], check=True)
    lst = os.path.join(work, "shots.txt")
    with open(lst, "w") as fh: fh.write("".join(f"file '{p.replace(os.sep, '/')}'\n" for p in parts))
    total = sum(s["d"] for s in slots)
    subprocess.run([FF, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-f", "lavfi", "-t", f"{total:.3f}",
                    "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", out], check=True)
    return out


def grade_clip(src, lut, out):
    """Apply a colour match to a whole clip, keeping its sound (talking-to-camera remakes)."""
    subprocess.run([FF, "-v", "error", "-y", "-i", str(src), "-vf", f"lut3d=file='{str(lut).replace(os.sep, '/').replace(':', chr(92) + ':')}'",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-c:a", "copy", str(out)], check=True)
    return out


def frame_diffs(video, w=96, h=170):
    """How much the picture changes from each frame to the next (0-255), read once at low resolution."""
    raw = subprocess.run([FF, "-v", "error", "-i", str(video), "-an", "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8)[: (len(raw) // (w * h)) * w * h].reshape(-1, h, w).astype(np.int16)
    if len(fr) < 2: return np.zeros(len(fr)), 30.0
    d = np.concatenate([[0.0], np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))])
    return d, len(fr) / max(1e-3, _dur(video))


def verify_cuts(video, planned, win=3):
    """Check the cuts we PLACED (we know them to the frame) against the real picture: a cut counts as there when the
    picture jumps within `win` frames of it. Much more reliable than re-detecting cuts from scratch, which misses
    cuts between similar-looking shots and during camera moves. Returns (found cut times, missing cut times)."""
    d, fps = frame_diffs(video); found, missing = [], []
    for c in planned:
        i = int(round(c * fps))
        if i <= 0 or i >= len(d): missing.append(c); continue
        a, b = max(1, i - win), min(len(d), i + win + 1); k = a + int(np.argmax(d[a:b]))
        around = np.concatenate([d[max(1, i - 12):a], d[b:i + 13]])
        base = float(np.median(around)) if len(around) else 0.0
        if d[k] >= max(4.0, 2.2 * base + 1.5): found.append(round(k / fps, 3))
        else: missing.append(c)
    return found, missing


def measure(video, rate=4.0, planned=None, win=3):
    """Cuts and colour of a finished (or prepared) video. With `planned` (the cut times we built), the cuts are
    confirmed against the picture instead of guessed; without it they are detected like the reel's."""
    from cuttoedit.engine.cuts import scene_cuts
    sc = scan_clip(video, rate)
    fr = sc["frames"][::max(1, len(sc["frames"]) // 16)]
    st = np.stack(fr).max(axis=(0, 3)); rows, cols = np.where(st.max(1) > 26)[0], np.where(st.max(0) > 26)[0]
    if len(rows) >= 16 and len(cols) >= 16:                # colour of the picture only (a cinematic band's black bars excluded)
        gs = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in fr]); fill = np.median((gs > 20).mean(axis=2), axis=0) > .25
        ys = np.where(fill)[0]
        if len(ys) >= 16: sc["colour"] = _lab_stats([f[ys[0]:ys[-1] + 1] for f in fr])
    if planned is not None:
        found, missing = verify_cuts(video, planned, win)
        return {"dur": sc["dur"], "cuts": found, "missing": missing, "colour": sc["colour"], "how": "checked planned cuts"}
    return {"dur": sc["dur"], "cuts": scene_cuts(video, .28, sc["dur"]), "colour": sc["colour"], "how": "detected"}


def _lab_dist(a, b):
    """distance between two looks. With grade info: compares the grade (tints, colour strength, contrast) - not content."""
    ga, gb = a.get("grade"), b.get("grade")
    if ga and gb:
        d = np.array(ga["hi_ab"] + ga["lo_ab"] + [ga["chroma"], ga["L_std"] * .7, ga["L_mean"] * .4]) - \
            np.array(gb["hi_ab"] + gb["lo_ab"] + [gb["chroma"], gb["L_std"] * .7, gb["L_mean"] * .4])
        return float(np.sqrt((d ** 2).sum()))
    m = np.array(a["mean"]) - np.array(b["mean"]); s = np.array(a["std"]) - np.array(b["std"])
    return float(np.sqrt((m ** 2).sum() + .5 * (s ** 2).sum()))


def closeness(tl, got, plan=None, mode="montage"):
    """How close the remake is to the reel, 0-100 per part, plus the biggest thing to fix first."""
    rd = max(1e-3, sum(s["d"] for s in tl["shots"])); gd = max(1e-3, got["dur"])
    rc = np.cumsum([s["d"] for s in tl["shots"]])[:-1] / rd; gc = np.array(got["cuts"]) / gd
    parts = {}
    # rhythm: similar number of shots and shot-length pattern
    n_r, n_g = len(rc) + 1, len(gc) + 1
    parts["rhythm"] = round(100 * min(n_r, n_g) / max(n_r, n_g))
    # cut timing: each reel cut (as a share of the video) matched within 3% of the length
    missed = extra = 0
    if len(rc):
        hit = [bool(len(gc)) and float(np.min(np.abs(gc - c))) < .03 for c in rc]; parts["cut_timing"] = round(100 * sum(hit) / len(hit))
        missed = len(hit) - sum(hit)
        extra = sum(1 for c in gc if not len(rc) or float(np.min(np.abs(rc - c))) >= .03)
    else: parts["cut_timing"] = 100 if not len(gc) else 60; extra = len(gc)
    # colour: Lab distance between the reel and the result (0 = identical; 30+ = clearly different)
    if tl.get("colour_target") and got.get("colour"):
        parts["colour"] = round(max(0, 100 - 1.6 * _lab_dist(tl["colour_target"], got["colour"])))
    # text: caption height and size vs the reel's main caption
    caps = [e for e in tl.get("text", []) if e.get("kind") == "caption"]
    ys = [c.get("y") for c in (plan or {}).get("captions", []) if isinstance(c.get("y"), (int, float))]
    if caps and ys:                                      # text: where the captions sit vs the reel (sizes differ per style)
        ry = float(np.median([e["y"] for e in caps])) * 1920
        parts["text"] = round(max(0, 100 - abs(float(np.median(ys)) - ry) / 6))
    w = {"rhythm": .25, "cut_timing": .3, "colour": .25, "text": .2}
    tot = sum(w[k] for k in parts); score = round(sum(parts[k] * w[k] for k in parts) / tot)
    if len(rc) >= 3: score = min(score, round(35 + .65 * parts["cut_timing"]))     # missing the reel's cuts can't score high
    fix = min(parts, key=parts.get)
    tips = {"rhythm": "some of the reel's shots have no visible cut in your version (two very similar moments side by side) - "
                      "add a few more different clips, or accept it: the timing itself is exact",
            "cut_timing": "a few cuts don't show as a clear change of picture - usually two similar-looking moments next to "
                          "each other; more varied clips fix it. The tool already cuts frame-exact: don't re-time it by hand",
            "colour": "the clips were filmed in very different light from the reel; the match is already at full strength - "
                      "say so plainly. Clips shot in similar light get closer; don't regrade by hand",
            "text": "caption position or size differs from the reel - set captions y / size as the reel shows"}
    return {"score": score, "parts": parts, "missed_cuts": missed, "extra_cuts": extra,
            "fix_first": None if parts[fix] >= 85 else tips[fix]}

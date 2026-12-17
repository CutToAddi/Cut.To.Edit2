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
    if dur < 600:                                         # already-edited footage: find its own cuts frame-exactly
        try:
            from cuttoedit.engine.cuts import read_edit
            ev = read_edit(str(path), dur)["events"]
            cuts = sorted(set([round(e["t"], 3) for e in ev] + [round(e["t"] + s_ * (e.get("dur") or 0) / 2, 3)
                                                                   for e in ev for s_ in (-1, 1) if e.get("dur")]))
        except Exception:
            pass
    face = np.zeros(len(fr), bool); face_y = np.full(len(fr), np.nan); face_h = np.full(len(fr), np.nan)
    try:
        if FACE_MODEL.exists():
            det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (180, 320), 0.6, 0.3, 20)
            for k in range(0, len(fr), 2):
                _, fs = det.detect(cv2.resize(fr[k], (180, 320)))
                face[k:k + 2] = fs is not None and len(fs) > 0
                if fs is not None and len(fs):
                    big = max(fs, key=lambda q: q[2] * q[3]); face_y[k:k + 2] = (big[1] + big[3] / 2) / 320; face_h[k:k + 2] = big[3] / 320
    except Exception:
        pass
    from cuttoedit.engine.looks import fingerprint, shot_size, lab_quantiles
    fps_ = np.stack([fingerprint(f) for f in fr])                    # how each moment LOOKS (Shot Picker 2.0)
    sizes = [shot_size(f, None if np.isnan(face_h[k]) else float(face_h[k])) if k % 2 == 0 else None for k, f in enumerate(fr)]
    sizes = [z if z else sizes[k - 1] for k, z in enumerate(sizes)]
    speech, _ = _speech_share(path, dur)
    pick = fr[::max(1, len(fr) // 16)]
    return {"path": str(path), "dur": float(dur), "t": np.array(ts), "sharp": sharp, "motion": motion, "bright": bright,
            "face": face, "face_y": face_y, "face_h": face_h, "cuts": cuts, "speech_share": speech, "frames": fr,
            "fp": fps_, "size": sizes, "colour": {**_lab_stats(pick), "q": lab_quantiles(pick)}}


from cuttoedit.engine.looks import alike  # noqa: E402


def _z(x):
    s = float(np.std(x)); return (x - float(np.mean(x))) / (s if s > 1e-6 else 1.0)


FPS_OUT = 30


def frame_exact(durs, fps=FPS_OUT):
    """Shot lengths on the frame grid, from the running total (no drift), every shot at least 1 frame, none dropped."""
    out, acc, prev = [], 0.0, 0
    for d in durs:
        acc += max(0.0, float(d)); e = max(prev + 1, int(round(acc * fps)))
        out.append(round((e - prev) / fps, 4)); prev = e
    return out


def snap_to_beats(shots, bpm, on_beat_all=False, fps=FPS_OUT):
    """Move cut points onto our soundtrack's beat grid (beat k at k*60/bpm) where the reel's cut was on the beat.
    Keeps ONE duration per reel shot (never drops or merges a shot): a cut only moves when both shots around it keep at
    least 2 frames, and every cut lands on a whole frame."""
    d0 = [float(s["d"]) for s in shots]
    if not bpm: return frame_exact(d0, fps)
    beat = 60.0 / float(bpm); ends = list(np.cumsum(d0)); orig = ends[:]; mn = 2.0 / fps
    for k in range(len(shots) - 1):
        nxt = shots[k + 1]
        if not (on_beat_all or nxt.get("on_beat")): continue
        q = round(ends[k] / beat) * beat; prev = ends[k - 1] if k else 0.0
        room = max(mn, .35 * min(d0[k], d0[k + 1]))         # a flash stays a flash: move a cut only a little
        if abs(q - ends[k]) <= min(beat * .5, room) and q - prev >= mn and orig[k + 1] - q >= mn: ends[k] = q
    return frame_exact(np.diff([0.0] + ends), fps)


def _fit(sc, d):
    """How to fill d seconds from clip sc: (start, speed, hold). Clips that are too short are slowed down (to half speed
    at most) and then hold their last frame - the timeline itself never gets shorter."""
    if sc["dur"] >= d + .05: return 0.0, 1.0, 0.0
    sp = max(.5, sc["dur"] / max(d, 1e-3)); hold = max(0.0, d - sc["dur"] / sp)
    return 0.0, round(sp, 3), round(hold, 3)


LOOKALIKE = .6          # above this, two moments look like "the same shot" to a viewer (calibrated on real reels)
LOOKALIKE_COST = 1.2
SIZE_BONUS = .35
NEAR_SIZE = [{"close", "medium"}, {"medium", "wide"}, {"close", "detail"}]


def plan_slots(tl, scans, bpm=None, snap=False, length=None, locks=None):
    """Fill each of the reel's shots with the best unused moment from the user's clips.
    Score = sharp + steady/active as the shot needs + face when the reel shows one + brightness, minus reuse.
    Shot roles from the reel steer the pick: an ACTION shot gets a moment with movement, a REACTION shot a calm moment
    with a face, right after the action. locks = {shot_number(1-based): {"clip": path, "in": seconds}} pins footage."""
    shots = [s for s in tl["shots"] if s["d"] >= 1 / FPS_OUT - 1e-6]          # keep every shot, even 1-2 frame flashes
    if length:                                            # target length: scale the reel's rhythm to fit
        k = float(length) / max(1e-3, sum(s["d"] for s in shots)); shots = [{**s, "d": s["d"] * k} for s in shots]
    durs = snap_to_beats(shots, bpm, snap) if bpm else frame_exact([s["d"] for s in shots])
    assert len(durs) == len(shots) and all(d > 0 for d in durs), "every shot keeps a positive length"
    locks = {int(k): v for k, v in (locks or {}).items()}
    for sc in scans:
        sc["score"] = _z(np.log1p(sc["sharp"])) - .6 * np.clip(np.abs(sc["bright"] - .5) * 4 - 1, 0, None)
        sc["used"] = []
    by_path = {sc["path"]: ci for ci, sc in enumerate(scans)}
    for sc in scans:                                     # tiny thumbnails: is the next moment visibly different?
        if "thumb" not in sc: sc["thumb"] = np.stack([cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (12, 21)) for f in sc["frames"]]).astype(np.float32)
    last_thumb = last_fp = None
    for n, lk in locks.items():                          # locked footage is reserved first
        if 1 <= n <= len(shots) and lk.get("clip") in by_path:
            scans[by_path[lk["clip"]]]["used"].append((float(lk.get("in", 0)), float(lk.get("in", 0)) + durs[n - 1]))
    slots, prev_clip, notes = [], None, []
    fair = max(1, int(np.ceil(len(shots) / max(1, len(scans)))))
    prev_role = None
    for k, (s, d) in enumerate(zip(shots, durs)):
        role = s.get("role"); lk = locks.get(k + 1)
        if lk and lk.get("clip") in by_path:
            ci = by_path[lk["clip"]]; st = float(lk.get("in", 0)); sc = scans[ci]
            sp, hold = (1.0, 0.0) if sc["dur"] - st >= d else (_fit({"dur": max(.05, sc["dur"] - st)}, d)[1:])
            best = (9, ci, st, sp, hold)
        else:
            best = None
            for ci, sc in enumerate(scans):
                if sc["dur"] < d + .05: continue
                T = sc["t"]; rate = len(T) / max(sc["dur"], 1e-3)
                for st in np.arange(0, sc["dur"] - d, .25):
                    a, b = int(st * rate), max(int(st * rate) + 1, int((st + d) * rate))
                    if any(st < u1 and st + d > u0 for u0, u1 in sc["used"]): continue
                    if any(st + .02 < c < st + d - .02 for c in sc["cuts"]): continue       # never show the clip's own cut
                    q = float(sc["score"][a:b].mean())
                    mo = float(sc["motion"][a:b].mean())
                    q += (-.04 * mo) if s.get("move") in ("still", "push_in", "pull_out") else (.02 * min(mo, 20))
                    fc = bool(sc["face"][a:b].mean() > .5)
                    if s.get("hit"): q += .06 * min(float(sc["motion"][a:a + 2].mean()), 20)          # moving right on the hit
                    if role == "action": q += .04 * min(mo, 20) - (.4 if mo < 2 else 0)            # something happens
                    elif role == "reaction": q += (.8 if fc else -.5) - .05 * min(mo, 20)            # a face, calm
                    elif s.get("face") is not None: q += .6 if fc == bool(s.get("face")) else -.3
                    if role == "reaction" and prev_role == "action" and ci == prev_clip: q -= .2       # cut to someone else
                    if ci == prev_clip and len(scans) > 1: q -= .35                         # vary the clips
                    q -= .3 * max(0, len(sc["used"]) - fair + 1)                              # spread shots fairly over all clips
                    q += .15 * (1 - st / max(sc["dur"], 1))                                    # slight bias to story order
                    if last_thumb is not None:                    # a cut must READ as a cut: avoid a look-alike of the last shot
                        diff = float(np.abs(sc["thumb"][a] - last_thumb).mean())
                        q -= .9 * max(0.0, 1 - diff / (14 if d < .3 else 8))
                        if last_fp is not None:                   # ...as a viewer sees it: same place, same framing, same colours
                            q -= LOOKALIKE_COST * max(0.0, alike(sc["fp"][a], last_fp) - LOOKALIKE) / (1 - LOOKALIKE)
                    want = s.get("size")                          # same shot size as the reel: close for close, wide for wide
                    if want and sc.get("size"):
                        got = sc["size"][min(len(sc["size"]) - 1, (a + b) // 2)]
                        q += SIZE_BONUS if got == want else (SIZE_BONUS * .3 if {got, want} in NEAR_SIZE else -SIZE_BONUS * .4)
                    if best is None or q > best[0]: best = (q, ci, float(st), 1.0, 0.0)
            if best is None:                              # not enough fresh footage: reuse the clip that fits best -
                ci = int(np.argmax([sc["dur"] for sc in scans])); sc = scans[ci]           # the shot keeps its full length
                if sc["dur"] >= d + .05:
                    st = float((k * 1.7) % max(.01, sc["dur"] - d)); best = (-9, ci, st, 1.0, 0.0)
                else:
                    _, sp, hold = _fit(sc, d); best = (-9, ci, 0.0, sp, hold)
                    notes.append(f"shot {k + 1}: your longest clip is {sc['dur']:.1f}s for a {d:.1f}s shot - played at "
                                 f"{int(sp * 100)}% speed" + (f" and held for {hold:.1f}s" if hold else ""))
        _, ci, st, sp, hold = best; sc = scans[ci]
        src_len = d * sp - hold * sp if hold else d * sp
        e_ = min(len(sc["thumb"]) - 1, int((st + src_len) * len(sc["t"]) / max(sc["dur"], 1e-3)))
        last_thumb = sc["thumb"][e_]; last_fp = sc["fp"][e_] if "fp" in sc else None
        sc["used"].append((st, st + src_len)); prev_clip = ci; prev_role = role
        T = sc["t"]; rate = len(T) / max(sc["dur"], 1e-3); fy = sc["face_y"][int(st * rate):max(int(st * rate) + 1, int((st + src_len) * rate))]
        fy = float(np.nanmedian(fy)) if np.isfinite(fy).any() else None
        slots.append({"i": k, "d": d, "clip": sc["path"], "in": round(st, 3), "out": round(st + src_len, 3),
                      "speed": sp, "hold": hold, "locked": bool(lk), "role": role,
                      "move": s.get("move", "still"), "in_type": s.get("in", "cut"), "in_dur": s.get("in_dur"),
                      "on_beat": bool(s.get("on_beat")), "face_y": fy, "want_size": s.get("size"),
                      "size": (sc.get("size") or [None])[min(len(sc.get("size") or [0]) - 1, int((st + src_len / 2) * rate))],
                      "in_motion": s.get("in_motion")})
    if notes: slots[0]["notes"] = notes
    return slots


def check_footage(tl, scans):
    """Before editing: can these clips make this reel? Compares what the reel NEEDS (shot sizes, how many different
    looks, length) with what the footage HAS, and says plainly what would raise the score."""
    from cuttoedit.engine.looks import alike
    shots = tl.get("shots") or []
    need = {}
    for s in shots: need[s.get("size") or "any"] = need.get(s.get("size") or "any", 0) + 1
    have = {}; reps = []; total = 0.0
    for sc in scans:
        total += sc["dur"]
        for z in (sc.get("size") or []): have[z] = have.get(z, 0) + 1
        for k in range(0, len(sc.get("fp", [])), 2):                    # distinct looks across all clips (every half second)
            f = sc["fp"][k]
            if not any(alike(f, r) > LOOKALIKE for r in reps): reps.append(f)
    nh = max(1, sum(have.values())); share = {z: round(v / nh, 2) for z, v in have.items()}
    reel_looks = tl.get("looks") or min(len(shots), 12)
    advice, gaps = [], 0
    for z, n in sorted(need.items(), key=lambda x: -x[1]):
        if z == "any" or n < max(2, .15 * len(shots)): continue
        if share.get(z, 0) < .08:
            near = {"close": "medium", "medium": "close or wide", "wide": "medium", "detail": "close"}[z]
            advice.append(f"The reel has {n} {z} shots but your clips have almost none - those will use {near} shots instead. "
                          f"Adding 2-3 {z} clips" + {"close": " (faces, hands, objects filling the frame)", "wide": " (the whole place, people small in frame)",
                                                      "detail": " (texture: skin, water, fabric, food up close)", "medium": " (waist-up)"}[z]
                          + " would bring it closer."); gaps += n
    if len(reps) < min(reel_looks, len(shots)) * .6:
        advice.append(f"The reel cuts between {reel_looks} different-looking shots; your clips give about {len(reps)}. Neighbouring "
                      "shots will look alike, so some cuts won't read. More variety (another place, angle or light) fixes that.")
    reel_len = sum(s["d"] for s in shots)
    if total < reel_len * 1.3:
        advice.append(f"You have {total:.0f}s of footage for a {reel_len:.0f}s reel - some moments will repeat or slow down. "
                      f"About {reel_len * 2:.0f}s gives the picker room to choose.")
    ready = 100 - 40 * gaps / max(1, len(shots)) - 30 * max(0, 1 - len(reps) / max(1, min(reel_looks, len(shots)) * .6)) \
            - 20 * max(0, 1 - total / max(1e-3, reel_len * 1.3))
    return {"ready": int(round(max(0, min(100, ready)))), "reel_needs": need, "your_clips": share,
            "different_looks": {"reel": reel_looks, "yours": len(reps)}, "footage_seconds": round(total, 1),
            "advice": advice or ["Your footage covers what this reel needs."]}


def _curve(x, src_q, dst_q, lo, hi):
    """Monotone tone curve through the colour quantiles (src -> dst), gentle at the ends, slope kept in 0.25..2.5."""
    xs = np.array([lo] + list(src_q) + [hi], np.float32); ys = np.array([lo] + list(dst_q) + [hi], np.float32)
    xs = np.maximum.accumulate(xs + np.arange(len(xs)) * 1e-3); ys = np.maximum.accumulate(ys)
    for i in range(1, len(xs)):                                  # limit steepness so no band of tones gets crushed
        dx = max(xs[i] - xs[i - 1], 1e-3); ys[i] = ys[i - 1] + np.clip(ys[i] - ys[i - 1], .25 * dx, 2.5 * dx)
    ys = lo + (ys - lo) * (hi - lo) / max(float(ys[-1]) - lo, 1e-3)
    return np.interp(x, xs, ys).astype(np.float32)


def colour_lut(src, dst, path, strength=.85, size=33):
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
        sq, dq = src.get("q"), dst.get("q")
        if sq and dq:                                   # Colour Matcher 2.0: copy the SHAPE of the tones, not only the averages
            Lq = _curve(L, sq["L"], dq["L"], 0, 255)
            Ln = .8 * Lq + .2 * Ln                     # the tone curve leads; the gamma/contrast guess keeps it smooth
            An = .7 * An + .3 * (_curve(A + 128, sq["a"], dq["a"], 0, 255) - 128)    # tints: a little of the full shape,
            Bn = .7 * Bn + .3 * (_curve(B + 128, sq["b"], dq["b"], 0, 255) - 128)    # most from the content-free grade
        hue = np.degrees(np.arctan2(B, A)); ch = np.hypot(A, B)
        skin = np.clip(1 - np.abs(hue - 52) / 28, 0, 1) * np.clip((ch - 6) / 8, 0, 1) * np.clip(1 - (ch - 40) / 15, 0, 1)
        k_ = 1 - .6 * skin                               # skin keeps most of its own colour: people never turn orange or green
        An = A + (An - A) * k_; Bn = B + (Bn - B) * k_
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


def build_montage(slots, out, work, target=None, strength=.85, scans=None, only=None):
    """Cut every slot from its clip, colour-match it to the reel (and so to each other), add the camera move, join.
    only = shot numbers to rebuild (the Fix loop); the other shots are reused from the last build."""
    os.makedirs(work, exist_ok=True); parts = []
    stats = {sc["path"]: sc["colour"] for sc in (scans or [])}
    acc = 0.0; nf = {}
    for s in slots:                                        # frames from the running total, so cuts never drift
        a0 = int(round(acc * 30)); acc += s["d"]; nf[s["i"]] = max(1, int(round(acc * 30)) - a0)
    for s in slots:
        o_ = os.path.join(work, f"shot_{s['i']:03d}.mp4")
        if only is not None and s["i"] not in only and os.path.exists(o_):
            parts.append(o_); continue
        if s.get("black"):                                 # a black slot (e.g. Digicam Recap's black tail)
            o = os.path.join(work, f"shot_{s['i']:03d}.mp4"); parts.append(o)
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=1080x1920:r=30", "-frames:v", str(nf[s["i"]]),
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", o], check=True)
            continue
        lut = None
        if target and s["clip"] in stats:
            lut = colour_lut(stats[s["clip"]], target, os.path.join(work, f"lut_{s['i']}.cube"), strength)
        sp, hold = float(s.get("speed") or 1.0), float(s.get("hold") or 0.0)
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
        if sp < .999: vf += f",setpts=PTS/{sp:.4f}"           # too-short clip: slow it down instead of shortening the edit
        vf += ",fps=30"
        if hold > 0: vf += f",tpad=stop_mode=clone:stop_duration={hold + .2:.3f}"   # ...then hold its last frame
        if lut: vf += f",lut3d=file='{lut.replace(os.sep, '/').replace(':', chr(92) + ':')}'"
        vf += _move_filter(s["move"], s["d"])
        o = os.path.join(work, f"shot_{s['i']:03d}.mp4"); parts.append(o)
        need = (s["d"] - hold) * sp + .1
        subprocess.run([FF, "-v", "error", "-y", "-ss", f"{s['in']:.3f}", "-t", f"{need:.3f}", "-i", s["clip"], "-an", "-vf", vf,
                        "-frames:v", str(nf[s["i"]]), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                        "-pix_fmt", "yuv420p", o], check=True)
    lst = os.path.join(work, "shots.txt")
    with open(lst, "w") as fh: fh.write("".join(f"file '{p.replace(os.sep, '/')}'\n" for p in parts))
    frames = sum(nf.values()); total = frames / 30
    # silent track sized to the video (an INPUT length, no -shortest): trimming to the audio used to drop the last frames
    subprocess.run([FF, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-f", "lavfi", "-t", f"{total:.4f}",
                    "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", out], check=True)
    return out


def repick(slots, scans, bad, avoid_used=True):
    """Fix loop step: for each shot whose cut didn't read on screen, choose another moment that looks as DIFFERENT as
    possible from both neighbours while still suiting the shot (sharp, right size, not used elsewhere)."""
    changed = []
    for i in bad:
        if i >= len(slots) or slots[i].get("black") or slots[i].get("locked"): continue
        sl = slots[i]; d = sl["d"]
        nb = [(j, slots[j]) for j in (i - 1, i + 1) if 0 <= j < len(slots) and not slots[j].get("black")]

        def fp_at(s_, t):
            sc = next(x for x in scans if x["path"] == s_["clip"]); r = len(sc["t"]) / max(sc["dur"], 1e-3)
            return sc["fp"][min(len(sc["fp"]) - 1, int(t * r))]
        ends = [fp_at(n, n["out"] if j < i else n["in"]) for j, n in nb if "fp" in next(x for x in scans if x["path"] == n["clip"])]
        best = None
        for sc in scans:
            if sc["dur"] < d + .05 or "fp" not in sc: continue
            r = len(sc["t"]) / max(sc["dur"], 1e-3)
            used = [(x["in"], x["out"]) for x in slots if x is not sl and x.get("clip") == sc["path"]]
            for st in np.arange(0, sc["dur"] - d, .25):
                if avoid_used and any(st < u1 and st + d > u0 for u0, u1 in used): continue
                if any(st + .02 < c < st + d - .02 for c in sc["cuts"]): continue
                a, b = int(st * r), max(int(st * r) + 1, int((st + d) * r))
                look = max([alike(sc["fp"][a], e) for e in ends] + [alike(sc["fp"][min(len(sc["fp"]) - 1, b - 1)], e) for e in ends] or [0])
                q = -2.0 * look + .3 * float(np.tanh(sc["score"][a:b].mean())) if "score" in sc else -2.0 * look
                want = sl.get("want_size")
                if want and sc.get("size"): q += .25 if sc["size"][min(len(sc["size"]) - 1, (a + b) // 2)] == want else 0
                if best is None or q > best[0]: best = (q, sc, float(st))
        if best and (best[1]["path"] != sl["clip"] or abs(best[2] - sl["in"]) > .2):
            _, sc, st = best; sl.update({"clip": sc["path"], "in": round(st, 3), "out": round(st + d, 3), "speed": 1.0, "hold": 0.0})
            changed.append(i)
    return changed


def fix_loop(slots, scans, out, work, target, strength, score_fn, rounds=3, budget_s=120):
    """Build -> Judge -> fix the weakest part -> rebuild only what changed, up to `rounds` times or `budget_s` seconds.
    Fixes: invisible cuts get new footage (repick), weak colour tries another strength. Keeps the BEST version.
    score_fn(video_path) -> judge result (with 'invisible_at' = planned cut indexes that didn't read)."""
    import time, shutil
    t0 = time.time(); build_montage(slots, out, work, target, strength, scans)
    res = score_fn(out); best = (res["score"], [dict(x) for x in slots], strength); hist = [res["score"]]; repicked = 0
    keep = out + ".best.mp4"; shutil.copyfile(out, keep)
    for _ in range(rounds):
        if time.time() - t0 > budget_s or res["score"] >= 95: break
        parts = res["parts"]; changed = []
        if parts.get("cuts_visible", 100) < 95 and res.get("invisible_at"):
            bad = sorted({j + 1 for j in res["invisible_at"]})          # the shot AFTER an invisible cut gets new footage
            changed = repick(slots, scans, bad)
        new_strength = strength
        if target and parts.get("colour", 100) < 85 and strength < 1:
            new_strength = min(1.0, strength + .15)
        if not changed and new_strength == strength: break
        only = set(changed) if new_strength == strength else None
        build_montage(slots, out, work, target, new_strength, scans, only=only)
        res2 = score_fn(out); hist.append(res2["score"])
        if res2["score"] >= best[0]:
            best = (res2["score"], [dict(x) for x in slots], new_strength); shutil.copyfile(out, keep); strength = new_strength; res = res2
            repicked += len(changed)
        else:                                                           # worse: go back
            for k_, v in enumerate(best[1]): slots[k_].clear(); slots[k_].update(v)
            strength = best[2]; break
    shutil.move(keep, out)
    for k_, v in enumerate(best[1]): slots[k_].clear(); slots[k_].update(v)
    return {"score": best[0], "history": hist, "strength": best[2], "repicked": repicked, "seconds": round(time.time() - t0, 1)}


def count_frames(video):
    """Exact number of video frames (decoded with ffmpeg - no ffprobe needed)."""
    log = subprocess.run([FF, "-hide_banner", "-i", str(video), "-map", "0:v:0", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"frame=\s*(\d+)", log)
    return int(m[-1]) if m else None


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


def _finish_of(video, n=8):
    """Vignette + grain of a video, measured like the reel's (360x640, picture only)."""
    from cuttoedit.engine.looks import finish
    cap = cv2.VideoCapture(str(video)); N = int(cap.get(7) or 0); fr = []
    for k in np.linspace(3, max(3, N - 3), n).astype(int):
        cap.set(1, int(k)); ok, f = cap.read()
        if not ok: continue
        f = cv2.resize(f, (360, 640), interpolation=cv2.INTER_AREA)
        rows = np.where((cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) > 20).mean(1) > .25)[0]
        fr.append(f[rows[0]:rows[-1] + 1] if len(rows) > 40 else f)
    cap.release()
    return finish(fr) if fr else None


def measure_light(video, planned, win=3):
    """Fast check for the Fix loop: which planned cuts read on screen, plus colour shape and finish (no full scan)."""
    from cuttoedit.engine.looks import lab_quantiles
    found, missing = verify_cuts(video, planned, win)
    cap = cv2.VideoCapture(str(video)); N = int(cap.get(7) or 0); fr = []
    for k in np.linspace(3, max(3, N - 3), 16).astype(int):
        cap.set(1, int(k)); ok, f = cap.read()
        if ok: fr.append(_cover(f, SW, SH))
    cap.release()
    gs = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in fr]); ys = np.where(np.median((gs > 20).mean(axis=2), axis=0) > .25)[0]
    pic = [f[ys[0]:ys[-1] + 1] for f in fr] if len(ys) >= 16 else fr
    col = {**_lab_stats(pic), "q": lab_quantiles(pic), "finish": _finish_of(video)}
    miss = set(round(m, 3) for m in missing)
    return {"dur": N / 30 if N else _dur(video), "cuts": found, "missing": missing, "colour": col,
            "invisible_at": [k for k, c in enumerate(planned) if round(c, 3) in miss]}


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
        if len(ys) >= 16:
            pic = [f[ys[0]:ys[-1] + 1] for f in fr]; sc["colour"] = _lab_stats(pic)
            from cuttoedit.engine.looks import lab_quantiles
            sc["colour"]["q"] = lab_quantiles(pic)
    sc["colour"]["finish"] = _finish_of(video)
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


def match_cuts(want, got, tol=0.1):
    """One-to-one: each wanted cut can be matched by at most ONE cut in the edit (and the other way round).
    Returns (per-wanted-cut score 0..1, number matched). Full marks within tol (3 frames), fading to 0 at 2.5*tol."""
    want, got = list(want), list(got); pairs = sorted((abs(w - g), i, j) for i, w in enumerate(want) for j, g in enumerate(got) if abs(w - g) <= 2.5 * tol)
    sc, used_w, used_g = [0.0] * len(want), set(), set()
    for dist, i, j in pairs:
        if i in used_w or j in used_g: continue
        used_w.add(i); used_g.add(j); sc[i] = 1.0 if dist <= tol else float(1 - (dist - tol) / (1.5 * tol))
    return sc, len(used_w)


TRANS_FAMILY = {"dissolve": "mix", "blend": "mix", "mask": "mask", "dip_to_black": "dip", "flash": "flash", "punch_in": "zoom",
                "punch_out": "zoom", "zoom_in": "zoom", "zoom_out": "zoom", "whip_left": "whip", "whip_right": "whip",
                "whip_up": "whip", "whip_down": "whip"}
PLAN_FAMILY = {"dissolve": "mix", "blend": "mix", "spin_blend": "mix", "mask": "mask", "dark_wipe": "mask", "light_sweep": "mask",
               "dip": "dip", "flash": "flash", "punch_in": "zoom", "zoom_in": "zoom", "zoom_out": "zoom", "whip_left": "whip",
               "whip_right": "whip", "streak": "whip"}


def closeness(tl, got, plan=None, mode="montage"):
    """How close the edit is to the reel, 0-100 per part, plus the biggest thing to fix first. Honest by design:
    every reel cut needs its OWN cut in the edit (one-to-one, within ~3 frames), so one cut can't count twice."""
    rs = [float(s["d"]) for s in tl["shots"]]; rd = max(1e-3, sum(rs)); gd = max(1e-3, got["dur"]); k = gd / rd
    rc = list(np.cumsum(rs)[:-1] * k); gc = sorted(float(x) for x in got["cuts"])
    parts = {}
    sc, matched = match_cuts(rc, gc, tol=max(.1, .02 * k))
    missed, extra = len(rc) - matched, len(gc) - matched
    parts["cut_timing"] = round(100 * sum(sc) / len(rc)) if rc else (100 if not gc else 60)
    # rhythm: number of shots and their lengths, shot by shot
    gs = np.sort(np.diff([0.0] + gc + [gd])); rr = np.sort(np.array(rs) * k)        # the pace: how long shots are, overall
    qs = np.linspace(0, 1, 11); gq, rq = np.quantile(gs, qs), np.quantile(rr, qs)
    rel = float(np.median(np.abs(gq - rq) / np.maximum(rq, 1 / 30)))
    parts["rhythm"] = round(100 * (min(len(gs), len(rr)) / max(len(gs), len(rr))) * max(0.0, 1 - min(1.0, rel)))
    # transitions: where the reel mixes, wipes, whips or flashes, does the edit do the same kind of thing?
    want = [(t, TRANS_FAMILY[s.get("in")]) for t, s in zip(rc, tl["shots"][1:]) if s.get("in") in TRANS_FAMILY]
    if want and plan is not None:
        have = [(x["t"], PLAN_FAMILY.get(x.get("type"))) for x in plan.get("transitions", [])] + \
               [(x["t0"], "flash") for x in plan.get("fx", []) if x.get("type") == "flash"]
        ok = sum(1 for t, fam in want if any(abs(t - h) < .2 and f_ == fam for h, f_ in have))
        parts["transitions"] = round(100 * ok / len(want))
    # colour: Lab distance between the reel and the result (0 = identical; 30+ = clearly different)
    if tl.get("colour_target") and got.get("colour"):
        parts["colour"] = round(max(0, 100 - 1.6 * _lab_dist(tl["colour_target"], got["colour"])))
    # text: caption height and size vs the reel's main caption
    caps = [e for e in tl.get("text", []) if e.get("kind") == "caption"]
    ys = [c.get("y") for c in (plan or {}).get("captions", []) if isinstance(c.get("y"), (int, float))]
    if caps and ys:                                      # text: where the captions sit vs the reel (sizes differ per style)
        ry = float(np.median([e["y"] for e in caps])) * 1920
        parts["text"] = round(max(0, 100 - abs(float(np.median(ys)) - ry) / 6))
    w = {"rhythm": .2, "cut_timing": .35, "colour": .2, "text": .1, "transitions": .15}
    tot = sum(w[k_] for k_ in parts); score = round(sum(parts[k_] * w[k_] for k_ in parts) / tot)
    if rc: score = min(score, round(35 + .65 * parts["cut_timing"]))               # missing the reel's cuts can't score high
    fix = min(parts, key=parts.get)
    tips = {"rhythm": "some of the reel's shots have no visible cut in your version (two very similar moments side by side) - "
                      "add a few more different clips, or accept it: the timing itself is exact",
            "cut_timing": "a few cuts don't show as a clear change of picture - usually two similar-looking moments next to "
                          "each other; more varied clips fix it. The tool already cuts frame-exact: don't re-time it by hand",
            "colour": "the clips were filmed in very different light from the reel; the match is already at full strength - "
                      "say so plainly. Clips shot in similar light get closer; don't regrade by hand",
            "text": "caption position or size differs from the reel - set captions y / size as the reel shows",
            "transitions": "some of the reel's dissolves / wipes / whips are plain cuts here - keep plan_base transitions, or pin "
                           "them with locks [{shot: n, transition: ...}]"}
    if fix == "cut_timing" and extra and missed:
        tips["cut_timing"] = (f"{missed} of the reel's {len(rc)} cuts land more than 3 frames away in this edit - check that the "
                              "edit was made by remake_reel / use_preset and not re-cut afterwards")
    return {"score": score, "parts": parts, "missed_cuts": missed, "extra_cuts": extra,
            "fix_first": None if parts[fix] >= 85 else tips[fix]}

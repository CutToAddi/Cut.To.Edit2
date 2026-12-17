# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Listen to the user's song BEFORE editing, the way an editor does:
beats (each one moved onto the real hit), bars and their first beat (downbeat), how loud/busy every bar is
(energy), the big hits (accents), the parts of the song (calm / build / peak) and the DROP, and the best stretch of
the song for a video of a given length. Everything an edit needs to cut ON the music instead of under it.

analyse(path) -> {bpm, beats, downbeats, bar_energy, beat_energy, accents, sections, drop, duration}
window(m, length) -> (start, end): the best stretch, starting on a downbeat, with the drop inside it"""
import subprocess
import numpy as np
from cuttoedit.env import ffmpeg as _ff
from cuttoedit.engine.beats import beat_times

SR, HOP, NFFT = 22050, 512, 2048
FPS_A = SR / HOP


def _load(path, seconds=480):
    raw = subprocess.run([_ff(), "-v", "error", "-t", str(seconds), "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def _onsets(x):
    """Spectral-flux onset strength (all bands) and low-band (kick/bass) strength, per hop."""
    n = 1 + (len(x) - NFFT) // HOP
    fr = np.lib.stride_tricks.as_strided(x, (n, NFFT), (x.strides[0] * HOP, x.strides[0])) * np.hanning(NFFT)
    mag = np.log1p(10 * np.abs(np.fft.rfft(fr, axis=1)))
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    d = np.maximum(0, np.diff(mag, axis=0)); d = np.vstack([np.zeros((1, d.shape[1])), d])
    allf = d.sum(1); low = d[:, f < 160].sum(1)
    rms = np.sqrt((fr ** 2).mean(1))
    return allf, low, rms


def analyse(path):
    x = _load(path)
    if len(x) < SR * 4: raise ValueError("that song is too short - use at least a few seconds of music")
    dur = len(x) / SR
    on, low, rms = _onsets(x)
    grid = np.array(beat_times(str(path), dur))
    if len(grid) < 8: raise ValueError("couldn't hear a steady beat in that song - try another track")
    period = float(np.median(np.diff(grid))); bpm = 60 / period
    # move each beat onto the real hit nearby (songs drift a little; the edit must land on the sound, not a grid)
    beats = []
    for b in grid:
        i = int(b * FPS_A); w = max(1, int(.045 * FPS_A))
        a0, a1 = max(0, i - w), min(len(on), i + w + 1)
        j = a0 + int(np.argmax(on[a0:a1])) if a1 > a0 else i
        beats.append(j / FPS_A if on[j] > 1.4 * np.median(on[a0:a1] + 1e-6) else b)
    beats = np.array(sorted(set(round(float(b), 4) for b in beats)))
    beats = beats[np.concatenate([[True], np.diff(beats) > period * .5])]
    bi = np.clip((beats * FPS_A).astype(int), 0, len(on) - 1)
    # downbeats: the bar phase (of 4) where the kick hits hardest
    kick = np.array([low[max(0, i - 2):i + 3].max() for i in bi])
    phase = int(np.argmax([kick[p::4].mean() if len(kick[p::4]) else 0 for p in range(4)]))
    downbeats = beats[phase::4]
    # energy per beat (loudness + busyness), 0..1 across the song
    eb = []
    for k in range(len(beats)):
        a = bi[k]; b = bi[k + 1] if k + 1 < len(bi) else min(len(rms), a + int(period * FPS_A))
        eb.append(float(rms[a:max(a + 1, b)].mean()) * (1 + .15 * float(on[a:max(a + 1, b)].mean())))
    eb = np.array(eb); lo, hi = np.percentile(eb, 8), np.percentile(eb, 95)
    beat_energy = np.clip((eb - lo) / max(1e-6, hi - lo), 0, 1)
    bar_energy = [float(beat_energy[phase + 4 * k: phase + 4 * k + 4].mean()) for k in range(len(downbeats))]
    # accents: the hardest hits (top 12% onsets) - snares, claps, hits worth a flash or a punch
    strength = np.array([on[max(0, i - 1):i + 2].max() for i in bi])
    thr = np.percentile(strength, 88)
    accents = [round(float(t), 3) for t, s in zip(beats, strength) if s >= thr]
    # sections by smoothed bar energy; the DROP is the biggest jump up into a loud part
    be = np.convolve(bar_energy, np.ones(2) / 2, "same") if len(bar_energy) > 2 else np.array(bar_energy)
    lab = ["calm" if e < .38 else "build" if e < .66 else "peak" for e in be]
    sections, s0 = [], 0
    for k in range(1, len(lab) + 1):
        if k == len(lab) or lab[k] != lab[s0]:
            sections.append({"t0": round(float(downbeats[s0]), 3), "t1": round(float(downbeats[k]) if k < len(downbeats) else dur, 3),
                             "kind": lab[s0], "energy": round(float(np.mean(be[s0:k])), 2)}); s0 = k
    br = np.array(bar_energy)
    jumps = [(br[k] - br[max(0, k - 2):k].mean(), k) for k in range(2, len(br))
             if br[k] > .5 and (k + 1 >= len(br) or br[k + 1] > .4)]           # loud AND it stays loud
    drop = round(float(downbeats[max(jumps)[1]]), 3) if jumps and max(jumps)[0] > .15 else None
    return {"bpm": round(float(bpm), 1), "beat_s": round(period, 4), "beats": [round(float(b), 4) for b in beats],
            "downbeats": [round(float(b), 4) for b in downbeats], "beat_energy": [round(float(e), 3) for e in beat_energy],
            "bar_energy": [round(e, 3) for e in bar_energy], "accents": accents, "sections": sections, "drop": drop,
            "duration": round(dur, 2)}


def window(m, length):
    """Best stretch of `length` seconds: starts on a downbeat, ends on a bar, has energy, and - when the song has a
    drop - puts it about a third of the way in (a short build, then the payoff)."""
    db = np.array(m["downbeats"]); bar = 4 * m["beat_s"]
    bars = max(2, int(round(length / bar))); L = bars * bar
    best, bs = None, -9
    for k, t0 in enumerate(db):
        t1 = t0 + L
        if t1 > m["duration"] - .05: break
        e = [m["bar_energy"][j] for j in range(k, min(len(db), k + bars))]
        dp = m.get("drop")
        after = [x for j, x in enumerate(e) if dp is None or db[k + j] >= dp - .01] or e   # quiet bars BEFORE a drop are a build
        sc = .5 * float(np.mean(e)) + .5 * float(np.mean(after)) + .25 * float(np.min(after) > .15)
        if dp is not None and t0 <= dp < t1:
            pos = (dp - t0) / L; sc += .8 - 1.5 * abs(pos - min(.3, 2 * bar / L))     # ~2 bars of build, then the drop
        if k == 0: sc += .05                                 # a song's own start is a natural opening
        if sc > bs: bs, best = sc, (float(t0), float(t1))
    if best is None: best = (0.0, min(m["duration"], L))
    return round(best[0], 4), round(best[1], 4)


def summary(m, w=None):
    """Plain-words description for the user."""
    s = f"{m['bpm']:.0f} BPM, {len(m['downbeats'])} bars"
    if m.get("drop") is not None: s += f", the drop hits at {m['drop']:.1f}s"
    if w: s += f"; using {w[0]:.1f}-{w[1]:.1f}s of the song"
    return s


def _shot_beats(e, bpm, beat_s):
    """How many beats a shot lasts at this energy: calm = long and breathing, peak = every beat."""
    slow = bpm >= 110                                     # fast songs: count in pairs so shots don't flicker
    if e < .3: n = 8 if slow else 4
    elif e < .55: n = 4 if slow else 2
    elif e < .75: n = 2
    else: n = 1 if beat_s >= .3 else 2
    return n


def plan_cuts(m, t0, t1):
    """Cut points for an edit of the song from t0 to t1 (seconds in the song), all ON beats:
    - shot length follows the music's energy (long in calm parts, every 1-2 beats at the peak)
    - calm and build cuts wait for a bar's first beat; the 2 bars before the drop speed up (4 -> 2 -> 1 beat)
    - a cut exactly ON the drop, with a white hit and a punch-in
    - flashes on the biggest hits, zoom pulses on bar starts at the peak, whips into louder parts, soft blends into calm
    Returns {"shots": [{d, role, move, hit, energy}], "fx": [...], "transitions": [...], "cut_times": [...]}
    (times relative to t0, i.e. the video's own clock)."""
    B = np.array(m["beats"]); E = np.array(m["beat_energy"]); DB = set(round(x, 4) for x in m["downbeats"])
    sel = np.where((B >= t0 - 1e-3) & (B < t1 - .05))[0]
    if len(sel) < 2: raise ValueError("that part of the song is too short to cut to")
    drop = m.get("drop"); bs = m["beat_s"]; acc = set(round(a, 3) for a in m["accents"])
    cuts, start_k = [], sel[0]
    for k in sel[1:]:
        t = B[k]; n = k - start_k; e = float(E[k])
        need = _shot_beats(float(E[start_k:k].mean()) if k > start_k else e, m["bpm"], bs)
        is_db = round(t, 4) in DB
        if drop is not None and abs(t - drop) < 1e-3:
            cuts.append(k); start_k = k; continue           # always cut ON the drop
        if drop is not None and drop - 8 * bs <= t < drop:  # the build: 2 bars that speed up into the drop
            need = 4 if t < drop - 4 * bs else (2 if t < drop - 2 * bs else 1)
        if n >= need and (is_db or need < 4):
            cuts.append(k); start_k = k
    edges = [float(B[sel[0]])] + [float(B[k]) for k in cuts] + [float(t1)]
    rel = [x - t0 for x in edges]; rel[0] = 0.0
    shots, fx, trans = [], [], []
    for i in range(len(rel) - 1):
        a, b = edges[i], edges[i + 1]
        mask = (B >= a - 1e-3) & (B < b - 1e-3); e = float(E[mask].mean()) if mask.any() else float(E[min(len(E) - 1, sel[0])])
        after_drop = drop is not None and a >= drop - 1e-3
        hit = round(a, 3) in acc or (drop is not None and abs(a - drop) < 1e-3)
        shots.append({"d": rel[i + 1] - rel[i], "energy": round(e, 2), "hit": bool(hit),
                      "role": "action" if (e >= .62 or (after_drop and e >= .5)) else "shot",
                      "move": "push_in" if e < .4 else "still", "in": "cut", "face": None})
    # the drop: white hit + punch
    if drop is not None and t0 <= drop < t1:
        td = drop - t0
        fx.append({"t0": round(td - .02, 3), "t1": round(td + .16, 3), "type": "flash", "strength": .9})
        trans.append({"t": round(td, 3), "type": "punch_in"})
    # section changes: whip into louder parts, soft blend into calm ones
    for i in range(1, len(shots)):
        t = rel[i]
        if drop is not None and abs(t - (drop - t0)) < 1e-3: continue
        de = shots[i]["energy"] - shots[i - 1]["energy"]
        if de > .3: trans.append({"t": round(t - .05, 3), "type": "whip_left" if i % 2 else "whip_right", "dur": .16})
        elif de < -.3: trans.append({"t": round(t, 3), "type": "blend", "dur": .25})
        elif shots[i]["energy"] >= .6 and shots[i]["hit"]:
            fx.append({"t0": round(t - .02, 3), "t1": round(t + .08, 3), "type": "flash", "strength": .45})
    # zoom pulses on bar starts (and the biggest hits) while the music is at its peak
    for db in m["downbeats"]:
        if t0 <= db < t1 - .2:
            k = int(np.argmin(np.abs(B - db)))
            if E[k] >= .52 and not any(abs((db - t0) - x["t0"] - .02) < .05 for x in fx):
                fx.append({"t0": round(db - t0, 3), "t1": round(db - t0 + .2, 3), "type": "pulse", "strength": .05})
    for a in m["accents"]:
        if t0 + .1 < a < t1 - .2 and not any(abs((a - t0) - c) < .06 for c in rel):
            k = int(np.argmin(np.abs(B - a)))
            if E[k] >= .58 and not any(abs((a - t0) - x["t0"]) < .1 for x in fx):
                fx.append({"t0": round(a - t0, 3), "t1": round(a - t0 + .15, 3), "type": "pulse", "strength": .035})
    fx.sort(key=lambda x: x["t0"]); trans.sort(key=lambda x: x["t"])
    return {"shots": shots, "fx": fx, "transitions": trans, "cut_times": [round(x, 4) for x in rel[1:-1]]}


def music_presence(path, seconds=120):
    """Is there MUSIC with a beat (not just talking or room noise)? Music repeats: its hits come back at a steady
    period, so the onset pattern matches itself one and two beats later. Speech and noise don't.
    -> {"beat_music": bool, "strength": 0..1}"""
    x = _load(path, seconds)
    if len(x) < SR * 3: return {"beat_music": False, "strength": 0.0}
    on, low, _ = _onsets(x); best = 0.0
    for env in (on, low):
        e = env - np.convolve(env, np.ones(43) / 43, "same"); e = e - e.mean()
        ac = np.correlate(e, e, "full")[len(e) - 1:]; ac = ac / (ac[0] + 1e-9)
        lo, hi = int(.28 * FPS_A), int(1.1 * FPS_A)
        if hi >= len(ac) // 2: continue
        k = lo + int(np.argmax(ac[lo:hi])); s1, s2 = float(ac[k]), float(ac[min(len(ac) - 1, 2 * k)])
        best = max(best, min(s1, s2 + .1))                # strong at one beat AND still there two beats later
    return {"beat_music": best >= .3, "strength": round(best, 2)}

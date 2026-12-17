# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""The Judge: ONE scorer for every edit (Clone a reel / Remake, presets, cut to music), used both while building
(the self-check and fix loop) and after rendering (compare_with_reel). Runs on the user's computer - no tokens.

It keeps apart things the old score mixed up:
  cut_timing   - did we cut WHERE the reel cuts? (from the plan, to the frame)
  cuts_visible - can a viewer SEE each of those cuts? (two near-identical moments hide a cut - a footage issue,
                 not a timing error, so it is scored on its own and never counted twice)
  rhythm       - the pace: how long shots are, from the plan
  transitions  - the same kind of change at the same places, moving the same way and for as long
  colour       - the shape of the tones and tints, plus the finish (vignette, grain)
  text         - where text sits, how big, and how it looks (colour, outline, weight, plate, capitals)

Weights can be tuned by the user's own ratings (rate_edit): HOME/judge_weights.json.
"""
import json, os
import numpy as np

DEFAULT_W = {"cut_timing": .27, "cuts_visible": .08, "rhythm": .15, "transitions": .15, "colour": .22, "text": .13}

TRANS_FAMILY = {"dissolve": "mix", "blend": "mix", "spin_blend": "mix", "mask": "mask", "dark_wipe": "mask", "light_sweep": "mask",
                "dip_to_black": "dip", "dip": "dip", "flash": "flash", "punch_in": "zoom", "punch_out": "zoom", "zoom_in": "zoom",
                "zoom_out": "zoom", "whip_left": "whip", "whip_right": "whip", "whip_up": "whip", "whip_down": "whip", "streak": "whip"}

TIPS = {
    "cut_timing": "some cuts are not where the reel cuts - the edit was probably re-cut after the tool built it. Rebuild with "
                  "the tool; it cuts frame-exact. Don't re-time by hand",
    "cuts_visible": "a few cuts join two very similar-looking moments, so they don't read as cuts. More varied clips (another "
                    "place, angle or light) fix it - the timing itself is exact",
    "rhythm": "the pace differs from the reel (shot lengths). Keep the tool's shot lengths; if a length was set, try the reel's own",
    "transitions": "some of the reel's dissolves / wipes / whips are plain cuts or move differently here - keep plan_base "
                   "transitions, or pin them with locks [{shot: n, transition: ...}]",
    "colour": "the clips were filmed in very different light from the reel; the match is already applied - clips shot in "
              "similar light get closer. Don't regrade by hand",
    "text": "text position, size or look differs from the reel - use caption style 'matched' with the text_slots' y, size and look",
}


def _home():
    from cuttoedit.env import HOME
    return HOME


def weights():
    w = dict(DEFAULT_W)
    try:
        p = _home() / "judge_weights.json"
        if p.exists():
            got = json.loads(p.read_text())
            w.update({k: float(v) for k, v in got.items() if k in w and 0 <= float(v) <= 1})
    except Exception:
        pass
    return w


def _match(want, got, tol):
    """One-to-one cut matching: full marks within tol, fading to 0 at 2.5*tol."""
    pairs = sorted((abs(a - b), i, j) for i, a in enumerate(want) for j, b in enumerate(got) if abs(a - b) <= 2.5 * tol)
    sc, uw, ug = [0.0] * len(want), set(), set()
    for dist, i, j in pairs:
        if i in uw or j in ug: continue
        uw.add(i); ug.add(j); sc[i] = 1.0 if dist <= tol else float(1 - (dist - tol) / (1.5 * tol))
    return sc, len(uw)


def _rhythm(want_d, got_d):
    want_d, got_d = np.sort(np.asarray(want_d, float)), np.sort(np.asarray(got_d, float))
    if not len(want_d) or not len(got_d): return None
    qs = np.linspace(0, 1, 11); gq, rq = np.quantile(got_d, qs), np.quantile(want_d, qs)
    rel = float(np.median(np.abs(gq - rq) / np.maximum(rq, 1 / 30)))
    return round(100 * (min(len(got_d), len(want_d)) / max(len(got_d), len(want_d))) * max(0.0, 1 - min(1.0, rel)))


def _trans(tl, reel_cuts, plan, k, win=.25):
    """Same family at the same place (60%) and, where the reel's change MOVES, the same direction and length (40%)."""
    want = []
    for t, s in zip(reel_cuts, tl["shots"][1:]):
        fam = TRANS_FAMILY.get(s.get("in"))
        if fam: want.append((t, fam, s))
    if not want: return None
    have = [(x["t"], TRANS_FAMILY.get(x.get("type")), x) for x in plan.get("transitions", [])] + \
           [(x["t0"], "flash", x) for x in plan.get("fx", []) if x.get("type") == "flash"]
    tot = 0.0
    for t, fam, s in want:
        cand = [h for h in have if abs(t - h[0]) < win and h[1] == fam]
        if not cand: continue
        h = min(cand, key=lambda x: abs(t - x[0])); x = h[2]; feel = 1.0
        if fam == "whip":                                         # same direction?
            feel = 1.0 if (s.get("in") or "").split("_")[-1] == (x.get("type") or "").split("_")[-1] else .5
        rd = s.get("in_dur") or ((s.get("in_motion") or {}).get("length"))
        pd = x.get("dur")
        if rd and pd:                                             # plan durations are half each side for mixes
            feel *= max(.3, 1 - abs(np.log(max(2 * pd, .02) / max(rd * k, .02))) / 1.5)   # plan: half each side
        tot += .6 + .4 * feel
    return round(100 * tot / len(want))


def _colour(target, got):
    if not target or not got: return None
    from cuttoedit.engine.looks import quantile_dist
    sc = []
    qd = quantile_dist(target.get("q"), got.get("q"))
    if qd is not None: sc.append(max(0.0, 100 - 2.5 * max(0.0, qd - 6)))
    ga, gb = target.get("grade"), got.get("grade")
    if ga and gb:
        d = np.array(ga["hi_ab"] + ga["lo_ab"] + [ga["chroma"], ga["L_std"] * .7, ga["L_mean"] * .4]) - \
            np.array(gb["hi_ab"] + gb["lo_ab"] + [gb["chroma"], gb["L_std"] * .7, gb["L_mean"] * .4])
        sc.append(max(0.0, 100 - 1.6 * float(np.sqrt((d ** 2).sum()))))
    elif target.get("mean") and got.get("mean"):
        m = np.array(target["mean"]) - np.array(got["mean"]); s = np.array(target["std"]) - np.array(got["std"])
        sc.append(max(0.0, 100 - 1.6 * float(np.sqrt((m ** 2).sum() + .5 * (s ** 2).sum()))))
    if not sc: return None
    v = float(np.mean(sc))
    fa, fb = target.get("finish"), got.get("finish")
    if fa and fb:                                                  # vignette and grain: a small part of the look
        fin = 100 - 120 * abs(fa["vignette"] - fb["vignette"]) - 2000 * abs(fa["grain"] - fb["grain"])
        v = .88 * v + .12 * max(0.0, fin)
    return round(v)


def _hex(h):
    h = (h or "#ffffff").lstrip("#"); return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float)


def _look_match(want, got):
    if not want or not got: return None
    s = 100 - min(60, float(np.linalg.norm(_hex(want.get("color")) - _hex(got.get("color")))) / 3)
    s -= 15 * (bool(want.get("outline")) != bool(got.get("outline"))) + 15 * (bool(want.get("box")) != bool(got.get("box")))
    s -= 10 * (bool(want.get("caps")) != bool(got.get("caps"))) + abs(int(want.get("weight", 600)) - int(got.get("weight", 600))) / 25
    return max(0.0, s)


def _text(tl, plan, k):
    reel = [e for e in tl.get("text", []) if e.get("kind") in ("caption", "title")]
    caps = [c for c in (plan or {}).get("captions", []) if isinstance(c, dict)]
    if not reel or not caps: return None
    tl_look = (plan or {}).get("text_look")
    sc = []
    for e in reel:
        mid = (e["t0"] + e["t1"]) / 2 * k
        near = [c for c in caps if isinstance(c.get("t0"), (int, float)) and c["t0"] - .5 <= mid <= (c.get("t1") or c["t0"] + 2) + .5]
        if not near: sc.append(40.0); continue                    # the reel shows text here; the edit doesn't
        c = min(near, key=lambda c_: abs(c_.get("y", e["y"] * 1920) - e["y"] * 1920) if isinstance(c_.get("y"), (int, float)) else 999)
        s = 100.0
        if isinstance(c.get("y"), (int, float)): s -= min(40, abs(c["y"] - e["y"] * 1920) / 6)
        if isinstance(c.get("size"), (int, float)) and e.get("line_px"):
            s -= min(25, 60 * abs(np.log(c["size"] / (e["line_px"] * (1.0 if e.get("lines", 1) > 1 else 1.25)))))
        want_l = e.get("style"); got_l = c.get("look") or (tl_look if c.get("style") == "matched" or
                                                           (plan or {}).get("caption_style") == "matched" else None)
        lm = _look_match(want_l, got_l) if want_l else None
        if want_l and lm is None: lm = 65.0                       # another style: fine, but not the reel's own look
        if lm is not None: s = .6 * s + .4 * lm
        sc.append(max(0.0, s))
    return round(float(np.mean(sc)))


def judge(tl, plan=None, planned=None, visible=None, got=None, mode="montage"):
    """tl = the reel's study timeline; plan = transitions/fx/captions/text_look; planned = cut times WE placed (seconds);
    visible = the planned cuts confirmed on the picture (None = not checked); got = {dur, colour} measured on the edit.
    For a talking remake, planned = the camera/zoom cut points. Returns {score, parts, fix_first, ...}."""
    plan = plan or {}; got = got or {}
    rs = [float(s["d"]) for s in tl["shots"]]; rd = max(1e-3, sum(rs))
    gd = float(got.get("dur") or (planned[-1] + rs[-1] if planned else rd)); k = gd / rd
    reel_cuts = list(np.cumsum(rs)[:-1] * k)
    planned = sorted(float(x) for x in (planned if planned is not None else got.get("cuts", [])))
    parts = {}
    talk = mode == "talking"                                  # a talking remake can only cut between words
    sc, matched = _match(reel_cuts, planned, tol=.25 if talk else max(1.5 / 30, .015 * k))
    parts["cut_timing"] = round(100 * sum(sc) / len(reel_cuts)) if reel_cuts else (100 if not planned else 60)
    if visible is not None and planned:
        soft = [x["t"] for x in plan.get("transitions", []) if TRANS_FAMILY.get(x.get("type")) in ("mix", "mask", "dip", "whip")]
        seen = [c for c in planned if any(abs(c - v) <= .15 for v in visible) or any(abs(c - s_) <= .25 for s_ in soft)]
        parts["cuts_visible"] = round(100 * len(seen) / len(planned))     # a dissolve/wipe/whip is seen as a change, not a jump
        visible = seen
    gl = np.diff([0.0] + planned + [gd]) if planned or reel_cuts else [gd]
    r = _rhythm(np.array(rs) * k, gl)
    if r is not None: parts["rhythm"] = r
    t = _trans(tl, reel_cuts, plan, k, .45 if talk else .25)
    if t is not None: parts["transitions"] = t
    c = _colour(tl.get("colour_target"), got.get("colour"))
    if c is not None: parts["colour"] = c
    x = _text(tl, plan, k)
    if x is not None: parts["text"] = x
    w = weights(); tot = sum(w[p] for p in parts) or 1
    score = round(sum(parts[p] * w[p] for p in parts) / tot)
    if reel_cuts: score = min(score, round(35 + .65 * parts["cut_timing"]))   # cutting in the wrong places can't score high
    fix = min(parts, key=parts.get) if parts else None
    tip = None if (fix is None or parts[fix] >= 85) else TIPS[fix]
    if talk and parts.get("cut_timing", 100) < 70:
        tip = ("this reel cuts faster than a talking video can (a cut only fits between words), so many of its cuts are "
               "left out. For a closer copy, remake it as a montage (mode='montage') with b-roll clips")
    return {"score": score, "parts": parts, "missed_cuts": len(reel_cuts) - matched,
            "invisible_cuts": (len(planned) - len(visible)) if visible is not None else None,
            "fix_first": tip, "weights": "your ratings" if w != DEFAULT_W else "default"}


# ---------------------------------------------------------------- learning from the user's own ratings
def rate(parts, rating, note=None, kind=None):
    """Store how the USER rated an edit (1-10) next to the Judge's parts; after 20 ratings, re-fit the weights."""
    home = _home(); p = home / "ratings.jsonl"
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"parts": parts, "rating": float(rating), "kind": kind, "note": (note or "")[:200]}) + "\n")
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    out = {"ratings_saved": len(rows)}
    if len(rows) >= 20:
        out["weights"] = recalibrate(rows)
    else:
        out["note"] = f"{20 - len(rows)} more ratings and the scorer tunes itself to your taste"
    return out


def recalibrate(rows):
    """Non-negative weights that best predict the user's ratings from the parts (missing parts = the row's mean)."""
    keys = list(DEFAULT_W)
    X, y = [], []
    for r in rows:
        ps = r["parts"]; m = np.mean([v for v in ps.values()]) if ps else 50
        X.append([ps.get(k_, m) / 100 for k_ in keys]); y.append(r["rating"] / 10)
    X, y = np.array(X), np.array(y)
    w = np.array([DEFAULT_W[k_] for k_ in keys])
    for _ in range(400):                                          # projected gradient: w >= 0, sum = 1, pulled to defaults
        g = X.T @ (X @ w - y) / len(y) + .05 * (w - np.array([DEFAULT_W[k_] for k_ in keys]))
        w = np.clip(w - .5 * g, .02, None); w = w / w.sum()
    out = {k_: round(float(v), 3) for k_, v in zip(keys, w)}
    (_home() / "judge_weights.json").write_text(json.dumps(out, indent=1))
    return out

"""The sense of humour: which idea is worth making, and what a feeling needs. The user never has to know what a crash zoom is.
The AI names what a person FEELS in a beat; the zoom, meme, sound and music stop follow from that."""
import re

# feeling: (when to use it, move, meme, sounds in order of choice, music)
FEELS = dict(
    disappointed=("nearly there, then a small sad fail", None, None, ["meme-fart", "meme-fail", "sad_trombone"], None),
    overconfident=("they were sure of it, and failed", None, None, ["meme-spongebob-fail", "meme-fail", "boing"], None),
    again=("the same mistake once more: quicker, smaller", None, None, ["meme-faah-short", "meme-bone-crack", "meme-bonk", "scratch", "thud"], None),
    disaster=("the biggest fail of the video", "wasted", None, ["meme-gta-wasted-short", "boom"], None),
    trouble_coming=("everybody can see this will go wrong, except them: use it just BEFORE the fail", None, None, ["meme-dun-dun", "meme-suspense-heartbeat"], None),
    shocked=("the face changes in one instant", "crash_zoom", None, ["meme-vine-boom", "boom"], None),
    fed_up=("out of patience: a hand, an eye roll, a long breath", "crash_zoom", None, ["meme-vine-boom", "boom"], None),
    laughing_at=("laughing at the other one's misery", "push_in", "laughing-dog", None, None),
    laughing_together=("both really laugh: leave it alone", None, None, None, None),
    betrayed=("hurt by the other one: the slow look", "slow_motion", None, ["meme-violin-speech"], "off"),
    awkward=("nobody knows what to say", "push_in", None, ["meme-crickets"], "off"),
    blank=("a still face beside chaos: silence is the joke", "push_in", None, None, "off"),
    smug=("winning or being right, and enjoying it", "push_in", None, ["meme-rizz", "ding"], None),
    confused=("a wrong word, a lost look", "push_in", None, ["meme-quack", "boing"], None),
    wrong_word=("a slip of the tongue: the word itself is the joke, so put it on screen, big, the way it sounded", "push_in", None, None, "off"),
    angry=("about to shout", "crash_zoom", None, ["meme-metal-gear-alert", "meme-dun-dun", "scratch"], None),
    nervous=("one last chance, everybody holds their breath", None, None, ["meme-suspense-heartbeat"], "off"),
    proud=("a win that was hard earned", None, "dancing-cat", ["meme-ding", "ding"], None),
    relieved=("finally over: just look at them", None, None, None, None))
# Memes people in India know by heart: (pictures, sounds), used first when they speak Hindi or Hinglish. The line said has to fit the feeling.
DESI = dict(
    trouble_coming=(["maza-aayega"], ["meme-breaking-news"]), laughing_at=(["akshay-laugh"], []), confused=(["kehna-kya-chahte-ho", "gadbad-hai"], []),
    fed_up=(["bhai-kya-kar-raha-hai", "utha-le-re-baba"], []), angry=(["control-uday", "sarak-udhar"], []), shocked=(["baburao-shock"], ["meme-serial-drama"]),
    disappointed=([], ["meme-moye-moye"]), overconfident=([], ["meme-o-bhai-oye"]), again=([], ["meme-re-bhai"]), betrayed=([], ["meme-doglapan", "meme-aadi-aadi"]),
    smug=([], ["meme-like-a-wow"]), awkward=([], ["meme-jethalal"]), proud=([], ["meme-dhol", "meme-jeet-gaye"]))
LIMIT = dict(wasted=1, crash_zoom=2, slow_motion=2, push_in=3, meme=2)
SCORES = dict(relatable="would a viewer send it to one person and say 'this is us'?",
              clear="does a stranger get it in 3 seconds, without knowing the game or place?",
              faces="do the voices and faces really move here, on both people?",
              grows="does it get worse, bigger or flip, more than once?",
              bare="is it funny with every effect removed?")
STALE = re.compile(r"at this point|plot twist|when you reali[sz]e|says it all|chaos ensues|epic (fail|moment)|wait for it|emotional damage|"
                   r"makes the dream work|what could go wrong|it'?s giving|main character|level.{0,3}(unlocked|expert)|not all heroes|relationship goals", re.I)


def choose(angles, scores=None, heart=("relatable", "bare")):
    """-> (the best idea, problems). Three ideas first: the first idea is what everybody would make."""
    if not isinstance(angles, list) or any(not isinstance(a, dict) for a in angles): raise ValueError("angles must be a list of ideas")
    SCORES = scores or globals()["SCORES"]; bad = []
    if len(angles) < 3: bad.append("Write at least 3 different ideas in angles before choosing. " + "Each: truth, line, and 0-5 for " + "; ".join(f"{k} = {v}" for k, v in SCORES.items()))
    for i, a in enumerate(angles, 1):
        for k, why in (("truth", "what this shows about people, not about the game"), ("line", "the opening words on screen")):
            if len(str(a.get(k, "")).strip()) < 6: bad.append(f"idea {i}: '{k}' is missing: {why}")
        s = a.get("scores") if isinstance(a.get("scores"), dict) else {}
        for k in SCORES:
            v = s.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 5: bad.append(f"idea {i}: score {k} from 0 to 5: {SCORES[k]}")
    if len({re.sub(r"\W+", " ", str(a.get("truth", "")).lower()).strip() for a in angles}) < len(angles): bad.append("Two ideas have the same truth. Look for a different one.")
    if bad: return None, bad
    best = max(angles, key=lambda a: sum(a["scores"][k] for k in SCORES) + sum(a["scores"][k] for k in heart) * .5)
    weak = [k for k in SCORES if best["scores"][k] < 3]
    if weak: bad.append("Even the best idea is weak on " + "; ".join(f"{k} ({SCORES[k]})" for k in weak) + ". Do not decorate it. Look at the footage again for another one.")
    return best, bad


def feel(beats, have, lengths=None, taste="global", pictures=("laughing-dog", "dancing-cat")):
    """Turn feelings into choices. What the editor set by hand always wins, and the strongest moments get the big moves first."""
    lengths = lengths or {}; desi = DESI if taste == "indian" else {}; out = [dict(b) if isinstance(b, dict) else b for b in beats]; said = []; left = dict(LIMIT, meme=3 if desi else LIMIT["meme"]); shown = set()
    if any(not isinstance(b, dict) for b in out): return out, said
    used = [b["sound"] for b in out if b.get("sound")]
    for b in out:
        if b.get("move") in left: left[b["move"]] -= 1
        if b.get("meme"): left["meme"] -= 1; shown.add(b["meme"])
        if b.get("feel") is not None and b["feel"] not in FEELS: raise ValueError(f"feel must be one of: " + "; ".join(f"{k} ({v[0]})" for k, v in FEELS.items()))
    rank = lambda i: -(out[i]["tension"] if isinstance(out[i].get("tension"), (int, float)) else 6)
    for i in sorted((i for i, b in enumerate(out) if b.get("feel")), key=rank):
        b = out[i]; _, move, meme, sounds, music = FEELS[b["feel"]]; pics, first = desi.get(b["feel"], ([], []))
        meme = next((m for m in [*pics, *([meme] if meme else [])] if m in pictures and m not in shown), None) if pics or not first or not any(s in have for s in first) else None; sounds = [*first, *(sounds or [])]
        if move and "move" not in b and "speed" not in b and not b.get("hold") and left[move] > 0: b["move"] = move; left[move] -= 1
        if meme and "meme" not in b and meme not in shown and left["meme"] > 0: b["meme"] = meme; shown.add(meme); left["meme"] -= 1
        if music and "music" not in b: b["music"] = music
        if "sound" not in b:
            try: room = (float(b["end"]) - float(b.get("hit", b["start"]))) / (.5 if b.get("move") == "slow_motion" else 1) + 1.2
            except (KeyError, TypeError, ValueError): room = 9
            pool = [s for s in sounds if s in have and (lengths.get(s, 0) <= room or s.startswith("meme-gta")) and not (s.startswith("meme-gta") and b.get("move") != "wasted")]
            fresh = [s for s in pool if s not in used]
            b["sound"] = "none" if b.get("meme") and "meme-" + b["meme"] in have else (fresh or ["none"])[0]
            if b["sound"] != "none": used.append(b["sound"])
        nxt = out[i + 1] if i + 1 < len(out) else {}
        if nxt.get("feel") == "wrong_word" and "sound" not in beats[i] and float(nxt.get("hit", nxt["start"])) - float(b.get("hit", b["start"])) < 1: b["sound"] = "none"      # nothing may cover the word
        said.append(f"beat {i + 1} {b['feel']}: " + (", ".join(str(x) for x in (b.get("move"), b.get("meme"), b["sound"], "music off" if b.get("music") == "off" else None) if x and x != "none") or "left alone"))
    return out, sorted(said, key=lambda s: int(s.split()[1]))


def captions(beats):
    """Notes on texts that sound written by a machine, or explain the joke."""
    notes = []; texts = [(i, b["text"].replace("*", "")) for i, b in enumerate(beats, 1) if b["text"]]
    for i, t in texts:
        if STALE.search(t): notes.append(f"Beat {i}: '{t}' sounds machine-written. Use words they really said, or how they would text a friend.")
        if len(t.split()) > 8: notes.append(f"Beat {i}: the text has {len(t.split())} words. Say it in 2 to 6.")
        if t.count("*") == 0 and "*" not in beats[i - 1]["text"] and len(t.split()) > 2: notes.append(f"Beat {i}: put stars around the one *KEY* word.")
    if len(texts) > max(3, len(beats) * .5): notes.append(f"{len(texts)} texts in {len(beats)} beats. Faces should tell it: keep the opening, the turn and the ending.")
    return notes

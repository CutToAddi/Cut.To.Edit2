"""What people say, and which of it is funny: a wrong word, a line that made them laugh, something shouted again and again.
The model is English. For other languages the words are only a clue, but WHEN a line made somebody laugh is still right."""
import functools
import re
import unicodedata

import numpy as np

from cuttoedit import env
from cuttoedit.engine import reactions as rx


@functools.lru_cache(maxsize=1)
def _model():
    import sherpa_onnx
    p = env.PARAKEET_DIR
    if not (p / "encoder.int8.onnx").exists(): return None
    return sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(p / "encoder.int8.onnx"), decoder=str(p / "decoder.int8.onnx"),
                                                         joiner=str(p / "joiner.int8.onnx"), tokens=str(p / "tokens.txt"), model_type="nemo_transducer", num_threads=4)


def spans(moments, start, end, most=600):
    """Where to listen: everything when it is short, otherwise around the moments that stood out."""
    if end - start <= most: return [(start, end)]
    out, used = [], 0.0
    for m in sorted(moments, key=lambda m: -m.get("score", 0)):
        if used >= most: break
        out.append((max(start, m["t"] - 9), min(end, m["t"] + 5))); used += out[-1][1] - out[-1][0]
    out.sort(); joined = []
    for a, z in out:
        if joined and a <= joined[-1][1] + 1: joined[-1][1] = max(z, joined[-1][1])
        else: joined.append([a, z])
    return [tuple(x) for x in joined]


def hear(path, where):
    """-> [{w, t0, t1}] in seconds of the file."""
    rec = _model(); words = []
    if rec is None: return words
    for start, end in where:
        x = rx._pcm(path, start, end - start, sr=16000); a = 0
        while a < len(x) - 1600:
            z = min(len(x), a + 28 * 16000)
            if z < len(x):                                   # break in a quiet place, not inside a word
                q = x[z - 8 * 16000:z]; r = (q[:len(q) // 1600 * 1600].reshape(-1, 1600) ** 2).mean(1); z = z - 8 * 16000 + int(r.argmin()) * 1600 + 800
            s = rec.create_stream(); s.accept_waveform(16000, x[a:z]); rec.decode_stream(s); cur = None
            for tok, ts in zip(s.result.tokens, s.result.timestamps):
                t = start + a / 16000 + ts
                if cur is None or tok[:1] in "▁ ":
                    cur = dict(w=tok.lstrip("▁ "), t0=round(t, 2)); words.append(cur)
                else: cur["w"] += tok
                cur["t1"] = round(t + .12, 2)
            a = z
    return [w for w in words if re.search(r"\w", w["w"])]


@functools.lru_cache(maxsize=1)
def _languages(language):
    import sherpa_onnx
    p = env.LANGUAGES_DIR
    return sherpa_onnx.OfflineRecognizer.from_whisper(encoder=str(p / "turbo-encoder.int8.onnx"), decoder=str(p / "turbo-decoder.int8.onnx"),
                                                      tokens=str(p / "turbo-tokens.txt"), language=language, task="transcribe", num_threads=4)


def pieces(level, start, shortest=.35, longest=5.5):
    """Stretches of voice between pauses. This model hears short lines well and long shouting badly."""
    on = np.convolve(level, np.ones(3) / 3, "same") > np.percentile(level, 45) - .5; out = []; i = 0
    while i < len(on):
        if not on[i]: i += 1; continue
        j = i
        while j < len(on) and on[j:j + 8].any(): j += 1
        while (j - i) * .05 > longest:
            k = i + 50 + int(np.argmin(level[i + 50:i + int(longest / .05)])); out.append((i, k)); i = k
        out.append((i, j)); i = j + 1
    return [(round(start + a * .05, 2), round(start + b * .05, 2)) for a, b in out if (b - a) * .05 >= shortest]


def tidy(text):
    """A model that loses the thread repeats itself. Keep a real repeat, drop a stuck one."""
    text = re.sub(r"(.{1,12}?)\1{4,}", r"\1 \1", text.strip(" -\n")); w = text.split(); out = []
    for x in w:
        if out[-3:] == [x] * 3: continue
        out.append(x)
    return " ".join(out)


ROMAN = dict(zip("अआइईउऊऋएऐओऔऑऍ", "a aa i i u u ri e ai o au o e".split())); SIGNS = dict(zip("ािीुूृेैोौॉॅ", "aa i i u u ri e ai o au o e".split()))
LETTERS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
DOTTED = dict(zip("कखगजडढफ", "q kh g z r rh f".split()))


def roman(text):
    """Hindi letters -> the way people type it: 'क्या करना है' -> 'kya karna hai'."""
    text = unicodedata.normalize("NFD", text); words = []
    for word in re.split(r"(\s+)", text):
        if not re.search("[\u0900-\u097f]", word): words.append(word); continue
        s = []; i = 0                                          # [sound, is it a vowel, is it the silent 'a']
        while i < len(word):
            c = word[i]; i += 1
            if c in LETTERS:
                x = LETTERS[c]
                if i < len(word) and word[i] == "\u093c": x = DOTTED.get(c, x); i += 1
                s.append([x, False, False]); n = word[i] if i < len(word) else ""
                if n in SIGNS and n: s.append([SIGNS[n], True, False]); i += 1
                elif n == "\u094d": i += 1
                else: s.append(["a", True, True])
            elif c in ROMAN: s.append([ROMAN[c], True, False])
            elif c in "\u0902\u0901": s.append(["n", None, False])
            elif not unicodedata.category(c).startswith("M"): s.append([c, None, False])
        letters = [k for k, x in enumerate(s) if x[1] is not None]
        if len(letters) > 2 and s[letters[-1]][2]: s[letters[-1]][0] = ""
        for k in range(len(s) - 3, 1, -1):                    # karana -> karna
            if s[k][2] and s[k][0] and s[k - 1][1] is False and s[k - 2][1] and s[k - 2][0] and s[k + 1][1] is False and s[k + 2][1] and s[k + 2][0]: s[k][0] = ""
        w = "".join(x[0] for x in s); words.append(re.sub("aa$", "a", w))
    return "".join(words)


def hear_in(path, where, language, most=60):
    """The same as sentences(hear()), for other languages: line by line, with the original script kept in 'script'."""
    rec = _languages(language); out = []
    todo = [p for a, z in where for p in pieces(rx.features(path, a, z)[0], a)]
    for a, z in sorted(sorted(todo, key=lambda p: p[0] - p[1])[:most]):
        x = np.pad(rx._pcm(path, max(0, a - .15), z - a + .35, sr=16000), (4800, 8000)); s = rec.create_stream()
        for k, v in (("max_tokens_per_second", "25"), ("max_context_tokens", "440")):
            if hasattr(s, "set_option"): s.set_option(k, v)
        s.accept_waveform(16000, x); rec.decode_stream(s); text = tidy(s.result.text)
        if not re.search(r"\w", text): continue
        r = roman(text); out.append(dict(t0=a, t1=z, say=r, **(dict(script=text) if r != text else {})))
    return out


SPOKEN = {}                                                  # the language somebody chose for a file
HEARD = {}                                                   # what was already heard in a file, so the cut can be checked without listening again


def clues(path, start, end, moments=None, language=None):
    """-> (what was said, the funny clues). moments = what rx.listen returned, so long footage is only heard where it matters."""
    if language: SPOKEN[str(path)] = language
    moments = rx.listen(path, start, end) if moments is None else moments; where = spans(moments, start, end); words = hear(path, where)
    said = hear_in(path, where, language) if language and language != "en" and env.languages_ok() else None
    if not words and not said: return [], []
    levels = [(a, rx.features(path, a, z)[0]) for a, z in where]
    def grab(a, b):
        for s, x in levels:
            i = int((a - s) / .05)
            if 0 <= i < len(x): return (x < x[i:max(i + 1, int((b - s) / .05) + 1)].max()).mean()
        return .5
    said = sentences(words) if said is None else said
    found = funny(words, [m["t"] for m in moments if "laugh_like" in m["heard"]], grab, said); HEARD.setdefault(str(path), []).append((start, end, found))
    return said, found


def recall(path, start, end):
    """The clues of a stretch: from memory when it was heard before, otherwise listen now."""
    for a, z, found in reversed(HEARD.get(str(path), [])):
        if a <= start + 5 and z >= end - 5: return [f for f in found if start <= f["t"] <= end]
    return clues(path, start, end)[1]


def missed(found, beats):
    """Funny lines the chosen beats lose: left out near a beat, cut in half, or said without the word on screen."""
    out = []; runs = []
    for b in sorted(beats, key=lambda b: b["start"]):         # beats that follow on without a gap keep a line whole
        if runs and abs(b["start"] - runs[-1][-1]["end"]) < .06: runs[-1].append(b)
        else: runs.append([b])
    over = lambda f: next(([b for b in r if b["start"] < f["until"] and f["t"] < b["end"]] for r in runs if r[0]["start"] <= f["t"] + .1 and f["until"] <= r[-1]["end"] + .1), [])
    for f in found:
        if f["kind"] != "wrong word" and not (f["laugh_after"] is not None and f["loud"] > .85): continue
        say = f"'{f['heard']}'" + (f" instead of '{f['instead_of']}'" if "instead_of" in f else ""); inside = over(f)
        near = [i for i, b in enumerate(beats, 1) if b["start"] - 4 < f["until"] and f["t"] < b["end"] + 4]
        if not inside and near: out.append(f"At {f['t']:.1f}-{f['until']:.1f} s somebody says {say}, and your cut loses it (next to beat {near[0]}). Keep the whole line.")
        elif inside and f["kind"] == "wrong word" and not any(b["text"] or b["sound"] == "bleep" for b in inside):
            out.append(f"At {f['t']:.1f} s somebody says {say}. That slip may be the best joke here: its own beat, hit on the word, feel='wrong_word', and the word on screen as it SOUNDS.")
    return out[:4]


def sentences(words, gap=.9):
    out = []
    for w in words:
        if out and w["t0"] - out[-1]["t1"] < gap and len(out[-1]["say"].split()) < 14 and not re.search(r"[.?!]$", out[-1]["say"]):
            out[-1]["say"] += " " + w["w"]; out[-1]["t1"] = w["t1"]
        else: out.append(dict(t0=w["t0"], t1=w["t1"], say=w["w"]))
    return out


COMMON = set("the this that they them then than there these those here have has had what when where which who why with will would was were want "
             "you your yes yeah just like look left let get got good going gonna can come could does done down don dont one now not okay".split())


def _far(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        p, d[0] = d[0], i
        for j, y in enumerate(b, 1): p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (x != y))
    return d[-1]


def funny(words, laughs, loud=None, said=None):
    """-> clues, best first: {t, kind, heard, ...}. laughs = [seconds]. loud = function(t0, t1) -> 0..1, how loud that word is here."""
    plain = [re.sub(r"\W", "", w["w"].lower()) for w in words]; out = []; grab = loud or (lambda a, b: .5)
    after = lambda t: next((round(l - t, 1) for l in sorted(laughs) if -.2 <= l - t <= 4), None)
    for w, p in zip(words, plain):                           # nearly the word they keep saying: 'jam' among forty 'jump'
        around = [q for v, q in zip(words, plain) if abs(v["t0"] - w["t0"]) < 30]; count = {q: around.count(q) for q in set(around)}
        near = next((o for o in sorted(count, key=lambda q: -count[q]) if count[o] >= 5 and len(o) >= 4 and len(p) >= 3 and p not in COMMON and p != o and count[p] <= max(2, count[o] // 5)
                     and p[0] == o[0] and not p.startswith(o[:-1]) and _far(p, o) <= 2 and abs(len(p) - len(o)) <= 2), None)
        if near and out and out[-1]["kind"] == "wrong word" and out[-1]["heard"] == p and w["t0"] - out[-1]["until"] < 2: out[-1]["until"] = w["t1"]; out[-1]["times"] += 1; continue
        if near: out.append(dict(t=w["t0"], until=w["t1"], kind="wrong word", heard=p, instead_of=near, times=1, laugh_after=after(w["t1"]), loud=round(float(grab(w["t0"], w["t1"])), 2)))
    for s in sentences(words) if said is None else said:
        a = after(s["t1"])
        if a is not None and not any(o["t"] - .3 <= s["t0"] <= o["until"] + .3 for o in out):
            out.append(dict(t=s["t0"], until=s["t1"], kind="line before a laugh", heard=s["say"], laugh_after=a, loud=round(float(grab(s["t0"], s["t1"])), 2)))
    rank = lambda o: (o["kind"] == "wrong word") * 1.0 + o.get("times", 1) * .4 + (o["laugh_after"] is not None) * .8 + o["loud"]
    return sorted(out, key=lambda o: -rank(o))[:12]

#!/usr/bin/env python3
"""Gaming Memes helper for Cut To Edit. Needs only Python 3 and ffmpeg.

  gaming_memes.py stack GAME FACE -o stacked.mp4 [--offset S] [--game-crop w:h:x:y] [--face-crop w:h:x:y] [--from S] [--to S]
  gaming_memes.py plan moments.json --length SECONDS -o plan.json
  gaming_memes.py sounds          list the built-in sounds
"""
import argparse, functools, os, html, json, re, shutil, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
BLACK, BLUE, GREEN, RED = "#0E0E10", "#0078FF", "#00A84A", "#EB3C32"
COL = {"blue": BLUE, "green": GREEN, "red": RED, "black": BLACK}
FONT = "'Avenir Next','Montserrat','Poppins',sans-serif"


def ffmpeg():
    p = os.environ.get("CUTTOEDIT_FFMPEG") or shutil.which("ffmpeg")
    if p: return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run(args): subprocess.run([ffmpeg(), "-v", "error", "-y", *map(str, args)], check=True)


def sounds():
    return {f.stem: f for f in (HERE / "sounds").rglob("meme-*.wav")}


def stack(a):
    """Game on top (1080x900), faces below (1080x1020). --offset = seconds the face video starts before the game video."""
    gs, fs = a.start + max(0, -a.offset), a.start + max(0, a.offset)
    g = f"crop={a.game_crop}," if a.game_crop else ""; c = f"crop={a.face_crop}," if a.face_crop else ""
    fit = lambda w, h: f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30"
    aud = "0:a" if a.audio == "game" else "1:a"
    cut = ["-t", a.end - a.start] if a.end else []
    run(["-ss", gs, "-i", a.game, "-ss", fs, "-i", a.face, "-filter_complex",
         f"[0:v]{g}{fit(1080, 900)}[g];[1:v]{c}{fit(1080, 1020)}[f];[g][f]vstack=shortest=1[v];[{aud}]loudnorm=I=-16:TP=-2,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", *cut, "-c:v", "libx264", "-crf", 17, "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-shortest", a.out])
    print("stacked:", a.out)


@functools.lru_cache(maxsize=16)
def loud(f):
    e = subprocess.run([ffmpeg(), "-i", str(f), "-af", "ebur128=framelog=verbose", "-f", "null", "-"], capture_output=True, encoding="utf-8", errors="replace").stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", e)[-1])


def music(song, length, out):
    """One track from the song pieces. Between pieces it is silent, so the song is cut dead on every fail."""
    inp, ch = [], []
    for i, s in enumerate(song):
        f = Path(s["file"]).expanduser()
        if f.name == s["file"] and not f.suffix:
            f = HERE / "music" / (s["file"] + ".mp3")
        if not f.is_file(): sys.exit(f"no song called {s['file']}")
        t0, t1 = float(s.get("at", 0)), min(length, float(s.get("until", length))); d = t1 - t0
        if d <= 0: sys.exit(f"song piece {i + 1} ends before it starts")
        src = float(s["hit"]) - (float(s.get("hit_at", t1)) - t0) if "hit" in s else float(s.get("from", 0))
        if src < 0: sys.exit(f"song piece {i + 1} starts before the track")
        g = -24 + float(s.get("louder", 0)) - loud(f); fo = float(s.get("fade_out", .6 if t1 >= length - .05 else .03))
        inp += ["-ss", round(src, 3), "-t", round(d, 3), "-i", f]
        ch.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={g:.2f}dB,afade=t=in:d=0.03,afade=t=out:st={max(0, d - fo):.3f}:d={fo},adelay={int(t0 * 1000)}:all=1[a{i}]")
    n = len(song)
    run([*inp, "-filter_complex", ";".join(ch) + ";" + "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0:duration=longest,apad[o]",
         "-map", "[o]", "-t", length, "-c:a", "pcm_s16le", out])


def words(t):
    """'She has *ONE* job' -> the starred word gets the colour."""
    return [(p[1:-1], True) if p.startswith("*") and p.endswith("*") and len(p) > 2 else (p, False) for p in re.split(r"(\*[^*]+\*)", t) if p]


def box(m):
    big = m.get("big", False); size = 84 if big else 48; c = COL.get(m.get("color", "red"), m.get("color", RED))
    lines = m["text"].split("\n"); longest = max(len(re.sub(r"\*", "", l)) for l in lines)
    size = min(size, int(740 / max(1, longest) / .58))                                          # never wider than a phone shows
    row = "".join(f'<div style="background:#fff;border-radius:{size * .31:.0f}px;padding:{size * .2:.0f}px {size * .48:.0f}px;margin-top:-{size * .12:.0f}px;white-space:pre">' +
                  "".join(f'<span style="color:{c if k else BLACK}">{html.escape(w)}</span>' for w, k in words(l)) + "</div>" for l in lines)
    return (f'<div style="position:absolute;left:130px;width:820px;top:{m.get("y", 900)}px;translate:0 -50%;display:flex;flex-direction:column;align-items:center;'
            f'font:700 {size}px/1.17 {FONT};scale:calc(.8 + .2*min(1,var(--t)/.1))">{row}</div>')


def sprite(name, x, y, w):
    s = json.loads((HERE / "memes/sprites.json").read_text())[name]; h = w * s["h"] / s["w"]; c, r = s["cols"], s["rows"]
    f = f"mod(round(down,var(--t)*{s['fps']},1),{s['frames']})"
    return (f'<div style="--f:{f};position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h:.0f}px;background-image:url(\'{(HERE / "memes" / s["file"]).as_uri()}\');background-repeat:no-repeat;'
            f'background-size:{c * 100}% {r * 100}%;background-position:calc(mod(var(--f),{c})*{100 / (c - 1):.4f}%) calc(round(down,var(--f)/{c},1)*{100 / (r - 1):.4f}%)"></div>')


def plan(a):
    J = json.loads(Path(a.moments).read_text(encoding="utf-8")); L = a.length; out = Path(a.out).resolve()
    P = dict(template="gaming-memes", captions=[], cards=[], overlays=[], sfx=[], punch=[], shake=[], fx=[], broll=[])
    have = sounds()
    def snd(t, n, v=.6):
        k = n if n in have else "meme-" + n
        if k not in have: sys.exit(f"no sound called {n}. See SOUNDS in README.md")
        P["sfx"].append(dict(t=round(t, 3), type=k, vol=v))
    def over(t0, t1, h):                                        # Cut To Edit fades overlays softly; start early, end late and switch hard on the hit
        t1 = min(t1, L); p = .3
        P["overlays"].append(dict(type="html", layer="front", t0=round(t0 - p, 3), t1=round(t1 + .3, 3), html=
            f'<div style="--u:max(0,calc(var(--t) - {p:.3f}));position:absolute;inset:0;opacity:calc(clamp(0,(var(--t) - {p - .005:.3f})*1000,1)*clamp(0,({p + t1 - t0 - .005:.3f} - var(--t))*1000,1))">' + h.replace("var(--t)", "var(--u)") + "</div>"))
    for m in sorted(J["moments"], key=lambda m: m["t"]):
        t, d, k = float(m["t"]), float(m.get("for", 2)), m["type"]
        if k in ("text", "fail") and m.get("text"): over(t, t + d, box(m))
        if k == "text" and m.get("sound"): snd(t, m["sound"], m.get("vol", .6))
        elif k == "fail":
            snd(t, m.get("sound", "fail"), m.get("vol", .6)); P["shake"].append(dict(t=t, amp=16))
        elif k == "wasted":
            d = float(m.get("for", 2.2)); P["fx"].append(dict(t0=t, t1=t + d, type="bw")); snd(t, "gta-wasted-short", m.get("vol", .8))
            over(t + .35, t + d, f'<img src="{(HERE / "memes/wasted.png").as_uri()}" style="position:absolute;left:140px;width:800px;top:900px;translate:0 -50%;scale:calc(1 + .5*(1 - min(1,var(--t)/.12)))">')
        elif k == "zoom": P["punch"].append(dict(t0=t, t1=t + d, scale=m.get("scale", 1.35), ease=0, drift=.03)); snd(t, m.get("sound", "vine-boom"), m.get("vol", .6))
        elif k == "card":
            f = HERE / "memes" / f"card-{m['name']}.mp4"
            if not f.exists(): sys.exit(f"no card called {m['name']}. Options: " + ", ".join(x.stem[5:] for x in sorted((HERE / "memes").glob("card-*.mp4"))))
            P["broll"].append(dict(t0=t, t1=t + float(m.get("for", 1.8)), src=str(f), start=0, zoom=1.0, speaker=False)); snd(t, "card-" + m["name"], m.get("vol", .8))
        elif k == "cat": over(t, t + d, sprite("dancing-cat", m.get("x", 130), m.get("y", 1330), m.get("w", 380)))
        elif k == "dog": over(t, t + float(m.get("for", 1.9)), sprite("laughing-dog", m.get("x", 130), m.get("y", 1290), m.get("w", 300))); snd(t, m.get("sound", "laughing-dog-1"), m.get("vol", .7))
        elif k == "boxing-cat": over(t, t + float(m.get("for", 3)), sprite("boxing-cat", 0, 0, 1080))
        elif k == "swear":
            over(t, t + float(m.get("for", .5)), f'<div style="position:absolute;left:{m.get("x", 540)}px;top:{m.get("y", 1300)}px;translate:-50% -50%;font-size:{m.get("w", 150)}px;line-height:1">🤬</div>'); snd(t, "bleep", m.get("vol", .5))
        elif k == "sound": snd(t, m["sound"], m.get("vol", .6))
        elif k not in ("text",): sys.exit(f"unknown moment type {k}")
    if J.get("song"):
        mf = out.with_name(out.stem + " - music.wav"); music(J["song"], L, mf); P["music_file"] = str(mf); P["music_vol"] = 1.0
    out.write_text(json.dumps(P, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"plan: {out}\n{len(P['overlays'])} pictures/texts, {len(P['sfx'])} sounds, {len(J.get('song', []))} song pieces")


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = ap.add_subparsers(dest="cmd", required=True)
s = sp.add_parser("stack"); s.add_argument("game"); s.add_argument("face"); s.add_argument("-o", "--out", required=True); s.add_argument("--offset", type=float, default=0)
s.add_argument("--game-crop"); s.add_argument("--face-crop"); s.add_argument("--from", dest="start", type=float, default=0); s.add_argument("--to", dest="end", type=float); s.add_argument("--audio", choices=("game", "face"), default="face")
s = sp.add_parser("plan"); s.add_argument("moments"); s.add_argument("--length", type=float, required=True); s.add_argument("-o", "--out", required=True)
sp.add_parser("sounds")
if __name__ == "__main__":
    a = ap.parse_args()
    if a.cmd == "stack": stack(a)
    elif a.cmd == "plan": plan(a)
    else: print("\n".join(sorted(sounds())))

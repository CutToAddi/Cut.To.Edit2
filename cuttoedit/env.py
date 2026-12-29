# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Paths, tool discovery and one-time setup (models, ffmpeg, browser, SFX kit).
Everything heavy lives in ~/.cuttoedit so the package itself stays small."""
import hashlib, os, sys, shutil, subprocess, tarfile, urllib.request, re, json, zipfile
from pathlib import Path

def _home():
    env = os.environ.get("CUTTOEDIT_HOME") or os.environ.get("EDITAGENT_HOME")
    if env: return Path(env)
    new, old = Path.home() / ".cuttoedit", Path.home() / ".editagent"
    if not new.exists() and old.exists():          # early testers (EditAgent): keep their models, fonts and styles
        try: old.rename(new)
        except OSError: return old
    return new
HOME = _home()
MODELS = HOME / "models"
PROJECTS = HOME / "projects"
STYLES = HOME / "styles"
USER_TEMPLATES = HOME / "templates"
FONTS = HOME / "fonts"
SFX = HOME / "sfx"
PKG = Path(__file__).parent
ENGINE = PKG / "engine"
GAMING = PKG / "templates" / "gaming-memes"


def sfx_path(name):
    """Resolve bundled meme cues without writing to the user's generated SFX kit."""
    if name.startswith("meme-") and not re.search(r"[/\\:]", name):
        sounds = GAMING / "sounds"
        for folder in (sounds, sounds / "extra"):
            path = folder / (name + ".wav")
            if path.is_file():
                return path
    return SFX / (name + ".wav")


PARAKEET_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2"
PARAKEET_DIR = MODELS / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
MEMES_URL = "https://github.com/prashdev/Cut.To.Edit/releases/download/meme-pack-1/meme-pack.zip"      # optional: meme pictures and sounds, no songs
MEMES_SHA = "83740ac9324f51899076a166394630c6ab883e5bce541af2658164226b68efab"
MEMES_DIR = USER_TEMPLATES / "gaming-memes" / "memes"
LANGUAGES_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-whisper-turbo.tar.bz2"      # optional: Hindi and ~90 more
LANGUAGES_SHA = "b11acbbcd660b44a8e0df33724feb5aaa709cf65668f2823d59f656312544f22"
LANGUAGES_DIR = MODELS / "sherpa-onnx-whisper-turbo"
SEG_URL = "https://registry.npmjs.org/@mediapipe/selfie_segmentation/-/selfie_segmentation-0.1.1675465747.tgz"
SEG_MODEL = MODELS / "selfie_segmentation.tflite"
FACE_URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
FACE_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"


def ffmpeg():
    p = (os.environ.get("CUTTOEDIT_FFMPEG") or os.environ.get("EDITAGENT_FFMPEG")) or shutil.which("ffmpeg")
    if p: return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path):
    """Media duration in seconds using ffmpeg only (no ffprobe needed)."""
    err = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not m: raise RuntimeError(f"cannot read media: {path}")
    h, mi, s = m.groups(); return int(h) * 3600 + int(mi) * 60 + float(s)


def chrome():
    return (os.environ.get("CUTTOEDIT_CHROME") or os.environ.get("EDITAGENT_CHROME"))  # None -> Playwright's own Chromium


def env_for_children():
    e = dict(os.environ); e["CUTTOEDIT_FFMPEG"] = ffmpeg(); e["CUTTOEDIT_HOME"] = str(HOME)
    root = str(PKG.parent)  # so `python -m cuttoedit.engine.*` works even when not pip-installed (extension bundle)
    e["PYTHONPATH"] = root + (os.pathsep + e["PYTHONPATH"] if e.get("PYTHONPATH") else "")
    return e


def _download(url, dest, log):
    log(f"downloading {url.split('/')[-1]} ...")
    tmp = Path(str(dest) + ".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f: shutil.copyfileobj(r, f, 1 << 20)
    tmp.rename(dest)


def status():
    return {
        "ffmpeg": bool(ffmpeg()),
        "speech_model": (PARAKEET_DIR / "encoder.int8.onnx").exists(),
        "segmentation_model": SEG_MODEL.exists(),
        "other_languages": languages_ok(),
        "meme_pack": memes_ok(),
        "sfx_kit": (SFX / "thud.wav").exists(),
        "browser": _browser_ok(),
        "home": str(HOME),
    }


def languages_ok():
    return all((LANGUAGES_DIR / f"turbo-{n}").exists() for n in ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt"))


def memes_ok():
    try: known = json.loads((MEMES_DIR / "sprites.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    return {"laughing-dog", "kehna-kya-chahte-ho"} <= set(known) and (SFX / "meme-vine-boom.wav").exists() and (SFX / "meme-dhol.wav").exists()      # an older pack gets the new ones


def setup_memes(log=print, file=None):
    """The optional meme pack: pictures and sounds land where every style finds them. Files the user already has are kept."""
    if memes_ok(): return
    MODELS.mkdir(parents=True, exist_ok=True); zp = Path(file) if file else MODELS / "meme-pack.zip"
    if not file:
        try: _download(MEMES_URL, zp, log)
        except Exception as e: raise RuntimeError("The meme pack could not be downloaded. Editing works without it, with the built-in sounds.") from e
    if hashlib.sha256(zp.read_bytes()).hexdigest() != MEMES_SHA:
        if not file: zp.unlink()
        raise RuntimeError("The meme pack did not download correctly. Please try again.")
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            m = re.fullmatch(r"(memes|sounds)/([\w.-]+)", n)
            if not m or m[2].startswith("."): continue
            to = (MEMES_DIR if m[1] == "memes" else SFX) / m[2]
            data = z.read(n)
            if m[2] == "sprites.json" and to.exists():          # keep pictures the user added themselves
                try: data = json.dumps({**json.loads(to.read_text(encoding="utf-8")), **json.loads(data)}, indent=1).encode()
                except ValueError: pass
            elif to.exists(): continue
            to.parent.mkdir(parents=True, exist_ok=True); part = to.with_name(to.name + ".part"); part.write_bytes(data); part.replace(to)
    if not file: zp.unlink()
    log("meme pack ready")


def setup_languages(log=print):
    """The optional speech model for Hindi and other languages. Never downloaded unless the user agreed."""
    if languages_ok(): return
    MODELS.mkdir(parents=True, exist_ok=True); tb = MODELS / "languages.tar.bz2"
    if not tb.exists(): _download(LANGUAGES_URL, tb, log)
    h = hashlib.sha256()
    with open(tb, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""): h.update(part)
    if h.hexdigest() != LANGUAGES_SHA:
        tb.unlink(); raise RuntimeError("The language model did not download correctly. Please try again.")
    log("unpacking language model ...")
    with tarfile.open(tb) as t: t.extractall(MODELS, filter="data")
    tb.unlink()


def _browser_ok():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=chrome()) if chrome() else pw.chromium.launch()
            b.close()
        return True
    except Exception:
        return False


def setup(log=print):
    for d in (MODELS, PROJECTS, STYLES, SFX, USER_TEMPLATES, FONTS): d.mkdir(parents=True, exist_ok=True)
    if not (PARAKEET_DIR / "encoder.int8.onnx").exists():
        tb = MODELS / "parakeet.tar.bz2"
        if not tb.exists(): _download(PARAKEET_URL, tb, log)
        log("unpacking speech model ...")
        with tarfile.open(tb) as t: t.extractall(MODELS, filter="data")
        tb.unlink()
    if not SEG_MODEL.exists():
        tg = MODELS / "seg.tgz"; _download(SEG_URL, tg, log)
        with tarfile.open(tg) as t:
            m = t.extractfile("package/selfie_segmentation.tflite"); SEG_MODEL.write_bytes(m.read())
        tg.unlink()
    if not FACE_MODEL.exists():
        try: _download(FACE_URL, FACE_MODEL, log)
        except Exception as e: log(f"face detector not downloaded ({e}); captions will use the body outline instead")
    if not (SFX / "thud.wav").exists():
        subprocess.run([sys.executable, "-m", "cuttoedit.engine.sfx", str(SFX)], check=True, env=env_for_children())
    if not _browser_ok():
        log("installing headless Chromium for the graphics renderer ...")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
    return status()

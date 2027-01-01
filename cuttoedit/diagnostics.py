# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""A short report for a bug: versions, setup and the last errors. Nothing is sent anywhere; the user reads it and decides.

Error text can hold file names, folders, links and words from a script, so `clean` removes all of them. It would rather remove too much.
The last errors are kept (already cleaned) in <CUTTOEDIT_HOME>/errors.json, because they are often asked for after a restart."""
import json, os, platform, re, shutil, subprocess, sys, threading, time, traceback
from importlib import metadata
from pathlib import Path

from cuttoedit import __version__, env

FORM = "https://github.com/prashdev/Cut.To.Edit/issues/new?template=bug.yml"
KEEP = 5
PACKAGES = ("mcp", "numpy", "opencv-python-headless", "playwright", "ai-edge-litert", "sherpa-onnx", "soundfile", "imageio-ffmpeg", "yt-dlp")
LOCK = threading.Lock()
EXT = r"\.(mp4|mov|m4v|mkv|webm|avi|mp3|wav|m4a|aac|flac|ogg|jpe?g|png|webp|gif|heic|svg|ttf|otf|woff2?|json|txt|srt|zip|pdf|docx?)\b"
RULES = [(re.compile(p, re.I), r) for p, r in [
    (r'File "[^"\n]*?([\w.-]+\.py)"', r"File <\1>"),                                  # code lines of a traceback stay readable
    (r"\b(?!file:)[a-z][a-z0-9+.-]*://\S+", "<link>"),
    (r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>"),
    (r"(?:file:/+|\b[a-z]:[\\/]|\\\\|(?<![\w/<])~?/(?=\w)|~[\\/])[^\n<>|\"]*?" + EXT, r"<path>.\1"),
    (r"(?:file:/+|\b[a-z]:[\\/]|\\\\|(?<![\w/<])~?/(?=\w)|~[\\/])[^\n\"<>]*", "<path>"),
    (r"(?<!\w)'[^\n]*?'(?!\w)", "<text>"), (r'"[^"\n]*"', "<text>"), (r"[“‘«][^\n]*?[”’»]", "<text>"),
    (r"[^\n:;,(<>|]+" + EXT, r" <file>.\1"),                                           # names may hold spaces: take the whole phrase
]]


def clean(text, most=600):
    """Error text without anything that belongs to the user."""
    text = str(text)
    for rule, new in RULES: text = rule.sub(new, text)
    for name in {Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("USER", ""), platform.node()}:
        if len(name) > 2: text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "<name>", text, flags=re.I)
    return text.strip()[-most:]


def _where(error):
    """The line of our own code where it went wrong."""
    ours = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).resolve().is_relative_to(env.PKG.resolve())]
    return f"{Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else ""


def _errors():
    try:
        rows = json.loads((env.HOME / "errors.json").read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except Exception:
        return []


def note(what, error):
    """Remember an error for the next report. Never raises: it runs while another error is being handled."""
    try:
        if getattr(error, "noted", False): return
        error.noted = True
        row = dict(at=time.strftime("%Y-%m-%d %H:%M"), version=__version__, what=what, kind=type(error).__name__, where=_where(error), text=clean(error))
        with LOCK:
            f = env.HOME / "errors.json"; f.parent.mkdir(parents=True, exist_ok=True); tmp = f.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps((_errors() + [row])[-KEEP:], ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(f)
    except Exception:
        pass


def _ffmpeg():
    exe = env.ffmpeg()
    first = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True, errors="replace", timeout=20).stdout.split("\n")[0]
    return f"{' '.join(first.split()[2:3]) or 'does not start'} ({'from this computer' if shutil.which('ffmpeg') else 'built in'})"


def _packages():
    out = []
    for p in PACKAGES:
        try: out.append(f"{p} {metadata.version(p)}")
        except metadata.PackageNotFoundError: out.append(f"{p} MISSING")
    return ", ".join(out)


def _setup():
    st = env.status()
    return ", ".join(f"{k} {'ok' if v else ('not added (optional)' if k == 'other_languages' else 'MISSING')}" for k, v in st.items() if k != "home")


def _disk():
    at = env.HOME
    while not at.exists() and at != at.parent: at = at.parent
    return f"{shutil.disk_usage(at).free / 1e9:.0f} GB free"


def report(kind="", jobs=None):
    """The report as plain text. One broken part never hides the others."""
    rows = [("Cut To Edit", lambda: f"{__version__} ({kind or 'unknown install'})"),
            ("System", lambda: f"{platform.platform()}, {platform.machine()}, {os.cpu_count()} cores"),
            ("Python", platform.python_version), ("Disk", _disk), ("ffmpeg", _ffmpeg), ("Setup", _setup), ("Packages", _packages),
            ("Renders since start", lambda: ", ".join(clean(j.get("stage", "?"), 60) for j in list((jobs or {}).values())[-KEEP:]) or "none")]
    out = []
    for name, get in rows:
        try: out.append(f"{name}: {get()}")
        except Exception as e: out.append(f"{name}: could not be read ({type(e).__name__})")
    out.append("Last errors:" if (errors := _errors()) else "Last errors: none")
    for r in errors:
        out.append(f"- {r.get('at')} | {r.get('version')} | {r.get('what')} | {r.get('kind')} {r.get('where')}\n  " + clean(r.get("text", "")).replace("\n", "\n  "))
    return "\n".join(out)

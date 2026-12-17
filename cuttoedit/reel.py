# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Fetch a reel or video (Instagram, YouTube in any link form, TikTok, Facebook, X, Vimeo... any site the downloader
knows) to the user's own computer so it can be studied for structure, pacing and style.

Only the video file is saved, in Cut To Edit's data folder; it is deleted after analysis. First try without any login.
If Instagram insists on one, the AI must ASK the user before using the Instagram login from their browser; that login
is read for this one download only and never written to disk by us.
"""
import re, shutil, subprocess, sys, tempfile, time, json
from pathlib import Path
from urllib.parse import urlsplit

from cuttoedit import env

REELS = env.HOME / "refs" / "reels"
_IG = re.compile(r"^https?://(?:www\.|m\.)?instagram\.com/(?:share/)?(?:[A-Za-z0-9_.]+/)?(reel|reels|p|tv)/([A-Za-z0-9_-]{5,})", re.I)
_YT = re.compile(r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:shorts/|live/|embed/|watch\?(?:.*&)?v=)|youtu\.be/)([A-Za-z0-9_-]{6,})", re.I)
_OTHER = re.compile(r"^https?://(?:[a-z0-9-]+\.)*(tiktok\.com|facebook\.com|fb\.watch|x\.com|twitter\.com|vimeo\.com|"
                    r"pinterest\.[a-z.]+|pin\.it|snapchat\.com|threads\.(?:net|com)|likee\.video|triller\.co)/", re.I)
BROWSERS = ["chrome", "edge", "firefox", "brave", "safari", "chromium", "opera", "vivaldi"]


class LoginNeeded(Exception):
    pass


def parse(link: str):
    """-> (clean_url, short_id, site). Raises ValueError for anything that isn't a reel link."""
    s = str(link).strip().strip("<>").strip('"').strip("'")
    m = re.search(r"https?://\S+", s); s = m.group(0) if m else s
    if not s.lower().startswith("http"): s = "https://" + s
    m = _IG.match(s)
    if m:
        kind = "reel" if m.group(1).lower() in ("reel", "reels") else m.group(1).lower()
        return f"https://www.instagram.com/{kind}/{m.group(2)}/", m.group(2), "instagram"
    m = _YT.match(s)
    if m:                                              # every YouTube form: watch, shorts, youtu.be, live, mobile, music
        return f"https://www.youtube.com/watch?v={m.group(1)}", m.group(1), "youtube"
    u = urlsplit(s)
    if not u.netloc or "." not in u.netloc:
        raise ValueError("that doesn't look like a link. Paste the reel / video link (Instagram, YouTube, TikTok...) or put the "
                         "video file in Downloads and tell me its name")
    vid = re.sub(r"[^A-Za-z0-9_-]", "", (u.path.rstrip("/").split("/") or ["x"])[-1])[:40] or "clip"
    site = (_OTHER.match(s).group(1).split(".")[0] if _OTHER.match(s) else u.netloc.split(".")[-2]).lower()
    return s.split("#")[0], vid, site                  # anything else: let the downloader try (it knows 1000+ sites)


def _opts(out_tmpl, browser=None):
    o = {"outtmpl": out_tmpl, "quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True,
         "format": "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b", "merge_output_format": "mp4",
         "ffmpeg_location": env.ffmpeg(), "retries": 2, "socket_timeout": 30, "max_filesize": 400 * 1024 * 1024,
         "writeinfojson": False, "writethumbnail": False, "cachedir": False}
    try:  # Instagram now expects a real-browser fingerprint (needs curl_cffi)
        from yt_dlp.networking.impersonate import ImpersonateTarget
        o["impersonate"] = ImpersonateTarget.from_str("chrome")
    except Exception:
        pass
    try:  # long YouTube videos: the first 3 minutes are plenty to read a style (and keep downloads fast)
        from yt_dlp.utils import download_range_func
        o["download_ranges"] = download_range_func(None, [(0, 180)])
    except Exception:
        pass
    if browser: o["cookiesfrombrowser"] = (browser,)
    return o


def _login_error(msg: str) -> bool:
    m = msg.lower()
    return any(k in m for k in ("login required", "log in", "cookies", "rate-limit", "rate limit", "not available",
                                "private", "csrf", "401", "403", "locked behind the login"))


def _try(url, out_tmpl, browser=None):
    import yt_dlp
    with yt_dlp.YoutubeDL(_opts(out_tmpl, browser)) as y:
        info = y.extract_info(url, download=True)
        path = Path(y.prepare_filename(info)).with_suffix(".mp4")
        if not path.exists():
            cands = sorted(path.parent.glob(path.stem + ".*"), key=lambda p: p.stat().st_size, reverse=True)
            path = cands[0] if cands else path
        return path, info


def _update_downloader():
    """Best effort: Instagram changes often, so pull the newest yt-dlp once if a download fails."""
    cmds = []
    if shutil.which("uv"): cmds.append(["uv", "pip", "install", "--python", sys.executable, "-U", "yt-dlp[default,curl-cffi]"])
    cmds.append([sys.executable, "-m", "pip", "install", "-U", "-q", "yt-dlp[default,curl-cffi]"])
    for c in cmds:
        try:
            if subprocess.run(c, capture_output=True, timeout=180).returncode == 0: return True
        except Exception:
            pass
    return False


def download(link: str, use_browser_login: bool = False, browser: str | None = None):
    """Download one reel. Returns dict(path, id, site, creator, caption, duration). Raises LoginNeeded when Instagram
    wants a login and use_browser_login is False."""
    url, rid, site = parse(link)
    REELS.mkdir(parents=True, exist_ok=True)
    for old in REELS.glob("*"):  # never keep other people's videos lying around
        if time.time() - old.stat().st_mtime > 3600:
            try: old.unlink()
            except OSError: pass
    tmpl = str(REELS / f"{site}_{rid}.%(ext)s")
    errors, updated = [], False
    attempts = [None]
    if use_browser_login:
        attempts = [browser] if browser else BROWSERS
    for b in attempts:
        for _ in range(2):
            try:
                path, info = _try(url, tmpl, b)
                return {"path": str(path), "id": rid, "site": site, "url": url, "used_login": bool(b), "browser": b,
                        "creator": info.get("uploader") or info.get("channel") or info.get("uploader_id") or "",
                        "handle": info.get("uploader_id") or info.get("channel_id") or "",
                        "caption": (info.get("description") or "")[:400], "duration": info.get("duration")}
            except Exception as e:  # yt-dlp raises DownloadError with the site's message
                msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)); errors.append(f"{b or 'no login'}: {msg[:300]}")
                ml = msg.lower()
                stale = any(k in ml for k in ("impersonat", "unable to extract", "please report this issue", "yt-dlp -u", "update"))
                if stale and "cookie" not in ml and "browser" not in ml:
                    if not updated and _update_downloader():
                        updated = True
                        for k in [k for k in sys.modules if k.startswith("yt_dlp")]: del sys.modules[k]
                        continue
                break
        if b is None and any(_login_error(x) for x in errors):
            raise LoginNeeded(errors[-1])
    if use_browser_login:
        raise RuntimeError("couldn't download it even with your browser's Instagram login. Make sure you're logged in to "
                           "Instagram in Chrome, Edge, Firefox or Safari (Firefox works best), or download the reel on your "
                           "phone (Share > Download) and put it in Downloads.\nDetails: " + " | ".join(errors[-3:]))
    raise RuntimeError("couldn't download that reel. Details: " + " | ".join(errors[-3:]))


def forget(path):
    Path(path).unlink(missing_ok=True)

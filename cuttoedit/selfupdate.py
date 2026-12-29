# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Self-update for the Claude Desktop extension (Claude Desktop does not update extensions installed from a file).

Downloads the official repo snapshot over HTTPS from GitHub, checks it, and unpacks ONLY the cuttoedit/ code folder
into ~/.cuttoedit/app/<version>/. bundle/server.py (the extension launcher) loads it on the next start. Safety:
  - only https://codeload.github.com/prashdev/Cut.To.Edit (fixed address, nothing taken from tool input),
  - size limit, zip-slip protection (no absolute paths, no '..', only files under <repo>/cuttoedit/),
  - the snapshot's version must be the version GitHub advertised and newer than the running one,
  - its dependency list must equal what this extension already installed (otherwise: ask for a manual reinstall),
  - the new code must import cleanly before it is marked ready (ok.json written last),
  - old downloaded versions are pruned (newest two kept); the built-in copy is always the fallback."""
import io, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path
from cuttoedit import env

ZIP_URL = "https://codeload.github.com/prashdev/Cut.To.Edit/zip/refs/heads/main"
MAX_ZIP = 160 * 1024 * 1024


def _vt(v): return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


def _deps(text):
    m = re.search(r"(?ms)^dependencies\s*=\s*\[(.*?)^\]", text)          # up to the closing ] on its own line
    return sorted(re.findall(r'"([^"]+)"', m.group(1))) if m else None


def extension_dir():
    d = os.environ.get("CUTTOEDIT_EXTENSION_DIR")
    return Path(d) if d and (Path(d) / "manifest.json").exists() else None


def update(expect_version, current_version):
    """-> (ok: bool, message: str). Never raises."""
    ext = extension_dir()
    if not ext: return False, "not running as the Claude Desktop extension"
    if _vt(expect_version) <= _vt(current_version): return False, "already up to date"
    app = env.HOME / "app"; app.mkdir(parents=True, exist_ok=True)
    tmp = app / f".incoming-{os.getpid()}"
    try:
        req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "cut-to-edit-updater"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(MAX_ZIP + 1)
        if len(data) > MAX_ZIP: return False, "download too large"
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist(); top = names[0].split("/")[0] + "/"
        if not all(n.startswith(top) for n in names): return False, "unexpected download layout"
        pkg = top + "cuttoedit/"
        ver = re.search(r'__version__\s*=\s*"([^"]+)"', z.read(pkg + "__init__.py").decode("utf-8"))
        if not ver or ver.group(1) != expect_version:
            return False, f"GitHub snapshot is {ver.group(1) if ver else '?'}, expected {expect_version} - try again in a few minutes"
        want = _deps(z.read(top + "bundle/pyproject.toml").decode("utf-8"))
        have = _deps((ext / "pyproject.toml").read_text(encoding="utf-8"))
        if want != have: return False, "NEEDS_REINSTALL"           # new packages needed: a fresh .mcpb install
        if tmp.exists(): shutil.rmtree(tmp, ignore_errors=True)
        for n in names:
            if not n.startswith(pkg) or n.endswith("/"): continue
            rel = n[len(top):]
            parts = Path(rel).parts
            if Path(rel).is_absolute() or ".." in parts or "__pycache__" in parts or ":" in rel: return False, "unsafe file name in download"
            dest = tmp / rel; dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(n))
        # the new code must at least import before we hand it to the launcher
        chk = subprocess.run([sys.executable, "-c", "import cuttoedit.server, cuttoedit; print(cuttoedit.__version__)"],
                             cwd=str(tmp), capture_output=True, text=True, timeout=180,
                             env={**os.environ, "PYTHONPATH": str(tmp), "CUTTOEDIT_SELFTEST": "1"})
        if chk.returncode != 0 or chk.stdout.strip() != expect_version:
            return False, "the downloaded version did not pass its start-up check; kept the current one"
        final = app / expect_version
        if final.exists(): shutil.rmtree(final, ignore_errors=True)
        tmp.rename(final)
        (final / "ok.json").write_text(json.dumps({"version": expect_version, "deps": have, "at": time.time(), "from": ZIP_URL}))
        for old in sorted((d for d in app.iterdir() if d.is_dir() and (d / "ok.json").exists()), key=lambda d: _vt(d.name))[:-2]:
            shutil.rmtree(old, ignore_errors=True)
        return True, expect_version
    except Exception as e:
        return False, f"update download failed ({str(e)[:120]})"
    finally:
        if tmp.exists(): shutil.rmtree(tmp, ignore_errors=True)

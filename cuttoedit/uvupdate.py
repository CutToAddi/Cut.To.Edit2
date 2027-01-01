# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
# copy, redistribute, sell or publish modified versions of this code without written permission.
"""Update a `uv tool install` copy on Windows while Cut To Edit is running.

`uv tool install --force` deletes the whole program folder first. Windows refuses to delete programs and libraries that
are in use, and the updater itself always runs from that folder, so it stopped half way and left nothing that starts.
Here only Cut To Edit's own package is replaced, inside the same folder. Before anything is changed:
  - a dry run lists what would be removed; if that is more than Cut To Edit itself, the user updates by hand,
  - Cut To Edit's own files must not be open in another program (a render, for example).
Afterwards the new copy has to start and report its version."""
import os, re, subprocess, sys
from pathlib import Path

NAME = "cut-to-edit"


def _run(cmd, timeout=900):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def _tail(r): return (r.stderr or r.stdout or "").strip()[-400:]


def removed(text):
    """Names of the packages a `uv pip install --dry-run` would take out."""
    return {m.lower().replace("_", "-") for m in re.findall(r"(?m)^\s*-\s+([A-Za-z0-9._-]+?)(?:==|\s|$)", text)}


def busy_file(package, scripts):
    """First file of ours that Windows would refuse to delete, or None. Renaming a file to its own name changes nothing,
    but needs the same permission as deleting it."""
    for p in [*Path(package).rglob("*"), *Path(scripts).glob("cuttoedit*.exe")]:
        if not p.is_file(): continue
        try: os.rename(p, p)
        except FileNotFoundError: pass                  # a cache file that was replaced meanwhile
        except OSError: return p
    return None


def by_hand(uv, repo):
    """Plain steps for an update that can't run while the apps are open."""
    home = str(Path.home())
    prog = "$env:USERPROFILE" + uv[len(home):] if uv.lower().startswith(home.lower() + os.sep) else uv
    return ("1) quit every app that uses Cut To Edit completely (Claude, Codex, Antigravity, the Cut To Edit window for "
            "ChatGPT), also from the system tray 2) open PowerShell and run: "
            f'& "{prog}" tool install --python 3.12 --force --refresh {repo} 3) open the app again')


def update(uv, repo):
    """-> (ok, message). On success the message is the new version. Never raises."""
    changing = False
    try:
        python = str(Path(sys.prefix) / "Scripts" / "python.exe")
        cmd = [uv, "pip", "install", "--python", python, "--reinstall-package", NAME, "--refresh-package", NAME]
        target = f"{NAME} @ {repo}"
        dry = _run([*cmd, "--dry-run", target])
        if dry.returncode: return False, f"Nothing was changed. The update could not be prepared: {_tail(dry)}"
        out = removed(dry.stdout + "\n" + dry.stderr)
        if NAME not in out: return False, "Nothing was changed. The update could not be checked."
        if out - {NAME}:
            return False, "Nothing was changed. This update also replaces parts that are in use while Cut To Edit is open."
        busy = busy_file(Path(__file__).resolve().parent, Path(python).parent)
        if busy: return False, f"Nothing was changed. {busy.name} is in use, maybe by a video that is still rendering."
        changing = True
        r = _run([*cmd, target])
        if r.returncode: return False, f"The update stopped part way: {_tail(r)}"
        # -I: load the installed copy, never a cuttoedit folder that happens to be in the current directory
        chk = _run([python, "-I", "-c", "import cuttoedit.server, cuttoedit; print(cuttoedit.__version__)"], 180)
        if chk.returncode or not chk.stdout.strip(): return False, f"The new version did not start: {_tail(chk)}"
        return True, chk.stdout.strip().splitlines()[-1]
    except Exception as e:
        return False, ("The update stopped part way: " if changing else "Nothing was changed. ") + str(e)[:200]

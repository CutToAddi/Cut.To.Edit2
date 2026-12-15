# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE).
"""Print the CHANGELOG section for one version (used as the GitHub Release text)."""
import re, sys

ver = sys.argv[1]
log = open("CHANGELOG.md", encoding="utf-8").read()
for sec in re.split(r"(?m)^## ", log)[1:]:
    if sec.startswith(ver + " ") or sec.startswith(ver + "\n"):
        head, _, body = sec.partition("\n")
        print(f"**{head.split(':', 1)[1].strip() if ':' in head else head}**\n\n{body.strip()}\n\n"
              "**Install:** download `CutToEdit.mcpb` (Windows, or Mac via right-click > Open With > Claude) or "
              "`CutToEdit-Installer.zip` (Mac, with instructions) below. Already installed? Say \"update Cut To Edit\" in Claude.")
        break
else:
    print(f"Cut To Edit {ver}")

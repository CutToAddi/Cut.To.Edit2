# Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
# Source-available under the Cut To Edit Source-Available License (see LICENSE).
"""The graphics layers ('back' and 'front') of a render, photographed from the template page."""
import re

import cv2
import numpy as np

# Pictures, video and animation can change while the markup stays the same. url(#id) points inside the markup, so it is safe.
MOVES = re.compile(r"<(img|image|video|canvas|iframe|object|embed|script|animate|set|link)|url\((?!['\"]?#|&quot;#)|animation|transition|@import|@keyframes", re.I)
DRAW = "([t,l])=>{window.render(window.PLAN,t,l);return document.getElementById('stage').innerHTML}"


class Graphics:
    """graphics(t, "back") -> (colour, alpha), or (None, None) when the layer is empty.
    A layer is drawn from its markup alone, so one with the same markup as in its last frame is not photographed again."""
    def __init__(self, page):
        self.page, self.last = page, {}

    def __call__(self, t, name):
        html = self.page.evaluate(DRAW, [t, name])
        if name in self.last and self.last[name][0] == html:
            return self.last[name][1]
        got = self.photograph()
        self.last.pop(name, None)
        if not MOVES.search(html):
            self.last[name] = html, got
        return got

    def photograph(self):
        png = self.page.screenshot(omit_background=True, type="png")
        a = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255.
        if a.ndim == 2: a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
        if a.shape[2] == 3: return a, np.ones(a.shape[:2] + (1,), np.float32)
        if not a[..., 3].any(): return None, None
        return a[..., :3], a[..., 3:4]

    def forget(self):
        """Call when something outside the stage changes how it looks."""
        self.last.clear()

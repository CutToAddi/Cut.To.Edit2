"""Graphics layers are photographed again only when they can have changed."""
import unittest

import cv2
import numpy as np

from cuttoedit.engine.graphics import MOVES, Graphics


class Page:
    """Stands in for the browser. html(t, layer) is the markup; each photograph is a little different."""
    def __init__(self, html, alpha=255): self.html, self.alpha, self.shots = html, alpha, 0
    def evaluate(self, _, a): return self.html(*a)
    def screenshot(self, **_):
        self.shots += 1
        return cv2.imencode(".png", np.full((4, 3, 4), (self.shots, 20, 30, self.alpha), np.uint8))[1].tobytes()


class Reuse(unittest.TestCase):
    def test_same_markup_is_photographed_once_for_each_layer(self):
        p = Page(lambda t, n: f"<b>{n}</b>"); g = Graphics(p)
        first = g(0, "back"), g(0, "front"); again = g(1, "back"), g(1, "front")
        self.assertEqual(p.shots, 2)
        for a, b in zip(first, again): self.assertIs(a[0], b[0])
        self.assertFalse(np.array_equal(first[0][0], first[1][0]))

    def test_changed_markup_is_photographed_again(self):
        p = Page(lambda t, n: f"<b>{t}</b>"); g = Graphics(p)
        for t in (0, 1, 0): g(t, "back")
        self.assertEqual(p.shots, 3)

    def test_pictures_video_and_animation_are_always_photographed(self):
        for html in ('<img src="a.png">', '<video src="a.mp4"></video>', '<svg><image href="a"/></svg>', '<i style="background:url(a.png)"></i>',
                     '<i style="background:url(&quot;a.png&quot;)"></i>', "<style>@keyframes x{}</style>", '<i style="animation:x 1s"></i>', '<i style="transition:all 1s"></i>'):
            p = Page(lambda t, n: html); g = Graphics(p); g(0, "back"); g(1, "back")
            self.assertEqual(p.shots, 2, html)
        for html in ("", "<b>words</b>", '<rect fill="url(#mk)"/>', '<rect style="fill:url(&quot;#mk&quot;)"/>'): self.assertIsNone(MOVES.search(html), html)

    def test_empty_layer_has_no_picture(self):
        g = Graphics(Page(lambda t, n: "", alpha=0)); self.assertEqual(g(0, "back"), (None, None)); self.assertEqual(g(1, "back"), (None, None))

    def test_forget(self):
        p = Page(lambda t, n: "<b></b>"); g = Graphics(p); g(0, "back"); g.forget(); g(1, "back"); self.assertEqual(p.shots, 2)


if __name__ == "__main__": unittest.main()

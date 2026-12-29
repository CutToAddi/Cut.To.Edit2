"""Regression coverage for the two-panel Gaming Memes decision tool."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from cuttoedit import env, server
from cuttoedit.engine import gaming_director as gd


def signals():
    top, lower = np.full(400, 65.), np.full(400, 110.)
    motion, voice = np.ones(400), np.full(400, .02)
    for a in [60, 140, 210]:
        top[a:a+20] = 3
    motion[210:240] = 8
    top[330:] = 110
    voice[334:340] = .2
    return top, lower, motion, voice


class DirectorTests(unittest.TestCase):
    def test_detection(self):
        events, win = gd.detect(*signals())
        self.assertEqual(len(events), 3)
        self.assertGreater(events[2]["score"], events[1]["score"])
        self.assertAlmostEqual(win, 16.5, delta=.55)

    def test_no_false_celebration_or_blackout(self):
        game, face, movement, audio = signals()
        face[game < 22] = 0
        self.assertEqual(gd.detect(game, face, movement, audio), ([], None))
        self.assertEqual(gd.detect(game*0, face, movement, audio), ([], None))
        self.assertIsNone(gd.detect(game, face+110, movement, audio*0)[1])

    @patch.object(gd, "protect_faces")
    @patch.object(gd, "measure", side_effect=lambda src: signals())
    @patch.object(env, "duration", return_value=95.)
    def test_timeline(self, *_):
        moments, pieces, direction = gd.direct("test", [dict(type="text", text="Jump jump dash", t=.3)])
        self.assertEqual(sum(m["type"] == "wasted" for m in moments), 1)
        self.assertTrue(any(d["action"] == "three game punches" for d in direction["decisions"]))
        self.assertEqual(len(direction["replays"]), 3)
        for replay in direction["replays"]:
            self.assertLess(replay["speed"], 1.)
            self.assertTrue(all(s["until"] <= replay["t0"] or s["at"] >= replay["t1"] for s in pieces))
        self.assertTrue(all(s["from"]+s["until"]-s["at"] <= 95.01 for s in pieces))
        self.assertEqual({s["file"] for s in pieces}, {"repeat"})
        with self.assertRaises(ValueError):
            gd.direct("test", failures=[4, 4.3])
        with self.assertRaises(ValueError):
            gd.direct("test", win=1)

    def test_no_camera_zoom_outside_window(self):
        camera = gd.PanelMotion(None, dict(shots=[dict(t0=1, t1=2, panel="reaction", scale=1.35)], replays=[]))
        frame = np.arange(1920*1080*3, dtype=np.uint8).reshape(1920, 1080, 3)
        self.assertTrue(np.array_equal(frame, camera.frame(frame, 2)))
        zoomed = camera.frame(frame, 1.4)
        np.testing.assert_array_equal(frame[:900], zoomed[:900])
        self.assertFalse(np.array_equal(frame[900:], zoomed[900:]))

    def test_tool_override_does_not_publish(self):
        with TemporaryDirectory() as tmp, patch.object(env, "PROJECTS", Path(tmp)), \
                patch.object(env, "duration", return_value=20), patch.object(gd, "protect_faces"), \
                patch.object(gd, "measure", return_value=signals()):
            d = env.PROJECTS / "demo"
            d.mkdir()
            (d/"meta.json").write_text("{}")
            plan = json.loads(server.direct_gaming_edit("demo", failures=[], music=False))
            self.assertEqual(plan["music_choice"], "none")
            self.assertFalse(plan["gaming_direction"]["replays"])
            self.assertIn("reaction push-in", server._beats(plan, [], 12)[0][1])
            self.assertFalse((d/"plan.json").exists())
            self.assertFalse(list(d.rglob("*.mp4")))


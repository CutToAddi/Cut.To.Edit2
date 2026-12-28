import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cuttoedit import env, reaction_edit
from cuttoedit.engine import reactions as rx


def beat(start, end, job, **k):
    return dict(dict(start=start, end=end, job=job, happens="something happens", why="it matters here"), **k)


BEATS = [beat(0, 2, "hook", text="POV: *ONE* job"), beat(2, 5, "fail", hit=4), beat(5, 7, "reaction", move="crash_zoom", look="face", at=[.7, .4], hit=5.5),
         beat(7, 10, "fail", hit=9), beat(10, 12, "reaction", move="slow_motion", at=[.3, .4]), beat(12, 16, "payoff", hit=14, text="*WE DID IT*")]


class ReactionTests(unittest.TestCase):
    def test_needs_reason_and_payoff(self):
        _, bad, _ = rx.check([beat(0, 9, "try", why=""), beat(9, 15, "fail")], 20)
        self.assertEqual(len(bad), 2)

    def test_rejects_bad_values(self):
        for change in (dict(end=0), dict(move="spin"), dict(zoom=5), dict(start=float("nan")), dict(at=[2, 0]), dict(speed=0)):
            with self.assertRaises(ValueError):
                rx.check([dict(beat(1, 5, "try"), **change), beat(5, 8, "payoff")], 20)

    def test_song_stops_on_fail_and_lands_on_payoff(self):
        beats, bad, _ = rx.check(BEATS, 20)
        self.assertEqual(bad, [])
        cues = rx.song_cues(beats, 40)
        self.assertEqual([(a, z) for a, z, _ in cues], [(0, 4), (5, 9), (10, 18)])   # slow motion makes 2 s last 4 s
        a, _, src = cues[-1]
        self.assertAlmostEqual(src + beats[-1]["h"] - a, 40)

    def test_early_song_moment_waits(self):
        beats, _, _ = rx.check(BEATS, 20)
        a, _, src = rx.song_cues(beats, 1)[-1]
        self.assertEqual(src, 0)
        self.assertAlmostEqual(beats[-1]["h"] - a, 1)

    def test_fail_sounds_differ(self):
        beats, _, _ = rx.check(BEATS, 20)
        s = [x["type"] for x in rx.pick_sounds(beats, {"boing", "scratch", "boom", "ding"})]
        self.assertEqual(s, ["boing", "boom", "scratch", "ding"])

    def test_zoom_locks_to_nearest_face(self):
        faces = [(.3, .2, .1), (.7, .25, .2)]
        self.assertEqual(reaction_edit.nearest(faces, [.28, .5]), [.3, .2])
        self.assertEqual(reaction_edit.nearest(faces, None), [.7, .25])
        self.assertEqual(reaction_edit.nearest([], [.5, .5]), [.5, .5])

    def test_text_is_escaped(self):
        self.assertNotIn("<script", rx.overlay(0, 1, "<script>", "red")["html"])

    def test_examples_are_valid(self):
        for e in reaction_edit.examples():
            self.assertIn(e["job"], rx.JOBS)
            self.assertIn(e["move"], rx.MOVES)

    def test_hears_and_cuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "a.mp4", Path(tmp) / "b.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=20", "-f", "lavfi", "-i",
                            "anoisesrc=d=20:a=0.02,volume='if(between(t,8,9),20,1)':eval=frame", "-shortest", str(src)], check=True)
            self.assertTrue(any(abs(m["t"] - 8.5) < 1 for m in rx.listen(src)))
            beats, _, _ = rx.check(BEATS, 20)
            length = rx.cut(beats, src, out, face=src, offset=0)
            self.assertAlmostEqual(length, 18, places=1)
            self.assertAlmostEqual(env.duration(out), 18, delta=.1)
            wav = Path(tmp) / "m.wav"
            rx.music(src, rx.song_cues(beats, 8), length, wav)
            x = rx._pcm(wav, sr=48000)
            self.assertLess(np.abs(x[int(4.1 * 48000):int(4.9 * 48000)]).max(), 1e-4)


if __name__ == "__main__":
    unittest.main()

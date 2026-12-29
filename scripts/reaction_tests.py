import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cuttoedit import env, reaction_edit
from cuttoedit.engine import direct as dr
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

    def test_meme_brings_its_own_sound(self):
        have = {"meme-laughing-dog-1", "meme-laughing-dog-2", "meme-dancing-cat-music", "boom"}
        beats, _, _ = rx.check([beat(0, 3, "reaction", meme="laughing-dog", sound="none", hit=1), beat(3, 6, "reaction", meme="laughing-dog"),
                                beat(6, 9, "reaction", meme="dancing-cat"), beat(9, 12, "reaction", meme="laughing-dog", sound="boom"), beat(12, 15, "payoff")], 20)
        self.assertEqual([(s["t"], s["type"]) for s in rx.pick_sounds(beats, have)],
                         [(1, "meme-laughing-dog-1"), (3, "meme-laughing-dog-2"), (9, "boom")])

    def test_ending_keeps_only_the_best_look(self):
        level = np.full(200, -40.0); level[20:30] = -20; level[80:100] = -5        # a mumble at 1 s, the big laugh at 4 to 5 s
        def last(job, **k):
            return dr.goodbye(rx.check([beat(0, .5, "payoff"), beat(.5, 8, job, **k)], 20)[0][-1], level, 0)
        a, z = last("reaction")
        self.assertLess(z - a, 2.2)
        self.assertTrue(a <= 4 and z >= 5)
        a, z = last("reaction", hit=1.5)
        self.assertTrue(a <= 1.5 <= z)
        self.assertEqual(last("reaction", hold=True), (.5, 8))
        a, z = last("payoff", hit=2)
        self.assertTrue(a == .5 and 3.2 <= z <= 4.1)

    def test_clean_picture_and_hard_stop(self):
        from cuttoedit import server
        with tempfile.TemporaryDirectory() as tmp:
            beats, _, _ = rx.check(BEATS, 20)
            p, _ = server._prepare_plan(rx.plan(beats, set()), [], Path(tmp))
        self.assertEqual((p["fade_out"], p["dot_grid"], p["grain"]), (0, 0, 0))

    def direct(self, beats, **k):
        left = {t / 2: (.25, .4, .08, 1) for t in range(0, 40)}
        right = {t / 2: (.7, .4, .08, 5) for t in range(0, 40)}
        ss = dr.shots(beats, np.random.default_rng(1).uniform(-40, -10, 420), 0, [left, right], 9 / 16, True, **k)
        return ss, dr.lay(beats, ss)

    def test_tension_makes_shots_shorter(self):
        def median(t):
            beats, _, _ = rx.check([beat(0, 10, "try", tension=t), beat(10, 14, "payoff", tension=10)], 20)
            return np.median([s["t1"] - s["t0"] for s in self.direct(beats, opening=False)[0] if s["beat"] == 0])
        self.assertLess(median(9), median(3))

    def test_shots_stay_inside_beats_and_picture(self):
        beats, _, _ = rx.check(BEATS, 20)
        ss, total = self.direct(beats)
        self.assertAlmostEqual(sum(s["t1"] - s["t0"] for s in ss), total)
        self.assertTrue(all(abs(s["t1"] * 30 - round(s["t1"] * 30)) < 1e-6 for s in ss))
        for s in ss:
            b = beats[s["beat"]]
            self.assertTrue(b["start"] - .01 <= s["start"] < s["end"] <= b["end"] + .01)
            for x, y, w, h in (s["r0"], s["r1"]):
                self.assertTrue(x >= -1e-6 and y >= -1e-6 and x + w <= 1.0001 and y + h <= 1.0001)
        self.assertTrue(all(b["t0"] - .01 <= b["h"] <= b["t1"] + .01 for b in beats))

    def test_cold_open_never_shows_the_win(self):
        beats, _, _ = rx.check(BEATS, 20)
        opening = [s for s in self.direct(beats)[0] if s.get("teaser")]
        self.assertTrue(opening)
        self.assertTrue(all(beats[s["beat"]]["job"] != "payoff" for s in opening))

    def test_named_face_and_shared_ending(self):
        beats, _, _ = rx.check([beat(0, 4, "fail", who="left", hit=3), beat(4, 9, "reaction", who="right"), beat(9, 12, "payoff"),
                                beat(12, 17, "reaction", who="both")], 20)
        ss, _ = self.direct(beats, opening=False)
        self.assertEqual({s["who"] for s in ss if s["beat"] == 1}, {1})
        self.assertEqual({s["view"] for s in ss if s["beat"] == 3}, {"full_both"})

    def test_works_without_faces(self):
        beats, _, _ = rx.check(BEATS, 20)
        ss = dr.shots(beats, np.zeros(420), 0, [], 16 / 9, False)
        self.assertGreater(len(ss), len(BEATS))

    def test_review_blocks_render_until_it_passes(self):
        from cuttoedit import server
        self.assertTrue(any("REVIEW" in x for x in server._todo(dict(reaction_review="open"))))
        self.assertFalse(any("REVIEW" in x for x in server._todo(dict(reaction_review="passed"))))
        self.assertEqual(len(reaction_edit.story_check({})), 4)

    def test_text_is_escaped(self):
        self.assertNotIn("<script", rx.overlay(0, 1, "<script>", "red")["html"])

    def test_examples_are_valid(self):
        for e in reaction_edit.examples()["single_decisions"]:
            self.assertIn(e["job"], rx.JOBS)
            self.assertIn(e["move"], rx.MOVES)

    def test_hears_and_cuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "a.mp4", Path(tmp) / "b.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=20", "-f", "lavfi", "-i",
                            "anoisesrc=d=20:a=0.02,volume='if(between(t,8,9),20,1)':eval=frame", "-shortest", str(src)], check=True)
            self.assertTrue(any(abs(m["t"] - 8.5) < 1 for m in rx.listen(src)))
            beats, _, _ = rx.check(BEATS, 20)
            level, _ = rx.features(src)
            ss = dr.shots(beats, level, 0, [], 16 / 9, True, opening=False)
            length = dr.lay(beats, ss)
            dr.cut(ss, src, out, face=src)
            self.assertAlmostEqual(env.duration(out), length, delta=.1)
            before = np.abs(rx._pcm(out, 1, 2)).mean()
            self.assertGreater(dr.balance(out, [(0, length)])[0], 5)
            self.assertGreater(np.abs(rx._pcm(out, 1, 2)).mean(), before * 1.5)
            delayed = Path(tmp) / "late.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-ss", "3", "-i", str(src), "-c:v", "libx264", str(delayed)], check=True)
            self.assertAlmostEqual(dr.sync(src, delayed)[0], -3, delta=.06)
            wav = Path(tmp) / "m.wav"
            rx.music(src, rx.song_cues(beats, 8), length, wav)
            x = rx._pcm(wav, sr=48000)
            quiet = x[int((beats[1]["h"] + .1) * 48000):int((beats[1]["t1"] - .1) * 48000)]
            self.assertLess(np.abs(quiet).max(), 1e-4)


if __name__ == "__main__":
    unittest.main()

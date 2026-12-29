import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cuttoedit import env, journey_edit, reaction_edit
from cuttoedit.engine import comedy
from cuttoedit.engine import journey as jy
from cuttoedit.engine import reactions as rx


def shot(clip, job="person", pace="normal", start=0, **k):
    return dict(dict(clip=clip, start=start, job=job, pace=pace, why="it answers the shot before"), **k)


SHOTS = [shot(1, "breath", "hold"), shot(2), shot(3, "detail", "flash"), shot(1, "place", "flash", 5), shot(2, "movement", "flash", 5), shot(3, pace="normal", start=5),
         shot(1, "place", "short", 8), shot(2, "person", "hold", 8, moment=True), shot(3, "detail", "short", 8), shot(1, "person", "hold", 1)]
LONG = {1: 20.0, 2: 20.0, 3: 20.0}
FEEL = "it felt like the last day of summer"


def idea(n, **s):
    return dict(truth=f"a feeling number {n}", line="a window on a train", scores=dict(dict(feeling=4, people=4, pictures=4, surprise=3, ending=4), **s))


class JourneyTests(unittest.TestCase):
    def clean(self, shots=None, **k):
        return jy.check(shots or SHOTS, LONG, k.get("feeling", FEEL), k.get("opening", "quiet"), k.get("ending", "circle"))

    def test_a_good_plan_passes(self):
        out, bad, notes = self.clean()
        self.assertEqual((len(out), bad, notes), (10, [], []))

    def test_sends_back_what_an_editor_would(self):
        self.assertTrue(self.clean(feeling="nice")[1])
        self.assertTrue(self.clean(opening="airport")[1])
        for change, words in ((dict(why=""), "why is it here"), (dict(moment=True), "exactly one"), (dict(text="Wanderlust"), "thousand travel posts")):
            shots = [dict(s) for s in SHOTS]; shots[1].update(change)
            self.assertIn(words, " ".join(self.clean(shots)[1]))
        self.assertIn("nobody", " ".join(self.clean([dict(s, job="place") for s in SHOTS])[1]))
        self.assertIn("similar length", " ".join(self.clean([dict(s, pace="normal") for s in SHOTS])[1]))
        for change in (dict(clip=9), dict(start=99), dict(job="drone"), dict(pace="zoom"), dict(speed=9), dict(focus=[2, 0]), dict(start=float("nan"))):
            with self.assertRaises(ValueError): self.clean([dict(SHOTS[0], **change)] + SHOTS[1:])

    def test_the_moment_lands_on_the_song_and_not_every_cut_does(self):
        beats = np.arange(0, 120, .47); hit = float(beats[90]); out, _, _ = self.clean(); total, offset = jy.lay(out, LONG, beats, hit)
        m = next(s for s in out if s["moment"]); self.assertAlmostEqual(offset + m["t0"], hit, delta=.04)
        near = [float(np.abs(beats - offset - s["t0"]).min()) for s in out[1:]]
        self.assertLess(near[1], .05)                                            # the burst starts on a beat
        self.assertGreater(max(near), .08)
        self.assertTrue(all(a["t1"] == b["t0"] for a, b in zip(out, out[1:])))
        self.assertTrue(all(abs(s["t0"] * 30 - round(s["t0"] * 30)) < 1e-6 for s in out))
        self.assertAlmostEqual(out[-1]["t1"], total)

    def test_long_and_short_together(self):
        out, _, _ = self.clean(); jy.lay(out, LONG); d = [s["t1"] - s["t0"] for s in out]
        self.assertLess(min(d), .35); self.assertGreater(max(d), 1.5)

    def test_never_asks_a_clip_for_more_than_it_has(self):
        lengths = {1: 9.0, 2: 9.0, 3: 9.0}; out, _, _ = jy.check(SHOTS, lengths, FEEL, "quiet", "circle"); jy.lay(out, lengths, np.arange(0, 60, .5), 20.0)
        self.assertTrue(all(s["end"] <= lengths[s["clip"]] + .06 for s in out))

    def test_frames_people_in_wide_clips(self):
        s = dict(start=0, end=2, t0=0, t1=2, speed=1, focus=None); jy.frame_up(s, [{0.0: (.8, .4, .2, 0), 1.0: (.8, .4, .2, 0)}], 16 / 9, True)
        x, y, w, h = s["r0"]; self.assertTrue(x < .8 < x + w and x + w <= 1.0001 and abs(w * 16 / 9 / h - 9 / 16) < .01)

    def test_one_brain_three_ideas(self):
        self.assertTrue(comedy.choose([idea(1)], jy.SCORES, ("feeling", "people"))[1])
        best, bad = comedy.choose([idea(1), idea(2, feeling=5), idea(3)], jy.SCORES, ("feeling", "people"))
        self.assertEqual((best["truth"][-1], bad), ("2", []))
        self.assertTrue(comedy.choose([idea(n, people=1) for n in range(3)], jy.SCORES, ("feeling", "people"))[1])
        self.assertEqual(set(reaction_edit.JOURNEY) & {"voice", "ending"}, {"voice", "ending"})
        self.assertIn("one feeling", journey_edit.rules()["one_idea"])

    def test_looks_and_cuts_real_clips(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for i, src in enumerate(("testsrc2=s=640x360", "smptebars=s=360x640", "mandelbrot=s=640x360"), 1):
                paths[i] = Path(tmp) / f"{i}.mp4"; sound = [] if i == 2 else ["-f", "lavfi", "-i", "sine=300"]
                subprocess.run([env.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", src + ":r=30", *sound, "-t", "12", str(paths[i])], check=True)
            seen = jy.look(paths[1]); self.assertTrue(seen["wide"] and seen["stretches"])
            lengths = {i: env.duration(p) for i, p in paths.items()}; out, bad, _ = jy.check(SHOTS, lengths, FEEL, "quiet", "circle"); self.assertEqual(bad, [])
            total, _ = jy.lay(out, lengths)
            for s in out: jy.frame_up(s, [], 16 / 9 if s["clip"] != 2 else 9 / 16, True)
            jy.cut(out, paths, Path(tmp) / "out.mp4")
            self.assertAlmostEqual(env.duration(Path(tmp) / "out.mp4"), total, delta=.12)
            both = Path(tmp) / "both.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x180:r=30:d=3", "-f", "lavfi", "-i", "color=blue:s=320x180:r=30:d=3", "-filter_complex", "concat=n=2", str(both)], check=True)
            self.assertAlmostEqual(jy.look(both)["already_cut_at"][0], 3, delta=.3)

    def test_hidden_cut_with_the_same_colours(self):
        a = np.zeros((90, 160, 3), np.uint8); a[:, :80] = (40, 60, 200); a[:, 80:] = (200, 190, 180); b = a[:, ::-1].copy(); b[:30] = (30, 30, 30)
        pan = [np.roll(a, k * 2, 1) for k in range(8)]
        self.assertEqual(jy.jumps(pan), [])
        self.assertEqual(jy.jumps(pan + [np.roll(b, k * 2, 1) for k in range(8)]), [8])

    def test_title_is_escaped(self):
        self.assertNotIn("<script", jy.title(0, 1, "<script>")["html"])


if __name__ == "__main__":
    unittest.main()

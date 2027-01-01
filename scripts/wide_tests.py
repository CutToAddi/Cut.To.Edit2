"""Horizontal and long videos. Makes its own clips, so nothing is downloaded and no speech model is needed."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from cuttoedit import env, server, wide_edit as we
from cuttoedit.engine import wide as wd


def words(text, t=0.0, step=.3): return [dict(w=w, t0=round(t + i * step, 2), t1=round(t + i * step + .25, 2)) for i, w in enumerate(text.split())]


SAID = words("Why does this always fail?") + words("Um I tried it for 30 days.", 2.5) + words("I tried it for 30 days and wrote it down.", 6) + words("The notebook showed one clear answer.", 10) + words("So start with one page.", 13)
RULES = json.loads((env.PKG / "templates/wide-talk/template.json").read_text(encoding="utf-8"))["wide"]["rules"]


def clip(path, size="1280x720", d=16):
    subprocess.run([env.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={d}", "-f", "lavfi", "-i", f"sine=300:d={d}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


class Words(unittest.TestCase):
    def setUp(self): self.lines = wd.split(SAID, 1)

    def test_lines_end_with_sentences(self):
        self.assertEqual([s["say"] for s in self.lines][0], "Why does this always fail?"); self.assertEqual(len(self.lines), 5); self.assertEqual([s["n"] for s in self.lines], list(range(5)))

    def test_repeats_are_marked(self):
        lines = wd.split(words("No.") + words("I tried it for 30 days.", 2) + words("I tried it for 30 days and wrote it down.", 6), 1); self.assertEqual(list(wd.marks(lines)), [1])

    def test_numbers(self):
        self.assertEqual(wd.numbers("0-2, 4", 5), [0, 1, 2, 4]); self.assertEqual(wd.numbers([3, "0-1"], 5), [3, 0, 1])
        for bad in ("3-1", "9", "a"): self.assertRaises(ValueError, wd.numbers, bad, 5)

    def test_fillers_and_dropped_lines_go(self):
        p = wd.pieces([1, 3], self.lines); self.assertEqual(len(p), 2); self.assertGreater(p[0][1], 2.7); self.assertLess(p[0][2], 6); self.assertGreaterEqual(p[1][1], 9.5)

    def test_picture_and_sound_share_one_clock(self):
        s = [dict(ids=[0, 2], title="One"), dict(ids=[3, 4], title="Two")]; pics, sounds, where, chapters, total = wd.talk(s, [3], self.lines, {1: 16 / 9}, RULES)
        self.assertEqual(pics[0]["t0"], 0); self.assertAlmostEqual(pics[-1]["t1"], total, 5)
        for a, b in zip(pics, pics[1:]): self.assertAlmostEqual(a["t1"], b["t0"], 5)
        self.assertEqual(chapters[0]["t"], 0); self.assertEqual([c["title"] for c in chapters], ["One", "Two"]); self.assertGreater(where(3, "notebook"), s[1]["t0"]); self.assertRaises(ValueError, where, 1)
        for a in sounds: p = next(p for p in pics if abs(p["t0"] - a["t0"]) < 1e-6); self.assertAlmostEqual(p["start"], a["start"], 3)

    def test_cutaway_keeps_the_voice_in_place(self):
        base = [dict(t0=0, t1=6, clip=1, start=10, speed=1, kind="talk")]; r = wd.cutaways(base, [dict(t0=2, t1=4, clip=2, start=0, kind="cutaway")])
        self.assertEqual([(p["t0"], p["t1"], p["start"]) for p in r], [(0, 2, 10), (2, 4, 0), (4, 6, 14)])

    def test_long_text_is_sent_back(self):
        self.assertRaises(ValueError, wd.graphic, dict(type="word", text="x" * 30), 0, RULES, 9); self.assertRaises(ValueError, wd.graphic, dict(type="list", items=["one"]), 0, RULES, 9); self.assertRaises(ValueError, wd.graphic, dict(type="stat"), 0, RULES, 9)

    def test_part_number_can_stay_beside_a_product(self):
        step = dict(type="step"); self.assertFalse(wd.clash(step, dict(type="product", side="right"))); self.assertTrue(wd.clash(dict(type="product", side="left"), step)); self.assertTrue(wd.clash(dict(type="title"), step)); self.assertTrue(wd.clash(dict(type="stat"), dict(type="word")))

    def test_frame_shape(self):
        self.assertIsNone(wd.window(9 / 16)); x, y, w, h = wd.window(16 / 9, 1.2, (.05, .05, .2)); self.assertGreaterEqual(min(x, y), 0); self.assertAlmostEqual(w, h, 3); x, y, w, h = wd.window(4 / 3); self.assertAlmostEqual(w * 4 / 3 / h, 16 / 9, 2)

    def test_srt(self): self.assertIn("00:01:02,500 --> 00:01:04,000", wd.srt([dict(t0=62.5, t1=64, text="hi")]))


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); d = cls.d = Path(cls.tmp.name); clip(d / "talk.mp4"); clip(d / "tall.mp4", "360x640", 5); cv2.imwrite(str(d / "pic.jpg"), np.full((600, 900, 3), 120, np.uint8))
        cls.keep = [mock.patch.object(env, "PROJECTS", d / "projects"), mock.patch.object(wd, "heard", lambda p, language=None: SAID if Path(p).name == "talk.mp4" else [])]; [k.start() for k in cls.keep]; env.PROJECTS.mkdir()

    @classmethod
    def tearDownClass(cls): [k.stop() for k in cls.keep]; cls.tmp.cleanup()

    def ask(self, **k):
        return dict(dict(template="wide-talk", clips=[str(self.d / "talk.mp4")], hook="0", sections=[dict(title="The test", lines="2", why="what was tried"), dict(title="The answer", lines="3-4", why="what it showed")],
                         visuals=[dict(line=2, word="30", type="stat", value="30 days"), dict(line=3, type="cutaway", file=str(self.d / "tall.mp4"), **{"for": 1.5})]), **k)

    def build(self, pid=None, new=None, change=None, dry=False): return json.loads(we.build(server, pid, new or {}, change, dry))

    def film(self, pid, name):
        we.review(server, pid, [dict(question=q, answer="it is clear to a stranger", action="keep") for q in (we.FILM if "film" in name else we.QUESTIONS)], None)
        j = json.loads(we.render(server, pid, True, str(self.d / name)))["job_id"]; end = time.time() + 240
        while server.JOBS[j]["stage"] not in ("done", "failed") and time.time() < end: time.sleep(.2)
        return server.JOBS[j]

    def test_problems_come_back_in_words(self):
        r = self.build(new=self.ask(sections=[dict(title="A", lines="2", why="x"), dict(title="", lines="2-3", why="long enough")])); self.assertEqual(r["status"], "decide_again"); self.assertIn("no title", " ".join(r["problems"])); self.assertIn("Line 2", " ".join(r["problems"]))
        r = self.build(new=self.ask(visuals=[dict(line=1, type="word", text="HI")])); self.assertIn("not in the cut", r["problems"][0])
        r = self.build(new=self.ask(visuals=[dict(line=3, word="banana", type="word", text="HI")])); self.assertIn("does not contain", r["problems"][0])

    def test_talk_from_cut_to_file(self):
        r = self.build(new=self.ask()); self.assertEqual(r["status"], "cut"); pid = r["project_id"]
        self.assertIn("NOT RENDERED", we.render(server, pid, True, None)); text, sheet = we.review(server, pid, None, [1.0]); self.assertEqual(set(json.loads(text)["questions"]), set(we.QUESTIONS))
        c = self.build(pid, change=dict(change={"0": dict(value="a month")}), dry=True); self.assertIn("a month", " ".join(c["visuals"])); self.assertIn("30 days", " ".join(r["visuals"]))
        self.assertIn("answer_first", we.review(server, pid, [dict(question="hook", answer="strong enough for me", action="keep")], None)[0]); self.assertIn("NOT RENDERED", we.render(server, pid, False, None))
        B = self.film(pid, "out.mp4"); self.assertEqual(B["stage"], "done", B.get("error")); self.assertEqual(B["frames"]["expected"], B["frames"]["rendered"])
        im = wd.still(self.d / "out.mp4", 1); self.assertEqual(im.shape[:2], (1080, 1920)); self.assertTrue((self.d / "out.srt").read_text(encoding="utf-8").startswith("1\n"))
        with self.assertRaises(ValueError): we.render(server, pid, True, str(self.d / "talk.mp4"))

    def test_film_without_talking(self):
        S = lambda c, t, job, pace, **k: dict(clip=c, start=t, job=job, pace=pace, why="it adds to the feeling", **k)
        r = self.build(new=dict(template="wide-travel", clips=[str(self.d / n) for n in ("talk.mp4", "tall.mp4", "pic.jpg")], title="Home", feeling="quiet and then loud", opening="quiet", ending="circle",
                                shots=[S(1, 0, "place", "hold"), S(3, 0, "detail", "short"), S(2, 1, "person", "short"), S(1, 6, "person", "normal", moment=True), S(1, 11, "place", "flash")]))
        self.assertEqual(r["status"], "cut", r); B = self.film(r["project_id"], "film.mp4"); self.assertEqual(B["stage"], "done", B.get("error")); self.assertEqual(B["frames"]["expected"], B["frames"]["rendered"])
        im = wd.still(self.d / "film.mp4", 2); self.assertLess(im[:100].mean(), 4); self.assertGreater(im[400:600].mean(), 20)

    def kids(self, *slates, **k):
        return self.build(new=dict(template="kids-pop", clips=[str(self.d / "talk.mp4")], sections=[dict(title="All", lines="2-4", why="the whole lesson")], slates=list(slates), **k))

    def test_kids_pop(self):
        hero = dict(type="hero", line=2, title=["एक महीना", "30 days"], title_at=["~tried", "~30"], art="book", bg="sky"); speaker = dict(type="speaker", line=4, title="Start", bg="mint")
        r = self.kids(hero, speaker, title="My Book"); self.assertEqual(r["status"], "cut", r); self.assertEqual([s.split()[1] for s in r["slates"]], ["logo", "hero", "speaker", "logo"])
        c = self.build(r["project_id"], change=dict(remove=[1]), dry=True); self.assertEqual(len(c["slates"]), 3)
        B = self.film(r["project_id"], "kids.mp4"); self.assertEqual(B["stage"], "done", B.get("error")); self.assertEqual(B["frames"]["expected"], B["frames"]["rendered"])
        b, g, x = wd.still(self.d / "kids.mp4", 5)[540, 20]; self.assertGreater(min(b, g, x), 150)      # the sky slate, not the footage

    def test_kids_pop_problems(self):
        for s, words_ in ((dict(type="hero", line=2, title="A", art="dragon"), "no character"), (dict(type="hero", line=2, title="A", title_at="~banana", art="book"), "not spoken"), (dict(type="hero", line=0, title="A", art="book"), "not in the cut"), (dict(type="hero", line=2, title="A"), "needs art")):
            r = self.kids(s); self.assertEqual(r["status"], "decide_again"); self.assertIn(words_, " ".join(r["problems"]))
        r = self.kids(dict(type="hero", line=2, title="A", art="book"), dict(type="tag", line=2, text="hi")); self.assertIn("belongs on the talking shot", " ".join(r["problems"]))
        with self.assertRaises(ValueError): self.build(new=self.ask(slates=[dict(type="hero")]))

    def test_every_kids_slate_can_be_drawn(self):
        from cuttoedit.engine import kids, kids_cards as kc
        it = lambda n: [dict(art="soap", label=f"Item {i}") for i in range(n)]; P = dict(hero=dict(title="A", art="baby"), items=dict(title="A", items=it(6)), choice=dict(items=it(2)), number=dict(value="3", clock_hours=3), timer=dict(title="A", to=10, art="pot"), chain=dict(title="A", items=it(3)),
                 track=dict(title="A", moves=[dict(to="left"), dict(to="right")]), speaker=dict(title="A", window=[.3, .1, .3, .6]), logo=dict(title="A"), tag=dict(text="A"), step=dict(art="wash_1", text="A", number=1), bubble=dict(text="A"), title=dict(text="A"), name=dict(text="A", role="B"), circle=dict(), character=dict(art="kid"))
        self.assertEqual(set(P), {*kc.TYPES, *kids.STICKERS}); sc = [dict(v, type=k, t0=i * 4.0, t1=i * 4.0 + 4) for i, (k, v) in enumerate(P.items())]; slates, _, bad, _ = kids.build(sc, []); self.assertEqual(bad, [])
        with kids.Painter(slates, (1920, 1080)) as p:
            for s in slates: im = p.put(np.zeros((1080, 1920, 3), np.uint8), s["t0"] + 2.5); self.assertGreater(im.mean(), .2, s["type"])
        for names in kids.characters().values():
            for n in names: self.assertIn(n, kc.ART); self.assertTrue((kids.HOME / "art" / f"{n}.svg").is_file())

    def test_a_missing_browser_says_so(self):
        from unittest import mock
        from playwright.sync_api import sync_playwright
        from cuttoedit.engine import kids
        slates = [dict(t0=0, t1=4, card=True, solid=True, html="")]
        with mock.patch.object(env, "chrome", return_value="/no/such/browser"), self.assertRaisesRegex(Exception, "/no/such/browser"):
            with kids.Painter(slates, (320, 180)) as p: p.put(np.zeros((180, 320, 3), np.uint8), 1)
        with sync_playwright(): pass  # Nothing is left running, so the next drawing can still start.

    def test_other_tools_point_here(self):
        for t in ("wide-travel", "wide-talk", "wide-makeup", "wide-story", "kids-pop"): self.assertIn(t, we.styles(server)); self.assertTrue((env.PKG / "templates" / t / "preview.jpg").is_file())


if __name__ == "__main__": unittest.main()

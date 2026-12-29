import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cuttoedit import env, reaction_edit
from cuttoedit.engine import comedy
from cuttoedit.engine import direct as dr
from cuttoedit.engine import lines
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

    def test_three_ideas_and_a_strong_one(self):
        def idea(n, **s):
            return dict(truth=f"a truth about people {n}", line="POV: *ONE* job", scores=dict(dict(relatable=4, clear=4, faces=4, grows=4, bare=4), **s))
        self.assertTrue(comedy.choose([idea(1)])[1])
        self.assertTrue(comedy.choose([idea(1), idea(1), idea(2)])[1])
        best, bad = comedy.choose([idea(1), idea(2, relatable=5), idea(3, clear=3)])
        self.assertEqual((best["truth"][-1], bad), ("2", []))
        self.assertTrue(comedy.choose([idea(n, bare=1) for n in range(3)])[1])
        self.assertTrue(comedy.choose([dict(), dict(), dict()])[1])

    def test_feelings_become_choices(self):
        have = {"meme-vine-boom", "meme-gta-wasted-short", "meme-fart", "meme-violin-speech", "boom", "ding"}
        raw = [beat(0, 3, "fail", feel="disappointed"), beat(3, 5, "reaction", feel="fed_up"), beat(5, 7, "reaction", feel="laughing_at"),
               beat(7, 9, "fail", feel="disaster", tension=6), beat(9, 12, "fail", feel="disaster", tension=9),
               beat(12, 14, "reaction", feel="betrayed", move="none"), beat(14, 17, "payoff", feel="relieved")]
        got, said = comedy.feel(raw, have, {"meme-violin-speech": 60})
        self.assertEqual([b.get("move") for b in got], [None, "crash_zoom", "push_in", None, "wasted", "none", None])   # the bigger fail gets it
        self.assertEqual([b["sound"] for b in got], ["meme-fart", "meme-vine-boom", "none", "boom", "meme-gta-wasted-short", "none", "none"])
        self.assertEqual((got[2]["meme"], got[5]["music"], len(said)), ("laughing-dog", "off", 7))
        self.assertNotIn("move", raw[1])
        self.assertEqual(rx.check(got, 20)[1], [])
        with self.assertRaises(ValueError):
            comedy.feel([beat(0, 3, "fail", feel="sparkly")], have)

    def test_indian_memes_first_when_they_speak_hindi(self):
        pics = {"laughing-dog", "dancing-cat", *(m for v in comedy.DESI.values() for m in v[0])}; have = {"boom", "ding", "meme-laughing-dog-1", *("meme-" + p for p in pics), *(s for v in comedy.DESI.values() for s in v[1])}
        raw = [beat(0, 2, "try", feel="trouble_coming"), beat(2, 4, "fail", feel="disappointed"), beat(4, 6, "reaction", feel="confused"), beat(6, 8, "reaction", feel="laughing_at", tension=7),
               beat(8, 11, "payoff", feel="proud", tension=9)]
        got, _ = comedy.feel(raw, have, None, "indian", pics)
        self.assertEqual([b.get("meme") for b in got][:4], ["maza-aayega", None, "kehna-kya-chahte-ho", "akshay-laugh"])       # a win gets the dhol, not a fourth picture
        self.assertEqual((got[1]["sound"], got[2]["sound"], got[4]["sound"], got[4].get("meme")), ("meme-moye-moye", "none", "meme-dhol", None))
        world, _ = comedy.feel(raw, have, None, "global", pics)
        self.assertEqual([b.get("meme") for b in world], [None, None, None, "laughing-dog", "dancing-cat"])
        none, _ = comedy.feel(raw, {"boom", "ding"}, None, "indian", set())
        self.assertFalse(any(b.get("meme") for b in none))

    def test_every_feeling_works_without_the_meme_pack(self):
        kit = {"boom", "boing", "scratch", "thud", "ding", "sad_trombone"}
        for f in comedy.FEELS:
            got, _ = comedy.feel([beat(0, 3, "reaction", feel=f), beat(3, 6, "payoff")], kit)
            beats, bad, _ = rx.check(got, 20)
            self.assertEqual(bad, [])
            rx.pick_sounds(beats, kit)

    def test_memes_never_cover_a_face(self):
        person = lambda x, y: {t / 2: (x, y, .1, 0) for t in range(20)}
        shot = lambda a, z, view: dict(t0=a, t1=z, start=a, speed=1, view=view, r0=[0, 0, 1, 1], r1=[0, 0, 1, 1], ease="hold")
        x, y, z, k = dr.clear_spot([shot(0, 2, "full_both")], [person(.25, .35)], 0, 2, 300, 280, True)       # his face is in the usual corner
        self.assertEqual((x, z, k), (645, 2, 1))
        x, y, z, k = dr.clear_spot([shot(0, 1, "split_both"), shot(1, 2, "full_both")], [person(.25, .35), person(.75, .35)], 0, 2, 300, 700, True)
        leave = z
        x, y, z, k = dr.clear_spot([shot(0, 2, "full_close")], [person(.46, .3)], 0, 2, 450, 500, True)      # little room beside her: smaller
        self.assertTrue(z == 2 and k < 1)
        self.assertAlmostEqual(leave, 1)                                        # both corners taken after the cut: leave on the cut
        self.assertEqual(dr.clear_spot([shot(0, 2, "split_both")], [person(.5, .5)], 0, 2, 300, 280, True)[0], 135)

    def test_talking_meme_gets_the_game_area(self):
        from unittest import mock
        beats, _, _ = rx.check([beat(0, 4, "fail", hit=3), beat(4, 7, "reaction", meme="kehna-kya-chahte-ho", move="push_in"), beat(7, 9, "reaction", meme="laughing-dog"), beat(9, 12, "payoff")], 20)
        with mock.patch.object(rx, "talks", side_effect=lambda n: n.startswith("kehna")):
            ss, _ = self.direct(beats, opening=False)
        self.assertTrue(all(s["view"].startswith("split") for s in ss if s["beat"] == 1))
        self.assertTrue(any(s["view"].startswith("full") for s in ss if s["beat"] == 2))
        mine = [s for s in ss if s["beat"] == 1]
        left = {t / 2: (.25, .4, .08, 1) for t in range(40)}
        x, y, z, k = dr.clear_spot(mine, [left], mine[0]["t0"], mine[-1]["t1"], 560, 420, True, 0, True)
        self.assertEqual((x, k), (260, 1))
        self.assertLess(y + 420, rx.TOP - 19)

    def test_meme_on_a_cut_ignores_the_shot_before(self):
        shot = lambda a, z, view: dict(t0=a, t1=z, start=a, speed=1, view=view, r0=[0, 0, 1, 1], r1=[0, 0, 1, 1], ease="hold")
        faces = [{t / 2: (.3, .35, .16, 0) for t in range(20)}, {t / 2: (.7, .35, .16, 0) for t in range(20)}]
        for early in (0, 1e-9, .017, .034):
            x, y, until, k = dr.clear_spot([shot(0, 2, "full_both"), shot(2, 4, "split_close")], faces, 2 - early, 3.3, 560, 420, True, 0, True)
            self.assertEqual((x, until, k), (260, 3.3, 1))

    def test_text_moves_off_a_face(self):
        person = lambda x, y: {t / 2: (x, y, .16, 0) for t in range(20)}
        shot = lambda view: dict(t0=0, t1=2, start=0, speed=1, view=view, r0=[0, 0, 1, 1], r1=[0, 0, 1, 1], ease="hold")
        self.assertEqual(dr.text_height([shot("full_close")], [person(.5, .3)], 0, 2, 500, 200, True), 900)
        low = dr.text_height([shot("full_close")], [person(.5, .42)], 0, 2, 500, 200, True)
        self.assertGreater(low - 100, .42 * 1920 + .5 * .16 * 1920)
        self.assertEqual(dr.text_height([shot("full_close")], [], 0, 2, 500, 200, True), 900)

    def test_flags_machine_captions(self):
        clean = lambda t: rx.check([beat(0, 3, "try", text=t), beat(3, 6, "payoff")], 20)[0]
        self.assertTrue(comedy.captions(clean("At this point it's her *HOBBY*")))
        self.assertTrue(comedy.captions(clean("one two three four five six seven eight *NINE*")))
        for t in reaction_edit.humour()["captions"]["good"]:
            self.assertEqual(comedy.captions(clean(t)), [])

    def test_loud_chorus_stays_under_voices(self):
        import wave
        with tempfile.TemporaryDirectory() as tmp:
            song, out = Path(tmp) / "s.wav", Path(tmp) / "m.wav"
            t = np.arange(48000 * 20) / 48000
            x = np.sin(2 * np.pi * 300 * t) * np.where(t < 15, .05, .9)                  # quiet verse, loud chorus
            with wave.open(str(song), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes((x * 32767).astype(np.int16).tobytes())
            rx.music(song, [(0, 3, 16)], 3, out)
            self.assertLess(20 * np.log10(np.sqrt((rx._pcm(out, ch=2)[4000:-4000] ** 2).mean())), -23)

    def words(self, text, t=0.0, step=.4):
        return [dict(w=w, t0=round(t + i * step, 2), t1=round(t + i * step + .3, 2)) for i, w in enumerate(text.split())]

    def test_finds_the_wrong_word(self):
        said = self.words("jump jump dash jump jump dash jumping jumped jump jump dash jump jump dash") + self.words("jam jam", 20) + self.words("okay what happened now", 30)
        got = lines.funny(said, [32.5])
        self.assertEqual((got[0]["kind"], got[0]["heard"], got[0]["instead_of"], got[0]["times"]), ("wrong word", "jam", "jump", 2))
        self.assertEqual([g["heard"] for g in got[1:]], ["okay what happened now"])
        self.assertEqual(lines.funny(self.words("the tree is the thing the one the best are you at the top are they are we are"), []), [])
        self.assertEqual(lines.funny(self.words("we should really go over there and look"), []), [])

    def test_hindi_is_written_the_way_people_type_it(self):
        for a, b in {"अभी इधर क्या करना है": "abhi idhar kya karna hai", "चल साथ में चल": "chal saath men chal", "तू आगे जा": "tu aage ja",
                     "jump करो": "jump karo", "hello!": "hello!"}.items():
            self.assertEqual(lines.roman(a), b)

    def test_stuck_model_is_tidied(self):
        self.assertEqual(lines.tidy("- no no no no no no no no"), "no no no")
        self.assertEqual(lines.tidy("jump jump dash"), "jump jump dash")
        self.assertLess(len(lines.tidy("प्र" * 60)), 12)

    def test_voice_is_split_at_pauses(self):
        level = np.full(400, -60.0); level[20:60] = -10; level[100:300] = -10
        got = lines.pieces(level, 100)
        self.assertAlmostEqual(got[0][0], 101, delta=.2)
        self.assertGreaterEqual(len(got), 3)
        self.assertTrue(all(z - a <= 5.6 for a, z in got))

    def test_memes_are_built_in_for_a_new_user(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(env, "SFX", Path(tmp)):
            have = env.sfx_names(); pics = rx.pictures()
            self.assertTrue(all((rx.MEMES / v["file"]).is_file() for v in json.loads((rx.MEMES / "sprites.json").read_text()).values()))
            for taste, meme in (("global", "laughing-dog"), ("indian", "akshay-laugh")):
                raw, _ = comedy.feel([beat(0, 3, "reaction", feel="laughing_at"), beat(3, 6, "fail", feel="disaster"), beat(6, 9, "payoff")], have, None, taste, pics)
                p = rx.plan(rx.check(raw, 20)[0], have); html = " ".join(o["html"] for o in p["overlays"])
                self.assertIn(meme + ".webp", html); self.assertIn("wasted.png", html)
                self.assertEqual([s["type"].removesuffix("-1") for s in p["sfx"]][:2], ["meme-" + meme, "meme-gta-wasted-short"])
                self.assertTrue(all(env.sfx_path(s["type"]).is_file() for s in p["sfx"] if s["type"].startswith("meme-")))
            for memes, sounds in comedy.DESI.values():
                self.assertTrue(set(memes) <= pics and set(sounds) <= have and all("meme-" + m in have for m in memes))

    def test_finds_falls_in_one_half_of_the_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "g.mp4"
            subprocess.run([env.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "color=gray:s=640x360:r=30:d=20", "-f", "lavfi", "-i", "anoisesrc=d=20:a=0.1", "-vf",
                            "drawbox=x=0:y=0:w=320:h=360:color=black:t=fill:enable='between(t,6,7)+between(t,12,13)'", "-shortest", str(src)], check=True)
            got = rx.falls(src, 2, 20)
            self.assertEqual([g["view"] for g in got], ["left", "left"])
            self.assertAlmostEqual(got[0]["t"], 5.9, delta=.3); self.assertAlmostEqual(got[1]["back"], 13, delta=.3)

    def test_language_model_is_never_fetched_without_asking(self):
        from unittest import mock
        with mock.patch.object(env, "languages_ok", return_value=False), mock.patch.object(env, "_download") as got, \
                mock.patch.object(lines, "hear", return_value=self.words("kya hua")), mock.patch.object(rx, "listen", return_value=[]), \
                mock.patch.object(rx, "features", return_value=(np.zeros(200), np.zeros(200))):
            said, _ = lines.clues("x.mp4", 0, 10, language="hi")
        self.assertEqual((said[0]["say"], got.called), ("kya hua", False))

    def test_warns_when_a_cut_loses_the_line(self):
        found = [dict(t=20.0, until=20.7, kind="wrong word", heard="jam", instead_of="jump", times=2, laugh_after=None, loud=.9)]
        cut = lambda a, z, **k: rx.check([beat(0, 3, "try"), beat(a, z, "fail", **k), beat(30, 33, "payoff")], 40)[0]
        self.assertIn("loses it", lines.missed(found, cut(17, 20.2))[0])
        self.assertIn("wrong_word", lines.missed(found, cut(17, 22))[0])
        self.assertEqual(lines.missed(found, cut(17, 22, text="*JAMP!*", feel="wrong_word")), [])
        self.assertEqual(lines.missed(found, cut(5, 8)), [])
        two = rx.check([beat(17, 20.2, "fail"), beat(20.2, 22, "reaction", text="*JAMP!*", feel="wrong_word"), beat(30, 33, "payoff")], 40)[0]
        self.assertEqual(lines.missed(found, two), [])
        quiet, _ = comedy.feel([beat(17, 20, "fail", hit=19.8, feel="again"), beat(20, 22, "reaction", feel="wrong_word")], {"thud"})
        self.assertEqual(quiet[0]["sound"], "none")

    def test_wrong_word_is_big_and_on_the_hit(self):
        raw, _ = comedy.feel([beat(0, 3, "reaction", hit=1, feel="wrong_word", text="*JAMP!*"), beat(3, 6, "payoff")], {"boom"})
        beats, _, _ = rx.check(raw, 20)
        o = rx.plan(beats, {"boom"})["overlays"][0]
        self.assertAlmostEqual(o["t0"] + .3, 1)
        self.assertGreater(int(re.search(r"700 (\d+)px", o["html"])[1]), 100)
        self.assertEqual(rx.pick_sounds(beats, {"boom"})[:1], [])

    def test_long_footage_is_heard_only_around_moments(self):
        where = lines.spans([dict(t=100 * i, score=i) for i in range(1, 90)], 0, 9000)
        self.assertLess(sum(z - a for a, z in where), 620)
        self.assertEqual(lines.spans([], 5, 100), [(5, 100)])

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

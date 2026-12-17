"""CTS-001. Run with python -m unittest discover -s tests -v."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuttoedit import env, reel, server
from cuttoedit.engine import judge, remake


class CloneRights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.rid = "abcd1234"
        self.ref = root / "refs" / self.rid
        self.ref.mkdir(parents=True)
        self.clip = root / "own.mp4"
        self.clip.touch()
        (self.ref / "meta.json").write_text("{}")
        (self.ref / "analysis.json").write_text(json.dumps({"timeline": {"bpm": 120, "shots": [{"d": 2}]}}))
        self.enter_patch(patch.multiple(env, HOME=root, PROJECTS=root / "projects"))
        self.enter_patch(patch.object(server, "SANDBOX", None))
        self.enter_patch(patch.object(server, "_bounded", lambda label, fn, *args: fn(*args)))

    def enter_patch(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def test_link_and_file_do_not_extract_by_default(self):
        got = dict(path=self.clip, url="fixture", used_login=True)
        with patch.object(server, "_study", return_value=(self.rid, {"images": []}, {})), \
                patch.object(reel, "download", return_value=got), patch.object(server.subprocess, "run") as extract:
            server.analyze_reference(str(self.clip))
            self.assertTrue(self.clip.exists())
            server.clone_reel("fixture", use_browser_login=True)
            self.assertFalse(self.clip.exists())
            extract.assert_not_called()

    def test_download_removed_on_failure(self):
        with patch.object(reel, "download", return_value=dict(path=self.clip, url="fixture")), \
                patch.object(server, "_study", side_effect=RuntimeError), self.assertRaises(server.ToolError):
            server.clone_reel("fixture")
        self.assertFalse(self.clip.exists())

    def test_cached_reference_needs_explicit_declaration(self):
        (self.ref / "sound.m4a").touch()
        for rights in (None, "yes", True):
            with self.assertRaisesRegex(server.ToolError, "explicit"):
                server.remake_reel(self.rid, str(self.clip), music="reel", reference_audio_rights=rights)

    def test_no_retained_audio(self):
        with self.assertRaisesRegex(server.ToolError, "Study again"):
            server.remake_reel(self.rid, str(self.clip), music="reel", reference_audio_rights="owned")

    def test_talking_remake_with_cached_audio(self):
        snd = self.ref / "sound.m4a"
        snd.touch()
        project = env.PROJECTS / "test"
        project.mkdir(parents=True)
        (project / "meta.json").write_text('{"duration": 2}')
        (project / "words.json").write_text("[]")
        self.enter_patch(patch.multiple(remake, scan_clip=lambda path: {"path": str(path), "speech_share": 1},
                                        measure_light=lambda *args: {}, count_frames=lambda path: 60))
        self.enter_patch(patch.object(judge, "judge", return_value={"score": 90}))
        self.enter_patch(patch.object(server, "_start_project_impl", return_value="project_id: test"))
        self.enter_patch(patch.object(server, "_finish_like", return_value={}))
        save = self.enter_patch(patch.object(server, "_song_save", return_value=dict(start=0, end=2, bpm=120, lead=False, vol=.3)))

        def plan(**options):
            result = server.remake_reel(self.rid, str(self.clip), mode="talking", **options)
            return json.loads(result.split("\n\n")[0])["plan_base"]

        for args in ({}, {"music": "auto"}, {"reference_audio_rights": "owned"}):
            self.assertEqual(plan(**args)["music_bpm"], 120)
        self.assertEqual(plan(music="none")["music_choice"], "none")
        with self.assertRaisesRegex(server.ToolError, "explicit"):
            plan(song=str(snd))
        save.assert_not_called()
        self.assertIn("song", plan(music="reel", reference_audio_rights="licensed"))
        self.assertEqual(save.call_args.args[1], snd)

    def test_starter_matches_manifest(self):
        manifest = json.loads((env.PKG.parent / "bundle" / "manifest.json").read_text())
        prompt = next(p for p in manifest["prompts"] if p["name"] == server.CLONE_PROMPT_NAME)
        self.assertEqual(prompt["text"], server.CLONE_PROMPT_TEXT)
        self.assertEqual(prompt["description"], server.CLONE_PROMPT_DESCRIPTION)

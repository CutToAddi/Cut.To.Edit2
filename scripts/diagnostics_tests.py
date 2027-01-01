"""The problem report must help, never raise, and never hold anything personal."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from cuttoedit import diagnostics as dg, server

SECRET = ("priya", "birthday", "clinic", "token", "sharma", "जन्मदिन")
ERRORS = [
    r"C:\Users\Priya Sharma\My Clips\birthday at clinic.mp4: No such file or directory",
    "/Users/priya/Movies/birthday at clinic.mov: Invalid data found",
    "/home/priya/birthday",
    "cannot read media: ~/Downloads/Priya's birthday.mp4",
    "couldn't find 'Priya's birthday.mp4' in Downloads",
    "couldn't find birthday at clinic.mp4 in Downloads",
    "file:///C:/Users/Priya%20Sharma/birthday.png failed",
    r"\\priya-nas\clips\birthday",
    "GET https://example.org/reel/priya?token=abc failed",
    "mail priya.sharma@example.org",
    'the line "birthday at the clinic" is not in the transcript',
    "the line “birthday at the clinic” is missing",
    "नहीं मिला: जन्मदिन.mp4",
    "[in#0 @ 000001] Error opening input file C:/Users/Priya/birthday.mp4.\nError opening input files",
]


class Diagnostics(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.home = Path(tmp.name) / "data"
        p = patch.object(dg.env, "HOME", self.home); p.start(); self.addCleanup(p.stop)
        p = patch.object(dg.env, "status", return_value={"ffmpeg": True, "speech_model": False, "other_languages": False, "home": "/home/priya"}); p.start(); self.addCleanup(p.stop)

    def fail(self, text, kind=ValueError):
        try: raise kind(text)
        except kind as e: return e

    def test_nothing_personal(self):
        for text in ERRORS:
            got = dg.clean(text).lower()
            for word in SECRET: self.assertNotIn(word, got, text)
            dg.note("start_project", self.fail(text))
            for word in SECRET: self.assertNotIn(word, (self.home / "errors.json").read_text(encoding="utf-8").lower(), text)

    def test_names_of_the_user_and_the_computer(self):
        with patch.dict(dg.os.environ, USERNAME="Sharma"), patch.object(dg.platform, "node", return_value="PRIYA-PC"):
            self.assertEqual(dg.clean("denied for sharma on priya-pc"), "denied for <name> on <name>")

    def test_keeps_what_helps(self):
        got = dg.clean('compose failed:\n  File "C:\\Users\\Priya\\site-packages\\cuttoedit\\engine\\compose.py", line 90, in grade\nValueError: bad shape (3, 4)')
        self.assertIn("File <compose.py>, line 90, in grade", got)
        self.assertIn("ValueError: bad shape (3, 4)", got)
        self.assertIn("No space left on device", dg.clean("[Errno 28] No space left on device"))

    def test_last_errors_only(self):
        for i in range(9): dg.note(f"tool{i}", self.fail("x"))
        self.assertEqual([e["what"] for e in dg._errors()], [f"tool{i}" for i in range(4, 9)])
        e = self.fail("once"); dg.note("first", e); dg.note("second", e)
        self.assertEqual(dg._errors()[-1]["what"], "first")

    def test_report_survives_anything(self):
        self.home.mkdir(parents=True)
        for bad in ("{", "{}", '[1, {"text": null}]'):
            (self.home / "errors.json").write_text(bad)
            self.assertIn("Cut To Edit: ", dg.report("source"))
        with patch.object(dg.env, "status", side_effect=OSError("/home/priya")), patch.object(dg.env, "ffmpeg", side_effect=OSError("x")):
            text = dg.report("source")
        self.assertIn("Setup: could not be read (OSError)", text); self.assertNotIn("priya", text)

    def test_note_never_raises(self):
        with patch.object(dg.Path, "mkdir", side_effect=PermissionError): dg.note("x", self.fail("x"))

    def test_report(self):
        text = dg.report("uv_tool", {"a": {"stage": "failed"}})
        for part in ("(uv_tool)", "speech_model MISSING", "other_languages not added (optional)", "Renders since start: failed", "Last errors: none", "numpy "):
            self.assertIn(part, text)
        self.assertNotIn("priya", text)

    def test_tools_remember_their_errors(self):
        with self.assertRaises(ToolError): server.get_plan("nothing here")
        last = dg._errors()[-1]
        self.assertEqual((last["what"], last["kind"]), ("get_plan", "ValueError")); self.assertTrue(last["where"].startswith("server.py:"))

        def broken(): raise KeyError("words")
        with patch.object(server, "WAIT", 5), self.assertRaises(RuntimeError) as seen: server._bounded("transcribing", broken)
        dg.note("start_project", seen.exception)
        self.assertEqual([e["what"] for e in dg._errors()], ["get_plan", "transcribing"])

    def test_diagnose(self):
        text = server.diagnose()
        self.assertIn(dg.FORM, text); self.assertIn("Last errors", text)
        form = Path(__file__).parents[1] / ".github" / "ISSUE_TEMPLATE" / dg.FORM.split("template=")[1]
        self.assertTrue(form.is_file())


if __name__ == "__main__":
    unittest.main()

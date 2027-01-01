"""The Windows updater must never remove the program it runs from. Nothing is installed or downloaded here."""
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cuttoedit import server, uvupdate

REPO = "git+https://example.org/repo"
OWN = " - cut-to-edit==2.11.1 (from git+https://example.org/repo@abc)\n + cut-to-edit @ git+https://example.org/repo@def\n"


def done(code=0, out="", err=""): return subprocess.CompletedProcess([], code, out, err)


class Update(unittest.TestCase):
    def run_update(self, *results, busy=None):
        with patch.object(uvupdate, "_run", side_effect=results) as run, \
             patch.object(uvupdate, "busy_file", return_value=busy):
            return uvupdate.update("uv", REPO), [c.args[0] for c in run.call_args_list]

    def test_replaces_only_our_package(self):
        (ok, msg), cmds = self.run_update(done(err=OWN), done(), done(out="2.13.0\n"))
        self.assertEqual((ok, msg), (True, "2.13.0"))
        self.assertIn("--dry-run", cmds[0])
        self.assertNotIn("--dry-run", cmds[1])
        for c in cmds[:2]:
            self.assertEqual(c[1:3], ["pip", "install"])
            self.assertEqual(c[c.index("--reinstall-package") + 1], "cut-to-edit")

    def test_new_packages_are_fine(self):
        (ok, _), _ = self.run_update(done(err=OWN + " + newpkg==1.0\n"), done(), done(out="2.13.0\n"))
        self.assertTrue(ok)

    def test_stops_before_changing_anything(self):
        for dry, busy in [(done(err=OWN + " - numpy==2.0\n + numpy==2.1\n"), None), (done(1, err="offline"), None),
                          (done(err="unreadable"), None), (done(err=OWN), Path("song.mp3")), (OSError("no uv"), None)]:
            (ok, msg), cmds = self.run_update(dry, busy=busy)
            self.assertFalse(ok)
            self.assertIn("Nothing was changed", msg)
            self.assertEqual(len(cmds), 1)

    def test_failures_are_reported(self):
        for rest in [(done(1, err="denied"),), (done(), done(1, err="ImportError")), (subprocess.TimeoutExpired("uv", 900),)]:
            (ok, msg), _ = self.run_update(done(err=OWN), *rest)
            self.assertFalse(ok)
            self.assertNotIn("Nothing was changed", msg)

    def test_removed(self):
        self.assertEqual(uvupdate.removed(OWN + " - typing_extensions==4.1\n"), {"cut-to-edit", "typing-extensions"})

    @unittest.skipUnless(os.name == "nt", "file locks are a Windows thing")
    def test_open_file_is_busy(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "song.mp3"; f.write_bytes(b"x")
            self.assertIsNone(uvupdate.busy_file(tmp, tmp))
            with f.open("rb"): self.assertEqual(uvupdate.busy_file(tmp, tmp), f)


class Tool(unittest.TestCase):
    def call(self, windows, result=(True, "2.13.0")):
        with TemporaryDirectory() as tmp, patch.object(server, "_check_update", return_value={"newer": True, "latest": "2.13.0", "current": "2.12.0"}), \
             patch.object(server, "_install_kind", return_value="uv_tool"), patch.object(server.shutil, "which", return_value="uv"), \
             patch.object(server.env, "HOME", Path(tmp)), patch.object(server, "WINDOWS", windows), \
             patch.object(uvupdate, "update", return_value=result) as own, \
             patch.object(server.subprocess, "run", return_value=done()) as run:
            return server.update_cut_to_edit(), own, run

    def test_windows_never_reinstalls_the_folder(self):
        text, own, run = self.call(True)
        self.assertIn("Updated to 2.13.0", text)
        own.assert_called_once()
        run.assert_not_called()

    def test_windows_failure_gives_steps(self):
        text, _, run = self.call(True, (False, "Nothing was changed."))
        self.assertIn("quit every app", text)
        self.assertIn("tool install", text)
        run.assert_not_called()

    def test_other_systems_as_before(self):
        text, own, run = self.call(False)
        self.assertIn("Updated to 2.13.0", text)
        own.assert_not_called()
        self.assertEqual(run.call_args.args[0][1:3], ["tool", "install"])


class InstallScripts(unittest.TestCase):
    def test_check_before_and_after_every_forced_install(self):
        guards = set()
        for f in sorted((Path(__file__).parents[1] / "install").glob("*.ps1")):
            lines = [l.strip() for l in f.read_text(encoding="utf-8").splitlines()]
            at = [i for i, l in enumerate(lines) if l.startswith("uv tool install")]
            self.assertEqual(len(at), 1, f.name)
            guards.add("\n".join(lines[at[0] - 6:at[0]]))
            self.assertIn("if ($LASTEXITCODE) { throw", lines[at[0] + 1], f.name)
        self.assertEqual(len(guards), 1, "the scripts are downloaded one by one, so each needs the same check")
        self.assertIn("Get-CimInstance Win32_Process", guards.pop())


if __name__ == "__main__":
    unittest.main()

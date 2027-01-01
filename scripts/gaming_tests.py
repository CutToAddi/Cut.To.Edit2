"""Run against the source tree or a clean wheel with CUTTOEDIT_HOME set to an empty directory."""
import json, os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cuttoedit import env, server


class GamingMemes(unittest.TestCase):
    def test_builtin(self):
        rows = json.loads(server.list_templates())
        row, = [r for r in rows if r["id"] == "gaming-memes"]
        self.assertEqual((row["name"], row["source"]), ("Gaming Memes", "built-in"))
        self.assertIn("Gaming Memes", server.show_styles()[0])
        self.assertTrue((env.GAMING / "preview.jpg").is_file())
        card = json.loads(server.get_template(row["id"]))
        self.assertEqual(len(card["songs"]), 14)
        for song in card["songs"]:
            self.assertTrue((env.GAMING / "music" / (song["file"] + ".mp3")).is_file())
        self.assertEqual(len(card["sounds"]), 83)
        for cue in card["sounds"]:
            self.assertTrue(env.sfx_path(cue).is_file())
        self.assertEqual(env.sfx_path("meme-pew").parent.name, "extra")
        self.assertEqual(env.sfx_path("thud"), env.SFX / "thud.wav")

    def test_helper_and_media_in_restricted_mode(self):
        memes = env.GAMING / "memes"
        cards = sorted(memes.glob("card-*.mp4"))
        self.assertEqual(len(cards), 7)
        self.assertEqual(len(list((memes / "green-screen").glob("*.mp4"))), 3)
        for sprite in json.loads((memes / "sprites.json").read_text(encoding="utf-8")).values():
            self.assertTrue((memes / sprite["file"]).is_file())
        moments = [dict(type="card", name=p.stem[5:], t=i*2) for i, p in enumerate(cards)]
        moments.extend(dict(type=k, t=i*2+14) for i, k in enumerate(("wasted", "cat", "dog", "boxing-cat")))
        moments.append(dict(type="sound", t=23, sound="pew"))
        with TemporaryDirectory() as tmp, patch.object(env, "PROJECTS", Path(tmp)), \
                patch.object(server, "SANDBOX", [Path(tmp).resolve()]), patch.object(env, "duration", return_value=25):
            d = Path(tmp) / "sample"
            d.mkdir()
            (d / "meta.json").write_text("{}")
            # Real paths here, also when this checkout is inside the home folder (it is on GitHub). Masking is tested below.
            with patch.object(server, "_HOMES", []):
                plan = json.loads(server.gaming_memes("plan", project_id="sample", moments=moments))
            home = env.GAMING.parents[2]
            with patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home)), patch.object(server, "_HOMES", server._home_forms()):
                masked = server._mask(plan)
                self.assertIn("file://~/", masked["overlays"][0]["html"])
                p, _ = server._prepare_plan(masked, [], d)
            self.assertEqual(p["overlays"], plan["overlays"])
            self.assertEqual([Path(b["src"]) for b in p["broll"]], cards)
            self.assertEqual(p["sfx"][-1]["type"], "meme-pew")
            with self.assertRaises(ValueError):
                server._guard_plan({"src": str(env.GAMING / "gaming_memes.py")})


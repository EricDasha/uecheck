"""Offline tests: nothing here launches a game.

Run with:  python -m unittest discover -s tests
"""
from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from uecheck import campaign, config, inventory, report


def make_zip(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)


class InventoryTests(unittest.TestCase):
    def test_zip_and_folder_become_mods(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_zip(root / "cool-mod-1.2.3.zip", {"CoolMod.pak": b"x" * 64})
            make_zip(root / "no-paks-here.zip", {"readme.txt": b"hi"})
            folder = root / "Loose Mod"
            folder.mkdir()
            (folder / "Loose_P.pak").write_bytes(b"y" * 32)

            mods = inventory.build(root)
            ids = [m.id for m in mods]
            self.assertIn("cool-mod-1-2-3", ids)
            self.assertIn("loose-mod", ids)
            self.assertNotIn("no-paks-here", ids)  # no pak -> not testable
            self.assertEqual(len(mods), 2)

    def test_newer_bigger_build_wins_duplicate_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_zip(root / "mod-a.zip", {"a.pak": b"1"})
            make_zip(root / "mod.a.zip", {"a.pak": b"1" * 500})
            mods = inventory.build(root)
            self.assertEqual(len(mods), 1)
            self.assertEqual(mods[0].size > 100, True)

    def test_inventory_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_zip(root / "m.zip", {"m.pak": b"z"})
            mods = inventory.build(root)
            inventory.save(root, mods)
            again = inventory.load(root)
            self.assertEqual([m.id for m in mods], [m.id for m in again])


class ConfigTests(unittest.TestCase):
    def test_missing_paks_dir_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.default_config()
            cfg["game"].update({"process": "Game-Win64-Shipping",
                                "paks_dir": str(Path(tmp) / "nope"),
                                "steam_appid": 1})
            with self.assertRaises(config.ConfigError):
                config.validate(cfg)

    def test_defaults_are_not_shared(self) -> None:
        a = config.default_config()
        b = config.default_config()
        a["game"]["name"] = "changed"
        self.assertEqual(b["game"]["name"], "")


class ReportTests(unittest.TestCase):
    def test_report_separates_group_pass_from_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = {
                "baseline": "OK",
                "log": ["baseline_001 OK -", "group_002 OK a,b"],
                "results": {
                    "a": {"status": campaign.OK_GROUP, "label": "a", "detail": {}},
                    "b": {"status": campaign.CRASH, "label": "b",
                          "detail": {"error": "Fatal error!", "round": "group_003"}},
                    "c": {"status": campaign.OK_SINGLE, "label": "c", "detail": {}},
                },
            }
            (root / campaign.STATE).write_text(json.dumps(state), encoding="utf-8")
            text = report.build(root, config.default_config())
            self.assertIn("Confirmed crashes", text)
            self.assertIn("not individually verified", text)
            self.assertIn("Fatal error!", text)


class CampaignTests(unittest.TestCase):
    def test_state_is_dropped_when_game_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = config.default_config()
            cfg["game"].update({"process": "A", "paks_dir": tmp, "steam_appid": 1})
            camp = campaign.Campaign(root, cfg, [])
            camp.state["results"]["x"] = {"status": campaign.CRASH, "label": "x", "detail": {}}
            camp.save()

            cfg2 = config.default_config()
            cfg2["game"].update({"process": "B", "paks_dir": tmp, "steam_appid": 2})
            fresh = campaign.Campaign(root, cfg2, [])
            self.assertEqual(fresh.state["results"], {})


if __name__ == "__main__":
    unittest.main()

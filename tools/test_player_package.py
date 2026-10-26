import tempfile
import unittest
from pathlib import Path

from player_package import export_player, import_player

TEST_TMP = Path(__file__).resolve().parents[1] / "rom" / "build"


class PlayerPackageTests(unittest.TestCase):
    def test_round_trip_includes_external_assets(self):
        with tempfile.TemporaryDirectory(dir=TEST_TMP) as tmp:
            root = Path(tmp)
            portrait = root / "portrait.png"
            blend = root / "tete.blend"
            portrait.write_bytes(b"png-content")
            blend.write_bytes(b"blend-content")
            item = {"kind": "player", "title": "Harper Evans", "full_name": "Harper Evans",
                    "custom_portrait": str(portrait), "custom_head_blend": str(blend), "stats": [1, 2]}
            package = root / "harper.ie2perso"
            export_player(item, package, root)
            portrait.unlink()
            blend.unlink()
            restored = import_player(package, root)
            self.assertEqual(restored["stats"], [1, 2])
            self.assertEqual(Path(restored["custom_portrait"]).read_bytes(), b"png-content")
            self.assertEqual(Path(restored["custom_head_blend"]).read_bytes(), b"blend-content")

    def test_missing_asset_fails_before_export(self):
        with tempfile.TemporaryDirectory(dir=TEST_TMP) as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "Fichier manquant"):
                export_player({"kind": "player", "custom_icon": "missing.png"}, root / "x.ie2perso", root)


if __name__ == "__main__":
    unittest.main()

import struct
import unittest
from pathlib import Path

import ndspy.rom

import shoe_assets as S
from separate_custom_map import plain, raw_entries

ROOT = Path(__file__).resolve().parents[1]


class ShoeAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = str(ROOT / 'rom/original/jeu.nds')

    def rom(self):
        return ndspy.rom.NintendoDSRom.fromFile(self.path)

    def test_keys_roundtrip(self):
        self.assertEqual(S.split_key(20122), (2, 1, 22))
        self.assertEqual(S.key_of(3, 2, 23), 30223)

    def test_color_conversion(self):
        self.assertEqual(S.rgb_to_bgr555('#ff0000'), 0x001F)
        self.assertEqual(S.bgr555_to_rgb(0x001F), '#ff0000')

    def test_set_palette_changes_every_build_in_both_versions(self):
        rom = self.rom()
        colors = [0x18C2] + [(31 * j // 16) for j in range(1, 16)]
        self.assertGreaterEqual(S.set_palette(rom, 0, 1, colors), 2)
        for bank in S.BANKS:
            entries = raw_entries(rom, S.BASE + bank)
            for build in range(3):
                key = S.key_of(0, build, 1)
                if key in entries:
                    self.assertEqual(S.read_palette(plain(entries[key])), colors)
        self.assertEqual(S.get_palette(rom, 0, 1), colors)
        # un autre modèle reste intact
        self.assertNotEqual(S.get_palette(rom, 0, 2), colors)

    def test_create_model_adds_blocks_and_info_row(self):
        rom = self.rom()
        rows = len(rom.getFileByName(S.SHOES_INFO)) // S.ROW
        colors = [0x18C2] + [0x7C00] * 15
        prefix, model = S.create_model(rom, 0, 1, colors)
        self.assertEqual((prefix, model), (0, S.FIRST_FREE_MODEL))
        self.assertEqual(len(rom.getFileByName(S.SHOES_INFO)) // S.ROW, rows + 1)
        row = bytes(rom.getFileByName(S.SHOES_INFO))[rows * S.ROW:]
        self.assertEqual((row[0], row[1]), (0, model))
        self.assertEqual(S.get_palette(rom, 0, model), colors)
        self.assertNotEqual(S.get_palette(rom, 0, 1), colors)
        # un deuxième modèle prend le numéro suivant
        self.assertEqual(S.create_model(rom, 0, 1, colors)[1], model + 1)

    def test_glove_palette_roundtrip(self):
        rom = self.rom()
        self.assertEqual(S.glove_count(rom), 35)
        colors = [0] + [0x7C1F] * 15
        S.set_glove(rom, 3, colors)
        self.assertEqual(S.get_glove(rom, 3), colors)
        self.assertNotEqual(S.get_glove(rom, 4), colors)
        with self.assertRaises(ValueError):
            S.set_glove(rom, 99, colors)


if __name__ == '__main__':
    unittest.main()

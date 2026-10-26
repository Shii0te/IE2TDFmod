"""Old custom-map builds must not leave the northern Hokkaido exit redirected."""
import unittest
from pathlib import Path

import ndspy.rom

from mapmod import map_key
from restore_hokkaido_exit import restore_stale_hokkaido_exit
from separate_custom_map import MAP_ARCHIVES, plain, raw_entries

ROOT = Path(__file__).resolve().parents[1]


class HokkaidoExitTests(unittest.TestCase):
    def test_repair_only_stale_exit(self):
        original = ndspy.rom.NintendoDSRom.fromFile(str(ROOT / 'rom/original/jeu.nds'))
        current = ndspy.rom.NintendoDSRom.fromFile(str(ROOT / 'rom/build/mod_complet.nds'))
        bank = MAP_ARCHIVES['mbld']
        key = map_key('mr10b05')
        before = raw_entries(current, bank)
        self.assertTrue(restore_stale_hokkaido_exit(current, original))
        after = raw_entries(current, bank)
        self.assertEqual(plain(after[key]), plain(raw_entries(original, bank)[key]))
        self.assertEqual({k:v for k,v in after.items() if k != key},
                         {k:v for k,v in before.items() if k != key})
        self.assertFalse(restore_stale_hokkaido_exit(current, original))


if __name__ == '__main__':
    unittest.main()

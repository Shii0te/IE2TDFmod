import struct
import unittest
from pathlib import Path

from patch_save_flags import TABLES, crc_ok
from player_start_state import ROSTER_START, configure_save

ROOT = Path(__file__).resolve().parents[1]


class PlayerStartStateTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / 'saves/ie2tdf.sav').read_bytes()
        self.index = 2064
        self.pid = 2931

    def bit(self, data, table):
        return bool(data[TABLES[table] + (self.index >> 3)] & (1 << (self.index & 7)))

    def test_encounter_starts_hidden(self):
        result = configure_save(self.source, self.index, self.pid, 'encounter')
        self.assertTrue(crc_ok(result))
        self.assertFalse(any(self.bit(result, table) for table in TABLES))

    def test_hillman_starts_visible(self):
        result = configure_save(self.source, self.index, self.pid, 'hillman')
        self.assertTrue(self.bit(result, 'A'))
        self.assertFalse(self.bit(result, 'B'))

    def test_owned_joins_roster(self):
        result = configure_save(self.source, self.index, self.pid, 'owned')
        self.assertTrue(crc_ok(result))
        self.assertTrue(all(self.bit(result, table) for table in TABLES))
        entries = [struct.unpack_from('<I', result, ROSTER_START + i * 4)[0] for i in range(112)]
        self.assertEqual(sum(entry >> 16 == self.pid for entry in entries), 1)
        self.assertEqual(configure_save(result, self.index, self.pid, 'owned'), result)


if __name__ == '__main__':
    unittest.main()

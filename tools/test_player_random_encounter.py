import struct
import unittest
from pathlib import Path

import ndspy.rom

from player_random_encounter import (PROFILE_FILES, PROFILE_SIZE, _new_profile,
                                     apply, area_for_map, current_profile)
from fix_test_minimap import EVE
from separate_custom_map import plain, raw_entries

ROOT = Path(__file__).resolve().parents[1]


class PlayerRandomEncounterTests(unittest.TestCase):
    def test_profile_keeps_total_weight_and_custom_chance(self):
        data = (ROOT / 'rom/extracted/data/data_iz/script/rpgencountf.dat').read_bytes()
        result = _new_profile(data, 18, [(306, 10)])
        self.assertEqual(len(result), len(data) + PROFILE_SIZE)
        row = result[-PROFILE_SIZE:]
        pairs = [struct.unpack_from('<HH', row, 4 + 4 * i) for i in range(8)]
        self.assertIn((306, 10), pairs)
        self.assertEqual(sum(weight for _, weight in pairs), 100)

    def test_rom_links_new_team_and_profile_to_one_map(self):
        rom = ndspy.rom.NintendoDSRom.fromFile(str(ROOT / 'rom/original/jeu.nds'))
        area = area_for_map(rom, 'mr10b05')
        before = current_profile(plain(raw_entries(rom, EVE)[25040000 + area]))
        self.assertEqual(before, 18)
        old_sizes = [len(rom.getFileByName(path)) for path in PROFILE_FILES]
        messages = apply(rom, [{'map':'mr10b05','player_id':2931,
                                'challenge_team':161,'chance':10}])
        self.assertEqual(len(messages), 1)
        after = current_profile(plain(raw_entries(rom, EVE)[25040000 + area]))
        self.assertEqual(after, old_sizes[0] // PROFILE_SIZE + 1)   # numerotation a partir de 1
        for path, old_size in zip(PROFILE_FILES, old_sizes):
            self.assertEqual(len(rom.getFileByName(path)), old_size + PROFILE_SIZE)
            # Le script vise la ligne `profil - 1` : elle garde les equipes natives de l'ancien profil
            # et ajoute exactement la nouvelle.
            data = bytes(rom.getFileByName(path))
            row = data[(after - 1) * PROFILE_SIZE:after * PROFILE_SIZE]
            teams = {struct.unpack_from('<HH', row, 4 + 4 * i)[0] for i in range(8)} - {0}
            native = bytes(ndspy.rom.NintendoDSRom.fromFile(str(ROOT / 'rom/original/jeu.nds')).getFileByName(path))
            old_row = native[(before - 1) * PROFILE_SIZE:before * PROFILE_SIZE]
            old_teams = {struct.unpack_from('<HH', old_row, 4 + 4 * i)[0] for i in range(8)} - {0}
            self.assertTrue(old_teams <= teams)
            self.assertEqual(len(teams - old_teams), 1)
        header = rom.getFileByName('data_iz/logic/fr/team.pkh')
        body = rom.getFileByName('data_iz/logic/fr/team.pkb')
        count = struct.unpack_from('<H', header, 0x16)[0]
        self.assertEqual(struct.unpack_from('<H', body, (count - 1) * 320 + 0x40)[0], 2931)


if __name__ == '__main__':
    unittest.main()

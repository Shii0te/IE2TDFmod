import contextlib
import io
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ndspy.lz10
import ndspy.rom

import add_character as add
from move_luca_recruitment import patch_scene, patch_scene_direction, rewrite_evet, source_hint_body
from recruitment_challenges import DEFAULT_EXTRA_TEXTS, LABELS, SCENE_BY_VICTORIES, rules_for_item, scene_for

ROOT = Path(__file__).resolve().parents[1]


def archive_block(folder, archive, key):
    base = folder / ('data_iz/script/fr/' + archive)
    header = (base.with_suffix('.pkh')).read_bytes()
    body = (base.with_suffix('.pkb')).read_bytes()
    count = struct.unpack_from('<H', header, 22)[0]
    offset, size = next(struct.unpack_from('<II', header, 52+12*i)
                        for i in range(count)
                        if struct.unpack_from('<I', header, 48+12*i)[0] == key)
    return ndspy.lz10.decompress(body[offset:offset+size])


class RecruitmentChallengeTests(unittest.TestCase):
    def test_legacy_shared_objective_and_individual_defaults(self):
        self.assertEqual(rules_for_item({'challenge_count':3,'challenge_rule':23}),[23,23,23])
        self.assertEqual(rules_for_item({'challenge_count':3,'challenge_rules':[23,None,29]}),
                         [23,None,29])
        with self.assertRaises(ValueError):
            rules_for_item({'challenge_count':3,'challenge_rules':[23,29]})

    def test_native_two_and_three_victory_scenes_keep_progression(self):
        rom = ndspy.rom.NintendoDSRom.fromFile(str(ROOT/'rom/original/jeu.nds'))
        for wins, donor in SCENE_BY_VICTORIES.items():
            with self.subTest(wins=wins), tempfile.TemporaryDirectory(dir=ROOT/'rom/build', prefix='_tmp_multi_test_') as tmp:
                folder = Path(tmp)
                for rel in add.FILES:
                    path = folder/rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(rom.getFileByName(rel))
                texts = {number: add.NEW_TEXTS[number] for number in range(4, 9)}
                texts.update(DEFAULT_EXTRA_TEXTS[wins])
                self.assertEqual(set(texts), set(LABELS[wins]))
                with patch.multiple(add, EXTRACTED=folder,
                                    SAVE_SRC=ROOT/'saves/ie2tdf.sav', SAVE_OUT=folder/'test.sav',
                                    SCENE_TEMPLATE_ID=scene_for(wins, 43), SEARCH_TEMPLATE_ID=364,
                                    CHALLENGE_TEAM_TEMPLATE_OVERRIDE=118, USE_NATIVE_CHALLENGE_TEAM=True,
                                    CHALLENGE_AVERAGE_LEVEL=27, CHALLENGE_RULE_ID=23,
                                    CHALLENGE_RULE_IDS=[23,24,29][:wins],
                                    NEW_FULL_NAME='Test Multi', NEW_SHORT_NAME='TestMulti',
                                    NEW_SEARCH_NAME='TestMulti', NEW_INDEX=2064, NEW_ID=2931,
                                    USEARCH_SLOT=1086, NEW_TEXTS=texts), contextlib.redirect_stdout(io.StringIO()):
                    add.apply()
                key = add.SEARCH_KEY_BASE+2931
                script = archive_block(folder, 'eve', key)
                matches = [struct.unpack_from('<III', script, i+8)
                           for i in range(len(script)-20) if script[i:i+8] == add.MATCH_PATTERN]
                self.assertEqual(len(matches), wins+1)
                self.assertEqual({team for team, _, _ in matches}, {118})
                self.assertEqual({mode for _, mode, _ in matches}, {0})
                self.assertEqual([rule for _, _, rule in matches],
                                 [23,23,24,29][:wins+1])
                team_body=(folder/'data_iz/logic/fr/team.pkb').read_bytes()
                team_header=(folder/'data_iz/logic/fr/team.pkh').read_bytes()
                count=struct.unpack_from('<H',team_header,22)[0]
                keys=[struct.unpack_from('<I',team_header,48+i*4)[0] for i in range(count)]
                off=keys.index(118)*add.TEAM_RECORD
                self.assertEqual(team_body[off+0x36:off+0x3a], bytes([27])*4)
                original = archive_block(folder, 'evet', key)
                self.assertIn(b'mr10b01', original)
                self.assertEqual(len(patch_scene(script, (4.98,.14,18.96))), len(script))
                self.assertEqual(len(patch_scene_direction(script,90)),len(script))
                hint=source_hint_body(archive_block(folder, 'evet', add.SEARCH_KEY_BASE+43))
                relocated = rewrite_evet(original, b'mr02b07', 'devant la gare.', hint)
                self.assertIn(b'mr02b07', relocated)
                self.assertNotIn(b'mr10b01', relocated)
                self.assertIn(hint, relocated)


if __name__ == '__main__':
    unittest.main(verbosity=2)

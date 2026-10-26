import contextlib,io,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import add_character as a
import ndspy.rom

class ChallengeTeamTests(unittest.TestCase):
    def test_each_player_gets_clean_team_and_own_script(self):
        rom=ndspy.rom.NintendoDSRom.fromFile(str(a.ROM_ORIG))
        h=bytes(rom.getFileByName('data_iz/logic/fr/team.pkh'));b=bytes(rom.getFileByName('data_iz/logic/fr/team.pkb'))
        count=struct.unpack_from('<H',h,0x16)[0];keys=[struct.unpack_from('<I',h,0x30+4*i)[0] for i in range(count)]
        base=keys.index(161)*a.TEAM_RECORD
        polluted=bytearray(b);struct.pack_into('<2H',polluted,base+64+8*15,2933,0)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/"rom/build",prefix="_tmp_team_") as folder:
            root=Path(folder);parent=root/'data_iz/logic/fr';parent.mkdir(parents=True)
            (parent/'team.pkh').write_bytes(h);(parent/'team.pkb').write_bytes(polluted)
            with patch.object(a,'EXTRACTED',root),contextlib.redirect_stdout(io.StringIO()):
                first=a.create_challenge_team(161,3000)
                second=a.create_challenge_team(161,3001)
            body=(parent/'team.pkb').read_bytes();header=(parent/'team.pkh').read_bytes()
            self.assertEqual(body[:len(b)],polluted)
            self.assertEqual(struct.unpack_from('<H',header,0x16)[0],count+2)
            self.assertEqual((first,second),(max(keys)+1,max(keys)+2))
            for index,pid in [(count,3000),(count+1,3001)]:
                roster=[struct.unpack_from('<H',body,index*320+o)[0] for o in range(64,313,8)]
                self.assertEqual(roster.count(pid),1)
                self.assertNotIn(2933,roster)
                self.assertNotIn(3001 if pid==3000 else 3000,roster)
            script=b'prefix'+a.MATCH_PATTERN+struct.pack('<I',161)+b'suffix'
            patched=a.redirect_challenge_team(script,161,first)
            self.assertEqual(patched,b'prefix'+a.MATCH_PATTERN+struct.pack('<I',first)+b'suffix')
            with self.assertRaises(ValueError):a.redirect_challenge_team(b'no match',161,first)

    def test_special_recruitment_replaces_generated_team_mode(self):
        rom=ndspy.rom.NintendoDSRom.fromFile(str(a.ROM_ORIG))
        from separate_custom_map import raw_entries,plain
        entries=raw_entries(rom,'data_iz/script/fr/eve')
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'rom/build',prefix='_tmp_team_') as folder:
            root=Path(folder);base=root/'data_iz/script/fr';base.mkdir(parents=True)
            for ext in ('.pkh','.pkb'):(base/('eve'+ext)).write_bytes(rom.getFileByName('data_iz/script/fr/eve'+ext))
            with patch.object(a,'EXTRACTED',root):
                special=a.challenge_command(a.SEARCH_KEY_BASE+43)
                native=a.challenge_command(a.SEARCH_KEY_BASE+364)
            self.assertEqual(special,(496,3,26))
            self.assertEqual(native,(118,0,0))
            script=plain(entries[a.SEARCH_KEY_BASE+43])
            modified=a.redirect_challenge_command(script,special,native)
            self.assertEqual(modified.count(a.MATCH_PATTERN+struct.pack('<III',*native)),2)
            self.assertNotIn(a.MATCH_PATTERN+struct.pack('<III',*special),modified)
            configured=a.set_challenge_rule(modified,25)
            self.assertEqual(configured.count(a.MATCH_PATTERN+struct.pack('<III',118,0,25)),2)
            with self.assertRaises(ValueError):a.set_challenge_rule(modified,31)

if __name__=='__main__':unittest.main(verbosity=2)


"""Custom head compiler: native banks, independent ID, 2D references and untouched body."""
import hashlib,struct,tempfile,unittest
from pathlib import Path
from character_assets import CharacterAssets
from character_model_import import apply_to_character
import bmd0
from unittest.mock import patch
import add_character

ROOT=Path(__file__).resolve().parents[1]
BLEND=ROOT/'JoueursPersos/Personnage_3D/Personnage_B.blend'

@unittest.skipUnless(BLEND.exists(),'Fichier Harper nécessaire')
class ImportTests(unittest.TestCase):
    def test_native_challenge_preserves_team_and_does_not_duplicate_player(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build') as temp:
            root=Path(temp);base=root/'data_iz/logic/fr';base.mkdir(parents=True)
            for suffix in ('pkh','pkb'):(base/f'team.{suffix}').write_bytes(catalog.rom.getFileByName('data_iz/logic/fr/team.'+suffix))
            with patch.object(add_character,'EXTRACTED',root),patch.object(add_character,'USE_NATIVE_CHALLENGE_TEAM',True):
                self.assertEqual(add_character.create_challenge_team(161,60000),161)
                once=(base/'team.pkb').read_bytes()
                self.assertEqual(add_character.create_challenge_team(161,60000),161)
                self.assertEqual(once,(base/'team.pkb').read_bytes())

    def test_custom_head_is_isolated_and_body_stays_native(self):
        source=ROOT/'rom/original/jeu.nds';digest=hashlib.sha256(source.read_bytes()).digest()
        catalog=CharacterAssets(source);rom=catalog.rom
        unit=bytes(rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
        icon_header=bytes(rom.getFileByName('data_iz/pic3d/ih.pkh'))
        icon_count=struct.unpack_from('<H',icon_header,22)[0]
        old_icons={struct.unpack_from('<I',icon_header,48+i*8)[0]:catalog.icon_raw(struct.unpack_from('<I',icon_header,48+i*8)[0]) for i in range(icon_count)}
        before=[bytes(rom.getFileByName('data_iz/model/char/'+b+ext)) for b in ('pbb','psb','ptb','pcm') for ext in ('.pkh','.pkb')]
        original=catalog.block('data_iz/model/char/pbf',100)
        report=apply_to_character(catalog,BLEND,1)
        self.assertNotEqual(report['new_face'],report['old_face'])
        self.assertEqual(catalog.block('data_iz/model/char/pbf',100),original)
        key=report['new_face']*100
        for bank in ('pbf','psf','pbh','psh'):
            models=bmd0.read_bmd0(catalog.block('data_iz/model/char/'+bank,key))
            self.assertTrue(models[0].pieces)
            self.assertEqual(len(models[0].materials),2 if bank.endswith('f') else 1)
        self.assertEqual(catalog.icon_raw(report['new_face']),catalog.icon_raw(report['old_face']))
        new_icon_header=bytes(rom.getFileByName('data_iz/pic3d/ih.pkh'))
        self.assertEqual(new_icon_header[18:20],icon_header[18:20])
        self.assertEqual(struct.unpack_from('<H',new_icon_header,16)[0],len(new_icon_header))
        for face,raw in old_icons.items():self.assertEqual(catalog.icon_raw(face),raw,face)
        self.assertEqual(catalog.block('data_iz/face2d/fac',key),catalog.block('data_iz/face2d/fac',report['old_face']*100))
        after=bytes(rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
        changed=[i for i,(a,b) in enumerate(zip(unit,after)) if a!=b]
        self.assertTrue(changed)
        self.assertTrue(set(changed)<={report['index']*96+0x44,report['index']*96+0x45})
        self.assertEqual(before,[bytes(rom.getFileByName('data_iz/model/char/'+b+ext)) for b in ('pbb','psb','ptb','pcm') for ext in ('.pkh','.pkb')])
        self.assertEqual(hashlib.sha256(source.read_bytes()).digest(),digest)

if __name__=='__main__':unittest.main(verbosity=2)

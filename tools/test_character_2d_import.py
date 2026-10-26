import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from character_assets import CharacterAssets
from character_2d_import import apply
from character_face_id import choose_private_face_id, align_player_face_id
from mod_studio import decode_face_64

ROOT = Path(__file__).resolve().parents[1]


class Character2DImportTests(unittest.TestCase):
    def test_new_player_prefers_its_own_id_for_face_and_icon(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        unit=bytearray(catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
        struct.pack_into('<HH',unit,2064*96+0x42,2931,447)
        struct.pack_into('<H',unit,2064*96+0x4a,447)
        catalog.rom.setFileByName('data_iz/logic/fr/unitbase.dat',unit)
        self.assertEqual(choose_private_face_id(catalog,2931),2931)
        self.assertNotEqual(choose_private_face_id(catalog,364),364)

    def test_new_player_clones_complete_face_under_player_id(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        unit=bytearray(catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
        struct.pack_into('<HH',unit,2064*96+0x42,2931,447)
        struct.pack_into('<H',unit,2064*96+0x4a,447)
        catalog.rom.setFileByName('data_iz/logic/fr/unitbase.dat',unit)
        original_icon=catalog.icon_raw(447)
        original_models={bank:catalog.block('data_iz/model/char/'+bank,44700)
                         for bank in ('pbf','psf','pbh','psh')}
        report=align_player_face_id(catalog,2931)
        self.assertTrue(report['changed'])
        self.assertEqual(catalog.icon_raw(2931),original_icon)
        self.assertEqual(catalog.icon_raw(447),original_icon)
        for bank,original in original_models.items():
            self.assertEqual(catalog.block('data_iz/model/char/'+bank,293100),original)
        self.assertEqual(catalog.block('data_iz/face2d/fac',293100),
                         catalog.block('data_iz/face2d/fac',44700))
        revised_unit=catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat')
        self.assertEqual(struct.unpack_from('<H',revised_unit,2064*96+0x4a)[0],2931)
        palette_header=catalog.rom.getFileByName('data_iz/spr/char/pph.pkh')
        palette_body=catalog.rom.getFileByName('data_iz/spr/char/pph.pkb')
        palette_count=struct.unpack_from('<H',palette_header,22)[0]
        palettes={struct.unpack_from('<I',palette_header,48+i*4)[0]:
                  palette_body[i*32:(i+1)*32] for i in range(palette_count)}
        self.assertEqual(palettes[2931],palettes[447])
        self.assertFalse(align_player_face_id(catalog,2931)['changed'])

    def _images(self, directory):
        portrait = Image.new('RGBA', (64,64), (0,0,0,0))
        for y in range(16,48):
            for x in range(16,48):portrait.putpixel((x,y),(240,80,40,255))
        icon = portrait.resize((32,32), Image.Resampling.NEAREST)
        portrait_path=directory/'portrait.png';icon_path=directory/'icon.png'
        portrait.save(portrait_path);icon.save(icon_path)
        return portrait_path,icon_path

    def test_private_face_import_preserves_other_icons(self):
        source=ROOT/'rom/build/test_college_harper_defi.nds'
        if not source.is_file():self.skipTest('ROM de test Harper absente')
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_2d_test_') as folder:
            portrait,icon=self._images(Path(folder))
            catalog=CharacterAssets(source)
            original=catalog.icon_raw(100)
            report=apply(catalog,2931,portrait,icon)
            self.assertEqual(report['face'],2931)
            picture=decode_face_64(catalog.block('data_iz/face2d/fac',293100))
            self.assertEqual(picture.getpixel((0,0))[3],0)
            self.assertEqual(picture.getpixel((32,32))[3],255)
            self.assertEqual(catalog.icon_raw(100),original)
            self.assertEqual(len(catalog.icon_raw(2931)),592)

    def test_2d_only_keeps_3d_head_available(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_2d_test_') as folder:
            _,icon=self._images(Path(folder))
            catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
            report=apply(catalog,364,icon=icon)
            face=report['face']
            unit=catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat')
            index=next(i for i in range(len(unit)//96) if struct.unpack_from('<H',unit,i*96+0x42)[0]==364)
            self.assertEqual(struct.unpack_from('<H',unit,index*96+0x44)[0],face)
            for bank in ('pbf','psf','pbh','psh'):
                self.assertIn(face*100,catalog.entries('data_iz/model/char/'+bank))
            self.assertIn(face*100,catalog.entries('data_iz/face2d/fac'))


if __name__=='__main__':unittest.main()

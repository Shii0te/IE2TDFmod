"""Régressions du catalogue et des exports de référence, sans écriture dans la ROM."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from character_assets import CharacterAssets

ROOT=Path(__file__).resolve().parents[1]

class AssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=ROOT/'rom/original/jeu.nds'
        cls.digest=hashlib.sha256(cls.source.read_bytes()).digest()
        cls.catalog=CharacterAssets(cls.source)

    def test_reference_images_and_shared_palettes(self):
        catalog=self.catalog
        mark=next(ch for ch in catalog.db.characters if ch.pid==1)
        self.assertEqual(catalog.portrait(mark).size,(64,64))
        self.assertEqual(catalog.icon(mark).size,(32,32))
        self.assertEqual(catalog.icon(mark).getpixel((0,0))[3],0)
        group=next(rows for rows in catalog.shapes.values() if len({ch.pal_id for ch in rows})>=10)
        first=group[0];second=next(ch for ch in group if ch.pal_id!=first.pal_id)
        before=catalog.sprite(first)
        recolored=catalog.sprite(first,second.pal_id)
        self.assertIsNotNone(before)
        self.assertIsNotNone(recolored)
        self.assertNotEqual(before.tobytes(),recolored.tobytes())
        self.assertEqual(before.getchannel('A').tobytes(),recolored.getchannel('A').tobytes())
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(),self.digest)

    def test_verified_dependencies_and_honest_labels(self):
        catalog=self.catalog
        body=catalog.asset_info('pbb',0)
        self.assertIn(101,body['textures'])
        self.assertIn(('ptb',101),catalog.related_assets('pbb',0))
        self.assertIn(('pbb',0),catalog.related_assets('ptb',101))
        self.assertIn('Maillot / haut',catalog.asset_info('ptb',101)['details'])
        self.assertIn('Haut jaune, bleu',catalog.asset_info('ptb',101)['label'])
        self.assertIn('Mark',catalog.asset_info('pbh',100)['label'])
        self.assertIn('fonction inconnue',catalog.asset_info('pcm',1000000)['details'])
        self.assertIn('pas encore identifiés',body['details'])

    def test_complete_assembly_and_validation(self):
        selection={'visage':('pbf',100),'coiffure':('pbh',100),'gabarit':('pbb',0)}
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build') as temp:
            folder=Path(temp)/'personnage'
            self.catalog.export_assembly(selection,folder)
            manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(set(manifest['selection']),set(selection))
            self.assertTrue((folder/'textures_reference/ptb_101.nsbtx').is_file())
            for slot,(bank,key) in selection.items():self.assertTrue((folder/slot/f'{bank}_{key}.nsbmd').is_file())
            self.assertTrue((folder/'visage/psf_100.nsbmd').is_file())
            self.assertTrue((folder/'coiffure/psh_100.nsbmd').is_file())
            self.assertTrue((folder/'gabarit/psb_0.nsbmd').is_file())
            with self.assertRaises(ValueError):self.catalog.export_assembly({'visage':('pbf',100)},Path(temp)/'incomplete')
            selection['visage']=('psf',100)
            self.catalog.export_assembly(selection,Path(temp)/'mixed')
            self.assertTrue((Path(temp)/'mixed/visage/pbf_100.nsbmd').exists())
            one=self.catalog.export_piece('psf',100,Path(temp)/'single')
            self.assertEqual(one['versions'],['B','S'])
            self.assertTrue((Path(temp)/'single/pbf_100.nsbmd').is_file())
            self.assertTrue((Path(temp)/'single/psf_100.nsbmd').is_file())

    def test_native_bundle_and_embedded_textures(self):
        catalog=self.catalog;mark=next(ch for ch in catalog.db.characters if ch.pid==1)
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_assets_test_') as directory:
            folder=Path(directory)/'character'
            catalog.export_character(mark,folder)
            manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['character_id'],1)
            self.assertTrue(manifest['unresolved'])
            self.assertEqual(len(list((folder/'portraits').glob('*.png'))),7)
            self.assertTrue(list((folder/'modeles_3d').glob('*texture*.png')))
            self.assertTrue(list((folder/'sprites').glob('tete_*_toutes_images.png')))
            self.assertTrue((folder/'sprites/palette_tete.png').is_file())
            self.assertFalse(list((folder/'sprites').glob('*.bin')))
            with self.assertRaises(FileExistsError):catalog.export_character(mark,folder)
            for bank,key in [('pbb',0),('ptb',101),('pcm',1000000)]:catalog.export_block(bank,key,Path(directory)/bank)
            self.assertTrue(list((Path(directory)/'pcm').glob('*.nsbca')))
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(),self.digest)

if __name__=='__main__':unittest.main(verbosity=2)

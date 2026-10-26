"""Contrôles de la passerelle native -> GLB -> Blender (outils locaux requis)."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from character_assets import CharacterAssets
from character_blender import APICULA,blender_path,convert_base,export_blender_assembly

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(APICULA.is_file() and blender_path(),'Apicula et Blender requis')
class BlenderBaseTests(unittest.TestCase):
    def test_complete_character_opens_as_blend_with_packed_images(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_blend_assembly_test_') as directory:
            target=Path(directory)/'personnage'
            files=export_blender_assembly(catalog,{'visage':('pbf',100),'coiffure':('pbh',100),'gabarit':('pbb',0)},target)
            self.assertEqual(files,['Personnage_B.blend','Personnage_S.blend'])
            for name in files:
                path=target/name
                import subprocess
                import os
                options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
                opened=subprocess.run([str(blender_path()),'--factory-startup','--background',str(path),'--python-expr',"import bpy; assert len([o for o in bpy.context.scene.objects if o.type=='MESH']) >= 3; images=[i for i in bpy.data.images if i.type=='IMAGE']; assert images and all(i.packed_file for i in images); assert all(len(i.pixels)>0 for i in images); print('IE2_REOPEN_OK')"],capture_output=True,text=True,encoding='utf-8',errors='replace',**options)
                self.assertEqual(opened.returncode,0,opened.stdout+opened.stderr)
                self.assertIn('IE2_REOPEN_OK',opened.stdout)
                report=json.loads(path.with_suffix('.inspection.json').read_text(encoding='utf-8'))
                self.assertTrue(report['images'])
                self.assertEqual(set(report['parts']),{'visage','coiffure','gabarit'})
                face=report['parts']['visage'];hair=report['parts']['coiffure'];body=report['parts']['gabarit']
                self.assertGreater(face['bounds_min'][2],body['bounds_min'][2]+10)
                self.assertLess(face['bounds_max'][2],hair['bounds_max'][2]+1)

    def test_head_and_skinned_body_with_native_animation(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        before=hashlib.sha256(catalog.path.read_bytes()).digest()
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_blender_asset_test_') as directory:
            for bank,key in [('pbh',100),('pbb',0)]:
                target=Path(directory)/bank
                convert_base(catalog,bank,key,target,animation_keys=(1000000,))
                data=json.loads((target/'manifest.json').read_text(encoding='utf-8'))
                report=data['blender_inspection']
                self.assertTrue(report['armatures'])
                self.assertTrue(report['actions'])
                self.assertTrue(report['images'])
                self.assertTrue(report['meshes'])
                for mesh in report['meshes']:
                    self.assertGreater(mesh['uv_layers'],0)
                    self.assertGreater(mesh['vertex_groups'],0)
                    self.assertGreater(mesh['armature_modifiers'],0)
                self.assertNotEqual(report['frame_1_geometry_sha256'],report['frame_10_geometry_sha256'])
                self.assertFalse(data['reimport_supported'])
                self.assertTrue(list((target/'blender').glob('*.blend')))
                if bank=='pbb':self.assertEqual(data['texture_dependencies'][0]['key'],101)
        self.assertEqual(hashlib.sha256(catalog.path.read_bytes()).digest(),before)

if __name__=='__main__':unittest.main(verbosity=2)

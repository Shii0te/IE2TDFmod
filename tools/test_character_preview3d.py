"""Rendu visible, rotations, poses et sélection asynchrone de l’atelier."""
import tempfile,time,unittest
from pathlib import Path
import tkinter as tk
import numpy as np
from unittest.mock import patch
from character_assets import CharacterAssets
from character_blender import APICULA,convert_base
from character_preview3d import PreviewScene,AssemblyScene,CustomHeadAssemblyScene
from asset_preview_widget import AssetPreview3D

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(APICULA.is_file(),'Apicula requis')
class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')

    def test_textures_rotation_and_pose_stay_visible(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_render_test_') as directory:
            for bank,key in [('pbh',100),('pbb',0)]:
                folder=Path(directory)/bank
                convert_base(self.catalog,bank,key,folder,animation_keys=(1000000,),prepare_blend=False)
                scene=PreviewScene(next((folder/'blender').glob('*.glb')))
                pictures=[scene.render(300,260,yaw=yaw,time=pose) for yaw,pose in [(0,0),(2,0),(2,0.35)]]
                self.assertFalse(scene.warnings)
                self.assertNotEqual(pictures[0].tobytes(),pictures[1].tobytes())
                self.assertNotEqual(pictures[1].tobytes(),pictures[2].tobytes())
                for picture in pictures:
                    rgb=np.array(picture)[:,:,:3]
                    self.assertGreater(np.count_nonzero(np.any(rgb!=[32,41,57],axis=2)),500)
                    self.assertGreater(len(np.unique(rgb.reshape(-1,3),axis=0)),8)

    def test_latest_selection_and_cache_cannot_show_old_asset(self):
        root=tk.Tk();root.withdraw();viewer=AssetPreview3D(root);viewer.pack()
        def finish():
            deadline=time.monotonic()+12
            while viewer.future is not None and time.monotonic()<deadline:root.update();time.sleep(0.01)
            self.assertIsNone(viewer.future,viewer.caption.get())
            self.assertIsNotNone(viewer.scene,viewer.caption.get())
        try:
            viewer.load(self.catalog,'pbb',0);finish();body=viewer.scene
            viewer.load(self.catalog,'pbh',100)
            viewer.load(self.catalog,'pbb',0) # Cache hit while an older conversion is running.
            self.assertIs(viewer.scene,body)
            self.assertIsNone(viewer.future)
            deadline=time.monotonic()+1
            while time.monotonic()<deadline:root.update();time.sleep(0.01)
            self.assertIs(viewer.scene,body)
            viewer.load(self.catalog,'pbh',100);finish()
            self.assertEqual(len(viewer.scene.primitives),1)
        finally:viewer.destroy();root.destroy()

    def test_playback_speed_scrub_and_single_play(self):
        from types import SimpleNamespace
        root=tk.Tk();root.withdraw();viewer=AssetPreview3D(root)
        try:
            viewer.scene=SimpleNamespace(duration=2)
            viewer.schedule_render=lambda:None
            viewer.speed.set('0.25');viewer.playing=True;viewer.last_tick=10;viewer.time=0
            with patch('asset_preview_widget.time.monotonic',return_value=12):viewer.tick()
            self.assertAlmostEqual(viewer.time,0.5)
            viewer.scrub('1.0');self.assertFalse(viewer.playing)
            viewer.step(1/30);self.assertAlmostEqual(viewer.time,1+1/30)
            viewer.loop.set(False);viewer.playing=True;viewer.last_tick=10
            with patch('asset_preview_widget.time.monotonic',return_value=30):viewer.tick()
            self.assertFalse(viewer.playing);self.assertLess(viewer.time,2)
            viewer.loop.set(True);viewer.playing=True;viewer.last_tick=10
            with patch('asset_preview_widget.time.monotonic',return_value=30):viewer.tick()
            self.assertGreaterEqual(viewer.time,0);self.assertLess(viewer.time,2)
        finally:viewer.destroy();root.destroy()

    def test_assembly_reattaches_head_and_preserves_materials(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_assembly_test_') as directory:
            scenes={}
            for slot,bank,key in [('visage','pbf',100),('coiffure','pbh',100),('gabarit','pbb',100)]:
                folder=Path(directory)/slot
                convert_base(self.catalog,bank,key,folder,prepare_blend=False)
                scenes[slot]=PreviewScene(next((folder/'blender').glob('*.glb')))
            result=AssemblyScene(scenes)
            self.assertFalse(result.warnings)
            self.assertEqual(len(result.materials),sum(len(scene.materials) for scene in scenes.values()))
            self.assertEqual(len(result.parts),sum(len(scene.primitives) for scene in scenes.values()))
            face_positions=scenes['visage'].geometry()[0][0]
            expected=(np.column_stack((face_positions,np.ones(len(face_positions))))@scenes['gabarit'].rest_joint('head').T)[:,:3]
            np.testing.assert_allclose(result.parts[-1][0],expected)
            for _,primitive in result.parts:
                if primitive['material'] is not None:self.assertLess(primitive['material'],len(result.materials))
            front=result.render(300,360);side=result.render(300,360,yaw=1.4)
            self.assertNotEqual(front.tobytes(),side.tobytes())

    def test_assembly_preview_is_cached_and_cancelled_by_new_selection(self):
        root=tk.Tk();root.withdraw();viewer=AssetPreview3D(root)
        selection={'visage':('pbf',100),'coiffure':('pbh',100),'gabarit':('pbb',0)}
        try:
            viewer.load_assembly(self.catalog,selection)
            deadline=time.monotonic()+15
            while viewer.future is not None and time.monotonic()<deadline:root.update();time.sleep(0.01)
            self.assertIsInstance(viewer.scene,AssemblyScene,viewer.caption.get())
            combined=viewer.scene
            viewer.load(self.catalog,'pbh',200)
            viewer.load_assembly(self.catalog,selection)
            self.assertIs(viewer.scene,combined);self.assertIsNone(viewer.future)
            self.assertEqual(str(viewer.play['state']),'disabled')
        finally:viewer.destroy();root.destroy()

    @unittest.skipUnless((ROOT/'JoueursPersos/Personnage_3D/Personnage_B.blend').is_file(),
                         'Tête Blender de Harper requise')
    def test_blender_head_is_assembled_with_selected_native_body(self):
        root=tk.Tk();root.withdraw();viewer=AssetPreview3D(root)
        blend=ROOT/'JoueursPersos/Personnage_3D/Personnage_B.blend'
        try:
            viewer.load_custom_assembly(self.catalog,'pbb',920100,blend)
            deadline=time.monotonic()+20
            while viewer.future is not None and time.monotonic()<deadline:
                root.update();time.sleep(0.02)
            self.assertIsInstance(viewer.scene,CustomHeadAssemblyScene,viewer.caption.get())
            self.assertGreater(len(viewer.scene.primitives),10)
            self.assertNotEqual(viewer.scene.render(240,240).tobytes(),
                                viewer.scene.render(240,240,yaw=1).tobytes())
        finally:viewer.destroy();root.destroy()

if __name__=='__main__':unittest.main(verbosity=2)

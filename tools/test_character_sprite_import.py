import tempfile
import unittest
import tkinter as tk
from pathlib import Path

from PIL import Image

from character_assets import CharacterAssets
from character_sprite_import import _get_palette, _source, apply, apply_palette_choice, export_atlas, icon_from_head_block, sync_icon_from_head, native_sequences

ROOT=Path(__file__).resolve().parents[1]


class SpriteImportTests(unittest.TestCase):
    def test_native_sequence_table_has_real_directions_frames_and_durations(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        _,_,_,_,data,_=_source(catalog,1)
        sequences=native_sequences(data)
        self.assertEqual(len(sequences),80)
        self.assertEqual(sequences[0]['steps'],[(17,16),(17,2),(54,16),(54,2)])
        self.assertFalse(sequences[0]['mirror'])
        self.assertTrue(sequences[1]['mirror'])
        self.assertEqual([frame for frame,_ in sequences[8]['steps']],
                         [37,36,37,18,38,39,38,18])

    def test_frame_viewer_can_inspect_and_play_last_group(self):
        from sprite_frames_viewer import SpriteFramesDialog
        atlas=Image.new('RGBA',(8*16,9*16),(0,0,0,0))
        atlas.paste((255,0,0,255),(7*16,8*16,8*16,9*16))
        sequences=[{'steps':[(i%72,2),((i+1)%72,3)],'mirror':False} for i in range(80)]
        root=tk.Tk();root.withdraw()
        viewer=SpriteFramesDialog(root,atlas,72,16,sequences)
        try:
            viewer.action_box.current(9)
            viewer.direction_box.current(7)
            viewer.select_sequence()
            self.assertEqual(viewer.sequence_index,79)
            viewer.toggle()
            self.assertTrue(viewer.playing)
            viewer.after_cancel(viewer.job)
            viewer.job=None
            viewer._advance()
            self.assertEqual(viewer.step_index,1)
            viewer.change_step(-1)
            self.assertEqual(viewer.step_index,0)
        finally:viewer.destroy();root.destroy()

    def test_native_icon_uses_same_indices_and_palette_as_head(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        icon=catalog.icon_raw(1)
        _,_,_,_,head,palette=_source(catalog,1)
        import struct
        from character_2d_import import encode_indexed_icon
        from character_sprite_import import _frames
        _,width,height,start=_frames(head)[0]
        self.assertEqual((width,height),(16,16))
        raw=head[start:start+128]
        indices=[0]*1024
        for y in range(16):
            for x in range(16):
                n=y*16+x
                indices[(y+8)*32+x+8]=(raw[n//2]>>(4*(n%2)))&15
        rebuilt=encode_indexed_icon(indices,palette,icon)
        offset=struct.unpack_from('<I',icon,4)[0]
        pal_offset=struct.unpack_from('<I',icon,12)[0]
        self.assertEqual(rebuilt[pal_offset:pal_offset+32],icon[pal_offset:pal_offset+32])
        self.assertLessEqual(sum(a!=b for a,b in zip(rebuilt[offset:offset+512],icon[offset:offset+512])),2)

    def test_list_icon_follows_final_head_without_changing_shared_icon(self):
        catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
        player=next(ch for ch in catalog.db.characters if ch.pid==364)
        original_face_icon=catalog.icon_raw(player.face_key//100)
        colors=['#241b11']+['#ff00ff']*5+['#413120','#f6d5b4','#f6f6f6',
                '#472e14','#5c391b','#4b3016','#9c5231','#d57b41','#ffb473']
        apply_palette_choice(catalog,player.pid,338,447,colors)
        report=sync_icon_from_head(catalog,player.pid)
        self.assertGreaterEqual(report['face'],3000)
        self.assertEqual(catalog.icon_raw(player.face_key//100),original_face_icon)
        _,_,_,_,data,palette=_source(catalog,player.pid)
        expected=icon_from_head_block(data,palette)
        icon_raw=catalog.icon_raw(report['face'])
        from mod_studio import bgr555_to_rgba_lut
        import struct
        kind,offset,_,pal_offset,_=struct.unpack_from('<5I',icon_raw)
        self.assertEqual(kind,3)
        self.assertEqual(icon_raw[pal_offset:pal_offset+32],palette)
        colors_rgba=bgr555_to_rgba_lut(icon_raw[pal_offset:pal_offset+32])
        pixels=[tuple(int(v) for v in colors_rgba[(icon_raw[offset+n//2]>>(4*(n%2)))&15])
                for n in range(32*32)]
        for actual,reference in zip(pixels,expected.get_flattened_data()):
            self.assertEqual(actual[3],reference[3])
            if reference[3]:self.assertEqual(actual,reference)

    def test_native_shape_and_private_palette_preserve_animation(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_palette_test_') as folder:
            catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
            mark=next(ch for ch in catalog.db.characters if ch.pid==1)
            sam=next(ch for ch in catalog.db.characters if ch.pid==8)
            original=_get_palette(catalog.rom,sam.pal_id)
            native_head=bytes(catalog.rom.getFileByName('data_iz/spr/char/pch.pkb'))
            colors=['#ff0000']+['#808080']*14
            report=apply_palette_choice(catalog,mark.pid,sam.spr_id,sam.pal_id,colors)
            self.assertEqual(report['sprite_shape'],sam.spr_id)
            self.assertNotEqual(report['palette'],sam.pal_id)
            self.assertEqual(_get_palette(catalog.rom,sam.pal_id),original)
            self.assertEqual(bytes(catalog.rom.getFileByName('data_iz/spr/char/pch.pkb')),native_head)
            result=export_atlas(catalog,mark.pid,Path(folder)/'recolored.png')
            self.assertEqual(result['frames'],72)
            output=Path(folder)/'test.nds'
            catalog.rom.saveToFile(str(output))
            reopened=CharacterAssets(output)
            self.assertEqual(export_atlas(reopened,mark.pid,Path(folder)/'reloaded.png')['frames'],72)

    def test_all_frames_roundtrip_and_private_sprite(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_sprite_test_') as folder:
            original=Path(folder)/'original.png'
            modified=Path(folder)/'modified.png'
            result=Path(folder)/'result.png'
            catalog=CharacterAssets(ROOT/'rom/original/jeu.nds')
            info=export_atlas(catalog,364,original)
            self.assertEqual(info['frames'],72)
            image=Image.open(original).convert('RGBA')
            # Change one real pixel; all other frames must be preserved.
            image.putpixel((1,1),(255,0,0,255))
            image.save(modified)
            report=apply(catalog,364,modified)
            self.assertNotEqual(report['old_sprite'],report['new_sprite'])
            export_atlas(catalog,364,result)
            actual=Image.open(result).convert('RGBA')
            expected=Image.open(original).convert('RGBA')
            self.assertEqual(actual.getpixel((1,1))[3],255)
            self.assertNotEqual(actual.getpixel((1,1)),expected.getpixel((1,1)))
            self.assertEqual(actual.getpixel((17,1)),expected.getpixel((17,1)))
            self.assertEqual(actual.size,expected.size)


if __name__=='__main__':unittest.main()

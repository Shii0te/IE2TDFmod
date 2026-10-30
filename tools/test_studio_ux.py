"""Régressions des placements intégrés, métadonnées et modèles de recrutement."""
import struct
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ndspy.rom
from PIL import Image
import mod_studio as studio
import player_profile
from studio_map_preview import calculate_calibration
from separate_custom_map import raw_entries,plain
from fix_test_minimap import EVE,records
from add_map_travel_exit import fields_offset
from move_luca_recruitment import patch_scene


class UXTests(unittest.TestCase):
    def test_roster_capacity_setting_is_saved_with_project(self):
        app=self.app
        self.assertEqual([app.notebook.tab(tab,'text') for tab in app.notebook.tabs()][0],
                         'Paramètres du projet')
        self.assertTrue(app.roster_112_checkbox.winfo_exists())
        old=app.var_roster_112.get()
        try:
            app.var_roster_112.set(True)
            with tempfile.TemporaryDirectory(dir=studio.ROOT/'rom/build',prefix='_tmp_roster_setting_') as folder:
                path=Path(folder)/'project.json'
                with patch.object(studio.filedialog,'asksaveasfilename',return_value=str(path)):
                    app._on_queue_save_json()
                self.assertTrue(json.loads(path.read_text(encoding='utf-8'))['settings']['roster_112'])
        finally:
            app.var_roster_112.set(old)

    @classmethod
    def setUpClass(cls):
        with patch.object(studio.ModStudioApp,'_init_db_thread',lambda self:None):
            cls.app=studio.ModStudioApp()
        cls.app.withdraw()
        cls.app.db.load()
        cls.app._on_db_ready()
        cls.app.var_base_rom.set('rom/build/test_carte_college_style.nds' if (studio.ROOT/'rom/build/test_carte_college_style.nds').is_file() else 'rom/build/mod_complet.nds')
        cls.rom=ndspy.rom.NintendoDSRom.fromFile(str(studio.ROM_ORIG))

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def test_recruitment_victory_count_changes_dialogues_and_project_data(self):
        app=self.app
        try:
            for wins,expected in ((2,range(4,12)),(3,range(4,13)),(1,range(4,12))):
                app.var_recruit_wins.set(str(wins))
                item=app._collect_player_form()
                self.assertEqual(item['challenge_count'],wins)
                self.assertEqual({int(number) for number in item['texts']},set(expected))
                self.assertEqual(len(app.cb_location['values'])>=1,True)
        finally:
            app.var_recruit_wins.set('1')

    def test_player_start_mode_and_random_location_are_saved(self):
        app=self.app
        previous=(app.var_player_start_mode.get(),app.var_encounter_map.get(),app.var_encounter_chance.get())
        try:
            self.assertIn('mr02b07',app.db.encounter_maps)
            app.var_player_start_mode.set('encounter')
            label=next(label for label in app.cb_encounter_map['values'] if label.endswith(' — mr02b07'))
            app.var_encounter_map.set(label)
            app.var_encounter_chance.set('20 %')
            item=app._collect_player_form()
            self.assertEqual((item['start_mode'],item['encounter_map'],item['encounter_chance']),
                             ('encounter','mr02b07',20))
        finally:
            app.var_player_start_mode.set(previous[0])
            app.var_encounter_map.set(previous[1])
            app.var_encounter_chance.set(previous[2])

    def test_calibration_cropped_and_offset_blender_map(self):
        ox,oy,sx,sz=calculate_calibration(-36.5997,43.0636,-24.9759,34.7716,0,0,256,192)
        self.assertAlmostEqual(ox-36.5997*sx,0)
        self.assertAlmostEqual(ox+43.0636*sx,256)
        self.assertAlmostEqual(oy-34.7716*sz,0)
        self.assertAlmostEqual(oy+24.9759*sz,192)
        with self.assertRaises(ValueError):calculate_calibration(1,1,-2,2)

    def test_profile_changes_only_requested_bytes(self):
        ub=bytes(self.rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
        schools=bytes(self.rom.getFileByName('data_iz/logic/fr/uschool.dat'))
        self.assertEqual((ub[96+0x52],ub[96+0x53]),(1,14))
        changed,school=player_profile.apply_profile(ub,schools,1,2,12,0)
        self.assertEqual({i for i,(a,b) in enumerate(zip(ub,changed)) if a!=b},{96+0x52,96+0x53})
        self.assertEqual((changed[96+0x52],changed[96+0x53]),(2,12))
        self.assertTrue(all(a==b for i,(a,b) in enumerate(zip(schools,school)) if i!=1))
        self.assertEqual(player_profile.apply_profile(ub,schools,1),(ub,schools))
        with self.assertRaises(ValueError):player_profile.validate_values(4,None,None)

    def test_body_shape_choice_updates_2d_preview_and_3d_record(self):
        app=self.app
        mark=next(ch for ch in app.db.characters if ch.pid==1)
        previous_char=app.selected_app_char
        previous_shape=app.var_body_shape.get()
        try:
            app._set_appearance_char(mark)
            self.assertEqual(len(app.cb_body_shape['values']),len(player_profile.BODY_SHAPES))
            app.var_body_shape.set('Jack Wallside — corpulent')
            app._refresh_player_body_preview()
            self.assertIsNotNone(app.lbl_app_body.image)
            self.assertEqual(app._collect_player_form()['body_shape'],(1,0))
            ub=bytes(self.rom.getFileByName('data_iz/logic/fr/unitbase.dat'))
            schools=bytes(self.rom.getFileByName('data_iz/logic/fr/uschool.dat'))
            changed,_=player_profile.apply_profile(ub,schools,mark.index,body_shape=(1,0))
            self.assertEqual(changed[mark.index*96+0x54],1)
            self.assertEqual(changed[mark.index*96+0x4e],0)
            wear=bytes(self.rom.getFileByName('data_iz/logic/wearset.dat'))
            row=mark.outfit_row
            self.assertIn(player_profile.body_model_key(changed[mark.index*96:(mark.index+1)*96],wear[row*12:(row+1)*12]),
                          app.db.body_model_keys['pbb'])
        finally:
            app.var_body_shape.set(previous_shape)
            app._set_appearance_char(previous_char)

    def test_animated_head_palette_editor_keeps_selection(self):
        app=self.app
        sam=next(ch for ch in app.db.characters if ch.pid==8)
        received=[]
        with patch.object(studio.HeadPaletteEditor,'grab_set',lambda self:None):
            editor=studio.HeadPaletteEditor(app,app.db,sam,lambda *args:received.append(args))
        editor.withdraw()
        try:
            self.assertEqual(editor.shape,sam.spr_id)
            self.assertIsNotNone(editor.lbl_atlas.image)
            frame=editor._frames[0]
            w,h,offset=frame[1:]
            visible=next(n for n in range(w*h) if (editor._frame_data[offset+n//2]>>(4*(n%2)))&15)
            event=type('Event',(),{'x':(visible%w)*editor._preview_scale,'y':(visible//w)*editor._preview_scale})()
            with patch.object(studio.colorchooser,'askcolor',return_value=((255,0,0),'#ff0000')):
                editor._click_pixel(event)
            self.assertIn('#ff0000',editor.custom_colors)
            editor.custom_colors=['#ff0000']+editor._native_colors()[1:]
            editor._refresh()
            editor._save()
            self.assertEqual(received[0][0],sam.spr_id)
            self.assertEqual(received[0][2][0],'#ff0000')
            app._set_head_palette_choice(*received[0])
            queued=app._collect_player_form()
            self.assertEqual(queued['sprite_head_shape'],sam.spr_id)
            self.assertEqual(queued['sprite_palette_colors'][0],'#ff0000')
        finally:
            app._clear_head_palette_choice()
            if editor.winfo_exists():editor.destroy()

    def test_large_portrait_preview_requires_acceptance(self):
        app=self.app
        with tempfile.TemporaryDirectory(dir=studio.ROOT/'rom/build',prefix='_tmp_portrait_test_') as folder:
            source=Path(folder)/'grand.png'
            Image.new('RGBA',(300,400),(120,70,40,255)).save(source)
            accepted=[]
            with patch.object(studio.ImagePreparationDialog,'grab_set',lambda self:None):
                dialog=studio.ImagePreparationDialog(app,source,64,lambda image,name:accepted.append((image,name)))
            dialog.withdraw()
            try:
                self.assertEqual(dialog.prepared.size,(64,64))
                self.assertEqual(accepted,[])
                dialog.var_method.set('pixels')
                dialog._refresh()
                dialog._accept()
                self.assertEqual(accepted[0][0].size,(64,64))
                app._accept_prepared_image('portrait',*accepted[0])
                queued=app._collect_player_form()
                self.assertTrue(queued['custom_portrait_png'])
                self.assertEqual(queued['custom_portrait'],'')
                original_queue=app.pending_queue
                original_output=app.var_target_rom.get()
                try:
                    app.pending_queue=[queued]
                    app.var_target_rom.set('rom/build/_tmp_portrait_validation.nds')
                    self.assertEqual(app._validate_project(),[])
                finally:
                    app.pending_queue=original_queue
                    app.var_target_rom.set(original_output)
            finally:
                app.custom_portrait_png=None
                app.custom_portrait_source=''
                app._refresh_prepared_note()
                app._refresh_custom_2d_previews()
                if dialog.winfo_exists():dialog.destroy()

    def test_all_models_have_sorted_locations_and_position(self):
        app=self.app
        self.assertEqual(len(app.db.locations),65)
        self.assertEqual(app.db.locations,sorted(app.db.locations,key=lambda value:value[1].casefold()))
        self.assertTrue(all(value['map'] and value['position'] is not None for value in app.db.location_details.values()))
        app.var_recruit_region.set('Nara')
        self.assertTrue(app.cb_location['values'])
        self.assertTrue(all('Nara' in label for label in app.cb_location['values']))
        app.var_recruit_region.set('Tous les lieux')
        gare=app.db.location_details[43]
        self.assertEqual((gare['map'],gare['script_team'],gare['challenge_team_template'],gare['search_model_id']),('mr02b07',496,118,364))

    def test_relocation_accepts_all_original_scene_layouts(self):
        scripts=raw_entries(self.rom,EVE)
        for pid,label in self.app.db.locations:
            with self.subTest(pid=pid):
                old=plain(scripts[0x15ef3c0+pid])
                updated=patch_scene(old,(1,2,3),77.125)
                changed=[]
                for rid,off,size,op in records(updated):
                    if updated[off:off+size]!=old[off:off+size]:
                        start=fields_offset(updated[off:off+size])
                        self.assertEqual(struct.unpack_from('<I',updated,off+start)[0],65551)
                        self.assertIn(op,(0x305a,0x305c))
                        changed.append(op)
                self.assertEqual(sorted(changed),[0x305a,0x305c])

    def test_embedded_preview_and_metadata_project_roundtrip(self):
        app=self.app
        app.var_recruit_region.set('Tous les lieux')
        app.var_location.set(next(label for pid,label in app.db.locations if pid==898))
        app.var_recruit_custom_map.set(False)
        app.recruit_preview.refresh()
        self.assertIsNotNone(app.recruit_preview.canvas._src)
        before=(app.var_recruit_x.get(),app.var_recruit_z.get())
        app.recruit_preview.place(type('Event',(),dict(x=100,y=100))())
        self.assertEqual(before,(app.var_recruit_x.get(),app.var_recruit_z.get()))
        app.var_full_name.set('Jérôme')
        app.var_short_name.set('Jérôme')
        app.txt_desc.delete('1.0','end')
        app.txt_desc.insert('1.0','Très rapide et déterminé.')
        app.var_gender.set('Fille')
        app.var_grade.set('5e (13 ans)')
        school_label,school_id=next((label,value) for label,value in app.db.school_choices if value is not None)
        app.var_school.set(school_label)
        self.assertEqual(sum(label=='Aucune école' for label,value in app.db.school_choices),1)
        school_names={value:label for label,value in app.db.school_choices}
        self.assertEqual(school_names[1],'Raimon (1)')
        self.assertEqual(school_names[2],'Royal Academy (2)')
        self.assertEqual(school_names[35],'Services secrets (35)')
        self.assertNotIn('y (9)',school_names.values())

        app.var_gen_role.set('FW - Attaquant')
        app.var_gen_level.set('Très bon')
        app.gen_assets['Vitesse'].set(True)
        app.gen_assets['Frappe'].set(True)
        app._generate_player_stats()
        generated={name:[v.get() for v in values] for name,values in app.stat_vars.items()}
        app.pending_queue=[]
        app._set_editing_mode(None)
        app._on_queue_add_player()
        self.assertEqual((app.pending_queue[0]['gender'],app.pending_queue[0]['age'],app.pending_queue[0]['school']),(2,13,school_id))
        app.tree_queue.selection_set('item:0')
        app._on_queue_edit()
        self.assertEqual(app.var_gender.get(),'Fille')
        self.assertEqual(app.var_grade.get(),'5e (13 ans)')
        self.assertEqual(app.var_gen_role.get(),'FW - Attaquant')
        self.assertEqual(app.var_gen_level.get(),'Très bon')
        self.assertTrue(app.gen_assets['Vitesse'].get())
        self.assertEqual({name:[v.get() for v in values] for name,values in app.stat_vars.items()},generated)
        self.assertEqual(app.var_position.get(),'FW - Attaquant (0x80)')


    def test_unified_doors_and_worldmap_clicks(self):
        app=self.app
        app.extra_doors=[]
        app._refresh_extra_tree()
        app.var_direct_link.set(False)
        app.var_xd_dest.set('mr02b05')
        app.var_xd_back.set(-1)
        app._xd_clear_selection()
        app._on_extra_door_add()
        self.assertEqual(len(app.extra_doors),1)
        self.assertTrue(app.unified_door_tree.exists('extra:0'))
        app._select_unified_door()
        self.assertEqual(app.var_prev_mode.get(),'extra')
        app._place_worldmap_arrival(2,3)
        self.assertEqual((app.worldmap_vars['arrival'][0].get(),app.worldmap_vars['arrival'][2].get()),(2,3))
        app.worldmap_vars['target_map'].set('mr99i05')
        app.worldmap_exit_tree.selection_set(())
        app.worldmap_exit_preview.refresh()
        self.assertIsNotNone(app.worldmap_exit_preview.canvas._src)
        app._remove_unified_door()
        self.assertEqual(app.extra_doors,[])

    def test_unified_player_preview_shows_portrait_icon_sprite_and_animation(self):
        app=self.app
        app._set_appearance_char(next(ch for ch in app.db.characters if ch.pid==979))
        app._refresh_player_preview()
        card=app.player_preview
        for name in ('portrait','icon','sprite','anim'):
            self.assertIn(name,card._photos,name)
        self.assertGreater(len(card._frames),1)
        self.assertTrue(card._sequences)
        self.assertIsNotNone(card.current_sequence())
        card.clear_sprite()
        self.assertNotIn('anim',card._photos)
        app._refresh_player_preview()
        self.assertIn('anim',card._photos)


    def test_equipment_items_validate_replace_and_apply(self):
        import equipment_tab
        import ndspy.rom
        import shoe_assets
        app=self.app
        before=len(app.pending_queue)
        colors=[0x18C2]+[0x001F]*15
        item={'kind':'equipment','action':'shoe_edit','prefix':0,'model':1,'colors':colors,'title':'Chaussure 1','target_desc':'x'}
        try:
            app._add_equipment_item(dict(item))
            app._add_equipment_item(dict(item,colors=[0x18C2]+[0x03E0]*15))
            self.assertEqual(len(app.pending_queue),before+1)
            self.assertEqual(app.pending_queue[-1]['colors'][1],0x03E0)
            self.assertFalse([e for e in app._validate_project() if 'Équipement' in e])
            app.pending_queue[-1]['colors']=[1,2]
            self.assertTrue([e for e in app._validate_project() if 'Équipement' in e])
            app.pending_queue[-1]['colors']=colors
            app._refresh_queue_ui()
            rom=ndspy.rom.NintendoDSRom.fromFile(str(studio.ROM_ORIG))
            lines=equipment_tab.apply_items(rom,[app.pending_queue[-1]])
            self.assertEqual(shoe_assets.get_palette(rom,0,1),colors)
            self.assertTrue(lines)
        finally:
            del app.pending_queue[before:]
            app._refresh_queue_ui()

    def test_equipment_editor_lists_and_previews_shoes_and_gloves(self):
        editor=self.app.equipment_editor
        editor._ensure_loaded()
        self.assertGreater(editor.listbox.size(),50)
        editor.listbox.selection_set(0);editor._select()
        self.assertEqual(len(editor.colors),16)
        self.assertIsNotNone(editor._photo)
        editor.kind.set('gloves');editor._fill_list()
        self.assertEqual(editor.listbox.size(),35)
        editor.listbox.selection_set(2);editor._select()
        self.assertEqual(editor.current,2)
        editor.kind.set('shoes');editor._fill_list()


if __name__=='__main__':
    unittest.main(verbosity=2)

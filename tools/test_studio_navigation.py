"""Contrôles de navigation et de conservation des formulaires du Studio."""
import json
import unittest
from unittest.mock import patch

import mod_studio as studio


class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(studio.ModStudioApp,'_init_db_thread',lambda self:None):
            cls.app=studio.ModStudioApp()
        cls.app.withdraw()
        cls.app.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def test_submenus_and_fixed_actions(self):
        app=self.app
        self.assertEqual(len(app.player_tabs.tabs()),4)
        self.assertEqual(len(app.npc_tabs.tabs()),3)
        for key,page in app.map_pages.items():
            app.map_tabs.select(page)
            app._on_map_page_changed()
            app.update_idletasks()
            action=app.btn_queue_worldmap if key=='worldmap' else app.btn_queue_map
            self.assertEqual(action.winfo_manager(),'pack')
            self.assertIs(action.master,app.map_footer)

    def test_values_survive_navigation_and_simple_advanced(self):
        app=self.app
        app.var_full_name.set('Mon joueur')
        app.var_map_title.set('Mon college')
        app.worldmap_vars['label'].set('Mon\nCollege')
        app.var_npc_name.set('Mon PNJ')
        for mode in ['advanced','simple']:
            app.var_ui_mode.set(mode)
            app._apply_ui_mode()
            for tabs,pages in [(app.map_tabs,app.map_pages),(app.player_tabs,app.player_pages),(app.npc_tabs,app.npc_pages)]:
                for page in pages.values(): tabs.select(page)
        self.assertEqual(app.var_full_name.get(),'Mon joueur')
        self.assertEqual(app.var_map_title.get(),'Mon college')
        self.assertEqual(app.worldmap_vars['label'].get(),'Mon\nCollege')
        self.assertEqual(app.var_npc_name.get(),'Mon PNJ')

    def test_conditional_controls(self):
        app=self.app
        app.var_recruit_custom_map.set(False)
        self.assertEqual(app._player_custom_placement.winfo_manager(),'')
        app.var_recruit_custom_map.set(True)
        self.assertEqual(app._player_custom_placement.winfo_manager(),'grid')
        app.var_npc_use_dlg.set(False)
        self.assertTrue(all(w.winfo_manager()=='' for w in app._npc_dialog_widgets))
        app.var_npc_use_dlg.set(True)
        self.assertTrue(all(w.winfo_manager()=='grid' for w in app._npc_dialog_widgets))
        app.var_use_blend.set(True)
        self.assertTrue(all(w.winfo_manager()=='' for w in app._source_rows[3]))
        app.var_use_blend.set(False)
        self.assertTrue(all(w.winfo_manager()=='' for w in app._source_rows[1]))
        app.var_direct_link.set(False)
        self.assertEqual(str(app.cb_conn.cget('state')),'disabled')
        app.var_direct_link.set(True)
        self.assertEqual(str(app.cb_conn.cget('state')),'normal')

    def test_shared_exits_queue_edit_roundtrip(self):
        app=self.app
        app.pending_queue=[]
        app._set_editing_mode(None)
        app.worldmap_vars['label'].set('College')
        extra=dict(target_map='mr02b05',exit_position=[1,0,8],exit_size=[3,3,3])
        app.worldmap_extra_exits=[extra]
        app._refresh_worldmap_exit_list()
        app._on_queue_add_worldmap()
        item=json.loads(json.dumps(app.pending_queue[0]))
        self.assertEqual(item['exits'],[extra])
        app.worldmap_extra_exits=[]
        app.tree_queue.selection_set('item:0')
        app._on_queue_edit()
        self.assertEqual(app.worldmap_extra_exits,[extra])
        self.assertEqual(app.map_tabs.select(),str(app.map_pages['worldmap']))
        self.assertEqual([app.worldmap_detail_tabs.tab(tab,'text') for tab in app.worldmap_detail_tabs.tabs()],['Lieu','Entrée & sorties'])
        # Opening an old project imports both formerly privileged and extra exits.
        legacy=dict(item)
        legacy.pop('exits')
        legacy['extra_exits']=[extra]
        app.pending_queue[0]=legacy
        app._on_queue_edit()
        self.assertEqual(len(app.worldmap_extra_exits),2)
        app.worldmap_exit_tree.selection_set('0')
        app._remove_worldmap_exit()
        self.assertEqual(app.worldmap_extra_exits,[extra])
        app._on_queue_add_worldmap()
        self.assertEqual(app.pending_queue[0]['exits'],[extra])



if __name__=='__main__':
    unittest.main(verbosity=2)

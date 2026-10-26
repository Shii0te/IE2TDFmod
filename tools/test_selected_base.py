"""Compilation réelle d’un joueur depuis une ROM choisie, sans toucher la base projet."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ndspy.rom
import mod_studio as m
import add_character as a

class SelectedBaseTests(unittest.TestCase):
    def test_real_player_build_preserves_selected_source(self):
        project=json.loads((m.ROOT/'rom/projets/CollegeDavidEvans+PNJ+TomDark.json').read_text(encoding='utf-8'))
        player=next(x for x in project['items'] if x['kind']=='player')
        player['use_custom_map']=False
        originals={rel:hashlib.sha256((m.EXTRACTED/rel).read_bytes()).digest() for rel in a.FILES}
        with tempfile.TemporaryDirectory(dir=m.ROOT/'rom/build',prefix='_tmp_selected_test_') as directory:
            folder=Path(directory);source=folder/'source.nds';output=folder/'output.nds';save=folder/'output.sav'
            rom=ndspy.rom.NintendoDSRom.fromFile(str(m.ROM_ORIG))
            sentinel='data_iz/logic/mapidx.dat'
            marker=bytes(rom.getFileByName(sentinel))
            # Preserve a source-specific file plus the executable/overlay tables.
            rom.name=b'SOURCE TEST'
            rom.saveToFile(str(source));source_hash=hashlib.sha256(source.read_bytes()).digest()
            with patch.object(m.ModStudioApp,'_init_db_thread',lambda self:None):app=m.ModStudioApp()
            app.withdraw();app.pending_queue=[player]
            app.var_base_rom.set(str(source));app.var_target_rom.set(str(output));app.var_player_save_out.set(str(save))
            try:
                self.assertEqual(app._validate_project(),[])
                with patch.object(m.threading,'Thread',side_effect=lambda target,**kwargs:SimpleNamespace(start=target)):
                    app._on_compile_queue()
                self.assertTrue(output.is_file(),'Compilation failed')
                built=ndspy.rom.NintendoDSRom.fromFile(str(output))
                self.assertEqual(built.name,rom.name)
                self.assertEqual(built.arm9,rom.arm9)
                self.assertEqual(built.arm9OverlayTable,rom.arm9OverlayTable)
                self.assertEqual(bytes(built.getFileByName(sentinel)),marker)
                changed={built.filenames.filenameOf(i) for i,(old,new) in enumerate(zip(rom.files,built.files)) if old!=new}
                self.assertTrue(changed)
                self.assertFalse(changed-set(a.FILES),changed)
                self.assertEqual(hashlib.sha256(source.read_bytes()).digest(),source_hash)
                self.assertEqual({rel:hashlib.sha256((m.EXTRACTED/rel).read_bytes()).digest() for rel in a.FILES},originals)
                self.assertTrue(save.is_file())
                self.assertEqual(app._compile_env,{})
            finally:
                for job in app.tk.splitlist(app.tk.call('after','info')):app.tk.call('after','cancel',job)
                app.destroy()


    def test_default_builds_always_start_clean(self):
        player=next(x for x in json.loads((m.ROOT/'rom/projets/CollegeDavidEvans+PNJ+TomDark.json').read_text(encoding='utf-8'))['items'] if x['kind']=='player')
        player['use_custom_map']=False
        original_hash=hashlib.sha256(m.ROM_ORIG.read_bytes()).digest()
        project_hash=hashlib.sha256((m.EXTRACTED/a.FILES[0]).read_bytes()).digest()
        with tempfile.TemporaryDirectory(dir=m.ROOT/'rom/build',prefix='_tmp_clean_base_') as directory:
            with patch.object(m.ModStudioApp,'_init_db_thread',lambda self:None):app=m.ModStudioApp()
            app.withdraw();app.pending_queue=[player];app.var_base_rom.set('')
            previous=None
            try:
                for number in range(2):
                    output=Path(directory)/f'test{number}.nds'
                    app.var_target_rom.set(str(output));app.var_player_save_out.set(str(Path(directory)/f'test{number}.sav'))
                    with patch.object(m.threading,'Thread',side_effect=lambda target,**kw:SimpleNamespace(start=target)):
                        app._on_compile_queue()
                    self.assertTrue(output.is_file())
                    rom=ndspy.rom.NintendoDSRom.fromFile(str(output))
                    values=[bytes(rom.getFileByName(rel)) for rel in a.FILES]
                    if previous is not None:self.assertEqual(values,previous)
                    previous=values
                self.assertEqual(hashlib.sha256(m.ROM_ORIG.read_bytes()).digest(),original_hash)
                self.assertEqual(hashlib.sha256((m.EXTRACTED/a.FILES[0]).read_bytes()).digest(),project_hash)
            finally:
                for job in app.tk.splitlist(app.tk.call('after','info')):app.tk.call('after','cancel',job)
                app.destroy()

    def test_full_project_on_modified_base(self):
        items=json.loads((m.ROOT/'rom/projets/CollegeDavidEvans+PNJ+TomDark.json').read_text(encoding='utf-8'))['items']
        for item in items:
            if item['kind']=='map':item['use_blend']=False
        source=m.ROOT/'rom/build/mod_complet.nds'
        source_hash=hashlib.sha256(source.read_bytes()).digest()
        def project_hashes():
            return {str(p.relative_to(m.EXTRACTED)):hashlib.sha256(p.read_bytes()).digest() for p in m.EXTRACTED.rglob('*') if p.is_file()}
        original_files=project_hashes()
        with tempfile.TemporaryDirectory(dir=m.ROOT/'rom/build',prefix='_tmp_full_base_') as directory:
            output=Path(directory)/'full.nds';save=Path(directory)/'full.sav'
            with patch.object(m.ModStudioApp,'_init_db_thread',lambda self:None):app=m.ModStudioApp()
            app.withdraw();app.pending_queue=items
            app.var_base_rom.set(str(source));app.var_target_rom.set(str(output));app.var_player_save_out.set(str(save))
            logs=[];app.log=lambda text:logs.append(text)
            try:
                self.assertEqual(app._validate_project(),[])
                with patch.object(m.threading,'Thread',side_effect=lambda target,**kw:SimpleNamespace(start=target)):
                    app._on_compile_queue()
                self.assertTrue(output.is_file(),str(logs[-12:]))
                built=ndspy.rom.NintendoDSRom.fromFile(str(output))
                original=ndspy.rom.NintendoDSRom.fromFile(str(source))
                self.assertEqual(built.arm9,original.arm9)
                self.assertEqual(hashlib.sha256(source.read_bytes()).digest(),source_hash)
                self.assertEqual(original_files,project_hashes())
                self.assertTrue(save.is_file())
                self.assertEqual(app._compile_env,{})
            finally:
                for job in app.tk.splitlist(app.tk.call('after','info')):app.tk.call('after','cancel',job)
                app.destroy()

if __name__=='__main__':unittest.main(verbosity=2)

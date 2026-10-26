"""Régressions : map sans porte et restauration après injection échouée."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import ndspy.rom
import mod_studio as studio
import add_character
import add_map_door as doors
import mapmod

class CompileRegressionTests(unittest.TestCase):
    def test_door_without_local_template(self):
        rom=ndspy.rom.NintendoDSRom.fromFile(str(studio.ROM_ORIG))
        entries=doors.raw_entries(rom,doors.MAP_ARCHIVES['mbld'])
        original=doors.plain(entries[mapmod.map_key('mr02b05')])
        self.assertEqual(doors.check(original),[])
        result=doors.add_door(original,'mr99i05',(1,2,3),(4,5,6),(7,8,9))
        self.assertEqual(doors.check(result)[0][1:],('mr99i05',[1,2,3],[7,8,9]))
        # Optional fields and field types match the neutral native door.
        import struct
        native=doors.plain(entries[mapmod.map_key('mr02i01')])
        off=next(o for o,_,_,op in doors.parse(native)[0] if op==doors.DOOR_OP)
        newoff=next(o for o,_,_,op in doors.parse(result)[0] if op==doors.DOOR_OP)
        self.assertEqual(result[newoff+6:newoff+24],native[off+6:off+24])
        fields=struct.unpack_from('<25i',result,newoff+24)
        self.assertEqual(fields[15],-1)
        self.assertEqual(fields[16:],(0,)*9)

    def test_failed_injection_restores_files_and_save(self):
        player=next(x for x in json.loads((studio.ROOT/'rom/projets/CollegeDavidEvans+PNJ+TomDark.json').read_text(encoding='utf-8'))['items'] if x['kind']=='player')
        with tempfile.TemporaryDirectory(dir=studio.ROOT/'rom/build',prefix='_tmp_rollback_') as directory:
            root=Path(directory);data=root/'data'
            before={rel:b'original '+rel.encode() for rel in add_character.FILES}
            for rel,value in before.items():
                path=data/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value)
            source=root/'source.sav';source.write_bytes(b'original save')
            output=root/'output.nds';output.write_bytes(b'valid rom')
            save=root/'output.sav';save.write_bytes(b'valid save')
            with patch.object(studio.ModStudioApp,'_init_db_thread',lambda self:None):app=studio.ModStudioApp()
            app.withdraw()
            try:
                app.pending_queue=[player]
                app.var_target_rom.set(str(output));app.var_player_save_out.set(str(save))
                def fail():
                    (add_character.EXTRACTED/add_character.FILES[0]).write_bytes(b'partial player')
                    add_character.SAVE_OUT.write_bytes(b'partial save')
                    raise ValueError('Simulated injection failure')
                with patch.object(studio,'ROOT',root),patch.object(studio,'EXTRACTED',data),patch.object(add_character,'SAVE_SRC',source),patch.object(add_character,'apply',fail),patch.object(studio,'find_next_free_character_slot',return_value=(2066,2933,1)),patch.object(app,'_validate_project',return_value=[]),patch.object(studio.threading,'Thread',side_effect=lambda target,**kw:SimpleNamespace(start=target)):
                    app._on_compile_queue()
                self.assertEqual({rel:(data/rel).read_bytes() for rel in before},before)
                self.assertEqual(source.read_bytes(),b'original save')
                self.assertEqual(save.read_bytes(),b'valid save')
                self.assertEqual(output.read_bytes(),b'valid rom')
                self.assertFalse((root/'rom/build/_tmp_studio_players.sav').exists())
            finally:app.destroy()

if __name__=='__main__':unittest.main(verbosity=2)

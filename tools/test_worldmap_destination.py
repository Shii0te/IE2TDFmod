"""Contrôles du raccordement Studio dans les neuf villes, sans émuler le jeu."""
import copy
import hashlib
import struct
import unittest
from pathlib import Path

import ndspy.rom
import worldmap_destination as w
from test_worldmap_college import HookCPU, WorldmapTests
from worldmap_label import sfp_resources


class DestinationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=w.prototype.ROOT/'rom/build/test_carte_college_style.nds'
        cls.rom=ndspy.rom.NintendoDSRom.fromFile(str(cls.source))
        cls.old=ndspy.rom.NintendoDSRom.fromFile(str(cls.source))
        cls.save_hash=hashlib.sha256((w.prototype.ROOT/'saves/test_luca.sav').read_bytes()).digest()
        # Plusieurs villes et plusieurs routes simultanément, depuis la ROM validée.
        for city in w.CITIES:
            config=copy.deepcopy(w.DEFAULT)
            config['city']=city
            w.apply(cls.rom,config)

    def test_every_city_preserves_existing_graphics(self):
        overlay=bytes(self.rom.loadArm9Overlays()[48].data)
        base=w.prototype.BASE
        for city in w.CITIES:
            path=f'data_iz/pic2d/menu/fr/MGMap_{city+1:02}.SPF_'
            before=sfp_resources(self.old.getFileByName(path))
            after=sfp_resources(self.rom.getFileByName(path))
            for name,blob in before.items():
                if 'DRAW_INFO' not in name and name!='MADNP37.PAC':
                    self.assertEqual(after[name],blob,(city,name))
            draw=after[f'GMAP_DRAW_INFO_{city+1:02}.DAT']
            slot=w.SLOTS[city]
            self.assertEqual(draw[(slot-1)*24:(slot-1)*24+8],bytes([20,17,8,3,0,0,64,24]))
            table=0x216a928+struct.unpack_from('<H',overlay,0x216a914-base+city*2)[0]*8
            descriptors={}
            while w.prototype.U32(overlay,table-base):
                name,index=struct.unpack_from('<2I',overlay,table-base)
                descriptors[index]=overlay[name-base:].split(b'\0')[0]
                table+=8
            self.assertEqual(descriptors[14 if city==1 else slot],b'madnp37.pac')

    def test_registers_all_cities_without_touching_existing_destinations(self):
        code=bytes(self.rom.loadArm9Overlays()[48].data)
        memory={0x020d3b60:17}
        for city in w.CITIES:
            address=0x020d3b60+0xa4+city*96
            memory.update({address+i:0 for i in range(96)})
            memory.update({address+i:v for i,v in enumerate(struct.pack('<BBHI',1,1,0,123456))})
        cpu=HookCPU(code,[0x020d3b60]+[0]*15,memory)
        cpu.run(0x216a714,0x216a718)
        self.assertEqual(cpu.r[0],0x020d3b60)
        self.assertEqual(cpu.r[3],17)
        for city in w.CITIES:
            address=0x020d3b60+0xa4+city*96
            self.assertEqual(cpu.read(address,1),1)
            self.assertEqual(cpu.read(address+4),123456)
            self.assertEqual(cpu.read(address+8,1),w.SLOTS[city])
            self.assertEqual(cpu.read(address+12),21110000)
        after=dict(cpu.memory)
        cpu.run(0x216a714,0x216a718)
        self.assertEqual(cpu.memory,after)

    def test_every_route_binds_name_and_spawn(self):
        script=w.plain(w.raw_entries(self.rom,w.EVE)[25010100])
        texts=w.plain(w.raw_entries(self.rom,w.EVET)[25010100])
        bindings={}
        keys=[]
        offset=4
        while offset<len(texts):
            rid,arg,size,index=struct.unpack_from('<4H',texts,offset)
            keys.append((rid,arg))
            bindings[(rid,arg)]=texts[offset+8:offset+size].split(b'\0')[0]
            offset+=size
        self.assertEqual(keys,sorted(keys))
        rows=list(w.records(script))
        cases={w.prototype.U32(script,o+16):i for i,(rid,o,n,op) in enumerate(rows) if op==0x600d}
        for city in w.CITIES:
            route_id=24 if city==1 else city*12+w.SLOTS[city]
            case=cases[route_id]
            self.assertEqual(bindings[(rows[case+1][0],1)],b'mr99i05')
            rid,off,size,op=rows[case+4]
            self.assertEqual(op,0x305a)
            start=w.fields_offset(script[off:off+size])
            self.assertEqual(struct.unpack_from('<3i',script,off+start+8),(-38912,19661,-106496))
        # Réutiliser le contrôle des liens structurels sur le routeur à neuf ajouts.
        check=WorldmapTests('test_script_blocks_are_reciprocal_and_well_nested')
        check.old=self.old
        check.new=self.rom
        check.test_script_blocks_are_reciprocal_and_well_nested()

    def test_repeat_build_and_edit_are_idempotent(self):
        before=list(self.rom.files)
        before_table=bytes(self.rom.arm9OverlayTable)
        for city in w.CITIES:
            config=copy.deepcopy(w.DEFAULT)
            config['city']=city
            w.apply(self.rom,config)
        self.assertEqual(before,self.rom.files)
        self.assertEqual(before_table,self.rom.arm9OverlayTable)
        config=copy.deepcopy(w.DEFAULT)
        config.update(city=4,label='Campus',point=[128,144],arrival=[1,2,3])
        w.apply(self.rom,config)
        resources=sfp_resources(self.rom.getFileByName('data_iz/pic2d/menu/fr/MGMap_05.SPF_'))
        self.assertEqual(resources['GMAP_DRAW_INFO_05.DAT'][48:50],bytes([16,18]))
        self.assertEqual(self.save_hash,hashlib.sha256((w.prototype.ROOT/'saves/test_luca.sav').read_bytes()).digest())
        self.assertEqual(self.old.arm9,self.rom.arm9)
        self.assertEqual(self.old.arm7,self.rom.arm7)

    def test_invalid_settings(self):
        for changes in [dict(city=0),dict(point=[193,0]),dict(point=[1,0]),dict(exit_size=[0,1,1]),dict(arrival=w.DEFAULT['exit_position']),dict(target_map='invalid')]:
            config=copy.deepcopy(w.DEFAULT)
            config.update(changes)
            with self.assertRaises(ValueError): w.validate(config)


if __name__=='__main__':
    unittest.main(verbosity=2)

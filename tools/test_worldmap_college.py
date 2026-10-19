"""Contrôles structurels et exécution des hooks ARM du prototype Tokyo."""
import struct
import unittest
from pathlib import Path

import ndspy.rom
import ndspy.lz10

from build_worldmap_college import ROOT, BASE, U32
from separate_custom_map import raw_entries, plain
from fix_test_minimap import records, EVE, EVET
from add_map_travel_exit import fields_offset


class HookCPU:
    """Sous-ensemble ARM interprété depuis les octets réels de la ROM.

    Interprète branches, accès mémoire et opérations arithmétiques des hooks ;
    échoue sur toute instruction non prise en charge, sans simuler le jeu.
    """
    def __init__(self, code, registers, memory):
        self.code=code
        self.r=list(registers)
        self.memory=dict(memory)
        self.z=False
        self.n=False

    def read(self, address, width=4):
        if BASE<=address and address+width<=BASE+len(self.code):
            return int.from_bytes(self.code[address-BASE:address-BASE+width],'little')
        return sum(self.memory.get(address+i,0) << (i*8) for i in range(width))

    def run(self, address, stop):
        pc=address
        for _ in range(1000):
            if pc==stop: return
            word=self.read(pc)
            condition=word>>28
            assert condition in (0,1,14), hex(word)
            if condition==0 and not self.z or condition==1 and self.z:
                pc+=4
                continue
            if word & 0x0e000000 == 0x0a000000:
                offset=((word & 0xffffff)^0x800000)-0x800000
                pc=pc+8+offset*4
                continue
            if word & 0x0fc000f0 == 0x00000090:
                rd=(word>>16)&15
                rn=(word>>12)&15
                rs=(word>>8)&15
                rm=word&15
                self.r[rd]=(self.r[rm]*self.r[rs]+(self.r[rn] if word&(1<<21) else 0))&0xffffffff
                pc+=4
                continue
            if word & 0x0c000000 == 0x04000000:
                assert not word & 0x02000000
                rn=(word>>16)&15
                rd=(word>>12)&15
                base=pc+8 if rn==15 else self.r[rn]
                offset=word&0xfff
                addr=base+(offset if word & (1<<23) else -offset)
                width=1 if word & (1<<22) else 4
                if word & (1<<20): self.r[rd]=self.read(addr,width)
                else:
                    for i in range(width): self.memory[addr+i]=(self.r[rd]>>(8*i))&255
                pc+=4
                continue
            assert word & 0x0c000000 == 0
            opcode=(word>>21)&15
            rn=(word>>16)&15
            rd=(word>>12)&15
            if word & (1<<25):
                rot=((word>>8)&15)*2
                byte=word&255
                value=((byte>>rot)|(byte<<(32-rot)))&0xffffffff if rot else byte
            else:
                assert word & 0xff0 == 0
                value=self.r[word&15]
            if opcode in (2,10): result=(self.r[rn]-value)&0xffffffff
            elif opcode==4: result=(self.r[rn]+value)&0xffffffff
            elif opcode==13: result=value
            else: raise AssertionError(hex(word))
            if opcode!=10: self.r[rd]=result
            if word & (1<<20):
                self.z=result==0
                self.n=bool(result&0x80000000)
            pc+=4
        raise AssertionError('boucle ARM non terminée')


def sfp_items(rom):
    data=bytes(ndspy.lz10.decompress(rom.files[499]))
    start=U32(data,16)
    end=U32(data,32)
    result={}
    for offset in range(32,end,16):
        name_offset,size,units,flags=struct.unpack_from('<4I',data,offset)
        name=data[name_offset:].split(b'\0')[0]
        absolute=start+units*32
        assert absolute+size<=len(data)
        result[name]=data[absolute:absolute+size]
    return result


class WorldmapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old=ndspy.rom.NintendoDSRom.fromFile(str(ROOT/'rom/build/test_sortie_carte_college.nds'))
        cls.new=ndspy.rom.NintendoDSRom.fromFile(str(ROOT/'rom/build/test_carte_college.nds'))
        cls.code=bytes(cls.new.loadArm9Overlays()[48].data)
        cls.save=(ROOT/'saves/test_luca.sav').read_bytes()

    def cpu(self, location, table=None):
        memory={0x020D3B60:location}
        if table is None: table=self.save[0x4dcc:0x4e2c]
        memory.update({0x020D3C64+i:v for i,v in enumerate(table)})
        regs=[0xdead0000+i for i in range(16)]
        regs[0]=0x020D3B60
        return HookCPU(self.code,regs,memory)

    def test_original_instruction_replayed_all_locations(self):
        for location in range(120):
            cpu=self.cpu(location)
            cpu.run(0x0216A714,0x0216A718)
            self.assertEqual(cpu.r[3],location)
            self.assertEqual(cpu.r[0],0x020D3B60)

    def test_save_destinations_preserved_and_registration_idempotent(self):
        cpu=self.cpu(17)
        before=dict(cpu.memory)
        cpu.run(0x0216A714,0x0216A718)
        for i in range(88):
            self.assertEqual(cpu.memory[0x020D3C64+i],before[0x020D3C64+i])
        self.assertEqual(cpu.read(0x020D3CBC,1),12)
        self.assertEqual(cpu.read(0x020D3CBD,1),12)
        self.assertEqual(cpu.read(0x020D3CC0),21110000)
        after=dict(cpu.memory)
        cpu.run(0x0216A714,0x0216A718)
        self.assertEqual(cpu.memory,after)

    def test_full_table_does_not_overwrite_existing_points(self):
        table=b''.join(struct.pack('<BBHI',i+1,i+1,0,123456+i) for i in range(12))
        # Une table sans point 12 et sans emplacement libre : refuser l'ajout.
        table=table[:-8]+struct.pack('<BBHI',13,13,0,654321)
        cpu=self.cpu(17,table)
        before=dict(cpu.memory)
        cpu.run(0x0216A714,0x0216A718)
        self.assertEqual(cpu.memory,before)

    def test_remainder_hook_all_locations(self):
        for location in range(120):
            cpu=self.cpu(location)
            cpu.r[2]=location
            cpu.r[0]=(location//12)*12
            cpu.run(0x0216A29C,0x0216A2A0)
            wanted=12 if location==12 else location%12
            self.assertEqual(cpu.r[6],wanted)
            self.assertEqual(cpu.z,wanted==0)

    def test_graphics_keep_all_existing_resources(self):
        old=sfp_items(self.old)
        new=sfp_items(self.new)
        self.assertEqual(set(new)-set(old),{b'MADNP37.PAC'})
        for name,blob in old.items():
            if name!=b'GMAP_DRAW_INFO_02.DAT': self.assertEqual(new[name],blob,name)
        geometry=new[b'GMAP_DRAW_INFO_02.DAT']
        self.assertEqual(len(geometry),12*24)
        for i in range(11):
            self.assertEqual(geometry[i*24:i*24+8],old[b'GMAP_DRAW_INFO_02.DAT'][i*24:i*24+8])
        for i in range(12):
            seen={i+1}
            queue=[i+1]
            while queue:
                node=queue.pop()
                for neighbor in geometry[(node-1)*24+8:node*24]:
                    self.assertLessEqual(neighbor,12)
                    if neighbor and neighbor not in seen:
                        seen.add(neighbor)
                        queue.append(neighbor)
            self.assertIn(12,seen)

    def test_graphics_hooks_preserve_background_and_cursor_slots(self):
        for slot in range(1,13):
            for hook in [0x02169A88,0x02169B98]:
                cpu=self.cpu(17)
                cpu.r[8]=slot
                cpu.r[9]=0x03000000
                cpu.r[10]=0x03000000
                cpu.r[11]=12
                cpu.r[0]=12
                cpu.run(hook,hook+4)
                result=cpu.r[9] if hook==0x02169A88 else cpu.r[0]
                self.assertEqual(result,0x03000000+12*(14 if slot==12 else slot))

    def test_route_preserves_every_original_record(self):
        old=plain(raw_entries(self.old,EVE)[25010100])
        new=plain(raw_entries(self.new,EVE)[25010100])
        added={rid:(off,size,op) for rid,off,size,op in records(new)}
        for rid,off,size,op in records(old):
            new_id=rid+10 if rid>=329 else rid
            pos,length,newop=added[new_id]
            actual=bytearray(new[pos:pos+length])
            struct.pack_into('<H',actual,0,rid)
            start=fields_offset(actual)
            for index in range(actual[6]):
                typ=(U32(actual,8+index//8*4)>>(index%8*4))&15
                value=U32(actual,start+4*index)
                if typ==4 and value>=339: struct.pack_into('<I',actual,start+4*index,value-10)
            self.assertEqual(actual,old[off:off+size],rid)

    def test_only_intended_files_changed(self):
        changed={i for i,(a,b) in enumerate(zip(self.old.files,self.new.files)) if a!=b}
        allowed={48,499}
        for name in [EVE,EVET,'data_iz/script/fr/mr_mbld']:
            allowed.add(self.old.filenames.idOf(name+'.pkh'))
            allowed.add(self.old.filenames.idOf(name+'.pkb'))
        self.assertFalse(changed-allowed)
        self.assertTrue({48,499}<=changed)
        self.assertEqual(self.old.arm9,self.new.arm9)
        self.assertEqual(self.old.arm7,self.new.arm7)
        self.assertEqual(self.save,(ROOT/'rom/build/test_carte_college.sav').read_bytes())

    def test_archives_preserve_all_other_maps_and_events(self):
        import mapmod
        for name,wanted in [(EVE,25010100),(EVET,25010100),
                            ('data_iz/script/fr/mr_mbld',mapmod.map_key('mr99i05'))]:
            old=raw_entries(self.old,name)
            new=raw_entries(self.new,name)
            self.assertEqual(set(old),set(new))
            changed={key for key in old if old[key]!=new[key]}
            self.assertEqual(changed,{wanted})


if __name__=='__main__':
    unittest.main(verbosity=2)

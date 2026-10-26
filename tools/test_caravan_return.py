import copy,struct,unittest
import ndspy.rom
import worldmap_destination as w
from add_map_travel_exit import fields_offset

class CaravanReturnTests(unittest.TestCase):
    def test_tokyo_both_routes_share_destination_and_repeat_safely(self):
        rom=ndspy.rom.NintendoDSRom.fromFile(str(w.prototype.ROOT/'rom/original/jeu.nds'))
        native=w.raw_entries(rom,w.EVE)
        caravan=native[21110000]
        config=copy.deepcopy(w.DEFAULT)
        def routes():
            data=w.plain(w.raw_entries(rom,w.EVE)[25010100])
            records={rid:(off,size,op) for rid,off,size,op in w.records(data)}
            texts=w.plain(w.raw_entries(rom,w.EVET)[25010100]);offset=4;names={}
            while offset<len(texts):
                rid,kind,size,index=struct.unpack_from('<4H',texts,offset)
                names[rid]=texts[offset+8:offset+size].split(b'\0')[0]
                offset+=size
            found={}
            for rid,(off,size,op) in records.items():
                if op!=0x600d:continue
                number=struct.unpack_from('<I',data,off+16)[0]
                position=records[rid+4][0];angle=records[rid+6][0]
                if number in (12,24):
                    found[number]=(names[rid+1],struct.unpack_from('<3i',data,position+fields_offset(data[position:])+8),struct.unpack_from('<i',data,angle+fields_offset(data[angle:])+8)[0])
            return found
        w.route(rom,config,route_id=24)
        self.assertNotIn(12,routes())
        self.assertTrue(w.ensure_caravan_return(rom))
        result=routes()
        self.assertEqual(result[12],result[24])
        self.assertEqual(result[12][0],b'mr99i05')
        before=list(rom.files)
        w.route(rom,config)
        self.assertEqual(rom.files,before)
        config['arrival']=[1,2,3];config['direction']=180
        w.route(rom,config)
        self.assertEqual(routes()[12],routes()[24])
        self.assertEqual(routes()[12][1],(4096,8192,12288))
        self.assertEqual(w.raw_entries(rom,w.EVE)[21110000],caravan)

if __name__=='__main__':unittest.main(verbosity=2)

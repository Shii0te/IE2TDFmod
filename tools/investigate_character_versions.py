"""Read-only evidence for B/S selection: native loader and technique scripts.

Usage: python tools/investigate_character_versions.py
Does not infer what the letters stand for or classify every battle situation.
"""
import collections
import struct
from pathlib import Path
from character_assets import CharacterAssets
from ie2_text import decode_ie2_text


def model_loads(data):
    if len(data)<32:return []
    end=min(len(data),32+struct.unpack_from('<I',data,16)[0]);offset=32;result=[]
    while offset+8<=end:
        _,size,opcode=struct.unpack_from('<HHH',data,offset)
        if size<8 or offset+size>end:break
        count=data[offset+6]
        if opcode==0x301f and count==3:
            values_offset=offset+8+((count+7)//8)*4
            if values_offset+count*4<=offset+size:
                types=[(data[offset+8+i//2]>>(4*(i%2)))&15 for i in range(count)]
                values=struct.unpack_from('<3I',data,values_offset)
                # Third argument must be a literal integer, not a variable.
                result.append({'offset':offset,'arguments':values,'types':types,
                               'version':('S' if values[2]==1 else 'B') if types[2]==1 else 'variable'})
        offset+=size
    return result


def investigate(catalog):
    # Guard against interpreting another regional executable with these addresses.
    overlay=catalog.rom.loadArm9Overlays()[15]
    data=bytes(overlay.data);base=overlay.ramAddress
    expected={0x2136044:0xe3a03073, # mov r3, 's'
              0x2136048:0xe3550001, # cmp mode, 1
              0x213604c:0x13a03062} # movne r3, 'b'
    for address,instruction in expected.items():
        if struct.unpack_from('<I',data,address-base)[0]!=instruction:
            raise ValueError('Chargeur différent de la ROM étudiée ; refaire l’analyse du code.')
    command=bytes(catalog.rom.getFileByName('data_iz/logic/fr/command.dat'))
    strings=bytes(catalog.rom.getFileByName('data_iz/logic/fr/command.STR'))
    acts=catalog.entries('data_iz/script/act');techniques=[]
    for offset in range(0,len(command)-27,28):
        key=struct.unpack_from('<I',command,offset+24)[0]
        if key not in acts:continue
        name_offset=struct.unpack_from('<H',command,offset+20)[0]*32
        loads=model_loads(catalog.block('data_iz/script/act',key))
        techniques.append({'id':offset//28,'name':decode_ie2_text(strings[name_offset:name_offset+32]),
                           'act':key,'loads':loads})
    return {'sha256':catalog.source_hash,'techniques':techniques}


if __name__=='__main__':
    catalog=CharacterAssets(Path(__file__).resolve().parents[1]/'rom/original/jeu.nds')
    report=investigate(catalog)
    print('ROM SHA-256:',report['sha256'])
    print('Techniques liées à un script act:',len(report['techniques']))
    for row in report['techniques']:
        if row['id'] in (143,453,120,131):
            print(row['id'],row['name'],'act',row['act'],[(load['arguments'][0],load['version']) for load in row['loads']])
    print('Chargements par version:',dict(collections.Counter(load['version'] for row in report['techniques'] for load in row['loads'])))

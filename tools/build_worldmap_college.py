"""Prototype : dixième point de Tokyo, sans remplacer une destination existante.

Base obligatoire : test_sortie_carte_college.nds, overlay 48 non modifié.
La route 24 est libre ; la sortie College utilise 12 (Tokyo, point ajouté).
"""
from pathlib import Path
import struct
import hashlib
import shutil

import ndspy.rom
import ndspy.lz10
import ndspy.code
from PIL import Image

from separate_custom_map import raw_entries, plain, packed, write_entries, MAP_ARCHIVES
from fix_test_minimap import EVE, EVET, records, text_records
from add_map_travel_exit import fields_offset, check_travel_exit
import mapmod

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x02169240
U32 = lambda d, o: struct.unpack_from('<I', d, o)[0]


def imm(value):
    for rotation in range(16):
        for byte in range(256):
            shift = 2 * rotation
            actual = ((byte >> shift) | (byte << (32-shift))) & 0xffffffff if shift else byte
            if actual == value:
                return rotation * 256 + byte
    raise ValueError(f'immédiat ARM non encodable : {value:#x}')


def branch(source, target, condition=14):
    delta = target-source-8
    assert delta % 4 == 0 and -(1 << 25) <= delta < (1 << 25)
    return condition << 28 | 0x0a000000 | ((delta//4) & 0xffffff)


class Arm:
    def __init__(self, address):
        self.address = address
        self.words = []
        self.labels = {}
        self.fixups = []

    def emit(self, *words):
        self.words.extend(words)

    def label(self, name):
        self.labels[name] = self.address + len(self.words)*4

    def jump(self, name, condition=14):
        self.fixups.append((len(self.words), name, condition))
        self.emit(0)

    def finish(self):
        for index, name, condition in self.fixups:
            self.words[index] = branch(self.address+index*4, self.labels[name], condition)
        return struct.pack('<'+'I'*len(self.words), *self.words)


def extend_overlay(rom):
    overlay = rom.loadArm9Overlays()[48]
    data = bytearray(overlay.data)
    assert overlay.ramAddress == BASE

    def patch(address, expected, value):
        offset = address-BASE
        assert U32(data, offset) == expected, f'instruction inattendue à {address:#x}'
        struct.pack_into('<I', data, offset, value)

    def append(payload):
        data.extend(bytes((-len(data)) % 8))
        address = BASE+len(data)
        data.extend(payload)
        return address

    # Ajouter une ressource dans une nouvelle copie de la table de Tokyo.
    name = append(b'madnp37.pac\0')
    old = 0x0216A998-BASE
    table = bytes(data[old:old+14*8]) + struct.pack('<4I', name, 14, 0, 0)
    table_address = append(table)
    assert (table_address-0x0216A928) % 8 == 0
    assert struct.unpack_from('<H', data, 0x0216A916-BASE)[0] == 14
    struct.pack_into('<H', data, 0x0216A916-BASE, (table_address-0x0216A928)//8)

    # Enregistrer le point dans un enregistrement libre, après rechargement
    # d'une ancienne sauvegarde. Ne jamais écraser un point occupé.
    address = BASE + ((len(data)+7)//8)*8
    code = Arm(address)
    code.emit(0xE2801000 | imm(0x104), 0xE3A0300C)  # r1=Tokyo; compteur=12
    code.label('scan')
    code.emit(0xE5D12000, 0xE352000C)
    code.jump('write', 0)
    code.emit(0xE3520000)
    code.jump('write', 0)
    code.emit(0xE2811008, 0xE2533001)
    code.jump('scan', 1)
    code.jump('return')
    code.label('write')
    code.emit(0xE3A0200C, 0xE5C12000, 0xE5C12001)
    # LDR r2 littéral : l'événement commun est le même que les autres zones.
    literal_instruction = len(code.words)
    code.emit(0, 0xE5812004)
    code.label('return')
    code.emit(0xE5D03000)  # instruction originale impérativement rejouée
    code.emit(branch(address+len(code.words)*4, 0x0216A718))
    literal_address = address+len(code.words)*4
    code.words[literal_instruction] = 0xE59F2000 | (literal_address-(address+literal_instruction*4+8))
    code.emit(21110000)
    target = append(code.finish())
    patch(0x0216A714, 0xE5D03000, branch(0x0216A714, target))

    # Le point courant global 12 est Tokyo (ville 1), emplacement supplémentaire.
    address = BASE + ((len(data)+7)//8)*8
    code = Arm(address)
    code.emit(0xE0526000, 0x0352000C, 0x03A0600C, 0xE3560000)
    code.emit(branch(address+16, 0x0216A2A0))
    target = append(code.finish())
    patch(0x0216A29C, 0xE0526000, branch(0x0216A29C, target))

    # Les octets 0x60..0x63 ne sont jamais relus comme mot dans cet overlay.
    # 0x60 devient le treizième octet du tableau 0x54..0x60.
    patch(0x0216A338, 0xE3A0200C, 0xE3A0200D)

    # L'emplacement graphique 12 utilise la ressource 14 ; 12 et 13 conservent
    # les ressources du fond et du curseur, sans déplacer les structures.
    for hook, original, adjust in [
        (0x02169A88, 0xE029AB98, 0x02899018),
        (0x02169B98, 0xE0209098, 0x02800018),
    ]:
        # Vérifier les mots réellement présents avant toute modification.
        expected = U32(data, hook-BASE)
        assert expected == original, (hex(hook), hex(expected), hex(original))
        address = BASE + ((len(data)+7)//8)*8
        payload = struct.pack('<4I', original, 0xE358000C, adjust,
                              branch(address+12, hook+4))
        target = append(payload)
        patch(hook, original, branch(hook, target))
    patch(0x02169AD0, 0xE358000B, 0xE358000C)
    patch(0x02169C40, 0xE358000B, 0xE358000C)
    overlay.data = bytes(data)
    overlay.ramSize = len(data)
    rom.files[overlay.fileID] = overlay.save(compress=overlay.compressed)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable({**rom.loadArm9Overlays(), 48: overlay})


def college_pac(rom, title='College', **style):
    """Libellé orange bordé de blanc, avec la police FONT12T du jeu."""
    from worldmap_label import label_canvas
    label=label_canvas(bytes(rom.getFileByName('data_iz/font/FONT12T.NFTR')),title,**style)
    width,height=label.size
    im = Image.new('P', (width,height), 0)
    left,top=0,0
    for y in range(label.height):
        for x in range(label.width):
            red,green,blue,alpha=label.getpixel((x,y))
            if alpha:
                im.putpixel((left+x,top+y),1 if (red,green,blue)==(255,255,255) else 2)
    # Palette du libellé Commerces : blanc et orange DS 0x061e.
    colors = [0,0x7fff,0x061e]+[0]*13
    tiles = bytearray()
    for ty in range(height//8):
        for tx in range(width//8):
            for y in range(8):
                for x in range(0,8,2):
                    tiles.append(im.getpixel((tx*8+x,ty*8+y)) | im.getpixel((tx*8+x+1,ty*8+y)) << 4)
    # PAC : palette, table de tuiles, données 4bpp.
    count=(width//8)*(height//8)
    tile_offset=(64+count*2+31)//32*32
    header = struct.pack('<8I', 3,32,32,64,count*2,tile_offset,len(tiles),tile_offset+len(tiles))
    result=header+struct.pack('<16H',*colors)+struct.pack('<'+'H'*count,*range(count))
    return result+bytes(tile_offset-len(result))+tiles


def extend_graphics(rom):
    path = 'data_iz/pic2d/menu/fr/MGMap_02.SPF_'
    data = bytes(ndspy.lz10.decompress(rom.getFileByName(path)))
    data_start = U32(data,16)
    directory_end = U32(data,32)
    items = []
    for offset in range(32,directory_end,16):
        name_offset,size,units,flags = struct.unpack_from('<4I',data,offset)
        name = data[name_offset:].split(b'\0')[0]
        items.append([name,size,units,flags])
    assert len(items)==14
    payload = bytearray(data[data_start:])

    def add_blob(blob):
        payload.extend(bytes((-len(payload)) % 32))
        units = len(payload)//32
        payload.extend(blob)
        return units

    draw = next(item for item in items if item[0]==b'GMAP_DRAW_INFO_02.DAT')
    geometry = bytearray(payload[draw[2]*32:draw[2]*32+draw[1]])
    assert len(geometry)==11*24
    geometry.extend(bytes([20,17,8,3,0,0,64,24,4,0,0,0,11,0,0,0,10,0,0,0,8,0,0,0]))
    geometry[(4-1)*24+12:(4-1)*24+16] = bytes([12,0,0,0])
    geometry[(8-1)*24+20:(8-1)*24+24] = bytes([12,10,0,0])
    geometry[(10-1)*24+8:(10-1)*24+12] = bytes([12,2,4,1])
    geometry[(11-1)*24+8:(11-1)*24+12] = bytes([12,2,4,1])
    draw[1],draw[2] = len(geometry),add_blob(geometry)
    pac = college_pac(rom)
    items.append([b'MADNP37.PAC',len(pac),add_blob(pac),0])
    payload.extend(bytes((-len(payload)) % 32))
    struct.pack_into('<I',payload,16,len(payload))
    names = bytearray()
    directory = bytearray()
    for name,size,units,flags in items:
        directory.extend(struct.pack('<4I',32+len(items)*16+len(names),size,units,flags))
        names.extend(name+b'\0')
    result = bytearray(data[:32])+directory+names
    result.extend(bytes((-len(result)) % 32))
    struct.pack_into('<I',result,16,len(result))
    result.extend(payload)
    rom.setFileByName(path,ndspy.lz10.compress(result))


def add_route(rom, route_id=24, target_map="mr99i05", arrival=(-9.5,4.800048828125,-26), direction=0):
    eve = raw_entries(rom,EVE)
    evet = raw_entries(rom,EVET)
    key = 25010100
    source = plain(eve[key])
    text_source = plain(evet[key])
    source_records = list(records(source))
    assert not any(op==0x600d and U32(source,off+16)==route_id for _,off,_,op in source_records)
    old_text_count = struct.unpack_from('<H',source,14)[0]
    shift = lambda rid: rid+10 if rid>=329 else rid

    def copy_record(raw,newid,reference):
        data = bytearray(raw)
        struct.pack_into('<H',data,0,newid)
        argc=data[6]
        start=fields_offset(data)
        for index in range(argc):
            typ=(U32(data,8+index//8*4) >> (index%8*4)) & 15
            if typ==4:
                value=U32(data,start+index*4)
                struct.pack_into('<I',data,start+index*4,reference(value))
        # 6001/6002 portent aussi un numéro de commande en argument 1,
        # encodé comme entier (type 1), pas comme référence de type 4.
        # Ce lien structurel doit suivre la réindexation du script.
        opcode=struct.unpack_from('<H',data,4)[0]
        if opcode in (0x6001,0x6002):
            assert argc==2
            target=U32(data,start+4)
            struct.pack_into('<I',data,start+4,reference(target))
        return data

    clone = []
    for rid,off,size,op in source_records:
        if 74<=rid<=83:
            new=copy_record(source[off:off+size],rid+255,lambda v:v+255 if 74<=v<=83 else shift(v))
            start=fields_offset(new)
            if rid==74: struct.pack_into('<I',new,start+4,route_id)
            if rid==75: struct.pack_into('<I',new,start,old_text_count)
            if rid==78: struct.pack_into('<3i',new,start+8,*[round(v*4096) for v in arrival])
            if rid==80: struct.pack_into('<i',new,start+8,round(direction*4096))
            clone.append(new)
    assert len(clone)==10
    body=bytearray()
    for rid,off,size,op in source_records:
        if rid==329: body.extend(b''.join(clone))
        body.extend(copy_record(source[off:off+size],shift(rid),shift))
    text_body=bytearray(text_source[4:])
    offset=0
    while offset<len(text_body):
        rid,kind,size,index=struct.unpack_from('<4H',text_body,offset)
        struct.pack_into('<H',text_body,offset,shift(rid))
        offset+=size
    label=target_map.encode('ascii')+b'\0'
    label+=bytes((-len(label))%4)
    text_body.extend(struct.pack('<4H',330,1,8+len(label),0)+label)
    # Le chargeur ARM9 (02036314..020363B4) parcourt simultanément les
    # commandes et les textes, sans recherche arrière. L'ordre EVET est
    # obligatoire : sinon la commande 330 conserve un entier au lieu du
    # pointeur vers le nom de map, et le décor n'est pas chargé.
    text_entries=[]
    offset=0
    while offset<len(text_body):
        size=struct.unpack_from('<H',text_body,offset+4)[0]
        text_entries.append(bytes(text_body[offset:offset+size]))
        offset+=size
    text_body=bytearray(b''.join(sorted(text_entries,key=lambda entry:struct.unpack_from('<HH',entry,0))))
    header=bytearray(source[:32])
    struct.pack_into('<IHHII',header,8,32+len(body)+len(text_body),len(source_records)+10,
                     old_text_count+1,len(body),len(text_body))
    result=bytes(header+body)
    eve[key]=packed(result,eve[key])
    evet[key]=packed(struct.pack('<I',len(text_body))+text_body,evet[key])
    write_entries(rom,EVE,eve)
    write_entries(rom,EVET,evet)


def change_exit(rom):
    entries=raw_entries(rom,MAP_ARCHIVES['mbld'])
    key=mapmod.map_key('mr99i05')
    data=bytearray(plain(entries[key]))
    count=0
    for rid,off,size,op in records(data):
        if op==0x4021:
            start=fields_offset(data[off:off+size])
            if struct.unpack_from('<2i',data,off+start)==(10,13):
                struct.pack_into('<i',data,off+start+4,12)
                count+=1
    assert count==1
    assert any(x['location_id']==12 for x in check_travel_exit(data))
    entries[key]=packed(data,entries[key])
    write_entries(rom,MAP_ARCHIVES['mbld'],entries)


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'rom/build/test_carte_college_style.nds')
    args=parser.parse_args()
    source=ROOT/'rom/build/test_sortie_carte_college.nds'
    output=args.output
    save=ROOT/'saves/test_luca.sav'
    digest=hashlib.sha256(save.read_bytes()).hexdigest()
    rom=ndspy.rom.NintendoDSRom.fromFile(str(source))
    extend_overlay(rom)
    extend_graphics(rom)
    add_route(rom)
    change_exit(rom)
    rom.saveToFile(str(output))
    shutil.copy2(save,output.with_suffix('.sav'))
    assert hashlib.sha256(save.read_bytes()).hexdigest()==digest
    print(output)


if __name__=='__main__':
    main()

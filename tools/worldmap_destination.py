"""Destinations des neuf villes, utilisées par le Mod Studio (un point par ville)."""
import argparse
import json
import math
import re
import struct
from pathlib import Path

import ndspy.rom
import ndspy.lz10
import ndspy.code
import hashlib

import build_worldmap_college as prototype
from worldmap_label import sfp_resources
from separate_custom_map import raw_entries, plain, packed, write_entries, MAP_ARCHIVES
from fix_test_minimap import EVE, EVET, records
from add_map_travel_exit import fields_offset, check_travel_exit, apply as add_exit
import mapmod

CITIES = {1:'Tokyo',2:'Nara',3:'Hokkaido',4:'Kyoto',5:'Ehime',6:'Osaka',7:'Fukuoka',8:'Okinawa',9:'Fuji'}
SLOTS = {1:12,2:4,3:4,4:3,5:3,6:3,7:3,8:3,9:3}
MARKER = b'IE2STUDIO-WORLDMAP-v1\0'
DEFAULT = dict(city=1, target_map='mr99i05', label='College', point=[160,136],
               arrival=[-9.5,4.800048828125,-26], direction=0,
               exit_position=[-9.5,4.8,-29], exit_size=[3,3,4],
               label_scale=100,letter_spacing=1,line_gap=2,compact=False)


def label_style(config):
    return dict(scale=config.get('label_scale',100),letter_spacing=config.get('letter_spacing',1),
                line_gap=config.get('line_gap',2),compact=config.get('compact',False))


def validate(config):
    if not re.fullmatch(r'mr\d\d[a-z]\d\d', config.get('target_map','')):
        raise ValueError('Nom de map invalide (exemple : mr99i05).')
    if config.get('city',1) not in CITIES:
        raise ValueError('Ville inconnue.')
    label = config.get('label', '')
    if not label.strip() or len(label)>160 or len(label.splitlines())>3:
        raise ValueError('Le nom doit contenir entre 1 et 160 caractères, sur 3 lignes maximum.')
    style=label_style(config)
    if not (50<=float(style['scale'])<=200 and -1<=float(style['letter_spacing'])<=3 and float(style['letter_spacing']).is_integer()
            and 0<=float(style['line_gap'])<=8 and float(style['line_gap']).is_integer()):
        raise ValueError('Taille : 50..200 %, lettres : -1..3 px, lignes : 0..8 px.')
    for key, length in [('point',2),('arrival',3)]+([] if 'exits' in config else [('exit_position',3),('exit_size',3)]):
        values=config.get(key, [])
        if len(values)!=length or not all(math.isfinite(float(x)) and abs(float(x))<32768 for x in values):
            raise ValueError(f'Coordonnées invalides : {key}.')
    x,y=config['point']
    if x%8 or y%8 or not (0<=x<=248 and 0<=y<=184):
        raise ValueError('La position doit être sur une grille de 8 pixels, à l’intérieur de la carte.')
    if 'exits' not in config and any(float(x)<=0 for x in config['exit_size']):
        raise ValueError('Les dimensions de la sortie doivent être positives.')
    if not configured_exits(config):
        raise ValueError("Ajoute au moins une sortie vers la carte.")
    seen=set()
    for exit_config in configured_exits(config):
        name=exit_config.get('target_map','')
        if not re.fullmatch(r'mr\d\d[a-z]\d\d',name):
            raise ValueError('Une sortie vers la carte possède un nom de map invalide.')
        for key in ('exit_position','exit_size'):
            values=exit_config.get(key,[])
            if len(values)!=3 or not all(math.isfinite(float(v)) and abs(float(v))<32768 for v in values):
                raise ValueError('Coordonnées de sortie vers la carte invalides.')
        if any(float(v)<=0 for v in exit_config['exit_size']):
            raise ValueError('Les dimensions de sortie doivent être positives.')
        identity=(name,tuple(round(float(v)*4096) for v in exit_config['exit_position']))
        if identity in seen:
            raise ValueError('Deux sorties vers la carte ont la même position sur la même map.')
        seen.add(identity)
        if name==config['target_map'] and all(abs(float(a)-float(b))<=float(size)/2 for a,b,size in zip(config['arrival'],exit_config['exit_position'],exit_config['exit_size'])):
            raise ValueError("L'arrivée est dans une sortie vers la carte : éloigne-la.")
    if not math.isfinite(float(config.get('direction',0))):
        raise ValueError('Orientation invalide.')


def configured_exits(config):
    if 'exits' in config:
        return config['exits']
    primary={key:config[key] for key in ('target_map','exit_position','exit_size')}
    return [primary]+config.get('extra_exits',[])


def preview_assets(rom,city):
    """Fond et destinations existantes, en lisant la vraie table graphique du jeu."""
    from worldmap_label import decode_pac
    resources=sfp_resources(rom.getFileByName(f'data_iz/pic2d/menu/fr/MGMap_{city+1:02}.SPF_'))
    image=decode_pac(resources[f'MADNG{city+1:02}.PAC'],256,192,transparent=False)
    geometry=resources[f'GMAP_DRAW_INFO_{city+1:02}.DAT']
    overlay=bytes(rom.loadArm9Overlays()[48].data)
    base=prototype.BASE
    offset=0x216a928-base+struct.unpack_from('<H',overlay,0x216a914-base+city*2)[0]*8
    while prototype.U32(overlay,offset):
        pointer,slot=struct.unpack_from('<2I',overlay,offset)
        name=overlay[pointer-base:].split(b'\0')[0].decode('ascii').upper()
        if 1<=slot<=11 and slot!=SLOTS[city] and name in resources:
            record=geometry[(slot-1)*24:slot*24]
            x,y,width,height=record[:4]
            if width and height:
                label=decode_pac(resources[name],width*8,height*8)
                image.alpha_composite(label,(x*8,y*8))
        offset+=8
    return image,bytes(rom.getFileByName('data_iz/font/FONT12T.NFTR'))


def graphics(rom, config):
    city=config.get('city',1)
    slot=SLOTS[city]
    path=f'data_iz/pic2d/menu/fr/MGMap_{city+1:02}.SPF_'
    drawname=f'GMAP_DRAW_INFO_{city+1:02}.DAT'
    raw=bytes(ndspy.lz10.decompress(rom.getFileByName(path)))
    resources=sfp_resources(rom.getFileByName(path))
    geometry=bytearray(resources[drawname])
    if city==1:
        if len(geometry)==264:
            geometry.extend(bytes([20,17,8,3,0,0,64,24,4,0,0,0,11,0,0,0,10,0,0,0,8,0,0,0]))
        elif len(geometry)!=288 or 'MADNP37.PAC' not in resources:
            raise ValueError('Carte de Tokyo incompatible.')
        neighbors=[(4,12,[12,0,0,0]),(8,20,[12,10,0,0]),(10,8,[12,2,4,1]),(11,8,[12,2,4,1])]
    else:
        if len(geometry)!=264:
            raise ValueError('Géométrie de ville incompatible.')
        geometry[(slot-1)*24:slot*24]=bytes([0,0,8,3,0,0,64,24,1,0,0,0,11,0,0,0,10,0,0,0,1,0,0,0])
        neighbors=[(1,12,[slot,0,0,0]),(10,8,[slot,1,0,0]),(11,8,[slot,1,0,0])]
    geometry[(slot-1)*24:(slot-1)*24+2]=bytes(int(x)//8 for x in config['point'])
    from worldmap_label import label_canvas
    label=label_canvas(bytes(rom.getFileByName('data_iz/font/FONT12T.NFTR')),config['label'],**label_style(config))
    x,y=config['point']
    if x+label.width>256 or y+label.height>192:
        raise ValueError('Le libellé dépasse la carte : déplace-le vers la gauche ou vers le haut.')
    start=(slot-1)*24
    geometry[start+2:start+4]=bytes([label.width//8,label.height//8])
    geometry[start+6:start+8]=bytes(label.size)
    for index,start,values in neighbors:
        geometry[(index-1)*24+start:(index-1)*24+start+4]=bytes(values)
    resources[drawname]=bytes(geometry)
    resources['MADNP37.PAC']=prototype.college_pac(rom,config['label'],**label_style(config))
    base=prototype.U32(raw,16)
    end=prototype.U32(raw,32)
    entries=[struct.unpack_from('<4I',raw,o) for o in range(32,end,16)]
    flags={raw[n:].split(b'\0')[0].decode('ascii'):f for n,s,u,f in entries}
    payload=bytearray(raw[base:base+min(e[2] for e in entries)*32])
    directory=bytearray()
    names=bytearray()
    for name,blob in resources.items():
        payload.extend(bytes((-len(payload))%32))
        units=len(payload)//32
        payload.extend(blob)
        directory.extend(struct.pack('<4I',32+len(resources)*16+len(names),len(blob),units,flags.get(name,0)))
        names.extend(name.encode('ascii')+b'\0')
    payload.extend(bytes((-len(payload))%32))
    struct.pack_into('<I',payload,16,len(payload))
    result=bytearray(raw[:32])+directory+names
    result.extend(bytes((-len(result))%32))
    struct.pack_into('<I',result,16,len(result))
    rom.setFileByName(path,ndspy.lz10.compress(result+payload))


def route(rom,config,route_id=None):
    entries=raw_entries(rom,EVE)
    data=plain(entries[25010100])
    city=config.get('city',1)
    register_caravan_alias=route_id is None and city==1
    if route_id is None:route_id=24 if city==1 else city*12+SLOTS[city]
    cases=[r for r in records(data) if r[3]==0x600d and prototype.U32(data,r[1]+16)==route_id]
    if not cases:
        prototype.add_route(rom,route_id,config['target_map'],config['arrival'],config.get('direction',0))
        entries=raw_entries(rom,EVE)
        data=plain(entries[25010100])
        cases=[r for r in records(data) if r[3]==0x600d and prototype.U32(data,r[1]+16)==route_id]
    if len(cases)!=1:
        raise ValueError('Route de voyage ambiguë.')
    case_rid=cases[0][0]
    data=bytearray(data)
    commands={rid:(off,size,op) for rid,off,size,op in records(data)}
    name_rid=case_rid+1
    if commands[name_rid][2]!=0x4019:
        raise ValueError('Cette route est déjà utilisée par un autre événement.')
    for rid,op,values in [(case_rid+4,0x305a,config['arrival']),(case_rid+6,0x305c,[config.get('direction',0)])]:
        off,size,actual=commands[rid]
        if actual!=op:
            raise ValueError('Route de voyage incompatible.')
        start=fields_offset(data[off:off+size])
        struct.pack_into('<'+'i'*len(values),data,off+start+8,*[round(float(v)*4096) for v in values])
    texts=raw_entries(rom,EVET)
    source=plain(texts[25010100])
    body=bytearray()
    offset=4
    found=False
    while offset<len(source):
        rid,arg,size,index=struct.unpack_from('<4H',source,offset)
        entry=source[offset:offset+size]
        if rid==name_rid and arg==1:
            name=config['target_map'].encode('ascii')+b'\0'
            name+=bytes((-len(name))%4)
            entry=struct.pack('<4H',rid,arg,8+len(name),index)+name
            found=True
        body.extend(entry)
        offset+=size
    if not found:
        raise ValueError("Texte de destination absent de la route.")
    struct.pack_into('<I',data,8,len(data)+len(body))
    struct.pack_into('<I',data,20,len(body))
    entries[25010100]=packed(data,entries[25010100])
    texts[25010100]=packed(struct.pack('<I',len(body))+body,texts[25010100])
    write_entries(rom,EVE,entries)
    write_entries(rom,EVET,texts)
    if register_caravan_alias:
        # Tokyo's additional city slot is 12, while menu selection uses route 24.
        # Caravan return passes slot 12 directly to the same route dispatcher.
        route(rom,config,route_id=12)


def ensure_caravan_return(rom):
    """Raccorde aussi les projets qui conservent un lieu Tokyo déjà compilé."""
    data=plain(raw_entries(rom,EVE)[25010100])
    rows={rid:(off,size,op) for rid,off,size,op in records(data)}
    case=next((rid for rid,(off,size,op) in rows.items() if op==0x600d and prototype.U32(data,off+16)==24),None)
    if case is None:return False
    texts=plain(raw_entries(rom,EVET)[25010100])
    offset=4
    name=None
    while offset<len(texts):
        rid,kind,size,index=struct.unpack_from('<4H',texts,offset)
        if rid==case+1 and kind==1:
            name=texts[offset+8:offset+size].split(b'\0')[0].decode('ascii')
        offset+=size
    if name is None:raise ValueError('Nom du lieu Tokyo absent du routeur.')
    position=rows[case+4][0]
    rotation=rows[case+6][0]
    if rows[case+4][2]!=0x305a or rows[case+6][2]!=0x305c:
        raise ValueError('Route Tokyo incompatible avec le retour de caravane.')
    arrival=[v/4096 for v in struct.unpack_from('<3i',data,position+fields_offset(data[position:])+8)]
    direction=struct.unpack_from('<i',data,rotation+fields_offset(data[rotation:])+8)[0]/4096
    route(rom,dict(city=1,target_map=name,arrival=arrival,direction=direction),route_id=12)
    return True


def travel_exit(rom,config):
    from add_map_travel_exit import add_travel_exit,find_travel_template
    from add_map_npc import command
    city=config.get('city',1)
    location=12 if city==1 else city*12+SLOTS[city]
    archive=MAP_ARCHIVES['mbld']
    entries=raw_entries(rom,archive)
    grouped={}
    for exit_config in configured_exits(config):
        key=mapmod.map_key(exit_config['target_map'])
        if key not in entries:
            raise ValueError(f"La map {exit_config['target_map']} n'existe pas dans cette ROM.")
        grouped.setdefault(key,[]).append(exit_config)
    template=find_travel_template(plain(entries[mapmod.map_key('mr02b04')]))
    for key,raw in list(entries.items()):
        data=bytearray(plain(raw))
        desired=grouped.get(key,[])
        try:
            found=check_travel_exit(data)
        except (AssertionError,ValueError,IndexError,struct.error):
            if desired:
                raise ValueError('Cette map ne possède pas un script de portes compatible.')
            # Les archives contiennent aussi des blocs spéciaux sans marqueur de fin.
            continue
        existing=[info for info in found if info['location_id']==location]
        if not existing and desired and city==1 and key==mapmod.map_key('mr99i05'):
            existing=[info for info in check_travel_exit(data) if info['location_id']==13]
        if not existing and not desired:
            continue
        updates={}
        for target in desired:
            if existing:
                # Reuse exact/nearest existing zones; no duplicates on recompilation.
                info=min(existing,key=lambda info:sum((float(a)-float(b))**2 for a,b in zip(info['position'],target['exit_position'])))
                existing.remove(info)
                updates[info['zone_record']]=('zone',target)
                updates[info['action_record']]=('action',target)
            else:
                data=bytearray(add_travel_exit(data,template,target['exit_position'],target['exit_size'],location))
        removed={rid for info in existing for rid in (info['zone_record'],info['action_record'])}
        for rid,off,size,op in records(data):
            if rid in removed:
                data[off:off+size]=command(rid,0x3070,[],[],size=size)
            elif rid in updates:
                kind,target=updates[rid]
                start=fields_offset(data[off:off+size])
                if kind=='action':
                    struct.pack_into('<i',data,off+start+4,location)
                else:
                    struct.pack_into('<6i',data,off+start+4,*[round(float(v)*4096) for v in target['exit_position']+target['exit_size']])
        check_travel_exit(data)
        if bytes(data)!=plain(raw):
            entries[key]=packed(data,raw)
    write_entries(rom,archive,entries)


def _build_overlay(reference, cities):
    if 1 in cities:
        prototype.extend_overlay(reference)
    overlay=reference.loadArm9Overlays()[48]
    data=bytearray(overlay.data)
    base=prototype.BASE

    def append(blob):
        data.extend(bytes((-len(data))%8))
        address=base+len(data)
        data.extend(blob)
        return address

    for city in cities:
        if city==1:
            continue
        original=0x216a928+struct.unpack_from('<H',data,0x216a914-base+city*2)[0]*8
        table=bytearray()
        offset=original-base
        while prototype.U32(data,offset):
            table.extend(data[offset:offset+8])
            offset+=8
        slot=SLOTS[city]
        if any(struct.unpack_from('<I',table,o+4)[0]==slot for o in range(0,len(table),8)):
            raise ValueError('Emplacement graphique déjà occupé.')
        name=append(b'madnp37.pac\0')
        table.extend(struct.pack('<4I',name,slot,0,0))
        address=append(table)
        struct.pack_into('<H',data,0x216a914-base+city*2,(address-0x216a928)//8)
    others=[city for city in cities if city!=1]
    if others:
        old=prototype.U32(data,0x216a714-base)
        address=base+((len(data)+7)//8)*8
        code=prototype.Arm(address)
        for city in others:
            slot=SLOTS[city]
            code.emit(0xE2801000 | prototype.imm(city*0x60),
                      0xE2811000 | prototype.imm(0xa4),0xE3A0300C)
            code.label(f'scan{city}')
            code.emit(0xE5D12000,0xE3520000|slot)
            code.jump(f'write{city}',0)
            code.emit(0xE3520000)
            code.jump(f'write{city}',0)
            code.emit(0xE2811008,0xE2533001)
            code.jump(f'scan{city}',1)
            code.jump(f'end{city}')
            code.label(f'write{city}')
            code.emit(0xE3A02000|slot,0xE5C12000,0xE5C12001)
            # L'événement commun 21110000 est chargé après le code.
            load=len(code.words)
            code.emit(0,0xE5812004)
            code.jump(f'end{city}')
            literal=address+len(code.words)*4
            code.words[load]=0xE59F2000 | (literal-(address+load*4+8))
            code.emit(21110000)
            code.label(f'end{city}')
        if old==0xE5D03000:
            code.emit(old)
            resume=0x216a718
        elif old&0xff000000==0xea000000:
            delta=old&0xffffff
            if delta&0x800000: delta-=1<<24
            resume=0x216a714+8+delta*4
        else:
            raise ValueError('Instruction de voyage inconnue.')
        code.emit(prototype.branch(address+len(code.words)*4,resume))
        target=append(code.finish())
        struct.pack_into('<I',data,0x216a714-base,prototype.branch(0x216a714,target))
    data.extend(MARKER+json.dumps(cities,separators=(',',':')).encode('ascii'))
    overlay.data=bytes(data)
    overlay.ramSize=len(data)
    reference.files[overlay.fileID]=overlay.save(compress=overlay.compressed)
    reference.arm9OverlayTable=ndspy.code.saveOverlayTable({**reference.loadArm9Overlays(),48:overlay})
    return overlay


def extend_overlay(rom,city):
    current=rom.loadArm9Overlays()[48]
    original=prototype.ROOT/'rom/original/jeu.nds'
    if not original.is_file():
        original=prototype.ROOT/'Inazuma Eleven 2 - Tempete de Feu (France).nds'
    reference=ndspy.rom.NintendoDSRom.fromFile(str(original))
    clean=bytes(reference.loadArm9Overlays()[48].data)
    if hashlib.sha256(clean).hexdigest()!='5523eb7166c5121167cacca9effae1a117b38872e737dfddc6fb3e047b7d07d8':
        raise ValueError('Overlay original inattendu.')
    data=bytes(current.data)
    if MARKER in data:
        cities=json.loads(data.split(MARKER,1)[1].decode('ascii'))
        expected=_build_overlay(reference,cities)
        if bytes(expected.data)!=data:
            raise ValueError('Overlay Studio modifié par un autre outil.')
        reference=ndspy.rom.NintendoDSRom.fromFile(str(original))
    elif data==clean:
        cities=[]
    else:
        prototype.extend_overlay(reference)
        if bytes(reference.loadArm9Overlays()[48].data)!=data:
            raise ValueError('Overlay de voyage incompatible.')
        cities=[1]
        reference=ndspy.rom.NintendoDSRom.fromFile(str(original))
    cities=sorted(set(cities+[city]))
    result=_build_overlay(reference,cities)
    rom.files[current.fileID]=reference.files[result.fileID]
    # Conserver toutes les autres entrées, y compris leurs éventuels patchs.
    result.fileID=current.fileID
    rom.arm9OverlayTable=ndspy.code.saveOverlayTable({**rom.loadArm9Overlays(),48:result})


def apply(rom,config):
    validate(config)
    # Contrôle du nom avant toute modification et limite réelle de 64 × 24.
    prototype.college_pac(rom,config['label'],**label_style(config))
    extend_overlay(rom,config.get('city',1))
    graphics(rom,config)
    route(rom,config)
    travel_exit(rom,config)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--config',required=True,type=Path)
    args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding='utf-8'))
    rom=ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    apply(rom,config)
    rom.saveToFile(str(args.output))
    print(f"{CITIES[config.get('city',1)]} : {config['label']} → {config['target_map']} ; sortie Carte / Caravane / Retour.")


if __name__=='__main__':
    main()

"""Export/import every overworld head-sprite frame as one editable PNG atlas."""
import argparse
import json
import math
import struct
from pathlib import Path

from PIL import Image

from character_assets import CharacterAssets
from character_2d_import import _indexed, apply_indexed_icon
from mod_studio import bgr555_to_rgba_lut
from separate_custom_map import packed, write_entries

ROOT=Path(__file__).resolve().parents[1]
BASE='data_iz/spr/char/pch'


def _source(catalog, player_id):
    unit=catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat')
    index=next((i for i in range(len(unit)//96) if struct.unpack_from('<H',unit,i*96+0x42)[0]==player_id),None)
    if index is None:raise ValueError(f'Joueur {player_id} absent de la ROM.')
    offset=index*96
    sprite,palette=struct.unpack_from('<HH',unit,offset+0x48)
    entries=catalog.entries(BASE)
    key=next((k for k in (sprite*100,sprite*100+50) if k in entries),None)
    if key is None:raise ValueError('Sprite de carte du modèle introuvable.')
    pal=_get_palette(catalog.rom,palette) or _get_palette(catalog.rom,sprite)
    if pal is None:raise ValueError('Palette de sprite du modèle introuvable.')
    return offset,sprite,palette,key,catalog.block(BASE,key),pal


def _get_palette(rom,key):
    header=rom.getFileByName('data_iz/spr/char/pph.pkh')
    body=rom.getFileByName('data_iz/spr/char/pph.pkb')
    for i in range(struct.unpack_from('<H',header,22)[0]):
        if struct.unpack_from('<I',header,48+i*4)[0]==key:
            return bytes(body[i*32:(i+1)*32])
    return None


def _frames(data):
    table=0x20+struct.unpack_from('<I',data,0x24)[0]
    count=struct.unpack_from('<H',data,table)[0]
    if not 1<=count<=256:raise ValueError('Nombre de frames de sprite invalide.')
    base=struct.unpack_from('<I',data,12)[0]
    frames=[]
    for i in range(count):
        start=0x20+struct.unpack_from('<I',data,table+4+i*4)[0]
        w,h=struct.unpack_from('<HH',data,start+4)
        rel=struct.unpack_from('<I',data,start+24)[0]
        if w<1 or h<1 or w>64 or h>64 or w*h%2 or base+rel+w*h//2>len(data):
            raise ValueError(f'Frame {i} de format inattendu : {w}×{h}.')
        frames.append((start,w,h,base+rel))
    return frames


def native_sequences(data):
    """Read the game's sequence table: frame index, duration and mirror flag.

    Each block in the original ROM has 40 or 80 sequences, ordered in groups
    of eight directions. Names for the action groups are not stored here.
    """
    frames=_frames(data)
    if len(data)<0x34:raise ValueError('Table des séquences absente.')
    count=struct.unpack_from('<I',data,0x30)[0]
    if not 1<=count<=128 or 0x34+4*count>len(data):
        raise ValueError('Nombre de séquences de sprite invalide.')
    sequences=[]
    for index in range(count):
        start=0x20+struct.unpack_from('<I',data,0x34+4*index)[0]
        if start+8>len(data):raise ValueError(f'Séquence {index} hors du bloc.')
        length,flags=struct.unpack_from('<II',data,start)
        if not 1<=length<=64 or start+8+length*8>len(data):
            raise ValueError(f'Séquence {index} de taille invalide.')
        steps=[]
        for position in range(length):
            frame,_,duration,_=struct.unpack_from('<4H',data,start+8+position*8)
            if frame>=len(frames) or duration==0:
                raise ValueError(f'Séquence {index} : image ou durée invalide.')
            steps.append((frame,duration))
        sequences.append({'steps':steps,'mirror':bool(flags&0x10000000)})
    return sequences


def _layout(frames):
    cell=max(max(w,h) for _,w,h,_ in frames)
    cell=1<<(cell-1).bit_length()
    columns=8
    return cell,columns,math.ceil(len(frames)/columns)


def render_block_atlas(data,pal):
    """Render every frame from a native head or body sprite block in memory."""
    frames=_frames(data)
    cell,columns,rows=_layout(frames)
    atlas=Image.new('RGBA',(cell*columns,cell*rows))
    colors=bgr555_to_rgba_lut(pal)
    for index,(_,w,h,begin) in enumerate(frames):
        image=Image.new('RGBA',(w,h))
        raw=data[begin:begin+w*h//2]
        for n in range(w*h):
            palette_index=(raw[n//2]>>(4*(n%2)))&15
            image.putpixel((n%w,n//w),tuple(int(v) for v in colors[palette_index]))
        atlas.alpha_composite(image,((index%columns)*cell,(index//columns)*cell))
    return atlas,{'frames':len(frames),'cell':cell,'columns':columns,'size':atlas.size}


def export_block_atlas(data,pal,path):
    atlas,info=render_block_atlas(data,pal)
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    atlas.save(path)
    return info


def export_atlas(catalog,player_id,path):
    _,_,_,_,data,pal=_source(catalog,player_id)
    return export_block_atlas(data,pal,path)


def icon_from_head_block(data,pal):
    """Render the first animated head frame in the game's 32×32 icon canvas."""
    atlas,_=render_block_atlas(data,pal)
    head=atlas.crop((0,0,16,16))
    icon=Image.new('RGBA',(32,32))
    icon.alpha_composite(head,(8,8))
    return icon


def sync_icon_from_head(catalog,player_id):
    """Match the list/recruitment icon to the player's final animated head."""
    _,_,_,_,data,pal=_source(catalog,player_id)
    _,width,height,start=_frames(data)[0]
    if (width,height)!=(16,16):
        raise ValueError('La tête choisie n’a pas une première image 16×16 pour la miniature.')
    raw=data[start:start+width*height//2]
    indices=[0]*1024
    for y in range(height):
        for x in range(width):
            n=y*width+x
            indices[(y+8)*32+x+8]=(raw[n//2]>>(4*(n%2)))&15
    face=apply_indexed_icon(catalog,player_id,indices,pal)
    return {'player_id':player_id,'face':face,'icon_from_head':True}


def _put_palette(rom,key,palette):
    base='data_iz/spr/char/pph'
    header=bytearray(rom.getFileByName(base+'.pkh'))
    body=bytes(rom.getFileByName(base+'.pkb'))
    count=struct.unpack_from('<H',header,22)[0]
    values={struct.unpack_from('<I',header,48+i*4)[0]:body[i*32:(i+1)*32] for i in range(count)}
    values[key]=palette
    out=bytearray(header[:48]);data=bytearray()
    for number,colors in sorted(values.items()):
        out+=struct.pack('<I',number);data+=colors
    out+=b'\xff'*4;out+=b'\xff'*(-len(out)%16)
    if len(out)>0xffff:raise ValueError('Table des palettes trop grande.')
    struct.pack_into('<H',out,16,len(out))
    struct.pack_into('<H',out,22,len(values))
    rom.setFileByName(base+'.pkh',out);rom.setFileByName(base+'.pkb',data)


def apply_palette_choice(catalog,player_id,shape,palette_source,colors=None):
    """Reuse an existing animated head shape; optionally create a private palette."""
    rom=catalog.rom
    unit_name='data_iz/logic/fr/unitbase.dat'
    unit=bytearray(rom.getFileByName(unit_name))
    index=next((i for i in range(len(unit)//96) if struct.unpack_from('<H',unit,i*96+0x42)[0]==player_id),None)
    if index is None:raise ValueError(f'Joueur {player_id} absent de la ROM.')
    if not any(shape*100+suffix in catalog.entries(BASE) for suffix in (0,50)):
        raise ValueError(f'Coiffure 2D {shape} introuvable.')
    raw=_get_palette(rom,palette_source)
    if raw is None:raise ValueError(f'Palette 2D {palette_source} introuvable.')
    palette_key=palette_source
    if colors is not None:
        if len(colors)!=15:raise ValueError('La palette personnalisée doit contenir 15 couleurs.')
        packed_colors=[]
        for value in colors:
            if not isinstance(value,str) or len(value)!=7 or value[0]!='#':
                raise ValueError(f'Couleur invalide : {value!r}.')
            try:r,g,b=(int(value[i:i+2],16) for i in (1,3,5))
            except ValueError as exc:raise ValueError(f'Couleur invalide : {value!r}.') from exc
            packed_colors.append(((r*31+127)//255)|(((g*31+127)//255)<<5)|(((b*31+127)//255)<<10))
        used={struct.unpack_from('<H',unit,i*96+0x4a)[0] for i in range(len(unit)//96)}
        used.update(struct.unpack_from('<I',rom.getFileByName('data_iz/spr/char/pph.pkh'),48+i*4)[0]
                    for i in range(struct.unpack_from('<H',rom.getFileByName('data_iz/spr/char/pph.pkh'),22)[0]))
        palette_key=next(i for i in range(3000,65536) if i not in used)
        _put_palette(rom,palette_key,raw[:2]+struct.pack('<15H',*packed_colors))
    struct.pack_into('<HH',unit,index*96+0x48,shape,palette_key)
    rom.setFileByName(unit_name,unit)
    return {'player_id':player_id,'sprite_shape':shape,'palette':palette_key,'private_palette':colors is not None}


def apply(catalog,player_id,atlas_path):
    offset,old_sprite,_,key,data,_=_source(catalog,player_id)
    frames=_frames(data)
    cell,columns,rows=_layout(frames)
    with Image.open(atlas_path) as source:
        if source.format!='PNG' or source.size!=(cell*columns,cell*rows):
            raise ValueError(f'Atlas PNG {cell*columns}×{cell*rows} requis pour ce modèle ({len(frames)} images).')
        atlas=source.convert('RGBA')
    indices,palette=_indexed(atlas)
    tile=bytearray()
    result=bytearray(data[:struct.unpack_from('<I',data,12)[0]])
    for index,(start,w,h,_) in enumerate(frames):
        x0=(index%columns)*cell;y0=(index//columns)*cell
        for y in range(cell):
            for x in range(cell):
                if (x>=w or y>=h) and atlas.getpixel((x0+x,y0+y))[3]>=128:
                    raise ValueError(f'Image {index}: dessin hors du cadre {w}×{h} de la frame native.')
        struct.pack_into('<I',result,start+24,len(tile))
        frame=[indices[(y0+y)*atlas.width+x0+x] for y in range(h) for x in range(w)]
        tile.extend(frame[i]|(frame[i+1]<<4) for i in range(0,len(frame),2))
    result+=tile
    struct.pack_into('<I',result,16,len(tile))
    struct.pack_into('<I',result,20,len(result)-0x20)
    unit_name='data_iz/logic/fr/unitbase.dat'
    unit=bytearray(catalog.rom.getFileByName(unit_name))
    occupied={struct.unpack_from('<H',unit,i*96+0x48)[0] for i in range(len(unit)//96)}
    occupied.update(k//100 for k in catalog.entries(BASE))
    sprite=next(i for i in range(3000,65536) if i not in occupied)
    new_key=sprite*100+key%100
    entries=dict(catalog.entries(BASE))
    entries[new_key]=packed(bytes(result),entries[key])
    write_entries(catalog.rom,BASE,entries)
    _put_palette(catalog.rom,sprite,palette)
    struct.pack_into('<HH',unit,offset+0x48,sprite,sprite)
    catalog.rom.setFileByName(unit_name,unit)
    catalog.cache.clear()
    return {'player_id':player_id,'old_sprite':old_sprite,'new_sprite':sprite,'frames':len(frames)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--character',type=int,required=True)
    parser.add_argument('--export',type=Path)
    parser.add_argument('--atlas',type=Path)
    parser.add_argument('--shape',type=int)
    parser.add_argument('--palette-source',type=int)
    parser.add_argument('--colors',help='15 hexadecimal colors separated by commas')
    parser.add_argument('--sync-icon',action='store_true',help='Use the final head sprite for the list/recruitment icon')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    catalog=CharacterAssets(args.input)
    if args.export:
        print(json.dumps(export_atlas(catalog,args.character,args.export),ensure_ascii=False))
    elif args.output and (args.atlas or args.shape is not None or args.sync_icon):
        if args.output.resolve()==(ROOT/'rom/original/jeu.nds').resolve():raise ValueError('La ROM originale ne doit pas être écrasée.')
        if args.atlas:
            report=apply(catalog,args.character,args.atlas)
        elif args.shape is not None:
            if args.palette_source is None:parser.error('--palette-source requis avec --shape.')
            colors=args.colors.split(',') if args.colors else None
            report=apply_palette_choice(catalog,args.character,args.shape,args.palette_source,colors)
        else:
            report={'player_id':args.character}
        if args.sync_icon:
            report.update(sync_icon_from_head(catalog,args.character))
        temporary=args.output.with_suffix('.importing.nds')
        try:catalog.rom.saveToFile(str(temporary));temporary.replace(args.output)
        finally:temporary.unlink(missing_ok=True)
        print(json.dumps(report,ensure_ascii=False))
    else:parser.error('Choisir --export, --atlas, --shape ou --sync-icon avec --output.')


if __name__=='__main__':main()

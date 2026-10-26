"""Import a custom 64x64 portrait and/or 32x32 list icon for one player."""
import argparse
import json
import struct
from pathlib import Path

import ndspy.lz10
from PIL import Image

from character_assets import CharacterAssets
from character_face_id import choose_private_face_id
from separate_custom_map import packed, write_entries

ROOT = Path(__file__).resolve().parents[1]


def _image(path, size):
    with Image.open(path) as source:
        image = source.convert('RGBA')
    if image.size != size:
        raise ValueError(f'{path}: image {size[0]}×{size[1]} requise (reçu {image.width}×{image.height}).')
    return image


def _indexed(image):
    pixels = list(image.get_flattened_data())
    # Keep an already prepared palette intact. In particular, the colors the
    # user accepted in the preparation dialog must not be quantized again.
    visible = list(dict.fromkeys(pixel[:3] for pixel in pixels if pixel[3] >= 128))
    if len(visible) <= 15:
        words = [0]
        for r, g, b in visible:
            words.append(((r*31+127)//255) | (((g*31+127)//255)<<5) | (((b*31+127)//255)<<10))
        lookup = {color: index+1 for index, color in enumerate(visible)}
        indices = [0 if pixel[3] < 128 else lookup[pixel[:3]] for pixel in pixels]
        return indices, struct.pack('<16H', *(words + [0]*(16-len(words))))
    # Reserve palette index 0 for transparency. Quantize the opaque colors in
    # RGB so Pillow never assigns transparency to a visible palette entry.
    rgb = Image.new('RGB', image.size)
    rgb.putdata([pixel[:3] for pixel in pixels])
    opaque = rgb.quantize(colors=15, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    entries = opaque.getpalette()[:45]
    palette = [0]
    for i in range(15):
        r, g, b = (entries[3*i:3*i+3] + [0, 0, 0])[:3]
        palette.append(((r*31+127)//255) | (((g*31+127)//255)<<5) | (((b*31+127)//255)<<10))
    indices = [0 if pixel[3] < 128 else opaque.getpixel((n%image.width,n//image.width))+1
               for n,pixel in enumerate(pixels)]
    return indices, struct.pack('<16H', *palette)


def encode_portrait(image, template):
    if len(template) < 0x8e0:
        raise ValueError('Modèle de portrait 64×64 incomplet.')
    indices, palette = _indexed(image)
    result = bytearray(template)
    result[0x40:0x60] = palette
    tiles = bytearray(0x800)
    for ty in range(8):
        for tx in range(8):
            for py in range(8):
                for px in range(0, 8, 2):
                    x, y = tx*8+px, ty*8+py
                    tiles[((ty*8+tx)*64+py*8+px)//2] = indices[y*64+x] | (indices[y*64+x+1]<<4)
    result[0xe0:0x8e0] = tiles
    return bytes(result)


def encode_icon(image, template):
    if len(template) < 0x250:
        raise ValueError('Modèle d’icône 32×32 incomplet.')
    kind, offset, size, pal_offset, pal_size = struct.unpack_from('<5I', template)
    if (kind, size, pal_size) != (3, 512, 32):
        raise ValueError('Format d’icône inconnu.')
    indices, palette = _indexed(image)
    result = bytearray(template)
    result[pal_offset:pal_offset+32] = palette
    for n in range(0, 1024, 2):
        result[offset+n//2] = indices[n] | (indices[n+1]<<4)
    return bytes(result)


def encode_indexed_icon(indices, palette, template):
    """Keep native sprite palette indices when producing a list icon."""
    if len(indices)!=1024 or len(palette)!=32 or any(not 0<=value<=15 for value in indices):
        raise ValueError('Icône indexée 32×32 / palette 16 couleurs requise.')
    kind,offset,size,pal_offset,pal_size=struct.unpack_from('<5I',template)
    if (kind,size,pal_size)!=(3,512,32):
        raise ValueError('Format d’icône inconnu.')
    result=bytearray(template)
    result[pal_offset:pal_offset+32]=palette
    result[offset:offset+512]=bytes(indices[i]|(indices[i+1]<<4) for i in range(0,1024,2))
    return bytes(result)


def _put_icon(rom, face, decoded):
    base = 'data_iz/pic3d/ih'
    header = bytearray(rom.getFileByName(base+'.pkh'))
    body = bytes(rom.getFileByName(base+'.pkb'))
    count = struct.unpack_from('<H', header, 22)[0]
    stride = struct.unpack_from('<I', header, 28)[0]
    records = {struct.unpack_from('<I', header, 48+i*8)[0]:
               (struct.unpack_from('<I', header, 52+i*8)[0], bytes(body[i*stride:(i+1)*stride]))
               for i in range(count)}
    compressed = bytes(ndspy.lz10.compress(decoded))
    if len(compressed) > stride:
        raise ValueError(f'Icône trop complexe pour le format DS ({len(compressed)} > {stride} octets compressés).')
    records[face] = (len(compressed), compressed.ljust(stride, b'\0'))
    out = bytearray(header[:48])
    data = bytearray()
    for key, (size, raw) in sorted(records.items()):
        out += struct.pack('<II', key, size)
        data += raw
    out += b'\xff'*4
    out += b'\xff'*(-len(out)%16)
    struct.pack_into('<H', out, 22, len(records))
    struct.pack_into('<H', out, 16, len(out))  # Preserve format flags in upper halfword.
    rom.setFileByName(base+'.pkh', out)
    rom.setFileByName(base+'.pkb', data)


def _ensure_private_face(catalog, player_id):
    """Give this player private face resources before editing an icon or portrait."""
    rom = catalog.rom
    unit_name = 'data_iz/logic/fr/unitbase.dat'
    unit = bytearray(rom.getFileByName(unit_name))
    index = next((i for i in range(len(unit)//96) if struct.unpack_from('<H',unit,i*96+0x42)[0]==player_id), None)
    if index is None:
        raise ValueError(f'Joueur {player_id} absent de la ROM.')
    offset = index*96
    old_face = struct.unpack_from('<H',unit,offset+0x44)[0]
    face = old_face
    # Blender import already assigned a private face. Otherwise allocate one
    # and clone all four 3D parts so the new ID stays visually complete.
    if old_face < 3000 and not (old_face == player_id and player_id >= 2931):
        face = choose_private_face_id(catalog, player_id)
        for bank in ('pbf','psf','pbh','psh'):
            base = 'data_iz/model/char/'+bank
            entries = dict(catalog.entries(base))
            if old_face*100 in entries:
                entries[face*100] = entries[old_face*100]
                write_entries(rom,base,entries)
        for bank in ('fac','fab'):
            base = 'data_iz/face2d/'+bank
            entries = dict(catalog.entries(base))
            entries.update({face*100+k%100:raw for k,raw in entries.items() if k//100==old_face})
            write_entries(rom,base,entries)
        from character_model_import import clone_icon
        clone_icon(rom,old_face,face)
        struct.pack_into('<H',unit,offset+0x44,face)
        rom.setFileByName(unit_name,unit)
        catalog.cache.clear()
    return face


def apply_icon_image(catalog, player_id, image):
    """Import an in-memory 32×32 icon without altering another player's face."""
    if image.size != (32,32):
        raise ValueError('Icône 32×32 requise.')
    face=_ensure_private_face(catalog,player_id)
    source=catalog.icon_raw(face)
    if source is None:
        raise ValueError('Icône modèle introuvable pour cet identifiant.')
    _put_icon(catalog.rom,face,encode_icon(image.convert('RGBA'),source))
    return face


def apply_indexed_icon(catalog,player_id,indices,palette):
    face=_ensure_private_face(catalog,player_id)
    source=catalog.icon_raw(face)
    if source is None:
        raise ValueError('Icône modèle introuvable pour cet identifiant.')
    _put_icon(catalog.rom,face,encode_indexed_icon(indices,palette,source))
    return face


def apply(catalog, player_id, portrait=None, icon=None):
    if not portrait and not icon:
        raise ValueError('Choisis un portrait ou une icône PNG.')
    rom=catalog.rom
    face=_ensure_private_face(catalog,player_id)
    if portrait:
        base = 'data_iz/face2d/fac'
        entries = dict(catalog.entries(base))
        key = face*100
        if key not in entries:
            raise ValueError('Portrait modèle introuvable pour cet identifiant.')
        entries[key] = packed(encode_portrait(_image(portrait,(64,64)),catalog.block(base,key)),entries[key])
        write_entries(rom,base,entries)
        catalog.cache.clear()
    if icon:
        apply_icon_image(catalog,player_id,_image(icon,(32,32)))
    return {'player_id':player_id,'face':face,'portrait':bool(portrait),'icon':bool(icon)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--character',type=int,required=True)
    parser.add_argument('--portrait',type=Path)
    parser.add_argument('--icon',type=Path)
    args = parser.parse_args()
    if args.output.resolve() == (ROOT/'rom/original/jeu.nds').resolve():
        raise ValueError('La ROM originale ne doit pas être écrasée.')
    catalog = CharacterAssets(args.input)
    report = apply(catalog,args.character,args.portrait,args.icon)
    temporary = args.output.with_suffix('.importing.nds')
    try:
        catalog.rom.saveToFile(str(temporary))
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps(report,ensure_ascii=False))


if __name__ == '__main__':
    main()

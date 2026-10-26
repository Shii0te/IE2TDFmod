"""Choose a private face ID that also works in player-list lookups."""

import struct


def choose_private_face_id(catalog, player_id):
    """Prefer the player's ID when no existing character or asset owns it."""
    unit = catalog.rom.getFileByName('data_iz/logic/fr/unitbase.dat')
    occupied = {struct.unpack_from('<H', unit, i*96+0x44)[0]
                for i in range(len(unit)//96)}
    for bank in ('pbf', 'psf', 'pbh', 'psh'):
        occupied.update(key//100 for key in catalog.entries('data_iz/model/char/'+bank))
    icon_header = catalog.rom.getFileByName('data_iz/pic3d/ih.pkh')
    icon_count = struct.unpack_from('<H', icon_header, 22)[0]
    occupied.update(struct.unpack_from('<I', icon_header, 48+i*8)[0]
                    for i in range(icon_count))
    occupied.update(key//100 for key in catalog.entries('data_iz/face2d/fac'))
    if 0 < player_id < 65536 and player_id not in occupied:
        return player_id
    return next(value for value in range(3000, 65536) if value not in occupied)


def align_player_face_id(catalog, player_id):
    """Copy a new player's appearance under its player ID for list lookups."""
    from separate_custom_map import write_entries
    from character_model_import import clone_icon

    rom = catalog.rom
    unit_name = 'data_iz/logic/fr/unitbase.dat'
    unit = bytearray(rom.getFileByName(unit_name))
    matches = [i for i in range(len(unit)//96)
               if struct.unpack_from('<H', unit, i*96+0x42)[0] == player_id]
    if len(matches) != 1:
        raise ValueError(f'Joueur {player_id} absent ou présent plusieurs fois.')
    index = matches[0]
    old_face = struct.unpack_from('<H', unit, index*96+0x44)[0]
    old_palette = struct.unpack_from('<H', unit, index*96+0x4a)[0]
    if old_face == player_id and old_palette == player_id:
        return {'player_id': player_id, 'face': old_face, 'changed': False}
    for i in range(len(unit)//96):
        if i != index and struct.unpack_from('<H', unit, i*96+0x44)[0] == player_id:
            raise ValueError(f'Identifiant de visage {player_id} déjà utilisé.')
    banks = [('data_iz/model/char/'+part, old_face*100, player_id*100)
             for part in ('pbf', 'psf', 'pbh', 'psh')]
    banks += [('data_iz/face2d/'+part, None, None) for part in ('fac', 'fab')]
    additions = []
    for base, old_key, new_key in banks if old_face != player_id else []:
        entries = dict(catalog.entries(base))
        if old_key is not None:
            copies = {new_key: entries[old_key]} if old_key in entries else {}
        else:
            copies = {player_id*100+key%100: raw for key, raw in entries.items()
                      if key//100 == old_face}
        if any(key in entries for key in copies):
            raise ValueError(f'Ressource {base} déjà utilisée par {player_id}.')
        additions.append((base, entries, copies))
    if old_face != player_id and (catalog.icon_raw(old_face) is None or catalog.icon_raw(player_id) is not None):
        raise ValueError(f'Icône source absente ou identifiant {player_id} déjà utilisé.')
    palette_base = 'data_iz/spr/char/pph'
    palette_header = rom.getFileByName(palette_base+'.pkh')
    palette_body = rom.getFileByName(palette_base+'.pkb')
    palette_count = struct.unpack_from('<H', palette_header, 22)[0]
    palettes = {struct.unpack_from('<I', palette_header, 48+i*4)[0]:
                bytes(palette_body[i*32:(i+1)*32]) for i in range(palette_count)}
    if old_palette != player_id:
        if old_palette not in palettes or player_id in palettes:
            raise ValueError(f'Palette source absente ou identifiant {player_id} déjà utilisé.')
        for i in range(len(unit)//96):
            if i != index and struct.unpack_from('<H', unit, i*96+0x4a)[0] == player_id:
                raise ValueError(f'Palette {player_id} déjà utilisée par un autre joueur.')
    for base, entries, copies in additions:
        if copies:
            entries.update(copies)
            write_entries(rom, base, entries)
    if old_face != player_id:
        clone_icon(rom, old_face, player_id)
        struct.pack_into('<H', unit, index*96+0x44, player_id)
    if old_palette != player_id:
        from character_sprite_import import _put_palette
        _put_palette(rom, player_id, palettes[old_palette])
        struct.pack_into('<H', unit, index*96+0x4a, player_id)
    rom.setFileByName(unit_name, unit)
    catalog.cache.clear()
    return {'player_id': player_id, 'face': player_id, 'changed': True}


def main():
    import argparse
    import json
    from pathlib import Path
    from character_assets import CharacterAssets

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--character', type=int, required=True)
    args = parser.parse_args()
    if args.output.resolve() == (Path(__file__).resolve().parents[1]/'rom/original/jeu.nds').resolve():
        raise ValueError('La ROM originale ne doit pas être écrasée.')
    catalog = CharacterAssets(args.input)
    report = align_player_face_id(catalog, args.character)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix('.aligning.nds')
    try:
        catalog.rom.saveToFile(str(temporary))
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()

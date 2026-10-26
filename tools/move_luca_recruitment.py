"""Deplace la rencontre de recrutement de Luca Storms dans mr99i04."""
import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from add_map_npc import command, encode_game_text
from fix_test_minimap import EVE, EVET, records
from separate_custom_map import raw_entries, write_entries, plain, packed
from add_map_travel_exit import fields_offset


LUCA_ID = 2931
LUCA_SCENE = 0x015EF3C0 + LUCA_ID
OLD_MAP = b"mr10b05"
NEW_MAP = b"mr99i04"


def patch_scene(data, xyz=(3.5, 0.0, 10.0), direction=180.0):
    out = bytearray(data)
    found_position = found_direction = False
    for rid, off, size, opcode in records(data):
        start=fields_offset(data[off:off+size])
        actor=struct.unpack_from('<I',data,off+start)[0] if data[off+6] else None
        if opcode==0x305A and actor==65551:
            # Le premier argument (variable 65551) contient l'ID du joueur recherche.
            rec = command(rid, 0x305A, [5, 1, 2, 2, 2],
                          [65551, 0, *(round(v * 4096) for v in xyz)], size=size)
            out[off:off + size] = rec
            found_position = True
        elif opcode==0x305C and actor==65551:
            rec = command(rid, 0x305C, [5, 1, 2],
                          [65551, 0, round(direction * 4096)], size=size)
            out[off:off + size] = rec
            found_direction = True
    if not found_position or not found_direction:
        raise ValueError("Placement de la scene de recrutement introuvable")
    return bytes(out)


def patch_scene_direction(data, direction):
    """Change only the recruit's facing, keeping its original map and position."""
    out=bytearray(data)
    found=False
    for rid,off,size,opcode in records(data):
        if opcode!=0x305C or not data[off+6]:
            continue
        start=fields_offset(data[off:off+size])
        if struct.unpack_from('<I',data,off+start)[0]!=65551:
            continue
        out[off:off+size]=command(rid,0x305C,[5,1,2],
                                  [65551,0,round(direction*4096)],size=size)
        found=True
    if not found:
        raise ValueError('Orientation de la scène de recrutement introuvable')
    return bytes(out)


def source_hint_body(source):
    """Return Hillman's already encoded hint from a native recruitment scene."""
    offset=4
    while offset+8<=len(source):
        _,kind,size,_=struct.unpack_from('<HHHH',source,offset)
        if size<8 or offset+size>len(source):break
        body=source[offset+8:offset+size]
        raw=body.split(b'\0')[0]
        if kind==1 and b'%s' in raw and (b'serait' in raw or b'trouve' in raw):
            return body
        offset+=size
    raise ValueError("Indice de Hillman absent de la scène choisie")


def rewrite_evet(original, new_map: bytes = NEW_MAP, hint_text: str = "dans la nouvelle rue près du Pic du Nord.", hint_body=None):
    """Change la carte ressource et les deux indications donnees par Hillman."""
    if hint_body is None:
        replacement = encode_game_text(
            "D'après ce qu'on m'a dit, %s serait\n" + hint_text) + b"\0"
        replacement += bytes((-len(replacement)) % 4)
    else:
        replacement=hint_body
    out = bytearray(4)
    offset = 4
    changed_map = changed_hint = 0
    while offset + 8 <= len(original):
        rid, kind, size, number = struct.unpack_from("<HHHH", original, offset)
        if size < 8 or offset + size > len(original):
            raise ValueError("EVET de joueur invalide")
        body = original[offset + 8:offset + size]
        raw = body.split(b"\0")[0]
        if kind == 2 and raw.startswith(b"mr") and len(raw) == 7:
            body = new_map + b"\0"
            body += bytes((-len(body)) % 4)
            changed_map += 1
        elif kind == 1 and b"%s" in raw and (b"serait" in raw or b"trouve" in raw):
            body = replacement
            changed_hint += 1
        out.extend(struct.pack("<HHHH", rid, kind, 8 + len(body), number))
        out.extend(body)
        offset += size
    if offset != len(original) or changed_map < 1 or changed_hint < 1:
        raise ValueError(
            f"References attendues absentes : carte={changed_map}, indications={changed_hint}")
    struct.pack_into("<I", out, 0, len(out) - 4)
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("rom/build/test_ma_map_separee_textures.nds"))
    parser.add_argument("--output", type=Path,
                        default=Path("rom/build/test_luca_rue.nds"))
    parser.add_argument("--player-id", type=int, default=LUCA_ID)
    parser.add_argument("--new-map", default="mr99i04")
    parser.add_argument("--hint", default="dans la nouvelle rue près du Pic du Nord.")
    parser.add_argument("--hint-source-scene",type=int,
                        help="Copier l'indice de Hillman déjà encodé d'une scène du jeu.")
    # Cote gauche de la rue; le PNJ de test reste a droite en x=+3.5.
    parser.add_argument("--x", type=float, default=-3.5)
    parser.add_argument("--y", type=float, default=0.0)
    parser.add_argument("--z", type=float, default=10.0)
    parser.add_argument("--direction", type=float, default=180.0)
    parser.add_argument("--direction-only",action="store_true")
    args = parser.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    eve = raw_entries(rom, EVE)
    evet = raw_entries(rom, EVET)
    scene_key = 0x015EF3C0 + args.player_id
    if scene_key not in eve or scene_key not in evet:
        parser.error(f"La scene du joueur {args.player_id} ({scene_key:#x}) est absente de cette ROM")
    scene = plain(eve[scene_key])
    texts = plain(evet[scene_key])
    new_map_b = args.new_map.encode("ascii")
    updated_scene = (patch_scene_direction(scene,args.direction) if args.direction_only
                     else patch_scene(scene, (args.x, args.y, args.z), args.direction))
    if args.direction_only:
        eve[scene_key] = packed(updated_scene, eve[scene_key])
        write_entries(rom, EVE, eve)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        rom.saveToFile(str(args.output))
        print(f"Joueur {args.player_id} : orientation {args.direction:g}° (lieu conservé).")
        return
    source_hint=None
    if args.hint_source_scene is not None:
        source_key=0x015EF3C0+args.hint_source_scene
        if source_key not in evet:
            parser.error(f"Scène d'indice {args.hint_source_scene} absente de cette ROM")
        source_hint=source_hint_body(plain(evet[source_key]))
    updated_texts = rewrite_evet(texts, new_map_b, args.hint, source_hint)
    eve[scene_key] = packed(updated_scene, eve[scene_key])
    evet[scene_key] = packed(updated_texts, evet[scene_key])
    write_entries(rom, EVE, eve)
    write_entries(rom, EVET, evet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Joueur {args.player_id} : recrutable sur {args.new_map} a ({args.x}, {args.y}, {args.z}), angle {args.direction}")
    print("Defi et logique de recrutement conserves.")


if __name__ == "__main__":
    main()

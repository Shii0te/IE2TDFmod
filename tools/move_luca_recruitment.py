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


LUCA_ID = 2931
LUCA_SCENE = 0x015EF3C0 + LUCA_ID
OLD_MAP = b"mr10b05"
NEW_MAP = b"mr99i04"


def patch_scene(data, xyz=(3.5, 0.0, 10.0), direction=180.0):
    out = bytearray(data)
    found_position = found_direction = False
    for rid, off, size, opcode in records(data):
        if rid == 347:
            if opcode != 0x305A:
                raise ValueError("Commande de position de Luca inattendue")
            # Le premier argument (variable 65551) contient l'ID du joueur recherche.
            rec = command(rid, 0x305A, [5, 1, 2, 2, 2],
                          [65551, 0, *(round(v * 4096) for v in xyz)], size=size)
            out[off:off + size] = rec
            found_position = True
        elif rid == 348:
            if opcode != 0x305C:
                raise ValueError("Commande de rotation de Luca inattendue")
            rec = command(rid, 0x305C, [5, 1, 2],
                          [65551, 0, round(direction * 4096)], size=size)
            out[off:off + size] = rec
            found_direction = True
    if not found_position or not found_direction:
        raise ValueError("Placement de la scene de recrutement introuvable")
    return bytes(out)


def rewrite_evet(original):
    """Change la carte ressource et les deux indications donnees par Hillman."""
    location = "dans la nouvelle rue près du Pic du Nord."
    replacement = encode_game_text(
        "D'après ce qu'on m'a dit, %s serait\n" + location) + b"\0"
    replacement += bytes((-len(replacement)) % 4)
    out = bytearray(4)
    offset = 4
    changed_map = changed_hint = 0
    while offset + 8 <= len(original):
        rid, kind, size, number = struct.unpack_from("<HHHH", original, offset)
        if size < 8 or offset + size > len(original):
            raise ValueError("EVET de Luca invalide")
        body = original[offset + 8:offset + size]
        raw = body.split(b"\0")[0]
        if kind == 2 and raw == OLD_MAP:
            body = NEW_MAP + b"\0" + bytes(len(body) - len(NEW_MAP) - 1)
            changed_map += 1
        elif kind == 1 and b"dans la vall" in raw and b"%s" in raw:
            body = replacement
            changed_hint += 1
        out.extend(struct.pack("<HHHH", rid, kind, 8 + len(body), number))
        out.extend(body)
        offset += size
    if offset != len(original) or changed_map != 1 or changed_hint != 2:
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
    # Cote gauche de la rue; le PNJ de test reste a droite en x=+3.5.
    parser.add_argument("--x", type=float, default=-3.5)
    parser.add_argument("--y", type=float, default=0.0)
    parser.add_argument("--z", type=float, default=10.0)
    parser.add_argument("--direction", type=float, default=180.0)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("La sortie doit etre differente de l'entree")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    eve = raw_entries(rom, EVE)
    evet = raw_entries(rom, EVET)
    if LUCA_SCENE not in eve or LUCA_SCENE not in evet:
        parser.error("La scene de Luca est absente de cette ROM")
    scene = plain(eve[LUCA_SCENE])
    texts = plain(evet[LUCA_SCENE])
    if NEW_MAP in texts:
        parser.error("La scene de Luca pointe deja vers la nouvelle rue")
    updated_scene = patch_scene(scene, (args.x, args.y, args.z), args.direction)
    updated_texts = rewrite_evet(texts)
    eve[LUCA_SCENE] = packed(updated_scene, eve[LUCA_SCENE])
    evet[LUCA_SCENE] = packed(updated_texts, evet[LUCA_SCENE])
    write_entries(rom, EVE, eve)
    write_entries(rom, EVET, evet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Luca : {NEW_MAP.decode()} a ({args.x}, {args.y}, {args.z}), angle {args.direction}")
    print("Defi et logique de recrutement conserves.")


if __name__ == "__main__":
    main()

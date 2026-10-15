"""Active les defis aleatoires de la gare dans la rue mr99i04."""
import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from add_map_npc import command
from fix_test_minimap import EVE, EVET, records
from separate_custom_map import raw_entries, write_entries, plain, packed


AREA_SCRIPT = 25042701
STATION_ENCOUNTER_PROFILE = 5
ORIGINAL_ROM = Path("rom/original/jeu.nds")


def patch_encounters(data):
    expected = {
        22: (0x4064, STATION_ENCOUNTER_PROFILE),
        23: (0x4065, 1),
        34: (0x4064, STATION_ENCOUNTER_PROFILE),
        35: (0x4065, 1),
        42: (0x407D, 1),
    }
    out = bytearray(data)
    seen = set()
    for rid, off, size, opcode in records(data):
        if rid not in expected:
            continue
        wanted_opcode, value = expected[rid]
        if opcode != wanted_opcode:
            raise ValueError(f"Commande inattendue pour l'enregistrement {rid}")
        out[off:off + size] = command(rid, opcode, [1], [value], size=size)
        seen.add(rid)
    if seen != set(expected):
        raise ValueError(f"Reglages de rencontre incomplets : {sorted(seen)}")
    return bytes(out)


def build_area_texts(template):
    """Reconstruit proprement l'EVET de zone et son nom affiché."""
    out = bytearray(4)
    offset = 4
    changed_minimap = changed_label = 0
    while offset + 8 <= len(template):
        rid, kind, size, number = struct.unpack_from("<HHHH", template, offset)
        if size < 8 or offset + size > len(template):
            raise ValueError("EVET original de la caravane invalide")
        body = template[offset + 8:offset + size]
        if rid == 13 and kind == 2:
            raw = b"mr99i04_mn\0"
            body = raw + bytes((-len(raw)) % 4)
            changed_minimap += 1
        elif rid == 13 and kind == 3:
            raw = b"Nouvelle rue\0"
            body = raw + bytes((-len(raw)) % 4)
            changed_label += 1
        out.extend(struct.pack("<HHHH", rid, kind, 8 + len(body), number))
        out.extend(body)
        offset += size
    if offset != len(template) or changed_minimap != 1 or changed_label != 1:
        raise ValueError("Textes de zone attendus introuvables")
    struct.pack_into("<I", out, 0, len(out) - 4)
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("rom/build/test_luca_rue.nds"))
    parser.add_argument("--output", type=Path,
                        default=Path("rom/build/test_luca_rue_defis.nds"))
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("La sortie doit etre differente de l'entree")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    original = ndspy.rom.NintendoDSRom.fromFile(str(ORIGINAL_ROM))
    eve = raw_entries(rom, EVE)
    evet = raw_entries(rom, EVET)
    original_evet = raw_entries(original, EVET)
    if AREA_SCRIPT not in eve:
        parser.error("Le script de la nouvelle rue est absent")
    updated = patch_encounters(plain(eve[AREA_SCRIPT]))
    # Le modele original 25042700 fournit une table EVET structurellement saine.
    texts = build_area_texts(plain(original_evet[25042700]))
    eve[AREA_SCRIPT] = packed(updated, eve[AREA_SCRIPT])
    evet[AREA_SCRIPT] = packed(texts, evet[AREA_SCRIPT])
    write_entries(rom, EVE, eve)
    write_entries(rom, EVET, evet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Rue : profil de rencontres urbaines {STATION_ENCOUNTER_PROFILE}, defis actives")


if __name__ == "__main__":
    main()

"""Active les defis aleatoires de la gare dans la rue mr99i04."""
import os
import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from add_map_npc import command
from ie2_text import encode_ie2_text
from fix_test_minimap import EVE, EVET, records
from separate_custom_map import raw_entries, write_entries, plain, packed


AREA_SCRIPT = 25042701
STATION_ENCOUNTER_PROFILE = 5
ORIGINAL_ROM = Path(os.environ.get("IE2_BUILD_SOURCE","rom/original/jeu.nds"))


def patch_encounters(data, profile=STATION_ENCOUNTER_PROFILE):
    expected = {
        22: (0x4064, profile),
        23: (0x4065, 1),
        34: (0x4064, profile),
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


def build_area_texts(template, map_name="mr99i04", title="Nouvelle rue"):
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
            raw = f"{map_name}_mn\0".encode("ascii")
            body = raw + bytes((-len(raw)) % 4)
            changed_minimap += 1
        elif rid == 13 and kind == 3:
            raw = encode_ie2_text(title) + b"\0"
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
    parser.add_argument("--area-a", type=int, default=2701)
    parser.add_argument("--map-name", default="mr99i04")
    parser.add_argument("--title", default="Nouvelle rue")
    parser.add_argument("--profile", type=int, default=STATION_ENCOUNTER_PROFILE)
    args = parser.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    original = ndspy.rom.NintendoDSRom.fromFile(str(ORIGINAL_ROM))
    eve = raw_entries(rom, EVE)
    evet = raw_entries(rom, EVET)
    original_evet = raw_entries(original, EVET)
    area_script = 25040000 + args.area_a
    if area_script not in eve:
        parser.error(f"Le script de la zone {area_script} est absent")
    updated = patch_encounters(plain(eve[area_script]), args.profile)
    # Le modele original 25042700 fournit une table EVET structurellement saine.
    texts = build_area_texts(plain(original_evet[25042700]), args.map_name, args.title)
    eve[area_script] = packed(updated, eve[area_script])
    evet[area_script] = packed(texts, evet[area_script])
    write_entries(rom, EVE, eve)
    write_entries(rom, EVET, evet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Map {args.map_name} (A={args.area_a}) : profil de rencontres {args.profile}, defis actives")


if __name__ == "__main__":
    main()

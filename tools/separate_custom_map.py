"""Separe la rue personnalisee de l'interieur de la caravane.

La ROM de travail avait reutilise mr99i03, qui est en realite la caravane.
Ce correctif transfere la rue vers mr99i04/A=2701, restaure mr99i03 depuis la
ROM originale et redirige uniquement la porte 8 de mr10b05 vers la nouvelle map.
"""
import argparse
import re
import struct
import sys
from pathlib import Path

import ndspy.lz10
import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from fix_test_minimap import EVE, EVET, block, patch_caravan_crew
import mapmod


ORIGINAL = Path("rom/original/jeu.nds")
SOURCE_MAP = "mr99i03"
DEST_MAP = "mr99i04"
SOURCE_A = 2700
DEST_A = 2701
MAPIDX = "data_iz/logic/mapidx.dat"
MAP_ARCHIVES = {
    "nsbmd": "data_iz/model/obj/fr/mr_nsbmd",
    "nsbtx": "data_iz/model/obj/fr/mr_nsbtx",
    "bcd": "data_iz/model/obj/fr/mr_bcd",
    "mbld": "data_iz/script/fr/mr_mbld",
    "mdjd": "data_iz/script/fr/mr_mdjd",
    "map2d": "data_iz/map2d/fr/map2d",
    "mrobj": "data_iz/script/mrobj",
}


def raw_entries(rom, base):
    header = rom.getFileByName(base + ".pkh")
    body = rom.getFileByName(base + ".pkb")
    return {key: bytes(body[off:off + size])
            for key, off, size in mapmod.read_entries(header)}


def write_entries(rom, base, entries):
    """Reconstruit aussi le PKB afin d'eliminer les anciens blocs orphelins."""
    old_header = rom.getFileByName(base + ".pkh")
    header = bytearray(old_header[:0x30])
    body = bytearray()
    index = []
    for key in sorted(entries):
        body.extend(bytes((-len(body)) % 16))
        offset = len(body)
        raw = entries[key]
        body.extend(raw)
        index.append((key, offset, len(raw)))
    header.extend(b"".join(struct.pack("<III", *row) for row in index))
    header.extend(b"\xff" * 4)
    header.extend(b"\xff" * ((-len(header)) % 16))
    struct.pack_into("<I", header, 0x10, len(header))
    struct.pack_into("<H", header, 0x16, len(index))
    rom.setFileByName(base + ".pkh", header)
    rom.setFileByName(base + ".pkb", body)


def plain(raw):
    return bytes(ndspy.lz10.decompress(raw)) if raw[:1] == b"\x10" else raw


def packed(data, like=None):
    if like is None or like[:1] == b"\x10":
        result = bytes(ndspy.lz10.compress(data))
        assert bytes(ndspy.lz10.decompress(result)) == data
        return result
    return data


def keys_for(kind, map_name, entries):
    key = mapmod.map_key(map_name)
    if kind == "nsbmd":
        base = (36 * key + 22) * 100
        return [base + n for n in range(1, 100) if base + n in entries]
    archive_key = 36 * key + 10 if kind == "bcd" else key
    return [archive_key] if archive_key in entries else []


def mapped_key(kind, old_key, source_name, dest_name):
    source = mapmod.map_key(source_name)
    dest = mapmod.map_key(dest_name)
    if kind == "nsbmd":
        number = old_key - (36 * source + 22) * 100
        return (36 * dest + 22) * 100 + number
    return 36 * dest + 10 if kind == "bcd" else dest


def transfer_map(current, original, dest_map=DEST_MAP):
    for kind, base in MAP_ARCHIVES.items():
        entries = raw_entries(current, base)
        originals = raw_entries(original, base)
        source_keys = keys_for(kind, SOURCE_MAP, entries)
        if kind != "mrobj" and not source_keys:
            raise ValueError(f"Ressource personnalisee absente : {base}")
        custom = {mapped_key(kind, key, SOURCE_MAP, dest_map): entries[key]
                  for key in source_keys}
        for key in keys_for(kind, dest_map, entries):
            del entries[key]
        # La caravane retrouve exactement ses ressources originales.
        for key in keys_for(kind, SOURCE_MAP, entries):
            del entries[key]
        for key in keys_for(kind, SOURCE_MAP, originals):
            entries[key] = originals[key]
        entries.update(custom)

        # Les scripts de la copie doivent demander les ressources du nouveau nom.
        if kind in ("mbld", "mdjd") and custom:
            dest_key = next(iter(custom))
            data = plain(entries[dest_key])
            changed = data.count(SOURCE_MAP.encode())
            data = data.replace(SOURCE_MAP.encode(), dest_map.encode())
            if not changed:
                raise ValueError(f"Nom interne absent du {kind} personnalise")
            entries[dest_key] = packed(data, entries[dest_key])
        write_entries(current, base, entries)


def add_mapidx(current, dest_map=DEST_MAP, dest_a=DEST_A):
    data = bytearray(current.getFileByName(MAPIDX))
    rows = [bytes(data[o:o + 12]) for o in range(0, len(data), 12)]
    names = [row[:8].split(b"\0")[0] for row in rows]
    source_row = rows[names.index(SOURCE_MAP.encode())]
    _, source_b = struct.unpack_from("<HH", source_row, 8)
    if dest_map.encode() in names:
        position = names.index(dest_map.encode())
    else:
        position = names.index(b"")
    rows[position] = dest_map.encode().ljust(8, b"\0") + struct.pack("<HH", dest_a, source_b)
    current.setFileByName(MAPIDX, b"".join(rows))


def transfer_area_scripts(current, original, dest_map=DEST_MAP, dest_a=DEST_A, title="Nouvelle rue"):
    eve = raw_entries(current, EVE)
    evet = raw_entries(current, EVET)
    orig_eve = raw_entries(original, EVE)
    orig_evet = raw_entries(original, EVET)
    old_init, new_init = 25040000 + SOURCE_A, 25040000 + dest_a
    old_npcs, new_npcs = 25020000 + SOURCE_A, 25020000 + dest_a

    # Copie les reglages valides de la rue, avec le nouveau nom de minimap.
    eve[new_init] = eve[old_init]
    title_b = title.encode("ascii", errors="ignore")[:16].ljust(16, b" ")
    init_texts = plain(evet[old_init]).replace(
        (SOURCE_MAP + "_mn").encode(), (dest_map + "_mn").encode()).replace(
        b"Caravane Inazuma", title_b)
    evet[new_init] = packed(init_texts, evet[old_init])
    if old_npcs in eve:
        eve[new_npcs] = eve[old_npcs]
        evet[new_npcs] = evet[old_npcs]
        del eve[old_npcs]
        del evet[old_npcs]
    elif new_npcs not in eve:
        # Creer un NPCSet vide pour que la map soit prete a recevoir des PNJ
        template = block(original, EVE, 25021550)
        from add_map_npc import command
        out = bytearray(template)
        for rid, off, size, op in mapmod_records_fallback(template):
            if rid not in (1, 2, 39):
                out[off:off + size] = command(rid, 0x3070, [], [], size=size)
        eve[new_npcs] = packed(bytes(out))
        evet[new_npcs] = packed(bytes(4))

    # La caravane n'avait aucun NPCSet propre et retrouve son MapSetting original.
    eve[old_init] = orig_eve[old_init]
    evet[old_init] = orig_evet[old_init]

    # Annule uniquement les neutralisations des trois occupants de la caravane.
    restored = 0
    marker = "キャラバン".encode("cp932")
    for key in sorted(set(orig_eve) & set(orig_evet) & set(eve)):
        original_texts = plain(orig_evet[key])
        if marker not in original_texts:
            continue
        original_script = plain(orig_eve[key])
        patched, ids = patch_caravan_crew(original_script, original_texts)
        if not ids:
            continue
        current_script = plain(eve[key])
        if current_script == patched:
            eve[key] = orig_eve[key]
            restored += len(ids)
        elif current_script != original_script:
            raise ValueError(f"Script {key} modifie autrement pendant la restauration")

    write_entries(current, EVE, eve)
    write_entries(current, EVET, evet)
    return restored


def mapmod_records_fallback(data):
    from fix_test_minimap import records
    return records(data)


def copy_area_sprites(current, dest_a=DEST_A):
    for base in ("data_iz/spr/char/pch", "data_iz/spr/char/pcb"):
        entries = raw_entries(current, base)
        if SOURCE_A in entries and dest_a not in entries:
            entries[dest_a] = entries[SOURCE_A]
            write_entries(current, base, entries)


def redirect_north_peak(current, dest_map=DEST_MAP):
    base = MAP_ARCHIVES["mbld"]
    entries = raw_entries(current, base)
    key = mapmod.map_key("mr10b05")
    data = plain(entries[key])
    count = data.count(SOURCE_MAP.encode())
    if count == 1:
        data = data.replace(SOURCE_MAP.encode(), dest_map.encode())
        entries[key] = packed(data, entries[key])
        write_entries(current, base, entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("rom/build/test_ma_map_dialogue.nds"))
    parser.add_argument("--output", type=Path,
                        default=Path("rom/build/test_ma_map_separee.nds"))
    parser.add_argument("--dest-map", default=DEST_MAP)
    parser.add_argument("--dest-a", type=int, default=DEST_A)
    parser.add_argument("--title", default="Nouvelle rue")
    args = parser.parse_args()
    current = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    original = ndspy.rom.NintendoDSRom.fromFile(str(ORIGINAL))
    transfer_map(current, original, args.dest_map)
    add_mapidx(current, args.dest_map, args.dest_a)
    restored = transfer_area_scripts(current, original, args.dest_map, args.dest_a, args.title)
    copy_area_sprites(current, args.dest_a)
    redirect_north_peak(current, args.dest_map)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    current.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Map autonome creee : {args.dest_map}, A={args.dest_a}; sortie mr10b05 redirigee")
    print(f"Caravane {SOURCE_MAP} intacte et restauree; placements retablis : {restored}")


if __name__ == "__main__":
    main()

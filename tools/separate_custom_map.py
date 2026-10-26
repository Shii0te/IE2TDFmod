"""Separe la rue personnalisee de l'interieur de la caravane.

La ROM de travail avait reutilise mr99i03, qui est en realite la caravane.
Ce correctif transfere la rue vers mr99i04/A=2701, restaure mr99i03 depuis la
ROM originale et redirige uniquement la porte 8 de mr10b05 vers la nouvelle map.
"""
import os
import argparse
import re
import struct
import sys
from pathlib import Path

import ndspy.lz10
import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from ie2_text import encode_ie2_text
from fix_test_minimap import EVE, EVET, block, patch_caravan_crew
import mapmod
import bcd
import numpy as np


ORIGINAL = Path(os.environ.get("IE2_BUILD_SOURCE","rom/original/jeu.nds"))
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


def merge_source_map(scene_rom, project_rom):
    """Copie uniquement la map hote temporaire dans une ROM projet existante.

    ``scene_rom`` contient la nouvelle scene dans mr99i03. ``project_rom`` peut
    deja contenir d'autres maps custom, joueurs et scripts. On ne remplace donc
    jamais ses archives entieres : seules les cles de mr99i03 necessaires au
    transfert suivant sont mises a jour.
    """
    for kind, base in MAP_ARCHIVES.items():
        source_entries = raw_entries(scene_rom, base)
        project_entries = raw_entries(project_rom, base)
        source_keys = keys_for(kind, SOURCE_MAP, source_entries)
        if kind != "mrobj" and not source_keys:
            raise ValueError(f"Ressource temporaire absente : {base}")
        for key in keys_for(kind, SOURCE_MAP, project_entries):
            del project_entries[key]
        for key in source_keys:
            project_entries[key] = source_entries[key]
        write_entries(project_rom, base, project_entries)

    # Les reglages de zone et le NPCSet de la map hote accompagnent la scene.
    for archive in (EVE, EVET):
        source_entries = raw_entries(scene_rom, archive)
        project_entries = raw_entries(project_rom, archive)
        for key in (25040000 + SOURCE_A, 25020000 + SOURCE_A):
            if key in source_entries:
                project_entries[key] = source_entries[key]
            else:
                project_entries.pop(key, None)
        write_entries(project_rom, archive, project_entries)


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
    title_b = encode_ie2_text(title, 16).ljust(16, b" ")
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
        try:
            patched, ids = patch_caravan_crew(original_script, original_texts)
        except ValueError:
            # A selected mod may already have changed this placement block.
            # The temporary importer leaves such blocks alone; preserve them.
            if plain(eve[key]) != original_script:
                raise ValueError(f"Script {key} modifié pendant l’import et incompatible avec la restauration")
            continue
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


def _patch_mbld_door(mbld_bytes: bytes, rec_id: int, dest_map: str | None = None,
                     door_xyz: tuple[float, float, float] | None = None,
                     door_size: tuple[float, float, float] | None = None,
                     spawn_xyz: tuple[float, float, float] | None = None) -> bytes:
    d = bytearray(mbld_bytes)
    if dest_map is not None:
        pat = re.compile(rb"(.{2})(.{2})\x14\x00\x00\x00(mr\d\d[a-z]\d\d)\x00", re.S)
        for m in pat.finditer(bytes(d)):
            if struct.unpack("<H", m[1])[0] == rec_id:
                d[m.start(3):m.start(3) + 7] = dest_map.encode()
                break
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if rid == rec_id and struct.unpack_from("<H", d, o + 4)[0] == 0x4027:
            base = o + 8 + 4 * ((d[o + 6] + 7) >> 3)
            if door_xyz is not None:
                struct.pack_into("<3i", d, base, *[round(float(v) * 4096) for v in door_xyz])
            if door_size is not None:
                struct.pack_into("<3i", d, base + 12, *[round(float(v) * 4096) for v in door_size])
            if spawn_xyz is not None:
                struct.pack_into("<3i", d, base + 44, *[round(float(v) * 4096) for v in spawn_xyz])
            break
        o += ln
    return bytes(d)


def floor_heights(rom, map_name: str, x: float, z: float) -> list[float]:
    """Hauteurs (y du monde DS) des sols de collision de `map_name` sous le point (x, z), de la plus basse a la plus haute."""
    entries = raw_entries(rom, MAP_ARCHIVES["bcd"])
    key = 36 * mapmod.map_key(map_name) + 10
    if key not in entries:
        return []
    _head, groups, _ = bcd.read_bcd(plain(entries[key]))
    scale = 8.0 / 4096                                    # mapobj.COLLISION_SCALE
    found = set()
    for g in groups:
        for t in g.tris:
            P = np.array([g.verts[i] for i in t[:3]], float) * scale
            n = np.cross(P[1] - P[0], P[2] - P[0])
            ln = np.linalg.norm(n)
            if ln < 1e-9 or abs(n[1]) / ln < 0.5:         # on ne garde que les surfaces praticables
                continue
            (ax, az), (bx, bz), (cx, cz) = P[:, [0, 2]]
            d = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
            if abs(d) < 1e-9:
                continue
            l1 = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / d
            l2 = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / d
            l3 = 1 - l1 - l2
            if min(l1, l2, l3) >= -1e-6:
                found.add(round(float(l1 * P[0, 1] + l2 * P[1, 1] + l3 * P[2, 1]), 3))
    return sorted(found)


def auto_door_y(rom, map_name, door_xyz, door_size, label="porte"):
    """Y = 0 signifie "automatique" : la boite de la porte est calee sur le sol (il faut qu'elle coupe la hauteur
    du joueur, sinon la porte ne se declenche jamais). Renvoie (position, taille) corriges."""
    x, y, z = door_xyz
    if abs(y) > 1e-9:
        return tuple(door_xyz), tuple(door_size)
    fl = floor_heights(rom, map_name, x, z)
    if not fl:
        print(f"  ATTENTION : aucun sol de collision sous la {label} en ({x}, {z}) : verifie sa position")
        return tuple(door_xyz), tuple(door_size)
    new_y = round(fl[0] - 1.5, 3)
    new_h = max(float(door_size[1]), 8.0)
    print(f"  {label} en ({x}, {z}) : sol a y={fl[0]:.2f} -> boite y={new_y}, hauteur {new_h}")
    return (x, new_y, z), (door_size[0], new_h, door_size[2])


def auto_spawn_y(rom, map_name, spawn_xyz, label="point d'arrivee"):
    x, y, z = spawn_xyz
    if abs(y) > 1e-9:
        return tuple(spawn_xyz)
    fl = floor_heights(rom, map_name, x, z)
    if not fl:
        print(f"  ATTENTION : aucun sol de collision sous le {label} en ({x}, {z})")
        return tuple(spawn_xyz)
    print(f"  {label} en ({x}, {z}) : y={fl[0]:.2f}")
    return (x, round(fl[0], 3), z)


def configure_doors_and_spawns(
    current,
    original,
    dest_map=DEST_MAP,
    entry_map="mr10b05",
    entry_door_id=8,
    spawn_in_custom=(-0.03, 0.0, 19.15),
    door_in_custom=(0.0, 0.0, 22.5),
    door_size_in_custom=(24.0, 4.0, 3.0),
    return_spawn_xyz=(15.0, 0.0, -29.5),
):
    base = MAP_ARCHIVES["mbld"]
    entries = raw_entries(current, base)
    orig_entries = raw_entries(original, base)
    door_in_custom, door_size_in_custom = auto_door_y(current, dest_map, door_in_custom, door_size_in_custom,
                                                      "porte de sortie")
    spawn_in_custom = auto_spawn_y(current, dest_map, spawn_in_custom)

    # Si on ne passe plus par mr10b05 (parce qu'on a choisi une autre map d'entree),
    # on restaure mr10b05 original si mr10b05 pointait encore vers mr99i03.
    k_north = mapmod.map_key("mr10b05")
    if entry_map != "mr10b05" and k_north in entries and SOURCE_MAP.encode() in plain(entries[k_north]):
        entries[k_north] = orig_entries[k_north]

    # 1. Configurer la porte 8 de la nouvelle map custom (dest_map -> entry_map)
    k_dest = mapmod.map_key(dest_map)
    if k_dest in entries:
        d_custom = plain(entries[k_dest])
        d_custom = _patch_mbld_door(
            d_custom,
            rec_id=8,
            dest_map=entry_map,
            door_xyz=door_in_custom,
            door_size=door_size_in_custom,
            spawn_xyz=return_spawn_xyz,
        )
        entries[k_dest] = packed(d_custom, entries[k_dest])

    # 2. Configurer la porte de la map d'entree (entry_map -> dest_map, avec spawn_in_custom)
    k_entry = mapmod.map_key(entry_map)
    if k_entry in entries:
        d_entry = plain(entries[k_entry])
        d_entry = _patch_mbld_door(
            d_entry,
            rec_id=entry_door_id,
            dest_map=dest_map,
            spawn_xyz=spawn_in_custom,
        )
        entries[k_entry] = packed(d_entry, entries[k_entry])

    write_entries(current, base, entries)


def disable_primary_door(rom, map_name):
    """Neutralise la porte principale héritée sans modifier les maps voisines."""
    from add_map_npc import command
    base=MAP_ARCHIVES['mbld']
    entries=raw_entries(rom,base)
    key=mapmod.map_key(map_name)
    data=bytearray(plain(entries[key]))
    for rid,off,size,op in mapmod_records_fallback(data):
        if rid==8 and op==0x4027:
            data[off:off+size]=command(rid,0x3070,[],[],size=size)
    entries[key]=packed(data,entries[key])
    write_entries(rom,base,entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("rom/build/test_ma_map_dialogue.nds"))
    parser.add_argument("--output", type=Path,
                        default=Path("rom/build/test_ma_map_separee.nds"))
    parser.add_argument(
        "--merge-base", type=Path,
        help="ROM projet existante a conserver; seule la nouvelle scene hote y est fusionnee",
    )
    parser.add_argument("--dest-map", default=DEST_MAP)
    parser.add_argument("--dest-a", type=int, default=DEST_A)
    parser.add_argument("--title", default="Nouvelle rue")
    parser.add_argument("--entry-map", default="mr10b05")
    parser.add_argument("--entry-door", type=int, default=8)
    parser.add_argument("--no-direct-link", action="store_true",
                        help="Ne crée aucune liaison principale ; accès par carte ou autre porte du projet.")
    parser.add_argument("--spawn-x", type=float, default=-0.03)
    parser.add_argument("--spawn-y", type=float, default=0.0)
    parser.add_argument("--spawn-z", type=float, default=19.15)
    parser.add_argument("--door-x", type=float, default=0.0)
    parser.add_argument("--door-y", type=float, default=0.0)
    parser.add_argument("--door-z", type=float, default=22.5)
    parser.add_argument("--door-lx", type=float, default=24.0)
    parser.add_argument("--door-ly", type=float, default=4.0)
    parser.add_argument("--door-lz", type=float, default=3.0)
    parser.add_argument("--return-x", type=float, default=15.0)
    parser.add_argument("--return-y", type=float, default=0.0)
    parser.add_argument("--return-z", type=float, default=-29.5)
    args = parser.parse_args()
    scene_rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    if args.merge_base:
        current = ndspy.rom.NintendoDSRom.fromFile(str(args.merge_base))
        merge_source_map(scene_rom, current)
    else:
        current = scene_rom
    original = ndspy.rom.NintendoDSRom.fromFile(str(ORIGINAL))
    transfer_map(current, original, args.dest_map)
    add_mapidx(current, args.dest_map, args.dest_a)
    restored = transfer_area_scripts(current, original, args.dest_map, args.dest_a, args.title)
    copy_area_sprites(current, args.dest_a)
    if args.no_direct_link:
        disable_primary_door(current,args.dest_map)
    else:
        configure_doors_and_spawns(
            current,
            original,
            dest_map=args.dest_map,
            entry_map=args.entry_map,
            entry_door_id=args.entry_door,
            spawn_in_custom=(args.spawn_x, args.spawn_y, args.spawn_z),
            door_in_custom=(args.door_x, args.door_y, args.door_z),
            door_size_in_custom=(args.door_lx, args.door_ly, args.door_lz),
            return_spawn_xyz=(args.return_x, args.return_y, args.return_z),
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    current.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print('Accès principal par carte de ville ou porte supplémentaire.' if args.no_direct_link else
        f"Map autonome creee : {args.dest_map} (A={args.dest_a}) <-> {args.entry_map} (porte {args.entry_door}); "
        f"Spawn=({args.spawn_x}, {args.spawn_z}), Porte=({args.door_x}, {args.door_z})"
    )
    print(f"Caravane {SOURCE_MAP} intacte et restauree; placements retablis : {restored}")


if __name__ == "__main__":
    main()


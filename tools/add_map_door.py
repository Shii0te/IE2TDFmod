"""Ajoute une porte (enregistrement 0x4027) supplementaire au script mr_mbld d'une map.

Format (confirme par le code de Map_LoadMbld, overlay 0 0x021062C8 et par les 168 maps du jeu) :
  en-tete 0x20 : +0x08 taille totale, +0x0C u16 nb d'enregistrements, u16 nb d'entrees de la table finale,
                 +0x10 taille des enregistrements, +0x14 taille de la table finale.
  enregistrement : id, longueur, opcode, nb de champs, ... ; la derniere est toujours 0x4029 (fin).
  porte 0x4027 : f0-f2 position, f3-f5 taille, f8 = INDEX de l'entree de la table finale qui donne la map
                 de destination, f11-f13 position d'arrivee dans la destination, f15 direction (-1 = inchangee).
  table finale : entrees de 20 octets [u16 id][u16 type][u32 0x14][nom 12 octets]; type 0x0C = destination de porte.
Le jeu empile les portes dans l'ordre de lecture (tableau de 0x78 octets) : l'id d'enregistrement n'est pas utilise
pour une porte, la nouvelle porte recoit donc l'id de l'ancien marqueur de fin (les ids precedents ne bougent pas).

Usage : python tools/add_map_door.py <rom_entree> <rom_sortie> <map> --dest <map_dest> --door X Y Z [--size LX LY LZ]
        [--arrival X Y Z] [--back-door N --back-spawn X Y Z]      ou   ... <map> --doors-json portes.json
"""
import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
import mapmod
from separate_custom_map import MAP_ARCHIVES, packed, plain, raw_entries, write_entries

END_OP = 0x4029
DOOR_OP = 0x4027
ENTRY = 20


def parse(d):
    """Renvoie (enregistrements [(offset, id, longueur, opcode)], debut de la table finale)."""
    recs, o = [], 0x20
    end = 0x20 + struct.unpack_from("<I", d, 0x10)[0]
    while o < end:
        rid, ln, op = struct.unpack_from("<HHH", d, o)
        if ln < 8 or o + ln > end:
            raise ValueError(f"enregistrement invalide a {o:#x}")
        recs.append((o, rid, ln, op))
        o += ln
    return recs, end


def tail_entries(d, start):
    out = []
    while start + 8 <= len(d):
        a, b, size = struct.unpack_from("<HHI", d, start)
        if size < 8 or start + size > len(d):
            raise ValueError("table finale invalide")
        out.append((a, b, bytes(d[start + 8:start + size]).split(b"\0")[0].decode("ascii", "replace"), size))
        start += size
    return out


def add_door(mbld: bytes, dest_map: str, door_xyz, size=(2.0, 3.0, 2.0), arrival_xyz=(0.0, 0.0, 0.0)) -> bytes:
    d = bytearray(mbld)
    recs, tail = parse(d)
    nrec, ntail = struct.unpack_from("<HH", d, 0x0C)
    if nrec != len(recs) or recs[-1][3] != END_OP:
        raise ValueError("structure inattendue (nombre d'enregistrements ou marqueur de fin)")
    tpl = next((r for r in recs if r[3] == DOOR_OP), None)
    # Native 25-field door layout verified in mr02b04 and mr02i01.
    # All optional fields are neutral; no donor script references are inherited.
    if tpl is None:
        fields=[0]*25
        fields[15]=-1
        door=bytearray(struct.pack('<HHHBB',0,124,DOOR_OP,25,1)
                       +bytes.fromhex('22222212132122122222222202000000')
                       +struct.pack('<25i',*fields))
    else:
        o, _, ln, _ = tpl
        door=bytearray(d[o:o+ln])
    if len(tail_entries(d, tail)) != ntail:
        raise ValueError("nombre d'entrees de la table finale incoherent")
    if len(dest_map) != 7:
        raise ValueError("nom de map attendu : mrAAxNN")
    n = door[6]
    base = 8 + 4 * ((n + 7) >> 3)
    new_id = recs[-1][1]                      # id de l'ancien marqueur de fin
    struct.pack_into("<H", door, 0, new_id)
    q = lambda v: round(float(v) * 4096)
    struct.pack_into("<3i", door, base, *map(q, door_xyz))
    struct.pack_into("<3i", door, base + 12, *map(q, size))
    struct.pack_into("<i", door, base + 32, ntail)                  # f8 : index de la nouvelle entree de nom
    struct.pack_into("<3i", door, base + 44, *map(q, arrival_xyz))  # f11-f13
    struct.pack_into("<i", door, base + 60, -1)                     # f15 : direction inchangee
    # Marqueur de fin : renumerote (id + 1).
    end_o = recs[-1][0]
    end_rec = bytearray(d[end_o:end_o + recs[-1][2]])
    struct.pack_into("<H", end_rec, 0, new_id + 1)
    entry = struct.pack("<HHI", new_id, 0x0C, 0x14) + dest_map.encode("ascii").ljust(12, b"\0")
    out = bytearray(d[:end_o]) + door + end_rec + d[tail:] + entry
    struct.pack_into("<I", out, 0x08, len(out))
    struct.pack_into("<HH", out, 0x0C, nrec + 1, ntail + 1)
    struct.pack_into("<I", out, 0x10, tail - 0x20 + len(door))
    struct.pack_into("<I", out, 0x14, struct.unpack_from("<I", d, 0x14)[0] + ENTRY)
    return bytes(out)


def check(mbld: bytes):
    """Verifie la coherence interne d'un script mbld ; renvoie la liste des portes (id, destination, pos, arrivee)."""
    recs, tail = parse(mbld)
    nrec, ntail = struct.unpack_from("<HH", mbld, 0x0C)
    assert nrec == len(recs), "nombre d'enregistrements"
    assert struct.unpack_from("<I", mbld, 0x08)[0] == len(mbld), "taille totale"
    assert struct.unpack_from("<I", mbld, 0x14)[0] == len(mbld) - tail, "taille de la table finale"
    ents = tail_entries(mbld, tail)
    assert len(ents) == ntail, "entrees de la table finale"
    assert [r[1] for r in recs] == list(range(1, len(recs) + 1)), "ids non sequentiels"
    assert recs[-1][3] == END_OP, "marqueur de fin"
    out = []
    for o, rid, ln, op in recs:
        if op == DOOR_OP:
            n = mbld[o + 6]
            f = struct.unpack_from("<25i", mbld, o + 8 + 4 * ((n + 7) >> 3))
            name = ents[f[8]][2]
            out.append((rid, name, [x / 4096 for x in f[0:3]], [x / 4096 for x in f[11:14]]))
    return out


def redirect_door(mbld: bytes, door_id: int, to_map: str, spawn_xyz) -> bytes:
    """Dans la map de destination : la porte `door_id` mene maintenant a `to_map` (arrivee = spawn_xyz)."""
    from separate_custom_map import _patch_mbld_door
    return _patch_mbld_door(mbld, rec_id=door_id, dest_map=to_map, spawn_xyz=spawn_xyz)


def apply_doors(rom, map_name: str, doors: list) -> list:
    """Ajoute les portes `doors` a `map_name` dans `rom` (objet ndspy). Chaque porte :
    {dest, x, y, z, lx, ly, lz, ax, ay, az [, back_door, bx, by, bz]}.
    `back_door` : porte de la map de destination a rediriger vers `map_name` (arrivee bx,by,bz). Renvoie un journal."""
    base = MAP_ARCHIVES["mbld"]
    entries = raw_entries(rom, base)
    key = mapmod.map_key(map_name)
    log = []
    data = plain(entries[key])
    check(data)
    from separate_custom_map import auto_door_y, auto_spawn_y
    doors = [dict(d) for d in doors]
    for d in doors:
        (d["x"], d["y"], d["z"]), (d["lx"], d["ly"], d["lz"]) = auto_door_y(
            rom, map_name, (d["x"], d["y"], d["z"]), (d["lx"], d["ly"], d["lz"]), f"porte vers {d['dest']}")
        if d.get("back_door") not in (None, ""):
            d["bx"], d["by"], d["bz"] = auto_spawn_y(rom, map_name, (d["bx"], d["by"], d["bz"]),
                                                      f"arrivee de retour depuis {d['dest']}")
    for d in doors:
        data = add_door(data, d["dest"], (d["x"], d["y"], d["z"]), (d["lx"], d["ly"], d["lz"]),
                        (d["ax"], d["ay"], d["az"]))
        check(data)
        log.append(f"{map_name} : porte vers {d['dest']} en ({d['x']}, {d['z']})")
    entries[key] = packed(data, entries[key])
    for d in doors:
        if d.get("back_door") in (None, ""):
            continue
        dk = mapmod.map_key(d["dest"])
        if dk not in entries:
            log.append(f"AVERTISSEMENT : {d['dest']} absente de l'archive, retour non cree")
            continue
        dd = plain(entries[dk])
        entries[dk] = packed(redirect_door(dd, int(d["back_door"]), map_name,
                                           (d["bx"], d["by"], d["bz"])), entries[dk])
        log.append(f"{d['dest']} : porte {int(d['back_door'])} redirigee vers {map_name}")
    write_entries(rom, base, entries)
    return log


def main():
    import json
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("map")
    p.add_argument("--doors-json", type=Path, help="liste de portes (voir apply_doors)")
    p.add_argument("--dest")
    p.add_argument("--door", type=float, nargs=3)
    p.add_argument("--size", type=float, nargs=3, default=(2.0, 3.0, 2.0))
    p.add_argument("--arrival", type=float, nargs=3, default=(0.0, 0.0, 0.0))
    p.add_argument("--back-door", type=int)
    p.add_argument("--back-spawn", type=float, nargs=3, default=(0.0, 0.0, 0.0))
    a = p.parse_args()
    if a.doors_json:
        doors = json.loads(a.doors_json.read_text(encoding="utf-8"))
    elif a.dest and a.door:
        doors = [dict(dest=a.dest, x=a.door[0], y=a.door[1], z=a.door[2], lx=a.size[0], ly=a.size[1], lz=a.size[2],
                      ax=a.arrival[0], ay=a.arrival[1], az=a.arrival[2], back_door=a.back_door,
                      bx=a.back_spawn[0], by=a.back_spawn[1], bz=a.back_spawn[2])]
    else:
        p.error("--doors-json ou (--dest et --door) requis")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(a.input))
    for line in apply_doors(rom, a.map, doors):
        print(line)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(a.output))
    print(f"ROM : {a.output}")


if __name__ == "__main__":
    main()

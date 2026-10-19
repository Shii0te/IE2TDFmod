"""Ajoute une sortie classique « Carte / Caravane / Retour » à une map.

Le menu de voyage n'est pas une porte 0x4027. Dans les scripts mr_mbld du jeu,
il est créé par deux enregistrements consécutifs :
  * 0x4020 : volume de déclenchement ;
  * 0x4021 : action de type 10, suivie de l'identifiant de destination globale.

Usage :
  python tools/add_map_travel_exit.py entree.nds sortie.nds mr99i05 \
      --zone X Y Z --size LX LY LZ
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
import add_map_door
import mapmod
from separate_custom_map import MAP_ARCHIVES, packed, plain, raw_entries, write_entries

ZONE_OP = 0x4020
ACTION_OP = 0x4021
END_OP = 0x4029
TRAVEL_KIND = 10
RECOVERY_HINT_KIND = 16
RECOVERY_HINT_EVENT = 431


def fields_offset(record: bytes | bytearray) -> int:
    return 8 + 4 * ((record[6] + 7) >> 3)


def find_travel_template(mbld: bytes, location_id: int | None = None) -> tuple[bytes, bytes]:
    """Extrait un couple zone/action de voyage déjà utilisé par le jeu."""
    recs, _ = add_map_door.parse(mbld)
    for i in range(len(recs) - 1):
        zo, _, zl, zop = recs[i]
        ao, _, al, aop = recs[i + 1]
        if zop != ZONE_OP or aop != ACTION_OP:
            continue
        action = mbld[ao:ao + al]
        base = fields_offset(action)
        if len(action) >= base + 8:
            kind, dest = struct.unpack_from("<2i", action, base)
            if kind == TRAVEL_KIND and (location_id is None or dest == location_id):
                return mbld[zo:zo + zl], action
    raise ValueError("aucun modèle de sortie Carte/Caravane/Retour dans la map source")


def add_travel_exit(target: bytes, template: tuple[bytes, bytes], xyz, size, location_id: int) -> bytes:
    d = bytearray(target)
    recs, tail = add_map_door.parse(d)
    nrec, ntail = struct.unpack_from("<HH", d, 0x0C)
    if nrec != len(recs) or recs[-1][3] != END_OP:
        raise ValueError("structure mr_mbld inattendue")

    zone = bytearray(template[0])
    action = bytearray(template[1])
    new_id = recs[-1][1]
    struct.pack_into("<H", zone, 0, new_id)
    struct.pack_into("<H", action, 0, new_id + 1)
    struct.pack_into("<2i", action, fields_offset(action), TRAVEL_KIND, int(location_id))

    q = lambda v: round(float(v) * 4096)
    zbase = fields_offset(zone)
    # f0 est conservé depuis le modèle ; f1-f3 = centre, f4-f6 = dimensions.
    struct.pack_into("<3i", zone, zbase + 4, *map(q, xyz))
    struct.pack_into("<3i", zone, zbase + 16, *map(q, size))

    end_o, _, end_len, _ = recs[-1]
    end_rec = bytearray(d[end_o:end_o + end_len])
    struct.pack_into("<H", end_rec, 0, new_id + 2)
    inserted = zone + action
    out = bytearray(d[:end_o]) + inserted + end_rec + d[tail:]
    struct.pack_into("<I", out, 0x08, len(out))
    struct.pack_into("<HH", out, 0x0C, nrec + 2, ntail)
    struct.pack_into("<I", out, 0x10, tail - 0x20 + len(inserted))
    return bytes(out)


def check_travel_exit(mbld: bytes) -> list[dict]:
    """Valide la structure et retourne les sorties de voyage trouvées."""
    add_map_door.check(mbld)
    recs, _ = add_map_door.parse(mbld)
    out = []
    for i in range(len(recs) - 1):
        zo, zid, zl, zop = recs[i]
        ao, aid, al, aop = recs[i + 1]
        if zop != ZONE_OP or aop != ACTION_OP:
            continue
        action = mbld[ao:ao + al]
        abase = fields_offset(action)
        kind, location_id = struct.unpack_from("<2i", action, abase)
        if kind != TRAVEL_KIND:
            continue
        zone = mbld[zo:zo + zl]
        zbase = fields_offset(zone)
        pos = [v / 4096 for v in struct.unpack_from("<3i", zone, zbase + 4)]
        dims = [v / 4096 for v in struct.unpack_from("<3i", zone, zbase + 16)]
        out.append({"zone_record": zid, "action_record": aid, "location_id": location_id,
                    "position": pos, "size": dims})
    return out


def apply(rom, map_name: str, xyz, size, location_id: int, template_map="mr02b04") -> dict:
    entries = raw_entries(rom, MAP_ARCHIVES["mbld"])
    target_key = mapmod.map_key(map_name)
    template_key = mapmod.map_key(template_map)
    if target_key not in entries:
        raise ValueError(f"script de map absent : {map_name}")
    if template_key not in entries:
        raise ValueError(f"map modèle absente : {template_map}")
    target_raw = entries[target_key]
    result = add_travel_exit(
        plain(target_raw), find_travel_template(plain(entries[template_key])), xyz, size, location_id
    )
    found = check_travel_exit(result)
    entries[target_key] = packed(result, target_raw)
    write_entries(rom, MAP_ARCHIVES["mbld"], entries)
    return found[-1]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("map")
    p.add_argument("--zone", type=float, nargs=3, required=True, metavar=("X", "Y", "Z"))
    p.add_argument("--size", type=float, nargs=3, default=(3.0, 3.0, 3.0), metavar=("LX", "LY", "LZ"))
    p.add_argument("--location-id", type=int, default=13,
                   help="point de la carte utilisé comme position courante (13=Raimon, 15=rivière, 18=gare)")
    p.add_argument("--template-map", default="mr02b04")
    a = p.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(a.input))
    info = apply(rom, a.map, a.zone, a.size, a.location_id, a.template_map)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(a.output))
    print(f"{a.map} : sortie de voyage ajoutée : {info}")
    print(f"ROM : {a.output}")


if __name__ == "__main__":
    main()

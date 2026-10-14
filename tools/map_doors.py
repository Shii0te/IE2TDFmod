"""
Positions des portes / objets de sortie (enregistrements 0x4027 de mr_mbld) d'une map, en unites du monde.
Champs apres les (n+7)>>3 mots de types : f0-f2 position, f3-f5 taille, f11-f13 arrivee dans la destination (4096 = 1 unite).
Usage: python tools/map_doors.py <map> [--extracted]      (ROM originale par defaut)
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import mapmod
import map_exits
import pk_lib


def doors(name: str, extracted=False):
    K = mapmod.map_key(name)
    d = mapmod.get_block(mapmod.MBLD, K) if extracted else pk_lib.block("data_iz/script/fr/mr_mbld", K)
    dest = {rid: n for rid, p, n in map_exits.exits(K)} if not extracted and K in map_exits.ents else {}
    out, o = [], 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if struct.unpack_from("<H", d, o + 4)[0] == 0x4027:
            base = o + 8 + 4 * ((d[o + 6] + 7) >> 3)
            f = struct.unpack_from("<25i", d, base) if base + 100 <= o + ln else None
            if f:
                out.append({"rec": rid, "pos": [x / 4096 for x in f[0:3]], "taille": [x / 4096 for x in f[3:6]],
                            "arrivee": [x / 4096 for x in f[11:14]], "dest": dest.get(rid)})
        o += ln
    return out


if __name__ == "__main__":
    for dr in doors(sys.argv[1], "--extracted" in sys.argv):
        print(f"enreg {dr['rec']:3d} -> {dr['dest']}: position {[round(x, 2) for x in dr['pos']]} "
              f"taille {[round(x, 2) for x in dr['taille']]} arrivee {[round(x, 2) for x in dr['arrivee']]}")

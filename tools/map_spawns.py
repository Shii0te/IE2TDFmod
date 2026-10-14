"""
Lit les points d'arrivee (champs f11..f13 de l'enregistrement 0x4027) des portes d'une map dans la ROM originale.
Usage: python tools/map_spawns.py <map_d_origine> [id_enregistrement]
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import mapmod
import pk_lib

src = sys.argv[1]
want = int(sys.argv[2]) if len(sys.argv) > 2 else None
d = pk_lib.block("data_iz/script/fr/mr_mbld", mapmod.map_key(src))
o = 0x20
while o + 8 <= len(d):
    rid, ln = struct.unpack_from("<HH", d, o)
    if ln < 8:
        break
    if struct.unpack_from("<H", d, o + 4)[0] == 0x4027 and (want is None or rid == want):
        base = o + 8 + 4 * (((d[o + 6] + 7) >> 3) + 11)
        print(f"{src} enregistrement {rid} : arrivee {struct.unpack_from('<3i', d, base)}  (4096 = 1 unite)")
    o += ln

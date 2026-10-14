"""
Quelle echelle relie les coordonnees du monde (points d'arrivee des portes, 4096 = 1 unite) a celles des collisions ?
Pour chaque porte (map d'origine, enregistrement 0x4027) on prend le point d'arrivee et on teste s'il tombe dans la boite
(x, z) des collisions de la map de destination une fois divise par S, pour plusieurs valeurs de S.
"""
import struct
import sys
from collections import Counter

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bcd
import map_exits
import pk_lib

bcd_e = pk_lib.entries("data_iz/model/obj/fr/mr_bcd")
mbld_e = pk_lib.entries("data_iz/script/fr/mr_mbld")
boxes = {}
for kb in bcd_e:
    K = (kb - 10) // 36
    _, groups, _ = bcd.read_bcd(pk_lib.block("data_iz/model/obj/fr/mr_bcd", kb, bcd_e))
    vs = [v for g in groups for v in g.verts]
    if vs:
        boxes[K] = (min(v[0] for v in vs), max(v[0] for v in vs), min(v[2] for v in vs), max(v[2] for v in vs))


def arrival(d, rid):
    o = 0x20
    while o + 8 <= len(d):
        r, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if r == rid and struct.unpack_from("<H", d, o + 4)[0] == 0x4027:
            base = o + 8 + 4 * (((d[o + 6] + 7) >> 3) + 11)
            return struct.unpack_from("<3i", d, base)
        o += ln


import numpy as np

floors = {}
for kb in bcd_e:
    K = (kb - 10) // 36
    _, groups, _ = bcd.read_bcd(pk_lib.block("data_iz/model/obj/fr/mr_bcd", kb, bcd_e))
    tris = []
    for g in groups:
        V = np.array(g.verts, float)
        for a, b, c, _ in g.tris:
            p, q, r = V[a], V[b], V[c]
            n = np.cross(q - p, r - p)
            ln = np.linalg.norm(n)
            if ln > 0 and abs(n[1]) / ln > 0.7:                    # triangle de sol
                tris.append(((p[0], p[2]), (q[0], q[2]), (r[0], r[2])))
    floors[K] = tris


def on_floor(K, x, z):
    for (ax, az), (bx, bz), (cx, cz) in floors.get(K, []):
        d = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
        if d == 0:
            continue
        u = ((bz - cz) * (x - cx) + (cx - bx) * (z - cz)) / d
        v = ((cz - az) * (x - cx) + (ax - cx) * (z - cz)) / d
        if u >= -0.01 and v >= -0.01 and u + v <= 1.01:
            return True
    return False


total = 0
ok = Counter()
onfl = Counter()
bad = []
for k in mbld_e:
    d = pk_lib.block("data_iz/script/fr/mr_mbld", k, mbld_e)
    for rid, p, dest in map_exits.exits(k):
        if dest == map_exits.name_of(k):
            continue
        a = arrival(d, rid)
        Kd = map_exits.key(dest)
        if a is None or Kd not in boxes or a == (0, 0, 0):
            continue
        total += 1
        x, z = a[0], a[2]
        x0, x1, z0, z1 = boxes[Kd]
        for S in (1, 2, 4, 8, 16):
            m = 4096 * 0.0                                   # marge nulle
            if x0 - 2048 <= x / S <= x1 + 2048 and z0 - 2048 <= z / S <= z1 + 2048:
                ok[S] += 1
            if on_floor(Kd, x / S, z / S):
                onfl[S] += 1
print(f"{total} arrivees comparees ; dans la boite de collision de la destination pour S = " +
      ", ".join(f"{S}: {ok[S]}" for S in (1, 2, 4, 8, 16)))
print("sur un triangle de sol pour S = " + ", ".join(f"{S}: {onfl[S]}" for S in (1, 2, 4, 8, 16)))

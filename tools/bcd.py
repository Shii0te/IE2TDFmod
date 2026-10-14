"""
Fichier de collisions BCD ('BCD\\0') : maillage de triangles dans l'espace du modele (s16 1.3.12, avant l'echelle up_scale).

En-tete (0x20 octets) : 'BCD\\0', u32 version (0x00020002), u32 0x20, u32 nombre de groupes, reste a zero / inconnu.
Groupe (taille = (nb_sommets * 6 + 0x38 + nb_triangles * 16 + 15) & ~15 ; le dernier groupe du fichier n'est pas complete) :
  +0x00  boite englobante : 6 s32 (min x,y,z ; max x,y,z), unites 1/4096
  +0x18  u32 ?, +0x1C..+0x27 ?, +0x28 u32 nb_sommets, +0x2C u32 nb_triangles, +0x30 u32 offset des sommets (0x38),
  +0x34 u32 offset des triangles (0x38 + 6 * nb_sommets)
  sommets : 3 s16 chacun ; triangles : 16 octets = 3 u16 d'indices de sommets, 3 s16 = triangles voisins par arete
  (-1 = aucun), 2 s16 = drapeaux (valeurs vues : 0)
Le jeu recalcule normale et distance de chaque triangle a partir des sommets (overlay 0, 0x02113950).

Usage: python tools/bcd.py info <K>           resume des groupes de la map K (ROM originale)
"""
import struct
import sys
from dataclasses import dataclass, field


@dataclass
class Group:
    bbox: tuple
    head_raw: bytes                      # 0x38 octets d'en-tete de groupe (conserves tels quels)
    verts: list = field(default_factory=list)
    tris: list = field(default_factory=list)   # (i, j, k, extra10)


def read_bcd(d: bytes):
    assert d[:4] == b"BCD\0"
    ver, hsize, ngroups = struct.unpack_from("<3I", d, 4)
    groups, o = [], hsize
    for _ in range(ngroups):
        nv, nt, voff, toff = struct.unpack_from("<4I", d, o + 0x28)
        g = Group(struct.unpack_from("<6i", d, o), bytes(d[o:o + 0x38]))
        g.verts = [struct.unpack_from("<3h", d, o + voff + 6 * i) for i in range(nv)]
        for i in range(nt):
            r = d[o + toff + 16 * i:o + toff + 16 * i + 16]
            g.tris.append((*struct.unpack_from("<3H", r, 0), bytes(r[6:16])))
        groups.append(g)
        o += (nv * 6 + 0x38 + nt * 16 + 15) & ~15        # groupes alignes sur 16 octets
    return d[:hsize], groups, min(o, len(d))


def group_from_triangles(head_raw: bytes, triangles):
    """Construit un Group a partir de triangles ((x,y,z) x3, entiers 1/4096 dans l'espace du modele) : sommets soudes,
    triangle voisin de chaque arete (premier autre triangle qui la partage, -1 sinon), drapeaux a 0."""
    from collections import defaultdict
    vmap, verts, tris = {}, [], []
    for tri in triangles:
        ids = []
        for p in tri:
            q = tuple(int(max(-32768, min(32767, round(c)))) for c in p)
            if q not in vmap:
                vmap[q] = len(verts)
                verts.append(q)
            ids.append(vmap[q])
        if len(set(ids)) == 3:
            tris.append(tuple(ids))
    edges = defaultdict(list)
    for ti, t in enumerate(tris):
        for e in range(3):
            edges[frozenset((t[e], t[(e + 1) % 3]))].append(ti)
    out = []
    for ti, t in enumerate(tris):
        nb = []
        for e in range(3):
            others = [o for o in edges[frozenset((t[e], t[(e + 1) % 3]))] if o != ti]
            nb.append(others[0] if others else -1)
        out.append((*t, struct.pack("<3h2h", *nb, 0, 0)))
    g = Group((0,) * 6, head_raw)
    g.verts, g.tris = verts, out
    return g


def write_bcd(header: bytes, groups, recompute_bbox=False) -> bytes:
    out = bytearray(header)
    struct.pack_into("<I", out, 12, len(groups))
    for gi, g in enumerate(groups):
        head = bytearray(g.head_raw)
        nv, nt = len(g.verts), len(g.tris)
        struct.pack_into("<IIII", head, 0x28, nv, nt, 0x38, 0x38 + 6 * nv)
        if recompute_bbox and g.verts:
            lo = [min(v[i] for v in g.verts) for i in range(3)]
            hi = [max(v[i] for v in g.verts) for i in range(3)]
            struct.pack_into("<6i", head, 0, *lo, *hi)
        body = bytearray(head)
        for v in g.verts:
            body += struct.pack("<3h", *v)
        for a, b, c, extra in g.tris:
            body += struct.pack("<3H", a, b, c) + extra
        if gi < len(groups) - 1:                          # tous les groupes sont completes a 16 octets sauf le dernier
            body += b"\0" * (-len(body) % 16)
        out += body
    return bytes(out)


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("\\", 1)[0])
    import pk_lib
    K = int(sys.argv[2])
    d = pk_lib.block("data_iz/model/obj/fr/mr_bcd", 36 * K + 10)
    head, groups, end = read_bcd(d)
    print(f"BCD K={K} : {len(d)} octets, {len(groups)} groupe(s), fin des groupes a {end}")
    for i, g in enumerate(groups):
        print(f"  groupe {i} : {len(g.verts)} sommets, {len(g.tris)} triangles, boite {[round(x / 4096, 2) for x in g.bbox]}")
        for t in g.tris[:4]:
            print("     ", t[:3], t[3].hex(" "))

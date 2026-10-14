"""
Aller-retour de l'encodeur GPU sur toutes les pieces de la ROM : decode -> encode -> decode doit redonner les memes
triangles (positions, UV, couleurs, normales). Les pieces qui utilisent des commandes de matrice sont ignorees.
"""
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bmd0
import gxenc
import pk_lib

ents = pk_lib.entries("data_iz/model/obj/fr/mr_nsbmd")


def tri_set(m):
    return [tuple((tuple(round(c, 6) for c in m.verts[i]), tuple(round(c, 6) for c in m.uvs[i]), tuple(m.colors[i]),
                   tuple(round(c, 3) for c in m.normals[i])) for i in t) for t in m.tris]


ok = skipped = bad = 0
examples = []
for key in ents:
    d = pk_lib.block("data_iz/model/obj/fr/mr_nsbmd", key, ents)
    for p in bmd0.read_bmd0(d)[0].pieces:
        ops = {op for op, _ in bmd0.gx_commands(p.gpu)}
        if ops & {0x14, 0x1B}:
            skipped += 1
            continue
        m = bmd0.decode_piece(p.gpu)
        has_n = 0x21 in ops
        has_c = 0x20 in ops
        m2 = bmd0.decode_piece(gxenc.encode_mesh(m, with_color=has_c, with_normal=has_n))
        a, b = tri_set(m), tri_set(m2)
        if not has_n:                                    # sans normale, la valeur par defaut est sans importance
            a = [tuple((v[0], v[1], v[2], ()) for v in t) for t in a]
            b = [tuple((v[0], v[1], v[2], ()) for v in t) for t in b]
        if not has_c:
            a = [tuple((v[0], v[1], (), v[3]) for v in t) for t in a]
            b = [tuple((v[0], v[1], (), v[3]) for v in t) for t in b]
        a, b = sorted(map(repr, a)), sorted(map(repr, b))          # l'ordre des polygones peut changer (quads d'abord)
        if a == b:
            ok += 1
        else:
            bad += 1
            if len(examples) < 3:
                examples.append((key, p.name, len(a), len(b)))
print(f"pieces identiques apres aller-retour : {ok} ; ignorees (matrices) : {skipped} ; differentes : {bad}")
print(examples)

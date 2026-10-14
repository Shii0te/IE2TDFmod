"""
Relit chaque modele de mr_nsbmd, le reecrit avec bmd0write et compare :
  - tout sauf les noeuds des arbres de recherche : identique octet pour octet ;
  - les arbres ecrits : chaque nom est retrouve par la recherche (nitrodict.lookup).
"""
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bmd0
import bmd0write
import nitrodict
import pk_lib

ents = pk_lib.entries("data_iz/model/obj/fr/mr_nsbmd")
exact = same_but_trees = other = bad_trees = 0
examples = []


def tree_ranges(d):
    bmd0.SEEN_DICTS.clear()
    bmd0.read_bmd0(d)
    out = []
    for off in sorted(set(bmd0.SEEN_DICTS)):
        n = d[off + 1]
        out.append((off, off + 8, off + 8 + 4 * (n + 1)))
    return out


for key in ents:
    d = pk_lib.block("data_iz/model/obj/fr/mr_nsbmd", key, ents)
    models = bmd0.read_bmd0(d)
    out = bmd0write.write_bmd0(models[0], version=int.from_bytes(d[6:8], "little"))
    if out == d:
        exact += 1
        continue
    if len(out) != len(d):
        other += 1
        examples.append((key, "taille", len(d), len(out)))
        continue
    mask = bytearray(b"\1" * len(d))
    for _, a, b in tree_ranges(d):
        mask[a:b] = b"\0" * (b - a)
    rest_equal = all(out[i] == d[i] for i in range(len(d)) if mask[i])
    # arbres ecrits : recherche de chaque nom
    ok = True
    for off, _, _ in tree_ranges(out):
        nodes, names, items, dsz, total = nitrodict.read_dict_raw(out, off)
        ok &= all(nitrodict.lookup(nodes, names, nm) == i for i, nm in enumerate(names))
    if rest_equal and ok:
        same_but_trees += 1
    else:
        other += 1
        bad_trees += not ok
        if len(examples) < 6:
            first = next(i for i in range(len(d)) if mask[i] and out[i] != d[i]) if not rest_equal else None
            examples.append((key, "reste egal" if rest_equal else f"difference a {first}", "arbres ok" if ok else "arbres faux"))
print(f"octet pour octet : {exact} ; identiques hors noeuds d'arbres (arbres valides) : {same_but_trees} ; autres : {other} / {len(ents)}")
for e in examples[:8]:
    print(e)

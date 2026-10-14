"""Teste nitrodict (recherche + construction) sur tous les dictionnaires des modeles de la ROM originale."""
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bmd0
import nitrodict
import pk_lib

ents = pk_lib.entries("data_iz/model/obj/fr/mr_nsbmd")
dicts = bad_lookup = same_nodes = 0
differ = []
for key in ents:
    d = pk_lib.block("data_iz/model/obj/fr/mr_nsbmd", key, ents)
    bmd0.SEEN_DICTS.clear()
    bmd0.read_bmd0(d)
    for off in set(bmd0.SEEN_DICTS):
        nodes, names, items, dsz, total = nitrodict.read_dict_raw(d, off)
        if not names:
            continue
        dicts += 1
        ok = all(nitrodict.lookup(nodes, names, nm) == i for i, nm in enumerate(names))
        bad_lookup += not ok
        built = nitrodict.build(names)
        ok2 = all(nitrodict.lookup(built, names, nm) == i for i, nm in enumerate(names))
        if not ok2:
            differ.append(("construction fausse", key, off))
        same_nodes += [tuple(x) for x in built] == [tuple(x) for x in nodes]
print(f"{dicts} dictionnaires ; recherche fausse sur les vrais arbres : {bad_lookup} ; "
      f"identiques a ma construction : {same_nodes} ; constructions incorrectes : {len(differ)}")
print(differ[:5])

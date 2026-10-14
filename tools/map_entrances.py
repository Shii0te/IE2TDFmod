"""
Liste les portes (sorties d'autres maps) qui menent a une map donnee, avec leur enregistrement et leur parametre.
Usage: python tools/map_entrances.py <map>
"""
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import map_exits
import pk_lib

target = sys.argv[1]
ents = pk_lib.entries("data_iz/script/fr/mr_mbld")
print(f"sorties de {target} :", [(rid, p, n) for rid, p, n in map_exits.exits(map_exits.key(target))])
print(f"portes menant a {target} :")
for k in sorted(ents):
    for rid, p, n in map_exits.exits(k):
        if n == target and map_exits.name_of(k) != target:
            print(f"   depuis {map_exits.name_of(k)} : enregistrement {rid}, parametre {p}")

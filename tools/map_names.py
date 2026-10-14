"""
Associe chaque cle de map K a son nom (mrAAxNN) grace aux noms de modeles cites dans mr_mdjd (ex. 'mr02b02m01.imd').
Affiche la table et teste des regles K = f(nom).
"""
import re
import sys
from collections import defaultdict

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

BASE = "data_iz/script/fr/mr_mdjd"
ents = pk_lib.entries(BASE)
names = {}
for k in sorted(ents):
    d = pk_lib.block(BASE, k, ents)
    found = {m.decode() for m in re.findall(rb"mr\d\d[a-z]\d\d", d)}
    names[k] = sorted(found)
amb = {k: v for k, v in names.items() if len(v) != 1}
print(len(names), "maps ;", len(amb), "sans nom unique :", dict(list(amb.items())[:5]))
by_group = defaultdict(list)
for k, v in names.items():
    if len(v) == 1:
        n = v[0]
        by_group[n[:5]].append((int(n[5:]), k))
print("groupes (mrAAx) et K - NN :")
for g in sorted(by_group):
    diffs = sorted({k - nn for nn, k in by_group[g]})
    print(f"  {g}: {len(by_group[g]):3d} maps, K - NN = {diffs[:6]}")

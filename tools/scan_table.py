"""
Analyse les tables pour trouver les entrees vides/utilisees.
Objectif : trouver un slot libre pour ajouter un nouveau perso sans etendre la table.
"""
from pathlib import Path

BASE = Path("rom/extracted/data/data_iz/logic/fr")

def scan(path, entry_size, label):
    data = path.read_bytes()
    total = len(data) // entry_size
    null_entries = []
    last_used = 0
    for i in range(total):
        chunk = data[i*entry_size:(i+1)*entry_size]
        if all(b == 0 for b in chunk):
            null_entries.append(i)
        else:
            last_used = i
    print(f"\n{label} ({path.name})")
    print(f"  Total entrees       : {total}")
    print(f"  Entrees non-nulles  : {total - len(null_entries)}")
    print(f"  Entrees nulles      : {len(null_entries)}")
    print(f"  Derniere entree utilisee : {last_used}")
    # Premiere entree nulle apres la derniere utilisee
    free_after_last = [i for i in null_entries if i > last_used]
    if free_after_last:
        print(f"  Premier slot libre apres derniere utilisee : {free_after_last[0]}")
    # Entrees nulles AVANT la derniere utilisee (trous)
    holes = [i for i in null_entries if i < last_used and i > 0]
    if holes:
        print(f"  Trous (entrees nulles avant idx {last_used}) : {len(holes)}")
        if len(holes) <= 10:
            print(f"    Indices : {holes}")
        else:
            print(f"    Premiers : {holes[:10]} ...")
    return last_used, free_after_last[0] if free_after_last else None

scan(BASE / "unitbase.dat", 96, "unitbase.dat")
scan(BASE / "unitstat.dat", 80, "unitstat.dat")
scan(BASE / "usearch.dat", 56, "usearch.dat")

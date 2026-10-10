"""
Trouve les entrees "fantomes" : nom dans unitbase.dat mais stats nulles dans unitstat.dat.
Ces slots peuvent etre recycles pour de nouveaux personnages sans patcher ARM9.
"""
from pathlib import Path

BASE = Path("rom/extracted/data/data_iz/logic/fr")

ub = (BASE / "unitbase.dat").read_bytes()
us = (BASE / "unitstat.dat").read_bytes()
sr = (BASE / "usearch.dat").read_bytes()

UB_SIZE = 96
US_SIZE = 80
SR_SIZE = 56

# Entrees ou unitstat est null mais unitbase a un nom
print("=== Entrees fantomes (unitstat null, unitbase non-null) ===")
print(f"{'Idx':>5}  {'PlayerID':>8}  Nom dans unitbase.dat")
count = 0
for idx in range(1, 2400):
    stat_off = idx * US_SIZE
    stat_chunk = us[stat_off:stat_off + US_SIZE]
    if not all(b == 0 for b in stat_chunk):
        continue
    name_off = idx * UB_SIZE
    name_bytes = ub[name_off:name_off + 32]
    name = name_bytes.split(b'\x00')[0].decode('ascii', errors='replace')
    if name:
        print(f"{idx:>5}  {idx-1:>8}  {name}")
        count += 1
        if count >= 20:
            print("  ... (affiche seulement les 20 premiers)")
            break

print(f"\nTotal fantomes trouves : {count}+")

# Aussi chercher dans usearch.dat les entrees qui pointent vers ces fantomes
print("\n=== Entrees usearch.dat pointant vers des fantomes ===")
print(f"{'uIdx':>6}  {'->entry':>7}  Nom dans usearch")
shown = 0
ghost_entries = set()
for idx in range(1, 2400):
    stat_chunk = us[idx*US_SIZE:(idx+1)*US_SIZE]
    if all(b == 0 for b in stat_chunk):
        ghost_entries.add(idx)

for i in range(len(sr) // SR_SIZE):
    off = i * SR_SIZE
    pid1 = int.from_bytes(sr[off+0x2A:off+0x2C], 'little')
    if pid1 in ghost_entries:
        name = sr[off+0x10:off+0x20].split(b'\x00')[0].decode('ascii', errors='replace')
        print(f"{i:>6}  {pid1:>7}  {name}")
        shown += 1
        if shown >= 10:
            print("  ... (10 premiers)")
            break

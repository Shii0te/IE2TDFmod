"""
Compare les champs de conditions (0x28-0x37) dans usearch.dat
entre des personnages connus (recrutables vs story vs mystere).
"""
from pathlib import Path

SR_SIZE = 56
sr = bytearray(Path("rom/extracted/data/data_iz/logic/fr/usearch.dat").read_bytes())
ub = Path("rom/extracted/data/data_iz/logic/fr/unitbase.dat").read_bytes()

def get_name_by_pid1(pid1):
    if pid1 == 0 or pid1 >= 2400: return "???"
    off = pid1 * 96
    return ub[off:off+32].split(b'\x00')[0].decode('ascii', 'replace')

# Trouve usearch par pid1
def find_usearch(pid1_target):
    for i in range(len(sr)//SR_SIZE):
        off = i * SR_SIZE
        pid1 = int.from_bytes(sr[off+0x2A:off+0x2C], 'little')
        if pid1 == pid1_target:
            return i
    return None

# Dump d'une entree
def dump_entry(idx, label=""):
    off = idx * SR_SIZE
    pid1 = int.from_bytes(sr[off+0x2A:off+0x2C], 'little')
    name = get_name_by_pid1(pid1)
    short = sr[off:off+16].split(b'\x00')[0].decode('ascii','replace')
    full  = sr[off+0x10:off+0x20].split(b'\x00')[0].decode('ascii','replace')
    tail  = sr[off+0x28:off+0x38]
    h = ' '.join(f'{b:02X}' for b in tail)
    print(f"  usearch[{idx:4d}] pid1={pid1:4d} {name:22s} | tail={h}  ({label})")
    # Details
    elem    = int.from_bytes(sr[off+0x28:off+0x2A], 'little')
    cond0   = int.from_bytes(sr[off+0x2C:off+0x2E], 'little')
    cond1   = int.from_bytes(sr[off+0x2E:off+0x30], 'little')
    cond2   = int.from_bytes(sr[off+0x30:off+0x34], 'little')
    ts      = int.from_bytes(sr[off+0x34:off+0x38], 'little')
    print(f"           elem={elem:04X} cond0={cond0:04X} cond1={cond1:04X} cond2={cond2:08X} ts={ts:08X}")

print("=== Entrees usearch : conditions (0x28-0x37) ===\n")

# Personnages story connus
print("-- Personnages story (entry directe) --")
for idx, label in [(1145,"Mark"), (1260,"Nathan"), (968,"Jack"), (101,"Axel")]:
    dump_entry(idx, label)

# Notre entree mystere
print("\n-- Entrees 'Joueur mysterieux' (ghost) --")
for idx in range(9, 17):
    dump_entry(idx, "mystere")

# Cherche quelques personnages recrutables par scout (pid1 > 30)
print("\n-- Quelques scouts (pid1 > 30, non-story) --")
# Prends les 10 premiers usearch avec pid1 entre 30 et 200
count = 0
for i in range(len(sr)//SR_SIZE):
    off = i * SR_SIZE
    pid1 = int.from_bytes(sr[off+0x2A:off+0x2C], 'little')
    if 30 < pid1 < 200:
        dump_entry(i, f"pid1={pid1}")
        count += 1
        if count >= 15:
            break

# Compare cond2 pour trouver des patterns
print("\n=== Distribution de cond2 (0x30) ===")
from collections import Counter
cond2_counts = Counter()
for i in range(len(sr)//SR_SIZE):
    off = i * SR_SIZE
    pid1 = int.from_bytes(sr[off+0x2A:off+0x2C], 'little')
    if pid1 == 0: continue
    cond2 = int.from_bytes(sr[off+0x30:off+0x34], 'little')
    cond2_counts[cond2] += 1

for v, cnt in cond2_counts.most_common(20):
    print(f"  {v:08X} : {cnt} entrees")

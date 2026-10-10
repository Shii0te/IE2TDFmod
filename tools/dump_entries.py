"""
Dump hexadecimal de plusieurs entrees connues dans unitbase.dat, unitstat.dat et usearch.dat.
Affiche les bytes cote a cote pour trouver les differences entre GK/DF/MF/ATT.

Positions connues :
  Entry  1 = Mark Evans    (GK)
  Entry  2 = Nathan Swift   (DF)
  Entry  3 = Jack Wallside  (DF)
  Entry 10 = Axel Blaze     (ATT)
"""
from pathlib import Path

CHARS = [
    (1,  "Mark Evans   ", "GK "),
    (2,  "Nathan Swift ", "DF "),
    (3,  "Jack Wallside", "DF "),
    (10, "Axel Blaze   ", "ATT"),
]

def dump_file(path, entry_size, label):
    data = path.read_bytes()
    print(f"\n=== {label} (entry_size={entry_size}) : {path} ===")
    print(f"{'Byte':>5}  ", end="")
    for off in range(0, entry_size, 2):
        print(f" +{off:02X}", end="")
    print()
    for idx, name, pos in CHARS:
        base = idx * entry_size
        print(f"E{idx:>3} {name} ({pos}): ", end="")
        for off in range(0, entry_size, 2):
            b = data[base + off]
            print(f"  {b:02X}", end="")
        print()
    # Ligne "diff" : marque les bytes qui different entre Mark et Axel
    mark = data[CHARS[0][0] * entry_size : CHARS[0][0] * entry_size + entry_size]
    axel = data[CHARS[3][0] * entry_size : CHARS[3][0] * entry_size + entry_size]
    print(f"{'DIFF GK vs ATT':>24}  ", end="")
    for off in range(0, entry_size, 2):
        diff = "^^" if mark[off] != axel[off] else "  "
        print(f"  {diff}", end="")
    print()

BASE = Path("rom/extracted/data/data_iz/logic/fr")
BASE01 = Path("rom/extracted/data/data_iz/logic01/fr")

# unitbase.dat : stats uniquement (bytes 64-95 = 32 bytes)
def dump_stats_block():
    path = BASE / "unitbase.dat"
    data = path.read_bytes()
    entry_size = 96
    stats_offset = 64
    stats_len = 32
    print(f"\n=== unitbase.dat STATS BLOCK (bytes 64-95) : {path} ===")
    print(f"     {'Nom':13} Pos   ", end="")
    for off in range(stats_len):
        print(f" +{off:02X}", end="")
    print()
    for idx, name, pos in CHARS:
        base = idx * entry_size + stats_offset
        print(f"E{idx:>3} {name} ({pos}): ", end="")
        for off in range(stats_len):
            b = data[base + off]
            print(f"  {b:02X}", end="")
        print()
    mark = data[CHARS[0][0]*entry_size+stats_offset : CHARS[0][0]*entry_size+stats_offset+stats_len]
    axel = data[CHARS[3][0]*entry_size+stats_offset : CHARS[3][0]*entry_size+stats_offset+stats_len]
    print(f"     {'DIFF GK vs ATT':13}      ", end="")
    for off in range(stats_len):
        diff = "^^" if mark[off] != axel[off] else "  "
        print(f"  {diff}", end="")
    print()

def dump_unitstat():
    path = BASE / "unitstat.dat"
    data = path.read_bytes()
    entry_size = 80
    print(f"\n=== unitstat.dat (tous les bytes) : {path} ===")
    print(f"     {'Nom':13} Pos   ", end="")
    for off in range(entry_size):
        print(f" {off:+03X}", end="")
    print()
    for idx, name, pos in CHARS:
        base = idx * entry_size
        print(f"E{idx:>3} {name} ({pos}): ", end="")
        for off in range(entry_size):
            b = data[base + off]
            print(f"  {b:02X}", end="")
        print()
    mark = data[CHARS[0][0]*entry_size : CHARS[0][0]*entry_size + entry_size]
    axel = data[CHARS[3][0]*entry_size : CHARS[3][0]*entry_size + entry_size]
    print(f"     {'DIFF GK vs ATT':13}      ", end="")
    for off in range(entry_size):
        diff = "^^" if mark[off] != axel[off] else "  "
        print(f"  {diff}", end="")
    print()

def dump_usearch():
    path = BASE / "usearch.dat"
    data = path.read_bytes()
    entry_size = 56
    # Trouver les entrees par le champ 0x2A = PlayerID+1
    targets = {}
    for i in range(len(data) // entry_size):
        base = i * entry_size
        pid1 = int.from_bytes(data[base+0x2A:base+0x2C], 'little')
        if pid1 in (1, 2, 3, 10):
            if pid1 not in targets:
                targets[pid1] = (i, data[base:base+entry_size])
    print(f"\n=== usearch.dat (par PlayerID+1) : {path} ===")
    print(f"     {'Nom':13} Pos   ", end="")
    for off in range(entry_size):
        print(f" {off:+03X}", end="")
    print()
    order = [(1,"Mark Evans   ","GK "),(2,"Nathan Swift ","DF "),(3,"Jack Wallside","DF "),(10,"Axel Blaze   ","ATT")]
    for pid1, name, pos in order:
        if pid1 not in targets:
            print(f"  pid1={pid1} NON TROUVE")
            continue
        i, entry = targets[pid1]
        print(f"U{i:>3} {name} ({pos}): ", end="")
        for off in range(entry_size):
            print(f"  {entry[off]:02X}", end="")
        print()
    if 1 in targets and 10 in targets:
        mark = targets[1][1]
        axel = targets[10][1]
        print(f"     {'DIFF GK vs ATT':13}      ", end="")
        for off in range(entry_size):
            diff = "^^" if mark[off] != axel[off] else "  "
            print(f"  {diff}", end="")
        print()

dump_stats_block()
dump_unitstat()
dump_usearch()

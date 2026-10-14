"""
Analyse la sauvegarde pour trouver la liste des joueurs rencontres.
"""
from pathlib import Path

sav = Path("saves/ie2tdf.sav").read_bytes()
ub  = Path("rom/extracted/data/data_iz/logic/fr/unitbase.dat").read_bytes()

def get_name(pid1):
    if pid1 == 0 or pid1 >= 2400: return None
    off = pid1 * 96
    n = ub[off:off+32].split(b'\x00')[0].decode('ascii', 'replace')
    return n if n else None

# Dump depuis 0x0A06
START = 0x0A06
print(f"Dump u16 LE depuis 0x{START:04X} - PlayerIDs identifies :")
named = []
for i in range(500):
    addr = START + i*2
    if addr + 2 > len(sav): break
    v = int.from_bytes(sav[addr:addr+2], 'little')
    name = get_name(v)
    if name:
        print(f"  [{i:3d}] 0x{addr:04X}: pid1={v:4d}  {name}")
        named.append((addr, v, name))

print(f"\nTotal joueurs identifies : {len(named)}")
if named:
    print(f"Premier : {named[0]}")
    print(f"Dernier : {named[-1]}")

# Cherche aussi usearch entry 9 (notre Luca) : PlayerID+1 = 2281
TARGET = 2281
print(f"\nRecherche de PlayerID+1={TARGET} (Luca Storms) dans la save :")
for i in range(0, len(sav)-1, 2):
    v = int.from_bytes(sav[i:i+2], 'little')
    if v == TARGET:
        ctx = sav[max(0,i-8):i+10]
        print(f"  0x{i:04X}: {ctx.hex(' ')}")

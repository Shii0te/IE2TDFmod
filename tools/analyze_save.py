"""
Analyse detaillee de la save pour trouver le bitfield 'joueurs rencontres'.
"""
from pathlib import Path

sav = Path("saves/ie2tdf.sav").read_bytes()

# Les premiers PlayerIDs connus comme encountes dans une nouvelle partie :
# PlayerID 0=Mark, 1=Nathan, 2=Jack, 9=Axel (bit=PlayerID%8, byte=PlayerID//8)
# Si rencontres : bit 0 de byte 0, bit 1 de byte 0, bit 2 de byte 0, bit 1 de byte 1

def check_bitfield(off, size=300):
    """Retourne True si le bitfield a les bits de Mark, Nathan, Jack, Axel mis a 1."""
    b = sav[off:off+size]
    if len(b) < 16: return False
    mark  = (b[0] >> 0) & 1   # PlayerID 0
    nathan= (b[0] >> 1) & 1   # PlayerID 1
    jack  = (b[0] >> 2) & 1   # PlayerID 2
    axel  = (b[1] >> 1) & 1   # PlayerID 9
    return mark and nathan and jack and axel

def count_bits(off, size=300):
    b = sav[off:off+size]
    return sum(bin(x).count('1') for x in b)

print("=== Recherche bitfield 'rencontres' (300 bytes, Mark+Nathan+Jack+Axel) ===")
hits = []
for off in range(0, len(sav) - 300, 4):
    if check_bitfield(off):
        nb = count_bits(off)
        hits.append((off, nb))

for off, nb in hits:
    b = sav[off:off+10]
    hex_preview = ' '.join(f'{x:02X}' for x in b)
    print(f"  0x{off:04X}: {hex_preview}  ({nb} bits=1 sur 300 bytes)")

print(f"\n{len(hits)} candidats trouves.")

# Aussi: cherche des 'slots' de save (signature ou debut de slot)
print("\n=== Structure generale du fichier save (premiers bytes de chaque 0x100) ===")
for i in range(0, min(0x2000, len(sav)), 0x100):
    chunk = sav[i:i+8]
    h = ' '.join(f'{b:02X}' for b in chunk)
    nz = sum(1 for b in sav[i:i+0x100] if b != 0)
    print(f"  0x{i:04X}: {h}  ({nz}/256 non-zero)")

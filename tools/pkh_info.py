"""
Inspecte une archive .pkh/.pkb (en-tete 'PackNum 20080626').
Usage: python tools/pkh_info.py <chemin_sans_extension> [cle_hex ...]
ex: python tools/pkh_info.py data_iz/script/fr/evet 015EF793
"""
import sys
import struct
import ndspy.rom, ndspy.lz10

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
base = sys.argv[1]
pkh = rom.getFileByName(base + ".pkh")
pkb = rom.getFileByName(base + ".pkb")
print(base, "pkh", len(pkh), "pkb", len(pkb))
print("en-tete:", bytes(pkh[:16]), [hex(x) for x in struct.unpack_from("<8I", pkh, 16)])

n = struct.unpack_from("<I", pkh, 16)[0]
print("champ +0x10 =", n, hex(n))
for ent_off, ent_size in ((0x30, 12), (0x30, 16)):
    print(f"-- test entrees @0x{ent_off:X} taille {ent_size}")
    for i in range(4):
        print(i, pkh[ent_off + i*ent_size: ent_off + (i+1)*ent_size].hex(" "))

keys = {}
off = 0x30
while off + 12 <= len(pkh):
    k, o, s = struct.unpack_from("<III", pkh, off)
    if k == 0 and o == 0 and s == 0:
        break
    keys[k] = (o, s)
    off += 12
print("entrees lues:", len(keys), "premiere cle", hex(min(keys)), "derniere", hex(max(keys)))
for a in sys.argv[2:]:
    k = int(a, 16)
    print(hex(k), "->", keys.get(k, "ABSENT"))

"""
Affiche les enregistrements texte d'un bloc evet (ROM originale).
Format suppose : u32 taille, puis enregistrements [u16 id][u16 type][u16 longueur][u16 drapeau][texte nul-termine, aligne 4].
Usage: python tools/evet_dump.py <cle_hex>
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

d = pk_lib.block("data_iz/script/fr/evet", int(sys.argv[1], 16))
print("taille", len(d), "u32@0", struct.unpack_from("<I", d, 0)[0])
o = 4
while o + 8 <= len(d):
    rid, typ, ln, fl = struct.unpack_from("<HHHH", d, o)
    if ln < 8 or o + ln > len(d):
        print("arret", o, d[o:o+16].hex(" "))
        break
    raw = d[o+8:o+ln].split(b"\0")[0]
    print(f"{o:5d} id={rid:4d} t={typ} len={ln:3d} f={fl} {raw.decode('latin1')[:75]!r}")
    o += ln
print("fin", o)

"""
Decoupe un script SSD (blocs eve / mbld / mdjd) en enregistrements et affiche ceux qui contiennent une valeur donnee.
En-tete SSD (0x20 octets) : 'SSD\\0' u16 version, u16 ?, u32 ..., puis enregistrements [u16 id][u16 longueur][octets].
Usage: python tools/ssd_dump.py <archive: eve|mbld|mdjd> <cle_hex_ou_dec> [valeur_a_chercher ...]
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

BASES = {"eve": "data_iz/script/fr/eve", "mbld": "data_iz/script/fr/mr_mbld", "mdjd": "data_iz/script/fr/mr_mdjd"}

d = pk_lib.block(BASES[sys.argv[1]], int(sys.argv[2], 0))
print("taille", len(d), "en-tete", d[:32].hex(" "))
wanted = [int(a, 0) for a in sys.argv[3:]]
o, recs = 0x20, []
while o + 4 <= len(d):
    rid, ln = struct.unpack_from("<HH", d, o)
    if ln < 4 or o + ln > len(d):
        print("arret a", hex(o), d[o:o+16].hex(" "))
        break
    recs.append((o, rid, ln))
    o += ln
print(len(recs), "enregistrements jusqu'a", hex(o))
for off, rid, ln in recs:
    body = d[off:off+ln]
    words = [struct.unpack_from("<I", body, i)[0] for i in range(4, ln - 3, 4)]
    if not wanted or any(w in words for w in wanted):
        print(f"{off:5d} id={rid:4d} len={ln:3d} {body.hex(' ')}")

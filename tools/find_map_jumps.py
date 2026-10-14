"""
Liste les commandes 0x6012 (une valeur = numero de texte) des scripts eve et le texte correspondant dans le bloc evet
de meme cle : montre quelles scenes mentionnent quelles maps.
"""
import re
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

ev = pk_lib.entries("data_iz/script/fr/eve")
et = pk_lib.entries("data_iz/script/fr/evet")


def texts(d):
    out, o = {}, 4
    while o + 8 <= len(d):
        rid, typ, ln, num = struct.unpack_from("<HHHH", d, o)
        if ln < 8 or o + ln > len(d):
            break
        out[rid] = (typ, d[o+8:o+ln].split(b"\0")[0].decode("latin1"))
        o += ln
    return out


mapname = re.compile(r"^mr\d\d[a-z]\d\d$")
ops = Counter()
seen = defaultdict(list)
for key in ev:
    d = pk_lib.block("data_iz/script/fr/eve", key, ev)
    if d[:4] != b"SSD\0" or key not in et:
        continue
    tx = texts(pk_lib.block("data_iz/script/fr/evet", key, et))
    names = {rid: s for rid, (t, s) in tx.items() if t == 2 and mapname.match(s)}
    if not names:
        continue
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8 or o + ln > len(d):
            break
        op = struct.unpack_from("<H", d, o + 4)[0]
        for i in range(o + 8, o + ln - 3, 4):
            w = struct.unpack_from("<I", d, i)[0]
            if w in names:
                ops[op] += 1
                if len(seen[op]) < 3:
                    seen[op].append((hex(key), names[w], d[o:o+ln].hex(" ")))
        o += ln
print("commandes qui citent un nom de map (par code) :")
for op, n in ops.most_common(8):
    print(f"  0x{op:04X} : {n} fois")
    for k, nm, h in seen[op]:
        print("     ", k, nm, h)

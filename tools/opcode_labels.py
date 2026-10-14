"""
Dictionnaire code de commande -> libelle : les enregistrements eve et les textes evet de meme cle partagent les ids.
Usage: python tools/opcode_labels.py [filtre]
"""
import struct, sys
from collections import Counter, defaultdict
sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

flt = sys.argv[1].lower() if len(sys.argv) > 1 else ""
E, T = "data_iz/script/fr/eve", "data_iz/script/fr/evet"
ee, te = pk_lib.entries(E), pk_lib.entries(T)
lab = defaultdict(Counter)
cnt = Counter()
for key in ee:
    if key not in te:
        continue
    try:
        d, t = pk_lib.block(E, key, ee), pk_lib.block(T, key, te)
    except Exception:
        continue
    if d[:4] != b"SSD\0":
        continue
    texts, o = {}, 4
    while o + 8 <= len(t):
        rid, typ, ln, fl = struct.unpack_from("<HHHH", t, o)
        if ln < 8 or o + ln > len(t):
            break
        if typ == 1:
            texts[rid] = t[o+8:o+ln].split(b"\0")[0].decode("cp932", "replace")
        o += ln
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8 or o + ln > len(d):
            break
        op = struct.unpack_from("<H", d, o + 4)[0]
        cnt[op] += 1
        if rid in texts:
            lab[op][texts[rid]] += 1
        o += ln
for op in sorted(lab):
    top = lab[op].most_common(3)
    s = " | ".join(f"{x} ({n})" for x, n in top)
    if flt in s.lower():
        print(f"0x{op:04X} x{cnt[op]:6d}  {s}")

"""
Parcourt tous les scripts eve : pour chaque enregistrement SSD, compte les arguments u32 qui valent une cle de map
(archive mr_nsbtx) selon le code de commande (u16 a +4). La commande de changement de map devrait ressortir.
"""
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

MAPKEYS = set(pk_lib.entries("data_iz/model/obj/fr/mr_nsbtx"))
ents = pk_lib.entries("data_iz/script/fr/eve")
hits, total, examples = Counter(), Counter(), defaultdict(list)
for key in ents:
    try:
        d = pk_lib.block("data_iz/script/fr/eve", key, ents)
    except Exception:
        continue
    if d[:4] != b"SSD\0":
        continue
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8 or o + ln > len(d):
            break
        op = struct.unpack_from("<H", d, o + 4)[0]
        total[op] += 1
        words = [struct.unpack_from("<I", d, i)[0] for i in range(o + 8, o + ln - 3, 4)]
        for idx, w in enumerate(words):
            if w in MAPKEYS:
                hits[(op, idx)] += 1
                if len(examples[(op, idx)]) < 2:
                    examples[(op, idx)].append((hex(key), d[o:o+ln].hex(" ")))
        o += ln
print("blocs eve :", len(ents), "; codes de commande distincts :", len(total))
for (op, idx), n in hits.most_common(12):
    print(f"op 0x{op:04X} argument n{idx} = cle de map : {n} fois sur {total[op]} commandes de ce code")
    for k, h in examples[(op, idx)]:
        print("    ", k, h)

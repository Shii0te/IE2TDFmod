"""
Liste les lieux de recrutement : pour chaque joueur recrutable ayant un bloc evet, la phrase d'indice de Hillman
(message 12), la zone (usearch +0x2E), le code d'action (+0x2C) et si la structure des messages est la meme que
celle d'Olly (memes numeros de messages et types), condition pour reutiliser ses repliques 4-11.
"""
import struct
import sys
from collections import defaultdict

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

rom = pk_lib.rom()
sr = rom.getFileByName("data_iz/logic/fr/usearch.dat")
ub = rom.getFileByName("data_iz/logic/fr/unitbase.dat")
area = rom.getFileByName("data_iz/logic/fr/BinderData_AREA.dat")
areas = {struct.unpack_from("<H", area, i*48 + 2)[0]: bytes(area[i*48+4:i*48+24]).split(b"\0")[0].decode("latin1")
         for i in range(len(area)//48)}
ents = pk_lib.entries("data_iz/script/fr/evet")


def records(d):
    o, out = 4, []
    while o + 8 <= len(d):
        rid, typ, ln, num = struct.unpack_from("<HHHH", d, o)
        out.append((typ, num, d[o+8:o+ln].split(b"\0")[0].decode("latin1")))
        o += ln
    return out


ref = records(pk_lib.block("data_iz/script/fr/evet", 0x15EF793, ents))
ref_sig = [(t, n) for t, n, _ in ref if t == 1]

by_place = defaultdict(list)
for i in range(2400):
    o = i*56
    pid = struct.unpack_from("<H", sr, o + 0x2A)[0]
    key = struct.unpack_from("<I", sr, o + 0x34)[0]
    if key not in ents:
        continue
    recs = records(pk_lib.block("data_iz/script/fr/evet", key, ents))
    hint = next((s for t, n, s in recs if "serait" in s or "trouve" in s), "?")
    same = [(t, n) for t, n, _ in recs if t == 1] == ref_sig
    name = bytes(sr[o+0x10:o+0x20]).split(b"\0")[0].decode("latin1")
    by_place[(hint.split("\\n", 1)[-1], same)].append((name, pid, sr[o+0x2E], hex(sr[o+0x2C])))

rows = sorted(by_place.items(), key=lambda kv: (not kv[0][1], -len(kv[1])))
for (place, same), players in rows:
    if not same:
        continue
    z = players[0][2]
    print(f"[{areas.get(z, z)}] {place!r} : {len(players)} joueur(s), ex. {players[:3]}")
print("\nlieux avec structure differente :", sum(1 for (p, s) in by_place if not s))

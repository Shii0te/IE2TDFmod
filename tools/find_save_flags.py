"""
Cherche dans la save le tableau de flags par joueur (rencontre / battu / recrutable).
Score chaque offset selon 4 encodages : bit ou octet, indexe par index unitbase ou par ID.
Un bon candidat a des flags a 1 pour les persos existants et a 0 pour les slots vides.
"""
from pathlib import Path
import numpy as np

sav = np.frombuffer(Path("saves/ie2tdf.sav").read_bytes(), dtype=np.uint8)
ub = Path("rom/extracted/data/data_iz/logic/fr/unitbase.dat").read_bytes()
sr = Path("rom/extracted/data/data_iz/logic/fr/usearch.dat").read_bytes()

ids = [int.from_bytes(ub[k*96+0x42:k*96+0x44], "little") for k in range(2400)]
valid_idx = [k for k in range(2400) if ids[k]]
empty_idx = [k for k in range(2400) if not ids[k]]
search_id = set()
for i in range(len(sr)//56):
    o = i*56
    if int.from_bytes(sr[o+0x2E:o+0x30], "little") == 1:
        search_id.add(int.from_bytes(sr[o+0x2A:o+0x2C], "little"))
search_id = sorted(search_id)
nonsearch_id = [i for i in range(1, 2931) if i not in set(search_id)]

bits = np.unpackbits(sav, bitorder="little").astype(np.int32)
nz = (sav != 0).astype(np.int32)
N = len(sav)

def acc(arr, positions, stride):
    out = np.zeros(N, dtype=np.int32)
    for n in positions:
        sh = arr[n::stride][:N] if stride == 8 else arr[n:]
        out[:len(sh)] += sh[:N]
    return out

def bit_acc(positions):
    out = np.zeros(N, dtype=np.int32)
    for n in positions:
        col = bits[n::8]          # bit n de l'offset off = bits[off*8+n]
        out[:len(col)] += col
    return out

def byte_acc(positions):
    out = np.zeros(N, dtype=np.int32)
    for n in positions:
        out[:N-n] += nz[n:]
    return out

all_id = sorted({i for i in ids if i})
not_id = [i for i in range(1, 2931) if i not in set(all_id)]

def stride_acc(stride):
    def f(positions):
        out = np.zeros(N, dtype=np.int32)
        for n in positions:
            out[:N-n*stride] += nz[n*stride:]
        return out
    return f

print("Fin de save (16 derniers octets):", bytes(sav[-16:]).hex(" "))
rows = []
for enc, accf, pos, neg, span in [
    ("bit/index", bit_acc, valid_idx, empty_idx, 300),
    ("bit/ID", bit_acc, all_id, not_id, 367),
    ("byte/index", byte_acc, valid_idx, empty_idx, 2400),
    ("byte/ID", byte_acc, all_id, not_id, 2931),
    ("u16/index", stride_acc(2), valid_idx, empty_idx, 4800),
    ("u16/ID", stride_acc(2), all_id, not_id, 5862),
    ("u32/index", stride_acc(4), valid_idx, empty_idx, 9600),
]:
    tp = accf(pos); fp = accf(neg)
    s = tp - 3*fp
    s[N-span:] = -10**9
    for off in np.argsort(-s)[:4]:
        rows.append((int(s[off]), enc, int(off), int(tp[off]), len(pos), int(fp[off]), len(neg)))

rows.sort(reverse=True)
for s, enc, off, tp, n, fp, m in rows:
    print(f"0x{off:04X} {enc:11s} positifs {tp}/{n}  faux positifs {fp}/{m}  score {s}")

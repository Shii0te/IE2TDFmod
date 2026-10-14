"""
Change les champs A et B de l'entree d'une map dans rom/extracted/data/data_iz/logic/mapidx.dat.
A : cle des sprites de personnages (spr/char/pch, pcb) -> les PNJ chargés pour la map ; B : image/nom de zone (pic2d).
Usage: python tools/mapidx_set.py <map> <A|-> <B|->      ('-' = inchange)
"""
import struct
import sys
from pathlib import Path

P = Path("rom/extracted/data/data_iz/logic/mapidx.dat")


def set_ab(name: str, a=None, b=None):
    d = bytearray(P.read_bytes())
    for i in range(0, len(d), 12):
        if d[i:i + 8].split(b"\0")[0] == name.encode():
            old = struct.unpack_from("<HH", d, i + 8)
            new = (old[0] if a is None else a, old[1] if b is None else b)
            struct.pack_into("<HH", d, i + 8, *new)
            P.write_bytes(d)
            print(f"  mapidx {name} : (A,B) {old} -> {new}")
            return
    sys.exit("map introuvable dans mapidx.dat")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    g = lambda s: None if s == "-" else int(s)
    set_ab(sys.argv[1], g(sys.argv[2]), g(sys.argv[3]))

"""
Montre toutes les ressources d'une map (cle K) dans les archives du jeu (ROM originale).
Formule des cles (verifiee sur les 4 premieres maps) : nsbtx / mbld / mdjd / map2d = K ; bcd = 36K+10 ;
nsbmd = (36K+22)*100 + n (n = 1, 2, ...).
Usage: python tools/map_info.py <K> [dump_archive]
"""
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

ARCH = {
    "nsbtx": "data_iz/model/obj/fr/mr_nsbtx",
    "bcd": "data_iz/model/obj/fr/mr_bcd",
    "mbld": "data_iz/script/fr/mr_mbld",
    "mdjd": "data_iz/script/fr/mr_mdjd",
    "map2d": "data_iz/map2d/fr/map2d",
    "nsbmd": "data_iz/model/obj/fr/mr_nsbmd",
}


def keys_for(name, K, ents):
    if name == "bcd":
        return [36*K + 10]
    if name == "nsbmd":
        return sorted(k for k in ents if k // 100 == 36*K + 22)
    return [K]


if __name__ == "__main__":
    K = int(sys.argv[1])
    for name, base in ARCH.items():
        ents = pk_lib.entries(base)
        for k in keys_for(name, K, ents):
            if k not in ents:
                print(f"{name:6s} cle {k} ABSENTE")
                continue
            d = pk_lib.block(base, k, ents)
            print(f"{name:6s} cle {k:>10} brut {ents[k][1]:7d} decompresse {len(d):7d}  debut {d[:20].hex(' ')}")
    if len(sys.argv) > 2:
        base = ARCH[sys.argv[2]]
        ents = pk_lib.entries(base)
        d = pk_lib.block(base, keys_for(sys.argv[2], K, ents)[0], ents)
        for o in range(0, min(len(d), 256), 16):
            print(f"{o:04X}", d[o:o+16].hex(" "))

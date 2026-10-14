"""
Sorties d'une map : la table de noms en fin de script mbld (apres les enregistrements SSD) associe a un id d'enregistrement
(porte/objet de la map) le nom de la map de destination.
Entree de la table : [u16 id d'enregistrement][u16 parametre][u32 0x14][nom 12 octets nul-termine]  (apres le premier : id 'x dt1' etc.)
Usage: python tools/map_exits.py [nom_map]      (sans argument : controle de reciprocite sur toutes les maps)
"""
import re, struct, sys
sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import pk_lib

B = "data_iz/script/fr/mr_mbld"
ents = pk_lib.entries(B)


def key(name):
    m = re.fullmatch(r"mr(\d\d)([a-z])(\d\d)", name)
    return 100 * (11 + 36 * int(m[1]) + ord(m[2]) - ord("b")) + int(m[3])


def name_of(k):
    for aa in range(0, 100):
        for L in "bdi":
            for nn in range(100):
                n = f"mr{aa:02d}{L}{nn:02d}"
                if key(n) == k:
                    return n


def exits(k):
    d = pk_lib.block(B, k, ents)
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8 or o + ln > len(d):
            break
        o += ln
    out = []
    for m in re.finditer(rb"(.{2})(.{2})\x14\x00\x00\x00(mr\d\d[a-z]\d\d)\x00", d[o:], re.S):
        out.append((struct.unpack("<H", m[1])[0], struct.unpack("<H", m[2])[0], m[3].decode()))
    return out


def main():
    if len(sys.argv) > 1:
        for rid, p, n in exits(key(sys.argv[1])):
            print(f"enregistrement {rid:3d} param {p:3d} -> {n}")
    else:
        names = {}
        for k in ents:
            n = name_of(k)
            if n:
                names[n] = k
        tot = rec = 0
        for n, k in names.items():
            for rid, p, dest in exits(k):
                if dest == n:
                    continue
                tot += 1
                if dest in names and any(x[2] == n for x in exits(names[dest])):
                    rec += 1
        print(len(names), "maps ;", tot, "sorties ;", rec, "reciproques")


if __name__ == "__main__":
    main()

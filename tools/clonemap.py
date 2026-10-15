"""
Clone une map existante sous un nouveau nom libre dans rom/extracted (6 archives pk + mapidx.dat).

Usage: python tools/clonemap.py <map_source> <map_nouvelle> [--tint]
  --tint : inverse rouge/bleu des textures du clone (pour le reconnaitre en jeu)
Ensuite : python tools/mapmod.py exit <map_porte> <id> <map_nouvelle> ; python tools/mapmod.py spawn ... ; python tools/build_rom.py

Au depart, les 6 archives et mapidx.dat sont remises a l'etat de la ROM originale (relancer l'outil est donc sans danger,
mais efface les autres modifications de ces fichiers, notamment les redirections de portes de mr_mbld).
Archives (cles, cf. notes/maps.md) :
  mr_nsbmd (36K+22)*100+n ; mr_nsbtx K ; mr_bcd 36K+10 ; mr_mbld K ; mr_mdjd K ; map2d K
"""
import re
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
import mapmod
from mapmod import EXTRACTED, ROM_ORIG, map_key, read_entries

D = "data_iz/"
ARCHIVES = {
    "nsbmd": D + "model/obj/fr/mr_nsbmd",
    "nsbtx": D + "model/obj/fr/mr_nsbtx",
    "bcd": D + "model/obj/fr/mr_bcd",
    "mbld": D + "script/fr/mr_mbld",
    "mdjd": D + "script/fr/mr_mdjd",
    "map2d": D + "map2d/fr/map2d",
    "mrobj": D + "script/mrobj",
}
MAPIDX = D + "logic/mapidx.dat"
A_ARCHIVES = [D + "spr/char/pch", D + "spr/char/pcb"]      # archives de sprites dont la cle est la valeur A de mapidx.dat


def keys_for(kind: str, K: int, src_entries):
    """Cles de la map K dans l'archive `kind` (liste de (cle, n))."""
    if kind == "nsbmd":
        base = (36 * K + 22) * 100
        return [(base + n, n) for n in range(1, 100) if base + n in src_entries]
    key = {"bcd": 36 * K + 10}.get(kind, K)
    return [(key, 0)] if key in src_entries else []


def add_entries(base: str, new_blocks: dict):
    """Ajoute des blocs {cle: octets_stockes} (deja compresses ou non) a l'archive : pkb en fin de fichier, pkh retrie."""
    pkh = bytearray((EXTRACTED / (base + ".pkh")).read_bytes())
    pkb = bytearray((EXTRACTED / (base + ".pkb")).read_bytes())
    ents = {k: (o, s) for k, o, s in read_entries(pkh)}
    for key, raw in new_blocks.items():
        assert key not in ents, f"cle {key} deja presente dans {base}"
        off = (len(pkb) + 15) & ~15
        pkb += b"\0" * (off - len(pkb)) + raw
        pkb += b"\0" * (((len(pkb) + 15) & ~15) - len(pkb))
        ents[key] = (off, len(raw))
    out = bytearray(pkh[:0x30])
    for k in sorted(ents):
        out += struct.pack("<III", k, *ents[k])
    out += b"\xff\xff\xff\xff"
    out += b"\xff" * (((len(out) + 15) & ~15) - len(out))
    struct.pack_into("<I", out, 0x10, len(out))
    struct.pack_into("<H", out, 0x16, len(ents))
    (EXTRACTED / (base + ".pkh")).write_bytes(out)
    (EXTRACTED / (base + ".pkb")).write_bytes(pkb)


def add_mapidx(src: str, dst: str):
    """Insere (dst, A, B de src) dans mapidx.dat, dans le premier emplacement vide (les autres entrees ne bougent pas)."""
    p = EXTRACTED / MAPIDX
    d = p.read_bytes()
    ents = [d[i:i + 12] for i in range(0, len(d), 12)]
    name = lambda e: e[:8].split(b"\0")[0]
    ab = next(e[8:12] for e in ents if name(e) == src.encode())
    assert ents[-1] == b"\0" * 12, "plus de place dans mapidx.dat"
    assert all(name(e) != dst.encode() for e in ents), "nom deja dans mapidx.dat"
    a_src = struct.unpack("<H", ab[:2])[0]
    a_new = 1551                                                    # A = 1550 recharge la gare ; A=0 : pas de minimap ; A libre : ressources indexees par A a copier (ci-dessous)
    ab = struct.pack("<HH", a_new, struct.unpack("<H", ab[2:])[0])
    new = dst.encode().ljust(8, b"\0") + ab
    pos = max(i for i, e in enumerate(ents) if name(e)) + 1         # premier emplacement vide apres la derniere map : rien n'est decale (tables paralleles eventuelles)
    if "--replace" in sys.argv:                                     # le clone prend l'index de la source (tables paralleles eventuelles indexees par l'index de mapidx)
        pos = next(i for i, e in enumerate(ents) if name(e) == src.encode())
    if "--by-a" in sys.argv:                                        # mapidx est trie par A croissant (sauf les A = 0 a la fin) : recherche par A probablement dichotomique
        pos = next(i for i, e in enumerate(ents) if name(e) and struct.unpack("<H", e[8:10])[0] > a_new)
        ents.insert(pos, new)
        ents.pop()                                                  # une entree vide de la fin absorbe le decalage
    else:
        ents[pos] = new
    p.write_bytes(b"".join(ents))
    print(f"  mapidx.dat : {dst} inseree a l'index {pos} (A,B = {struct.unpack('<HH', ab)})")
    for base in A_ARCHIVES:                                         # ressources de sprites indexees par A : copie de A de la source vers le nouveau A
        pkh = (EXTRACTED / (base + ".pkh")).read_bytes()
        pkb = (EXTRACTED / (base + ".pkb")).read_bytes()
        es = {k: (o, s) for k, o, s in read_entries(pkh)}
        if a_src in es and a_new not in es:
            o, s = es[a_src]
            add_entries(base, {a_new: pkb[o:o + s]})
            print(f"  {base.split('/')[-1]} : A={a_src} copie vers A={a_new}")


def reset_archives():
    """Remet les archives de map et mapidx.dat dans l'etat de la ROM originale."""
    rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
    for base in list(ARCHIVES.values()) + A_ARCHIVES + [MAPIDX]:
        for ext in ([".pkh", ".pkb"] if base != MAPIDX else [""]):
            (EXTRACTED / (base + ext)).write_bytes(rom.getFileByName(base + ext))


def main():
    if sys.argv[1] == "--reset":
        reset_archives()
        print("archives remises a l'original")
        return
    src, dst = sys.argv[1], sys.argv[2]
    Ks, Kd = map_key(src), map_key(dst)
    reset_archives()
    print(f"archives remises a l'original ; {src} (K={Ks}) -> {dst} (K={Kd})")
    for kind, base in ARCHIVES.items():
        pkh = (EXTRACTED / (base + ".pkh")).read_bytes()
        pkb = (EXTRACTED / (base + ".pkb")).read_bytes()
        ents = {k: (o, s) for k, o, s in read_entries(pkh)}
        new = {}
        for key, n in keys_for(kind, Ks, ents):
            o, s = ents[key]
            newkey = ((36 * Kd + 22) * 100 + n) if kind == "nsbmd" else (36 * Kd + 10 if kind == "bcd" else Kd)
            new[newkey] = pkb[o:o + s]
        add_entries(base, new)
        print(f"  {kind:6s} : {len(new)} bloc(s) ajoute(s)")
    # mbld : le nom de la map apparait dans sa propre table de noms (entree 'soi-meme')
    d = bytearray(mapmod.get_block(ARCHIVES["mbld"], Kd))
    n = d.count(src.encode())
    d = re.sub(re.escape(src.encode()) + rb"(?!dt)", dst.encode(), bytes(d))     # 'mr02b07dt1' laisse tel quel (reference a des donnees de la map source)
    mapmod.replace_block(ARCHIVES["mbld"], Kd, d, compress=False)
    print(f"  mbld : {n} occurrence(s) du nom remplacee(s)")
    # mdjd : cite les fichiers du modele (<map>m01.imd, <map>a.imd) -> sans renommage le jeu recharge les ressources de la source
    d = mapmod.get_block(ARCHIVES["mdjd"], Kd)
    n = d.count(src.encode())
    mapmod.replace_block(ARCHIVES["mdjd"], Kd, d.replace(src.encode(), dst.encode()), compress=False)
    print(f"  mdjd : {n} occurrence(s) du nom remplacee(s)")
    add_mapidx(src, dst)
    if "--tint" in sys.argv:
        mapmod.replace_block(ARCHIVES["nsbtx"], Kd, mapmod.tint_btx0(mapmod.get_block(ARCHIVES["nsbtx"], Kd)))


if __name__ == "__main__":
    if len(sys.argv) < 3 and sys.argv[1:2] != ["--reset"]:
        sys.exit(__doc__)
    main()



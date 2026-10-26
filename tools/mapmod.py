"""
Modifie les ressources d'une map existante dans rom/extracted (archives .pkh/.pkb, blocs LZ10).

Usage:
  python tools/mapmod.py tint <nom_map|K>   -> inverse rouge/bleu des palettes de textures (test visuel)
  python tools/mapmod.py restore            -> remet mr_nsbtx comme dans la ROM originale
  python tools/mapmod.py exit <map> <id_enreg> <map_dest>  -> redirige une sortie (table de noms de mr_mbld, meme longueur de nom)
  python tools/mapmod.py spawn <map> <id_enreg> <x> <y> <z> -> point d'arrivee (dans la map de destination) d'un objet de sortie 0x4027
  python tools/mapmod.py door <map> <id_enreg> <x> <y> <z> [lx ly lz]  -> position (+ taille) (unites du monde) d'une porte / objet de sortie 0x4027 (voir map_doors.py)
  python tools/mapmod.py zone <map> <id_enreg> <x> <y> <z>  -> position d'une zone de declenchement (enreg. 0x4020, ex. menu de bord de ville)
  python tools/mapmod.py npc-park <map> <x> <z>  -> deplace la position des PNJ du bloc mrobj de la map
Puis : python tools/build_rom.py rom/extracted rom/build/test_map.nds
"""
import os
import re
import struct
import sys
from pathlib import Path

import ndspy.lz10
import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))

EXTRACTED = Path(os.environ.get("IE2_BUILD_DATA","rom/extracted/data"))
ROM_ORIG = Path(os.environ.get("IE2_BUILD_SOURCE","rom/original/jeu.nds"))
NSBTX = "data_iz/model/obj/fr/mr_nsbtx"
MBLD = "data_iz/script/fr/mr_mbld"


def map_key(name: str) -> int:
    """K = 100 * (11 + 36*AA + L) + NN ; L = ord(lettre) - ord('b')."""
    m = re.fullmatch(r"mr(\d\d)([a-z])(\d\d)", name)
    if not m:
        raise ValueError(f"nom de map invalide : {name}")
    return 100 * (11 + 36 * int(m[1]) + ord(m[2]) - ord("b")) + int(m[3])


def read_entries(pkh: bytes):
    count = struct.unpack_from("<H", pkh, 0x16)[0]
    return [struct.unpack_from("<III", pkh, 0x30 + 12 * i) for i in range(count)]


def replace_block(base: str, key: int, new_plain: bytes, compress: bool = True):
    """Remplace le bloc de `key` (nouveau bloc ajoute en fin de .pkb, entree du .pkh mise a jour)."""
    pkh = bytearray((EXTRACTED / (base + ".pkh")).read_bytes())
    pkb = bytearray((EXTRACTED / (base + ".pkb")).read_bytes())
    ents = read_entries(pkh)
    idx = next(i for i, (k, _, _) in enumerate(ents) if k == key)
    if compress:
        raw = bytes(ndspy.lz10.compress(new_plain))
        assert ndspy.lz10.decompress(raw) == new_plain
    else:
        raw = new_plain
    off = (len(pkb) + 15) & ~15
    pkb += b"\0" * (off - len(pkb)) + raw
    pkb += b"\0" * (((len(pkb) + 15) & ~15) - len(pkb))
    struct.pack_into("<III", pkh, 0x30 + 12 * idx, key, off, len(raw))
    (EXTRACTED / (base + ".pkh")).write_bytes(pkh)
    (EXTRACTED / (base + ".pkb")).write_bytes(pkb)


def get_block(base: str, key: int) -> bytes:
    pkh = (EXTRACTED / (base + ".pkh")).read_bytes()
    pkb = (EXTRACTED / (base + ".pkb")).read_bytes()
    off, size = next((o, s) for k, o, s in read_entries(pkh) if k == key)
    raw = pkb[off:off + size]
    return ndspy.lz10.decompress(raw) if raw[:1] == b"\x10" else bytes(raw)


def tint_btx0(d: bytes) -> bytes:
    """Inverse R et B de toutes les couleurs (palettes + textures en couleur directe) d'un BTX0 (BGR555)."""
    from btx0 import Btx0
    b = Btx0(d)
    out = bytearray(d)

    def swap(i):
        c = struct.unpack_from("<H", out, i)[0]
        r, g, bl = c & 31, (c >> 5) & 31, (c >> 10) & 31
        struct.pack_into("<H", out, i, (c & 0x8000) | r << 10 | g << 5 | bl)

    pal_bytes = b.pal_size * 8                      # la taille est donnee en blocs de 8 octets
    assert b.pal_data + pal_bytes <= len(d), (b.pal_data, pal_bytes, len(d))
    for i in range(b.pal_data, b.pal_data + pal_bytes, 2):
        swap(i)
    direct = 0
    for t in b.textures:
        if t.fmt == 7:
            base = b.tex_data + t.offset
            for i in range(base, base + t.w * t.h * 2, 2):
                swap(i)
            direct += 1
    print(f"  {pal_bytes // 2} couleurs de palette et {direct} texture(s) en couleur directe inversees (R<->B)")
    return bytes(out)


def restore():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
    for ext in (".pkh", ".pkb"):
        (EXTRACTED / (NSBTX + ext)).write_bytes(rom.getFileByName(NSBTX + ext))
        print(f"  restaure {NSBTX}{ext}")


def redirect_exit(src: str, rec_id: int, dest: str):
    d = bytearray(get_block(MBLD, map_key(src)))
    pat = re.compile(rb"(.{2})(.{2})\x14\x00\x00\x00(mr\d\d[a-z]\d\d)\x00", re.S)
    for m in pat.finditer(bytes(d)):
        if struct.unpack("<H", m[1])[0] == rec_id:
            print(f"  {src} enreg. {rec_id} : {m[3].decode()} -> {dest}")
            d[m.start(3):m.start(3) + 7] = dest.encode()
            replace_block(MBLD, map_key(src), bytes(d), compress=False)
            return
    sys.exit("entree introuvable")


def set_spawn(src: str, rec_id: int, xyz):
    """Champs f11..f13 d'un enregistrement 0x4027 = position d'arrivee dans la map de destination (code overlay 0, 021062c8)."""
    d = bytearray(get_block(MBLD, map_key(src)))
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if rid == rec_id and struct.unpack_from("<H", d, o + 4)[0] == 0x4027:
            base = o + 8 + 4 * (((d[o + 6] + 7) >> 3) + 11)
            old = struct.unpack_from("<3i", d, base)
            struct.pack_into("<3i", d, base, *xyz)
            print(f"  {src} enreg. {rec_id} : arrivee {old} -> {tuple(xyz)}")
            replace_block(MBLD, map_key(src), bytes(d), compress=False)
            return
        o += ln
    sys.exit("enregistrement 0x4027 introuvable")


def set_door(src: str, rec_id: int, xyz, size=None):
    """Champs f0..f2 d'un enregistrement 0x4027 = position de la porte (unites du monde, 4096 = 1 unite)."""
    d = bytearray(get_block(MBLD, map_key(src)))
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if rid == rec_id and struct.unpack_from("<H", d, o + 4)[0] == 0x4027:
            base = o + 8 + 4 * ((d[o + 6] + 7) >> 3)
            old = struct.unpack_from("<3i", d, base)
            new = [round(float(v) * 4096) for v in xyz]
            struct.pack_into("<3i", d, base, *new)
            if size:
                struct.pack_into("<3i", d, base + 12, *[round(float(v) * 4096) for v in size])
            print(f"  {src} enreg. {rec_id} : porte {tuple(round(x / 4096, 2) for x in old)} -> {tuple(round(x / 4096, 2) for x in new)}")
            replace_block(MBLD, map_key(src), bytes(d), compress=False)
            return
        o += ln
    sys.exit("enregistrement 0x4027 introuvable")


MROBJ = "data_iz/script/mrobj"


def park_mrobj(src: str, x: float, z: float):
    """Bloc mrobj d'une map : les triplets (x, 0, z) en flottants (position d'un PNJ, ex. -19.5 0 -25.57) sont remplaces par (x, 0, z)."""
    d = bytearray(get_block(MROBJ, map_key(src)))
    ok = lambda v: 0.01 < abs(v) < 200
    n = 0
    for o in range(0, len(d) - 8, 4):
        a, b, c = struct.unpack_from("<fff", d, o)
        if ok(a) and b == 0 and ok(c):
            struct.pack_into("<ff", d, o, x, 0.0)
            struct.pack_into("<f", d, o + 8, z)
            print(f"  {src} mrobj +{o} : ({a:.2f}, {c:.2f}) -> ({x}, {z})")
            n += 1
    if n:
        replace_block(MROBJ, map_key(src), bytes(d), compress=False)
    else:
        print("  aucune position trouvee")


def set_zone(src: str, rec_id: int, xyz):
    """Enregistrement 0x4020 (zone de declenchement) : apres les mots de types, champ 0 inconnu puis x, y, z (unites du monde)."""
    d = bytearray(get_block(MBLD, map_key(src)))
    o = 0x20
    while o + 8 <= len(d):
        rid, ln = struct.unpack_from("<HH", d, o)
        if ln < 8:
            break
        if rid == rec_id and struct.unpack_from("<H", d, o + 4)[0] == 0x4020:
            base = o + 8 + 4 * ((d[o + 6] + 7) >> 3) + 4
            old = struct.unpack_from("<3i", d, base)
            new = [round(float(v) * 4096) for v in xyz]
            struct.pack_into("<3i", d, base, *new)
            print(f"  {src} enreg. {rec_id} : zone {tuple(round(x / 4096, 2) for x in old)} -> {tuple(round(x / 4096, 2) for x in new)}")
            replace_block(MBLD, map_key(src), bytes(d), compress=False)
            return
        o += ln
    sys.exit("enregistrement 0x4020 introuvable")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "restore":
        restore()
    elif cmd == "tint":
        arg = sys.argv[2]
        K = int(arg) if arg.isdigit() else map_key(arg)
        replace_block(NSBTX, K, tint_btx0(get_block(NSBTX, K)))
        print(f"  textures de la map {arg} (K={K}) modifiees")
    elif cmd == "spawn":
        set_spawn(sys.argv[2], int(sys.argv[3]), [int(a) for a in sys.argv[4:7]])
    elif cmd == "exit":
        redirect_exit(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif cmd == "npc-park":
        park_mrobj(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
    elif cmd == "zone":
        set_zone(sys.argv[2], int(sys.argv[3]), [float(a) for a in sys.argv[4:7]])
    elif cmd == "door":
        set_door(sys.argv[2], int(sys.argv[3]), [float(a) for a in sys.argv[4:7]],
                 [float(a) for a in sys.argv[7:10]] if len(sys.argv) >= 10 else None)
    else:
        sys.exit(__doc__)





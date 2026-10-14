"""
Modifie les ressources d'une map existante dans rom/extracted (archives .pkh/.pkb, blocs LZ10).

Usage:
  python tools/mapmod.py tint <nom_map|K>   -> inverse rouge/bleu des palettes de textures (test visuel)
  python tools/mapmod.py restore            -> remet mr_nsbtx comme dans la ROM originale
Puis : python tools/build_rom.py rom/extracted rom/build/test_map.nds
"""
import re
import struct
import sys
from pathlib import Path

import ndspy.lz10
import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))

EXTRACTED = Path("rom/extracted/data")
ROM_ORIG = Path("rom/original/jeu.nds")
NSBTX = "data_iz/model/obj/fr/mr_nsbtx"


def map_key(name: str) -> int:
    """K = 100 * (11 + 36*AA + L) + NN ; L = ord(lettre) - ord('b')."""
    m = re.fullmatch(r"mr(\d\d)([a-z])(\d\d)", name)
    if not m:
        raise ValueError(f"nom de map invalide : {name}")
    return 100 * (11 + 36 * int(m[1]) + ord(m[2]) - ord("b")) + int(m[3])


def read_entries(pkh: bytes):
    count = struct.unpack_from("<H", pkh, 0x16)[0]
    return [struct.unpack_from("<III", pkh, 0x30 + 12 * i) for i in range(count)]


def replace_block(base: str, key: int, new_plain: bytes):
    """Remplace le bloc de `key` (nouveau bloc ajoute en fin de .pkb, entree du .pkh mise a jour)."""
    pkh = bytearray((EXTRACTED / (base + ".pkh")).read_bytes())
    pkb = bytearray((EXTRACTED / (base + ".pkb")).read_bytes())
    ents = read_entries(pkh)
    idx = next(i for i, (k, _, _) in enumerate(ents) if k == key)
    raw = bytes(ndspy.lz10.compress(new_plain))
    assert ndspy.lz10.decompress(raw) == new_plain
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
    return ndspy.lz10.decompress(pkb[off:off + size])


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


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "restore":
        restore()
    elif cmd == "tint":
        arg = sys.argv[2]
        K = int(arg) if arg.isdigit() else map_key(arg)
        replace_block(NSBTX, K, tint_btx0(get_block(NSBTX, K)))
        print(f"  textures de la map {arg} (K={K}) modifiees")
    else:
        sys.exit(__doc__)

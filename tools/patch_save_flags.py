"""
Ecrit une COPIE de la save avec des bits de joueur modifies, puis recalcule les CRC.
La save source n'est jamais modifiee.

Tables de bits (300 octets, 1 bit par index unitbase, bit = index & 7, octet = index >> 3) :
  A = 0x0600   B = 0x072C   C = 0x0858   (signification a confirmer en jeu)

CRC32 standard (zlib) en chaine, recalcules dans cet ordre :
  0x44 = crc32[0xC0, 0x7F4C)   donnees
  0x40 = crc32[0x44, 0xC0)     sous-en-tete
  0x00 = crc32[0x04, 0x40)     en-tete

Usage:
  python tools/patch_save_flags.py <index_unitbase> <tables> <sortie.sav>
  ex: python tools/patch_save_flags.py 14 A saves/test.sav    (met le bit A a 1)
      python tools/patch_save_flags.py 912 -A saves/test.sav  (met le bit A a 0)
"""
import sys
import zlib
from pathlib import Path

SRC = Path("saves/ie2tdf.sav")
TABLES = {"A": 0x0600, "B": 0x072C, "C": 0x0858}
CRCS = [(0x44, 0xC0, 0x7F4C), (0x40, 0x44, 0xC0), (0x00, 0x04, 0x40)]


def crc_ok(sav: bytes) -> bool:
    return all(int.from_bytes(sav[at:at+4], "little") == zlib.crc32(sav[a:b]) for at, a, b in CRCS)


def fix_crcs(sav: bytearray):
    for at, a, b in CRCS:
        sav[at:at+4] = zlib.crc32(sav[a:b]).to_bytes(4, "little")


def main():
    idx, tables, out = int(sys.argv[1]), sys.argv[2].upper(), Path(sys.argv[3])
    if out.resolve() == SRC.resolve():
        sys.exit("Refus : la sortie doit etre une copie, pas la save source.")

    src = SRC.read_bytes()
    if not crc_ok(src):
        sys.exit("La save source n'a pas des CRC valides : format inattendu, arret.")

    sav = bytearray(src)
    clear = tables.startswith("-")
    for t in tables.lstrip("-"):
        base = TABLES[t]
        before = (sav[base + (idx >> 3)] >> (idx & 7)) & 1
        if clear:
            sav[base + (idx >> 3)] &= ~(1 << (idx & 7)) & 0xFF
        else:
            sav[base + (idx >> 3)] |= 1 << (idx & 7)
        print(f"table {t} (0x{base:04X}) index {idx}: {before} -> {0 if clear else 1}")

    fix_crcs(sav)
    assert crc_ok(sav)
    out.write_bytes(sav)
    diff = [hex(i) for i in range(len(sav)) if sav[i] != src[i]]
    print(f"Ecrit : {out} (CRC recalcules, octets modifies : {diff})")


if __name__ == "__main__":
    main()

"""
Patch de test : champ position dans unitbase.dat stats byte +0x15

Hypothese : stats byte +0x15 = position (bitmask)
  Mark Evans  (GK) = entry  1, stats+0x15 = 0x20  (bit5)
  Nathan Swift(DF) = entry  2, stats+0x15 = 0x40  (bit6)
  Jack Wallside(DF)= entry  3, stats+0x15 = 0x40  (bit6) <- meme que Nathan!
  Axel Blaze  (ATT)= entry 10, stats+0x15 = 0x80  (bit7)

  GK=0x20, DF=0x40, ATT=0x80, MF=0x10 (probablement)

Test : changer Axel de 0x80 -> 0x20 (= valeur de Mark/GK)
       dans unitbase.dat ET unitbase.dat de logic01/fr/

Usage:
  python tools/patch_test.py            -> applique le patch
  python tools/patch_test.py --restore  -> restaure
"""
import sys
from pathlib import Path

ENTRY_SIZE = 96
ENTRY_IDX  = 10    # Axel Blaze
STATS_OFF  = 64    # offset du bloc stats dans l'entree
FIELD_OFF  = 0x15  # byte dans le bloc stats

ORIG_VALUE = 0x80  # ATT
TEST_VALUE = 0x20  # GK (= valeur de Mark Evans)

FILES = [
    Path("rom/extracted/data/data_iz/logic/fr/unitbase.dat"),
    Path("rom/extracted/data/data_iz/logic01/fr/unitbase.dat"),
]


def do_patch(restore: bool):
    for path in FILES:
        if not path.exists():
            print(f"  ABSENT: {path}")
            continue
        data = bytearray(path.read_bytes())
        off = ENTRY_IDX * ENTRY_SIZE + STATS_OFF + FIELD_OFF
        cur = data[off]
        src, dst = (TEST_VALUE, ORIG_VALUE) if restore else (ORIG_VALUE, TEST_VALUE)
        if cur == src:
            data[off] = dst
            path.write_bytes(data)
            action = "restaure" if restore else "patche"
            print(f"  {path.parent.parent.name}: stats+0x{FIELD_OFF:02X} {action} 0x{src:02X} -> 0x{dst:02X}")
        else:
            print(f"  {path.parent.parent.name}: valeur={cur:#04x}, rien a faire")


def main():
    restore = "--restore" in sys.argv
    action = "Restauration" if restore else "Patch"
    print(f"{action} unitbase.dat stats+0x{FIELD_OFF:02X} pour Axel Blaze (entry {ENTRY_IDX}) :")
    do_patch(restore)


if __name__ == "__main__":
    main()

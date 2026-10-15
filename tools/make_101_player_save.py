"""Cree une copie de test avec Luca dans l'emplacement de membre numero 101."""
import struct
import zlib
from pathlib import Path


SOURCE = Path("saves/test_luca.sav")
OUTPUT = Path("saves/test_luca_101.sav")
ROSTER_START = 0x5334
OLD_CAPACITY = 100
LUCA_CHARACTER_ID = 2931  # 0x0B73
LUCA_UNITBASE_INDEX = 2064
FLAGS = 0x3101  # format d'une fiche de joueur possede standard
BITFIELDS = (0x0600, 0x072C, 0x0858)
CRCS = ((0x44, 0xC0, 0x7F4C), (0x40, 0x44, 0xC0), (0x00, 0x04, 0x40))


def fix_crcs(data):
    for at, begin, end in CRCS:
        struct.pack_into("<I", data, at, zlib.crc32(data[begin:end]))


def main():
    source = SOURCE.read_bytes()
    data = bytearray(source)
    slot = ROSTER_START + OLD_CAPACITY * 4
    if data[slot:slot + 4] != b"\0\0\0\0":
        raise ValueError(f"le 101e emplacement n'est pas libre a {slot:#x}")
    struct.pack_into("<I", data, slot, (LUCA_CHARACTER_ID << 16) | FLAGS)
    for base in BITFIELDS:
        data[base + (LUCA_UNITBASE_INDEX >> 3)] |= 1 << (LUCA_UNITBASE_INDEX & 7)
    fix_crcs(data)
    OUTPUT.write_bytes(data)
    print(f"Sauvegarde : {OUTPUT}")
    print(f"101e entree a {slot:#06x}: {struct.unpack_from('<I', data, slot)[0]:#010x}")
    print("Source originale non modifiee")


if __name__ == "__main__":
    main()

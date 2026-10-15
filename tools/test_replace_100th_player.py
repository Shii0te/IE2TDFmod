"""Remplace le 100e membre par Luca pour valider la table de sauvegarde."""
import struct
import zlib
from pathlib import Path


SOURCE = Path("saves/test_luca.sav")
OUTPUT = Path("saves/test_luca_remplace_100.sav")
ROSTER_START = 0x5334
SLOT_INDEX = 99
LUCA_CHARACTER_ID = 2931
FLAGS = 0x3101
CRCS = ((0x44, 0xC0, 0x7F4C), (0x40, 0x44, 0xC0), (0x00, 0x04, 0x40))


def main():
    data = bytearray(SOURCE.read_bytes())
    offset = ROSTER_START + SLOT_INDEX * 4
    before = struct.unpack_from("<I", data, offset)[0]
    struct.pack_into("<I", data, offset, (LUCA_CHARACTER_ID << 16) | FLAGS)
    for at, begin, end in CRCS:
        struct.pack_into("<I", data, at, zlib.crc32(data[begin:end]))
    OUTPUT.write_bytes(data)
    print(f"Sauvegarde : {OUTPUT}")
    print(f"Entree 100 a {offset:#x}: {before:#010x} -> {struct.unpack_from('<I', data, offset)[0]:#010x}")


if __name__ == "__main__":
    main()

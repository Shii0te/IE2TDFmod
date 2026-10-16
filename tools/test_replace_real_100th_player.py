"""Remplace l'identifiant de la vraie 100e fiche de joueur par Luca."""
import struct
import zlib
from pathlib import Path


SOURCE = Path("saves/test_luca.sav")
OUTPUT = Path("saves/test_luca_vraie_fiche_100.sav")
PLAYER_TABLE = 0x13F0
PLAYER_SIZE = 0x70
CHARACTER_ID_OFFSET = 0x0C
LUCA_CHARACTER_ID = 2931
CRCS = ((0x44, 0xC0, 0x7F4C), (0x40, 0x44, 0xC0), (0x00, 0x04, 0x40))


def main():
    data = bytearray(SOURCE.read_bytes())
    offset = PLAYER_TABLE + 99 * PLAYER_SIZE + CHARACTER_ID_OFFSET
    before = struct.unpack_from("<H", data, offset)[0]
    if before != 2925:  # Sabrina Carow
        raise ValueError(f"100e fiche inattendue: {before}")
    struct.pack_into("<H", data, offset, LUCA_CHARACTER_ID)
    for at, begin, end in CRCS:
        struct.pack_into("<I", data, at, zlib.crc32(data[begin:end]))
    OUTPUT.write_bytes(data)
    print(f"Sauvegarde : {OUTPUT}")
    print(f"ID de la fiche 100 : {before} -> {LUCA_CHARACTER_ID}")


if __name__ == "__main__":
    main()

"""Sonde le verrou de recrutement apres extension du tableau principal a 112."""
import struct
from pathlib import Path

import ndspy.code
import ndspy.rom


SOURCE = Path("rom/build/test_limite_joueurs_112.nds")
OUTPUT = Path("rom/build/test_limite_joueurs_112_recrutement.nds")
OVERLAY_ID = 59
ADDRESS = 0x0216B12C


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(SOURCE))
    overlays = rom.loadArm9Overlays()
    ov = overlays[OVERLAY_ID]
    data = bytearray(ov.data)
    off = ADDRESS - ov.ramAddress
    old = struct.unpack_from("<I", data, off)[0]
    if old != 0xE3500064:  # cmp r0, #100
        raise ValueError(f"instruction inattendue: {old:#010x}")
    struct.pack_into("<I", data, off, 0xE3500070)  # cmp r0, #112
    ov.data = bytes(data)
    rom.files[ov.fileID] = ov.save(compress=True)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    rom.saveToFile(str(OUTPUT))
    print(f"ROM : {OUTPUT}")
    print("Verrou de l'ecran Ajout de membre : 100 -> 112")


if __name__ == "__main__":
    main()

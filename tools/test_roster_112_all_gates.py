"""Sonde large des bornes de 100 joueurs encore utilisees par les menus."""
import struct
from pathlib import Path

import ndspy.code
import ndspy.rom


SOURCE = Path("rom/build/test_limite_joueurs_112_recrutement.nds")
OUTPUT = Path("rom/build/test_limite_joueurs_112_tous_verrous.nds")

# Bornes restantes des parcours de joueurs. Les instructions deja modifiees
# dans les etapes precedentes ne figurent pas ici.
PATCHES = {
    3: [0x02114184, 0x021174C4],
    59: [0x02169590, 0x0216B060, 0x0216CA00],
}


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(SOURCE))
    overlays = rom.loadArm9Overlays()
    done = []
    for oid, addresses in PATCHES.items():
        ov = overlays[oid]
        data = bytearray(ov.data)
        for address in addresses:
            off = address - ov.ramAddress
            word = struct.unpack_from("<I", data, off)[0]
            if word & 0xFFF != 0x64:
                raise ValueError(f"instruction inattendue a {address:#x}: {word:#x}")
            struct.pack_into("<I", data, off, (word & ~0xFFF) | 0x70)
            done.append(address)
        ov.data = bytes(data)
        rom.files[ov.fileID] = ov.save(compress=True)

    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    rom.saveToFile(str(OUTPUT))
    print(f"ROM : {OUTPUT}")
    print(f"Bornes supplementaires 100 -> 112 : {len(done)}")


if __name__ == "__main__":
    main()

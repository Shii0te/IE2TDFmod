"""Sonde la capacite du tableau principal en la reduisant sans depassement."""
import argparse
import struct
from pathlib import Path

import ndspy.code
import ndspy.rom


# Instructions qui chargent, bornent ou parcourent le tableau de joueurs du club.
# Le switch 0x02102060 et les constantes sans rapport sont volontairement exclus.
PATCHES = {
    3: [
        0x02111C6C,  # nombre maximal lu depuis la sauvegarde
        0x02111D04, 0x02111D0C,
        0x02111E68, 0x02111E70,
        0x02114184,
        0x02117124,
        0x021173C4, 0x021173FC, 0x0211745C, 0x021174C4,
    ],
    59: [0x02169590, 0x0216B060, 0x0216B12C, 0x0216CA00],
}


def replace_simple_immediate(word, old, new):
    """Ces instructions ARM encodent ici l'immediat 8 bits sans rotation."""
    if word & 0xFFF != old:
        raise ValueError(f"Instruction non compatible : {word:#010x}")
    return (word & ~0xFFF) | new


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path,
                   default=Path("rom/build/test_luca_rue_defis.nds"))
    p.add_argument("--output", type=Path,
                   default=Path("rom/build/test_limite_club_coeur_20.nds"))
    p.add_argument("--limit", type=int, default=20)
    args = p.parse_args()
    if not 1 <= args.limit < 100:
        p.error("La sonde de reduction accepte une limite de 1 a 99")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    overlays = rom.loadArm9Overlays()
    for overlay_id, addresses in PATCHES.items():
        overlay = overlays[overlay_id]
        data = bytearray(overlay.data)
        for address in addresses:
            offset = address - overlay.ramAddress
            word = struct.unpack_from("<I", data, offset)[0]
            struct.pack_into("<I", data, offset,
                             replace_simple_immediate(word, 100, args.limit))
        overlay.data = bytes(data)
        rom.files[overlay.fileID] = overlay.save(compress=True)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Table principale et parcours : 100 -> {args.limit} ({sum(map(len, PATCHES.values()))} instructions)")


if __name__ == "__main__":
    main()

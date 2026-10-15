"""Etend le tableau principal des joueurs possedes de 100 a 112.

L'ecran de liste possede deja sept pages de seize lignes. Le tableau de
pointeurs se termine normalement a 0xA44, juste avant deux compteurs. Les
douze nouvelles entrees occupent 0x30 octets : les compteurs sont donc
deplaces dans la zone libre a 0xA74/0xA78.
"""
import argparse
import struct
from pathlib import Path

import ndspy.code
import ndspy.rom


OVERLAY_ID = 3
OLD_LIMIT = 100
NEW_LIMIT = 112


def patch_word(data, base, address, expected, replacement):
    off = address - base
    actual = struct.unpack_from("<I", data, off)[0]
    if actual != expected:
        raise ValueError(
            f"instruction inattendue a {address:#010x}: "
            f"{actual:#010x} (attendu {expected:#010x})"
        )
    struct.pack_into("<I", data, off, replacement)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path,
                   default=Path("rom/build/test_luca_rue_defis.nds"))
    p.add_argument("--output", type=Path,
                   default=Path("rom/build/test_limite_joueurs_112.nds"))
    args = p.parse_args()

    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    overlays = rom.loadArm9Overlays()
    ov = overlays[OVERLAY_ID]
    data = bytearray(ov.data)
    base = ov.ramAddress

    patches = {
        # Initialisation : tampon u16[112], lecture de 112 identifiants,
        # remise a zero de 112 pointeurs.
        0x02111C4C: (0xE24DD0CC, 0xE24DD0E4),
        0x02111C6C: (0xE3A03064, 0xE3A03070),
        0x02111C88: (0xE3A02E19, 0xE3A02F70),  # 0x190 -> 0x1C0
        0x02111C94: (0xD28DD0CC, 0xD28DD0E4),
        0x02111CE4: (0xE28DD0CC, 0xE28DD0E4),

        # Compteurs places apres les 112 pointeurs.
        0x02111C98: (0xE5887A44, 0xE5887A74),
        0x02111C9C: (0xE5887A48, 0xE5887A78),
        0x02111CC0: (0xE5981A44, 0xE5981A74),
        0x02111CCC: (0xE5980A44, 0xE5980A74),
        0x02111CD4: (0xE5880A44, 0xE5880A74),

        # Bornes des pages et parcours du tableau de pointeurs.
        0x02111D04: (0xE3570064, 0xE3570070),
        0x02111D0C: (0xC3A07064, 0xC3A07070),
        0x02111E68: (0xE3580064, 0xE3580070),
        0x02111E70: (0xC3A08064, 0xC3A08070),
        0x02117124: (0xE3560064, 0xE3560070),
        0x021173C4: (0xE3530064, 0xE3530070),
        0x021173FC: (0xE3510064, 0xE3510070),
        0x0211745C: (0xE3500064, 0xE3500070),
    }
    for address, (expected, replacement) in patches.items():
        patch_word(data, base, address, expected, replacement)

    ov.data = bytes(data)
    rom.files[ov.fileID] = ov.save(compress=True)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print("Table principale : 100 -> 112 joueurs")
    print(f"Instructions modifiees : {len(patches)}")


if __name__ == "__main__":
    main()

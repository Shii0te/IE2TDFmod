"""Modifie uniquement le verrou d'ajout a 100 joueurs pour l'identifier en jeu.

Le premier essai utilise volontairement une limite plus basse. L'augmenter sans
deplacer le tableau de 100 pointeurs ecrirait dans les champs suivants.
"""
import argparse
import struct
from pathlib import Path

import ndspy.code
import ndspy.rom


OVERLAY_ID = 59
CHECK_ADDRESS = 0x0216B12C  # cmp r0, #100 dans la fonction qui ajoute au tableau


def arm_cmp_r0_immediate(value):
    if not 0 <= value <= 255:
        raise ValueError("Cette sonde accepte une constante ARM de 0 a 255")
    return struct.pack("<I", 0xE3500000 | value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("rom/build/test_luca_rue_defis.nds"))
    parser.add_argument("--output", type=Path,
                        default=Path("rom/build/test_limite_club_20.nds"))
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.limit < 100:
        parser.error("Pour cette sonde sure, choisir une limite entre 1 et 99")
    if args.input.resolve() == args.output.resolve():
        parser.error("La sortie doit etre differente de l'entree")

    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    overlays = rom.loadArm9Overlays()
    overlay = overlays[OVERLAY_ID]
    offset = CHECK_ADDRESS - overlay.ramAddress
    original = struct.unpack_from("<I", overlay.data, offset)[0]
    if original != 0xE3500064:
        parser.error(f"Instruction inattendue a {CHECK_ADDRESS:#x}: {original:#010x}")
    data = bytearray(overlay.data)
    data[offset:offset + 4] = arm_cmp_r0_immediate(args.limit)
    overlay.data = bytes(data)
    rom.files[overlay.fileID] = overlay.save(compress=True)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Sonde : verrou d'ajout {100} -> {args.limit} a {CHECK_ADDRESS:#x}")


if __name__ == "__main__":
    main()

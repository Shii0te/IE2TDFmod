"""Étend la liste des joueurs à 112 places, sauvegarde comprise."""
import struct
from pathlib import Path

import ndspy.code
import ndspy.codeCompression as cc
import ndspy.rom

SOURCE = Path("rom/build/test_luca_rue_defis.nds")
OUTPUT = Path("rom/build/test_limite_112_pagination_v4.nds")


def patch(data, base, address, expected, replacement):
    off = address - base
    actual = struct.unpack_from("<I", data, off)[0]
    if actual != expected:
        raise ValueError(f"{address:#x}: {actual:#010x}, attendu {expected:#010x}")
    struct.pack_into("<I", data, off, replacement)


def branch(source, target, link=False):
    """Encode un B/BL ARM avec condition AL."""
    delta = target - (source + 8)
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError("branche ARM hors portée")
    return (0xEB000000 if link else 0xEA000000) | ((delta >> 2) & 0xFFFFFF)


def words(data, base, address, values):
    off = address - base
    struct.pack_into("<" + "I" * len(values), data, off, *values)



def apply_roster_112(rom):
    """Apply the verified 112-player patch; return False if already present."""
    main_check = ndspy.code.MainCodeFile(
        rom.arm9, rom.arm9RamAddress, rom.arm9CodeSettingsPointerAddress)
    section = next(s for s in main_check.sections if s.ramAddress == 0x02000000)
    marker = struct.unpack_from("<I", section.data, 0x0207C63C - 0x02000000)[0]
    if marker == 0xE3500070:
        autoload_check = next(s for s in main_check.sections if s.ramAddress == 0x01FF8000)
        if struct.unpack_from('<I',autoload_check.data,0x01FFDBD8-0x01FF8000)[0] != 0xE3500070:
            raise ValueError("Correctif de capacité 112 incomplet : recrutement")
        for address,expected in ((0x0206EBA8,0xE35A0070),(0x0206EDA0,0xE3540070)):
            if struct.unpack_from('<I',section.data,address-0x02000000)[0] != expected:
                raise ValueError("Correctif de capacité 112 incomplet : sauvegarde")
        overlays_check = rom.loadArm9Overlays()
        checks = ((3, 0x02111C6C, 0xE3A03070),
                  (50, 0x02169968, None),
                  (50, 0x0216A6CC, 0xE3A00004),
                  (59, 0x02169590, None))
        for oid, address, exact in checks:
            ov = overlays_check[oid]
            word = struct.unpack_from("<I", ov.data, address - ov.ramAddress)[0]
            if (word != exact if exact is not None else word & 0xFFF != 0x70):
                raise ValueError("Correctif de capacité 112 partiellement présent dans la ROM")
        return False
    if marker != 0xE3500064:
        raise ValueError("ROM incompatible avec le correctif de capacité 112")

    # Contrôle secondaire commun à l'ajout d'un membre, puis les deux fonctions
    # qui cherchent réellement un emplacement libre. Ces dernières résident dans
    # la section autoloadée à 0x01FF8000 et renvoyaient encore -1 à 100 membres.
    main = ndspy.code.MainCodeFile(
        rom.arm9, rom.arm9RamAddress, rom.arm9CodeSettingsPointerAddress
    )
    sections = {section.ramAddress: section for section in main.sections}
    implicit = sections[0x02000000].data
    autoload = sections[0x01FF8000].data
    patch(implicit, 0x02000000, 0x0207C63C, 0xE3500064, 0xE3500070)
    # Verrou principal de la création : à 100 membres, la fonction quittait ici
    # avant d'initialiser la fiche et son drapeau « possédé ».
    patch(autoload, 0x01FF8000, 0x01FFDBD8, 0xE3500064, 0xE3500070)
    patch(autoload, 0x01FF8000, 0x01FFDEAC, 0xE3500064, 0xE3500070)
    patch(autoload, 0x01FF8000, 0x01FFDF78, 0xE3500064, 0xE3500070)

    # Persistance des joueurs 101 à 112. Les 100 fiches historiques restent dans
    # leur bloc d'origine. Les 12 fiches supplémentaires occupent 0x7000..0x753F
    # dans le .sav, une zone libre couverte par le checksum principal.
    CLEAR_EXTRA = 0x020A7E60
    SAVE_DEST = 0x020A7E88
    LOAD_DEST = 0x020AED80
    MEMSET = 0x020092B4

    # Petit espace inutilisé dans l'ARM9, contrôlé avant utilisation.
    cave_off = CLEAR_EXTRA - 0x02000000
    if any(implicit[cave_off:cave_off + 0x78]):
        raise ValueError("l'espace réservé au code de sauvegarde n'est plus libre")
    load_cave_off = LOAD_DEST - 0x02000000
    if any(implicit[load_cave_off:load_cave_off + 0x30]):
        raise ValueError("l'espace réservé au code de chargement n'est plus libre")

    # Efface les 12 fiches étendues avant de reconstruire la liste sauvegardée, puis
    # restitue l'instruction originale attendue par la fonction appelante.
    words(implicit, 0x02000000, CLEAR_EXTRA, [
        0xE92D400E,             # push {r1-r3, lr}
        0xE59F0018,             # ldr r0, [pc, #0x18] -> 0x6F40
        0xE0850000,             # add r0, r5, r0
        0xE3A01000,             # mov r1, #0
        0xE3A02054,             # mov r2, #0x54
        0xE1A02202,             # lsl r2, r2, #4 -> 0x540
        branch(CLEAR_EXTRA + 24, MEMSET, True),
        0xE2850FCE,             # add r0, r5, #0x338 (instruction remplacée)
        0xE8BD800E,             # pop {r1-r3, pc}
        0x00006F40,
    ])

    # Calcule la destination d'écriture : bloc historique pour 0..99, puis
    # extension + (indice-100)*0x70. r4 contient déjà la taille 0x70.
    words(implicit, 0x02000000, SAVE_DEST, [
        0xE35A0064,             # cmp sl, #100
        0xBA000004,             # blt normal
        0xE24AC064,             # sub ip, sl, #100
        0xE59F1010,             # ldr r1, [pc, #0x10]
        0xE0851001,             # add r1, r5, r1
        0xE021149C,             # mla r1, ip, r4, r1
        0xE12FFF1E,             # bx lr
        0xE021549A,             # normal: mla r1, sl, r4, r5
        0xE12FFF1E,             # bx lr
        0x00005C08,
    ])

    # Même sélection pendant le chargement. r7 contient déjà la taille 0x70.
    words(implicit, 0x02000000, LOAD_DEST, [
        0xE3540064,             # cmp r4, #100
        0xBA000004,             # blt normal
        0xE244C064,             # sub ip, r4, #100
        0xE59FA010,             # ldr sl, [pc, #0x10]
        0xE089A00A,             # add sl, sb, sl
        0xE02AA79C,             # mla sl, ip, r7, sl
        0xE12FFF1E,             # bx lr
        0xE02A9794,             # normal: mla sl, r4, r7, sb
        0xE12FFF1E,             # bx lr
        0x00005C08,
    ])

    patch(implicit, 0x02000000, 0x0206EB50, 0xE2850FCE,
          branch(0x0206EB50, CLEAR_EXTRA, True))
    patch(implicit, 0x02000000, 0x0206EBA8, 0xE35A0064, 0xE35A0070)
    patch(implicit, 0x02000000, 0x0206EBB4, 0xE021549A,
          branch(0x0206EBB4, SAVE_DEST, True))
    patch(implicit, 0x02000000, 0x0206ED64, 0xE02A9794,
          branch(0x0206ED64, LOAD_DEST, True))
    patch(implicit, 0x02000000, 0x0206EDA0, 0xE3540064, 0xE3540070)
    rom.arm9 = main.save(compress=True)

    overlays = rom.loadArm9Overlays()

    # Écran Joueurs. On réserve physiquement 112 entrées dans ses tampons, mais
    # toutes ses bornes logiques s'arrêtent à 112.
    ov = overlays[3]
    d = bytearray(ov.data)
    layout = {
        0x02111C4C: (0xE24DD0CC, 0xE24DD0E4),
        0x02111C6C: (0xE3A03064, 0xE3A03070),
        0x02111C88: (0xE3A02E19, 0xE3A02F70),
        0x02111C94: (0xD28DD0CC, 0xD28DD0E4),
        0x02111CE4: (0xE28DD0CC, 0xE28DD0E4),
        0x02111C98: (0xE5887A44, 0xE5887A74),
        0x02111C9C: (0xE5887A48, 0xE5887A78),
        0x02111CC0: (0xE5981A44, 0xE5981A74),
        0x02111CCC: (0xE5980A44, 0xE5980A74),
        0x02111CD4: (0xE5880A44, 0xE5880A74),
    }
    limits = [
        0x02111D04, 0x02111D0C, 0x02111E68, 0x02111E70,
        0x02114184, 0x02117124, 0x021173C4, 0x021173FC,
        0x0211745C, 0x021174C4,
    ]
    for address, values in layout.items():
        patch(d, ov.ramAddress, address, *values)
    for address in limits:
        off = address - ov.ramAddress
        word = struct.unpack_from("<I", d, off)[0]
        if word & 0xFFF != 0x64:
            raise ValueError(f"borne inattendue à {address:#x}: {word:#010x}")
        struct.pack_into("<I", d, off, (word & ~0xFFF) | 0x70)
    ov.data = bytes(d)

    # Overlay du menu d'ajout/recrutement : c'est ici que se trouve le verrou qui
    # grise réellement le bouton lorsque le club possède 100 membres.
    ov = overlays[59]
    d = bytearray(ov.data)
    for address in [0x02169590, 0x0216B060, 0x0216B12C, 0x0216CA00]:
        off = address - ov.ramAddress
        word = struct.unpack_from("<I", d, off)[0]
        if word & 0xFFF != 0x64:
            raise ValueError(f"borne inattendue à {address:#x}: {word:#010x}")
        struct.pack_into("<I", d, off, (word & ~0xFFF) | 0x70)
    ov.data = bytes(d)

    # Écran « Ajout de membre » réellement utilisé par le menu montré en jeu.
    # Ces contrôles déterminent l'état grisé du bouton et le message de capacité.
    ov = overlays[50]
    d = bytearray(ov.data)
    for address in [0x02169968, 0x0216B000, 0x0216B004, 0x0216D6FC, 0x0216D708]:
        off = address - ov.ramAddress
        word = struct.unpack_from("<I", d, off)[0]
        if word & 0xFFF != 0x64:
            raise ValueError(f"borne inattendue à {address:#x}: {word:#010x}")
        struct.pack_into("<I", d, off, (word & ~0xFFF) | 0x70)

    # Pagination de l'écran « Ajout de membre » : l'original calcule un modulo 13
    # avec une multiplication magique spécifique à 13. Remplacer seulement le
    # diviseur casse ce calcul. Pour 14 pages, un test direct suffit puisque la
    # page courante est toujours comprise entre 0 et 13.
    left_expected = [
        0xE282500C, 0xE59FC03C, 0xE1A02FA5, 0xE0C6359C,
        0xE0826146, 0xE3A0C00D, 0xE0C3269C, 0xE0456002,
    ]
    left_fixed = [
        0xE282500D,             # r5 = page + 13
        0xE355000E,             # cmp r5, #14
        0xA245600E,             # subge r6, r5, #14
        0xB1A06005,             # movlt r6, r5
        0xE1A00000, 0xE1A00000, 0xE1A00000, 0xE1A00000,
    ]
    right_expected = [
        0xE2825001, 0xE59FC03C, 0xE1A02FA5, 0xE0C6359C,
        0xE0826146, 0xE3A0C00D, 0xE0C3269C, 0xE0456002,
    ]
    right_fixed = [
        0xE2825001,             # r5 = page + 1
        0xE355000E,             # cmp r5, #14
        0xA245600E,             # subge r6, r5, #14
        0xB1A06005,             # movlt r6, r5
        0xE1A00000, 0xE1A00000, 0xE1A00000, 0xE1A00000,
    ]
    for address, expected, replacement in [
        (0x0216CFBC, left_expected, left_fixed),
        (0x0216D028, right_expected, right_fixed),
    ]:
        off = address - ov.ramAddress
        actual = list(struct.unpack_from("<8I", d, off))
        if actual != expected:
            raise ValueError(f"calcul de pagination inattendu à {address:#x}")
        struct.pack_into("<8I", d, off, *replacement)

    # Le total affiché à droite de la barre de pages n'est pas calculé : la
    # routine de construction de l'interface instancie littéralement les sprites
    # « 1 » et « 3 ». La navigation comporte maintenant 14 pages, donc remplace
    # uniquement le second chiffre statique par le sprite « 4 ».
    patch(d, ov.ramAddress, 0x0216A6CC, 0xE3A00003, 0xE3A00004)
    ov.data = bytes(d)

    for ov in overlays.values():
        rom.files[ov.fileID] = ov.save(compress=ov.compressed)
    rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)
    return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    changed = apply_roster_112(rom)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(args.output)
    print("Capacité: 112 (appliquée)" if changed else "Capacité: 112 (déjà présente)")


if __name__ == "__main__":
    main()

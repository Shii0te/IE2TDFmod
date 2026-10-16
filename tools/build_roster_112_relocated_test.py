"""Construit un test qui relocalise réellement la table des joueurs à 112 places.

Ce premier palier valide la mémoire d'exécution et l'ajout du 101e membre.
Les douze fiches supplémentaires ne sont pas encore sérialisées dans la save.
"""
import struct
from pathlib import Path

import ndspy.code
import ndspy.codeCompression as cc
import ndspy.rom


SOURCE = Path("rom/build/test_luca_rue_defis.nds")
OUTPUT = Path("rom/build/test_limite_112_table_deplacee_v2.nds")

ARM9_BASE = 0x02000000
OLD_BASE = 0x020CAF30
OLD_COUNT = 100
NEW_COUNT = 112
STRIDE = 0x70
OLD_END = OLD_BASE + OLD_COUNT * STRIDE

# Tous les overlays ARM9 finissent au plus tard à 0x021868E0 dans cette ROM.
# Ce bloc devient de la mémoire statique réservée, donc le tas ne l'écrasera pas.
NEW_BASE = 0x02187000
NEW_END = NEW_BASE + NEW_COUNT * STRIDE


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def set_word_at_addr(data, base, addr, expected, replacement):
    off = addr - base
    got = u32(data, off)
    if got != expected:
        raise ValueError(f"{addr:#010x}: lu {got:#010x}, attendu {expected:#010x}")
    struct.pack_into("<I", data, off, replacement)


def relocate_literals(data):
    """Déplace toute constante pointant dans l'ancienne table de 0x2BC0 octets."""
    changed = 0
    for off in range(0, len(data) - 3, 4):
        value = u32(data, off)
        if OLD_BASE <= value < OLD_END:
            struct.pack_into("<I", data, off, NEW_BASE + value - OLD_BASE)
            changed += 1
    return changed


rom = ndspy.rom.NintendoDSRom.fromFile(str(SOURCE))
arm9 = bytearray(cc.decompress(rom.arm9))

# La fin du BSS doit rester intacte : l'étendre traverserait la zone des
# overlays et bloque le chargement d'une partie. Le bloc est placé après le
# dernier overlay pour ce test de chargement.
main = ndspy.code.MainCodeFile(bytes(arm9), ARM9_BASE, rom.arm9CodeSettingsPointerAddress)
settings = main.codeSettingsOffs
if settings is None:
    raise RuntimeError("Module Parameters ARM9 introuvables")
old_bss_end = u32(arm9, settings + 0x10)
if old_bss_end != 0x020FCE40:
    raise ValueError(f"fin BSS inattendue: {old_bss_end:#010x}")

arm9_refs = relocate_literals(arm9)

# Refus central de recrutement quand le compteur atteint la capacité.
set_word_at_addr(arm9, ARM9_BASE, 0x0207C63C, 0xE3500064, 0xE3500070)

overlays = rom.loadArm9Overlays()
overlay_refs = 0
for ov in overlays.values():
    data = bytearray(ov.data)
    overlay_refs += relocate_literals(data)
    ov.data = bytes(data)

# Menu Joueurs : tampon d'identifiants, table de pointeurs et bornes de pages.
ov = overlays[3]
data = bytearray(ov.data)
menu_patches = {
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
    0x02111D04: (0xE3570064, 0xE3570070),
    0x02111D0C: (0xC3A07064, 0xC3A07070),
    0x02111E68: (0xE3580064, 0xE3580070),
    0x02111E70: (0xC3A08064, 0xC3A08070),
    0x02117124: (0xE3560064, 0xE3560070),
    0x021173C4: (0xE3530064, 0xE3530070),
    0x021173FC: (0xE3510064, 0xE3510070),
    0x0211745C: (0xE3500064, 0xE3500070),
}
for addr, (old, new) in menu_patches.items():
    set_word_at_addr(data, ov.ramAddress, addr, old, new)
ov.data = bytes(data)

if arm9_refs < 10 or overlay_refs < 10:
    raise RuntimeError(f"trop peu de références déplacées: ARM9={arm9_refs}, overlays={overlay_refs}")

rom.arm9 = cc.compress(bytes(arm9), isArm9=True)
for ov in overlays.values():
    rom.files[ov.fileID] = ov.save(compress=ov.compressed)
rom.arm9OverlayTable = ndspy.code.saveOverlayTable(overlays)

rom.saveToFile(str(OUTPUT))
print(OUTPUT)
print(f"table {OLD_BASE:#010x}..{OLD_END:#010x} -> {NEW_BASE:#010x}..{NEW_END:#010x}")
print(f"références déplacées: ARM9={arm9_refs}, overlays={overlay_refs}")
print(f"BSS conservé: {old_bss_end:#010x}")

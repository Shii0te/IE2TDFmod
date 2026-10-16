"""Construit le premier test 112 qui modifie le vrai verrou de recrutement.

Ce test agrandit aussi le tableau temporaire du menu principal. Il ne change
pas encore la disposition permanente des fiches dans la sauvegarde.
"""
import struct
from pathlib import Path

import ndspy.code
import ndspy.codeCompression as cc
import ndspy.rom


SOURCE = Path("rom/build/test_luca_rue_defis.nds")
OUTPUT = Path("rom/build/test_limite_112_coeur_v2.nds")


def word(data, base, addr):
    return struct.unpack_from("<I", data, addr - base)[0]


def patch(data, base, addr, old, new):
    got = word(data, base, addr)
    if got != old:
        raise ValueError(f"{addr:#x}: {got:#010x}, attendu {old:#010x}")
    struct.pack_into("<I", data, addr - base, new)


rom = ndspy.rom.NintendoDSRom.fromFile(str(SOURCE))

# ARM9 : vrai refus quand le nombre de joueurs possedes atteint 100.
arm9 = bytearray(cc.decompress(rom.arm9))
patch(arm9, 0x02000000, 0x0207C63C, 0xE3500064, 0xE3500070)
# L'ARM9 conserve son prefixe non compresse de 0x4000 octets. Sans ce mode,
# la console ne peut pas executer le point d'entree et reste noire au boot.
rom.arm9 = cc.compress(bytes(arm9), isArm9=True)

# Overlay 3 : le tableau de pointeurs et le tampon d'identifiants utilises par
# les sept pages. Les deux compteurs qui suivaient les 100 pointeurs sont
# deplaces apres les 112 pointeurs.
ovs = rom.loadArm9Overlays()
ov = ovs[3]
d = bytearray(ov.data)
b = ov.ramAddress
patches = {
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
for addr, (old, new) in patches.items():
    patch(d, b, addr, old, new)
ov.data = bytes(d)
rom.files[ov.fileID] = ov.save(compress=True)
rom.arm9OverlayTable = ndspy.code.saveOverlayTable(ovs)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
rom.saveToFile(str(OUTPUT))
print(OUTPUT)
print(f"ARM9 decompresse: {len(arm9):#x}; ARM9 recompresse: {len(rom.arm9):#x}")

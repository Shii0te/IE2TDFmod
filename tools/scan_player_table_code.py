"""Repere les acces ARM a la table des 100 fiches joueur.

Cherche les constantes structurelles connues (0x1338, 0x2bc0, 0x70, 100)
dans l'ARM9 et les overlays, puis imprime le contexte des groupes pertinents.
"""
from pathlib import Path
import struct

import ndspy.rom
import ndspy.codeCompression as cc
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM


ROM = Path("rom/original/jeu.nds")


def disasm(name, base, data):
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.skipdata = True
    ins = list(md.disasm(data, base))
    interesting = []
    for i, x in enumerate(ins):
        s = f"{x.mnemonic} {x.op_str}".lower()
        if any(v in s for v in ("#0x1338", "#0x2bc0")):
            interesting.append(i)
            continue
        if "#0x64" in s:
            lo, hi = max(0, i - 12), min(len(ins), i + 13)
            ctx = "\n".join(f"{y.mnemonic} {y.op_str}".lower() for y in ins[lo:hi])
            if "#0x70" in ctx or "#0x1338" in ctx or "#0x2bc0" in ctx:
                interesting.append(i)
    # Merge nearby hits.
    groups = []
    for i in interesting:
        a, b = max(0, i - 14), min(len(ins), i + 15)
        if groups and a <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], b)
        else:
            groups.append([a, b])
    for a, b in groups:
        print(f"\n=== {name} 0x{ins[a].address:08X}-0x{ins[b-1].address:08X} ===")
        for x in ins[a:b]:
            print(f"{x.address:08X}: {x.bytes.hex():8s}  {x.mnemonic:8s} {x.op_str}")


rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM))
arm9 = bytes(cc.decompress(rom.arm9))
disasm("arm9", 0x02000000, arm9)
for oid, ov in rom.loadArm9Overlays().items():
    data = bytes(cc.decompress(ov.data) if ov.compressed else ov.data)
    disasm(f"ov{oid}", ov.ramAddress, data)

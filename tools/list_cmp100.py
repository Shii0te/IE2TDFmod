"""Liste les comparaisons ARM contre 100 avec leur fonction et leur contexte."""
import ndspy.rom
import ndspy.codeCompression as cc
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
bins = [("arm9", 0x02000000, bytes(cc.decompress(rom.arm9)))]
for oid, ov in rom.loadArm9Overlays().items():
    bins.append((f"ov{oid}", ov.ramAddress,
                 bytes(cc.decompress(ov.data) if ov.compressed else ov.data)))

for name, base, data in bins:
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM); md.skipdata = True
    ins = list(md.disasm(data, base))
    for i, x in enumerate(ins):
        if x.mnemonic.startswith("cmp") and "#0x64" in x.op_str:
            # Previous push is a useful approximation of function start.
            a = i
            while a and i-a < 80 and ins[a].mnemonic != "push":
                a -= 1
            b = min(len(ins), i + 13)
            print(f"\n=== {name} hit={x.address:#010x} start~={ins[a].address:#010x} ===")
            for y in ins[max(a, i-18):b]:
                print(f"{y.address:08X}: {y.bytes.hex():8s}  {y.mnemonic:8s} {y.op_str}")

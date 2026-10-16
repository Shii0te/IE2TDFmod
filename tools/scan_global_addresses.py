"""Liste les adresses globales chargees par LDR literal dans une plage RAM."""
import struct
import ndspy.rom
import ndspy.codeCompression as cc
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_OP_MEM, ARM_REG_PC

LO, HI = 0x020CA000, 0x020CF000
rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
bins = [("arm9", 0x02000000, bytes(cc.decompress(rom.arm9)))]
for oid, ov in rom.loadArm9Overlays().items():
    bins.append((f"ov{oid}", ov.ramAddress,
                 bytes(cc.decompress(ov.data) if ov.compressed else ov.data)))

for name, base, data in bins:
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM); md.detail = True; md.skipdata = True
    for x in md.disasm(data, base):
        if not x.mnemonic.startswith("ldr") or len(x.operands) < 2:
            continue
        op = x.operands[1]
        if op.type != ARM_OP_MEM or op.mem.base != ARM_REG_PC:
            continue
        lit = ((x.address + 8) & ~3) + op.mem.disp
        off = lit - base
        if 0 <= off <= len(data)-4:
            val = struct.unpack_from("<I", data, off)[0]
            if LO <= val < HI:
                print(f"{val:08X} <- {name}:{x.address:08X} literal@{lit:08X}")

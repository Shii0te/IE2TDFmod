"""Inventorie les limites et champs memoire lies aux 100 joueurs possedes."""
import struct
from pathlib import Path

import ndspy.rom
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_OP_MEM, ARM_OP_IMM


ROM = Path("rom/build/test_luca_rue_defis.nds")


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM))
    overlays = rom.loadArm9Overlays()
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    for oid in (3, 59):
        ov = overlays[oid]
        print(f"\noverlay {oid}: {ov.ramAddress:#010x}..{ov.ramAddress + len(ov.data):#010x}")
        for ins in md.disasm(ov.data, ov.ramAddress):
            hit = False
            why = []
            for op in ins.operands:
                if op.type == ARM_OP_MEM and 0x880 <= op.mem.disp <= 0xB00:
                    hit = True
                    why.append(f"disp={op.mem.disp:#x}")
            if ins.address in range(0x02111C40, 0x02111F00):
                hit = True
                why.append("init")
            if hit:
                raw = struct.unpack_from("<I", ov.data, ins.address - ov.ramAddress)[0]
                print(f"{ins.address:08X} {raw:08X}  {ins.mnemonic:8} {ins.op_str:28} {' '.join(why)}")


if __name__ == "__main__":
    main()

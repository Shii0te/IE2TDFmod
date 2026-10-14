"""
Desassemble l'ARM9 decompresse (ROM originale, base 0x02000000).
Usage: python tools/disasm.py <adresse_hex> <nb_octets> [thumb]
"""
import sys
import ndspy.rom, ndspy.codeCompression as cc
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB

BASE = 0x02000000
rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
arm9 = cc.decompress(rom.arm9)

addr = int(sys.argv[1], 16)
size = int(sys.argv[2], 0)
mode = CS_MODE_THUMB if len(sys.argv) > 3 and sys.argv[3] == "thumb" else CS_MODE_ARM
md = Cs(CS_ARCH_ARM, mode)
off = addr - BASE
for ins in md.disasm(bytes(arm9[off:off+size]), addr):
    print(f"{ins.address:08X}: {ins.bytes.hex():8s}  {ins.mnemonic:8s} {ins.op_str}")

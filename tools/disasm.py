"""
Desassemble l'ARM9 ou un overlay ARM9 decompresse (ROM originale).
Usage: python tools/disasm.py <adresse_hex> <nb_octets> [thumb] [ovNNN]
Sans ovNNN : ARM9 (base 0x02000000). Avec ovNNN : adresse dans l'overlay (son ramAddress).
"""
import sys
import ndspy.rom, ndspy.codeCompression as cc
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
addr = int(sys.argv[1], 16)
size = int(sys.argv[2], 0)
opts = sys.argv[3:]
mode = CS_MODE_THUMB if "thumb" in opts else CS_MODE_ARM
ov = next((o for o in opts if o.startswith("ov")), None)
if ov:
    o = rom.loadArm9Overlays()[int(ov[2:])]
    base, data = o.ramAddress, bytes(cc.decompress(o.data) if o.compressed else o.data)
else:
    base, data = 0x02000000, bytes(cc.decompress(rom.arm9))

md = Cs(CS_ARCH_ARM, mode)
off = addr - base
for ins in md.disasm(data[off:off+size], addr):
    print(f"{ins.address:08X}: {ins.bytes.hex():8s}  {ins.mnemonic:8s} {ins.op_str}")

"""
Trouve les appels BL/BLX (ARM) vers une adresse dans l'ARM9 et les overlays ARM9 (ROM originale).
Usage: python tools/xref.py <adresse_hex>
"""
import sys
import ndspy.rom, ndspy.codeCompression as cc

target = int(sys.argv[1], 16)
rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")

blobs = [("arm9", 0x02000000, cc.decompress(rom.arm9))]
for i, ov in rom.loadArm9Overlays().items():
    data = ov.data
    if ov.compressed:
        data = cc.decompress(data)
    blobs.append((f"ov{i:03d}", ov.ramAddress, data))


def sext24(v):
    return v - (1 << 24) if v & 0x800000 else v


for name, base, data in blobs:
    for off in range(0, len(data) - 3, 4):
        w = int.from_bytes(data[off:off+4], "little")
        addr = base + off
        if (w & 0x0F000000) == 0x0B000000 and (w >> 28) != 0xF:
            if addr + 8 + sext24(w & 0xFFFFFF) * 4 == target:
                print(f"{name} BL  @ {addr:08X}")
        elif (w >> 25) == 0x7D:  # BLX imm
            h = (w >> 24) & 1
            if addr + 8 + sext24(w & 0xFFFFFF) * 4 + h * 2 == target:
                print(f"{name} BLX @ {addr:08X}")
    # literal pool (appel indirect)
    tb = target.to_bytes(4, "little")
    i = data.find(tb)
    while i != -1:
        if i % 4 == 0:
            print(f"{name} pointeur @ {base + i:08X}")
        i = data.find(tb, i + 1)

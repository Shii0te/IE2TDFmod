"""
Cherche dans l'ARM9 et les overlays une table (code de commande, pointeur de fonction) contenant 0x6012.
Usage: python tools/find_opcode_table.py [code_hex ...]
"""
import struct
import sys

import ndspy.codeCompression as cc
import ndspy.rom

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
blobs = [("arm9", 0x02000000, bytes(cc.decompress(rom.arm9)))]
for i, ov in rom.loadArm9Overlays().items():
    blobs.append((f"overlay_d_{i:02d}", ov.ramAddress, bytes(cc.decompress(ov.data) if ov.compressed else ov.data)))

targets = [int(a, 16) for a in sys.argv[1:]] or [0x6012, 0x6008, 0x7011]
for name, base, d in blobs:
    for t in targets:
        pat = struct.pack("<I", t)
        i = d.find(pat)
        while i != -1:
            if i % 4 == 0 and i + 8 <= len(d):
                nxt = struct.unpack_from("<I", d, i + 4)[0]
                prv = struct.unpack_from("<I", d, i - 4)[0] if i >= 4 else 0
                if 0x02000000 <= nxt < 0x02200000 or 0x02000000 <= prv < 0x02200000:
                    print(f"{name} @ {base + i:08X}: op 0x{t:04X}  prec={prv:08X} suiv={nxt:08X}")
            i = d.find(pat, i + 1)

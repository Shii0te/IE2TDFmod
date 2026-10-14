"""
Cherche dans l'ARM9 et les overlays les regroupements de LDRB/LDRH avec offsets 0x28..0x33
(= lecture des champs de conditions d'une entree usearch). Affiche les adresses candidates.
"""
import ndspy.rom, ndspy.codeCompression as cc

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
blobs = [("arm9", 0x02000000, bytes(cc.decompress(rom.arm9)))]
for i, ov in rom.loadArm9Overlays().items():
    d = ov.data
    blobs.append((f"ov{i:03d}", ov.ramAddress, bytes(cc.decompress(d) if ov.compressed else d)))

WANT = {0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31}
for name, base, d in blobs:
    hits = []
    for off in range(0, len(d) - 3, 4):
        w = int.from_bytes(d[off:off+4], "little")
        if (w >> 28) != 0xE:
            continue
        top = (w >> 20) & 0xFF
        if top == 0x5D and (w & 0xFFF) in WANT:           # LDRB Rd,[Rn,#imm]
            hits.append((off, "ldrb", w & 0xFFF))
        elif top == 0x1D and ((w >> 4) & 0xF) == 0xB:      # LDRH Rd,[Rn,#imm8]
            imm = ((w >> 4) & 0xF0) | (w & 0xF)
            if imm in WANT:
                hits.append((off, "ldrh", imm))
    # regroupe les hits proches (< 0x200 octets) et garde les groupes avec >= 3 offsets distincts
    group = []
    for h in hits + [(10**9, "", 0)]:
        if group and h[0] - group[-1][0] > 0x200:
            offs = {g[2] for g in group}
            if len(offs) >= 3:
                print(f"{name} {base + group[0][0]:08X}..{base + group[-1][0]:08X} offsets {sorted(hex(o) for o in offs)}")
            group = []
        group.append(h)

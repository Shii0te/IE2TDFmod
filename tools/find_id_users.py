"""
Liste les fichiers de la ROM originale (hors videos) qui contiennent beaucoup d'IDs de joueurs
de la famille de Luca (usearch +0x2C dans 0xDD..0xE5). Un fichier 'table par joueur' en contiendra la majorite.
"""
import ndspy.rom, ndspy.lz10, ndspy.codeCompression as cc

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
sr = rom.getFileByName("data_iz/logic/fr/usearch.dat")
ids = sorted({int.from_bytes(sr[i*56+0x2A:i*56+0x2C], "little")
              for i in range(2400) if 0xDD <= sr[i*56+0x2C] <= 0xE5})
probe = [i for i in ids if i >= 300]
print(len(ids), "IDs famille B,", len(probe), "sondes >= 300")

blobs = [("arm9", bytes(cc.decompress(rom.arm9)))]
for i, ov in rom.loadArm9Overlays().items():
    blobs.append((f"ov{i:03d}", bytes(cc.decompress(ov.data) if ov.compressed else ov.data)))
for fid, data in enumerate(rom.files):
    name = rom.filenames.filenameOf(fid) or f"file{fid}"
    if name.endswith((".mods", ".nsbmd", ".nsbtx")):
        continue
    data = bytes(data)
    if data[:1] == b"\x10":
        try:
            data = bytes(ndspy.lz10.decompress(data))
        except Exception:
            pass
    blobs.append((name, data))

rows = []
for name, d in blobs:
    if len(d) < 64 or len(d) > 12_000_000:
        continue
    for align, label in ((0, "even"), (1, "odd")):
        words = {int.from_bytes(d[i:i+2], "little") for i in range(align, len(d)-1, 2)}
        hit = sum(1 for p in probe if p in words)
        if hit >= len(probe) * 0.5:
            rows.append((hit, name, label, len(d)))
rows.sort(reverse=True)
for hit, name, label, size in rows[:30]:
    print(f"{hit}/{len(probe)} {label}  {name}  ({size} octets)")

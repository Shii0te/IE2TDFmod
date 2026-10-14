"""
Cherche dans la ROM originale (fichiers data + ARM9 + overlays) une table qui relie ID personnage et index unitbase.
Teste : table[ID] = index (u16), table[index] = ID (u16), et paires (ID, index) consecutives.
"""
import ndspy.rom, ndspy.codeCompression as cc

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
ub = rom.getFileByName("data_iz/logic/fr/unitbase.dat")
ids = [int.from_bytes(ub[k*96+0x42:k*96+0x44], "little") for k in range(2400)]
pairs = [(ids[k], k) for k in range(2400) if ids[k] and ids[k] != k]
print(len(pairs), "paires ID != index")

blobs = {"arm9": cc.decompress(rom.arm9)}
for i, ov in rom.loadArm9Overlays().items():
    blobs[f"ov{i:03d}"] = cc.decompress(ov.data) if ov.compressed else ov.data
for fid, data in enumerate(rom.files):
    name = rom.filenames.filenameOf(fid) or f"file{fid}"
    if name.endswith(("unitbase.dat", "unitstat.dat", "unitbase.STR", "usearch.dat")):
        continue
    if data[:1] == b"\x10":
        try:
            data = cc.decompress(data)  # tentative LZ simple, ignore si echec
        except Exception:
            pass
    blobs[name] = bytes(data)

probe = pairs[::40][:30]
for name, d in blobs.items():
    n = len(d)
    for stride, kind in [(2, "u16"), (4, "u32")]:
        # table[ID] = index : chercher base telle que d[base + ID*stride] == index pour toutes les sondes
        id0, idx0 = probe[0]
        needle = idx0.to_bytes(stride, "little")
        pos = d.find(needle)
        while pos != -1:
            base = pos - id0*stride
            if base >= 0 and all(base + i*stride + stride <= n and int.from_bytes(d[base+i*stride:base+i*stride+stride], "little") == k for i, k in probe):
                print(f"{name}: table[ID]=index ({kind}) a base 0x{base:X}")
                break
            pos = d.find(needle, pos + 1)
        # table[index] = ID
        needle = id0.to_bytes(stride, "little")
        pos = d.find(needle)
        while pos != -1:
            base = pos - idx0*stride
            if base >= 0 and all(base + k*stride + stride <= n and int.from_bytes(d[base+k*stride:base+k*stride+stride], "little") == i for i, k in probe):
                print(f"{name}: table[index]=ID ({kind}) a base 0x{base:X}")
                break
            pos = d.find(needle, pos + 1)
print("fini")

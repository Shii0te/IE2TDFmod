"""
Extrait le contenu d'une ROM NDS vers rom/extracted/.
Usage: python tools/extract_rom.py [rom_path] [out_dir]
Defaults: rom/original/jeu.nds -> rom/extracted/
"""
import sys
import os
import struct
from pathlib import Path

import ndspy.rom
import ndspy.fnt


def extract_files(folder, file_list, base_path: Path):
    """Récursivement extrait les fichiers du FNT vers le disque."""
    base_path.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(folder.files):
        data = file_list[folder.firstID + i]
        out = base_path / name
        out.write_bytes(data)
    for name, subfolder in folder.folders:
        extract_files(subfolder, file_list, base_path / name)


def extract_overlays(rom, out_dir: Path, arm: str):
    """Extrait les overlays ARM9 ou ARM7."""
    overlay_dir = out_dir / "overlay"
    overlay_dir.mkdir(exist_ok=True)
    if arm == "9":
        overlays = rom.loadArm9Overlays()
    else:
        overlays = rom.loadArm7Overlays()
    for ov_id, overlay in overlays.items():
        fname = f"overlay9_{ov_id:04d}.bin" if arm == "9" else f"overlay7_{ov_id:04d}.bin"
        (overlay_dir / fname).write_bytes(overlay.data)
    return len(overlays)


def main():
    rom_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("rom/original/jeu.nds")
    out_dir  = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("rom/extracted")

    print(f"Loading {rom_path} ...")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_path))
    print(f"  Title : {bytes(rom.name).rstrip(b'\\x00').decode('ascii', errors='replace')}")
    print(f"  Files : {len(rom.files)}")

    out_dir.mkdir(parents=True, exist_ok=True)

    # ARM binaries
    (out_dir / "arm9.bin").write_bytes(rom.arm9)
    (out_dir / "arm7.bin").write_bytes(rom.arm7)
    print(f"  arm9.bin : {len(rom.arm9):,} bytes")
    print(f"  arm7.bin : {len(rom.arm7):,} bytes")

    # Header (200 bytes at ROM offset 0)
    with open(rom_path, "rb") as f:
        header = f.read(0x200)
    (out_dir / "header.bin").write_bytes(header)

    # y9 / y7 tables (raw overlay tables from header)
    arm9_ovt_off,  arm9_ovt_sz  = struct.unpack_from("<II", header, 0x050)
    arm7_ovt_off,  arm7_ovt_sz  = struct.unpack_from("<II", header, 0x058)
    with open(rom_path, "rb") as f:
        if arm9_ovt_sz:
            f.seek(arm9_ovt_off); (out_dir / "y9.bin").write_bytes(f.read(arm9_ovt_sz))
        if arm7_ovt_sz:
            f.seek(arm7_ovt_off); (out_dir / "y7.bin").write_bytes(f.read(arm7_ovt_sz))

    # Overlays
    n9 = extract_overlays(rom, out_dir, "9")
    n7 = extract_overlays(rom, out_dir, "7")
    print(f"  overlays ARM9 : {n9}, ARM7 : {n7}")

    # Data files
    data_dir = out_dir / "data"
    extract_files(rom.filenames, rom.files, data_dir)
    file_count = sum(1 for _ in data_dir.rglob("*") if _.is_file())
    print(f"  data/ : {file_count} fichiers extraits vers {data_dir}")
    print("Extraction terminée.")


if __name__ == "__main__":
    main()

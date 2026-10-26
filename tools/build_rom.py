"""
Reconstruit la ROM à partir des fichiers extraits.
Usage: python tools/build_rom.py [extracted_dir] [out_nds]
Defaults: rom/extracted -> rom/build/test.nds
"""
import sys
import os
import struct
from pathlib import Path

import ndspy.rom
import ndspy.fnt


def collect_files(folder, file_list: list, base_path: Path):
    """Lit les fichiers du disque dans l'ordre du FNT."""
    for i, name in enumerate(folder.files):
        src = base_path / name
        if src.exists():
            file_list[folder.firstID + i] = src.read_bytes()
        # else: leave unchanged (ndspy already loaded original content)
    for name, subfolder in folder.folders:
        collect_files(subfolder, file_list, base_path / name)


def main():
    extracted = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("rom/extracted")
    out_nds   = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("rom/build/test.nds")
    rom_orig  = Path(os.environ.get("IE2_BUILD_SOURCE","rom/original/jeu.nds"))

    print(f"Chargement de la ROM originale : {rom_orig}")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_orig))

    # Replace ARM9 / ARM7
    arm9 = extracted / "arm9.bin"
    arm7 = extracted / "arm7.bin"
    if arm9.exists():
        rom.arm9 = arm9.read_bytes()
        print(f"  arm9 : {len(rom.arm9):,} bytes")
    if arm7.exists():
        rom.arm7 = arm7.read_bytes()
        print(f"  arm7 : {len(rom.arm7):,} bytes")

    # Replace data files
    collect_files(rom.filenames, rom.files, extracted / "data")
    print(f"  {len(rom.files)} fichiers data mis à jour")

    # Rebuild
    out_nds.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(out_nds))
    size = out_nds.stat().st_size
    print(f"ROM reconstruite : {out_nds} ({size:,} bytes)")


if __name__ == "__main__":
    main()

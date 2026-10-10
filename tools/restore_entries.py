"""
Restaure des entrees specifiees depuis la ROM originale.
Usage: python tools/restore_entries.py
"""
import ndspy.rom, ndspy.fnt
from pathlib import Path

ROM_ORIG = Path("rom/original/jeu.nds")

# Entrees a restaurer : {nom_fichier_dans_rom: [(entry_idx, entry_size), ...]}
TO_RESTORE = {
    "data_iz/logic/fr/unitbase.dat":   [(2, 96), (10, 96)],
    "data_iz/logic/fr/unitstat.dat":   [(2, 80), (10, 80)],
    "data_iz/logic/fr/unitbase.STR":   [(2, 128), (10, 128)],
    "data_iz/logic01/fr/unitstat.dat": [(2, 80), (10, 80)],
}
DEST_BASE = Path("rom/extracted/data")

rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))

def find_file(rom, path_str):
    parts = path_str.split("/")
    folder = rom.filenames
    file_list = rom.files
    # navigue jusqu'au dossier parent
    for part in parts[:-1]:
        found = False
        for name, sub in folder.folders:
            if name == part:
                folder = sub
                found = True
                break
        if not found:
            return None
    # trouve le fichier
    for i, name in enumerate(folder.files):
        if name == parts[-1]:
            return file_list[folder.firstID + i]
    return None

print("Restauration depuis ROM originale...")
for rom_path, entries in TO_RESTORE.items():
    orig_data = find_file(rom, rom_path)
    if orig_data is None:
        print(f"  INTROUVABLE dans ROM: {rom_path}")
        continue
    dest_path = DEST_BASE / rom_path
    if not dest_path.exists():
        print(f"  ABSENT sur disque: {dest_path}")
        continue
    data = bytearray(dest_path.read_bytes())
    for entry_idx, entry_size in entries:
        off = entry_idx * entry_size
        data[off:off+entry_size] = orig_data[off:off+entry_size]
        print(f"  restaure {rom_path.split('/')[-1]} entry {entry_idx}")
    dest_path.write_bytes(data)

print("Restauration terminee.")

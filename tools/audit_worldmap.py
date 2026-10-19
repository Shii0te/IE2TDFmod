"""Audit en lecture seule des ROM de voyage et de la sauvegarde de test.

Les offsets de sauvegarde concernent uniquement le format EU observé ici.
Ils sont des candidats structurels, pas une autorisation de modifier le .sav.
"""
from pathlib import Path
import hashlib
import json
import struct

import ndspy.rom


ROOT = Path(__file__).resolve().parents[1]


def audit():
    stable_path = ROOT / "rom/build/test_sortie_carte_college.nds"
    stable = ndspy.rom.NintendoDSRom.fromFile(str(stable_path))
    save_path = ROOT / "saves/test_luca.sav"
    save = save_path.read_bytes()
    result = {
        "save": str(save_path),
        "save_sha256": hashlib.sha256(save).hexdigest(),
        "current_map": save[0x5250:0x5260].split(b"\0")[0].decode("ascii"),
        "stable_rom": str(stable_path),
        "stable_overlay48_hook": bytes(stable.loadArm9Overlays()[48].data[0x14D4:0x14D8]).hex(),
        "tokyo_save_records_candidate": [],
        "experimental_roms": [],
    }
    # Le bloc à 0x4DCC présente exactement la structure des destinations
    # utilisée par 0x0209E6E4 : deux octets, padding, puis événement 32 bits.
    for slot in range(12):
        offset = 0x4DCC + slot * 8
        display, destination, reserved, event = struct.unpack_from("<BBHI", save, offset)
        result["tokyo_save_records_candidate"].append(dict(
            storage_slot=slot, offset=hex(offset), display=display,
            destination=destination, reserved=reserved, event=event,
        ))
    for path in sorted((ROOT / "rom/build").glob("test_zone*.nds")):
        rom = ndspy.rom.NintendoDSRom.fromFile(str(path))
        changes = []
        for index, (before, after) in enumerate(zip(stable.files, rom.files)):
            if before != after:
                changes.append(dict(file_id=index, name=stable.filenames.filenameOf(index),
                                    before_size=len(before), after_size=len(after)))
        result["experimental_roms"].append(dict(
            name=path.name, arm9_changed=stable.arm9 != rom.arm9,
            file_count_changed=len(stable.files) != len(rom.files), changes=changes,
        ))
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))

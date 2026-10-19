"""Retire des PNJ deja presents sur une map : reecrit le script NPCSet (25020000 + zone) sans eux.

Un PNJ a retirer est identifie par (personnage, instance, x, z) : la meme personne peut etre placee plusieurs fois.
Usage : python tools/remove_map_npcs.py --input a.nds --output b.nds --map mr99i05 --specs-json retraits.json
        retraits.json = [{"char_id": 2933, "instance": 0, "x": -1.5, "z": 10.0}, ...]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
import add_map_npc as N

TOL = 0.05


def remove_npcs(rom, map_name: str, specs: list[dict]) -> int:
    """Retire de `map_name` un PNJ par entree de `specs`. Renvoie le nombre de PNJ effectivement retires."""
    index = rom.getFileByName("data_iz/logic/mapidx.dat")
    key = map_name.encode().ljust(8, b"\0")
    area = next((struct.unpack_from("<H", index, o + 8)[0] for o in range(0, len(index), 12) if index[o:o + 8] == key),
                None)
    if area is None:
        raise ValueError(f"Map {map_name} absente de mapidx.dat")
    npc_key = 25020000 + area
    try:
        npcs = N.read_existing_npcs(N.block(rom, N.EVE, npc_key))
    except StopIteration:
        return 0
    kept, removed = list(npcs), 0
    for sp in specs:
        for i, (cid, inst, (x, _y, z), _d) in enumerate(kept):
            if cid == sp["char_id"] and inst == sp.get("instance", 0) and abs(x - sp["x"]) < TOL and abs(z - sp["z"]) < TOL:
                del kept[i]
                removed += 1
                break
    if removed:
        template = N.block(rom, N.EVE, 25021550)
        N.set_or_add_archive_block(rom, N.EVE, npc_key, N.build_multi_npc_script(template, kept))
        N.set_or_add_archive_block(rom, N.EVET, npc_key, bytes(4))
    return removed


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--map", required=True)
    p.add_argument("--specs-json", type=Path, required=True)
    a = p.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(a.input))
    specs = json.loads(a.specs_json.read_text(encoding="utf-8"))
    n = remove_npcs(rom, a.map, specs)
    rom.saveToFile(str(a.output))
    print(f"{n}/{len(specs)} PNJ retire(s) de {a.map} -> {a.output}")


if __name__ == "__main__":
    main()

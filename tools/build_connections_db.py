"""Genere rom/export/map_connections.json : toutes les portes (0x4027) du jeu original.

Pour chaque map mrXXxNN : numero A (mapidx), nom affiche (EVET de zone, rid 13 kind 3 si present)
et la liste des portes {rec, dest, pos, taille, arrivee}. Utilise par Mod Studio pour proposer
toutes les connexions possibles avec le spawn de retour deduit de la porte reciproque.
Usage: python tools/build_connections_db.py
"""
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fix_test_minimap
import map2d
import map_doors
import mapmod
import map_exits
import pk_lib

OUT = Path("rom/export/map_connections.json")
MINIMAPS = Path("rom/export/minimaps")
EVE = "data_iz/script/fr/eve"
EVET = "data_iz/script/fr/evet"


def area_label(a, evet):
    key = 25040000 + a
    if key not in evet:
        return ""
    d = pk_lib.block(EVET, key, evet)
    off = 4
    while off + 8 <= len(d):
        rid, kind, size, _ = struct.unpack_from("<HHHH", d, off)
        if size < 8:
            break
        if rid == 13 and kind == 3:
            from ie2_text import decode_ie2_text
            return decode_ie2_text(d[off + 8:off + size])
        off += size
    return ""


def minimap_calibration(a, eve):
    """(origine X, origine Y, px/unite X, px/unite Z) du script MapSetting (opcode 0x4037), ou None."""
    key = 25040000 + a
    if key not in eve:
        return None
    d = pk_lib.block(EVE, key, eve)
    for rid, off, size, op in fix_test_minimap.records(d):
        if op == 0x4037 and d[off + 6] == 8:
            ox, oy, sx, sz = struct.unpack_from("<4i", d, off + 12 + 12)
            return [ox, oy, round(sx / 4096, 4), round(sz / 4096, 4)]
    return None


def export_minimap(name):
    try:
        img = map2d.decode(pk_lib.block(map2d.B, mapmod.map_key(name)))
    except Exception:
        return False
    MINIMAPS.mkdir(parents=True, exist_ok=True)
    img.save(MINIMAPS / f"{name}.png")
    return True


def main():
    mapidx = pk_lib.rom().getFileByName("data_iz/logic/mapidx.dat")
    evet = pk_lib.entries(EVET)
    eve = pk_lib.entries(EVE)
    area = {}
    for o in range(0, len(mapidx), 12):
        n = bytes(mapidx[o:o + 8]).split(b"\0")[0].decode("ascii", "ignore")
        if re.fullmatch(r"mr\d\d[a-z]\d\d", n):
            area[n] = struct.unpack_from("<H", mapidx, o + 8)[0]
    maps = {}
    for name, a in sorted(area.items()):
        try:
            doors = map_doors.doors(name)
        except Exception:
            continue
        maps[name] = {"a": a, "label": area_label(a, evet), "doors": doors,
                      "minimap": export_minimap(name), "calib": minimap_calibration(a, eve)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(maps, ensure_ascii=False, indent=1), encoding="utf-8")
    n_doors = sum(len(m["doors"]) for m in maps.values())
    n_mm = sum(1 for m in maps.values() if m["minimap"] and m["calib"])
    print(f"{len(maps)} maps, {n_doors} portes, {n_mm} minimaps calibrees -> {OUT}")


if __name__ == "__main__":
    main()

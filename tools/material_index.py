"""Index des materiaux de toutes les maps du jeu : rom/export/material_index.json

{nom_materiau: [{map, texture, palette, raw (hex), w, h}, ...]} (doublons exacts fusionnes).
Sert a scene_import.py pour retrouver l'enregistrement d'origine d'un materiau d'une AUTRE map que la map de base.
Usage : python tools/material_index.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mapobj
import pk_lib

OUT = Path("rom/export/material_index.json")


def map_names():
    d = bytes(pk_lib.rom().getFileByName("data_iz/logic/mapidx.dat"))
    out = []
    for o in range(0, len(d), 12):
        n = d[o:o + 8].split(b"\0")[0].decode("ascii", "ignore")
        if len(n) == 7 and n.startswith("mr"):
            out.append(n)
    return sorted(set(out))


def build():
    index: dict[str, list[dict]] = {}
    for name in map_names():
        try:
            models = mapobj.models_of(name)
        except Exception:
            continue
        for _key, _d, m in models:
            for mat in m.materials:
                entry = {"map": name, "texture": mat.texture, "palette": mat.palette,
                         "raw": mat.raw.hex(), "w": mat.width, "h": mat.height}
                lst = index.setdefault(mat.name, [])
                if not any(e["raw"] == entry["raw"] and e["texture"] == entry["texture"] and e["map"] == name
                           for e in lst):
                    lst.append(entry)
    return index


def load(rebuild=False):
    if rebuild or not OUT.exists():
        idx = build()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(idx), encoding="utf-8")
        return idx
    return json.loads(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    idx = load(rebuild=True)
    print(f"{len(idx)} noms de materiaux, {sum(len(v) for v in idx.values())} entrees -> {OUT}")

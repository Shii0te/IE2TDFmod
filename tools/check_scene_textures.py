"""
Compare les images extraites de Blender (scene.json + tex/*.rgba) aux textures du jeu (map d'origine).
Usage: python tools/check_scene_textures.py <dossier_scene> <map_d_origine>
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import btx0
import mapmod
import pk_lib

folder, name = Path(sys.argv[1]), sys.argv[2]
scene = json.loads((folder / "scene.json").read_text())
b = btx0.Btx0(pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", mapmod.map_key(name)))
by_name = {t.name: (i, t) for i, t in enumerate(b.textures)}
same = changed = unknown = 0
details = []
for mat, info in scene["materials"].items():
    img = info["image"]
    stem = img[:-4] if img and img.lower().endswith(".png") else img
    if stem not in by_name:
        unknown += 1
        details.append((mat, img, "texture absente du jeu"))
        continue
    i, t = by_name[stem]
    w, h = info["size"]
    raw = np.frombuffer((folder / "tex" / f"{img}.rgba").read_bytes(), np.uint8).reshape(h, w, 4)[::-1]
    orig = np.array(btx0.decode(b, t, b.palette_for(i))).astype(int)
    if raw.shape != orig.shape:
        changed += 1
        details.append((mat, stem, f"taille {raw.shape[1]}x{raw.shape[0]} au lieu de {t.w}x{t.h}"))
        continue
    vis = (raw[:, :, 3] > 0) | (orig[:, :, 3] > 0)
    err = int(np.abs(raw.astype(int) - orig)[:, :, :3][vis].max()) if vis.any() else 0
    aerr = int(np.abs(raw.astype(int)[:, :, 3] - orig[:, :, 3]).max())
    if err <= 3 and aerr <= 3:
        same += 1
    else:
        changed += 1
        details.append((mat, stem, f"ecart couleur {err}, alpha {aerr}"))
print(f"{len(scene['materials'])} materiaux : {same} textures identiques au jeu, {changed} differentes, {unknown} inconnues")
for d in details[:12]:
    print("  ", d)

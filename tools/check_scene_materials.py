"""Relie les materiaux d'une scene Blender extraite aux materiaux du modele d'origine. Usage: python tools/check_scene_materials.py <dossier_scene> <map>"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import mapobj

folder, name = Path(sys.argv[1]), sys.argv[2]
sc = json.loads((folder / "scene.json").read_text())
model = mapobj.models_of(name)[0][2]
by_tex = defaultdict(list)
for i, m in enumerate(model.materials):
    by_tex[m.texture].append((i, m.name))
print(f"modele d'origine {model.name} : {len(model.materials)} materiaux pour {len(by_tex)} textures ; "
      f"textures a plusieurs materiaux : {sum(1 for v in by_tex.values() if len(v) > 1)}")
diff, multi, missing = [], [], []
for mat, info in sc["materials"].items():
    stem = info["image"][:-4] if info["image"].lower().endswith(".png") else info["image"]
    cands = by_tex.get(stem, [])
    if not cands:
        missing.append((mat, stem))
    elif len(cands) > 1:
        multi.append((mat, stem, cands))
    if mat != stem:
        diff.append((mat, stem))
print("materiaux de la scene dont le nom differe de l'image :", diff)
print("images sans materiau d'origine :", missing)
print("images utilisees par plusieurs materiaux d'origine :", multi[:6])
used = Counter(p["m"] for o in sc["objects"] for p in o["polys"])
print("polygones sur materiau None :", used.get(None, 0))
# le nom du materiau d'origine correspond-il au nom de la scene ?
orig_names = {m.name for m in model.materials}
print("noms de materiaux de la scene presents tels quels dans le modele :", sum(1 for m in sc["materials"] if m in orig_names), "/", len(sc["materials"]))

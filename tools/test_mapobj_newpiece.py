"""
Ajoute dans l'OBJ de mr02b07 un nouvel objet (un cube de 4 unites pose au sol, materiau existant) et verifie que
l'import cree une nouvelle piece, met a jour les commandes de rendu et que le modele se relit correctement.
Usage: python tools/test_mapobj_newpiece.py <dossier_de_travail avec mr02b07.obj>
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bmd0
import bmd0scene
import mapmod

work = Path(sys.argv[1])
text = (work / "mr02b07.obj").read_text()
n_v = sum(1 for ln in text.splitlines() if ln.startswith("v "))
n_vt = sum(1 for ln in text.splitlines() if ln.startswith("vt "))
mat = next(ln.split()[1] for ln in text.splitlines() if ln.startswith("usemtl ") and ln.split()[1] != "collision")
c = [(-2, 0, -2), (2, 0, -2), (2, 0, 2), (-2, 0, 2), (-2, 4, -2), (2, 4, -2), (2, 4, 2), (-2, 4, 2)]
faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
lines = ["o mr02b07m01__cube_test"]
lines += [f"v {x + 10:.5f} {y:.5f} {z + 10:.5f} 1.0 1.0 0.2" for x, y, z in c]
lines += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1", f"usemtl {mat}"]
for f in faces:
    lines.append("f " + " ".join(f"{n_v + i + 1}/{n_vt + k + 1}" for k, i in enumerate(f)))
(work / "avec_cube.obj").write_text(text + "\n".join(lines) + "\n")
subprocess.run([sys.executable, "tools/clonemap.py", "mr02b07", "mr98b02"], capture_output=True)
r = subprocess.run([sys.executable, "tools/mapobj.py", "import", "mr02b07", str(work / "avec_cube.obj"), "--dest", "mr98b02"],
                   capture_output=True, text=True)
print((r.stdout + r.stderr).strip())
K = mapmod.map_key("mr98b02")
m = bmd0.read_bmd0(mapmod.get_block("data_iz/model/obj/fr/mr_nsbmd", (36 * K + 22) * 100 + 1))[0]
dl = bmd0scene.draw_list(m)
print(f"modele relu : {len(m.pieces)} pieces (66 avant), {len(dl)} dessins, derniere piece {m.pieces[-1].name}, "
      f"compteurs {m.header['counts']}")
mesh = bmd0.decode_piece(m.pieces[-1].gpu)
import numpy as np
W = np.array([(dl[-1]['matrix'] @ np.array([*v, 1.0]))[:3] for v in mesh.verts])
print("cube relu en coordonnees du monde : min", W.min(0).round(2), "max", W.max(0).round(2), "polygones", len(mesh.polys))

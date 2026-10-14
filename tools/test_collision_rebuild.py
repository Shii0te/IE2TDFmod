"""
Force la reconstruction des collisions (decalage d'un cran de quantification) et compare voisins / sommets / triangles
a l'original. Usage: python tools/test_collision_rebuild.py <dossier_de_travail avec mr02b07.obj>
"""
import subprocess
import struct
import sys
from pathlib import Path

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bcd
import mapmod
import pk_lib

work = Path(sys.argv[1])
shift = 8.0 / 4096                                   # un cran de quantification, en unites du monde
out, inside = [], False
for ln in (work / "mr02b07.obj").read_text().splitlines():
    if ln.startswith("o "):
        inside = ln.startswith("o collision__")
    if inside and ln.startswith("v "):
        p = ln.split()
        p[1] = f"{float(p[1]) + shift:.6f}"
        ln = " ".join(p)
    out.append(ln)
(work / "collision_decalee.obj").write_text("\n".join(out) + "\n")
subprocess.run([sys.executable, "tools/clonemap.py", "mr02b07", "mr98b02"], capture_output=True)
r = subprocess.run([sys.executable, "tools/mapobj.py", "import", "mr02b07", str(work / "collision_decalee.obj"), "--dest", "mr98b02"],
                   capture_output=True, text=True)
print((r.stdout + r.stderr).strip().splitlines()[0])
K = mapmod.map_key("mr98b02")
new = mapmod.get_block("data_iz/model/obj/fr/mr_bcd", 36 * K + 10)
old = pk_lib.block("data_iz/model/obj/fr/mr_bcd", 36 * 8307 + 10)
h0, g0, _ = bcd.read_bcd(old)
h1, g1, _ = bcd.read_bcd(new)
for gi, (a, b) in enumerate(zip(g0, g1)):
    same_nb = sum(1 for x, y in zip(a.tris, b.tris) if x[3] == y[3])
    shifted = all(abs(v1[0] - v0[0]) <= 1 for v0, v1 in zip(a.verts, b.verts[:len(a.verts)])) if len(a.verts) == len(b.verts) else None
    print(f"groupe {gi} : {len(a.tris)} -> {len(b.tris)} triangles, {len(a.verts)} -> {len(b.verts)} sommets, "
          f"voisins identiques : {same_nb}/{len(a.tris)}, sommets decales d'au plus 1 : {shifted}, "
          f"boite {a.bbox} -> {b.bbox}")

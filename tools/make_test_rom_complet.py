"""
ROM de test complete de la passerelle (a lancer depuis la racine du projet) : test_complet.nds
  clone de mr02b07 (mr98b02) avec
    - un cube jaune de 4 unites au milieu de la rue sud (x 0, z 14), materiau existant, ajoute comme NOUVELLE piece ;
    - ses collisions (4 faces verticales dans le groupe 0 = murs) : on ne doit pas pouvoir le traverser ;
    - la texture mr02b07t01 inversee (couleurs inversees) ;
  atteint par la sortie de la vallee enneigee (mr10b05, enregistrement 8), arrivee normale de mr02b07 depuis mr02b09.
Usage: python tools/make_test_rom_complet.py <dossier_de_travail contenant mr02b07.obj et tex/>
"""
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps

work = Path(sys.argv[1])
py = sys.executable


def run(*a):
    r = subprocess.run([py, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    return r.stdout.strip()


run("tools/mapobj.py", "export", "mr02b07", str(work))                       # etat d'origine propre
text = (work / "mr02b07.obj").read_text()
n_v = sum(1 for ln in text.splitlines() if ln.startswith("v "))
n_vt = sum(1 for ln in text.splitlines() if ln.startswith("vt "))
mat = next(ln.split()[1] for ln in text.splitlines() if ln.startswith("usemtl ") and ln.split()[1] != "collision")

cx, cz, half, top = 0.0, 14.0, 2.0, 4.0
c = [(-half, 0, -half), (half, 0, -half), (half, 0, half), (-half, 0, half),
     (-half, top, -half), (half, top, -half), (half, top, half), (-half, top, half)]
faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
lines = ["o mr02b07m01__cube_jaune"]
lines += [f"v {x + cx:.5f} {y:.5f} {z + cz:.5f} 1.0 1.0 0.2" for x, y, z in c]
lines += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1", f"usemtl {mat}"]
for f in faces:
    lines.append("f " + " ".join(f"{n_v + i + 1}/{n_vt + k + 1}" for k, i in enumerate(f)))
# collisions : 4 faces verticales (de -4 a +top en hauteur monde), deux triangles chacune, normales vers l'exterieur
base = n_v + len(c)
lines += ["o collision__g0", "usemtl collision"]
cc = [(x + cx, y - 4.0 if y == 0 else y, z + cz) for x, y, z in c]
lines += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in cc]
for a, b, d, e in [(2, 3, 7, 6), (0, 1, 5, 4), (1, 2, 6, 5), (3, 0, 4, 7)]:
    ia, ib, id_, ie = (base + a + 1, base + b + 1, base + d + 1, base + e + 1)
    lines += [f"f {ia} {ib} {id_}", f"f {ia} {id_} {ie}"]
(work / "complet.obj").write_text(text + "\n".join(lines) + "\n")

# texture inversee
p = work / "tex" / "mr02b07t01.png"
im = Image.open(p).convert("RGBA")
Image.merge("RGBA", (*[ImageOps.invert(ch) for ch in im.split()[:3]], im.split()[3])).save(p)

run("tools/clonemap.py", "mr02b07", "mr98b02")
print(run("tools/mapobj.py", "import", "mr02b07", str(work / "complet.obj"), "--dest", "mr98b02"))
run("tools/mapmod.py", "exit", "mr10b05", "8", "mr98b02")
run("tools/mapmod.py", "spawn", "mr10b05", "8", "0", "0", "79770")
print(run("tools/build_rom.py", "rom/extracted", "rom/build/test_complet.nds").splitlines()[-1])

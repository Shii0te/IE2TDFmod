"""
Test de l'import de textures de la passerelle OBJ sur mr02b07 (dossier de travail avec mr02b07.obj et tex/).
 - PNG inchanges : aucune texture touchee
 - 3 PNG modifies (couleurs inversees ; l'un a une palette partagee, l'un est redimensionne) : relus depuis le clone
"""
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bmd0
import btx0
import mapmod
import pk_lib

work = Path(sys.argv[1])


def run(*a):
    r = subprocess.run([sys.executable, *a], capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


run("tools/clonemap.py", "mr02b07", "mr98b02")
print("sans modification :", run("tools/mapobj.py", "import", "mr02b07", str(work / "mr02b07.obj"), "--dest", "mr98b02").splitlines()[0])

# choix des textures : une a palette partagee, une non partagee, une a redimensionner
b0 = btx0.Btx0(pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", mapmod.map_key("mr02b07")))
uses = Counter(b0.palette_for(i).name for i in range(len(b0.textures)))
shared = next((t for i, t in enumerate(b0.textures) if uses[b0.palette_for(i).name] > 1 and t.fmt in (2, 3, 4)), None)
sname = shared.name if shared else ""
single = next(t for i, t in enumerate(b0.textures) if uses[b0.palette_for(i).name] == 1 and t.fmt == 3 and t.w >= 32 and t.name != sname)
resize = next(t for i, t in enumerate(b0.textures) if t.fmt == 3 and t.w == 64 and t.h == 64 and t.name not in (sname, single.name))
print("partagee :", sname or "(aucune dans cette map)", "| simple :", single.name, "| redimensionnee :", resize.name, "(64x64 -> 32x32)")
expected = {}
for t in [x for x in (shared, single, resize) if x]:
    p = work / "tex" / f"{t.name}.png"
    im = Image.open(p).convert("RGBA")
    inv = Image.merge("RGBA", (*[ImageOps.invert(c) for c in im.split()[:3]], im.split()[3]))
    if t is resize:
        inv = inv.resize((32, 32), Image.NEAREST)
    inv.save(p)
    expected[t.name] = np.array(inv)
run("tools/clonemap.py", "mr02b07", "mr98b02")
print(run("tools/mapobj.py", "import", "mr02b07", str(work / "mr02b07.obj"), "--dest", "mr98b02"))

# relecture comme le jeu : texture via le materiau du modele (palette par nom)
K = mapmod.map_key("mr98b02")
b = btx0.Btx0(mapmod.get_block("data_iz/model/obj/fr/mr_nsbtx", K))
m = bmd0.read_bmd0(mapmod.get_block("data_iz/model/obj/fr/mr_nsbmd", (36 * K + 22) * 100 + 1))[0]
by_tex = {t.name: t for t in b.textures}
by_pal = {p.name: p for p in b.palettes}
for name, exp in expected.items():
    mats = [x for x in m.materials if x.texture == name]
    mat = mats[0]
    got = np.array(btx0.decode(b, by_tex[name], by_pal[mat.palette])).astype(int)
    ok_size = got.shape == exp.shape
    err = np.abs(got - exp.astype(int))[:, :, :3].max() if ok_size else None
    print(f"  {name} : palette du materiau {mat.palette}, taille {got.shape[1]}x{got.shape[0]} (materiau {mat.width}x{mat.height}), "
          f"ecart max {err}")
others = sum(1 for t in b0.textures if t.name not in expected)
# les autres textures doivent etre inchangees
same = 0
for i, t in enumerate(b0.textures):
    if t.name in expected:
        continue
    j = [x.name for x in b.textures].index(t.name)
    mat = next((x for x in m.materials if x.texture == t.name), None)
    pal2 = by_pal.get(mat.palette) if mat else b.palette_for(j)
    a = np.array(btx0.decode(b0, t, b0.palette_for(i)))
    c = np.array(btx0.decode(b, b.textures[j], pal2 or b.palette_for(j)))
    same += a.shape == c.shape and (np.abs(a.astype(int) - c.astype(int)).max() == 0)
print(f"  autres textures inchangees : {same}/{others}")

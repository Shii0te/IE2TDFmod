"""
Teste la passerelle OBJ sur mr02b07 (le dossier de travail doit contenir mr02b07.obj, exporte par mapobj.py) :
  1. modification (les sommets hauts montent de 3) : seules les pieces touchees sont reencodees ;
  2. OBJ triangule : les quadrilateres sont reconstitues (nombre de polygones proche de l'original) ;
  3. meme chose sans fusion, pour comparer.
Usage: python tools/test_mapobj.py <dossier_de_travail>
"""
import subprocess
import sys
from pathlib import Path

work = Path(sys.argv[1])
py = [sys.executable, "tools/mapobj.py"]


def run(*a):
    r = subprocess.run(py + list(a), capture_output=True, text=True)
    return (r.stdout + r.stderr).strip().splitlines()[-3:]


def clone():
    subprocess.run([sys.executable, "tools/clonemap.py", "mr02b07", "mr98b02"], capture_output=True)


text = (work / "mr02b07.obj").read_text()

lines = []
for ln in text.splitlines():
    if ln.startswith("v "):
        p = ln.split()
        y = float(p[2])
        if y > 5:
            p[2] = f"{y + 3:.5f}"
        ln = " ".join(p)
    lines.append(ln)
(work / "modifie.obj").write_text("\n".join(lines) + "\n")
clone()
print("modifie :", *run("import", "mr02b07", str(work / "modifie.obj"), "--dest", "mr98b02"), sep="\n   ")

out = []
for ln in text.splitlines():
    if ln.startswith("f "):
        c = ln.split()[1:]
        if len(c) == 4:
            out.append("f " + " ".join(c[:3]))
            out.append("f " + " ".join([c[0], c[2], c[3]]))
            continue
    out.append(ln)
(work / "triangule.obj").write_text("\n".join(out) + "\n")
clone()
print("triangule (avec fusion) :", *run("import", "mr02b07", str(work / "triangule.obj"), "--dest", "mr98b02"), sep="\n   ")
clone()
print("triangule (sans fusion) :", *run("import", "mr02b07", str(work / "triangule.obj"), "--dest", "mr98b02", "--no-merge"), sep="\n   ")

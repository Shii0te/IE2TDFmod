"""
Construit deux ROM de test pour la passerelle Blender (a lancer depuis la racine du projet).
  A : test_modeles.nds  - clone de la vallee enneigee (mr98b01) dont tous les modeles sont reecrits par nos outils
  B : test_import.nds   - clone de mr02b07 (mr98b02) passe par l'OBJ, parties hautes +3 et en rouge
Les deux sont atteintes par la sortie de la vallee (mr10b05, enregistrement 8).
Usage: python tools/make_test_roms.py <dossier_de_travail_contenant_mr02b07.obj>
"""
import subprocess
import sys
from pathlib import Path

work = Path(sys.argv[1])
py = sys.executable


def run(*a):
    r = subprocess.run([py, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    return r.stdout.strip()


# ---- B : import OBJ modifie ---------------------------------------------------------------------
lines = []
for ln in (work / "mr02b07.obj").read_text().splitlines():
    if ln.startswith("v "):
        p = ln.split()
        if float(p[2]) > 5:
            p[2] = f"{float(p[2]) + 3:.5f}"
            p[4:7] = ["1.0000", "0.2000", "0.2000"]
        ln = " ".join(p)
    lines.append(ln)
(work / "test_import.obj").write_text("\n".join(lines) + "\n")
run("tools/clonemap.py", "mr02b07", "mr98b02")
print(run("tools/mapobj.py", "import", "mr02b07", str(work / "test_import.obj"), "--dest", "mr98b02"))
run("tools/mapmod.py", "exit", "mr10b05", "8", "mr98b02")
run("tools/mapmod.py", "spawn", "mr10b05", "8", "0", "0", "79770")
print(run("tools/build_rom.py", "rom/extracted", "rom/build/test_import.nds").splitlines()[-1])

# ---- A : modeles reecrits ------------------------------------------------------------------------
run("tools/clonemap.py", "mr10b05", "mr98b01")
run("tools/mapmod.py", "exit", "mr10b05", "8", "mr98b01")
run("tools/mapmod.py", "spawn", "mr10b05", "8", "61440", "0", "-118784")
print(run("tools/map_rewrite_models.py", "mr98b01").splitlines()[-1])
print(run("tools/build_rom.py", "rom/extracted", "rom/build/test_modeles.nds").splitlines()[-1])

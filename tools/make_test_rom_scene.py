"""
ROM de test a partir d'une scene Blender extraite : test_ma_map.nds
  clone de <map_source> (mr98b02), scene importee (modele, textures, collisions automatiques), sorties nord ramenees
  au bout de la rue, atteint par la sortie de la vallee enneigee (mr10b05, enregistrement 8).
Usage: python tools/make_test_rom_scene.py <dossier_scene> [map_source=mr02b07] [clone=mr98b02] [x_arrivee z_arrivee]
"""
import subprocess
import sys

py = sys.executable
scene = sys.argv[1]
src = sys.argv[2] if len(sys.argv) > 2 else "mr02b07"
clone = sys.argv[3] if len(sys.argv) > 3 else "mr98b02"


def run(*a):
    r = subprocess.run([py, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    return r.stdout.strip()


run("tools/clonemap.py", src, clone)
print(run("tools/scene_import.py", scene, src, "--dest", clone))
run("tools/mapmod.py", "door", clone, "8", "0", "0", "-23.5")
run("tools/mapmod.py", "door", clone, "10", "2.5", "0", "-23.5")
run("tools/mapmod.py", "exit", "mr10b05", "8", clone)
run("tools/mapmod.py", "spawn", "mr10b05", "8", "-122", "0", "78467")
print(run("tools/build_rom.py", "rom/extracted", "rom/build/test_ma_map.nds").splitlines()[-1])

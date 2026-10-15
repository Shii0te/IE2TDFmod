"""
ROM de test a partir d'une scene Blender extraite : test_ma_map.nds
  clone de <map_source> (mr98b02), scene importee (modele, textures, collisions automatiques), sorties nord ramenees
  au bout de la rue, atteint par la sortie de la vallee enneigee (mr10b05, enregistrement 8).
Usage: python tools/make_test_rom_scene.py <dossier_scene> [map_source=mr02b07] [clone=mr98b02] [--minimap image256.png]
"""
import subprocess
import sys

py = sys.executable
scene = sys.argv[1]
mini = sys.argv[sys.argv.index("--minimap") + 1] if "--minimap" in sys.argv else None
if mini:
    i = sys.argv.index("--minimap")
    del sys.argv[i:i + 2]
clone_flags = [a for a in sys.argv if a in ("--replace", "--by-a")] or ["--replace"]     # placement du clone dans mapidx.dat
sys.argv = [a for a in sys.argv if a not in ("--replace", "--by-a")]
src = sys.argv[2] if len(sys.argv) > 2 else "mr02b07"
clone = sys.argv[3] if len(sys.argv) > 3 else "mr98b02"


def run(*a):
    r = subprocess.run([py, *a], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    return r.stdout.strip()


run("tools/clonemap.py", src, clone, *clone_flags)
print(run("tools/scene_import.py", scene, src, "--dest", clone))
# seule sortie du clone : en bas de la rue (z=+23.5), vers la vallee enneigee (arrivee juste au sud de sa porte 8)
if mini:
    run("tools/map2d.py", "encode", mini, src, clone)
run("tools/mapmod.py", "door", clone, "8", "0", "0", "22.5", "24", "4", "3")      # porte sur toute la largeur de la rue
run("tools/mapmod.py", "npc-park", clone, "0", "90")
# zones/objets de la map d'origine (PNJ, coffres, menu de bord de ville...) : parques loin de la nouvelle rue (enregistrements 0x4020)
for rec in range(12, 33, 2):
    run("tools/mapmod.py", "zone", clone, str(rec), "0", "-1", "90")
run("tools/mapmod.py", "exit", clone, "8", "mr10b05")
run("tools/mapmod.py", "spawn", clone, "8", "61440", "0", "-120832")
run("tools/mapmod.py", "exit", "mr10b05", "8", clone)
run("tools/mapmod.py", "spawn", "mr10b05", "8", "-122", "0", "78467")
print(run("tools/build_rom.py", "rom/extracted", "rom/build/test_ma_map.nds").splitlines()[-1])

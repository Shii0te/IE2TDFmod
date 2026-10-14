"""
Reecrit les modeles 3D d'une map avec nos outils (decodage GX -> encodage -> BMD0 neuf) : test de bout en bout.
Visuellement, la map ne doit pas changer.

Usage: python tools/map_rewrite_models.py <map>
(a lancer apres clonemap.py : agit sur rom/extracted)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bmd0
import bmd0write
import mapmod
from mapmod import map_key

NSBMD = "data_iz/model/obj/fr/mr_nsbmd"


def rewrite(name: str):
    K = map_key(name)
    base = (36 * K + 22) * 100
    pkh = (mapmod.EXTRACTED / (NSBMD + ".pkh")).read_bytes()
    keys = [k for k, _, _ in mapmod.read_entries(pkh) if base < k < base + 100]
    total_pieces = kept = 0
    for key in keys:
        d = mapmod.get_block(NSBMD, key)
        m = bmd0.read_bmd0(d)[0]
        meshes = {}
        for i, p in enumerate(m.pieces):
            ops = {op for op, _ in bmd0.gx_commands(p.gpu)}
            total_pieces += 1
            if ops & {0x14, 0x1B}:
                kept += 1                                   # pieces a matrices : conservees telles quelles
                continue
            meshes[i] = bmd0.decode_piece(p.gpu)
        # colonnes presentes dans la piece d'origine
        for i, mesh in list(meshes.items()):
            ops = {op for op, _ in bmd0.gx_commands(m.pieces[i].gpu)}
            m.pieces[i].gpu = __import__("gxenc").encode_mesh(mesh, with_color=0x20 in ops, with_normal=0x21 in ops)
        m.header["counts"] = bmd0write.count_prims(m.pieces)
        out = bmd0write.write_bmd0(m, version=int.from_bytes(d[6:8], "little"))
        mapmod.replace_block(NSBMD, key, out)
        print(f"  modele {key} : {len(d)} -> {len(out)} octets")
    print(f"{len(keys)} modele(s) reecrit(s), {total_pieces} pieces dont {kept} conservees telles quelles")


if __name__ == "__main__":
    rewrite(sys.argv[1])

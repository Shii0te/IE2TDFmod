"""
Trace les collisions (murs en rouge, sols en vert), les portes (jaune) et les points d'arrivee (cyan) d'une map
du dossier rom/extracted, vue de dessus. Usage: python tools/plot_map_collision.py <map> <sortie.png> [x,z ...]
(les paires x,z supplementaires sont des points a marquer en blanc, en unites du monde)
"""
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import bcd
import map_doors
import mapmod

name, out = sys.argv[1], sys.argv[2]
extra = [tuple(map(float, a.split(","))) for a in sys.argv[3:]]
K = mapmod.map_key(name)
_, groups, _ = bcd.read_bcd(mapmod.get_block(mapmod.BCD if hasattr(mapmod, "BCD") else "data_iz/model/obj/fr/mr_bcd", 36 * K + 10))
pts = [(v[0] / 4096 * 8, v[2] / 4096 * 8) for g in groups for v in g.verts]
x0, x1 = min(p[0] for p in pts) - 4, max(p[0] for p in pts) + 4
z0, z1 = min(p[1] for p in pts) - 4, max(p[1] for p in pts) + 4
S = 11.0
W, H = int((x1 - x0) * S), int((z1 - z0) * S)
img = Image.new("RGB", (W, H), (25, 25, 25))
dr = ImageDraw.Draw(img)
px = lambda x, z: ((x - x0) * S, (z - z0) * S)
for gi, g in enumerate(groups):
    col = (70, 170, 70) if gi == 1 else (230, 70, 70)
    for a, b, c, _ in g.tris:
        tri = [px(g.verts[i][0] / 4096 * 8, g.verts[i][2] / 4096 * 8) for i in (a, b, c)]
        if gi == 1:
            dr.polygon(tri, fill=(35, 70, 35), outline=col)
        else:
            dr.line(tri + [tri[0]], fill=col)
for d in map_doors.doors(name, extracted=True):
    x, z = d["pos"][0], d["pos"][2]
    dr.rectangle([*px(x - 1, z - 1), *px(x + 1, z + 1)], outline=(255, 220, 0), width=2)
    dr.text(px(x + 1.2, z - 1), f"porte {d['rec']}", fill=(255, 220, 0))
for x, z in extra:
    dr.ellipse([*px(x - 0.6, z - 0.6), *px(x + 0.6, z + 0.6)], outline=(255, 255, 255), width=2)
    dr.text(px(x + 0.8, z - 0.5), f"({x:g},{z:g})", fill=(255, 255, 255))
img.save(out)
print(f"{W}x{H} ; boite x[{x0 + 4:.1f},{x1 - 4:.1f}] z[{z0 + 4:.1f},{z1 - 4:.1f}] ; {len(groups[0].tris)} triangles de murs, {len(groups[1].tris)} de sols")

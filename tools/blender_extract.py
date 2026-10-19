"""
A EXECUTER DANS BLENDER (via le connecteur MCP : exec(open(chemin).read()) apres avoir defini OUT et OBJECTS).
Extrait des objets maillage de la scene vers OUT/scene.json + OUT/tex/<image>.rgba, sans rien modifier dans la scene.

  OUT      : dossier de sortie (str)
  OBJECTS  : liste de noms d'objets (None = tous les maillages visibles)

scene.json : { "objects": [{name, matrix_world (16, ligne par ligne), vertices (locaux), polys:[{m, v, uv, c}]}],
               "materials": {nom: {image, size, culling}} }
  c = couleurs de coin en entiers 0..31 (couleur sRGB * 31), uv = coordonnees Blender (v vers le haut).
Les images utilisees sont ecrites en octets bruts RGBA 8 bits (largeur*hauteur*4) dans tex/<image>.rgba, ordre de lignes
de Blender (la premiere ligne = le BAS de l'image).
Collisions dessinees a part : objets nommes COL_WALL* (ou COL_MUR*) = murs, COL_FLOOR* (ou COL_SOL*) = sols (visibles ou non) ;
leurs triangles sont ecrits dans scene.json["collision"]. Normales des murs vers le cote ou l'on marche.
"""
import json
import os

import bpy

try:
    OUT
except NameError:
    raise RuntimeError("definir OUT avant d'executer ce script")
try:
    OBJECTS
except NameError:
    OBJECTS = None

os.makedirs(os.path.join(OUT, "tex"), exist_ok=True)
COL_PREFIX = {"col_wall": "walls", "col_mur": "walls", "col_floor": "floors", "col_sol": "floors"}


def col_kind(o):
    n = o.name.lower()
    return next((k for pre, k in COL_PREFIX.items() if n.startswith(pre)), None)


col_objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and col_kind(o)]
objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get() and not col_kind(o)]
if OBJECTS:
    objs = [o for o in bpy.data.objects if o.name in OBJECTS and not col_kind(o)]
collision = {"walls": [], "floors": []}
for ob in col_objs:                                   # collisions dessinees a part : triangles en coordonnees monde Blender
    m = ob.matrix_world
    for p in ob.data.polygons:
        vs = [m @ ob.data.vertices[i].co for i in p.vertices]
        for k in range(1, len(vs) - 1):
            collision[col_kind(ob)].append([list(vs[0]), list(vs[k]), list(vs[k + 1])])

materials = {}
images_done = set()
out_objs = []
for ob in objs:
    me = ob.data
    uv = me.uv_layers.active
    col = me.color_attributes.active_color if me.color_attributes.active_color else None
    mats = [s.material for s in ob.material_slots]
    polys = []
    for p in me.polygons:
        loops = range(p.loop_start, p.loop_start + p.loop_total)
        mat = mats[p.material_index] if p.material_index < len(mats) else None
        polys.append({
            "m": mat.name if mat else None,
            "v": [me.loops[i].vertex_index for i in loops],
            "uv": [list(uv.data[i].uv) for i in loops] if uv else None,
            "c": [[round(c) for c in (x * 31 for x in col.data[i].color_srgb[:3])] if col.data_type == "BYTE_COLOR"
                  else [round(min(1, max(0, c)) * 31) for c in col.data[i].color[:3]] for i in loops] if col else None,
        })
        if mat and mat.name not in materials:
            img = None
            if getattr(mat, "node_tree", None):          # (mat.use_nodes est obsolete en 5.2 et fait planter Blender en mode -b)
                for nd in mat.node_tree.nodes:
                    if nd.type == "TEX_IMAGE" and nd.image:
                        img = nd.image
                        break
            materials[mat.name] = {"image": img.name if img else None, "size": list(img.size) if img else None,
                                   "culling": bool(mat.use_backface_culling)}
            if img and img.name not in images_done and img.size[0] > 0:
                images_done.add(img.name)
                px = img.pixels[:]
                data = bytes(int(round(min(1.0, max(0.0, v)) * 255)) for v in px)
                with open(os.path.join(OUT, "tex", img.name + ".rgba"), "wb") as f:
                    f.write(data)
    m = ob.matrix_world
    out_objs.append({"name": ob.name, "matrix_world": [m[r][c] for r in range(4) for c in range(4)],
                     "vertices": [list(v.co) for v in me.vertices], "polys": polys})
with open(os.path.join(OUT, "scene.json"), "w") as f:
    json.dump({"objects": out_objs, "materials": materials, "collision": collision}, f)
result = {"objets": [o["name"] for o in out_objs], "polygones": sum(len(o["polys"]) for o in out_objs),
          "materiaux": len(materials), "tri_murs": len(collision["walls"]), "tri_sols": len(collision["floors"]), "images": len(images_done), "dossier": OUT}

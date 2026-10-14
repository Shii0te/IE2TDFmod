"""Compare visuellement des textures de la scene Blender a celles du jeu. Usage: python tools/compare_scene_textures.py <dossier_scene> <map> <sortie.png> <texture> [...]"""
import json
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import btx0
import mapmod
import pk_lib

folder, name, out, names = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
sc = json.load(open(folder + "/scene.json"))
b = btx0.Btx0(pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", mapmod.map_key(name)))
bn = {t.name: (i, t) for i, t in enumerate(b.textures)}
sheet = Image.new("RGBA", (len(names) * 140, 2 * 140 + 10), (70, 70, 70, 255))
for k, n in enumerate(names):
    info = sc["materials"][n]
    w, h = info["size"]
    raw = np.frombuffer(open(f"{folder}/tex/{info['image']}.rgba", "rb").read(), np.uint8).reshape(h, w, 4)[::-1]
    i, t = bn[n]
    o = btx0.decode(b, t, b.palette_for(i))
    a = Image.fromarray(np.ascontiguousarray(raw)).resize((128, 128), Image.NEAREST)
    c = o.resize((128, 128), Image.NEAREST)
    sheet.paste(c, (k * 140, 5), c)
    sheet.paste(a, (k * 140, 145), a)
    ra, oa = raw.astype(int), np.array(o).astype(int)
    d = np.abs(ra - oa)[:, :, :3].max(2) > 8
    print(f"{n} (fmt {t.fmt}, {w}x{h}) : {int(d.sum())}/{w * h} pixels differents ; alpha moyen jeu {oa[:, :, 3].mean():.0f}, Blender {ra[:, :, 3].mean():.0f}")
sheet.save(out)

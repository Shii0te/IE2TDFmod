"""
Tests du BTX0 :
  1. reecriture sans remplacement : relecture identique (textures decodees identiques) pour les 210 maps ;
  2. remplacement : on re-encode chaque texture non compressee de plusieurs maps a partir de son image decodee ;
     la relecture doit redonner la meme image. Resume des erreurs par format.
"""
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
import btx0
import btx0write
import pk_lib

ents = pk_lib.entries("data_iz/model/obj/fr/mr_nsbtx")
ident = bad = 0
for k in ents:
    d = pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", k, ents)
    b = btx0.Btx0(d)
    out = btx0write.write_btx0(b)
    b2 = btx0.Btx0(out)
    same = True
    for i, t in enumerate(b.textures):
        t2 = b2.textures[i]
        if (t.name, t.fmt, t.w, t.h) != (t2.name, t2.fmt, t2.w, t2.h):
            same = False
            break
        pa = b.palette_for(i)
        pb = b2.palette_for(i)
        if np.array(btx0.decode(b, t, pa)).tobytes() != np.array(btx0.decode(b2, t2, pb)).tobytes():
            same = False
            break
    ident += same
    bad += not same
print(f"1. reecriture sans changement : {ident} identiques (rendu), {bad} differentes sur {len(ents)}")

stats = defaultdict(Counter)
worst = {}
for k in sorted(ents)[:12]:
    d = pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", k, ents)
    b = btx0.Btx0(d)
    repl, imgs = {}, {}
    for i, t in enumerate(b.textures):
        if t.fmt == 5:
            continue
        img = btx0.decode(b, t, b.palette_for(i))
        data, palb = btx0write.encode_image(img, t.fmt, t.transp0)
        repl[t.name] = (t.fmt, t.w, t.h, t.transp0, data, palb)
        imgs[t.name] = np.array(img)
    out2, renames = btx0write.write_btx0(b, repl, return_renames=True)
    b2 = btx0.Btx0(out2)
    by_name2 = {p.name: p for p in b2.palettes}
    for i, t in enumerate(b2.textures):
        if t.name not in imgs:
            continue
        pal2 = by_name2[renames[t.name][1]] if t.name in renames else b2.palette_for(i)
        new = np.array(btx0.decode(b2, t, pal2)).astype(int)
        old = imgs[t.name].astype(int)
        visible = old[:, :, 3] > 0
        err = int(np.abs(new[:, :, :3] - old[:, :, :3])[visible].max()) if visible.any() else 0
        aerr = int(np.abs(new[:, :, 3] - old[:, :, 3]).max())
        key = f"fmt{t.fmt}{'+transp0' if t.transp0 else ''}"
        stats[key]["total"] += 1
        stats[key]["couleur exacte"] += err == 0
        stats[key]["alpha exact"] += aerr == 0
        if err > 8 and key not in worst:
            worst[key] = (k, t.name, t.w, t.h, err, len(set(map(tuple, old[visible][:, :3]))))
for key, c in sorted(stats.items()):
    print(f"2. {key}: {dict(c)}")
print("   cas defavorables :", worst)

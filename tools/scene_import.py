"""
Import d'une scene Blender (extraite par tools/blender_extract.py) vers une map clonee.

  python tools/scene_import.py <dossier_scene> <map_d_origine> --dest <map_clone> [--collision auto|keep] [--no-merge]

La map d'origine fournit la structure : un modele a un seul objet, ses materiaux (copies exactes des enregistrements :
alpha, culling, couleurs) et le fichier de textures. Les polygones de la scene sont regroupes par materiau (une piece par
materiau). Axes : Blender (x, y, z) -> DS (x, z, -y) apres application de matrix_world ; sommet stocke = DS / echelle du
modele (8). Couleurs de coin 0..31, UV Blender (v vers le haut).
Les textures dont l'image differe de l'original sont ré-encodees (import_textures de mapobj).
Collisions 'auto' : sols = faces tournees vers le haut au niveau du sol, murs = faces verticales qui touchent ce niveau,
plus des murs le long du bord des sols ; groupe 0 = murs, groupe 1 = sols.
"""
import hashlib
import json
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import bcd
import bmd0
import bmd0scene
import bmd0write
import btx0
import btx0write
import gxenc
import mapmod
import mapobj
import material_index
import pk_lib

R_DS = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)      # (x, y, z)_blender -> (x, z, -y)


def load_scene(folder: Path):
    sc = json.loads((folder / "scene.json").read_text())
    polys = []                                    # (materiau, [(sommet DS, uv, couleur)])
    for ob in sc["objects"]:
        M = np.array(ob["matrix_world"]).reshape(4, 4)
        V = np.array([[*v, 1.0] for v in ob["vertices"]]) @ M.T
        V = V[:, :3] @ R_DS.T
        for p in ob["polys"]:
            n = len(p["v"])
            polys.append((p["m"], [(V[p["v"][k]], p["uv"][k] if p["uv"] else (0.0, 0.0),
                                    tuple(p["c"][k]) if p["c"] else (31, 31, 31)) for k in range(n)]))
    return sc, polys


# ------------------------------------------------------------------------------------------------ materiaux

MAT_FIELDS = "<HHIIIIIIHHHHII"
TEX_SIZES = (8, 16, 32, 64, 128, 256, 512, 1024)
FMT_CAP = {1: 32, 2: 4, 3: 16, 4: 256, 6: 8}


def norm_name(n: str) -> str:
    """Retire le suffixe .001/.005... ajoute par Blender aux doublons."""
    return re.sub(r"\.\d{3}$", "", n)


def tex_base(img: str) -> str:
    """'mr09i04t28.png.001' -> 'mr09i04t28'."""
    return norm_name(re.sub(r"\.png(?=(\.\d{3})?$)", "", img, flags=re.I))


def material_from_raw(name: str, raw: bytes):
    f = struct.unpack_from(MAT_FIELDS, raw, 0)
    return bmd0.Material(name, *f[2:], raw=bytes(raw))


def prepare_scene_materials(folder: Path, sc, png_dir: Path):
    """Regroupe les materiaux Blender (suffixes .NNN retires) et ecrit une image par texture distincte.

    Deux materiaux Blender ne sont fusionnes que s'ils ont le meme nom de base, la meme image (contenu identique)
    et le meme reglage de face cachee ; sinon ils restent separes (suffixe _1, _2...). Idem pour les textures.
    Renvoie (nom Blender -> nom final, specs {nom final: {...}}, textures {nom final: image RGBA})."""
    png_dir.mkdir(parents=True, exist_ok=True)
    for old in png_dir.glob("*.png"):
        old.unlink()
    infos = sc["materials"]
    cache = {}

    def image_of(img, size):
        if img not in cache:
            w, h = size
            raw = (folder / "tex" / f"{img}.rgba").read_bytes()
            arr = np.frombuffer(raw, np.uint8).reshape(h, w, 4)[::-1]
            cache[img] = (hashlib.md5(raw).hexdigest(), Image.fromarray(np.ascontiguousarray(arr)))
        return cache[img]

    groups = defaultdict(dict)                 # nom de base -> {(base image, md5, culling): [noms Blender]}
    variants = defaultdict(list)               # base d'image -> [md5]
    for bl, info in infos.items():
        img = info["image"]
        md5 = tb = None
        if img:
            md5, _ = image_of(img, info["size"])
            tb = tex_base(img)
            if md5 not in variants[tb]:
                variants[tb].append(md5)
        groups[norm_name(bl)].setdefault((tb, md5, bool(info["culling"])), []).append(bl)
    matmap, specs, textures = {}, {}, {}
    for base, keys in groups.items():
        for k, ((tb, md5, culling), names) in enumerate(keys.items()):
            final = base if k == 0 else f"{base[:13]}_{k}"
            ftex = None
            if tb:
                v = variants[tb].index(md5)
                ftex = tb if v == 0 else f"{tb[:13]}_{v}"
                if ftex not in textures:
                    img = infos[names[0]]["image"]
                    textures[ftex] = image_of(img, infos[names[0]]["size"])[1]
                    textures[ftex].save(png_dir / f"{ftex}.png")
            specs[final] = {"base": base, "tex": ftex, "tex_base": tb, "culling": culling, "blender": names}
            for bl in names:
                matmap[bl] = final
            if k:
                print(f"  ATTENTION : '{base}' existe en plusieurs variantes (image ou face cachee differente) -> '{final}'")
    return matmap, specs, textures


def resolve_materials(specs, tmpl, idx):
    """Enregistrements de materiaux : map de base, sinon autre map du jeu (index), sinon cree a partir d'un modele.
    Renvoie (liste de bmd0.Material, {origine: [noms]}, {nom: map source})."""
    by_name = {m.name: m for m in tmpl.materials}
    donor = Counter(m.raw for m in tmpl.materials).most_common(1)[0][0]
    out, report, src_map = [], defaultdict(list), {}
    for final, sp in specs.items():
        base = sp["base"]
        if base in by_name:
            raw, origin = by_name[base].raw, "map de base"
        else:
            cands = idx.get(base, [])
            hints = re.findall(r"mr\d\d[a-z]\d\d", base + " " + (sp["tex_base"] or ""))
            cand = next((c for h in hints for c in cands if c["map"] == h), cands[0] if cands else None)
            if cand:
                raw, origin = bytes.fromhex(cand["raw"]), f"jeu : {cand['map']}"
                src_map[final] = cand["map"]
            else:
                raw, origin = donor, "cree (aucun equivalent dans le jeu)"
        raw = bytearray(raw)
        attr = struct.unpack_from("<I", raw, 12)[0]
        if sp["culling"] != ((attr & 0xC0) == 0x80):           # face cachee : 0x80 = on ne dessine que l'avant
            struct.pack_into("<I", raw, 12, (attr & ~0xC0) | (0x80 if sp["culling"] else 0xC0))
        m = material_from_raw(final, bytes(raw))
        m.texture, m.palette = sp["tex"], None
        out.append(m)
        report[origin].append(final)
    return out, report, src_map


def encode_new_texture(name, img, src):
    """Image RGBA -> (fmt, w, h, transp0, donnees, palette). `src` = (fmt, transp0) de la texture d'origine ou None."""
    img = img.convert("RGBA")
    w, h = img.size
    if w not in TEX_SIZES or h not in TEX_SIZES:
        raise ValueError(f"texture {name} : {w}x{h} (puissances de 2 de 8 a 1024 requises)")
    arr = np.array(img)
    a = arr[:, :, 3]
    opaque = a >= 128
    n = len({tuple(p) for p in arr[opaque][:, :3]}) if opaque.any() else 1
    semi = bool(((a >= 8) & (a <= 247)).any() and ((a > 8) & (a < 247)).sum() > 0)
    clear = bool((a < 128).any())
    need = n + (1 if clear and not semi else 0)
    fmt = src[0] if src and src[0] in (1, 2, 3, 4, 6, 7) else None
    if fmt in FMT_CAP and need > FMT_CAP[fmt]:
        fmt = None
    if semi and fmt not in (1, 6, 7):
        fmt = None
    if fmt is None:
        if semi:
            fmt = 6 if n <= 8 else 1 if n <= 32 else 7
        else:
            fmt = 3 if need <= 16 else 4 if need <= 256 else 7
    transp0 = fmt in (2, 3, 4) and (clear or bool(src and src[1]))
    data, pal = btx0write.encode_image(img, fmt, transp0)
    return fmt, w, h, transp0, data, pal


_btx_cache = {}


def source_texture(tb, maps):
    """(fmt, transp0) de la texture `tb` dans la premiere des maps `maps` qui la contient."""
    for mp in maps:
        if mp not in _btx_cache:
            try:
                _btx_cache[mp] = btx0.Btx0(pk_lib.block(mapobj.NSBTX, mapmod.map_key(mp)))
            except Exception:
                _btx_cache[mp] = None
        b = _btx_cache[mp]
        if b:
            t = next((t for t in b.textures if t.name == tb), None)
            if t:
                return (t.fmt, t.transp0)
    return None


def write_scene_pngs(folder: Path, sc, outdir: Path):
    outdir.mkdir(parents=True, exist_ok=True)
    for info in sc["materials"].values():
        img = info["image"]
        if not img:
            continue
        w, h = info["size"]
        raw = np.frombuffer((folder / "tex" / f"{img}.rgba").read_bytes(), np.uint8).reshape(h, w, 4)[::-1]
        stem = img[:-4] if img.lower().endswith(".png") else img
        Image.fromarray(np.ascontiguousarray(raw)).save(outdir / f"{stem}.png")


def render_prefix(rc: bytes) -> bytes:
    """Octets des commandes de rendu avant la premiere liaison de materiau."""
    p = 0
    while True:
        op = rc[p]
        if op in (0x04, 0x24, 0x44):
            return rc[:p]
        p += 1 + (2 + 3 * rc[p + 2] if op == 0x09 else bmd0scene.PARAM_LEN[op])


def build_pieces(polys, tmpl, M, tex_dims, merge, materials=None):
    """Regroupe les polygones par materiau -> (materiaux utilises, pieces)."""
    Minv = np.linalg.inv(M)
    by_mat = defaultdict(list)
    for mat, corners in polys:
        by_mat[mat].append(corners)
    materials = tmpl.materials if materials is None else materials
    order = [m for m in materials if m.name in by_mat]
    missing = [n for n in by_mat if n not in {m.name for m in materials}]
    if missing:
        raise ValueError(f"materiaux absents du modele d'origine : {missing[:5]} (utiliser des materiaux du jeu)")
    pieces, mats, stats = [], [], []
    for mat in order:
        w, h = tex_dims.get(mat.texture, (max(1, mat.width), max(1, mat.height)))
        stored, verts, uv_l, col_l, ps = {}, [], [], [], []

        def vtx(c):
            P, uv, col = c
            s = (Minv @ np.array([*P, 1.0]))[:3]
            sq = tuple(int(round(float(x) * 4096)) for x in s)
            if any(abs(q) > 32767 for q in sq):
                raise ValueError(f"sommet hors portee de la DS : {np.round(P, 2)} (|coordonnee| < 64 requise)")
            uq = (int(round(uv[0] * w * 16)), int(round((1 - uv[1]) * h * 16)))
            k = (sq, uq, col)
            if k not in stored:
                stored[k] = len(verts)
                verts.append(tuple(q / 4096 for q in sq))
                uv_l.append((uq[0] / 16, uq[1] / 16))
                col_l.append(col)
            return stored[k]
        for corners in by_mat[mat.name]:
            ids = [vtx(c) for c in corners]
            if len(ids) > 4:                                   # polygones de plus de 4 cotes : eventail
                ps += [(ids[0], ids[k], ids[k + 1]) for k in range(1, len(ids) - 1)]
            elif len(set(ids)) == len(ids):
                ps.append(tuple(ids))
        if merge:
            ps = mapobj.merge_triangles(ps, verts, uv_l)
        mesh = bmd0.Mesh(verts, uv_l, col_l, [(0, 0, 1)] * len(verts), [], ps)
        for p in ps:
            mesh.tris += [tuple(p)] if len(p) == 3 else [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
        pieces.append(bmd0.Piece(f"polygon{len(pieces)}", gxenc.encode_mesh(mesh, with_color=True), tmpl.pieces[0].unknown))
        mats.append(mat)
        stats.append((len(ps), mapobj._verts(pieces[-1])))
    return mats, pieces, stats


# ------------------------------------------------------------------------------------------------ collisions

def auto_collision_triangles(polys, scale=mapobj.COLLISION_SCALE):
    """Sols et murs en coordonnees de collision (entiers 1/4096) a partir des polygones du monde DS."""
    info = []
    for _mat, corners in polys:
        P = np.array([c[0] for c in corners])
        n = np.zeros(3)
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]
            n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
        area = np.linalg.norm(n) / 2
        if area > 1e-9:
            info.append((P, n / (2 * area), area))
    ups = [(P, a) for P, n, a in info if n[1] > 0.8 and a > 0.5]
    # niveau du sol = hauteur la plus frequente (ponderee par l'aire) parmi les faces tournees vers le haut
    hist = Counter()
    for P, a in ups:
        hist[round(float(P[:, 1].mean()) * 4) / 4] += a
    yg = hist.most_common(1)[0][0]
    floors, walls = [], []
    for P, n, a in info:
        lo, hi = P[:, 1].min(), P[:, 1].max()
        if n[1] > 0.8 and lo >= yg - 0.5 and hi <= yg + 0.8:
            floors.append(P)
        elif abs(n[1]) < 0.35 and lo <= yg + 0.8 and hi - lo >= 0.4:
            walls.append(P)

    def tris_of(P):
        return [(P[0], P[k], P[k + 1]) for k in range(1, len(P) - 1)]
    floor_tris = [t for P in floors for t in tris_of(P)]
    # murs le long du bord des sols : aretes qui n'appartiennent qu'a un seul triangle de sol
    edge_count, edge_tri = Counter(), {}
    q = lambda p: tuple(np.round(p, 3))
    for t in floor_tris:
        for e in range(3):
            key = frozenset((q(t[e]), q(t[(e + 1) % 3])))
            edge_count[key] += 1
            edge_tri[key] = (t[e], t[(e + 1) % 3], np.mean(t, axis=0))
    border = []
    T = np.array([[t[0][[0, 2]], t[1][[0, 2]], t[2][[0, 2]]] for t in floor_tris])

    def covered(pt):
        p = np.array([pt[0], pt[2]])
        a, b, c = T[:, 0], T[:, 1], T[:, 2]
        cr = lambda u, v, w: (v[:, 0] - u[:, 0]) * (w[:, 1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (w[:, 0] - u[:, 0])
        P = np.broadcast_to(p, a.shape)
        d1, d2, d3 = cr(a, b, P), cr(b, c, P), cr(c, a, P)
        return bool(np.any(((d1 >= 0) & (d2 >= 0) & (d3 >= 0)) | ((d1 <= 0) & (d2 <= 0) & (d3 <= 0))))
    for key, c in edge_count.items():
        if c != 1:
            continue
        a, b, ctr = edge_tri[key]
        mid, ed = (a + b) / 2, b - a
        out = np.array([ed[2], 0.0, -ed[0]])
        if np.linalg.norm(out) < 1e-9:
            continue
        out /= np.linalg.norm(out)
        if np.dot(out, ctr - mid) > 0:
            out = -out
        if covered(mid + out * 0.08):                          # sol voisin (ex. bandes d'un passage pieton sur la route)
            continue
        lo, hi = yg - 0.5, yg + 2.0
        A0, B0, B1, A1 = np.array([a[0], lo, a[2]]), np.array([b[0], lo, b[2]]), np.array([b[0], hi, b[2]]), np.array([a[0], hi, a[2]])
        nrm = np.cross(B0 - A0, A1 - A0)
        if np.dot(nrm, ctr - (a + b) / 2) < 0:                 # la normale doit regarder vers l'interieur du sol
            A0, B0, B1, A1 = B0, A0, A1, B1
        border.append([A0, B0, B1, A1])
    wall_tris = [t for P in walls for t in tris_of(P)] + [t for Q in border for t in tris_of(Q)]
    # sols orientes vers le haut
    up_tris = []
    for t in floor_tris:
        n = np.cross(t[1] - t[0], t[2] - t[0])
        up_tris.append(t if n[1] > 0 else (t[0], t[2], t[1]))
    conv = lambda ts: [tuple(tuple(p / scale * 4096) for p in t) for t in ts]
    return conv(wall_tris), conv(up_tris), {"niveau_du_sol": yg, "faces_sol": len(floors), "faces_mur": len(walls),
                                            "murs_de_bord": len(border)}


def user_collision(sc, scale=mapobj.COLLISION_SCALE):
    """Triangles de collision dessines dans Blender (COL_WALL*/COL_FLOOR*) -> unites de collision ; (None si absents)."""
    col = sc.get("collision") or {}

    def conv(tris, up=False):
        out = []
        for t in tris:
            P = [np.array(v) @ R_DS.T for v in t]
            if up and np.cross(P[1] - P[0], P[2] - P[0])[1] < 0:
                P = [P[0], P[2], P[1]]
            out.append(tuple(tuple(p / scale * 4096) for p in P))
        return out
    return (conv(col["walls"]) if col.get("walls") else None), (conv(col["floors"], True) if col.get("floors") else None)


def apply_collisions(name, dest, polys, mode, sc=None):
    d = pk_lib.block(mapobj.BCD, 36 * mapmod.map_key(name) + 10)
    head, groups, _ = bcd.read_bcd(d)
    if mode == "keep":
        print("collisions : conservees (celles de la map d'origine)")
        return
    walls, floors, info = auto_collision_triangles(polys)
    uw, uf = user_collision(sc) if sc else (None, None)
    src = []
    for label, mine, auto in (("murs", uw, walls), ("sols", uf, floors)):
        src.append(f"{label} : {'dessines dans Blender' if mine else 'automatiques'}")
    walls, floors = uw or walls, uf or floors
    print("collisions -", " ; ".join(src))
    groups[0] = bcd.group_from_triangles(groups[0].head_raw, walls)
    if len(groups) > 1:
        groups[1] = bcd.group_from_triangles(groups[1].head_raw, floors)
        for g in groups[2:]:
            g.verts, g.tris = [], []
    out = bcd.write_bcd(head, groups, recompute_bbox=True)
    mapmod.replace_block(mapobj.BCD, 36 * mapmod.map_key(dest) + 10, out, compress=False)
    print(f"collisions : (sol a y={info['niveau_du_sol']}, {info['faces_sol']} faces de sol, "
          f"{info['faces_mur']} faces de mur, {info['murs_de_bord']} murs de bord) -> "
          f"{len(groups[0].tris)} triangles de murs, {len(groups[1].tris) if len(groups) > 1 else 0} de sols")


# ------------------------------------------------------------------------------------------------ principal

def import_scene(folder: Path, name: str, dest: str, collision="auto", merge=True):
    sc, polys = load_scene(folder)
    png_dir = folder / "png"
    matmap, specs, textures = prepare_scene_materials(folder, sc, png_dir)
    if any(mat is None for mat, _c in polys):
        raise ValueError("des polygones n'ont aucun materiau")
    polys = [(matmap[mat], corners) for mat, corners in polys]
    src_models = mapobj.models_of(name)
    assert len(src_models) == 1, "map a plusieurs modeles : non gere"
    key0, d0, tmpl = src_models[0]
    draws = bmd0scene.draw_list(tmpl)
    M = draws[0]["matrix"]
    assert len({tuple(np.round(x["matrix"].flatten(), 6)) for x in draws}) == 1, "plusieurs matrices d'objet"
    Kd = mapmod.map_key(dest)
    btx = btx0.Btx0(pk_lib.block(mapobj.NSBTX, mapmod.map_key(name)))
    tex_dims = {t.name: (t.w, t.h) for t in btx.textures}
    # materiaux : map de base, autres maps du jeu (index), ou crees ; textures nouvelles ajoutees au fichier de textures
    materials, report, src_map = resolve_materials(specs, tmpl, material_index.load())
    base_tex = {t.name: i for i, t in enumerate(btx.textures)}
    pal_of_tex = {m.texture: m.palette for m in tmpl.materials if m.texture and m.palette}
    for mt in materials:
        if mt.texture in base_tex:
            mt.palette = pal_of_tex.get(mt.texture) or (btx.palette_for(base_tex[mt.texture]).name if btx.palettes else None)
    additions = {}
    for final, img in textures.items():
        if final in base_tex:
            continue
        sp = next(sp for sp in specs.values() if sp["tex"] == final)
        maps = [src_map[m] for m, spx in specs.items() if spx["tex"] == final and m in src_map]
        maps += re.findall(r"mr\d\d[a-z]\d\d", sp["tex_base"] or "")
        additions[final] = encode_new_texture(final, img, source_texture(sp["tex_base"], maps))
    repl, renames = mapobj.import_textures(name, btx, src_models, png_dir, Kd, tex_dims, additions)
    for tex, (fmt, w, h, _tr, _d, _p) in additions.items():
        tex_dims[tex] = (w, h)
    for mt in materials:
        if mt.texture in additions:
            fmt, w, h = additions[mt.texture][:3]
            raw = bytearray(mt.raw)
            struct.pack_into("<HH", raw, 32, w, h)
            mt.raw, mt.width, mt.height = bytes(raw), w, h
            mt.palette = renames[mt.texture][1] if mt.texture in renames else None
    for origin, names in report.items():
        print(f"  materiaux [{origin}] : {len(names)}" + (f" ({', '.join(names[:6])}{' ...' if len(names) > 6 else ''})"
                                                         if origin.startswith("cree") or origin.startswith("jeu") else ""))
    mats, pieces, stats = build_pieces(polys, tmpl, M, tex_dims, merge, materials)
    # modele : on garde l'en-tete, l'objet et les inverse-binds de l'original
    m = bmd0.Model(tmpl.name, dict(tmpl.header), mats, pieces, tmpl.objects, b"", tmpl.inv_binds)
    m.materials = [bmd0.Material(**{**mm.__dict__}) for mm in mats]
    prefix = render_prefix(tmpl.render_cmds)
    m.render_cmds = prefix + b"".join(bytes([0x04, i, 0x05, i]) for i in range(len(pieces))) + b"\x2b\x01"
    tp, pp = defaultdict(list), defaultdict(list)
    for i, mat in enumerate(m.materials):
        if mat.texture:
            tp[mat.texture].append(i)
        if mat.palette:
            pp[mat.palette].append(i)
    m.header["tex_pairs"] = list(tp.items())
    m.header["pal_pairs"] = list(pp.items())
    mapobj.apply_texture_changes(m, repl, renames)
    m.header["counts"] = bmd0write.count_prims(m.pieces)
    pts = [v for p in m.pieces for v in bmd0.decode_piece(p.gpu).verts]
    lo = [min(v[i] for v in pts) for i in range(3)]
    hi = [max(v[i] for v in pts) for i in range(3)]
    m.header["bbox"] = tuple(max(-32768, min(32767, round(x * 4096))) for x in lo + [hi[i] - lo[i] for i in range(3)])
    out = bmd0write.write_bmd0(m, version=int.from_bytes(d0[6:8], "little"))
    mapmod.replace_block(mapobj.NSBMD, (36 * Kd + 22) * 100 + (key0 - (36 * mapmod.map_key(name) + 22) * 100), out)
    apply_collisions(name, dest, polys, collision, sc)
    npoly = sum(s[0] for s in stats)
    nvert = sum(s[1] for s in stats)
    flag = lambda v, lim: "  <-- DEPASSE la limite de la DS" if v > lim else ""
    print(f"modele : {len(pieces)} pieces / {len(mats)} materiaux, {npoly} polygones (limite ~{mapobj.LIMIT_POLYS})"
          f"{flag(npoly, mapobj.LIMIT_POLYS)}, {nvert} sommets envoyes (limite ~{mapobj.LIMIT_VERTS}){flag(nvert, mapobj.LIMIT_VERTS)}")
    print(f"  ancien modele : {len(d0)} octets ; nouveau : {len(out)} octets ; boite DS "
          f"x[{lo[0] * 8:.1f},{hi[0] * 8:.1f}] y[{lo[1] * 8:.1f},{hi[1] * 8:.1f}] z[{lo[2] * 8:.1f},{hi[2] * 8:.1f}]")


if __name__ == "__main__":
    if len(sys.argv) < 3 or "--dest" not in sys.argv:
        sys.exit(__doc__)
    coll = sys.argv[sys.argv.index("--collision") + 1] if "--collision" in sys.argv else "auto"
    import_scene(Path(sys.argv[1]), sys.argv[2], sys.argv[sys.argv.index("--dest") + 1], coll, "--no-merge" not in sys.argv)

"""
Passerelle Blender <-> map du jeu, au format OBJ (Blender conserve les quadrilateres a l'export OBJ).

  python tools/mapobj.py export <map> <dossier>        ROM originale -> <dossier>/<map>.obj, .mtl, tex/*.png
  python tools/mapobj.py import <map> <fichier.obj> [--dest <map_destination>]
                                                        OBJ modifie -> modeles de la map (dans rom/extracted)

Conventions (a ne pas changer dans Blender) :
  - un objet par piece, nomme  <modele>__<piece>  (ex. mr02b07m01__polygon12) ; le suffixe .001 de Blender est ignore ;
  - un materiau par texture (nom = materiau d'origine, ex. mr02b07t54) ;
  - coordonnees du MONDE (modeles assembles comme dans le jeu), axes OBJ par defaut : Y vers le haut, -Z vers l'avant ;
  - sommets : 'v x y z r g b' (couleur = eclairage precalcule du jeu), 'vt' en convention OBJ (v vers le haut).
Une piece dont la geometrie n'a pas change est conservee octet pour octet (bandes de triangles d'origine comprises).
"""
import re
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import bmd0
import bmd0scene
import bmd0write
import btx0
import btx0write
import gxenc
import mapmod
import pk_lib

NSBMD = "data_iz/model/obj/fr/mr_nsbmd"
NSBTX = "data_iz/model/obj/fr/mr_nsbtx"
BCD = "data_iz/model/obj/fr/mr_bcd"
LIMIT_POLYS = 2048
LIMIT_VERTS = 6144
COLLISION_SCALE = 8.0     # monde = sommet de collision (espace du modele) * 8 ; verifie visuellement sur mr02b07


def models_of(name: str, extracted=False):
    """Modeles de la map : liste de (cle, octets, Model)."""
    K = mapmod.map_key(name)
    base = (36 * K + 22) * 100
    out = []
    if extracted:
        pkh = (mapmod.EXTRACTED / (NSBMD + ".pkh")).read_bytes()
        keys = [k for k, _, _ in mapmod.read_entries(pkh) if base < k < base + 100]
        get = lambda k: mapmod.get_block(NSBMD, k)
    else:
        ents = pk_lib.entries(NSBMD)
        keys = sorted(k for k in ents if base < k < base + 100)
        get = lambda k: pk_lib.block(NSBMD, k, ents)
    for k in keys:
        d = get(k)
        out.append((k, d, bmd0.read_bmd0(d)[0]))
    return out


def piece_world(mesh, M):
    """Sommets d'un Mesh (espace stocke) -> monde."""
    P = np.array([[*v, 1.0] for v in mesh.verts]).reshape(-1, 4)
    return (P @ M.T)[:, :3] if len(P) else P[:, :3]


# ------------------------------------------------------------------------------------------------ export

def export_map(name: str, outdir: Path):
    outdir = Path(outdir)
    (outdir / "tex").mkdir(parents=True, exist_ok=True)
    K = mapmod.map_key(name)
    btx = btx0.Btx0(pk_lib.block(NSBTX, K))
    tex_by_name = {t.name: t for t in btx.textures}
    pal_by_name = {p.name: p for p in btx.palettes}
    obj, mtl = [f"# map {name} (K={K}) - export de rom/original ; voir tools/mapobj.py", f"mtllib {name}.mtl"], []
    seen_mats = {}
    vbase = tbase = 1
    n_poly = n_vert = 0
    for key, d, m in models_of(name):
        for dr in bmd0scene.draw_list(m):
            piece, mat = m.pieces[dr["piece"]], m.materials[dr["material"]]
            mesh = bmd0.decode_piece(piece.gpu)
            W = piece_world(mesh, dr["matrix"])
            tex = tex_by_name.get(mat.texture)
            w, h = (tex.w, tex.h) if tex else (max(1, mat.width), max(1, mat.height))
            if mat.name not in seen_mats:
                seen_mats[mat.name] = mat.texture
                if tex is not None:
                    pal = pal_by_name.get(mat.palette)
                    btx0.decode(btx, tex, pal).save(outdir / "tex" / f"{mat.texture}.png")
                    mtl += [f"newmtl {mat.name}", "Kd 1.0 1.0 1.0", f"map_Kd tex/{mat.texture}.png", ""]
                else:
                    mtl += [f"newmtl {mat.name}", "Kd 0.8 0.8 0.8", ""]
            # sommets soudes par (position, couleur) et UV par valeur
            vkey, tkey, vlines, tlines, corner = {}, {}, [], [], []
            for i, (x, y, z) in enumerate(W):
                c = tuple(mesh.colors[i])
                k = (round(x, 5), round(y, 5), round(z, 5), c)
                if k not in vkey:
                    vkey[k] = len(vkey)
                    vlines.append(f"v {k[0]:.5f} {k[1]:.5f} {k[2]:.5f} {c[0] / 31:.4f} {c[1] / 31:.4f} {c[2] / 31:.4f}")
                u, v = mesh.uvs[i]
                t = (round(u / w, 5), round(1 - v / h, 5))
                if t not in tkey:
                    tkey[t] = len(tkey)
                    tlines.append(f"vt {t[0]:.5f} {t[1]:.5f}")
                corner.append((vkey[k], tkey[t]))
            obj.append(f"o {m.name}__{piece.name}")
            obj += vlines + tlines
            obj.append(f"usemtl {mat.name}")
            for poly in mesh.polys:
                obj.append("f " + " ".join(f"{corner[i][0] + vbase}/{corner[i][1] + tbase}" for i in poly))
            vbase += len(vkey)
            tbase += len(tkey)
            n_poly += len(mesh.polys)
            n_vert += sum(len(p) for p in mesh.polys)
    # collisions : un objet par groupe (g0 = murs, g1 = sols d'apres mr02b07), triangles en coordonnees du monde
    import bcd
    _, groups, _ = bcd.read_bcd(pk_lib.block(BCD, 36 * K + 10))
    mtl += ["newmtl collision", "Kd 1.0 0.2 0.2", "d 0.4", ""]
    for gi, g in enumerate(groups):
        if not g.verts:
            continue
        obj.append(f"o collision__g{gi}")
        for x, y, z in g.verts:
            obj.append(f"v {x / 4096 * COLLISION_SCALE:.5f} {y / 4096 * COLLISION_SCALE:.5f} {z / 4096 * COLLISION_SCALE:.5f}")
        obj.append("usemtl collision")
        for a, b, c, _ in g.tris:
            obj.append(f"f {a + vbase} {b + vbase} {c + vbase}")
        vbase += len(g.verts)
    (outdir / f"{name}.obj").write_text("\n".join(obj) + "\n")
    (outdir / f"{name}.mtl").write_text("\n".join(mtl))
    print(f"export : {outdir / (name + '.obj')} ; {n_poly} polygones (limite DS ~{LIMIT_POLYS}/image), "
          f"{len(seen_mats)} materiaux, {len(groups)} groupe(s) de collision, textures dans {outdir / 'tex'}")


# ------------------------------------------------------------------------------------------------ import

def parse_obj(path: Path):
    """-> {objet: {'material': str, 'polys': [[(pos, uv|None), ...]]}}, positions [(x,y,z,col|None)], uvs [(u,v)]."""
    pos, uvs, objs = [], [], {}
    cur, mat = None, None

    def idx(s, n):
        i = int(s)
        return i - 1 if i > 0 else n + i
    for line in Path(path).read_text(errors="replace").splitlines():
        p = line.split()
        if not p or p[0].startswith("#"):
            continue
        if p[0] == "v":
            x, y, z = map(float, p[1:4])
            col = tuple(float(c) for c in p[4:7]) if len(p) >= 7 else None
            pos.append((x, y, z, col))
        elif p[0] == "vt":
            uvs.append((float(p[1]), float(p[2])))
        elif p[0] in ("o", "g"):
            cur = re.sub(r"\.\d{3}$", "", p[1])
            objs.setdefault(cur, {"material": mat, "polys": []})
        elif p[0] == "usemtl":
            mat = p[1]
            if cur:
                objs[cur]["material"] = mat
        elif p[0] == "f":
            if cur is None:
                cur = "sans_nom"
                objs.setdefault(cur, {"material": mat, "polys": []})
            corners = []
            for tok in p[1:]:
                f = tok.split("/")
                corners.append((idx(f[0], len(pos)), idx(f[1], len(uvs)) if len(f) > 1 and f[1] else None))
            objs[cur]["polys"].append(corners)
    return objs, pos, uvs


def canonical(poly):
    """Anneau de sommets (tuples hachables) ramene a sa plus petite rotation."""
    k = min(range(len(poly)), key=lambda i: poly[i])
    return tuple(poly[k:] + poly[:k])


def merge_triangles(polys, verts, uvs):
    """Fusionne des paires de triangles qui partagent une arete en quadrilateres (un polygone de la DS au lieu de deux).
    Conditions : meme plan, quadrilatere convexe, cartographie de texture affine. polys : tuples d'indices de sommets."""
    P = np.array(verts, dtype=float)
    U = np.array(uvs, dtype=float)
    tris = [p for p in polys if len(p) == 3]
    others = [p for p in polys if len(p) != 3]
    edge = {}
    for ti, t in enumerate(tris):
        for e in range(3):
            edge.setdefault((t[e], t[(e + 1) % 3]), []).append(ti)
    used, quads = set(), []
    for ti, t in enumerate(tris):
        if ti in used:
            continue
        for e in range(3):
            a, b, x = t[e], t[(e + 1) % 3], t[(e + 2) % 3]
            for tj in edge.get((b, a), []):
                if tj == ti or tj in used:
                    continue
                u = tris[tj]
                y = u[([i for i in range(3) if u[i] == b][0] + 2) % 3]
                ring = (a, y, b, x)
                if _good_quad(ring, P, U):
                    quads.append(ring)
                    used |= {ti, tj}
                    break
            if ti in used:
                break
    rest = [t for i, t in enumerate(tris) if i not in used]
    return others + quads + rest


def _good_quad(ring, P, U):
    q = P[list(ring)]
    n = np.cross(q[1] - q[0], q[2] - q[0])
    ln = np.linalg.norm(n)
    if ln < 1e-12:
        return False
    n /= ln
    if abs(np.dot(q[3] - q[0], n)) > 0.002:                        # pas plan (tolerance ~ 8 unites de quantification)
        return False
    for i in range(4):                                             # convexe, meme sens de rotation partout
        if np.dot(np.cross(q[(i + 1) % 4] - q[i], q[(i + 2) % 4] - q[(i + 1) % 4]), n) <= 1e-12:
            return False
    # cartographie affine : l'UV du 4e sommet doit etre predite par les trois autres (coordonnees barycentriques)
    A = np.array([q[1] - q[0], q[2] - q[0]]).T
    coef, *_ = np.linalg.lstsq(A, q[3] - q[0], rcond=None)
    uv = U[list(ring)]
    pred = uv[0] + coef[0] * (uv[1] - uv[0]) + coef[1] * (uv[2] - uv[0])
    return bool(np.abs(pred - uv[3]).max() <= 0.3)                 # 0,3 texel


def build_mesh(ob, Minv, w, h, pos, uvs, orig_color):
    """Objet OBJ -> (sommets en espace stocke, UV en texels, couleurs, polygones) ; sommets soudes par (position, UV, couleur)."""
    stored, verts, uv_l, col_l = {}, [], [], []

    def vertex(c):
        pi_, ti_ = c
        x, y, z, col = pos[pi_]
        s = (Minv @ np.array([x, y, z, 1.0]))[:3]
        sq = tuple(int(round(float(v) * 4096)) for v in s)
        if any(abs(q) > 32767 for q in sq):
            raise ValueError(f"sommet hors limites du modele ({x:.2f}, {y:.2f}, {z:.2f}) : au-dela de la portee de la DS")
        u, v = uvs[ti_] if ti_ is not None else (0.0, 0.0)
        uq = (int(round(u * w * 16)), int(round((1 - v) * h * 16)))
        if col is not None:
            colr = tuple(max(0, min(31, int(round(c * 31)))) for c in col)
        else:
            colr = orig_color.get((round(x * 512), round(y * 512), round(z * 512), uq), (31, 31, 31))
        k = (sq, uq, colr)
        if k not in stored:
            stored[k] = len(verts)
            verts.append(tuple(q / 4096 for q in sq))
            uv_l.append((uq[0] / 16, uq[1] / 16))
            col_l.append(colr)
        return stored[k]
    polys = [tuple(vertex(c) for c in poly) for poly in ob["polys"]]
    return verts, uv_l, col_l, polys


def add_pieces(m, objs, pos, uvs, used_objs, tex_dims, merge=True):
    """Cree une piece pour chaque objet 'modele__nom' de l'OBJ sans piece correspondante.
    Reutilise un materiau existant du modele (usemtl) ; la piece est dessinee avec la matrice commune des pieces."""
    new = [o for o in objs if o.startswith(m.name + "__") and o not in used_objs and not o.startswith("collision__")]
    if not new:
        return 0, 0, 0
    draws = bmd0scene.draw_list(m)
    mats = {tuple(np.round(dr["matrix"].flatten(), 6)) for dr in draws}
    if len(mats) != 1:
        raise ValueError(f"{m.name} : modele a plusieurs matrices d'objet, creation de pieces non geree")
    M = draws[0]["matrix"]
    Minv = np.linalg.inv(M)
    mat_idx = {mat.name: i for i, mat in enumerate(m.materials)}
    rc = bytearray(m.render_cmds)
    # le groupe de dessin se termine par 0x2B (echelle bas) suivi de 0x01 (fin) : on insere avant
    assert rc[-2:] == bytes([0x2B, 0x01]), f"commandes de rendu inattendues : {rc.hex(' ')}"
    total_polys = total_verts = created = 0
    for oname in new:
        ob = objs[oname]
        if ob["material"] not in mat_idx:
            print(f"  IGNORE {oname} : materiau '{ob['material']}' inexistant dans {m.name} "
                  f"(materiaux disponibles : {list(mat_idx)[:4]}...)")
            continue
        if len(m.pieces) >= 255:
            print(f"  IGNORE {oname} : trop de pieces (255 maximum)")
            continue
        mat = m.materials[mat_idx[ob["material"]]]
        w, h = tex_dims.get(mat.texture, (max(1, mat.width), max(1, mat.height)))
        verts, uv_l, col_l, polys = build_mesh(ob, Minv, w, h, pos, uvs, {})
        if merge:
            polys = merge_triangles(polys, verts, uv_l)
        mesh = bmd0.Mesh(verts, uv_l, col_l, [(0, 0, 1)] * len(verts), [], polys)
        pname = oname.split("__", 1)[1][:16] or f"piece{len(m.pieces)}"
        while pname in [p.name for p in m.pieces]:
            pname = (pname[:12] + f"_{len(m.pieces)}")[:16]
        piece = bmd0.Piece(pname, gxenc.encode_mesh(mesh, with_color=True), m.pieces[0].unknown)
        m.pieces.append(piece)
        pi = len(m.pieces) - 1
        rc[-2:-2] = bytes([0x04, mat_idx[ob["material"]], 0x05, pi])
        used_objs.add(oname)
        created += 1
        total_polys += len(polys)
        total_verts += _verts(piece)
        print(f"  nouvelle piece {pname} ({len(polys)} polygones, materiau {ob['material']})")
    m.render_cmds = bytes(rc)
    return created, total_polys, total_verts


def import_textures(name, btx, src_models, tex_dir: Path, Kd: int, tex_dims, additions=None):
    """Lit les PNG modifies de tex_dir, re-encode ceux qui different de l'original, reecrit le BTX0 du clone.
    Renvoie (remplacements, renommages de palettes) ; met a jour tex_dims avec les nouvelles dimensions."""
    from PIL import Image
    additions = additions or {}
    if not tex_dir.is_dir() and not additions:
        return {}, {}
    pal_name_of = {}
    for _, _, m0 in src_models:
        for mat in m0.materials:
            if mat.texture and mat.palette:
                pal_name_of.setdefault(mat.texture, mat.palette)
    pal_by_name = {p.name: p for p in btx.palettes}
    repl = {}
    for i, t in enumerate(btx.textures):
        png = tex_dir / f"{t.name}.png"
        if not png.exists() or t.name in additions:
            continue
        orig = btx0.decode(btx, t, pal_by_name.get(pal_name_of.get(t.name)) or btx.palette_for(i))
        new = Image.open(png).convert("RGBA")
        if new.size == orig.size:
            a, b = np.array(new).astype(int), np.array(orig).astype(int)
            vis = (a[:, :, 3] > 0) | (b[:, :, 3] > 0)
            if not vis.any() or (np.abs(a - b)[vis].max() <= 3):
                continue                                   # inchangee (tolerance aux profils de couleur)
        fmt = t.fmt if t.fmt != 5 else 7
        if t.fmt == 5:
            print(f"  texture {t.name} : format 4x4 compresse -> couleur directe (plus lourd en memoire de textures)")
        data, palb = btx0write.encode_image(new, fmt, t.transp0)
        repl[t.name] = (fmt, new.width, new.height, t.transp0, data, palb)
        tex_dims[t.name] = new.size
    renames = {}
    if repl or additions:
        out, renames = btx0write.write_btx0(btx, repl, return_renames=True, additions=additions)
        mapmod.replace_block(NSBTX, Kd, out)
        if repl:
            print(f"textures : {len(repl)} modifiee(s) : {sorted(repl)[:6]}{' ...' if len(repl) > 6 else ''}"
                  f"{', ' + str(len([r for r in renames.values() if r[0]])) + ' palette(s) dediee(s)' if renames else ''}")
        if additions:
            added = sum(len(v[4]) + len(v[5]) for v in additions.values())
            print(f"textures : {len(additions)} ajoutee(s) ({added} octets de donnees et palettes)")
    return repl, renames


def apply_texture_changes(m, repl, renames) -> int:
    """Met a jour les materiaux d'un modele (dimensions, palette dediee). Renvoie le nombre de materiaux touches."""
    touched = 0
    for k, mat in enumerate(m.materials):
        if mat.texture not in repl:
            continue
        fmt, w, h, _tr, _data, _pal = repl[mat.texture]
        raw = bytearray(mat.raw)
        struct.pack_into("<HH", raw, 32, w, h)
        mat.raw, mat.width, mat.height = bytes(raw), w, h
        touched += 1
        if mat.texture in renames:
            old, new = renames[mat.texture]
            pairs = [(nm, [i for i in ids if i != k]) if nm == old else (nm, ids) for nm, ids in m.header["pal_pairs"]]
            pairs = [(nm, ids) for nm, ids in pairs if ids]
            if new in [nm for nm, _ in pairs]:
                pairs = [(nm, ids + [k]) if nm == new else (nm, ids) for nm, ids in pairs]
            else:
                pairs.append((new, [k]))
            m.header["pal_pairs"] = pairs
            mat.palette = new
    return touched


def import_map(name: str, obj_path: Path, dest: str | None = None, merge=True):
    dest = dest or name
    src_models = models_of(name)                          # structure d'origine (ROM originale)
    objs, pos, uvs = parse_obj(obj_path)
    Kd = mapmod.map_key(dest)
    base_d = (36 * Kd + 22) * 100
    total_polys = total_verts = changed = kept = missing = 0
    changed_before = 0
    used_objs = set()
    btx = btx0.Btx0(pk_lib.block(NSBTX, mapmod.map_key(name)))
    tex_by_name = {t.name: t for t in btx.textures}
    tex_dims = {t.name: (t.w, t.h) for t in btx.textures}
    repl, renames = import_textures(name, btx, src_models, Path(obj_path).parent / "tex", Kd, tex_dims)
    tex_changed = 0
    for key, d, m in src_models:
        n = key - (36 * mapmod.map_key(name) + 22) * 100
        for dr in bmd0scene.draw_list(m):
            pi = dr["piece"]
            piece, mat = m.pieces[pi], m.materials[dr["material"]]
            oname = f"{m.name}__{piece.name}"
            mesh0 = bmd0.decode_piece(piece.gpu)
            if oname not in objs:
                missing += 1
                total_polys += len(mesh0.polys)
                total_verts += _verts(piece)
                continue
            used_objs.add(oname)
            ob = objs[oname]
            if ob["material"] not in (None, mat.name):
                print(f"  ATTENTION {oname} : materiau {ob['material']} != {mat.name} (le materiau d'origine est conserve)")
            w, h = tex_dims.get(mat.texture, (max(1, mat.width), max(1, mat.height)))
            Minv = np.linalg.inv(dr["matrix"])
            orig_color = {}
            W0 = piece_world(mesh0, dr["matrix"])
            for i, (x, y, z) in enumerate(W0):
                orig_color[(round(x * 512), round(y * 512), round(z * 512), tuple(round(c * 16) for c in mesh0.uvs[i]))] = mesh0.colors[i]
            verts, uv_l, col_l, polys = build_mesh(ob, Minv, w, h, pos, uvs, orig_color)
            sig = lambda vs, us, ps: sorted(canonical([(tuple(int(round(c * 4096)) for c in vs[i]),
                                                         tuple(int(round(c * 16)) for c in us[i])) for i in p]) for p in ps)
            if sig(verts, uv_l, polys) == sig(mesh0.verts, mesh0.uvs, mesh0.polys):
                kept += 1                                   # piece inchangee : on garde le flux GX d'origine
                total_polys += len(mesh0.polys)
                total_verts += _verts(piece)
                continue
            if merge:
                polys = merge_triangles(polys, verts, uv_l)
            mesh_new = bmd0.Mesh(verts, uv_l, col_l, [(0, 0, 1)] * len(verts), [], polys)
            for p in polys:
                mesh_new.tris += [tuple(p)] if len(p) == 3 else [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
            piece.gpu = gxenc.encode_mesh(mesh_new, with_color=True, with_normal=False)
            changed += 1
            total_polys += len(polys)
            total_verts += _verts(piece)
        touched = apply_texture_changes(m, repl, renames)
        created, cp, cv = add_pieces(m, objs, pos, uvs, used_objs, tex_dims, merge)
        total_polys += cp
        total_verts += cv
        changed += created
        if changed == changed_before and not touched:      # rien de modifie : le bloc du clone reste identique a l'original
            continue
        tex_changed += touched
        changed_before = changed
        m.header["counts"] = bmd0write.count_prims(m.pieces)
        ptsall = [pt for dr in bmd0scene.draw_list(m) for pt in bmd0.decode_piece(m.pieces[dr["piece"]].gpu).verts]
        if ptsall:
            lo = [min(v[i] for v in ptsall) for i in range(3)]
            hi = [max(v[i] for v in ptsall) for i in range(3)]
            m.header["bbox"] = tuple(max(-32768, min(32767, round(x * 4096))) for x in lo + [hi[i] - lo[i] for i in range(3)])
        out = bmd0write.write_bmd0(m, version=int.from_bytes(d[6:8], "little"))
        mapmod.replace_block(NSBMD, base_d + n, out)
    import_collisions(name, dest, objs, pos)
    used_objs |= {o for o in objs if o.startswith("collision__g")}
    extra = sorted(set(objs) - used_objs)
    print(f"import : {changed} piece(s) modifiee(s), {kept} inchangee(s), {missing} absente(s) de l'OBJ (conservees)")
    if extra:
        print(f"  objets de l'OBJ ignores (nom sans modele de la map au format <modele>__<piece>, ou materiau inconnu) : {extra[:6]}")
    flag = lambda v, lim: "  <-- DEPASSE la limite de la DS" if v > lim else ""
    print(f"  total : {total_polys} polygones (limite ~{LIMIT_POLYS}){flag(total_polys, LIMIT_POLYS)}, "
          f"{total_verts} sommets envoyes (limite ~{LIMIT_VERTS}){flag(total_verts, LIMIT_VERTS)}")


def import_collisions(name: str, dest: str, objs, pos):
    """Reconstruit mr_bcd de la map de destination a partir des objets collision__g<N> de l'OBJ."""
    import bcd
    from collections import defaultdict
    d = pk_lib.block(BCD, 36 * mapmod.map_key(name) + 10)
    head, groups, _ = bcd.read_bcd(d)
    changed = 0
    for gi, g in enumerate(groups):
        ob = objs.get(f"collision__g{gi}")
        if ob is None:
            continue
        vmap, verts, tris = {}, [], []
        for poly in ob["polys"]:
            ids = []
            for pi, _ in poly:
                x, y, z, _c = pos[pi]
                q = tuple(max(-32768, min(32767, int(round(c / COLLISION_SCALE * 4096)))) for c in (x, y, z))
                if q not in vmap:
                    vmap[q] = len(verts)
                    verts.append(q)
                ids.append(vmap[q])
            for k in range(1, len(ids) - 1):                         # eventail pour les polygones de plus de 3 sommets
                t = (ids[0], ids[k], ids[k + 1])
                if len(set(t)) == 3:
                    tris.append(t)
        sig = lambda vs, ts: sorted(tuple(sorted(vs[i] for i in t)) for t in ts)
        if sig(verts, tris) == sig(g.verts, [t[:3] for t in g.tris]):
            continue                                                  # groupe inchange : conserve
        weld = {}
        key = [weld.setdefault(v, len(weld)) for v in verts]
        edges = defaultdict(list)
        for ti, t in enumerate(tris):
            for e in range(3):
                edges[frozenset((key[t[e]], key[t[(e + 1) % 3]]))].append(ti)
        newtris = []
        for ti, t in enumerate(tris):
            nb = []
            for e in range(3):
                others = [o for o in edges[frozenset((key[t[e]], key[t[(e + 1) % 3]]))] if o != ti]
                nb.append(others[0] if others else -1)
            newtris.append((*t, struct.pack("<3h2h", *nb, 0, 0)))
        g.verts, g.tris = verts, newtris
        changed += 1
    if not changed:
        print("collisions : inchangees")
        return
    out = bcd.write_bcd(head, groups, recompute_bbox=True)
    mapmod.replace_block(BCD, 36 * mapmod.map_key(dest) + 10, out, compress=False)
    print(f"collisions : {changed} groupe(s) reconstruit(s) ({sum(len(g.tris) for g in groups)} triangles au total)")


def _verts(piece):
    return sum(1 for op, _ in bmd0.gx_commands(piece.gpu) if op in (0x23, 0x24, 0x25, 0x26, 0x27, 0x28))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    cmd, name = sys.argv[1], sys.argv[2]
    if cmd == "export":
        export_map(name, Path(sys.argv[3]))
    elif cmd == "import":
        dest = sys.argv[sys.argv.index("--dest") + 1] if "--dest" in sys.argv else None
        import_map(name, Path(sys.argv[3]), dest, merge="--no-merge" not in sys.argv)
    else:
        sys.exit(__doc__)

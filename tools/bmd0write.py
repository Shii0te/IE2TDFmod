"""
Ecrit un fichier BMD0 (NSBMD) a partir d'un Model de bmd0.py. Un modele par fichier (cas des maps).

Disposition (verifiee par aller-retour sur les modeles de la ROM, voir tools/test_bmd0_roundtrip.py) :
  BMD0 : 'BMD0' FEFF version u32 taille u16 0x10 u16 1 u32 0x14
  MDL0 : 'MDL0' u32 taille, dictionnaire des modeles (1 modele), puis le modele
  modele : en-tete de 64 octets, dictionnaire des objets (+ donnees), commandes de rendu, materiaux, pieces, inv. binds
"""
import struct

import nitrodict


def pack_dict(names, items, dsz):
    """Dictionnaire Nitro : en-tete, arbre Patricia de n+1 noeuds, elements de dsz octets, noms de 16 octets."""
    n = len(names)
    assert all(len(it) == dsz for it in items) and len(items) == n
    tree = 8 + 4 * (n + 1)
    total = tree + 4 + n * dsz + 16 * n
    out = struct.pack("<BBHHH", 0, n, total, 8, tree)
    out += b"".join(struct.pack("<BBBB", *nd) for nd in nitrodict.build(names))
    out += struct.pack("<HH", dsz, 4 + n * dsz)
    out += b"".join(items)
    out += b"".join(nitrodict.pad(nm) for nm in names)
    return out


def dict_len(n, dsz):
    return 8 + 4 * (n + 1) + 4 + n * dsz + 16 * n


def pad4(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


def write_model(m, keep_order=True):
    h = m.header
    # --- objets ---
    odl = dict_len(len(m.objects), 4)
    offs, cur = [], odl
    for o in m.objects:
        offs.append(cur)
        cur += len(o.raw)
    objs = pack_dict([o.name for o in m.objects], [struct.pack("<I", x) for x in offs], 4) + b"".join(o.raw for o in m.objects)
    # --- commandes de rendu ---
    render = pad4(m.render_cmds)
    # --- materiaux ---
    nm = len(m.materials)
    tex_pairs = h["tex_pairs"] if keep_order else None
    pal_pairs = h["pal_pairs"] if keep_order else None
    tex_len = dict_len(len(tex_pairs), 4)
    pal_len = dict_len(len(pal_pairs), 4)
    tex_off = 4 + dict_len(nm, 4)
    pal_off = tex_off + tex_len
    lists_start = pal_off + pal_len
    lists, tex_items, pal_items = b"", [], []
    for _, ids in tex_pairs:
        tex_items.append(struct.pack("<HBB", lists_start + len(lists), len(ids), 0))
        lists += bytes(ids)
    for _, ids in pal_pairs:
        pal_items.append(struct.pack("<HBB", lists_start + len(lists), len(ids), 0))
        lists += bytes(ids)
    lists = pad4(lists)
    rec_start = lists_start + len(lists)
    rec_offs, cur = [], rec_start
    for mat in m.materials:
        rec_offs.append(cur)
        cur += len(mat.raw)
    mats = (struct.pack("<HH", tex_off, pal_off)
            + pack_dict([x.name for x in m.materials], [struct.pack("<I", x) for x in rec_offs], 4)
            + pack_dict([n for n, _ in tex_pairs], tex_items, 4)
            + pack_dict([n for n, _ in pal_pairs], pal_items, 4)
            + lists + b"".join(x.raw for x in m.materials))
    # --- pieces ---
    npc = len(m.pieces)
    pdl = dict_len(npc, 4)
    hdr_start = [pdl + 16 * i for i in range(npc)]
    gpu_start, cur = [], pdl + 16 * npc
    for p in m.pieces:
        gpu_start.append(cur)
        cur += len(p.gpu)
    pieces = pack_dict([p.name for p in m.pieces], [struct.pack("<I", x) for x in hdr_start], 4)
    for i, p in enumerate(m.pieces):
        pieces += struct.pack("<HHIII", 0, 16, p.unknown, gpu_start[i] - hdr_start[i], len(p.gpu))
    pieces += b"".join(p.gpu for p in m.pieces)
    # --- en-tete du modele ---
    rc_off = 64 + len(objs)
    mat_off = rc_off + len(render)
    pc_off = mat_off + len(mats)
    inv_off = pc_off + len(pieces)
    size = inv_off + len(m.inv_binds)
    head = struct.pack("<5I", size, rc_off, mat_off, pc_off, inv_off)
    head += h["unknown1"] + bytes([len(m.objects), nm, npc]) + h["unknown2"]
    head += struct.pack("<II", h["up_raw"], h["down_raw"]) + struct.pack("<4H", *h["counts"])
    head += struct.pack("<6h", *h["bbox"]) + h["unknown3"]
    assert len(head) == 64, len(head)
    return head + objs + render + mats + pieces + m.inv_binds


def count_prims(pieces):
    """(sommets, surfaces, triangles, quadrilateres) d'apres les flux GX ; identique a l'en-tete des modeles du jeu."""
    import bmd0
    verts = surfs = tris = quads = 0
    for p in pieces:
        ptype, n = None, 0
        for op, a in bmd0.gx_commands(p.gpu):
            if op == 0x40:
                ptype, n = a[0] & 3, 0
            elif op in (0x23, 0x24, 0x25, 0x26, 0x27, 0x28):
                n += 1
                verts += 1
            elif op == 0x41:
                if ptype == 0:
                    surfs += n // 3
                    tris += n // 3
                elif ptype == 1:
                    surfs += n // 4
                    quads += n // 4
                elif ptype == 2:
                    t = max(0, n - 2)
                    surfs += t
                    tris += t
                elif ptype == 3:
                    q = max(0, (n - 2) // 2)
                    surfs += q
                    quads += q
    return verts, surfs, tris, quads


def replace_geometry(m, meshes, with_color=True):
    """Remplace le flux GX des pieces par l'encodage des meshes {indice_de_piece: Mesh}, puis met a jour l'en-tete
    (compteurs et boite englobante = minimum + dimensions, en 1.3.12 dans l'espace du modele)."""
    import bmd0
    import gxenc
    for i, mesh in meshes.items():
        m.pieces[i].gpu = gxenc.encode_mesh(mesh, with_color=with_color)
    m.header["counts"] = count_prims(m.pieces)
    pts = [v for p in m.pieces for v in bmd0.decode_piece(p.gpu).verts]
    if pts:
        lo = [min(v[i] for v in pts) for i in range(3)]
        hi = [max(v[i] for v in pts) for i in range(3)]
        bb = [round(x * 4096) for x in lo] + [round((hi[i] - lo[i]) * 4096) for i in range(3)]
        m.header["bbox"] = tuple(max(-32768, min(32767, x)) for x in bb)
    return m


def write_bmd0(m, keep_order=True, version=2):
    model = write_model(m, keep_order)
    mdict = pack_dict([m.name], [struct.pack("<I", 0)], 4)
    off = 8 + len(mdict)
    mdict = pack_dict([m.name], [struct.pack("<I", off)], 4)
    mdl0 = b"MDL0" + struct.pack("<I", 8 + len(mdict) + len(model)) + mdict + model
    total = 0x14 + len(mdl0)
    return b"BMD0" + struct.pack("<HHIHHI", 0xFEFF, version, total, 0x10, 1, 0x14) + mdl0

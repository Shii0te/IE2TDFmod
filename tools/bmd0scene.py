"""
Scene d'un modele BMD0 : matrices des objets et matrice de chaque piece dessinee (machine a pile des commandes de rendu).

monde = M_piece @ sommet_stocke, ou M_piece = (chaine des matrices d'objets) @ echelle haut (up_scale) ;
sommet_stocke = inverse(M_piece) @ monde. Les sommets stockes sont en 1.3.12 (|x| < 8).
Skinning (commande 0x09) non gere (inutilise par les maps).
"""
import struct

import numpy as np

PARAM_LEN = {0x00: 0, 0x01: 0, 0x02: 2, 0x03: 1, 0x04: 1, 0x05: 1, 0x06: 3, 0x07: 1, 0x08: 1, 0x0B: 0, 0x0C: 2,
             0x0D: 2, 0x24: 1, 0x26: 4, 0x2B: 0, 0x40: 0, 0x44: 1, 0x46: 4, 0x47: 2, 0x66: 5, 0x80: 0}


def f16(v): return v / 4096.0


def pivot_mat(select, neg, a, b):
    o = 1.0 if not (neg & 1) else -1.0
    c = b if not (neg & 2) else -b
    d = a if not (neg & 4) else -a
    z = 0.0
    tbl = {
        0: [o, z, z, z, a, b, z, c, d], 1: [z, o, z, a, z, b, c, z, d], 2: [z, z, o, a, b, z, c, d, z],
        3: [z, a, b, o, z, z, z, c, d], 4: [a, z, b, z, o, z, c, z, d], 5: [a, b, z, z, z, o, c, d, z],
        6: [z, a, b, z, c, d, o, z, z], 7: [a, z, b, c, z, d, z, o, z], 8: [a, b, z, c, d, z, z, z, o],
    }
    vals = tbl.get(select, [-a, 0, 0, 0, 0, 0, 0, 0, 0])
    return np.array(vals).reshape(3, 3).T               # les 9 valeurs sont donnees colonne par colonne


def object_matrix(raw: bytes) -> np.ndarray:
    """Matrice 4x4 (vecteurs colonnes) d'un objet : T @ R @ S."""
    flags, m0 = struct.unpack_from("<HH", raw, 0)
    t, r, s, p = flags & 1, (flags >> 1) & 1, (flags >> 2) & 1, (flags >> 3) & 1
    pos = 4
    T = np.eye(4)
    R = np.eye(4)
    S = np.eye(4)
    if t == 0:
        T[:3, 3] = [x / 4096.0 for x in struct.unpack_from("<3i", raw, pos)]
        pos += 12
    if p == 1:
        a, b = struct.unpack_from("<2h", raw, pos)
        pos += 4
        R[:3, :3] = pivot_mat((flags >> 4) & 15, (flags >> 8) & 15, f16(a), f16(b))
    elif r == 0:
        vals = [struct.unpack_from("<h", raw, 2)[0]] + list(struct.unpack_from("<8h", raw, pos))
        pos += 16
        R[:3, :3] = (np.array([f16(v) for v in vals]).reshape(3, 3)).T
    if s == 0:
        S[0, 0], S[1, 1], S[2, 2] = [x / 4096.0 for x in struct.unpack_from("<3i", raw, pos)]
    return T @ R @ S


def render_ops(rc: bytes):
    """Decoupe les commandes de rendu en (opcode, [parametres])."""
    p = 0
    while p < len(rc):
        op = rc[p]
        p += 1
        if op == 0x09:
            n = rc[p + 1]
            params = list(rc[p:p + 2 + 3 * n])
            p += 2 + 3 * n
        else:
            params = list(rc[p:p + PARAM_LEN[op]])
            p += PARAM_LEN[op]
        yield op, params
        if op == 0x01:
            return


def draw_list(model):
    """Liste de dict(piece, material, matrix) dans l'ordre de dessin ; matrix = matrice 4x4 piece -> monde."""
    objs = [object_matrix(o.raw) for o in model.objects]
    up = model.header["up_raw"] / 4096.0
    down = model.header["down_raw"] / 4096.0
    stack = {}
    cur = np.eye(4)
    material = 0
    out = []
    for op, a in render_ops(model.render_cmds):
        if op == 0x03:
            cur = stack.get(a[0], np.eye(4)).copy()
        elif op in (0x04, 0x24, 0x44):
            material = a[0]
        elif op == 0x05:
            out.append({"piece": a[0], "material": material, "matrix": cur.copy()})
        elif op in (0x06, 0x26, 0x46, 0x66):
            if op in (0x46, 0x66):
                cur = stack.get(a[4] if op == 0x66 else a[3], np.eye(4)).copy()
            cur = cur @ objs[a[0]]
            if op in (0x26, 0x66):
                stack[a[3]] = cur.copy()
        elif op == 0x0B:
            cur = cur @ np.diag([up, up, up, 1.0])
        elif op == 0x2B:
            cur = cur @ np.diag([down, down, down, 1.0])
    return out

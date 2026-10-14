"""
Lecteur de modeles BMD0 (NSBMD) de la DS, d'apres le format documente par apicula (0BSD).

Structure : conteneur 'BMD0' -> section 'MDL0' -> dictionnaire de modeles ; un modele contient des materiaux,
des pieces (listes de commandes GPU), des objets (matrices) et des commandes de rendu.

Usage:
  python tools/bmd0.py info <fichier.nsbmd | K:n>      resume (materiaux, pieces, nombre de triangles)
  python tools/bmd0.py obj  <fichier.nsbmd | K:n> <sortie.obj>
  python tools/bmd0.py render <fichier.nsbmd | K:n> <sortie.png> [vue: xy|xz|yz]
  (K:n = modele n de la map K dans la ROM originale, ex. 8302:1)
"""
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path


def u8(d, o): return d[o]
def u16(d, o): return struct.unpack_from("<H", d, o)[0]
def s16(d, o): return struct.unpack_from("<h", d, o)[0]
def u32(d, o): return struct.unpack_from("<I", d, o)[0]
def s32(d, o): return struct.unpack_from("<i", d, o)[0]


SEEN_DICTS = []          # offsets des dictionnaires lus (pour les tests de nitrodict)


def read_info_block(d, off, datum_fmt):
    """Dictionnaire Nitro -> liste de (donnees, nom)."""
    SEEN_DICTS.append(off)
    n = d[off + 1]
    p = off + 12 + 4 * n                       # en-tete (4) + sous-en-tete (8) + n entrees de 4 octets
    size_of_datum = u16(d, p)
    p += 4
    data = [struct.unpack_from(datum_fmt, d, p + i * size_of_datum) for i in range(n)]
    names = [d[p + n * size_of_datum + 16 * i:p + n * size_of_datum + 16 * i + 16].split(b"\0")[0].decode("latin1")
             for i in range(n)]
    return list(zip(data, names))


@dataclass
class Material:
    name: str
    dif_amb: int
    spe_emi: int
    polygon_attr: int
    polygon_attr_mask: int
    teximage_param: int
    unknown3: int
    pltt_base: int
    misc: int
    width: int
    height: int
    unknown5: int
    unknown6: int
    texture: str | None = None
    palette: str | None = None
    raw: bytes = b""


@dataclass
class Piece:
    name: str
    gpu: bytes
    unknown: int = 0


@dataclass
class Obj:
    name: str
    raw: bytes


@dataclass
class Model:
    name: str
    header: dict
    materials: list
    pieces: list
    objects: list
    render_cmds: bytes
    inv_binds: bytes
    up_scale: float = 1.0
    down_scale: float = 1.0


def fix32(v): return v / 4096.0


def read_model(d, base, name):
    h = {}
    (h["section_size"], rc_off, mat_off, piece_off, inv_off) = struct.unpack_from("<5I", d, base)
    h["unknown1"] = d[base + 20:base + 23]
    num_objects, num_mats, num_pieces = d[base + 23], d[base + 24], d[base + 25]
    h["unknown2"] = d[base + 26:base + 28]
    up, down = u32(d, base + 28), u32(d, base + 32)
    h["counts"] = struct.unpack_from("<4H", d, base + 36)       # verts, surfs, tris, quads
    h["bbox"] = struct.unpack_from("<6h", d, base + 44)
    h["unknown3"] = bytes(d[base + 56:base + 64])
    h["unknown1"] = bytes(h["unknown1"])
    h["unknown2"] = bytes(h["unknown2"])
    h["up_raw"], h["down_raw"] = u32(d, base + 28), u32(d, base + 32)
    h["num_objects"], h["num_mats"], h["num_pieces"] = num_objects, num_mats, num_pieces
    objs_cur = base + 64
    # commandes de rendu : jusqu'a l'opcode 0x01
    param_len = {0x00: 0, 0x01: 0, 0x02: 2, 0x03: 1, 0x04: 1, 0x05: 1, 0x06: 3, 0x07: 1, 0x08: 1, 0x0B: 0, 0x0C: 2,
                 0x0D: 2, 0x24: 1, 0x26: 4, 0x2B: 0, 0x40: 0, 0x44: 1, 0x46: 4, 0x47: 2, 0x66: 5, 0x80: 0}
    p = base + rc_off
    while True:
        op = d[p]
        p += 1
        if op == 0x09:
            p += 2 + 3 * d[p + 1]
        else:
            p += param_len[op]
        if op == 0x01:
            break
    render = d[base + rc_off:p]
    # pieces
    pieces = []
    for off, nm in read_info_block(d, base + piece_off, "<I"):
        off = off[0]
        pc = base + piece_off + off
        cmds_off, cmds_len = u32(d, pc + 8), u32(d, pc + 12)
        pieces.append(Piece(nm, d[pc + cmds_off:pc + cmds_off + cmds_len], u32(d, pc + 4)))
    # materiaux
    mc = base + mat_off
    tex_pair_off, pal_pair_off = u16(d, mc), u16(d, mc + 2)
    mats = []
    for (off,), nm in read_info_block(d, mc + 4, "<I"):
        o = mc + off
        f = struct.unpack_from("<HHIIIIIIHHHHII", d, o)
        mats.append(Material(nm, *f[2:], raw=bytes(d[o:o + f[1]])))
    # (champs : dummy, sizeof, dif_amb, spe_emi, polygon_attr, polygon_attr_mask, teximage_param, unknown3,
    #  pltt_base, misc, width, height, unknown5, unknown6)
    h["tex_pairs"], h["pal_pairs"] = [], []
    for (off, num, _), nm in read_info_block(d, mc + tex_pair_off, "<HBB"):
        ids = list(d[mc + off:mc + off + num])
        h["tex_pairs"].append((nm, ids))
        for mid in ids:
            mats[mid].texture = nm
    for (off, num, _), nm in read_info_block(d, mc + pal_pair_off, "<HBB"):
        ids = list(d[mc + off:mc + off + num])
        h["pal_pairs"].append((nm, ids))
        for mid in ids:
            mats[mid].palette = nm
    # objets : chaque objet occupe de son decalage au decalage suivant (le dernier va jusqu'aux commandes de rendu)
    odict = read_info_block(d, objs_cur, "<I")
    offs = [objs_cur + o[0] for o, _ in odict] + [base + rc_off]
    objects = [Obj(nm, bytes(d[offs[i]:offs[i + 1]])) for i, (_, nm) in enumerate(odict)]
    inv = bytes(d[base + inv_off:base + h["section_size"]])
    h["gx_unknown"] = [p.unknown for p in pieces]
    return Model(name, h, mats, pieces, objects, render, inv, fix32(up), fix32(down))


def read_bmd0(d: bytes):
    assert d[:4] == b"BMD0"
    nsec = u16(d, 14)
    models = []
    for s in range(nsec):
        so = u32(d, 16 + 4 * s)
        if d[so:so + 4] != b"MDL0":
            continue
        for (off,), nm in read_info_block(d, so + 8, "<I"):
            models.append(read_model(d, so + off, nm))
    return models


# --- decodage des commandes GPU -------------------------------------------------------------------------------

GX_PARAMS = {0x00: 0, 0x10: 1, 0x11: 0, 0x12: 1, 0x13: 1, 0x14: 1, 0x15: 0, 0x16: 16, 0x17: 12, 0x18: 16, 0x19: 12,
             0x1A: 9, 0x1B: 3, 0x1C: 3, 0x20: 1, 0x21: 1, 0x22: 1, 0x23: 2, 0x24: 1, 0x25: 1, 0x26: 1, 0x27: 1,
             0x28: 1, 0x29: 1, 0x2A: 1, 0x2B: 1, 0x30: 1, 0x31: 1, 0x32: 1, 0x33: 1, 0x34: 32, 0x40: 1, 0x41: 0,
             0x50: 1, 0x60: 1, 0x70: 3, 0x71: 2, 0x72: 1}


def gx_commands(blob: bytes):
    """Genere (opcode, [parametres u32]) a partir d'un flux de commandes GX empaquetees."""
    p = 0
    while p + 4 <= len(blob):
        ops = blob[p:p + 4]
        p += 4
        for op in ops:
            if op == 0:
                continue
            n = GX_PARAMS[op]
            params = list(struct.unpack_from(f"<{n}I", blob, p)) if n else []
            p += 4 * n
            yield op, params


def s10(v): return ((v & 0x3FF) ^ 0x200) - 0x200


@dataclass
class Mesh:
    verts: list = field(default_factory=list)     # (x, y, z)
    uvs: list = field(default_factory=list)       # (s, t) en texels
    colors: list = field(default_factory=list)    # (r, g, b) 0..31
    normals: list = field(default_factory=list)
    tris: list = field(default_factory=list)      # (i, j, k) : tous les polygones decoupes en triangles
    polys: list = field(default_factory=list)     # polygones d'origine : (i, j, k) ou (i, j, k, l) dans l'ordre du polygone


def decode_piece(blob: bytes) -> Mesh:
    m = Mesh()
    x = y = z = 0.0
    uv = (0.0, 0.0)
    col = (31, 31, 31)
    nor = (0.0, 0.0, 1.0)
    ptype = None
    pending = []

    def emit():
        m.verts.append((x, y, z))
        m.uvs.append(uv)
        m.colors.append(col)
        m.normals.append(nor)
        pending.append(len(m.verts) - 1)
        n = len(pending)
        if ptype == 0 and n % 3 == 0:
            m.tris.append(tuple(pending[-3:]))
            m.polys.append(tuple(pending[-3:]))
        elif ptype == 1 and n % 4 == 0:
            a, b, c, d = pending[-4:]
            m.tris += [(a, b, c), (a, c, d)]
            m.polys.append((a, b, c, d))
        elif ptype == 2 and n >= 3:
            a, b, c = pending[-3:]
            t = (a, b, c) if n % 2 == 1 else (b, a, c)
            m.tris.append(t)
            m.polys.append(t)
        elif ptype == 3 and n >= 4 and n % 2 == 0:
            a, b, c, d = pending[-4:]
            m.tris += [(a, b, d), (a, d, c)]
            m.polys.append((a, b, d, c))

    for op, a in gx_commands(blob):
        if op == 0x40:
            ptype = a[0] & 3
            pending.clear()
        elif op == 0x41:
            pending.clear()
        elif op == 0x20:
            c = a[0]
            col = (c & 31, (c >> 5) & 31, (c >> 10) & 31)
        elif op == 0x21:
            v = a[0]
            nor = (s10(v) / 512, s10(v >> 10) / 512, s10(v >> 20) / 512)
        elif op == 0x22:
            v = a[0]
            uv = (struct.unpack("<h", struct.pack("<H", v & 0xFFFF))[0] / 16, struct.unpack("<h", struct.pack("<H", v >> 16))[0] / 16)
        elif op == 0x23:
            x = struct.unpack("<h", struct.pack("<H", a[0] & 0xFFFF))[0] / 4096
            y = struct.unpack("<h", struct.pack("<H", a[0] >> 16))[0] / 4096
            z = struct.unpack("<h", struct.pack("<H", a[1] & 0xFFFF))[0] / 4096
            emit()
        elif op == 0x24:
            v = a[0]
            x, y, z = s10(v) / 64, s10(v >> 10) / 64, s10(v >> 20) / 64
            emit()
        elif op == 0x25:
            x = struct.unpack("<h", struct.pack("<H", a[0] & 0xFFFF))[0] / 4096
            y = struct.unpack("<h", struct.pack("<H", a[0] >> 16))[0] / 4096
            emit()
        elif op == 0x26:
            x = struct.unpack("<h", struct.pack("<H", a[0] & 0xFFFF))[0] / 4096
            z = struct.unpack("<h", struct.pack("<H", a[0] >> 16))[0] / 4096
            emit()
        elif op == 0x27:
            y = struct.unpack("<h", struct.pack("<H", a[0] & 0xFFFF))[0] / 4096
            z = struct.unpack("<h", struct.pack("<H", a[0] >> 16))[0] / 4096
            emit()
        elif op == 0x28:
            v = a[0]
            x += s10(v) / 4096
            y += s10(v >> 10) / 4096
            z += s10(v >> 20) / 4096
            emit()
    return m


def load(arg: str):
    if ":" in arg and not Path(arg).exists():
        sys.path.insert(0, str(Path(__file__).parent))
        import pk_lib
        K, n = arg.split(":")
        return pk_lib.block("data_iz/model/obj/fr/mr_nsbmd", (36 * int(K) + 22) * 100 + int(n))
    return Path(arg).read_bytes()


if __name__ == "__main__":
    cmd, src = sys.argv[1], sys.argv[2]
    d = load(src)
    models = read_bmd0(d)
    for mdl in models:
        tri_total = 0
        meshes = [decode_piece(p.gpu) for p in mdl.pieces]
        if cmd == "info":
            print(f"modele {mdl.name}: {len(mdl.materials)} materiaux, {len(mdl.pieces)} pieces, {len(mdl.objects)} objets, "
                  f"echelle haut/bas {mdl.up_scale}/{mdl.down_scale}, compteurs {mdl.header['counts']}, render {mdl.render_cmds.hex(' ')}")
            for m in mdl.materials:
                print(f"   materiau {m.name}: texture={m.texture} palette={m.palette} {m.width}x{m.height} param=0x{m.teximage_param:08X}")
            for p, mesh in zip(mdl.pieces, meshes):
                print(f"   piece {p.name}: {len(p.gpu)} octets GX, {len(mesh.verts)} sommets, {len(mesh.tris)} triangles")
        elif cmd == "obj":
            lines = []
            off = 1
            for p, mesh in zip(mdl.pieces, meshes):
                lines.append(f"o {p.name}")
                s = mdl.up_scale
                for v, uv in zip(mesh.verts, mesh.uvs):
                    lines.append(f"v {v[0] * s:.5f} {v[1] * s:.5f} {v[2] * s:.5f}")
                for uv in mesh.uvs:
                    lines.append(f"vt {uv[0] / max(1, mdl.materials[0].width):.5f} {1 - uv[1] / max(1, mdl.materials[0].height):.5f}")
                for t in mesh.tris:
                    lines.append("f " + " ".join(f"{i + off}/{i + off}" for i in t))
                off += len(mesh.verts)
            Path(sys.argv[3]).write_text("\n".join(lines))
            print("ecrit", sys.argv[3])
        elif cmd == "render":
            from PIL import Image, ImageDraw
            view = sys.argv[4] if len(sys.argv) > 4 else "xz"
            ax = {"xy": (0, 1), "xz": (0, 2), "yz": (1, 2)}[view]
            pts = [v for mesh in meshes for v in mesh.verts]
            if not pts:
                continue
            lo = [min(p[i] for p in pts) for i in range(3)]
            hi = [max(p[i] for p in pts) for i in range(3)]
            W = 800
            span = max(hi[ax[0]] - lo[ax[0]], hi[ax[1]] - lo[ax[1]], 1e-6)
            sc = (W - 20) / span
            img = Image.new("RGB", (W, W), (30, 30, 30))
            dr = ImageDraw.Draw(img)
            for mesh in meshes:
                for t in mesh.tris:
                    q = [((mesh.verts[i][ax[0]] - lo[ax[0]]) * sc + 10, W - ((mesh.verts[i][ax[1]] - lo[ax[1]]) * sc + 10)) for i in t]
                    dr.polygon(q, outline=(200, 200, 90))
            img.save(sys.argv[3])
            print("ecrit", sys.argv[3], f"(boite {[round(x, 2) for x in lo]} -> {[round(x, 2) for x in hi]})")

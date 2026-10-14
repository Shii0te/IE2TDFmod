"""
Encodeur de commandes GPU (geometry engine) de la DS pour les pieces des modeles BMD0.

Une piece = flux de mots de 32 bits : chaque mot contient 4 codes de commande (octets), suivis des parametres de
ces commandes. On n'emet que ce que les modeles du jeu utilisent : BEGIN_VTXS (0x40, triangles), COLOR (0x20),
TEXCOORD (0x22), NORMAL (0x21, optionnel), VTX_16 (0x23), END_VTXS (0x41).
Positions : s16 en virgule fixe 1.3.12 (|x| < 8 dans l'espace du modele, avant l'echelle 'up_scale').
Texcoord : s16 en 1.11.4 (texels * 16).
"""
import struct

MAX_TRIS_PER_BEGIN = 200


def s16(v: int) -> int:
    return v & 0xFFFF


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def pack_commands(cmds) -> bytes:
    """cmds : liste de (opcode, [parametres u32]) -> flux binaire (mots de 4 opcodes + parametres)."""
    out = bytearray()
    for i in range(0, len(cmds), 4):
        chunk = cmds[i:i + 4]
        out += bytes([op for op, _ in chunk]) + b"\0" * (4 - len(chunk))
        for _, params in chunk:
            for p in params:
                out += struct.pack("<I", p & 0xFFFFFFFF)
    return bytes(out)


def encode_mesh(mesh, with_color=True, with_normal=False) -> bytes:
    """mesh : bmd0.Mesh. Renvoie le flux GX d'une piece : les quadrilateres (mesh.polys de 4 sommets) restent des
    quadrilateres (un polygone de la DS, pas deux), les triangles sont groupes en listes."""
    cmds = []
    last = {"color": None, "uv": None, "normal": None}
    polys = mesh.polys if mesh.polys else mesh.tris
    groups = [(1, [p for p in polys if len(p) == 4]), (0, [p for p in polys if len(p) == 3])]
    batches = []
    for ptype, plist in groups:
        for start in range(0, len(plist), MAX_TRIS_PER_BEGIN):
            batches.append((ptype, plist[start:start + MAX_TRIS_PER_BEGIN]))
    for ptype, batch in batches:
        cmds.append((0x40, [ptype]))                                # BEGIN_VTXS : 0 = triangles, 1 = quadrilateres
        for tri in batch:
            for i in tri:
                if with_color:
                    r, g, b = mesh.colors[i]
                    c = (clamp(int(r), 0, 31)) | (clamp(int(g), 0, 31) << 5) | (clamp(int(b), 0, 31) << 10)
                    if c != last["color"]:
                        cmds.append((0x20, [c]))
                        last["color"] = c
                if with_normal:
                    nx, ny, nz = mesh.normals[i]
                    n = ((clamp(round(nx * 512), -512, 511) & 0x3FF) | ((clamp(round(ny * 512), -512, 511) & 0x3FF) << 10)
                         | ((clamp(round(nz * 512), -512, 511) & 0x3FF) << 20))
                    if n != last["normal"]:
                        cmds.append((0x21, [n]))
                        last["normal"] = n
                u, v = mesh.uvs[i]
                tc = s16(round(u * 16)) | (s16(round(v * 16)) << 16)
                if tc != last["uv"]:
                    cmds.append((0x22, [tc]))
                    last["uv"] = tc
                x, y, z = mesh.verts[i]
                cmds.append((0x23, [s16(round(x * 4096)) | (s16(round(y * 4096)) << 16), s16(round(z * 4096))]))
        cmds.append((0x41, []))                                      # END_VTXS
    return pack_commands(cmds)

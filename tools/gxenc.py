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


def quad_strips(quads):
    """Regroupe des quadrilateres (anneaux de 4 sommets) en bandes. Renvoie des suites de sommets v0, v1, v2, ... :
    le quadrilatere k de la bande est (v[2k], v[2k+1], v[2k+3], v[2k+2]). Deux quadrilateres voisins partagent une arete
    parcourue en sens inverse ; le suivant doit contenir l'arete (v[2k] -> v[2k+1]) de la paire de sommets de queue."""
    edge = {}
    for qi, q in enumerate(quads):
        for k in range(4):
            edge[(q[k], q[(k + 1) % 4])] = (qi, k)
    used = set()
    strips = []

    def grow(qi, rot, commit):
        r = [quads[qi][(rot + j) % 4] for j in range(4)]
        seq = [r[0], r[1], r[3], r[2]]
        chain = [qi]
        taken = {qi}
        while True:
            hit = edge.get((seq[-2], seq[-1]))
            if hit is None or hit[0] in used or hit[0] in taken:
                break
            nq, k = hit
            q = quads[nq]
            s, t = q[(k + 2) % 4], q[(k + 3) % 4]
            seq += [t, s]
            chain.append(nq)
            taken.add(nq)
        if commit:
            used.update(chain)
        return seq, chain
    for qi in range(len(quads)):
        if qi in used:
            continue
        best = max((grow(qi, rot, False) for rot in range(4)), key=lambda x: len(x[1]))
        # relance avec la meilleure rotation pour valider
        rot = [r for r in range(4) if len(grow(qi, r, False)[1]) == len(best[1])][0]
        seq, chain = grow(qi, rot, True)
        strips.append(seq)
    return strips


def encode_mesh(mesh, with_color=True, with_normal=False) -> bytes:
    """mesh : bmd0.Mesh. Renvoie le flux GX d'une piece : les quadrilateres (mesh.polys de 4 sommets) restent des
    quadrilateres (un polygone de la DS, pas deux) et sont rassembles en bandes (moins de sommets a envoyer) ;
    les triangles sont groupes en listes."""
    cmds = []
    last = {"color": None, "uv": None, "normal": None}
    polys = mesh.polys if mesh.polys else mesh.tris
    batches = []
    quads = [tuple(p) for p in polys if len(p) == 4]
    if quads:
        # une bande par commande BEGIN ; on limite la longueur pour rester raisonnable
        for seq in quad_strips(quads):
            for i in range(0, len(seq), 2 * MAX_TRIS_PER_BEGIN):
                part = seq[i:i + 2 * MAX_TRIS_PER_BEGIN + (2 if i + 2 * MAX_TRIS_PER_BEGIN < len(seq) else 0)]
                batches.append((3, [tuple(part)]))
    tris = [p for p in polys if len(p) == 3]
    for start in range(0, len(tris), MAX_TRIS_PER_BEGIN):
        batches.append((0, tris[start:start + MAX_TRIS_PER_BEGIN]))
    for ptype, batch in batches:
        cmds.append((0x40, [ptype]))                                # BEGIN_VTXS : 0 triangles, 3 bande de quadrilateres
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

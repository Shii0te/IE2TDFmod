"""
Encodeur d'images (formats de texture DS) et ecriture de BTX0 (NSBTX).

Formats : 1 A3I5, 2 palette 4, 3 palette 16, 4 palette 256, 6 A5I3, 7 couleur directe (le format 4x4 compresse n'est
pas encode : les textures 4x4 existantes sont conservees telles quelles).
Entrees du dictionnaire de textures : (u16 offset/8, u16 parametres, u32 = 0x80000000 | hauteur << 11 | largeur).
On ne modifie jamais un bloc de palette existant (il peut etre partage entre plusieurs textures) : une texture
re-encodee recoit un NOUVEAU bloc de palette ajoute a la fin et son entree de palette est repointee.
"""
import struct

import numpy as np
from PIL import Image

import nitrodict
from bmd0write import dict_len, pack_dict

BPP = {1: 8, 2: 2, 3: 4, 4: 8, 6: 8, 7: 16}
NCOL = {2: 4, 3: 16, 4: 256, 1: 32, 6: 8}


def to555(r, g, b):
    return (round(r * 31 / 255)) | (round(g * 31 / 255) << 5) | (round(b * 31 / 255) << 10)


def encode_image(img: Image.Image, fmt: int, transp0: bool):
    """Image RGBA -> (octets de texture, octets de palette). Dimensions : puissances de 2 entre 8 et 1024."""
    img = img.convert("RGBA")
    w, h = img.size
    assert w in (8, 16, 32, 64, 128, 256, 512, 1024) and h in (8, 16, 32, 64, 128, 256, 512, 1024), f"taille {w}x{h} invalide"
    arr = np.array(img)
    alpha = arr[:, :, 3]
    if fmt == 7:
        out = bytearray()
        for y in range(h):
            for x in range(w):
                r, g, b, a = arr[y, x]
                out += struct.pack("<H", to555(r, g, b) | (0x8000 if a >= 128 else 0))
        return bytes(out), b""
    n = NCOL[fmt]
    reserve = 1 if (transp0 and fmt in (2, 3, 4)) else 0
    rgbarr = arr[:, :, :3].copy()
    clear = alpha < 128
    if reserve and clear.any() and (~clear).any():
        rgbarr[clear] = rgbarr[~clear][0]                  # les pixels transparents (couleur 0) ne doivent pas fausser la palette
    rgb = Image.fromarray(rgbarr)
    q = rgb.quantize(colors=n - reserve, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    idx = np.array(q).astype(np.int32)
    pal = q.getpalette()[:3 * (n - reserve)]
    pal += [0] * (3 * (n - reserve) - len(pal))
    colors = [(0, 0, 0)] * reserve + [tuple(pal[3 * i:3 * i + 3]) for i in range(n - reserve)]
    idx = idx + reserve
    if reserve:
        idx[alpha < 128] = 0
        colors[0] = (255, 0, 255)
    palette = b"".join(struct.pack("<H", to555(*c)) for c in colors) + b"\0\0" * (n - len(colors))
    out = bytearray()
    if fmt in (2, 3, 4):
        bits = BPP[fmt]
        total = w * h * bits // 8
        buf = bytearray(total)
        flat = idx.reshape(-1)
        for i, v in enumerate(flat):
            pos = i * bits
            buf[pos // 8] |= (int(v) & ((1 << bits) - 1)) << (pos % 8)
        out = buf
    elif fmt == 1:                                         # A3I5
        for y in range(h):
            for x in range(w):
                out.append(int(idx[y, x]) | (round(int(alpha[y, x]) * 7 / 255) << 5))
    elif fmt == 6:                                         # A5I3
        for y in range(h):
            for x in range(w):
                out.append(int(idx[y, x]) | (round(int(alpha[y, x]) * 31 / 255) << 3))
    return bytes(out), palette


def write_btx0(b, replacements=None, return_renames=False, additions=None):
    """Reecrit un Btx0 (btx0.Btx0) en remplacant le contenu de textures existantes.
    replacements : {nom_texture: (fmt, w, h, transp0, data, palette_bytes)}.
    additions : meme format, textures NOUVELLES ajoutees a la fin (chacune recoit une palette `<nom>_pl`, renvoyee dans
    `renames` sous la forme {nom: (None, nom_de_palette)}).
    Les textures non remplacees (y compris 4x4) et les palettes existantes sont recopiees telles quelles."""
    replacements = replacements or {}
    additions = additions or {}
    for nm in additions:
        assert nm not in {t.name for t in b.textures}, f"texture deja presente : {nm}"
    d = b.d
    t0 = b.tex0
    td = t0 + struct.unpack_from("<H", d, t0 + 0x0E)[0]
    n = d[td + 1]
    p = td + struct.unpack_from("<H", d, td + 6)[0] + 4
    ent = [list(struct.unpack_from("<HHI", d, p + 8 * i)) for i in range(n)]
    names = [t.name for t in b.textures]
    pdict = t0 + struct.unpack_from("<I", d, t0 + 0x34)[0]
    npal = d[pdict + 1]
    pp = pdict + struct.unpack_from("<H", d, pdict + 6)[0] + 4
    pent = [list(struct.unpack_from("<HH", d, pp + 4 * i)) for i in range(npal)]
    pnames = [pl.name for pl in b.palettes]

    # donnees de textures (non compressees) : recopie ou remplacement ; les textures 4x4 gardent leur zone
    texdata = bytearray()
    for i, t in enumerate(b.textures):
        if t.fmt == 5 and t.name not in replacements:
            continue                                       # texture 4x4 conservee : ses donnees restent dans leur zone
        if t.name in replacements:
            fmt, w, h, tr, data, _pal = replacements[t.name]
        else:
            fmt, w, h = t.fmt, t.w, t.h
            data = d[b.tex_data + t.offset:b.tex_data + t.offset + b.tex_bytes(t)]
        ent[i][0] = len(texdata) // 8
        if t.name in replacements:
            ent[i][1] = (ent[i][1] & ~0x3FF0 & 0xFFFF) | ((w.bit_length() - 4) << 4) | ((h.bit_length() - 4) << 7) | (fmt << 10) \
                        | (0x2000 if tr else 0)
            ent[i][2] = 0x80000000 | (h << 11) | w
        texdata += data
        texdata += b"\0" * (-len(texdata) % 8)
    for nm, (fmt, w, h, tr, data, _pal) in additions.items():
        names.append(nm)
        ent.append([len(texdata) // 8, ((w.bit_length() - 4) << 4) | ((h.bit_length() - 4) << 7) | (fmt << 10)
                    | (0x2000 if tr else 0), 0x80000000 | (h << 11) | w])
        texdata += data
        texdata += b"\0" * (-len(texdata) % 8)
    comp_size = struct.unpack_from("<H", d, t0 + 0x1C)[0] * 8
    comp = bytes(d[b.comp_data:b.comp_data + comp_size])
    comp_info = bytes(d[b.comp_info:b.comp_info + comp_size // 2])
    paldata = bytearray(d[b.pal_data:b.pal_data + b.pal_size * 8])
    from collections import Counter
    uses = Counter(b.palette_for(i).name for i in range(len(b.textures)) if b.palettes)
    renames = {}                       # texture -> nouveau nom de palette (a repercuter dans les modeles)
    for i, t in enumerate(b.textures):
        if t.name in replacements and replacements[t.name][5]:
            old = b.palette_for(i).name
            paldata += b"\0" * (-len(paldata) % 8)
            block = len(paldata) // 8
            paldata += replacements[t.name][5]
            if uses[old] > 1:          # palette partagee : nouvelle entree, l'ancienne reste pour les autres textures
                new = t.name + "_pl"
                while new in pnames:
                    new += "x"
                pnames.append(new)
                pent.append([block, 0])
                renames[t.name] = (old, new)
            else:
                pent[pnames.index(old)][0] = block
    for nm, (fmt, w, h, tr, data, pal) in additions.items():
        if not pal:
            continue                                       # couleur directe : pas de palette
        paldata += b"\0" * (-len(paldata) % 16)            # palettes ajoutees alignees sur 16 octets
        new = nm + "_pl"
        while new in pnames:
            new += "x"
        pnames.append(new)
        pent.append([len(paldata) // 8, 0])
        paldata += pal
        renames[nm] = (None, new)
    paldata += b"\0" * (-len(paldata) % 8)

    tex_dict = pack_dict(names, [struct.pack("<HHI", *e) for e in ent], 8)
    pal_dict = pack_dict(pnames, [struct.pack("<HH", *e) for e in pent], 4)
    hdr_len = 0x3C
    o_texdict = hdr_len
    o_paldict = o_texdict + len(tex_dict)
    o_texdata = o_paldict + len(pal_dict)
    o_comp = o_texdata + len(texdata)
    o_info = o_comp + len(comp)
    o_pal = o_info + len(comp_info)
    size = o_pal + len(paldata)
    pal_field = (b.pal_raw & 0x80000000) | (len(paldata) // 8)
    head = bytearray(hdr_len)
    head[0:4] = b"TEX0"
    struct.pack_into("<I", head, 4, size)
    struct.pack_into("<HH", head, 0x0C, len(texdata) // 8, o_texdict)
    struct.pack_into("<I", head, 0x14, o_texdata)
    struct.pack_into("<HH", head, 0x1C, len(comp) // 8, o_texdict)
    struct.pack_into("<II", head, 0x24, o_comp, o_info)
    struct.pack_into("<III", head, 0x30, pal_field, o_paldict, o_pal)
    tex0 = bytes(head) + tex_dict + pal_dict + bytes(texdata) + comp + comp_info + bytes(paldata)
    total = 0x14 + len(tex0)
    version = struct.unpack_from("<H", d, 6)[0]
    out = b"BTX0" + struct.pack("<HHIHHI", 0xFEFF, version, total, 0x10, 1, 0x14) + tex0
    return (out, renames) if return_renames else out

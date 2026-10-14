"""
Lecteur de textures BTX0 (NSBTX) de la DS : liste, decode en PNG.
Dictionnaires Nitro : octet 0 = 0, octet 1 = nombre d'entrees n, u16 taille ; puis u16 8, u16 U (= distance jusqu'a
l'en-tete des entrees), u32 ?, (n+1) entrees de 4 octets ; a +U : u16 taille d'une entree, u16 taille du bloc
d'entrees, puis n entrees et n noms de 16 octets.

Formats de texture : 1 A3I5, 2 palette 4 couleurs, 3 palette 16, 4 palette 256, 5 compresse 4x4, 6 A5I3, 7 couleur directe.

Usage:
  python tools/btx0.py list <K>             liste les textures de la map K (ROM originale)
  python tools/btx0.py png <K> <dossier>    exporte les textures decodees
"""
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

FORMATS = {0: "aucune", 1: "A3I5", 2: "pal4", 3: "pal16", 4: "pal256", 5: "4x4", 6: "A5I3", 7: "direct"}


@dataclass
class Tex:
    name: str
    offset: int       # relatif au debut des donnees de texture (octets)
    fmt: int
    w: int
    h: int
    transp0: bool
    compressed: bool = False


@dataclass
class Pal:
    name: str
    offset: int       # relatif au debut des donnees de palette (octets)


def read_dict(d, off, entry_fmt):
    n = d[off + 1]
    unk_size = struct.unpack_from("<H", d, off + 6)[0]     # distance depuis le debut du dictionnaire jusqu'a l'en-tete des entrees
    p = off + unk_size
    esz = struct.unpack_from("<HH", d, p)[0]               # u16 taille d'une entree, u16 taille du bloc d'entrees
    p += 4
    entries = [struct.unpack_from(entry_fmt, d, p + i * esz) for i in range(n)]
    names = [d[p + n * esz + i * 16:p + n * esz + i * 16 + 16].split(b"\0")[0].decode("latin1") for i in range(n)]
    return entries, names


class Btx0:
    def __init__(self, d: bytes):
        assert d[:4] == b"BTX0", d[:4]
        self.d = d
        self.tex0 = struct.unpack_from("<I", d, 0x10)[0]
        t = self.tex0
        assert d[t:t + 4] == b"TEX0"
        self.tex_data = t + struct.unpack_from("<I", d, t + 0x14)[0]
        self.comp_data = t + struct.unpack_from("<I", d, t + 0x24)[0]
        self.comp_info = t + struct.unpack_from("<I", d, t + 0x28)[0]
        self.pal_raw = struct.unpack_from("<I", d, t + 0x30)[0]
        self.pal_size = self.pal_raw & 0x7FFFFFFF   # en blocs de 8 octets
        self.pal_data = t + struct.unpack_from("<I", d, t + 0x38)[0]
        tex_dict = t + struct.unpack_from("<H", d, t + 0x0E)[0]
        pal_dict = t + struct.unpack_from("<I", d, t + 0x34)[0]
        entries, names = read_dict(d, tex_dict, "<HHI")
        self.textures = []
        for (off8, par, _), nm in zip(entries, names):
            fmt = (par >> 10) & 7
            self.textures.append(Tex(nm, off8 * 8, fmt, 8 << ((par >> 4) & 7), 8 << ((par >> 7) & 7),
                                     bool(par & 0x2000), fmt == 5))
        pe, pn = read_dict(d, pal_dict, "<HH")
        self.palettes = [Pal(nm, off8 * 8) for (off8, _), nm in zip(pe, pn)]

    def palette_for(self, i: int):
        """Palette de la texture d'indice i : par nom (<texture>_pl), sinon par rang. Le jeu associe par nom."""
        t = self.textures[i]
        by_name = {p.name: p for p in self.palettes}
        if t.name + "_pl" in by_name:
            return by_name[t.name + "_pl"]
        if t.name in by_name:
            return by_name[t.name]
        return self.palettes[min(i, len(self.palettes) - 1)] if self.palettes else None

    def tex_bytes(self, t: Tex) -> int:
        bpp = {1: 8, 2: 2, 3: 4, 4: 8, 5: 2, 6: 8, 7: 16}.get(t.fmt, 0)
        return t.w * t.h * bpp // 8


def bgr555(c):
    return ((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31)


def decode(b: Btx0, t: Tex, pal: Pal | None):
    """Renvoie une liste de lignes RGBA (w x h)."""
    from PIL import Image
    d = b.d
    img = Image.new("RGBA", (t.w, t.h))
    px = img.load()
    colors = []
    if pal is not None:
        n = (len(d) - (b.pal_data + pal.offset)) // 2
        colors = [struct.unpack_from("<H", d, b.pal_data + pal.offset + 2 * i)[0] for i in range(min(n, 256))]
    base = (b.comp_data if t.fmt == 5 else b.tex_data) + t.offset
    if t.fmt == 7:
        for y in range(t.h):
            for x in range(t.w):
                c = struct.unpack_from("<H", d, base + 2 * (y * t.w + x))[0]
                r, g, bl = bgr555(c)
                px[x, y] = (r, g, bl, 255 if c & 0x8000 else 0)
    elif t.fmt in (1, 6):
        for y in range(t.h):
            for x in range(t.w):
                v = d[base + y * t.w + x]
                idx, a = (v & 31, v >> 5) if t.fmt == 1 else (v & 7, v >> 3)
                amax = 7 if t.fmt == 1 else 31
                r, g, bl = bgr555(colors[idx]) if idx < len(colors) else (255, 0, 255)
                px[x, y] = (r, g, bl, a * 255 // amax)
    elif t.fmt in (2, 3, 4):
        bits = {2: 2, 3: 4, 4: 8}[t.fmt]
        for y in range(t.h):
            for x in range(t.w):
                pos = (y * t.w + x) * bits
                v = (d[base + pos // 8] >> (pos % 8)) & ((1 << bits) - 1)
                r, g, bl = bgr555(colors[v]) if v < len(colors) else (255, 0, 255)
                px[x, y] = (r, g, bl, 0 if (v == 0 and t.transp0) else 255)
    elif t.fmt == 5:
        info = b.comp_info + (t.offset // 2)
        for by in range(t.h // 4):
            for bx in range(t.w // 4):
                blk = (by * (t.w // 4) + bx)
                texel = struct.unpack_from("<I", d, base + blk * 4)[0]
                pinfo = struct.unpack_from("<H", d, info + blk * 2)[0]
                poff, mode = (pinfo & 0x3FFF) * 4, pinfo >> 14
                pc = [struct.unpack_from("<H", d, b.pal_data + pal.offset + poff + 2 * i)[0] for i in range(4)] if pal else [0] * 4
                c = [bgr555(x) for x in pc]
                if mode == 0:
                    pal4 = [c[0], c[1], c[2], (0, 0, 0, 0)]
                elif mode == 1:
                    pal4 = [c[0], c[1], tuple((a + b2) // 2 for a, b2 in zip(c[0], c[1])), (0, 0, 0, 0)]
                elif mode == 2:
                    pal4 = [c[0], c[1], c[2], c[3]]
                else:
                    pal4 = [c[0], c[1], tuple((5 * a + 3 * b2) // 8 for a, b2 in zip(c[0], c[1])),
                            tuple((3 * a + 5 * b2) // 8 for a, b2 in zip(c[0], c[1]))]
                for j in range(16):
                    v = (texel >> (2 * j)) & 3
                    col = pal4[v]
                    px[bx * 4 + j % 4, by * 4 + j // 4] = (*col[:3], 0 if len(col) == 4 else 255)
    return img


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("\\", 1)[0])
    import pk_lib
    cmd, K = sys.argv[1], int(sys.argv[2])
    b = Btx0(pk_lib.block("data_iz/model/obj/fr/mr_nsbtx", K))
    print(f"BTX0 K={K} : {len(b.textures)} textures, {len(b.palettes)} palettes, donnees palette {b.pal_size * 8} octets")
    if cmd == "list":
        for i, t in enumerate(b.textures):
            print(f"{i:3d} {t.name:16s} {FORMATS[t.fmt]:6s} {t.w:3d}x{t.h:<3d} offset {t.offset:6d} ({b.tex_bytes(t)} o)")
        for i, p in enumerate(b.palettes):
            print(f"pal {i:3d} {p.name:16s} offset {p.offset}")
    elif cmd == "png":
        out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
        for i, t in enumerate(b.textures):
            decode(b, t, b.palette_for(i)).save(out / f"{i:03d}_{t.name}_{FORMATS[t.fmt]}.png")
        print("exporte dans", out)

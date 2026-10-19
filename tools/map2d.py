"""
Minimap (archive data_iz/map2d/fr/map2d) : decodage vers PNG, encodage depuis un PNG.

Format d'un bloc (decompresse) : en-tete de 8 mots u32 [3, 0x20, 0x20, 0x40, taille_tilemap, 0x840, taille_tuiles, total-0x20],
palette BGR555 de 16 couleurs en 0x20, tilemap u16 (bits 0-9 tuile, 10 miroir X, 11 miroir Y ; 32x32 entrees = 256x256 px
quand la taille du tilemap est 0x800) en 0x40, tuiles 4 bits (32 octets chacune) en 0x840.
Les icones (points bleus, eclairs) NE sont PAS dans l'image : le jeu les dessine par-dessus.

Usage:
  python tools/map2d.py decode <map> <sortie.png>                    (ROM originale)
  python tools/map2d.py encode <image.png> <map_modele> <map_dest>   (dans rom/extracted ; image 256x256, 15 couleurs opaques)
  python tools/map2d.py blank <map_modele> <map_dest>               (minimap unie, sans detail)
"""
import struct
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import mapmod
import pk_lib

B = "data_iz/map2d/fr/map2d"


def to_rgb(c):
    return ((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31)


def to_bgr555(rgb):
    return (rgb[0] * 31 + 127) // 255 | ((rgb[1] * 31 + 127) // 255) << 5 | ((rgb[2] * 31 + 127) // 255) << 10


def decode(d: bytes) -> Image.Image:
    h = struct.unpack_from("<8I", d, 0)
    assert h[0] == 3 and h[4] == 0x800, "seules les minimaps 256x256 sont gerees"
    pal = [to_rgb(struct.unpack_from("<H", d, 0x20 + 2 * i)[0]) for i in range(16)]
    tm = struct.unpack_from("<1024H", d, 0x40)
    tiles = d[0x840:]
    img = Image.new("RGB", (256, 256))
    for ty in range(32):
        for tx in range(32):
            t = tm[ty * 32 + tx]
            idx, fx, fy = t & 0x3FF, t >> 10 & 1, t >> 11 & 1
            for y in range(8):
                for x in range(8):
                    b = tiles[idx * 32 + y * 4 + x // 2]
                    c = b >> 4 if x & 1 else b & 15
                    img.putpixel((tx * 8 + (7 - x if fx else x), ty * 8 + (7 - y if fy else y)), pal[c])
    return img


def encode(img: Image.Image, template: bytes) -> bytes:
    """Image 256x256 -> minimap : 15 couleurs opaques + index transparent, miroirs dedupliques."""
    img = img.convert("RGB")
    if img.size == (256, 192):                  # format du Mod Studio : complete vers le bas en repetant la derniere ligne
        full = Image.new("RGB", (256, 256))
        full.paste(img, (0, 0))
        full.paste(img.crop((0, 191, 256, 192)).resize((256, 64)), (0, 192))
        img = full
    assert img.size == (256, 256), "l'image doit faire 256x256 (ou 256x192, completee automatiquement)"
    # L'index 0 d'un fond DS 4bpp est transparent, meme si sa couleur est blanche.
    # Il ne doit jamais servir a un pixel opaque (ex. les bandes de la route).
    exact = img.getcolors(maxcolors=15)
    if exact:                                  # deja compatible DS (ex. issue de tools/minimap_ds.py) : aucune reduction
        order = [c for _, c in sorted(exact, key=lambda t: -t[0])]
        q = Image.new("P", img.size)
        q.putpalette([v for c in order for v in c] + [0] * (768 - 3 * len(order)))
        lut = {c: i for i, c in enumerate(order)}
        q.putdata([lut[p] for p in img.getdata()])
    else:
        q = img.quantize(colors=15, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = [0, 0, 0] + q.getpalette()[:45]
    pal += [0] * (48 - len(pal))
    colors = [to_bgr555(tuple(pal[3 * i:3 * i + 3])) for i in range(16)]
    px = q.load()
    tiles, seen, tm = [], {}, []
    for ty in range(32):
        for tx in range(32):
            t = [[px[tx * 8 + x, ty * 8 + y] + 1 for x in range(8)] for y in range(8)]
            variants = {(0, 0): t, (1, 0): [r[::-1] for r in t], (0, 1): t[::-1], (1, 1): [r[::-1] for r in t[::-1]]}
            hit = next(((fx, fy, seen[tuple(map(tuple, v))]) for (fx, fy), v in variants.items() if tuple(map(tuple, v)) in seen), None)
            if hit:
                fx, fy, idx = hit
            else:
                fx = fy = 0
                idx = len(tiles)
                seen[tuple(map(tuple, t))] = idx
                tiles.append(t)
            tm.append(idx | fx << 10 | fy << 11)
    assert len(tiles) <= 1024, f"trop de tuiles distinctes ({len(tiles)} > 1024)"
    data = b"".join(bytes((t[y][x] | t[y][x + 1] << 4) for y in range(8) for x in range(0, 8, 2)) for t in tiles)
    total = 0x840 + len(data)
    hdr = struct.pack("<8I", 3, 0x20, 0x20, 0x40, 0x800, 0x840, len(data), total - 0x20)
    return hdr + b"".join(struct.pack("<H", c) for c in colors) + b"".join(struct.pack("<H", t) for t in tm) + data


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "decode":
        decode(pk_lib.block(B, mapmod.map_key(sys.argv[2]))).save(sys.argv[3])
    elif cmd in ("encode", "blank"):
        src, dst = (sys.argv[3], sys.argv[4]) if cmd == "encode" else (sys.argv[2], sys.argv[3])
        tmpl = pk_lib.block(B, mapmod.map_key(src))
        img = Image.open(sys.argv[2]) if cmd == "encode" else Image.new("RGB", (256, 256), (120, 120, 120))
        out = encode(img, tmpl)
        mapmod.replace_block(B, mapmod.map_key(dst), out)
        print(f"  minimap de {dst} : {len(out)} octets")
    else:
        sys.exit(__doc__)

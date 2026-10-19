"""Conversion d'une minimap couleur vers ce que la DS peut afficher : 15 couleurs visibles (la 16e est transparente).

Trois rendus :
  net   : aplats propres (couleur la plus proche), adapte au pixel art ;
  doux  : tramage de Floyd-Steinberg attenue, conserve les nuances des exports Blender (defaut) ;
  fort  : tramage complet, plus fidele aux degrades mais plus granuleux.
L'image renvoyee est en RGB 256x256, avec des couleurs deja arrondies a 5 bits par canal : l'encodeur map2d
la reproduit exactement (il n'a plus rien a reduire). L'image d'origine n'est jamais modifiee.

Usage : python tools/minimap_ds.py <image> <net|doux|fort> <sortie.png>
"""
import sys

import numpy as np
from PIL import Image

MODES = (
    ("net", "Net (aplats propres, pixel art)"),
    ("doux", "Tramage doux (conseillé pour Blender)"),
    ("fort", "Tramage fort (dégradés, plus granuleux)"),
)
DEFAULT_MODE = "doux"
STRENGTH = {"doux": 0.55, "fort": 1.0}
N_COLORS = 15


def prepare(img: Image.Image) -> Image.Image:
    """RGB 256x256 : 256x192 complete vers le bas (comme map2d.encode), autres tailles mises a l'echelle."""
    img = img.convert("RGB")
    if img.size == (256, 192):
        full = Image.new("RGB", (256, 256))
        full.paste(img, (0, 0))
        full.paste(img.crop((0, 191, 256, 192)).resize((256, 64)), (0, 192))
        return full
    if img.size != (256, 256):
        img = img.resize((256, 256), Image.Resampling.LANCZOS)
    return img


def snap555(c):
    """Arrondit une couleur 8 bits a la valeur exacte representable en BGR555."""
    c5 = np.clip(np.rint(np.asarray(c, float) * 31 / 255), 0, 31)
    return np.rint(c5 * 255 / 31).astype(np.uint8)


def is_ds_ready(img: Image.Image) -> bool:
    """Deja au plus 15 couleurs, toutes representables en 5 bits ?"""
    rgb = prepare(img)
    cols = rgb.getcolors(maxcolors=N_COLORS)
    return bool(cols) and all(tuple(snap555(c)) == tuple(c) for _, c in cols)


def build_palette(rgb: Image.Image) -> np.ndarray:
    """15 couleurs : coupe mediane puis quelques iterations de k-moyennes (poids = nombre de pixels)."""
    q = rgb.quantize(colors=N_COLORS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = np.array(q.getpalette()[:3 * N_COLORS], float).reshape(-1, 3)
    px = np.asarray(rgb, float).reshape(-1, 3)
    for _ in range(6):
        d = ((px[:, None, :] - pal[None, :, :]) ** 2).sum(axis=2)
        lab = d.argmin(axis=1)
        for k in range(len(pal)):
            m = lab == k
            if m.any():
                pal[k] = px[m].mean(axis=0)
    return np.array([snap555(c) for c in pal], np.uint8)


def to_ds(img: Image.Image, mode: str = DEFAULT_MODE) -> Image.Image:
    rgb = prepare(img)
    if is_ds_ready(rgb):
        return rgb
    pal = build_palette(rgb)
    palf = pal.astype(float)
    arr = np.asarray(rgb, float)
    h, w, _ = arr.shape
    if mode == "net":
        d = ((arr.reshape(-1, 1, 3) - palf[None]) ** 2).sum(axis=2)
        out = pal[d.argmin(axis=1)].reshape(h, w, 3)
        return Image.fromarray(out.astype(np.uint8), "RGB")
    strength = STRENGTH.get(mode, STRENGTH[DEFAULT_MODE])
    buf = arr.copy()
    out = np.zeros((h, w, 3), np.uint8)
    pl = [tuple(p) for p in palf]
    for y in range(h):
        xs = range(w) if y % 2 == 0 else range(w - 1, -1, -1)       # parcours en serpentin
        dirn = 1 if y % 2 == 0 else -1
        for x in xs:
            r, g, b = buf[y, x]
            best, bd = 0, 1e18
            for i, (pr, pg, pb) in enumerate(pl):
                dd = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
                if dd < bd:
                    bd, best = dd, i
            c = pl[best]
            out[y, x] = pal[best]
            er, eg, eb = (r - c[0]) * strength, (g - c[1]) * strength, (b - c[2]) * strength
            if 0 <= x + dirn < w:
                buf[y, x + dirn] += (er * 7 / 16, eg * 7 / 16, eb * 7 / 16)
            if y + 1 < h:
                if 0 <= x - dirn < w:
                    buf[y + 1, x - dirn] += (er * 3 / 16, eg * 3 / 16, eb * 3 / 16)
                buf[y + 1, x] += (er * 5 / 16, eg * 5 / 16, eb * 5 / 16)
                if 0 <= x + dirn < w:
                    buf[y + 1, x + dirn] += (er * 1 / 16, eg * 1 / 16, eb * 1 / 16)
    return Image.fromarray(out, "RGB")


_cache: dict = {}


def to_ds_cached(path, mode: str):
    """to_ds d'un fichier, mis en cache (chemin, date de modification, rendu)."""
    from pathlib import Path
    p = Path(path)
    key = (str(p), p.stat().st_mtime_ns, mode)
    if key not in _cache:
        if len(_cache) > 12:
            _cache.clear()
        _cache[key] = to_ds(Image.open(p), mode)
    return _cache[key]


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    out = to_ds(Image.open(sys.argv[1]), sys.argv[2])
    out.save(sys.argv[3])
    print(f"{len(out.getcolors(maxcolors=256))} couleurs -> {sys.argv[3]}")

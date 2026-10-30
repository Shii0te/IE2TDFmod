"""Modèles de chaussures (pbs/pss) et palettes de gants : lecture, modification, création.

Clé d'un modèle de chaussure : byte0*10000 + gabarit*100 + modèle (`p%cs%02d%02d%02d`), avec
gabarit 0..2 ; chaque clé existe dans pbs (version B) et pss (version S). La couleur vient de la
palette `shoes00_pl` de la texture intégrée au BMD0 (confirmé en jeu). Les palettes de gants sont
35 blocs de 32 octets dans `gloveinfo.dat` (confirmé en jeu).
"""
from __future__ import annotations

import struct

import btx0
from separate_custom_map import packed, plain, raw_entries, write_entries

BANKS = ("pbs", "pss")
BASE = "data_iz/model/char/"
SHOES_INFO = "data_iz/logic/shoesinfo.dat"
GLOVE_INFO = "data_iz/logic/gloveinfo.dat"
ROW = 8
GLOVE_SIZE = 32
FIRST_FREE_MODEL = 80
LAST_MODEL = 99


def key_of(prefix: int, build: int, model: int) -> int:
    return prefix * 10000 + build * 100 + model


def split_key(key: int) -> tuple[int, int, int]:
    return key // 10000, key // 100 % 100, key % 100


def _palette_span(block: bytes) -> tuple[int, int]:
    """(offset de la palette dans le BMD0, nombre de couleurs) pour la texture de chaussure."""
    at = block.find(b"TEX0")
    if at < 0:
        raise ValueError("Texture TEX0 introuvable dans le modèle de chaussure.")
    size = struct.unpack_from("<I", block, at + 4)[0]
    chunk = block[at:at + size]
    head = b"BTX0" + struct.pack("<HHIHH", 0xFEFF, 1, 0x14 + len(chunk), 0x10, 1) + struct.pack("<I", 0x14)
    texture = btx0.Btx0(head + chunk)
    if not texture.palettes:
        raise ValueError("Palette absente du modèle de chaussure.")
    pal = texture.palettes[0]
    start = texture.pal_data - 0x14 + pal.offset
    return at + start, min(16, (len(chunk) - start) // 2)


def texture_image(block: bytes):
    """Texture de la chaussure (PIL RGBA) avec la palette courante du bloc."""
    at = block.find(b"TEX0")
    size = struct.unpack_from("<I", block, at + 4)[0]
    chunk = block[at:at + size]
    head = b"BTX0" + struct.pack("<HHIHH", 0xFEFF, 1, 0x14 + len(chunk), 0x10, 1) + struct.pack("<I", 0x14)
    texture = btx0.Btx0(head + chunk)
    return btx0.decode(texture, texture.textures[0], texture.palettes[0])


def read_palette(block: bytes) -> list[int]:
    offset, count = _palette_span(block)
    return list(struct.unpack_from(f"<{count}H", block, offset))


def write_palette(block: bytes, colors: list[int]) -> bytes:
    offset, count = _palette_span(block)
    if len(colors) != count:
        raise ValueError(f"Palette de {count} couleurs attendue.")
    data = bytearray(block)
    struct.pack_into(f"<{count}H", data, offset, *colors)
    return bytes(data)


def rgb_to_bgr555(rgb: str) -> int:
    r, g, b = (int(rgb[i:i + 2], 16) for i in (1, 3, 5))
    return ((r * 31 + 127) // 255) | (((g * 31 + 127) // 255) << 5) | (((b * 31 + 127) // 255) << 10)


def bgr555_to_rgb(color: int) -> str:
    return "#%02x%02x%02x" % tuple((((color >> shift) & 31) * 255 + 15) // 31 for shift in (0, 5, 10))


def models(rom) -> dict[tuple[int, int], list[int]]:
    """{(prefix, modèle): clés des gabarits existants}."""
    result: dict[tuple[int, int], list[int]] = {}
    for key in sorted(raw_entries(rom, BASE + "pbs")):
        prefix, _build, model = split_key(key)
        result.setdefault((prefix, model), []).append(key)
    return result


def get_palette(rom, prefix: int, model: int) -> list[int]:
    entries = raw_entries(rom, BASE + "pbs")
    for build in range(3):
        key = key_of(prefix, build, model)
        if key in entries:
            return read_palette(plain(entries[key]))
    raise ValueError("Modèle de chaussure inconnu.")


def set_palette(rom, prefix: int, model: int, colors: list[int]) -> int:
    """Applique la palette à tous les gabarits du modèle, en versions B et S. Renvoie le nombre de blocs."""
    changed = 0
    for bank in BANKS:
        entries = raw_entries(rom, BASE + bank)
        for build in range(3):
            key = key_of(prefix, build, model)
            if key in entries:
                entries[key] = packed(write_palette(plain(entries[key]), colors), entries[key])
                changed += 1
        write_entries(rom, BASE + bank, entries)
    if not changed:
        raise ValueError("Modèle de chaussure inconnu.")
    return changed


def rows_for_model(rom, prefix: int, model: int) -> set[int]:
    """Lignes de `shoesinfo.dat` qui désignent ce modèle."""
    info = bytes(rom.getFileByName(SHOES_INFO))
    return {i for i in range(len(info) // ROW) if info[i * ROW] == prefix and info[i * ROW + 1] == model}


def preview_catalog(catalog, prefix: int, model: int, colors: list[int]):
    """Copie du catalogue d'assets où le modèle de chaussure porte la palette donnée (aperçu 3D, jamais écrit)."""
    import copy
    import hashlib
    clone = copy.copy(catalog)
    original = catalog.block
    wanted = {(BASE + bank, key_of(prefix, build, model)) for bank in BANKS for build in range(3)}

    def block(base, key):
        data = original(base, key)
        return write_palette(bytes(data), colors) if (base, key) in wanted else data

    clone.block = block
    clone.source_hash = catalog.source_hash + hashlib.sha1(bytes(colors_bytes(colors))).hexdigest()
    return clone


def colors_bytes(colors: list[int]) -> bytes:
    return struct.pack(f"<{len(colors)}H", *colors)


def create_model(rom, source_prefix: int, source_model: int, colors: list[int]) -> tuple[int, int]:
    """Copie un modèle sous le premier numéro libre (80 à 99) avec sa propre palette.

    Ajoute une ligne à `shoesinfo.dat`. Le jeu ne l'utilise que si une tenue ou un équipement la
    désigne : elle reste donc disponible pour une future liaison.
    """
    used = {model for _prefix, model in models(rom)}
    free = next((m for m in range(FIRST_FREE_MODEL, LAST_MODEL + 1) if m not in used), None)
    if free is None:
        raise ValueError("Plus de numéro libre pour un modèle de chaussure (80 à 99).")
    copied = 0
    for bank in BANKS:
        entries = raw_entries(rom, BASE + bank)
        for build in range(3):
            source = key_of(source_prefix, build, source_model)
            if source in entries:
                data = write_palette(plain(entries[source]), colors)
                entries[key_of(source_prefix, build, free)] = packed(data, entries[source])
                copied += 1
        write_entries(rom, BASE + bank, entries)
    if not copied:
        raise ValueError("Modèle de chaussure source inconnu.")
    info = bytearray(rom.getFileByName(SHOES_INFO))
    info += struct.pack("<BBH", source_prefix, free, 0) + bytes(info[4:8])
    rom.setFileByName(SHOES_INFO, bytes(info))
    return source_prefix, free


def last_row(rom) -> int:
    return len(rom.getFileByName(SHOES_INFO)) // ROW - 1


def glove_count(rom) -> int:
    return len(rom.getFileByName(GLOVE_INFO)) // GLOVE_SIZE


def get_glove(rom, index: int) -> list[int]:
    data = bytes(rom.getFileByName(GLOVE_INFO))
    if not 0 <= index < len(data) // GLOVE_SIZE:
        raise ValueError("Palette de gants inconnue.")
    return list(struct.unpack_from("<16H", data, index * GLOVE_SIZE))


def set_glove(rom, index: int, colors: list[int]) -> None:
    if len(colors) != 16:
        raise ValueError("Palette de 16 couleurs attendue.")
    data = bytearray(rom.getFileByName(GLOVE_INFO))
    if not 0 <= index < len(data) // GLOVE_SIZE:
        raise ValueError("Palette de gants inconnue.")
    struct.pack_into("<16H", data, index * GLOVE_SIZE, *colors)
    rom.setFileByName(GLOVE_INFO, bytes(data))

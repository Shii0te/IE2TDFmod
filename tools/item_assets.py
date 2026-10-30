"""Objets du jeu (`item.dat` + `item.STR`) : noms, descriptions, création d'une chaussure.

`item.dat` : 512 enregistrements de 96 octets. Nom français (32 octets) en +0x30, catégorie en +0x51
(0x16 chaussures, 0x17 gants), lien vers la ligne de `shoesinfo.dat` en +0x5A (hypothèse à confirmer en jeu),
numéro de ligne de description dans `item.STR` en +0x5E (demi-mot). `item.STR` : lignes de 32 octets,
chaque description occupe plusieurs lignes consécutives et est terminée par un octet nul.
"""
from __future__ import annotations

import struct

from ie2_text import decode_ie2_text, encode_field_text

ITEM_DAT = "data_iz/logic/fr/item.dat"
ITEM_STR = "data_iz/logic/fr/item.STR"
RECORD = 96
NAME_AT = 0x30
NAME_SIZE = 32
CATEGORY_AT = 0x51
LINK_AT = 0x5A
POINTER_AT = 0x5E
LINE = 32
SHOE = 0x16
GLOVE = 0x17
FIRST_NEW_SLOT = 308
MAX_NAME = 24
MAX_LINES = 3
MAX_LINE_LENGTH = 40


def _slot_count(data: bytes) -> int:
    return len(data) // RECORD


def read_items(rom) -> list[dict]:
    dat = bytes(rom.getFileByName(ITEM_DAT))
    text = bytes(rom.getFileByName(ITEM_STR))
    result = []
    for index in range(_slot_count(dat)):
        record = dat[index * RECORD:(index + 1) * RECORD]
        name_raw = record[NAME_AT:NAME_AT + NAME_SIZE]
        if not any(name_raw):
            continue
        pointer = struct.unpack_from("<H", record, POINTER_AT)[0]
        start = pointer * LINE
        end = text.find(b"\0", start) if start < len(text) else -1
        description = decode_ie2_text(text[start:end if end >= 0 else len(text)]) if start < len(text) else ""
        result.append({"index": index, "name": decode_ie2_text(name_raw), "category": record[CATEGORY_AT],
                       "link": record[LINK_AT], "pointer": pointer, "description": description})
    return result


def items_for_row(rom, row_indexes: set[int], category: int = SHOE) -> list[dict]:
    return [item for item in read_items(rom) if item["category"] == category and item["link"] in row_indexes]


def check_text(name: str | None, description: str | None) -> None:
    if name is not None:
        if not name.strip():
            raise ValueError("Le nom de l'objet est obligatoire.")
        if len(name) > MAX_NAME:
            raise ValueError(f"Nom trop long ({MAX_NAME} caractères au maximum).")
        encode_field_text(name)
    if description is not None:
        lines = description.split("\n")
        if len(lines) > MAX_LINES:
            raise ValueError(f"Description limitée à {MAX_LINES} lignes.")
        for line in lines:
            if len(line) > MAX_LINE_LENGTH:
                raise ValueError(f"Ligne de description trop longue ({MAX_LINE_LENGTH} caractères au maximum).")
        encode_field_text(description)


def _append_description(rom, description: str) -> int:
    raw = encode_field_text(description) + b"\0"
    text = bytearray(rom.getFileByName(ITEM_STR))
    pointer = len(text) // LINE
    text += raw + bytes(-len(raw) % LINE)
    if pointer > 0xFFFF:
        raise ValueError("Table de descriptions pleine.")
    rom.setFileByName(ITEM_STR, bytes(text))
    return pointer


def set_text(rom, index: int, name: str | None = None, description: str | None = None) -> None:
    check_text(name, description)
    dat = bytearray(rom.getFileByName(ITEM_DAT))
    if not 0 <= index < _slot_count(dat) or not any(dat[index * RECORD + NAME_AT:index * RECORD + NAME_AT + NAME_SIZE]):
        raise ValueError("Objet inconnu.")
    base = index * RECORD
    if name is not None:
        dat[base + NAME_AT:base + NAME_AT + NAME_SIZE] = encode_field_text(name).ljust(NAME_SIZE, b"\0")
    if description is not None:
        struct.pack_into("<H", dat, base + POINTER_AT, _append_description(rom, description))
    rom.setFileByName(ITEM_DAT, bytes(dat))


def create_item(rom, template_index: int, name: str, description: str, link: int) -> int:
    """Copie l'enregistrement du modèle dans le premier emplacement libre, avec nom, description et lien."""
    check_text(name, description)
    dat = bytearray(rom.getFileByName(ITEM_DAT))
    base = template_index * RECORD
    if not any(dat[base + NAME_AT:base + NAME_AT + NAME_SIZE]):
        raise ValueError("Objet modèle inconnu.")
    slot = next((i for i in range(FIRST_NEW_SLOT, _slot_count(dat))
                 if not any(dat[i * RECORD + NAME_AT:i * RECORD + NAME_AT + NAME_SIZE])), None)
    if slot is None:
        raise ValueError("Plus d'emplacement libre dans la base des objets.")
    dat[slot * RECORD:(slot + 1) * RECORD] = dat[base:base + RECORD]
    dat[slot * RECORD + LINK_AT] = link
    rom.setFileByName(ITEM_DAT, bytes(dat))
    set_text(rom, slot, name, description)
    return slot

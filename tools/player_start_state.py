"""Initial availability of a newly injected player in an IE2 save."""
from __future__ import annotations

import struct

from patch_save_flags import TABLES, crc_ok, fix_crcs

ROSTER_START = 0x5334
ROSTER_CAPACITY = 112
OWNED_FLAGS = 0x3101
MODES = ("hillman", "owned", "encounter")


def configure_save(source: bytes, unit_index: int, player_id: int, mode: str) -> bytes:
    if mode not in MODES:
        raise ValueError("Mode de disponibilité du joueur inconnu.")
    if not crc_ok(source):
        raise ValueError("Sauvegarde source invalide.")
    if not 0 <= unit_index < 2400 or not 0 < player_id < 65536:
        raise ValueError("Identifiant de joueur invalide.")
    sav = bytearray(source)
    mask = 1 << (unit_index & 7)
    for table in TABLES:
        offset = TABLES[table] + (unit_index >> 3)
        if mode == "owned" or (mode == "hillman" and table == "A"):
            sav[offset] |= mask
        else:
            sav[offset] &= ~mask & 0xff
    entries = [struct.unpack_from("<I", sav, ROSTER_START + i * 4)[0]
               for i in range(ROSTER_CAPACITY)]
    if mode == "owned":
        if not any(entry >> 16 == player_id for entry in entries):
            slot = next((i for i, entry in enumerate(entries) if entry == 0), None)
            if slot is None:
                raise ValueError("Équipe complète (112 joueurs). Libère une place dans la sauvegarde de départ.")
            struct.pack_into("<I", sav, ROSTER_START + slot * 4,
                             (player_id << 16) | OWNED_FLAGS)
    else:
        if any(entry >> 16 == player_id for entry in entries):
            raise ValueError("Ce joueur figure déjà dans la sauvegarde de départ. Choisis une sauvegarde antérieure pour le rendre non recruté.")
    fix_crcs(sav)
    return bytes(sav)

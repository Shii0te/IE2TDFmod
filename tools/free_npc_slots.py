"""Figurants reutilisables comme PNJ qui parlent : rom/export/free_npc_slots.json

Constat en jeu (18/10/2026) : le dialogue d'un PNJ n'est declenche que pour un personnage dont l'identifiant est dans la
plage 1280-1791 (celle des PNJ du jeu). Un personnage CREE en fin de table (identifiant 2931 et plus) ne parle pas, et les
identifiants libres de la plage ne sont pas utilisables (le jeu retrouve un personnage par recherche dichotomique dans
unitno.dat, tableau trie). On reecrit donc la fiche d'un figurant de cette plage que le jeu ne place jamais.

Candidat = identifiant 1280-1791, avec fiche, sans dialogue de base (26000000 + id) et jamais cree par une commande 0x3058
dans aucun script. Les "Collegien n" et "Collegienne n" (figurants generiques) sont proposes en premier.
Usage : python tools/free_npc_slots.py
"""
import json
import re
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
import pk_lib
from fix_test_minimap import EVE, records
from ie2_text import decode_ie2_text

OUT = Path("rom/export/free_npc_slots.json")


def compute() -> list[dict]:
    ee = pk_lib.entries(EVE)
    rom = pk_lib.rom()
    ub = bytes(rom.getFileByName("data_iz/logic/fr/unitbase.dat"))
    chars = {}
    for o in range(0, len(ub), 96):
        pid = struct.unpack_from("<H", ub, o + 0x42)[0]
        if 1280 <= pid <= 1791:
            chars[pid] = decode_ie2_text(ub[o:o + 0x20])
    spawned = set()
    for k in ee:
        if k // 1000000 == 26:
            continue
        try:
            d = pk_lib.block(EVE, k, ee)
        except Exception:
            continue
        for rid, off, size, op in records(d):
            if op == 0x3058:
                n = d[off + 6]
                spawned.add(struct.unpack_from("<i", d, off + 8 + 4 * ((n + 7) // 8))[0])
    free = [{"pid": p, "name": n} for p, n in chars.items() if p not in spawned and (26000000 + p) not in ee]
    generic = re.compile(r"^Coll.gienne? \d+$")
    free.sort(key=lambda x: (0 if generic.match(x["name"]) else 1, x["pid"]))
    return free


def load() -> list[dict]:
    if not OUT.exists():
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(compute(), ensure_ascii=False, indent=1), encoding="utf-8")
    return json.loads(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    slots = compute()
    OUT.write_text(json.dumps(slots, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(slots)} figurants reutilisables -> {OUT}")
    print([f"{s['pid']} {s['name']}" for s in slots[:8]])

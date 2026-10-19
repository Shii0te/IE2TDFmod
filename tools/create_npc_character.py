"""Cree dans une ROM un nouveau personnage destine a etre place comme PNJ, avec une apparence composee :

  - la TETE (visage, sprite, palette, teint, corpulence) vient du personnage `--head` ;
  - la TENUE est une ligne de data_iz/logic/wearset.dat (champ +0x50 de la fiche, 2 octets) : `--outfit-row`.

Verifie en jeu : ligne 403 = survetement, 467 = manteau sombre, 396 = veste olive ; une ligne dont le groupe de corps n'a
pas de sprite n'affiche que la tete. Les joueurs d'equipe gardent le survetement de l'equipe, mais un PNJ cree ici
(emplacement libre) n'en est pas un.

Modifie unitbase.dat, unitno.dat, uschool.dat, unitstat.dat (logic et logic01) et unitbase.STR (un emplacement libre).
Usage : python tools/create_npc_character.py <rom_entree> <rom_sortie> --head <id> --outfit-row <ligne> [--name "Nom"]
Affiche l'identifiant du personnage cree.
"""
import argparse
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from ie2_text import encode_ie2_text

UB, US, STR = 96, 80, 128
F_UB = "data_iz/logic/fr/unitbase.dat"
F_NO = "data_iz/logic/fr/unitno.dat"
F_SC = "data_iz/logic/fr/uschool.dat"
F_US = ("data_iz/logic/fr/unitstat.dat", "data_iz/logic01/fr/unitstat.dat")
F_STR = "data_iz/logic/fr/unitbase.STR"


def create_npc(rom, head_id: int, outfit_row: int | None, name: str = "PNJ", outfit_pid: int | None = None,
               slot_id: int | None = None) -> int:
    """Cree le personnage dans `rom` (objet ndspy) et renvoie son identifiant.
    `outfit_row` : ligne de wearset.dat ; ancien mode : `outfit_pid` = personnage dont on prend la ligne de tenue.
    `slot_id` : identifiant d'un figurant (voir free_npc_slots.py) dont on REECRIT la fiche sur place : il garde son
    identifiant (dans la plage 1280-1791, la seule ou le jeu declenche les dialogues de PNJ), son index et ses statistiques.
    Sans `slot_id`, un nouvel emplacement est cree en fin de table (ce personnage ne pourra pas parler)."""
    ub = bytearray(rom.getFileByName(F_UB))
    ids = [struct.unpack_from("<H", ub, k * UB + 0x42)[0] for k in range(len(ub) // UB)]
    index_of = {v: k for k, v in enumerate(ids) if v}
    if head_id not in index_of or (outfit_row is None and outfit_pid is not None and outfit_pid not in index_of):
        raise ValueError("personnage modele introuvable dans unitbase.dat")
    if outfit_row is None:
        d0 = index_of[outfit_pid if outfit_pid is not None else head_id] * UB      # sans tenue : celle de la tete
        outfit_row = ub[d0 + 0x50] | (ub[d0 + 0x51] << 8)
    if not 0 < outfit_row < 484:
        raise ValueError("ligne de tenue invalide (1 a 483)")
    if slot_id is not None:
        if slot_id not in index_of:
            raise ValueError("figurant introuvable dans unitbase.dat")
        new_index, new_id = index_of[slot_id], slot_id
    else:
        new_index = next((k for k in range(2064, len(ids)) if ids[k] == 0), None)
        if new_index is None:
            raise RuntimeError("plus d'emplacement libre dans unitbase.dat")
        new_id = max(ids) + 1
    h, o = index_of[head_id] * UB, new_index * UB
    text = encode_ie2_text(name, 31)
    ub[o:o + 0x40] = text.ljust(0x20, b"\0") + text.ljust(0x20, b"\0")
    ub[o + 0x40:o + 0x60] = ub[h + 0x40:h + 0x60]                  # apparence complete du modele de tete
    struct.pack_into("<H", ub, o + 0x50, outfit_row)               # ... sauf la tenue
    struct.pack_into("<H", ub, o + 0x42, new_id)
    rom.setFileByName(F_UB, bytes(ub))
    if slot_id is not None:                                         # fiche reecrite sur place : le reste est deja en place
        return new_id

    no = bytearray(rom.getFileByName(F_NO))
    struct.pack_into("<H", no, new_index * 2, new_id)
    rom.setFileByName(F_NO, bytes(no))

    sc = bytearray(rom.getFileByName(F_SC))
    sc[new_index] = sc[index_of[head_id]]
    rom.setFileByName(F_SC, bytes(sc))

    for f in F_US:
        us = bytearray(rom.getFileByName(f))
        us[new_index * US:(new_index + 1) * US] = us[index_of[head_id] * US:(index_of[head_id] + 1) * US]
        rom.setFileByName(f, bytes(us))

    st = bytearray(rom.getFileByName(F_STR))
    st[new_index * STR:(new_index + 1) * STR] = st[index_of[head_id] * STR:(index_of[head_id] + 1) * STR]
    rom.setFileByName(F_STR, bytes(st))
    return new_id


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--head", type=int, required=True)
    p.add_argument("--outfit-row", type=int, required=True)
    p.add_argument("--name", default="PNJ")
    a = p.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(a.input))
    new_id = create_npc(rom, a.head, a.outfit_row, a.name)
    rom.saveToFile(str(a.output))
    print(f"personnage {new_id} cree (tete de {a.head}, tenue ligne {a.outfit_row}) -> {a.output}")


if __name__ == "__main__":
    main()

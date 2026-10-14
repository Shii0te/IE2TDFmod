"""
Ajoute un nouveau personnage dans un slot libre (ID = 0) et le rend recrutable.

ROM (rom/extracted) :
  unitbase.dat[NEW_INDEX]  : nom + bloc stats du template, ID (+0x42) = NEW_ID
  unitno.dat[NEW_INDEX]    : NEW_ID (table index -> ID, u16)
  unitstat.dat[NEW_INDEX]  : stats du template (logic/fr et logic01/fr)
  unitbase.STR[NEW_INDEX]  : description
  usearch.dat[USEARCH_SLOT]: entree de recherche reutilisee, pointe vers NEW_ID
Save (copie) :
  bit A (0x0600) de NEW_INDEX a 1 + CRC recalcules -> SAVE_OUT

Usage:
  python tools/add_character.py           -> applique
  python tools/add_character.py --restore -> remet les fichiers touches comme dans la ROM originale
"""
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from patch_save_flags import SRC as SAVE_SRC, TABLES, crc_ok, fix_crcs

NEW_FULL_NAME = "Luca Storms"
NEW_SHORT_NAME = "Luca"
NEW_DESCRIPTION = "Un milieu offensif mysterieux\nvenu du Nord."
ELEMENT = 0x03          # 01=Vent 03=Feu 04=Terre (unitbase +0x5A / usearch +0x28)

TEMPLATE_INDEX = 912    # Olly Gammy : MF recrutable, apparence reutilisee
NEW_INDEX = 2064        # premier slot libre (ID = 0)
NEW_ID = 2931           # > dernier ID (2930) : unitbase/unitno doivent rester tries par ID croissant
USEARCH_SLOT = 292      # entree de recherche du PNJ "Chat" (jamais recherchable)

SAVE_OUT = Path("saves/test_luca.sav")

ROM_ORIG = Path("rom/original/jeu.nds")
EXTRACTED = Path("rom/extracted/data")
FILES = [
    "data_iz/logic/fr/unitbase.dat",
    "data_iz/logic/fr/unitstat.dat",
    "data_iz/logic/fr/unitbase.STR",
    "data_iz/logic/fr/usearch.dat",
    "data_iz/logic01/fr/unitstat.dat",
    "data_iz/logic/fr/unitno.dat",
]
UB, US, STR, SR = 96, 80, 128, 56


def enc(s: str, size: int) -> bytes:
    b = s.encode("ascii")
    if len(b) >= size:
        raise ValueError(f"'{s}' trop long pour {size} octets")
    return b + b"\0" * (size - len(b))


def load(p):
    return bytearray((EXTRACTED / p).read_bytes())


def save(p, data):
    (EXTRACTED / p).write_bytes(data)
    print(f"  patche {p}")


def restore():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
    for p in FILES:
        (EXTRACTED / p).write_bytes(rom.getFileByName(p))
        print(f"  restaure {p}")


def apply():
    ub = load(FILES[0])
    ids = [int.from_bytes(ub[k*UB+0x42:k*UB+0x44], "little") for k in range(len(ub)//UB)]
    if ids[NEW_INDEX]:
        sys.exit(f"Slot {NEW_INDEX} deja utilise (ID {ids[NEW_INDEX]}).")
    if NEW_ID in ids:
        sys.exit(f"ID {NEW_ID} deja utilise.")

    o, t = NEW_INDEX*UB, TEMPLATE_INDEX*UB
    ub[o:o+0x20] = enc(NEW_FULL_NAME, 32)
    ub[o+0x20:o+0x40] = enc(NEW_SHORT_NAME, 32)
    ub[o+0x40:o+0x60] = ub[t+0x40:t+0x60]
    ub[o+0x42:o+0x44] = NEW_ID.to_bytes(2, "little")
    ub[o+0x5A] = ELEMENT
    save(FILES[0], ub)

    no = load(FILES[5])   # table index -> ID utilisee par le jeu pour retrouver un perso
    no[NEW_INDEX*2:NEW_INDEX*2+2] = NEW_ID.to_bytes(2, "little")
    save(FILES[5], no)

    for p in (FILES[1], FILES[4]):
        us = load(p)
        us[NEW_INDEX*US:(NEW_INDEX+1)*US] = us[TEMPLATE_INDEX*US:(TEMPLATE_INDEX+1)*US]
        save(p, us)

    st = load(FILES[2])
    st[NEW_INDEX*STR:(NEW_INDEX+1)*STR] = enc(NEW_DESCRIPTION, STR)
    save(FILES[2], st)

    sr = load(FILES[3])
    tmpl_id = ids[TEMPLATE_INDEX]
    ts = next(i for i in range(len(sr)//SR) if int.from_bytes(sr[i*SR+0x2A:i*SR+0x2C], "little") == tmpl_id)
    o, t = USEARCH_SLOT*SR, ts*SR
    sr[o:o+0x10] = enc(NEW_SHORT_NAME, 16)
    sr[o+0x10:o+0x20] = enc(NEW_FULL_NAME, 16)
    sr[o+0x20:o+0x34] = sr[t+0x20:t+0x34]          # flag + conditions du template
    sr[o+0x28:o+0x2A] = ELEMENT.to_bytes(2, "little")
    sr[o+0x2A:o+0x2C] = NEW_ID.to_bytes(2, "little")
    save(FILES[3], sr)

    sav = bytearray(SAVE_SRC.read_bytes())
    if not crc_ok(sav):
        sys.exit("Save source invalide.")
    base = TABLES["A"]
    sav[base + (NEW_INDEX >> 3)] |= 1 << (NEW_INDEX & 7)
    fix_crcs(sav)
    SAVE_OUT.write_bytes(sav)
    print(f"  save de test : {SAVE_OUT} (bit A index {NEW_INDEX} = 1, CRC recalcules)")


if __name__ == "__main__":
    if "--restore" in sys.argv:
        restore()
    else:
        apply()
        print(f"\n'{NEW_FULL_NAME}' : index {NEW_INDEX}, ID {NEW_ID}, usearch[{USEARCH_SLOT}]. Lance build_rom.py.")

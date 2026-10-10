"""
Ajoute un nouveau personnage dans un slot fantome (unitstat null).

Slot choisi : PlayerID 2280 (entry 2281)
  - unitbase.dat[2281] : nom japonais -> remplace par nom FR
  - unitstat.dat[2281] : null -> copie stats d'un perso template
  - unitbase.STR[2281] : description -> remplace par texte FR
  - usearch.dat[9]     : "Joueur mysterieux" -> notre perso

Les fichiers logic01/fr/ sont patche en meme temps.

Usage:
  python tools/add_character.py          -> applique
  python tools/add_character.py --restore -> restaure (recopy backup)
"""
import sys, shutil
from pathlib import Path

# ─── Configuration du nouveau personnage ──────────────────────────────────────

NEW_FULL_NAME  = "Luca Storms"    # max 31 chars ASCII
NEW_SHORT_NAME = "Luca"           # max 31 chars ASCII
NEW_DESCRIPTION = "Un milieu offensif mystérieux venu du Nord."  # max 127 chars

POSITION = 0x60   # 0x20=GK, 0x40=DF, 0x60=MF, 0x80=ATT
ELEMENT  = 0x03   # 0x01=Vent, 0x02=?, 0x03=Feu, 0x04=Terre, 0x05=?

# Perso template pour les stats (entry 10 = Axel Blaze)
TEMPLATE_ENTRY = 10

# Slot cible
TARGET_ENTRY  = 2281   # PlayerID+1
TARGET_USEARCH = 9     # index dans usearch.dat

# ─── Constantes ───────────────────────────────────────────────────────────────

DIRS = [
    Path("rom/extracted/data/data_iz/logic/fr"),
    Path("rom/extracted/data/data_iz/logic01/fr"),
]

UB_SIZE  = 96
US_SIZE  = 80
SR_SIZE  = 56
STR_SIZE = 128

STATS_OFF = 64   # offset du bloc stats dans unitbase.dat


def encode_str(s: str, size: int) -> bytes:
    """Encode une chaine ASCII null-padded a la taille donnee."""
    b = s.encode('ascii', errors='replace')
    if len(b) >= size:
        b = b[:size-1]
    return b + b'\x00' * (size - len(b))


def patch_unitbase(data: bytearray, restore: bool, orig_bytes: bytes | None):
    off = TARGET_ENTRY * UB_SIZE
    if restore:
        if orig_bytes:
            data[off:off+UB_SIZE] = orig_bytes
        return bytes(data[off:off+UB_SIZE])  # retourne l'actuel comme sauvegarde

    saved = bytes(data[off:off+UB_SIZE])

    # Nom complet et court
    data[off+0x00:off+0x20] = encode_str(NEW_FULL_NAME,  32)
    data[off+0x20:off+0x40] = encode_str(NEW_SHORT_NAME, 32)

    # Stats : on recopie d'abord du template, puis on ajuste position/element
    tmpl_off = TEMPLATE_ENTRY * UB_SIZE
    data[off+0x40:off+0x60] = data[tmpl_off+0x40:tmpl_off+0x60]

    # Position (stats+0x15) et element (stats+0x1A)
    data[off + STATS_OFF + 0x15] = POSITION
    data[off + STATS_OFF + 0x1A] = ELEMENT

    return saved


def patch_unitstat(data: bytearray, restore: bool, orig_bytes: bytes | None):
    off = TARGET_ENTRY * US_SIZE
    if restore:
        if orig_bytes:
            data[off:off+US_SIZE] = orig_bytes
        return bytes(data[off:off+US_SIZE])

    saved = bytes(data[off:off+US_SIZE])
    tmpl_off = TEMPLATE_ENTRY * US_SIZE
    data[off:off+US_SIZE] = data[tmpl_off:tmpl_off+US_SIZE]
    return saved


def patch_usearch(data: bytearray, restore: bool, orig_bytes: bytes | None):
    off = TARGET_USEARCH * SR_SIZE
    if restore:
        if orig_bytes:
            data[off:off+SR_SIZE] = orig_bytes
        return bytes(data[off:off+SR_SIZE])

    saved = bytes(data[off:off+SR_SIZE])

    # Nom court (0x00, 16 bytes)
    data[off+0x00:off+0x10] = encode_str(NEW_SHORT_NAME, 16)
    # Nom complet (0x10, 16 bytes)
    data[off+0x10:off+0x20] = encode_str(NEW_FULL_NAME,  16)
    # Element (0x28, u16 LE)
    data[off+0x28] = ELEMENT
    data[off+0x29] = 0x00
    # PlayerID+1 (0x2A, u16 LE) — inchange, pointe deja vers 2281

    return saved


def patch_str(data: bytearray, restore: bool, orig_bytes: bytes | None):
    off = TARGET_ENTRY * STR_SIZE
    if restore:
        if orig_bytes:
            data[off:off+STR_SIZE] = orig_bytes
        return bytes(data[off:off+STR_SIZE])

    saved = bytes(data[off:off+STR_SIZE])
    data[off:off+STR_SIZE] = encode_str(NEW_DESCRIPTION, STR_SIZE)
    return saved


def main():
    restore = "--restore" in sys.argv
    backup_dir = Path("rom/extracted/.add_character_backup")

    if restore:
        if not backup_dir.exists():
            print("Pas de backup trouve — rien a restaurer.")
            return
        print("Restauration depuis backup...")
    else:
        backup_dir.mkdir(exist_ok=True)
        print(f"Ajout du personnage '{NEW_FULL_NAME}' (PlayerID {TARGET_ENTRY-1}, entry {TARGET_ENTRY})...")

    for logic_dir in DIRS:
        tag = logic_dir.parent.name  # logic ou logic01
        print(f"\n  [{tag}]")

        for fname, size, patcher in [
            ("unitbase.dat", UB_SIZE,  patch_unitbase),
            ("unitstat.dat", US_SIZE,  patch_unitstat),
            ("unitbase.STR", STR_SIZE, patch_str),
        ]:
            path = logic_dir / fname
            if not path.exists():
                print(f"    {fname}: ABSENT")
                continue
            bk_path = backup_dir / f"{tag}_{fname}"

            data = bytearray(path.read_bytes())
            if restore:
                orig = bk_path.read_bytes() if bk_path.exists() else None
                patcher(data, True, orig)
            else:
                orig = patcher(data, False, None)
                bk_path.write_bytes(orig)

            path.write_bytes(data)
            action = "restaure" if restore else "patche"
            print(f"    {fname}: {action}")

        # usearch.dat (une seule copie dans logic/fr, pas dans logic01)
        if "logic01" not in str(logic_dir):
            path = logic_dir / "usearch.dat"
            bk_path = backup_dir / f"{tag}_usearch.dat"
            if path.exists():
                data = bytearray(path.read_bytes())
                if restore:
                    orig = bk_path.read_bytes() if bk_path.exists() else None
                    patch_usearch(data, True, orig)
                else:
                    orig = patch_usearch(data, False, None)
                    bk_path.write_bytes(orig)
                path.write_bytes(data)
                action = "restaure" if restore else "patche"
                print(f"    usearch.dat: {action}")

    if restore:
        shutil.rmtree(backup_dir)
        print("\nBackup supprime. Restauration terminee.")
    else:
        print(f"\nPersonnage ajoute : '{NEW_FULL_NAME}' (MF/Feu) -> entry {TARGET_ENTRY}, usearch[{TARGET_USEARCH}]")
        print("Lance build_rom.py puis cherche dans l'index ou le systeme de recrutement.")


if __name__ == "__main__":
    main()

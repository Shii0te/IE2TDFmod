"""
TEST uniquement : ecrase temporairement l'entry de Nathan Swift (entry 2)
avec les donnees de Luca Storms pour verifier que le systeme fonctionne.

Si l'index affiche bien "Luca Storms / MF / Feu" a la place de Nathan,
le slot 2281 fonctionnera aussi quand on l'atteint en jeu.

Usage:
  python tools/test_new_char.py           -> applique (Nathan -> Luca)
  python tools/test_new_char.py --restore -> restaure Nathan
"""
import sys
from pathlib import Path

# Perso a ecraser pour le test (Axel Blaze, confirme dans l'index)
TEST_ENTRY = 10

# Donnees du nouveau perso
NEW_FULL_NAME  = "Luca Storms"
NEW_SHORT_NAME = "Luca"
NEW_DESCRIPTION = "Un milieu offensif mysterieux venu du Nord."

POSITION = 0x10   # MF
ELEMENT  = 0x03   # Feu

# Template stats (Axel Blaze, entry 10)
TEMPLATE_ENTRY = 10

UB_SIZE  = 96
US_SIZE  = 80
STR_SIZE = 128
STATS_OFF = 64

DIRS = [
    Path("rom/extracted/data/data_iz/logic/fr"),
    Path("rom/extracted/data/data_iz/logic01/fr"),
]
BACKUP_DIR = Path("rom/extracted/.test_new_char_backup")


def encode(s: str, size: int) -> bytes:
    b = s.encode('ascii', errors='replace')
    if len(b) >= size:
        b = b[:size-1]
    return b + b'\x00' * (size - len(b))


def patch(path: Path, file_type: str, restore: bool):
    if not path.exists():
        return
    tag = path.parent.parent.name
    bk = BACKUP_DIR / f"{tag}_{path.name}"

    data = bytearray(path.read_bytes())

    if restore:
        if bk.exists():
            saved = bk.read_bytes()
            if file_type == "unitbase":
                data[TEST_ENTRY*UB_SIZE:(TEST_ENTRY+1)*UB_SIZE] = saved
            elif file_type == "unitstat":
                data[TEST_ENTRY*US_SIZE:(TEST_ENTRY+1)*US_SIZE] = saved
            elif file_type == "str":
                data[TEST_ENTRY*STR_SIZE:(TEST_ENTRY+1)*STR_SIZE] = saved
            path.write_bytes(data)
            print(f"  restaure {path.name} ({tag})")
        return

    # Sauvegarde
    BACKUP_DIR.mkdir(exist_ok=True)
    if file_type == "unitbase":
        bk.write_bytes(data[TEST_ENTRY*UB_SIZE:(TEST_ENTRY+1)*UB_SIZE])
        off = TEST_ENTRY * UB_SIZE
        data[off:off+0x20] = encode(NEW_FULL_NAME, 32)
        data[off+0x20:off+0x40] = encode(NEW_SHORT_NAME, 32)
        # copie stats du template
        tmpl = TEST_ENTRY if file_type != "unitbase" else TEMPLATE_ENTRY
        tmpl_off = TEMPLATE_ENTRY * UB_SIZE
        data[off+0x40:off+0x60] = data[tmpl_off+0x40:tmpl_off+0x60]
        data[off + STATS_OFF + 0x15] = POSITION
        data[off + STATS_OFF + 0x1A] = ELEMENT
    elif file_type == "unitstat":
        bk.write_bytes(data[TEST_ENTRY*US_SIZE:(TEST_ENTRY+1)*US_SIZE])
        off = TEST_ENTRY * US_SIZE
        tmpl_off = TEMPLATE_ENTRY * US_SIZE
        data[off:off+US_SIZE] = data[tmpl_off:tmpl_off+US_SIZE]
    elif file_type == "str":
        bk.write_bytes(data[TEST_ENTRY*STR_SIZE:(TEST_ENTRY+1)*STR_SIZE])
        off = TEST_ENTRY * STR_SIZE
        data[off:off+STR_SIZE] = encode(NEW_DESCRIPTION, STR_SIZE)

    path.write_bytes(data)
    action = "patche"
    print(f"  {action} {path.name} ({tag})")


USEARCH_ENTRY = 101   # entree usearch d'Axel Blaze (PlayerID+1=10)
SR_SIZE = 56


def patch_usearch(path: Path, restore: bool):
    if not path.exists():
        return
    tag = path.parent.parent.name
    bk = BACKUP_DIR / f"{tag}_{path.name}"
    data = bytearray(path.read_bytes())
    off = USEARCH_ENTRY * SR_SIZE

    if restore:
        if bk.exists():
            data[off:off+SR_SIZE] = bk.read_bytes()
            path.write_bytes(data)
            print(f"  restaure usearch.dat ({tag})")
        return

    BACKUP_DIR.mkdir(exist_ok=True)
    bk.write_bytes(bytes(data[off:off+SR_SIZE]))
    data[off:off+0x10] = encode(NEW_SHORT_NAME, 16)
    data[off+0x10:off+0x20] = encode(NEW_FULL_NAME, 16)
    path.write_bytes(data)
    print(f"  patche usearch.dat ({tag})")


def main():
    restore = "--restore" in sys.argv
    action = "Restauration Axel Blaze" if restore else "Test : Axel -> Luca Storms"
    print(action)

    for d in DIRS:
        patch(d / "unitbase.dat", "unitbase", restore)
        patch(d / "unitstat.dat", "unitstat", restore)
        patch(d / "unitbase.STR", "str",      restore)

    # usearch.dat : une seule copie dans logic/fr/
    patch_usearch(DIRS[0] / "usearch.dat", restore)

    if restore and BACKUP_DIR.exists():
        import shutil; shutil.rmtree(BACKUP_DIR)
        print("Backup supprime.")


if __name__ == "__main__":
    main()

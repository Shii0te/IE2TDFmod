"""
Inventaire des fichiers extraits : nom, taille, type probable, magic number.
Usage: python tools/inventory.py [extracted_dir] [out_md]
Defaults: rom/extracted -> notes/fichiers.md
"""
import sys
import os
import math
import struct
from pathlib import Path
from collections import Counter


MAGIC_SIGNATURES = {
    b"NARC":           "NARC archive (Nintendo)",
    b"\x4E\x41\x52\x43": "NARC archive (Nintendo)",
    b"NCLR":           "Color palette (NCLR)",
    b"RLCN":           "Color palette (NCLR, LE)",
    b"NCGR":           "Tile graphic (NCGR)",
    b"RGCN":           "Tile graphic (NCGR, LE)",
    b"NSCR":           "Screen data (NSCR)",
    b"RCSN":           "Screen data (NSCR, LE)",
    b"NCER":           "Cell data (NCER)",
    b"RECN":           "Cell data (NCER, LE)",
    b"NANR":           "Animation (NANR)",
    b"RNAN":           "Animation (NANR, LE)",
    b"BMD0":           "3D Model (NSBMD)",
    b"BTX0":           "3D Texture (NSBTX)",
    b"BCA0":           "3D Anim (NSBCA)",
    b"BTP0":           "3D Tex Anim (NSBTP)",
    b"BTA0":           "3D Tex Anim (NSBTA)",
    b"BTM0":           "3D Mat Anim (NSBTM)",
    b"BVA0":           "3D Vis Anim (NSBVA)",
    b"SDAT":           "Sound archive (SDAT)",
    b"SSEQ":           "Sound sequence (SSEQ)",
    b"SSAR":           "Sound seq archive (SSAR)",
    b"SBNK":           "Sound bank (SBNK)",
    b"SWAR":           "Sound wave archive (SWAR)",
    b"STRM":           "Sound stream (STRM)",
    b"CGFX":           "3DS Graphic (CGFX)",
    b"DARC":           "Arc (DARC, Level-5?)",
    b"ALAR":           "Level-5 archive (ALAR)",
    b"\x10":           "LZSS compressed (type 0x10)",
    b"\x11":           "LZSS compressed (type 0x11)",
    b"PK\x03\x04":    "ZIP",
    b"\xff\xfe":       "UTF-16 LE text",
    b"\xfe\xff":       "UTF-16 BE text",
    b"\xef\xbb\xbf":  "UTF-8 BOM text",
}

EXTS = {
    ".txt": "Text",
    ".ini": "INI config",
    ".xml": "XML",
    ".bin": "Binary",
    ".nds": "NDS ROM",
}


def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    c = Counter(data)
    n = len(data)
    return -sum((v/n) * math.log2(v/n) for v in c.values())


def detect_type(path: Path) -> tuple[str, str]:
    """Returns (magic_hex, type_description)."""
    try:
        data = path.read_bytes()
    except Exception:
        return ("??", "unreadable")

    if len(data) == 0:
        return ("", "empty")

    magic4 = data[:4]
    magic3 = data[:3]
    magic1 = data[:1]

    for sig, desc in MAGIC_SIGNATURES.items():
        if magic4[:len(sig)] == sig or magic3[:len(sig)] == sig or magic1[:len(sig)] == sig:
            if len(sig) <= 4 and data[:len(sig)] == sig:
                return (magic4.hex(), desc)

    ext = path.suffix.lower()
    if ext in EXTS:
        return (magic4.hex(), EXTS[ext])

    # Heuristic: all printable ASCII?
    printable = all(32 <= b < 127 or b in (9, 10, 13) for b in data[:256])
    if printable:
        return (magic4.hex(), "Text/ASCII")

    return (magic4.hex(), "Binary (unknown)")


def walk_dir(base: Path):
    for p in sorted(base.rglob("*")):
        if p.is_file():
            yield p


def main():
    extracted = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("rom/extracted")
    out_md    = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("notes/fichiers.md")

    rows = []
    ext_counter: Counter = Counter()
    type_counter: Counter = Counter()

    for p in walk_dir(extracted):
        rel = p.relative_to(extracted)
        size = p.stat().st_size
        try:
            data = p.read_bytes()
            entropy = shannon_entropy(data)
        except Exception:
            entropy = -1.0

        magic, ftype = detect_type(p)
        ext_counter[p.suffix.lower()] += 1
        type_counter[ftype] += 1

        entropy_s = f"{entropy:.2f}" if entropy >= 0 else "??"
        rows.append((str(rel).replace("\\", "/"), size, entropy_s, magic, ftype))

    # Write markdown
    lines = [
        "# Inventaire des fichiers extraits",
        "",
        f"ROM : `rom/original/jeu.nds` — **{len(rows)} fichiers**",
        "",
        "## Résumé par type",
        "",
        "| Type | Nombre |",
        "|------|--------|",
    ]
    for t, n in type_counter.most_common():
        lines.append(f"| {t} | {n} |")

    lines += [
        "",
        "## Résumé par extension",
        "",
        "| Extension | Nombre |",
        "|-----------|--------|",
    ]
    for e, n in ext_counter.most_common():
        lines.append(f"| {e or '(aucune)'} | {n} |")

    lines += [
        "",
        "## Liste complète",
        "",
        "| Chemin | Taille (oct.) | Entropie | Magic (hex) | Type probable |",
        "|--------|--------------|---------|-------------|---------------|",
    ]
    for rel, size, ent, magic, ftype in rows:
        lines.append(f"| `{rel}` | {size:,} | {ent} | `{magic}` | {ftype} |")

    out_md.write_text("\n".join(lines), encoding="utf-8")
    print(f"Inventaire écrit dans {out_md} ({len(rows)} entrées)")

    # Print summary to console
    print("\nTop types:")
    for t, n in type_counter.most_common(15):
        print(f"  {n:4d}  {t}")
    print("\nTop extensions:")
    for e, n in ext_counter.most_common(15):
        print(f"  {n:4d}  {e or '(aucune)'}")


if __name__ == "__main__":
    main()

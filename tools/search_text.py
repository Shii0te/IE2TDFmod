"""
Cherche une chaîne dans tous les fichiers extraits.
Gère : ASCII, Shift-JIS, UTF-16 LE/BE, et décompression LZSS NDS (type 0x10).
Usage: python tools/search_text.py <terme> [<extracted_dir>]
"""
import sys
import os
import struct
from pathlib import Path


# ---------------------------------------------------------------------------
# LZSS NDS (type 0x10) décompression
# ---------------------------------------------------------------------------

def lzss_decompress(data: bytes) -> bytes | None:
    """
    Décompresse un bloc LZSS NDS (header 0x10).
    Retourne None si le magic ne correspond pas.
    """
    if len(data) < 4 or data[0] != 0x10:
        return None
    decompressed_size = struct.unpack_from("<I", data, 0)[0] >> 8
    if decompressed_size == 0 or decompressed_size > 8 * 1024 * 1024:
        return None

    out = bytearray()
    pos = 4  # skip 4-byte header
    try:
        while len(out) < decompressed_size and pos < len(data):
            flags = data[pos]; pos += 1
            for bit in range(7, -1, -1):
                if len(out) >= decompressed_size:
                    break
                if pos >= len(data):
                    break
                if (flags >> bit) & 1:
                    # Back-reference
                    b1 = data[pos]; pos += 1
                    b2 = data[pos]; pos += 1
                    length = ((b1 >> 4) & 0xF) + 3
                    offset = (((b1 & 0xF) << 8) | b2) + 1
                    for _ in range(length):
                        out.append(out[-offset] if offset <= len(out) else 0)
                else:
                    out.append(data[pos]); pos += 1
    except IndexError:
        pass  # partial decompression is still searchable
    return bytes(out)


# ---------------------------------------------------------------------------
# Recherche dans des données brutes
# ---------------------------------------------------------------------------

def search_in_bytes(data: bytes, term_lower: str) -> list[tuple[str, int]]:
    """
    Retourne une liste de (encoding, offset) pour chaque occurrence du terme.
    term_lower doit être en minuscules.
    """
    hits = []

    # ASCII / Latin-1
    needle_ascii = term_lower.encode("latin-1")
    i = 0
    while True:
        idx = data.lower().find(needle_ascii, i)
        if idx == -1:
            break
        hits.append(("ASCII", idx))
        i = idx + 1

    # Shift-JIS
    try:
        needle_sjis = term_lower.encode("shift_jis")
        sjis_text = b""
        # decode entire file as shift-jis then search
        decoded = data.decode("shift_jis", errors="replace").lower().encode("shift_jis", errors="replace")
        i = 0
        while True:
            idx = decoded.find(needle_sjis, i)
            if idx == -1:
                break
            hits.append(("Shift-JIS", idx))
            i = idx + 1
    except Exception:
        pass

    # UTF-16 LE
    needle_u16le = term_lower.encode("utf-16-le")
    i = 0
    while True:
        idx = data.lower().find(needle_u16le, i)
        if idx == -1:
            break
        hits.append(("UTF-16 LE", idx))
        i = idx + 1

    # UTF-16 BE
    needle_u16be = term_lower.encode("utf-16-be")
    i = 0
    while True:
        idx = data.lower().find(needle_u16be, i)
        if idx == -1:
            break
        hits.append(("UTF-16 BE", idx))
        i = idx + 1

    # Deduplicate (same offset, different encodings)
    seen_offsets = set()
    unique = []
    for enc, off in hits:
        key = (off, enc)
        if key not in seen_offsets:
            seen_offsets.add(key)
            unique.append((enc, off))
    return unique


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if len(sys.argv) < 2:
        print("Usage: python tools/search_text.py <term> [extracted_dir]")
        sys.exit(1)

    term = sys.argv[1]
    term_lower = term.lower()
    extracted = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("rom/extracted")

    print(f"Recherche : '{term}' (insensible à la casse)")
    print(f"Dossier   : {extracted}")
    print()

    results = []  # (file, encoding, offset, context, compressed)

    for path in sorted(extracted.rglob("*")):
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except Exception:
            continue

        rel = str(path.relative_to(extracted)).replace("\\", "/")

        # Try raw first
        hits = search_in_bytes(raw, term_lower)
        for enc, off in hits:
            ctx_start = max(0, off - 8)
            ctx = raw[ctx_start:off + len(term) + 8]
            ctx_str = ctx.decode("ascii", errors="replace").replace("\x00", "·")
            results.append((rel, enc, off, ctx_str, False))

        # Try LZSS-decompressed
        if raw and raw[0] == 0x10:
            try:
                decompressed = lzss_decompress(raw)
                if decompressed:
                    d_hits = search_in_bytes(decompressed, term_lower)
                    for enc, off in d_hits:
                        ctx_start = max(0, off - 8)
                        ctx = decompressed[ctx_start:off + len(term) + 8]
                        ctx_str = ctx.decode("ascii", errors="replace").replace("\x00", "·")
                        results.append((rel, enc, off, ctx_str, True))
            except Exception:
                pass

    out_file = f"search_{term.replace(' ', '_')}.txt"

    if not results:
        msg = f"Aucun résultat pour '{term}'."
        print(msg)
        return

    files_with_hits = sorted({r[0] for r in results})
    lines_out = [f"Recherche : '{term}'  —  {len(results)} occurrence(s)\n"]
    current_file = None
    for rel, enc, off, ctx, compressed in results:
        if rel != current_file:
            current_file = rel
            c_tag = " [LZSS]" if compressed else ""
            lines_out.append(f"\n  {rel}{c_tag}")
        safe_ctx = "".join(c if 32 <= ord(c) < 127 else "." for c in ctx)
        lines_out.append(f"    0x{off:06X}  [{enc}]  ...{safe_ctx}...")

    lines_out.append(f"\nFichiers ({len(files_with_hits)}):")
    for f in files_with_hits:
        lines_out.append(f"  {f}")

    with open(out_file, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines_out))

    print(f"{len(results)} occurrence(s) dans {len(files_with_hits)} fichier(s). Résultats -> {out_file}")
    print(f"\nFichiers avec '{term}':")
    for f in files_with_hits:
        print(f"  {f}")


if __name__ == "__main__":
    main()

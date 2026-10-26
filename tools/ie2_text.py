"""Encodage / decodage des textes du jeu (ASCII + accents francais sur des octets speciaux)."""

IE2_DECODE_MAP = {
    0xB1: "à", 0xB3: "â", 0xB6: "œ", 0xB8: "ç", 0xB9: "è", 0xBA: "é", 0xBB: "ê",
    0xBC: "ë", 0xBF: "î", 0xC0: "ï", 0xC5: "ô", 0xC9: "ù", 0xCB: "û", 0xD7: "Ç",
}
IE2_ENCODE_MAP = {ch: b for b, ch in IE2_DECODE_MAP.items()}
# Majuscules accentuees : repli sur la lettre sans accent.
_FALLBACK = {"À": "A", "Â": "A", "É": "E", "È": "E", "Ê": "E", "Ë": "E", "Î": "I", "Ï": "I",
             "Ô": "O", "Ù": "U", "Û": "U", "Œ": "OE", "ä": "a", "ö": "o", "ü": "u"}


def encode_ie2_text(text: str, max_len: int | None = None) -> bytes:
    out = bytearray()
    for ch in text:
        ch = _FALLBACK.get(ch, ch)
        for c in ch:
            if c in IE2_ENCODE_MAP:
                out.append(IE2_ENCODE_MAP[c])
            elif 0x20 <= ord(c) <= 0x7E:
                out.append(ord(c))
    return bytes(out[:max_len] if max_len else out)


def decode_ie2_text(raw: bytes) -> str:
    raw = raw.split(b"\0")[0].replace(b"\x81i", b"(").replace(b"\x81j", b")")
    out, i = [], 0
    while i < len(raw):
        b = raw[i]
        if b in IE2_DECODE_MAP:
            out.append(IE2_DECODE_MAP[b])
        elif 0x20 <= b <= 0x7E or b == 0x0A:
            out.append(chr(b))
        elif 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC:
            i += 1
        i += 1
    return "".join(out).strip()


def encode_field_text(text: str) -> bytes:
    """Champ de fiche : aucun caractère perdu silencieusement."""
    out=bytearray()
    punctuation={'’':"'",'‘':"'",'–':'-','—':'-','…':'...','\u00a0':' '}
    for original in text:
        replacement=punctuation.get(original,_FALLBACK.get(original,original))
        for char in replacement:
            if char in IE2_ENCODE_MAP:out.append(IE2_ENCODE_MAP[char])
            elif 0x20<=ord(char)<=0x7e or char=='\n':out.append(ord(char))
            else:raise ValueError(f"Le caractère {original!r} n’est pas pris en charge par le jeu. Remplace-le dans le texte du joueur.")
    return bytes(out)

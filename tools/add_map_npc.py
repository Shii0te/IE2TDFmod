"""Ajoute un PNJ existant dans la rue, avec un dialogue optionnel.

python tools/add_map_npc.py [--character 1751] [--x 3.5] [--y 0] [--z 10]
    [--direction 180] [--instance 0] [--dialogue "Texte\\nDeuxieme ligne"]

Agent gare 1 = identifiant personnage 1751 (sprite 706). Sans --dialogue, son
dialogue existant est conserve. Avec --dialogue, une variante d'interaction
distincte est creee afin de ne pas modifier ses repliques ailleurs dans le jeu.
Ajoute le script NPCSet 25022700; initialisation 25042700 conservee.
La premiere version (creation dans INIT) bloque en jeu, ne plus l'utiliser.
"""
import argparse
import math
import struct
from pathlib import Path

import ndspy.rom
import ndspy.lz10

from fix_test_minimap import EVE, EVET, INIT, block, records, mapmod


GAME_CHARS = {
    "é": 0xBA, "è": 0xB9, "ç": 0xB8, "à": 0xB1,
    "ê": 0xBB, "î": 0xBF, "ô": 0xC5, "Ç": 0xD7,
}


def encode_game_text(text):
    """Encode le texte français du jeu; un retour reel devient les deux octets \\n."""
    out = bytearray()
    for char in text:
        if char == "\n":
            out.extend(b"\\n")
        elif char in GAME_CHARS:
            out.append(GAME_CHARS[char])
        elif " " <= char <= "~":
            out.append(ord(char))
        else:
            raise ValueError(f"Caractere non supporte dans le dialogue : {char!r}")
    return bytes(out)


def custom_dialogue_block(original, text):
    """Remplace chaque replique de type 1, pour toutes les phases de l'histoire."""
    text = text.replace("\\n", "\n")
    lines = text.splitlines()
    if not text or len(lines) > 3 or any(len(line) > 44 for line in lines):
        raise ValueError("Dialogue attendu : 1 a 3 lignes de 44 caracteres maximum")
    encoded = encode_game_text(text) + b"\0"
    encoded += bytes((-len(encoded)) % 4)
    out = bytearray(4)
    offset = 4
    replaced = 0
    while offset + 8 <= len(original):
        rid, kind, size, number = struct.unpack_from("<HHHH", original, offset)
        if size < 8 or offset + size > len(original):
            raise ValueError("Bloc EVET de modele invalide")
        body = original[offset + 8:offset + size]
        if kind == 1:
            body = encoded
            replaced += 1
        out.extend(struct.pack("<HHHH", rid, kind, 8 + len(body), number))
        out.extend(body)
        offset += size
    if offset != len(original) or not replaced:
        raise ValueError("Aucune replique modifiable dans le dialogue modele")
    struct.pack_into("<I", out, 0, len(out) - 4)
    return bytes(out), replaced


def command(rid, opcode, types, values, size=None):
    """Un argument = un mot, un type de 4 bits; types groupes par huit."""
    n = len(values)
    if len(types) != n:
        raise ValueError("Nombre de types incorrect")
    nt = (n + 7) // 8
    minimum = 8 + 4 * nt + 4 * n
    size = minimum if size is None else size
    if size < minimum or size % 4:
        raise ValueError("Taille d'enregistrement incorrecte")
    out = bytearray(size)
    struct.pack_into("<HHHBB", out, 0, rid, size, opcode, n, 1)
    for i, typ in enumerate(types):
        wordoff = 8 + 4 * (i // 8)
        word = struct.unpack_from("<I", out, wordoff)[0]
        struct.pack_into("<I", out, wordoff, word | typ << ((i % 8) * 4))
    for i, val in enumerate(values):
        struct.pack_into("<i", out, 8 + 4 * nt + 4 * i, val)
    return bytes(out)


def build_npc_script(template, character, instance, xyz, direction):
    """Reprend un NPCSet existant, avec seulement la portee racine et un PNJ."""
    if character <= 0 or instance < 0:
        raise ValueError("Identifiant de personnage/instance invalide")
    if not all(math.isfinite(v) for v in (*xyz, direction)):
        raise ValueError("Position et orientation doivent etre finies")
    out = bytearray(template)
    expected = {1: 0x3001, 2: 0x6001, 8: 0x3058, 9: 0x305A, 10: 0x305C, 39: 0x6002}
    seen = set()
    for rid, off, size, op in records(template):
        if rid in expected:
            if op != expected[rid]:
                raise ValueError("Modele NPCSet inattendu")
            seen.add(rid)
        if rid in (1, 2, 39):
            continue
        if rid == 8:
            rec = command(rid, 0x3058, [1, 1], [character, instance], size=size)
        elif rid == 9:
            rec = command(rid, 0x305A, [1, 1, 2, 2, 2],
                          [character, instance, *(round(v * 4096) for v in xyz)], size=size)
        elif rid == 10:
            rec = command(rid, 0x305C, [1, 1, 2],
                          [character, instance, round(direction * 4096)], size=size)
        else:
            rec = command(rid, 0x3070, [], [], size=size)
        out[off:off + size] = rec
    if seen != set(expected):
        raise ValueError("Modele NPCSet incomplet")
    return bytes(out)


def add_archive_block(rom, base, key, data):
    hdr = bytearray(rom.getFileByName(base + ".pkh"))
    body = bytearray(rom.getFileByName(base + ".pkb"))
    entries = mapmod.read_entries(hdr)
    if any(k == key for k, _, _ in entries):
        raise ValueError(f"Cle {key} deja presente dans {base}")
    raw = bytes(ndspy.lz10.compress(data))
    assert bytes(ndspy.lz10.decompress(raw)) == data
    off = (len(body) + 15) & ~15
    body.extend(bytes(off - len(body)))
    body.extend(raw)
    entries.append((key, off, len(raw)))
    entries.sort()
    out = bytearray(hdr[:0x30])
    out.extend(b"".join(struct.pack("<III", *entry) for entry in entries))
    out.extend(bytes([255]) * 4)
    out.extend(bytes([255]) * ((-len(out)) % 16))
    struct.pack_into("<I", out, 0x10, len(out))
    struct.pack_into("<H", out, 0x16, len(entries))
    rom.setFileByName(base + ".pkh", out)
    rom.setFileByName(base + ".pkb", body)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("rom/build/test_ma_map_minimap_v2.nds"))
    p.add_argument("--output", type=Path, default=Path("rom/build/test_ma_map_pnj_v2.nds"))
    p.add_argument("--character", type=int, default=1751)
    p.add_argument("--instance", type=int, default=0)
    p.add_argument("--x", type=float, default=3.5)
    p.add_argument("--y", type=float, default=0)
    p.add_argument("--z", type=float, default=10)
    p.add_argument("--direction", type=float, default=180)
    p.add_argument("--dialogue", help="Dialogue personnalise (utiliser \\n entre les lignes)")
    p.add_argument("--dialogue-variant", type=int, default=1,
                   help="Variante distincte utilisee avec --dialogue (defaut: 1)")
    args = p.parse_args()
    if args.input.resolve() == args.output.resolve():
        p.error("La sortie doit etre distincte de la ROM source")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    units = rom.getFileByName("data_iz/logic/fr/unitbase.dat")
    unit = next((units[o:o + 96] for o in range(0, len(units), 96)
                 if struct.unpack_from("<H", units, o + 0x42)[0] == args.character), None)
    if unit is None:
        p.error("Personnage absent de unitbase.dat")
    original_init = block(rom, EVE, INIT)
    if any(op != 0x3070 for rid, _, _, op in records(original_init) if 49 <= rid <= 55):
        p.error("Partir de la v2 fonctionnelle, pas de la ROM PNJ qui bloque")
    index = rom.getFileByName("data_iz/logic/mapidx.dat")
    area = next(struct.unpack_from("<H", index, o + 8)[0]
                for o in range(0, len(index), 12) if index[o:o + 7] == b"mr99i03")
    npc_key = 25020000 + area
    template = block(rom, EVE, 25021550)
    instance = args.dialogue_variant if args.dialogue is not None else args.instance
    if not 0 <= instance <= 99:
        p.error("La variante/instance doit etre comprise entre 0 et 99")
    updated = build_npc_script(template, args.character, instance,
                                (args.x, args.y, args.z), args.direction)
    add_archive_block(rom, EVE, npc_key, updated)
    add_archive_block(rom, EVET, npc_key, bytes(4))
    if args.dialogue is not None:
        source_key = 26000000 + args.character
        dialogue_key = source_key + 10000 * instance
        if dialogue_key == source_key:
            p.error("Choisir une variante non nulle pour conserver le dialogue original")
        try:
            source_eve = block(rom, EVE, source_key)
            source_evet = block(rom, EVET, source_key)
        except StopIteration:
            p.error(f"Le personnage {args.character} n'a pas de dialogue modele {source_key}")
        custom_evet, replaced = custom_dialogue_block(source_evet, args.dialogue)
        add_archive_block(rom, EVE, dialogue_key, source_eve)
        add_archive_block(rom, EVET, dialogue_key, custom_evet)
        assert block(rom, EVET, dialogue_key) == custom_evet
    assert block(rom, EVE, npc_key) == updated
    assert block(rom, EVE, INIT) == original_init
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"NPCSet : {npc_key} ; initialisation du decor inchangee")
    print(f"Personnage {args.character} : {bytes(unit[:32]).split(bytes([0]))[0]!r}")
    print(f"Position DS : {args.x}, {args.y}, {args.z}; angle : {args.direction}")
    if args.dialogue is not None:
        print(f"Dialogue : variante {instance}, cle {dialogue_key}, {replaced} repliques remplacees")
    print("Apparition et interaction a confirmer en jeu apres reentree dans la rue.")


if __name__ == "__main__":
    main()

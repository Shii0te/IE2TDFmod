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


SPEAKERS = ("npc", "mark", "team1", "team2", "team3")


def build_dialogue_scripts(bubbles):
    """Dialogue a plusieurs bulles : renvoie (eve, evet) d'un script d'interaction, sur le modele du dialogue de Nathan
    (26000002) et des scenes du jeu.

    bubbles : [(locuteur, texte)], locuteur = "npc" (le PNJ), "mark" ou "team1".."team3" (equipiers de l'equipe, avec leur
    portrait et leur nom). Chaque bulle = trois commandes : 0x301a (ouvre la bulle), 0x4015 (le PNJ parle) ou
    0x4045(n) (le membre n de l'equipe parle), puis 0x301d (affiche le texte). 0x301e ferme le tout."""
    if not 1 <= len(bubbles) <= 12:
        raise ValueError("1 a 12 bulles de dialogue")
    n = len(bubbles)
    end = 4 + 3 * n
    recs = [command(1, 0x3001, [1, 1], [1, 8192]), command(2, 0x6001, [1, 1], [0, end])]
    texts = []
    for i, (who, text) in enumerate(bubbles):
        if who not in SPEAKERS:
            raise ValueError(f"locuteur inconnu : {who}")
        lines = text.replace("\\n", "\n").splitlines()
        if not text.strip() or len(lines) > 3 or any(len(line) > 44 for line in lines):
            raise ValueError(f"Bulle {i + 1} : 1 a 3 lignes de 44 caracteres maximum")
        r = 3 + 3 * i
        recs.append(command(r, 0x301A, [1, 4, 1, 1], [1, r + 1, 0, 1 if who == "npc" else 2]))
        recs.append(command(r + 1, 0x4015, [], []) if who == "npc"
                    else command(r + 1, 0x4045, [1], [SPEAKERS.index(who) - 1]))
        recs.append(command(r + 2, 0x301D, [3], [i]))
        body = encode_game_text("\n".join(lines)) + b"\0"
        body += bytes((-len(body)) % 4)
        texts.append(struct.pack("<HHHH", r + 2, 1, 8 + len(body), i + 1) + body)
    recs.append(command(3 + 3 * n, 0x301E, [], []))
    recs.append(command(end, 0x6002, [1, 1], [0, 2]))
    body = b"".join(recs)
    payload = b"".join(texts)
    eve_len = 0x20 + len(body)
    header = bytearray(0x20)
    header[0:4] = b"SSD\0"
    struct.pack_into("<HHIHHII", header, 4, 1, 3, eve_len + len(payload), len(recs), len(texts), len(body), len(payload))
    eve = bytes(header) + body
    evet = struct.pack("<I", len(payload)) + payload
    return eve, evet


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


# Le format accepte davantage d'entrees, mais le moteur ne charge que les
# 20 premieres. Confirme en jeu avec 24 entrees et un second test en ordre inverse.
MAX_NPCS = 20


def read_existing_npcs(script: bytes) -> list[tuple[int, int, tuple[float, float, float], float]]:
    """Extrait les PNJ d'un script NPCSet : chaque PNJ = un triplet 0x3058 (apparition), 0x305a (position),
    0x305c (direction) consecutifs. Valable pour nos scripts comme pour ceux du jeu (toutes sections confondues)."""
    recs = [(rid, op, script[off:off + size]) for rid, off, size, op in records(script)]
    npcs = []
    for i in range(len(recs) - 2):
        if (recs[i][1], recs[i + 1][1], recs[i + 2][1]) != (0x3058, 0x305A, 0x305C):
            continue
        char_id, inst = struct.unpack_from("<ii", recs[i][2], 12)
        _, _, x_fx, y_fx, z_fx = struct.unpack_from("<iiiii", recs[i + 1][2], 12)
        _, _, d_fx = struct.unpack_from("<iii", recs[i + 2][2], 12)
        npcs.append((char_id, inst, (x_fx / 4096.0, y_fx / 4096.0, z_fx / 4096.0), d_fx / 4096.0))
    return npcs


def build_multi_npc_script(template, npc_list):
    """Construit un script NPCSet de 0 a MAX_NPCS PNJ : l'en-tete (records 1 a 7) du modele, puis un triplet par PNJ,
    puis la fermeture de la boucle. Les sauts des records 2 et 7 visent les numeros de record de fin."""
    n = len(npc_list)
    if not 0 <= n <= MAX_NPCS:
        raise ValueError(f"Nombre de PNJ supportes : 0 a {MAX_NPCS} (recu : {n})")
    head = {rid: (off, size, op) for rid, off, size, op in records(template) if rid <= 7}
    if {rid: op for rid, (_, _, op) in head.items()} != {
            1: 0x3001, 2: 0x6001, 3: 0x6008, 4: 0x700F, 5: 0x7006, 6: 0x7005, 7: 0x6001}:
        raise ValueError("Modele NPCSet inattendu")
    loop_end, script_end = 8 + 3 * n, 9 + 3 * n
    recs = []
    for rid in range(1, 8):
        off, size, _ = head[rid]
        rec = bytearray(template[off:off + size])
        if rid == 2:
            struct.pack_into("<i", rec, size - 4, script_end)
        elif rid == 7:
            struct.pack_into("<i", rec, size - 4, loop_end)
        recs.append(bytes(rec))
    for idx, (character, instance, xyz, direction) in enumerate(npc_list):
        if character <= 0 or instance < 0:
            raise ValueError("Identifiant de personnage/instance invalide")
        if not all(math.isfinite(v) for v in (*xyz, direction)):
            raise ValueError("Position et orientation doivent etre finies")
        r = 8 + 3 * idx
        recs.append(command(r, 0x3058, [1, 1], [character, instance]))
        recs.append(command(r + 1, 0x305A, [1, 1, 2, 2, 2], [character, instance, *(round(v * 4096) for v in xyz)]))
        recs.append(command(r + 2, 0x305C, [1, 1, 2], [character, instance, round(direction * 4096)]))
    recs.append(command(loop_end, 0x6002, [1, 1], [1, 7]))
    recs.append(command(script_end, 0x6002, [1, 1], [0, 2]))
    body = b"".join(recs)
    header = bytearray(template[:0x20])
    struct.pack_into("<I", header, 8, 0x20 + len(body))
    struct.pack_into("<H", header, 12, len(recs))
    struct.pack_into("<I", header, 16, len(body))
    return bytes(header) + body


def build_npc_script(template, character, instance, xyz, direction):
    """Reprend un NPCSet existant, avec seulement la portee racine et un PNJ."""
    return build_multi_npc_script(template, [(character, instance, xyz, direction)])


def set_or_add_archive_block(rom, base, key, data):
    """Ajoute ou remplace le bloc `key` dans l'archive `base` (.pkh/.pkb)."""
    hdr = bytearray(rom.getFileByName(base + ".pkh"))
    body = bytearray(rom.getFileByName(base + ".pkb"))
    entries = mapmod.read_entries(hdr)
    if any(k == key for k, _, _ in entries):
        from fix_test_minimap import replace
        replace(rom, base, key, data)
        return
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


def ensure_base_dialogue(rom, character, eve_data, evet_data):
    """Un personnage CREE n'a aucun dialogue de base (26000000 + id) : on lui en donne un, pour que le jeu le
    reconnaisse comme un PNJ qui parle (les personnages d'origine gardent le leur)."""
    key = 26000000 + character
    try:
        block(rom, EVE, key)
    except StopIteration:
        set_or_add_archive_block(rom, EVE, key, eve_data)
        set_or_add_archive_block(rom, EVET, key, evet_data)


def add_archive_block(rom, base, key, data):
    set_or_add_archive_block(rom, base, key, data)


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
    p.add_argument("--dialogue-json", type=Path,
                   help="Dialogue a plusieurs bulles : JSON [{\"who\": \"npc|mark|team1..3\", \"text\": \"...\"}, ...]")
    p.add_argument("--dialogue-variant", type=int, default=1,
                   help="Variante distincte utilisee avec --dialogue (defaut: 1)")
    p.add_argument("--map", default="mr99i04",
                   help="Nom de la map cible (ex: mr99i04, mr99i03)")
    p.add_argument("--replace-all", action="store_true",
                   help="Remplacer tous les PNJ de la map au lieu d'ajouter a la suite")
    args = p.parse_args()
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    units = rom.getFileByName("data_iz/logic/fr/unitbase.dat")
    unit = next((units[o:o + 96] for o in range(0, len(units), 96)
                 if struct.unpack_from("<H", units, o + 0x42)[0] == args.character), None)
    if unit is None:
        p.error("Personnage absent de unitbase.dat")
    index = rom.getFileByName("data_iz/logic/mapidx.dat")
    map_bytes = args.map.encode().ljust(8, b"\0")
    area = next((struct.unpack_from("<H", index, o + 8)[0]
                 for o in range(0, len(index), 12) if index[o:o + 8] == map_bytes), None)
    if area is None:
        # Fallback : chercher mr99i04 puis mr99i03
        for fb in (b"mr99i04\0", b"mr99i03\0"):
            area = next((struct.unpack_from("<H", index, o + 8)[0]
                         for o in range(0, len(index), 12) if index[o:o + 8] == fb), None)
            if area is not None:
                args.map = fb.rstrip(b"\0").decode()
                break
    if area is None:
        p.error(f"Map {args.map} absente de mapidx.dat")
    init_key = 25040000 + area
    npc_key = 25020000 + area
    template = block(rom, EVE, 25021550)
    has_dialogue = args.dialogue is not None or args.dialogue_json is not None
    instance = args.dialogue_variant if has_dialogue else args.instance
    if not 0 <= instance <= 99:
        p.error("La variante/instance doit etre comprise entre 0 et 99")

    existing_npcs = []
    if not args.replace_all:
        try:
            existing_script = block(rom, EVE, npc_key)
            existing_npcs = read_existing_npcs(existing_script)
        except StopIteration:
            existing_npcs = []

    # Si meme personnage + meme instance existe deja, on met a jour sa position, sinon on l'ajoute
    new_entry = (args.character, instance, (args.x, args.y, args.z), args.direction)
    updated_list = [e for e in existing_npcs if not (e[0] == args.character and e[1] == instance)]
    updated_list.append(new_entry)

    updated = build_multi_npc_script(template, updated_list)
    set_or_add_archive_block(rom, EVE, npc_key, updated)
    set_or_add_archive_block(rom, EVET, npc_key, bytes(4))
    if args.dialogue_json is not None:
        import json
        bubbles = [(b["who"], b["text"]) for b in json.loads(args.dialogue_json.read_text(encoding="utf-8"))]
        dialogue_key = 26000000 + args.character + 10000 * instance
        eve_dlg, evet_dlg = build_dialogue_scripts(bubbles)
        set_or_add_archive_block(rom, EVE, dialogue_key, eve_dlg)
        set_or_add_archive_block(rom, EVET, dialogue_key, evet_dlg)
        assert block(rom, EVET, dialogue_key) == evet_dlg
        ensure_base_dialogue(rom, args.character, eve_dlg, evet_dlg)
        replaced = len(bubbles)
        args.dialogue = ""                                  # pour l'affichage final
    elif args.dialogue is not None:
        source_key = 26000000 + args.character
        dialogue_key = source_key + 10000 * instance
        if dialogue_key == source_key:
            p.error("Choisir une variante non nulle pour conserver le dialogue original")
        try:
            source_eve = block(rom, EVE, source_key)
            source_evet = block(rom, EVET, source_key)
        except StopIteration:
            # Utiliser le bloc de dialogue simple de Nathan (26000002) comme modele universel
            source_eve = block(rom, EVE, 26000002)
            source_evet = block(rom, EVET, 26000002)
        custom_evet, replaced = custom_dialogue_block(source_evet, args.dialogue)
        set_or_add_archive_block(rom, EVE, dialogue_key, source_eve)
        set_or_add_archive_block(rom, EVET, dialogue_key, custom_evet)
        assert block(rom, EVET, dialogue_key) == custom_evet
        ensure_base_dialogue(rom, args.character, source_eve, custom_evet)
    assert block(rom, EVE, npc_key) == updated
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    print(f"Map : {args.map} (A={area}) ; NPCSet : {npc_key} ({len(updated_list)}/{MAX_NPCS} PNJ actifs)")
    print(f"Personnage {args.character} : {bytes(unit[:32]).split(bytes([0]))[0]!r}")
    print(f"Position DS : {args.x}, {args.y}, {args.z}; angle : {args.direction}")
    if args.dialogue is not None:
        print(f"Dialogue : variante {instance}, cle {dialogue_key}, {replaced} repliques remplacees")
    print("Apparition et interaction a confirmer en jeu apres reentree dans la rue.")


if __name__ == "__main__":
    main()


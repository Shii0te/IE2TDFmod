"""
Ajoute un nouveau personnage dans un slot libre (ID = 0) et le rend recrutable.

ROM (rom/extracted) :
  unitbase.dat[NEW_INDEX]  : nom + bloc stats du template, ID (+0x42) = NEW_ID
  unitno.dat[NEW_INDEX]    : NEW_ID (table index -> ID, u16)
  uschool.dat[NEW_INDEX]   : ecole du template (1 octet)
  evet/eve .pkh+.pkb       : blocs texte + script du template copies sous la cle du nouveau joueur
  team.pkb                 : le nouveau joueur est ajoute dans un emplacement vide de l'equipe de defi du template
                             (le jeu prend les joueurs du defi dans l'equipe 101-270 qui contient le joueur recrute)
  unitstat.dat[NEW_INDEX]  : stats du template (logic/fr et logic01/fr)
  unitbase.STR[NEW_INDEX]  : description
  usearch.dat[USEARCH_SLOT]: entree de recherche reutilisee, pointe vers NEW_ID, puis deplacee a sa place alphabetique
Save (copie) :
  bit A (0x0600) de NEW_INDEX a 1 + CRC recalcules -> SAVE_OUT

Usage:
  python tools/add_character.py           -> applique ; le joueur rejoint l'equipe de defi du template (confirme en jeu)
  python tools/add_character.py --team=N  -> experimental : nouvelle equipe sous la cle N (271 = defi lance mais
                                             le joueur n'y figure pas ; 619/700 = match au lieu d'un defi)
  python tools/add_character.py --restore -> remet les fichiers touches comme dans la ROM originale
"""
import struct
import sys
from pathlib import Path

import ndspy.lz10
import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from patch_save_flags import SRC as SAVE_SRC, TABLES, crc_ok, fix_crcs

NEW_FULL_NAME = "Luca Storms"
NEW_SHORT_NAME = "Luca"
NEW_DESCRIPTION = "Un milieu offensif mysterieux\nvenu du Nord."
ELEMENT = 0x03          # 01=Vent 03=Feu 04=Terre (unitbase +0x5A / usearch +0x28)

# Repliques du recrutement, par numero de message du bloc evet du template (voir tools/evet_dump.py).
# 4 = premiere rencontre, 5 = proposition du defi, 6 = accepte, 7 = refuse, 8-9 = on revient le voir,
# 10 = defi gagne (il rejoint), 11 = defi perdu. 12-21 = Hillman (lieu inchange : balancoire, quartier residentiel).
# Max ~44 caracteres par ligne, 3 lignes ; "\n" = retour a la ligne.
NEW_TEXTS = {
    4: "Hein? Vous me cherchiez? On m'appelle\nLuca. Je viens du Nord.",
    5: "Rejoindre votre équipe? D'accord, mais\nprouvez-moi d'abord que votre feu est\naussi ardent que le mien!",
    6: "Parfait! Que la tempête commence!",
    7: "Dommage... Revenez quand vous serez prêts\nà affronter la tempête du Nord.",
    8: "Vous revoilà? Vous voulez toujours que\nje rejoigne votre équipe?",
    9: "Très bien. Montrez-moi encore une fois\nce que vous avez dans le ventre!",
    10: "Quelle intensité! Votre flamme m'a\nconvaincu. Je rejoins votre équipe!",
    11: "Votre feu n'est pas encore assez ardent...\nRevenez quand vous serez plus forts!",
}

# Stats (unitstat.dat) : (valeur de depart, valeur max, courbe). Ordre des champs confirme en jeu.
# Valeur affichee ~ depart + (max - depart) * f(niveau) ; f ~ 0.11 au niv 10, 0.16 au niv 13, 0.20 au niv 16.
# Courbes observees : 1, 2 (progresse plus vite au debut ?), 4 (plus lentement ?).
STAT_ORDER = ["Frappe", "Puissance", "Defense", "Precision", "Vitesse", "Hargne", "Endurance"]
NEW_PE = (50, 190, 1)
NEW_PT = (55, 150, 1)
NEW_STATS = {           # profil milieu offensif Feu
    "Frappe":    (13, 72, 1),
    "Puissance": (12, 60, 2),
    "Defense":   (9, 48, 4),
    "Precision": (15, 74, 2),
    "Vitesse":   (14, 70, 1),
    "Hargne":    (12, 64, 1),
    "Endurance": (12, 62, 2),
}

# Techniques (unitstat +0x2C) : (ID command.dat, niveau d'apprentissage), triees par niveau ; niveau 1 = connue au recrutement.
# Voir tools/commands_dump.py. Choisies par l'utilisateur (milieu Feu).
NEW_MOVES = [
    (107, 1),    # Charge enflammee (ATT, Feu)
    (385, 1),    # Tacle incendiaire (DEF, Feu)
    (143, 9),    # Tornade de feu (TIR, Feu) : niveau 9 = juste apres le niveau de recrutement (8)
    (323, 9),    # Course tempete (ATT, Feu)
]

TEMPLATE_INDEX = 912    # Olly Gammy : MF recrutable, apparence reutilisee
NEW_INDEX = 2064        # premier slot libre (ID = 0)
NEW_ID = 2931           # > dernier ID (2930) : unitbase/unitno doivent rester tries par ID croissant
USEARCH_SLOT = 1086     # entree du PNJ "Robot reception" (jamais recherchable), proche de la place alphabetique de "Luca"
FIRST_SORTED_USEARCH = 28   # usearch[0..27] = entrees speciales (ombres, mysterieux, ???) hors ordre alphabetique

SEARCH_KEY_BASE = 0x015EF3C0   # usearch +0x34 = base + ID pour tous les joueurs (verifie sur Mark, Axel, Olly, mysterieux)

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
    "data_iz/logic/fr/uschool.dat",
    "data_iz/script/fr/evet.pkh",
    "data_iz/script/fr/evet.pkb",
    "data_iz/script/fr/eve.pkh",
    "data_iz/script/fr/eve.pkb",
    "data_iz/logic/fr/team.pkh",
    "data_iz/logic/fr/team.pkb",
]
TEAM_RECORD = 320
TEMPLATE_TEAM_KEY = 127 # equipe de defi d'Olly (Kickers Eclairs)
MATCH_PATTERN = bytes.fromhex("0c200301" "11010000")   # enregistrement 'lancer le match' ; la cle d'equipe suit sur 4 octets
PK_ARCHIVES = ["data_iz/script/fr/evet", "data_iz/script/fr/eve"]   # textes / scripts de scene par joueur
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


def add_team(template_team_key, new_team_key, old_id, new_id):
    """Copie l'equipe template (enregistrement de 320 octets) sous new_team_key en remplacant old_id par new_id."""
    pkh = load("data_iz/logic/fr/team.pkh")
    pkb = load("data_iz/logic/fr/team.pkb")
    n = struct.unpack_from("<H", pkh, 0x16)[0]
    keys = [struct.unpack_from("<I", pkh, 0x30 + 4*i)[0] for i in range(n)]
    if new_team_key in keys or new_team_key > keys[-1]:
        sys.exit("Cle d'equipe invalide : doit etre libre et dans la plage des cles existantes.")
    r = keys.index(template_team_key)
    rec = bytearray(pkb[r*TEAM_RECORD:(r+1)*TEAM_RECORD])
    struct.pack_into("<H", rec, 32, new_team_key)           # numero de l'equipe, repete dans l'enregistrement
    slots = [i for i in range(64, TEAM_RECORD - 7, 8) if struct.unpack_from("<H", rec, i)[0] == old_id]
    if len(slots) != 1:
        sys.exit(f"ID {old_id} trouve {len(slots)} fois dans l'equipe {template_team_key}.")
    struct.pack_into("<H", rec, slots[0], new_id)
    pos = sum(1 for k in keys if k < new_team_key)          # insertion a la place triee (pkh et pkb dans le meme ordre)
    pkb[pos*TEAM_RECORD:pos*TEAM_RECORD] = rec
    keys.insert(pos, new_team_key)
    pkh[0x30:0x30 + 4*(n+1)] = b"".join(struct.pack("<I", k) for k in keys)
    pkh[0x30 + 4*(n+1):0x30 + 4*(n+1) + 12] = b"\xff" * 12
    struct.pack_into("<H", pkh, 0x16, n + 1)
    struct.pack_into("<H", pkh, 0x10, len(pkh))
    save("data_iz/logic/fr/team.pkh", pkh)
    save("data_iz/logic/fr/team.pkb", pkb)


GAME_CHARS = {"é": 0xBA, "è": 0xB9, "ç": 0xB8, "à": 0xB1, "ê": 0xBB, "î": 0xBF, "ô": 0xC5, "Ç": 0xD7}


def encode_game_text(s: str) -> bytes:
    """Encode un texte de dialogue : accents au codage du jeu, retour a la ligne = les 2 caracteres '\\n'."""
    out = bytearray()
    for ch in s:
        if ch == "\n":
            out += b"\\n"
        elif ch in GAME_CHARS:
            out.append(GAME_CHARS[ch])
        elif " " <= ch <= "~":
            out.append(ord(ch))
        else:
            raise ValueError(f"Caractere non supporte dans un dialogue : {ch!r} ({s!r})")
    return bytes(out)


def rewrite_texts(d, texts):
    """Remplace les repliques (par numero de message) d'un bloc evet decompresse.
    Enregistrement : u16 id, u16 type, u16 longueur totale, u16 numero ; texte nul-termine aligne sur 4."""
    for n, s in texts.items():
        for line in s.split("\n"):
            if len(line) > 44:
                raise ValueError(f"Ligne trop longue (>44) : {line!r}")
        if s.count("\n") > 2:
            raise ValueError(f"Plus de 3 lignes : {s!r}")
    out, o, done = bytearray(4), 4, set()
    while o + 8 <= len(d):
        rid, typ, ln, num = struct.unpack_from("<HHHH", d, o)
        body = d[o+8:o+ln]
        if typ == 1 and num in texts:
            raw = encode_game_text(texts[num]) + b"\0"
            body = raw + b"\0" * (-len(raw) % 4)
            done.add(num)
        out += struct.pack("<HHHH", rid, typ, 8 + len(body), num) + body
        o += ln
    if o != len(d) or done != set(texts):
        sys.exit(f"Bloc de textes inattendu (fin {o}/{len(d)}, remplaces {sorted(done)}).")
    struct.pack_into("<I", out, 0, len(out) - 4)
    print(f"  {len(done)} repliques remplacees")
    return bytes(out)


def join_team(team_key, new_id):
    """Ajoute new_id dans le premier emplacement vide (ID 0) de l'equipe team_key."""
    pkh = load("data_iz/logic/fr/team.pkh")
    pkb = load("data_iz/logic/fr/team.pkb")
    n = struct.unpack_from("<H", pkh, 0x16)[0]
    keys = [struct.unpack_from("<I", pkh, 0x30 + 4*i)[0] for i in range(n)]
    base = keys.index(team_key) * TEAM_RECORD
    slot = next(i for i in range(64, TEAM_RECORD - 7, 8) if struct.unpack_from("<H", pkb, base + i)[0] == 0)
    struct.pack_into("<H", pkb, base + slot, new_id)
    print(f"  ID {new_id} ajoute a l'equipe {team_key}, emplacement {(slot - 64)//8 + 1}")
    save("data_iz/logic/fr/team.pkb", pkb)


def point_matches_to_team(d, old_team, new_team):
    """Remplace la cle d'equipe dans les enregistrements 'lancer le match' d'un script decompresse."""
    d = bytearray(d)
    n = 0
    for i in range(len(d) - 12):
        if d[i:i+8] == MATCH_PATTERN and struct.unpack_from("<I", d, i + 8)[0] == old_team:
            struct.pack_into("<I", d, i + 8, new_team)
            n += 1
    if not n:
        sys.exit("Aucun appel de match vers l'equipe template dans le script.")
    print(f"  {n} appel(s) de match redirige(s) vers l'equipe {new_team}")
    return bytes(d)


def add_pk_block(base, template_key, new_key, transform=None):
    """Copie le bloc de template_key dans l'archive .pkh/.pkb sous new_key (pkh trie par cle).
    transform(donnees_decompressees) -> octets : modifie le bloc avant recompression LZ10."""
    pkh = load(base + ".pkh")
    pkb = load(base + ".pkb")
    count = struct.unpack_from("<H", pkh, 0x16)[0]
    ents = [struct.unpack_from("<III", pkh, 0x30 + 12*i) for i in range(count)]
    if any(k == new_key for k, _, _ in ents):
        sys.exit(f"{base}: cle {new_key:#x} deja presente.")
    off, size = next((o, s) for k, o, s in ents if k == template_key)
    raw = bytes(pkb[off:off+size])
    if transform:
        plain = ndspy.lz10.decompress(raw)
        new_plain = transform(plain)
        raw = bytes(ndspy.lz10.compress(new_plain))
        assert ndspy.lz10.decompress(raw) == new_plain
        size = len(raw)

    new_off = (len(pkb) + 15) & ~15
    pkb += b"\0" * (new_off - len(pkb)) + raw
    pkb += b"\0" * (((len(pkb) + 15) & ~15) - len(pkb))

    ents.append((new_key, new_off, size))
    ents.sort()
    body = b"".join(struct.pack("<III", *e) for e in ents)
    pkh[0x30:0x30 + 12*(count + 1)] = body
    pkh[0x30 + 12*(count + 1):0x30 + 12*(count + 2)] = b"\xff" * 12
    struct.pack_into("<I", pkh, 0x10, len(pkh))
    struct.pack_into("<H", pkh, 0x16, count + 1)
    save(base + ".pkh", pkh)
    save(base + ".pkb", pkb)


def restore():
    rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
    for p in FILES:
        (EXTRACTED / p).write_bytes(rom.getFileByName(p))
        print(f"  restaure {p}")


def apply(team_mode):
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

    sc = load(FILES[6])   # 1 octet par index : ecole/equipe d'appartenance (0 = aucune)
    sc[NEW_INDEX] = sc[TEMPLATE_INDEX]
    save(FILES[6], sc)

    for p in (FILES[1], FILES[4]):
        us = load(p)
        us[NEW_INDEX*US:(NEW_INDEX+1)*US] = us[TEMPLATE_INDEX*US:(TEMPLATE_INDEX+1)*US]
        o = NEW_INDEX*US
        struct.pack_into("<HHH", us, o + 0x00, *NEW_PE)
        struct.pack_into("<HHH", us, o + 0x08, *NEW_PT)
        for g, stat in enumerate(STAT_ORDER):
            us[o + 0x10 + 4*g:o + 0x13 + 4*g] = bytes(NEW_STATS[stat])
        for j, (move, lvl) in enumerate(NEW_MOVES):
            struct.pack_into("<HH", us, o + 0x2C + 4*j, move, lvl)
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
    sr[o+0x34:o+0x38] = (SEARCH_KEY_BASE + NEW_ID).to_bytes(4, "little")   # cle utilisee apres le OK du recrutement

    # L'index affiche usearch dans l'ordre du fichier, trie par nom court : on deplace l'entree a sa place.
    rows = [bytes(sr[i*SR:(i+1)*SR]) for i in range(len(sr)//SR)]
    entry = rows.pop(USEARCH_SLOT)
    short = lambda r: r[:0x10].split(b"\0")[0].lower()
    dest = next(i for i in range(FIRST_SORTED_USEARCH, len(rows)) if short(rows[i]) > NEW_SHORT_NAME.lower().encode())
    rows.insert(dest, entry)
    sr[:] = b"".join(rows)
    print(f"  entree usearch {USEARCH_SLOT} deplacee en {dest} (entre {short(rows[dest-1])!r} et {short(rows[dest+1])!r})")
    save(FILES[3], sr)

    tmpl_id = ids[TEMPLATE_INDEX]
    tmpl_key = SEARCH_KEY_BASE + tmpl_id
    add_pk_block(PK_ARCHIVES[0], tmpl_key, SEARCH_KEY_BASE + NEW_ID,
                 transform=lambda d: rewrite_texts(d, NEW_TEXTS))
    if team_mode == "join":
        join_team(TEMPLATE_TEAM_KEY, NEW_ID)
        add_pk_block(PK_ARCHIVES[1], tmpl_key, SEARCH_KEY_BASE + NEW_ID)
    else:
        new_key = int(team_mode)
        add_team(TEMPLATE_TEAM_KEY, new_key, tmpl_id, NEW_ID)
        add_pk_block(PK_ARCHIVES[1], tmpl_key, SEARCH_KEY_BASE + NEW_ID,
                     transform=lambda d: point_matches_to_team(d, TEMPLATE_TEAM_KEY, new_key))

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
        mode = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--team=")), "join")
        apply(mode)
        print(f"\n'{NEW_FULL_NAME}' : index {NEW_INDEX}, ID {NEW_ID}, usearch[{USEARCH_SLOT}]. Lance build_rom.py.")

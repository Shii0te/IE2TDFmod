"""
Ajoute un nouveau personnage dans un slot libre (ID = 0) et le rend recrutable.

Deux modeles : APPEARANCE_TEMPLATE_INDEX (apparence : bloc unitbase +0x40) et SCENE_TEMPLATE_ID (lieu de rencontre :
conditions usearch, ecole, scene eve, textes evet dont Hillman, equipe de defi). Voir tools/list_locations.py.

ROM (rom/extracted) :
  unitbase.dat[NEW_INDEX]  : nom + bloc du modele d'apparence, ID (+0x42) = NEW_ID, element
  unitno.dat[NEW_INDEX]    : NEW_ID (table index -> ID, u16)
  uschool.dat[NEW_INDEX]   : ecole du modele de scene (1 octet)
  unitstat.dat[NEW_INDEX]  : PE, PT, 7 stats, 4 techniques (logic/fr et logic01/fr)
  unitbase.STR[NEW_INDEX]  : description
  usearch.dat[USEARCH_SLOT]: entree reutilisee (conditions du modele de scene), deplacee a sa place alphabetique
  evet/eve .pkh+.pkb       : blocs texte + script du modele de scene copies sous la cle du nouveau joueur
  team.pkb                 : le nouveau joueur est ajoute dans un emplacement vide de l'equipe de defi du modele de scene
                             (le jeu prend les joueurs du defi dans l'equipe 101-270 qui contient le joueur recrute)
Save (copie) :
  bit A (0x0600) de NEW_INDEX a 1 + CRC recalcules -> SAVE_OUT

Usage:
  python tools/add_character.py           -> applique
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

# Lieu de rencontre : celui du joueur SCENE_TEMPLATE_ID (meme structure de messages qu'Olly requise).
SCENE_TEMPLATE_ID = 898   # Glen Garry : Hokkaido, "dans la vallee enneigee"

# Repliques du recrutement, par numero de message du bloc evet (voir tools/evet_dump.py).
# 4 = premiere rencontre, 5 = proposition du defi, 6 = accepte, 7 = refuse,
# 8 = nouvelle rencontre, 9 = reaction apres victoire, 10 = il rejoint l'equipe,
# 11 = reaction apres defaite. 12-21 = Hillman (indications du lieu, gardees du modele de scene).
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

APPEARANCE_TEMPLATE_INDEX = 912   # Olly Gammy : portrait, sprite et modele 3D reutilises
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
CHALLENGE_TEAM_KEYS = range(101, 271)   # equipes natives utilisees par les scenes de recrutement
USE_NATIVE_CHALLENGE_TEAM = False
CHALLENGE_TEAM_TEMPLATE_OVERRIDE = None
CHALLENGE_AVERAGE_LEVEL = None
CHALLENGE_RULE_ID = None
CHALLENGE_RULE_IDS = None
SEARCH_TEMPLATE_ID = None
NEW_SEARCH_NAME = None
MATCH_PATTERN = bytes.fromhex("0c200301" "11010000")   # enregistrement 'lancer le match' ; la cle d'equipe suit sur 4 octets
PK_ARCHIVES = ["data_iz/script/fr/evet", "data_iz/script/fr/eve"]   # textes / scripts de scene par joueur
UB, US, STR, SR = 96, 80, 128, 56


def enc(s: str, size: int) -> bytes:
    from ie2_text import encode_field_text
    b = encode_field_text(s)
    if len(b) >= size:
        raise ValueError(f"'{s}' trop long pour {size} octets")
    return b + b"\0" * (size - len(b))


def load(p):
    return bytearray((EXTRACTED / p).read_bytes())


def save(p, data):
    (EXTRACTED / p).write_bytes(data)
    print(f"  patche {p}")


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
        raise ValueError(f"Bloc de textes inattendu (fin {o}/{len(d)}, remplaces {sorted(done)}).")
    struct.pack_into("<I", out, 0, len(out) - 4)
    print(f"  {len(done)} repliques remplacees")
    return bytes(out)


def create_challenge_team(template_key, new_id):
    """Copie l’équipe native, sans les injections des compilations précédentes."""
    def set_levels(record):
        if CHALLENGE_AVERAGE_LEVEL is not None:
            level = int(CHALLENGE_AVERAGE_LEVEL)
            if not 1 <= level <= 99:
                raise ValueError('Niveau moyen du défi : choisis de 1 à 99.')
            # Les quatre niveaux adverses sont stockés en +0x36..+0x39.
            record[0x36:0x3a] = bytes([level]) * 4
    if USE_NATIVE_CHALLENGE_TEAM:
        if template_key not in CHALLENGE_TEAM_KEYS:raise ValueError('Équipe de défi native hors plage.')
        header=load('data_iz/logic/fr/team.pkh');body=load('data_iz/logic/fr/team.pkb')
        count=struct.unpack_from('<H',header,22)[0]
        keys=[struct.unpack_from('<I',header,48+4*i)[0] for i in range(count)]
        start=keys.index(template_key)*TEAM_RECORD
        record=bytearray(body[start:start+TEAM_RECORD])
        set_levels(record)
        slots=list(range(64,TEAM_RECORD-7,8))
        if not any(struct.unpack_from('<H',record,s)[0]==new_id for s in slots):
            slot=next((s for s in slots if struct.unpack_from('<H',record,s)[0]==0),None)
            if slot is None:raise ValueError('Équipe de défi native pleine.')
            struct.pack_into('<H',record,slot,new_id)
        body[start:start+TEAM_RECORD]=record;save('data_iz/logic/fr/team.pkb',body)
        return template_key
    import ndspy.rom
    original=ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
    native_header=bytes(original.getFileByName('data_iz/logic/fr/team.pkh'))
    native_body=bytes(original.getFileByName('data_iz/logic/fr/team.pkb'))
    native_count=struct.unpack_from('<H',native_header,0x16)[0]
    native_keys=[struct.unpack_from('<I',native_header,0x30+4*i)[0] for i in range(native_count)]
    if template_key not in native_keys:raise ValueError('Équipe modèle absente de la ROM originale.')
    offset=native_keys.index(template_key)*TEAM_RECORD
    record=bytearray(native_body[offset:offset+TEAM_RECORD])
    set_levels(record)
    slots=list(range(64,TEAM_RECORD-7,8))
    # Be idempotent for an existing ID, although new IDs normally cannot occur here.
    for slot in slots:
        if struct.unpack_from('<H',record,slot)[0]==new_id:struct.pack_into('<H',record,slot,0)
    slot=next((slot for slot in slots if struct.unpack_from('<H',record,slot)[0]==0),None)
    if slot is None:raise ValueError('Équipe de défi pleine : aucun emplacement disponible pour le joueur.')
    struct.pack_into('<H',record,slot,new_id)
    header=load('data_iz/logic/fr/team.pkh')
    body=load('data_iz/logic/fr/team.pkb')
    count=struct.unpack_from('<H',header,0x16)[0]
    keys=[struct.unpack_from('<I',header,0x30+4*i)[0] for i in range(count)]
    if len(body)!=count*TEAM_RECORD:raise ValueError('Archive des équipes incohérente.')
    key=max(keys)+1
    if key>65535:raise ValueError('Plus aucun identifiant d’équipe disponible.')
    result=bytearray(header[:0x30])+struct.pack('<'+'I'*(count+1),*keys,key)
    result.extend(bytes((-len(result))%16))
    struct.pack_into('<H',result,0x16,count+1)
    save('data_iz/logic/fr/team.pkh',result)
    save('data_iz/logic/fr/team.pkb',body+record)
    return key


def redirect_challenge_team(script,old_key,new_key):
    data=bytearray(script)
    positions=[i+8 for i in range(len(data)-11) if data[i:i+8]==MATCH_PATTERN and struct.unpack_from('<I',data,i+8)[0]==old_key]
    if not positions:raise ValueError('Défi introuvable dans le script de recrutement.')
    for offset in positions:struct.pack_into('<I',data,offset,new_key)
    return bytes(data)


def set_challenge_rule(script, rule_id):
    """Change la règle gamerule de chaque lancement du défi dans une scène."""
    if rule_id is None:
        return script
    if int(rule_id) not in (21, 22, 23, 24, 25, 26, 29):
        raise ValueError('Règle de défi non prise en charge.')
    data = bytearray(script)
    positions = [i + 16 for i in range(len(data) - 20)
                 if data[i:i+8] == MATCH_PATTERN]
    if not positions:
        raise ValueError('Aucun défi à configurer dans cette scène.')
    for pos in positions:
        struct.pack_into('<I', data, pos, int(rule_id))
    return bytes(data)


def set_challenge_rules(script, rules):
    """Assign one rule per victory. First two commands start/retry round one."""
    if rules is None or all(rule is None for rule in rules):
        return script
    if not 1 <= len(rules) <= 3:
        raise ValueError('Il faut entre un et trois objectifs de défi.')
    data=bytearray(script)
    positions=[i+16 for i in range(len(data)-20) if data[i:i+8]==MATCH_PATTERN]
    if len(positions)!=len(rules)+1:
        raise ValueError('Nombre de manches inattendu dans le script de recrutement.')
    for pos,rule in zip(positions,(rules[0],*rules)):
        if rule is not None:
            if int(rule) not in (21,22,23,24,25,26,29):
                raise ValueError('Règle de défi non prise en charge.')
            struct.pack_into('<I',data,pos,int(rule))
    return bytes(data)


def redirect_challenge_command(script, old, new):
    """Replace all three 0x200C arguments, including the generated-team mode."""
    data=bytearray(script)
    old_raw=struct.pack('<III',*old)
    new_raw=struct.pack('<III',*new)
    positions=[i+8 for i in range(len(data)-20)
               if data[i:i+8]==MATCH_PATTERN and data[i+8:i+20]==old_raw]
    if not positions:raise ValueError('Commande de défi introuvable dans le script de recrutement.')
    for offset in positions:data[offset:offset+12]=new_raw
    return bytes(data)


def challenge_command(key):
    """Three arguments of the recruitment script's 0x200C command."""
    commands=set(challenge_commands(key))
    if len(commands)!=1:
        raise ValueError(f"Commande de défi introuvable ou ambiguë dans la scène : {commands}")
    return next(iter(commands))


def challenge_commands(key):
    """All match launches, including later victories and retry branches."""
    pkh = load(PK_ARCHIVES[1] + ".pkh")
    pkb = load(PK_ARCHIVES[1] + ".pkb")
    count = struct.unpack_from("<H", pkh, 0x16)[0]
    off, size = next(struct.unpack_from("<II", pkh, 0x34 + 12*i) for i in range(count)
                     if struct.unpack_from("<I", pkh, 0x30 + 12*i)[0] == key)
    d = ndspy.lz10.decompress(bytes(pkb[off:off+size]))
    commands=[struct.unpack_from('<III',d,i+8) for i in range(len(d)-20)
              if d[i:i+8]==MATCH_PATTERN]
    if not commands:
        raise ValueError('Commande de défi introuvable dans la scène.')
    return commands


def challenge_team(key):
    return challenge_command(key)[0]


def add_pk_block(base, template_key, new_key, transform=None):
    """Copie le bloc de template_key dans l'archive .pkh/.pkb sous new_key (pkh trie par cle).
    transform(donnees_decompressees) -> octets : modifie le bloc avant recompression LZ10."""
    pkh = load(base + ".pkh")
    pkb = load(base + ".pkb")
    count = struct.unpack_from("<H", pkh, 0x16)[0]
    ents = [struct.unpack_from("<III", pkh, 0x30 + 12*i) for i in range(count)]
    if any(k == new_key for k, _, _ in ents):
        raise ValueError(f"{base}: clé {new_key:#x} déjà présente.")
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


def apply():
    # Fail before mutating any ROM file when the source save is absent.
    if not SAVE_SRC.is_file():
        raise ValueError(f"Sauvegarde source introuvable : {SAVE_SRC}. Choisis une sauvegarde existante dans les fichiers du projet.")
    ub = load(FILES[0])
    ids = [int.from_bytes(ub[k*UB+0x42:k*UB+0x44], "little") for k in range(len(ub)//UB)]
    if ids[NEW_INDEX]:
        raise ValueError(f"Slot {NEW_INDEX} déjà utilisé (ID {ids[NEW_INDEX]}).")
    if NEW_ID in ids:
        raise ValueError(f"ID {NEW_ID} déjà utilisé.")
    search_index = ids.index(SEARCH_TEMPLATE_ID or SCENE_TEMPLATE_ID)
    scene_key = SEARCH_KEY_BASE + SCENE_TEMPLATE_ID
    new_key = SEARCH_KEY_BASE + NEW_ID

    o, t = NEW_INDEX*UB, APPEARANCE_TEMPLATE_INDEX*UB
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
    sc[NEW_INDEX] = sc[search_index]
    save(FILES[6], sc)

    for p in (FILES[1], FILES[4]):
        us = load(p)
        us[NEW_INDEX*US:(NEW_INDEX+1)*US] = us[APPEARANCE_TEMPLATE_INDEX*US:(APPEARANCE_TEMPLATE_INDEX+1)*US]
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
    search_model=SEARCH_TEMPLATE_ID or SCENE_TEMPLATE_ID
    ts = next(i for i in range(len(sr)//SR) if int.from_bytes(sr[i*SR+0x2A:i*SR+0x2C], "little") == search_model)
    o, t = USEARCH_SLOT*SR, ts*SR
    existing={bytes(sr[i*SR:i*SR+16]).split(b'\0')[0].lower()
              for i in range(len(sr)//SR) if i!=USEARCH_SLOT}
    search_name=NEW_SEARCH_NAME or NEW_SHORT_NAME
    if enc(search_name,16).split(b'\0')[0].lower() in existing:
        search_name=NEW_FULL_NAME
    search_bytes=enc(search_name,16).split(b'\0')[0].lower()
    if search_bytes in existing:
        raise ValueError(f"Le nom de recherche « {search_name} » existe déjà chez Hillman. Choisis un nom de recherche distinct.")
    if search_name!=NEW_SHORT_NAME:
        print(f"  nom distinct chez Hillman : {search_name} (nom affiché du joueur : {NEW_SHORT_NAME})")
    sr[o:o+0x10] = enc(search_name, 16)
    sr[o+0x10:o+0x20] = enc(NEW_FULL_NAME, 16)
    sr[o+0x20:o+0x34] = sr[t+0x20:t+0x34]          # flag + conditions (zone, code d'action...) du modele de scene
    sr[o+0x28:o+0x2A] = ELEMENT.to_bytes(2, "little")
    sr[o+0x2A:o+0x2C] = NEW_ID.to_bytes(2, "little")
    sr[o+0x34:o+0x38] = (SEARCH_KEY_BASE + NEW_ID).to_bytes(4, "little")   # cle utilisee apres le OK du recrutement

    # L'index affiche usearch dans l'ordre du fichier, trie par nom court : on deplace l'entree a sa place.
    rows = [bytes(sr[i*SR:(i+1)*SR]) for i in range(len(sr)//SR)]
    entry = rows.pop(USEARCH_SLOT)
    short = lambda r: r[:0x10].split(b"\0")[0].lower()
    dest = next(i for i in range(FIRST_SORTED_USEARCH, len(rows)) if short(rows[i]) > search_bytes)
    rows.insert(dest, entry)
    sr[:] = b"".join(rows)
    print(f"  entree usearch {USEARCH_SLOT} deplacee en {dest} (entre {short(rows[dest-1])!r} et {short(rows[dest+1])!r})")
    save(FILES[3], sr)

    add_pk_block(PK_ARCHIVES[0], scene_key, new_key, transform=lambda d: rewrite_texts(d, NEW_TEXTS))
    script_commands=challenge_commands(scene_key)
    script_teams={command[0] for command in script_commands}
    if len(script_teams)!=1:
        raise ValueError('La scène utilise plusieurs équipes de défi différentes.')
    script_team=next(iter(script_teams))
    donor_key=SEARCH_KEY_BASE+(SEARCH_TEMPLATE_ID or SCENE_TEMPLATE_ID)
    donor_command=challenge_command(donor_key)
    template_team=CHALLENGE_TEAM_TEMPLATE_OVERRIDE or donor_command[0]
    if template_team not in CHALLENGE_TEAM_KEYS:
        raise ValueError(f"Le lieu de recrutement utilise l'équipe spéciale {script_team}. Choisis un modèle d'équipe de défi native (101 à 270).")
    if donor_command[1]!=0:
        raise ValueError(f"Le modèle de défi {SEARCH_TEMPLATE_ID} utilise une équipe générée, pas une équipe native.")
    own_team=create_challenge_team(template_team,NEW_ID)
    if len(set(script_commands))==1:
        # Keep the existing one-victory path, including generated-team modes.
        transform=lambda data:set_challenge_rules(redirect_challenge_command(data,script_commands[0],(own_team,donor_command[1],donor_command[2])), CHALLENGE_RULE_IDS if CHALLENGE_RULE_IDS is not None else [CHALLENGE_RULE_ID])
    else:
        if any(mode!=0 for _,mode,_ in script_commands):
            raise ValueError('Le modèle à plusieurs défis doit utiliser une équipe native.')
        # Later wins have distinct context IDs. Preserve those progression flags.
        transform=lambda data:set_challenge_rules(redirect_challenge_team(data,script_team,own_team), CHALLENGE_RULE_IDS if CHALLENGE_RULE_IDS is not None else [CHALLENGE_RULE_ID]*(len(script_commands)-1))
    add_pk_block(PK_ARCHIVES[1], scene_key, new_key,transform=transform)
    print(f"  équipe de défi native : {own_team} (modèle {template_team}, joueur {NEW_ID} ajouté)")

    sav = bytearray(SAVE_SRC.read_bytes())
    if not crc_ok(sav):
        raise ValueError("Sauvegarde source invalide.")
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

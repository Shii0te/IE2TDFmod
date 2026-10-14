# Table des personnages

## Fichiers concernés

| Fichier | Taille | Entrées | Octets/entrée | Rôle |
|---------|--------|---------|--------------|------|
| `data_iz/logic/fr/unitbase.dat` | 230 400 | 2 400 | 96 (0x60) | Nom + métadonnées par perso |
| `data_iz/logic/fr/unitstat.dat` | 192 000 | 2 400 | 80 (0x50) | Stats numériques |
| `data_iz/logic/fr/unitbase.STR` | 307 200 | 2 400 | 128 (0x80) | Texte long (descriptions) |
| `data_iz/logic/fr/usearch.dat`  | 134 400 | 2 400 | 56 (0x38)  | Index de recrutement/scouting |

Même chose dans `logic01/fr/` : copies identiques (partie 2 du jeu). **Les deux copies doivent être modifiées ensemble.**

---

## PlayerID et indexation

Règle d'indexation : **les fichiers unitbase.dat, unitstat.dat et unitbase.STR utilisent tous l'offset `(PlayerID + 1) * taille_entrée`**. L'entrée 0 est réservée (nulle dans unitstat.dat).

| PlayerID | Entrée (idx) | Nom (version FR) | Poste | Élément |
|----------|-------------|------------------|-------|---------|
| 0 | 1 | Mark Evans | GK | Terre |
| 1 | 2 | Nathan Swift | DF | Vent |
| 2 | 3 | Jack Wallside | DF | Terre |
| 9 | 10 | Axel Blaze | ATT | Feu |

**CORRECTION (vérifiée sur 1 855 personnages)** : chaque entrée unitbase porte un **ID personnage** en `+0x42` (u16 LE, = stats+0x02). L'ID n'est PAS l'index dans le fichier (ex. Gus Heeley = index 160, ID 193). Il coïncide avec l'index seulement pour les premiers persos (Mark, Nathan, Jack, Axel).

- `usearch.dat +0x2A` référence cet **ID**, pas l'index.
- **`data_iz/logic/fr/unitno.dat`** (4 800 o = 2 400 × u16) : table index → ID, identique à unitbase +0x42. Le jeu s'en sert pour retrouver un perso par son ID. Un nouveau perso doit y être ajouté, sinon il apparaît dans l'index avec un nom et des infos vides (vérifié en jeu).
- unitbase / unitstat / unitbase.STR sont alignés par **index** (2 063 entrées ont un ID non nul et toutes ont un unitstat non nul au même index).
- 337 index ont ID = 0 : slots réellement libres (nom = déchets, unitstat nul).
- ID max observé : 2930.
- Les « Joueur mystérieux » (usearch[9..16], ID 2281-2288) sont de vrais persos aux index 1473-1480, et non des slots fantômes.
- `+0x44` et `+0x4A` correspondent aussi souvent à l'ID (1639 et 1787 sur 1855) : rôle inconnu (modèle ? portrait ?).

---

## Structure de `unitbase.dat` (96 octets/entrée)

```
Offset  Taille  Description
0x00    32      Nom complet en français (ASCII, null-terminated)
0x20    32      Nom court en français (ASCII, null-terminated)
0x40    32      Bloc données (position, élément, équipe, etc.)
```

### Bloc données (offset 0x40, 32 octets)

Valeurs mesurées pour 4 personnages connus :

```
          Mark(GK) Nathan(DF) Jack(DF) Axel(ATT)
+0x00       06       02        03       02       (varie, lié au PlayerID)
+0x01       01       01        01       01
+0x02       01       02        03       0A       (= PlayerID+1)
+0x07       00       01        00       00
+0x0C       00       01        00       00
+0x0E       00       00        00       01
+0x13       0E       0E        0D       0E
+0x14       00       00        01       00
+0x15       20       40        40       80       ← POSITION (confirmé en jeu)
+0x1A       04       01        04       03       ← ÉLÉMENT (5 valeurs)
+0x1F       01       02        03       0A       (= PlayerID+1)
```

### Champs d'apparence — test en jeu (2026-10-14)

Test : Luca avec +0x44 d'Axel, +0x48 de Steve Eagle, +0x4A de Mark Evans.

| Offset entrée | Rôle |
|---------------|------|
| +0x44 (u16) | **Visage** : portrait, icône de liste, tête du modèle 3D (donc aussi en match). Vaut souvent l'ID du joueur. |
| +0x48 (u16) | **Sprite hors match** (personnage sur le terrain). Partagé entre de nombreux PNJ (648 valeurs distinctes). |
| +0x4A (u16) | Aucun effet visible observé (voix ? autre ?). Vaut presque toujours l'ID. |

Le corps du modèle 3D (veste bleue à éclair jaune) ne dépend pas de ces champs (tenue par défaut ou de l'équipe).

`data_iz/pic3d/ih.pkh` (entrées de 8 octets) = **icônes de liste**, indexées par la valeur de +0x44. 16 valeurs y existent sans être utilisées par aucun personnage (2203-2211, 2421-2423, 2473-2475, 9999). Testé en jeu avec 2203 et 2204 : seule l'icône (un casque gris) existe ; portrait vide et modèle 3D sans tête → visages coupés **incomplets**, inutilisables. Les archives du portrait et de la tête 3D ne sont pas encore identifiées (elles n'utilisent pas la valeur brute de +0x44 comme clé).

### Champ POSITION (unitbase.dat entry offset +0x55 = stats+0x15) — CONFIRMÉ

| Valeur | Poste affiché |
|--------|--------------|
| Valeur haute | Poste | Exemple |
|-------------|-------|---------|
| `0x2x` | GK — Gardien | Mark Evans = `0x20` |
| `0x4x` | DF — Défenseur | Nathan Swift = `0x40`, Jack = `0x40` |
| `0x6x` | MF — Milieu | |
| `0x8x` | ATT — Attaquant | Axel Blaze = `0x80` |

Le demi-octet bas (`x0` à `x5`) encode probablement les positions secondaires ou le profil de croissance. Utiliser `0x20`, `0x40`, `0x60`, `0x80` pour un profil de base.

**Confirmations en jeu** :
- `0x80` → `0x20` (Axel ATT→GK) : affiche "Gardien (Gk)" ✓
- `0x60` (MF) : affiche "Milieu (Mil)" ✓

### Champ ÉLÉMENT (stats+0x1A)

| Valeur | Élément |
|--------|---------|
| `0x01` | Vent (Nathan) |
| `0x03` | Feu (Axel) |
| `0x04` | Terre (Mark, Jack) |
| `0x02`, `0x05` | Autres éléments (non identifiés) |

---

## Structure de `unitstat.dat` (80 octets/entrée) — CONFIRMÉE en jeu (2026-10-14)

Test : Luca avec des valeurs repères (départ = max) → affichage exact à l'écran de Hillman.

| Offset | Contenu |
|--------|---------|
| +0x00 | PE : u16 départ, u16 max, u16 courbe, u16 0 |
| +0x08 | PT : u16 départ, u16 max, u16 courbe, u16 0 |
| +0x10 | 7 × 4 octets `(u8 départ, u8 max, u8 courbe, 0)` dans l'ordre **Frappe, Puissance, Défense, Précision, Vitesse, Hargne, Endurance** |
| +0x2C | 4 techniques `(u16 ID technique, u16 niveau d'apprentissage)` (hypothèse : Olly 0x6B niv 21, 0x76 niv 27…) |
| +0x3C | ? (`a4 01 10 00 13 00 0b 00 1d 00` chez Olly) |

Valeur affichée ≈ départ + (max − départ) × f(niveau), même f que PE/PT : ≈ 0,11 au niv 10, 0,16 au niv 13, 0,20 au niv 16 (courbe 1). Courbes vues : 1, 2, 4. Anomalie non expliquée : Olly (niv 8) affiche Puissance 10 et Endurance 10, sous leurs valeurs de départ (12 et 12).

### Ancienne analyse (avant confirmation)

Entrée 0 : toute à zéro (réservée). Valeurs mesurées pour 4 personnages :

```
Offset  Mark(GK)  Nathan(DF)  Jack(DF)  Axel(ATT)  Hypothèse
+0x00   0x25      0x40        0x27      0x31        FP courant ?
+0x02   0xBF      0xA9        0xCE      0xC8        FP max ?
+0x04   0x05      0x04        0x04      0x01        Élément (autre encodage)
+0x08   0x29      0x4A        0x3F      0x3F        TP courant ?
+0x0A   0xB8      0x9C        0xA5      0xB0        TP max ?
+0x0C   0x01      0x04        0x01      0x01        ?
```

Note : unitstat.dat byte +0x04 a 5 valeurs non-nulles et encode probablement l'élément dans un encodage différent (Mark=05, Nathan=04, Jack=04, Axel=01).

---

## Structure de `usearch.dat` (56 octets/entrée, 0x38)

```
Offset  Taille  Description
0x00    16      Nom court (ASCII, null-padded)
0x10    16      Nom complet (ASCII, null-padded)
0x20    8       Inconnu (souvent zéro)
0x28    2       Élément (u16 LE, même encodage que unitbase.dat +0x1A)
0x2A    2       (PlayerID + 1) → référence croisée vers unitbase/unitstat
0x2C    2       ? (FF pour Mark et Jack, E7/FF pour les autres)
0x2D    1       ? (01 pour Mark, variable)
0x2E    2       ?
0x30    4       ?
0x34    4       Timestamp ou identifiant ?
```

Entrées notables confirmées :

| Entrée usearch | Nom complet | (PlayerID+1) at 0x2A |
|---------------|-------------|---------------------|
| 101 | Axel Blaze | 10 |
| 968 | Jack Wallside | 3 |
| 1145 | Mark Evans | 1 |
| 1260 | Nathan Swift | 2 |

---

### Ordre de l'index des joueurs

L'index affiche `usearch.dat` **dans l'ordre du fichier**, trié par nom court (`+0x00`, insensible à la casse). Les entrées 0 à 27 sont spéciales (ombres, mystérieux, « ??? ») et hors tri. Déplacer une entrée (et décaler ses voisines) ne casse rien : vérifié en jeu sur 15 entrées décalées (index, « NOUV. », Hillman, recrutement). Le jeu ne repère donc pas les entrées de `usearch` par leur numéro.

### Champs de recrutement de `usearch.dat` (lus par la routine de recherche, overlay 0 vers 0x02117CAC)

| Offset | Rôle (déduit du code, à confirmer en jeu) |
|--------|-------------------------------------------|
| +0x28 | élément (comparé au filtre de recherche) |
| +0x2A | ID du joueur |
| +0x2C | code d'action / niveau requis. Valeurs 0xDD..0xE6 = catégorie spéciale (test d'un bit lié au joueur), 0xCA..0xD4 et 0xD7 traités à part |
| +0x2D | filtre (catégorie) |
| +0x2E | **zone** de rencontre (1 = Tokyo, cf. `BinderData_AREA.dat`) ; copiée dans l'enregistrement de recherche |
| +0x2F | filtre |
| +0x30 | filtre |
| +0x31 | drapeaux : bits 0x04 et 0x08 = conditions supplémentaires |
| +0x34 | **clé de recrutement = 0x015EF3C0 + ID** (vérifié sur les 2 063 entrées réelles). La routine la range dans l'enregistrement du joueur choisi ; une clé fausse (celle de l'ancien occupant de l'entrée) fait que rien ne se passe après le OK. |

Quand un joueur est choisi, le jeu écrit un enregistrement de 12 octets : clé (+0), ID (+4), zone (+6), code +0x2C (+8).

### Scripts et dialogues de recrutement (par joueur)

Chaque joueur recrutable a un bloc dans `data_iz/script/fr/evet.pkb` (textes) **et** dans `eve.pkb` (script de scène, format « SSD »), retrouvés par la clé de `usearch +0x34`. Le bloc `evet` d'Olly contient notamment « %s vous rejoint! », les réponses du joueur et la phrase de Hillman « D'après ce qu'on m'a dit, %s serait vers la balançoire dans le quartier résidentiel » (`%s` = nom court). Sans ces blocs, le OK de l'écran de confirmation ne fait rien (vérifié en jeu avec Luca).

Format `.pkh` : en-tête de 0x30 octets (+0x10 = taille du pkh, +0x16 = u16 nombre d'entrées), puis N entrées de 12 octets `(clé u32, offset u32, taille u32)` **triées par clé**, puis une entrée `FFFFFFFF×3`. Les blocs du `.pkb` sont contigus, alignés sur 16 octets, compressés en LZ10 (`ndspy.lz10`). Les blocs d'Olly ne contiennent ni son ID ni sa clé : une copie brute sous une autre clé est valide. `tools/pk_lib.py` les lit.

### Choisir le lieu de rencontre

Le lieu est défini par la **scène** (bloc `eve`), les **textes de Hillman** (bloc `evet`, messages 12-21), la **zone** et le code d'action de `usearch` (+0x2E, +0x2C : 0xDD + zone − 1 pour la famille des défis), l'école (`uschool`) et l'**équipe de défi**. Plutôt que de décoder les coordonnées du script, on reprend tout cela d'un joueur existant (« modèle de scène ») qui attend à l'endroit voulu. Le **niveau du joueur au recrutement** vient aussi de la scène/zone (Olly : 8 ; scène de Glen Garry : 18, confirmé en jeu). `tools/list_locations.py` liste ~60 lieux dont la structure de messages est identique à celle d'Olly (les répliques 4-11 restent compatibles). Luca : modèle Glen Garry (ID 898), Hokkaido, « dans la vallée enneigée », équipe de défi 161 « Virtuoses polaires ».

### Équipes de défi (`data_iz/logic/fr/team.pkh` + `team.pkb`)

Format différent des archives de scripts : `team.pkh` = en-tête de 0x30 octets (+0x10 u16 taille du pkh, +0x16 u16 nombre d'équipes, +0x1C = 320) puis N clés u32 triées et une entrée `FFFFFFFF×3`. `team.pkb` = N enregistrements **fixes de 320 octets, non compressés**, dans le même ordre que les clés (305 équipes à l'origine).

Enregistrement : +0x00 nom de l'équipe (32 o), +0x20 u16 clé de l'équipe (répétée), puis à partir de +0x40 des emplacements de 8 octets `(ID joueur u16, n° u8, n° u8, 4 octets nuls)`. L'équipe 127 « Kickers Éclairs » (défi d'Olly) contient les IDs 902, **979**, 904-909.

Le script de scène (`eve.pkb`) lance le défi avec l'enregistrement `0c 20 03 01 11 01 00 00` suivi de la **clé d'équipe sur 4 octets** (2 occurrences chez Olly, chez 947 joueurs sur 1 587). **Défi ou match ?** Les 115 équipes lancées par les scripts de recrutement ont toutes une clé entre **101 et 270** (toutes occupées). En jeu, rediriger vers une copie de l'équipe 127 sous la clé 700 ou 619 lance un **match** au lieu d'un **défi** (la clé 700 fait aussi planter le jeu). Le type est donc probablement déduit de la plage de la clé.

**Résultats en jeu (2026-10-14)** :
- Nouvelle équipe clé 271 contenant Luca : un **défi** se lance, mais Luca **n'est pas** parmi les 4 joueurs.
- Luca ajouté dans un emplacement vide (le 9e) de l'équipe 127 : **défi** lancé **et Luca y joue**. ✓

Hypothèse cohérente avec les deux : le jeu choisit les joueurs du défi dans l'équipe de la plage 101-270 qui contient le joueur recruté, pas (seulement) dans l'équipe passée par le script. Méthode retenue : ajouter le nouveau joueur dans un emplacement vide d'une équipe de défi existante (mode par défaut de `add_character.py`).

## Techniques (`command.dat` + `command.STR`)

`command.dat` = 512 enregistrements de 28 octets, indexés par l'ID de technique utilisé dans `unitstat +0x2C`. `command.STR` = réservoir de chaînes ; le nom est à `u16(+20) × 32` (outil : `tools/commands_dump.py`).

| Offset | Contenu (déduit de techniques connues) |
|--------|----------------------------------------|
| +0 | type : 5 = ATT, 6 = DEF, 7 = TIR, 8 = gardien ? |
| +4 | u16 coût en PT (probable) |
| +6 | u16 puissance (probable) |
| +8 | élément : 1 = Vent, 3 = Feu, 4 = Terre (2 = Bois ?) |
| +10..12 | non nul = technique à plusieurs (partenaire requis ?) |
| +20 | u16 position du nom / 32 |

Plusieurs techniques existent en double (ex. Tornade de feu 143 et 453) ; utiliser l'ID le plus porté par les joueurs.

## Fichiers STR

Format : entrées de taille fixe (unitbase.STR = 0x80 bytes/entrée). Contenu : descriptions texte des personnages en français.

Autres STR :
- `command.STR` : noms des coups/techniques
- `item.STR` : descriptions d'objets
- `sp_binder.STR` : descriptions des capacités spéciales
- `rpgtitle.STR` : titres RPG des personnages

---

## Prochaine étape

- [ ] Confirmer MF = `0x10` (tester un milieu de terrain)
- [ ] Decoder les stats de unitstat.dat (Frappe, Puissance, Précision, Défense, Vitesse, Endurance, Hargne) en comparant avec valeurs affichées en jeu
- [ ] Ajouter un nouveau personnage (entrée 2401) avec structure complète
- [ ] Patcher la limite de table dans ARM9 si nécessaire

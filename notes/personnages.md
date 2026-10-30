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

Dans le Studio, un personnage peut fixer le niveau moyen adverse (1 à 99) et l'objectif de chaque défi, ou conserver les valeurs du modèle. Les quatre niveaux adverses sont les octets +0x36..+0x39 de l'enregistrement d'équipe ; le réglage leur donne la même valeur pour obtenir exactement la moyenne demandée. Le Studio affiche les niveaux du modèle, et le journal de compilation relit les quatre niveaux réellement écrits. Le mini-défi en jeu ne les affiche pas. L'objectif est le troisième argument de la commande de lancement `0x200C` et référence `data_iz/logic/fr/gamerule.dat` (enregistrements de 288 octets, libellé en +0x20). Règles proposées : 21 « Marquez 1 but avant la fin », 22 « Défendez le but jusqu'au bout », 23 « Interceptez le ballon », 24 « Conservez le ballon », 25 « Gagnez avec 2 buts d'écart », 26 « Marquez 1 but en premier », 29 « Gagnez avec 3 buts d'écart ». Pour plusieurs victoires, les deux premiers lancements du script correspondent au premier défi (premier essai/reprise), puis un lancement par défi suivant. Chaque choix est appliqué à sa manche, tandis que « Comme le modèle » conserve la règle native de cette manche. L'orientation du joueur est réglable de 0° à 359° et visible dans l'aperçu : 0° est, 90° sud, 180° ouest, 270° nord.

Le Studio propose désormais **1, 2 ou 3 victoires** avant recrutement. Les
scènes natives de Caine (ID 328, trois lancements de match dont une reprise)
et de Mach (ID 301, quatre lancements dont une reprise) fournissent la logique
des deux et trois manches : variables de progression, résultats et dialogues.
Le Studio conserve les contextes distincts de chaque lancement, remplace
l'équipe par une équipe native contenant le nouveau joueur, puis replace la
rencontre sur la map et aux coordonnées choisies. L'indice de Hillman est copié
en octets depuis la scène du lieu, ce qui préserve les caractères du jeu.
La structure a été contrôlée pour les 65 lieux proposés par le Studio et les
tests couvrent les deux scripts. Le déroulement des manches pour un joueur
ajouté doit encore être confirmé en jeu.

Format différent des archives de scripts : `team.pkh` = en-tête de 0x30 octets (+0x10 u16 taille du pkh, +0x16 u16 nombre d'équipes, +0x1C = 320) puis N clés u32 triées et une entrée `FFFFFFFF×3`. `team.pkb` = N enregistrements **fixes de 320 octets, non compressés**, dans le même ordre que les clés (305 équipes à l'origine).

Enregistrement : +0x00 nom de l'équipe (32 o), +0x20 u16 clé de l'équipe (répétée), puis à partir de +0x40 des emplacements de 8 octets `(ID joueur u16, n° u8, n° u8, 4 octets nuls)`. L'équipe 127 « Kickers Éclairs » (défi d'Olly) contient les IDs 902, **979**, 904-909.

Le script de scène (`eve.pkb`) lance le défi avec l'enregistrement `0c 20 03 01 11 01 00 00` suivi de **trois valeurs u32** : clé d'équipe, mode et contexte. Le premier correctif ne remplaçait que la clé, ce qui laissait le mode de l'ancienne scène actif. Par exemple, la scène spéciale ID 43 emploie `(496, 3, 26)` ; la scène native ID 364 emploie `(118, 0, 0)`. Copier la première et ne remplacer que 496 par 118 produit `(118, 3, 26)` : le défi reste généré avec d'autres joueurs. Le Studio reprend désormais les trois valeurs d'une scène native compatible pour produire `(118, 0, 0)` chez Harper.

Audit de la ROM originale : 612 scènes de recrutement référencent une équipe 101..270 avec un mode `0` ; 611 de leurs joueurs cibles figurent dans l'effectif référencé (une exception ID 700 reste à expliquer). Quatre exemples natifs placent le joueur cible en 9e ou 10e position. Le mode `3` de la scène spéciale ID 43 correspond à une équipe générée, mais la signification exacte du troisième argument reste à décoder. Les essais avec une copie d'équipe hors de la plage 101..270 ont eu des comportements différents ; on conserve donc une équipe native. Ces constats vérifient la structure de la ROM, pas encore le résultat en jeu du nouveau défi Harper.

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

## Audit de personnalisation complète — 20 octobre 2026

Lecture seule de rom/original/jeu.nds et des outils actuels. Les constats
ci-dessous remplacent les anciennes hypothèses sur les archives non identifiées.

- Portrait : face2d/fac, clé généralement visage*100, image 64x64 4bpp,
  palette de 16 entrées dont transparence dans le décodeur actuel. Mark possède
  les clés 100,101,102,105,106,109,110 : variantes existantes, pas une seule image.
  face2d/fab est une autre banque (1169 entrées), contexte exact non déterminé.
  face2d/ppu est une banque distincte de palettes.
- Sprite : spr/char/pch (têtes/sprites complets), pcb (corps), pph/ppb
  (palettes). Le Studio ne décode actuellement que la première frame.
  L'aperçu 32x32 est un assemblage ; les blocs stockent leurs propres dimensions
  et décalages, donc ne pas imposer ce format à toutes les frames sans analyse.
- unitbase +0x4A sert déjà au choix de palette 2D dans le Studio (pal_id) :
  l'ancienne hypothèse « voix ? » ne doit pas être utilisée comme un résultat.
- model/char : pbf/psf = modèles comportant matériau face00 ; pbh/psh = head00 ;
  pbb/psb = corps (pants, socks, uni, etc.) ; pbs/pss = shoes ; ptb = BTX0.
  1707 entrées dans chacune des banques face/tête, 336/337 corps, 226 chaussures,
  334 textures de corps. Vérifié BMD0 pour toutes ces banques modèles.
  Les échantillons visage/tête de Mark ont pour clé 100. Deux familles pb/ps,
  avec géométries différentes : pb corps 102 surfaces / ps 227 ; pb tête 43 /
  ps 90. Leur sélection exacte selon caméra/scène n'est pas encore confirmée.
- Plusieurs modèles comportent 22 nœuds : waist, chest, bras/jambes, etc.
  Les conteneurs pcm (932) incluent BCA0/JNT0 : animations squelettiques
  confirmées par signature. Conversion animation/rig personnalisé non implémentée.
- Tables séparées palskin2d, palskin3d, palskinface, wearset (484x12),
  shoesinfo, gloveinfo et leurs palettes : conserver les liens entre apparences.
- Sons : archive sound/fr/sound et fichiers SAD, dont séries V....
  Correspondance entre fiche, voix en match et banques sonores non identifiée.
- Import actuel : données joueur + assemblage d'apparences existantes.
  Export/import complet de sprites animés, icônes, portraits multi-variantes,
  modèles 3D articulés et nouvelles animations encore à développer.
  Les outils BMD0/BTX0 pour maps sont réutilisables en partie ; un import de
  géométrie statique n'est pas un importeur de personnage articulé.


### Atelier des apparences — première exploration

Lancer_Explorateur_Assets.bat ouvre tools/asset_explorer.py, distinct du Studio.
Lecture seule d’une ROM choisie (jeu.nds par défaut), catalogue de personnages,
apercus portrait/icone/sprite frame 0, palettes existantes référencées par les
personnages de même forme 2D, extraction PNG + ressources natives + manifeste.
Le catalogue 3D permet de sélectionner une pièce par banque et clé, puis
extraire son fichier natif et son équivalent pb/ps lorsqu’il existe, avec
textures embarquées décodées en PNG et noms des nœuds/matériaux. Les conteneurs
pcm exportent aussi leur BCA0 embarqué lorsque sa longueur est valide.
Aucun export Blender articulé, aperçu 3D animé ou réimport ROM n’est encore fourni.
Les corps/chaussures/textures externes/animations non liés automatiquement sont
signalés comme dépendances non résolues dans le manifeste du personnage.

IH : archive à enregistrements fixes. Table de couples (ID, taille compressée),
stride 0x260 à +0x1C de l’en-tête ; bloc i à i*stride, LZ10. Échantillon décodé :
592 octets, image 32x32 4bpp linéaire à 0x20, palette de 32 octets à 0x220,
index 0 transparent. Les pixels occupent souvent moins que tout le canevas.
Sur 1689 icônes, 609 motifs d’indices de pixels distincts ; 320 groupes partagés,
1400 icônes appartenant à un groupe partagé. Dans les sprites de map, 345 IDs de
forme sont référencés avec plusieurs IDs de palette (jusqu’à 22 variantes dans
les exemples examinés). Attention : une même position de palette ne peut pas
encore être automatiquement étiquetée cheveux/peau/yeux pour toutes les formes.
La sélection de palette de l’atelier agit actuellement sur le sprite de map,
pas sur le portrait, l’icône ou les pièces 3D.

Tests : dimensions et transparence des images, recoloration par palette
conservant le masque, export de Mark avec ses 7 portraits, pièces de tête et
PNG de textures ; extraction corps/texture/animation ; source SHA-256 inchangée.
Interface construite et sélection de personnage, palette et banque testées.
Voix exclues du périmètre à la demande de l’utilisateur. Portrait principal
unique visé pour la création ; expressions supplémentaires facultatives.


### Bases 3D Blender — première passerelle validée

L’atelier propose maintenant « Préparer une base Blender » pour une pièce 3D.
Utilise Apicula (https://github.com/scurest/apicula, licence 0BSD) installé
localement sous .tools/apicula (hors Git). La provenance et le SHA-256 du ZIP
sont conservés dans source.json. Binaire testé : 0.1.1-dev, commit 3d4e91e.
Le bouton de préparation du convertisseur télécharge sa publication officielle
si nécessaire. tools/character_blender.py extrait le modèle natif, les textures
de corps suggérées par les suffixes des noms de matériaux (exemple _0101 ->
ptb clé 101), puis génère un GLB. Blender le charge, emballe les textures et
sauvegarde un .blend avec rapport d’inspection. Les fichiers originaux restent
à côté du manifeste. Une pièce seule est exportée ; pas d’assemblage automatique
d’un personnage complet et pas de réimport ROM à ce stade.

Tests effectifs sur Blender 5.2 : tête pbh100 (4 joints utiles exportés), corps
pbb0 (16 joints utiles) et textures ptb101. L’animation pcm1000000 a été extraite
et fournie explicitement pour le test, sans présumer son association de gameplay.
GLB : JOINTS_0/WEIGHTS_0, UV et animation présents. Blender : armature, groupes,
modificateur d’armature, textures et actions présents ; géométrie évaluée
modifiée entre frames 1 et 10. Les helpers d’affichage des os de Blender sont
exclus du rapport des maillages du personnage. Hash ROM intact.
Le convertisseur optimise les articulations utiles ; les 22 nœuds natifs sont
conservés dans les NSBMD originaux. Cette optimisation doit être prise en
compte avant tout réimport : ne pas promettre un aller-retour squelettique exact.
La GUI exporte actuellement sans animation ; le paramètre animation_keys est
utilisé seulement dans l’API et les tests tant que le catalogue de mouvements
n’est pas relié de façon fiable aux personnages.


### Aperçu avant extraction

L’onglet Pièces 3D & animations affiche désormais la sélection à droite de la
liste, avec noms de personnages pour les correspondances visage/tête connues.
Recherche par nom/numéro, rotation au glisser, zoom molette et boutons face/dos/
côté/réinitialisation. Préparation GLB en tâche de fond, sans lancer Blender ;
les fichiers de conversion restent dans un dossier temporaire nettoyé à la
fermeture. Cache mémoire borné à huit sélections ; une sélection obsolète ne
peut pas remplacer la pièce actuellement choisie.

character_preview3d.py : lecture GLB, matrices locales/globales, skinning
JOINTS_0/WEIGHTS_0 avec inverseBindMatrices, rendu orthographique texturé avec
z-buffer et transparence. Animation TRS STEP/LINEAR (quaternions interpolés puis
normalisés pour l’aperçu). Caméra recentrée sur la pose pour supprimer la dérive
hors champ des animations avec déplacement global. Le rendu est un aperçu de
ressource native, pas une reproduction du moteur d’éclairage/palettes du jeu.
Textures ptb : planche visuelle. pcm : animation sur corps de référence pbb0,
lecture/pause ; cela ne prétend pas identifier l’animation officielle d’un joueur.
Les pièces (visage, tête, corps, chaussures) restent affichées séparément.
Tests : rendu texturé tête/corps, rotation et changements de pose visibles,
conservation du cadrage, sélection rapide avec retour sur une entrée en cache.
Interface vérifiée visuellement sur Windows avec Computer Use.

### Lisibilité du catalogue (20 octobre 2026)

Les familles sont présentées comme versions natives B/S. Les exemples analysés
montrent B moins détaillée que S ; leur utilisation exacte en jeu reste inconnue.
Comparaison directe du même identifiant entre versions, avec vérification de sa présence.
Corps : références ptb extraites des suffixes des matériaux. Navigation corps vers
textures et textures vers corps, sans déduire une équipe depuis un numéro.
Les libellés décrivent les couleurs dominantes du haut et du short ; le détail
liste aussi les autres pièces. Ces couleurs estimées ne sont pas des noms d’équipes.
Noms personnalisés enregistrés dans rom/projets/noms_assets.json, isolés par
empreinte de la ROM + banque + identifiant, recherchables et réversibles.
Animations : vitesse 0.1/0.25/0.5/1/2, défaut 0.5 pour inspection, curseur temporel,
pas de 1/30 seconde (pas une prétention sur la cadence native), boucle désactivable,
durée du fichier converti. Les fonctions des mouvements ne sont pas identifiées.
Validation : six tests catalogue/rendu/lecture réussis ; navigation, comparaison,
renommage persistant et liens vérifiés dans une instance de test de l’interface.
Le dossier temporaire du test doit rester sous rom/build : le TEMP hérité du
sandbox Windows peut être inaccessible. Aucun fichier ROM modifié.

### Aperçu assemblé du personnage 3D

Le panneau à droite rassemble visage, coiffure et gabarit de la même version B/S.
À trois pièces, aperçu automatique ou bouton « Voir l’ensemble en 3D ».
AssemblyScene conserve les matériaux de chaque pièce et remappe leurs indices.
Le visage est en coordonnées locales de tête : transformation par la matrice
globale de repos du nœud head du corps. La coiffure est déjà en coordonnées
squelettiques : transformation head(corps) × inverse(head(coiffure)). Aucun
centrage indépendant ni décalage visuel arbitraire. Une articulation manquante
donne une erreur explicite plutôt qu’un faux assemblage.
Aperçu statique, rotation et zoom ; aucune animation commune ni fusion des rigs.
La tenue affichée vient du modèle de référence, sans définir celle du joueur.
Export de l’ensemble : trois pièces natives séparées et textures liées.
Validation : rendu de référence de Mark inspecté, alignement sur un autre
gabarit, conservation des matériaux et sélection asynchrone/cache testés.

### Usage B/S : résultats du code et des scripts (20 octobre 2026)

Ces résultats précisent les mentions antérieures « usage inconnu » ; ils ne
prétendent pas identifier tous les chemins d’affichage du moteur de match.
ROM originale SHA-256 eac6593227e02a78e69a0954a3fa1b22c8e7bac400891e4eac8341faf78e8968.

- Overlay 15 : 0x02136034 (coiffure), 0x02136088 (visage), 0x021360DC
  (corps) choisissent le caractère s si le paramètre de version vaut 1,
  sinon b. Les chemins p%ch/f/b.pkb sont aux adresses 0x02168720,
  0x02168754, 0x02168788. Le loader commun 0x02148C70 transmet le mode.
- ARM9 0x0208C188 → 0x0208C1D4 → 0x02148C70 : le quatrième argument
  de la première fonction fournit le paramètre de version au loader.
- Les appels directs menus passent 1 : overlay 42 à 0x021697B0
  (binder), 46 à 0x0216B268 (menu_equip), 53 à 0x021693A4
  (menu_special_comand), 57 à 0x02169398 et 0x0216D9FC (uniform,
  wc_uniform). Les ressources de ces overlays permettent d’identifier
  les menus. C’est une preuve statique, pas une capture de leur exécution.
- La commande de script 0x301F est dispatchée vers 0x02153470 par
  0x0214C334/338. Son troisième argument est transmis via 0x0205A768.
- command.dat +24 (u32) référence des clés act : 289 correspondances.
  Technique 143 Tornade de feu → act100020 : acteur 1 mode1/S.
  Technique 453 (variante) → act100029 : acteur 1 mode1/S.
  Technique 120 Le mur → act102000 : acteurs 1 et 2 mode1/S.
  Technique 131 Taureau furieux → act102100 : acteur 1 mode2/B,
  acteur 2 mode1/S. Une même technique peut donc demander B et S.
  Sur ces scripts : 404 chargements S et 126 B (références comptées
  par technique ; les scripts partagés peuvent être comptés plusieurs fois).

Reproduction : tools/investigate_character_versions.py (lecture seule,
contrôle des instructions du loader avant interprétation des modes).
Ne pas traduire les lettres B/S en mots supposés ni présenter une règle
universelle « B = match, S = technique ». Pour un futur personnage modifié
de bout en bout, prévoir les deux versions si ses différents affichages
doivent tous utiliser la nouvelle apparence. Le panneau actuel compose
une version à la fois ; ce choix est une limite de l’outil.

### Catégories regroupées et export B + S

La sélection utilise maintenant une catégorie unique par type (visage, coiffure,
gabarit, chaussures). Les identifiants affichés sont l’union des deux banques :
une pièce présente seulement en S reste accessible. Le choix est indépendant
de la version d’aperçu. Les boutons Vue B / Vue S changent la pièce ou l’ensemble
affiché sans remplacer la sélection du personnage. Si une version manque,
l’aperçu l’indique explicitement et ne lui substitue pas l’autre en silence.
Exports natifs individuels et ensembles : les variantes B et S existantes sont
exportées automatiquement, avec leurs textures de référence. Le manifeste liste
les variantes présentes et absentes. Export Blender individuel : un sous-dossier
par variante. Export d’ensemble toujours constitué de pièces natives séparées.
Cela remplace l’ancienne contrainte de choisir une version dans le catalogue.
Validation : neuf tests catalogue/rendu ; contrôle du panneau (six catégories,
vues de l’ensemble B/S, sélection conservée, export des deux variantes,
export d’une pièce uniquement S) réussi.

### Export directement ouvrable dans Blender

Le bouton d’export de l’ensemble crée maintenant Personnage_B.blend et
Personnage_S.blend à la racine du dossier, pour chaque version complète.
Les trois pièces sont importées dans une seule scène, collections visage,
coiffure et gabarit, avec les mêmes transformations de repos que l’aperçu.
Les armatures restent séparées ; aucune animation commune ou réinjection ROM.
Les images sont intégrées au blend (tenir compte du chargement paresseux des
images Blender : packed_file peut exister alors que has_data vaut False).
« Exporter la pièce » produit aussi des .blend à la racine ; « Formats natifs
du jeu » conserve l’extraction native. « Convertir un ancien export » reconstruit
un ensemble à partir du manifeste et de la ROM chargée, après vérification de
son empreinte, dans un nouveau sous-dossier Pour_Blender sans écraser l’ancien.
Validation réelle : création B/S puis réouverture dans Blender en arrière-plan,
présence des maillages, images intégrées et décodables, alignement visage/tête.
Blender lancé avec factory-startup pour isoler les tests des extensions utilisateur.

### Plusieurs textures sur un même visage : confirmé dans les modèles natifs

Audit des 1707 modèles de visage de chaque banque : pbf contient 1389 modèles
avec une texture, 316 avec deux et 2 avec trois ; psf contient respectivement
1387, 318 et 2. Il s’agit du nombre de noms de textures distincts référencés
par les matériaux, pas du nombre de versions B/S ou d’expressions.
Exemple : William Glass, clé 1200, matériaux face00_0012_ / face01_0012_,
textures face00 / face01, palettes face_pl / op_pl, dans B et S.
Les clés 28200 et 28600 ont trois matériaux et trois textures dans les deux banques.
Conversions des six exemples B/S : toutes les textures présentes dans le GLB,
aucun avertissement de l’aperçu. Le format natif ne limite donc pas le visage
à une seule texture. Cela ne valide pas encore le futur réimport d’un modèle
personnalisé dans une ROM ni une limite maximale de textures autorisées.

### Premier réimport de tête personnalisée — Harper Evans (21 octobre 2026)

Pipeline tools/blender_character_extract.py + tools/character_model_import.py.
Lecture en arrière-plan du .blend enregistré, sans réécrire la scène utilisateur.
Collections requises : visage, coiffure et gabarit (celui-ci sert uniquement à
retrouver l’ancrage head). Extraction du maillage de repos en coordonnées locales
de tête, UV par coin, matériaux et pixels. Les textures multiples sont acceptées
avec une image par matériau, dimensions DS en puissances de deux ; palettes
16 ou 256 couleurs et transparence binaire. EXTEND/REPEAT conservés.
Compilation GX par matériau, triangles/quadrilatères, squelettes et inv-binds
des modèles natifs 100 conservés ; nouvelles géométries rigides à l’os de tête.
Les versions B et S reçoivent le même travail artistique, avec leurs structures
natives respectives. TEXT0 embarqué, noms face00/face01/head00 et palettes natives.
Pas d’import générique du corps, de skinning pondéré ou d’animation personnalisée.

Attribution d’un nouvel ID d’apparence non utilisé (Harper : 3000) et insertion
dans les quatre banques pbf/psf/pbh/psh, sans remplacer un bloc existant.
Le champ unitbase +0x44 choisit aussi les portraits/icônes : copies des portraits
fac/fab et icône ih du modèle 2D sous le nouvel ID. Les sprites 2D +0x48/+0x4A
restent ceux du modèle. Un importeur optionnel prend désormais un portrait PNG
64×64 et une icône PNG 32×32, convertit chacun en palette DS (15 couleurs visibles
+ transparence), puis les place sous l'ID d'apparence privé du joueur. Si aucune
tête Blender n'a été importée, l'outil attribue un nouvel ID et copie aussi les
quatre modèles 3D du modèle choisi : le portrait ne peut pas rendre la tête 3D
introuvable. L'interface affiche les PNG choisis et vérifie leur format avant la
compilation. Pour les sprites de carte, le Studio exporte toutes les frames du
modèle en atlas PNG (8 colonnes, taille de case calculée), puis peut réimporter
un atlas modifié sans perdre les directions ni les animations. Le moteur 2D
du jeu conserve les dimensions et décalages de chaque frame ; l'importeur
réattribue les données de pixels, met à jour les offsets, crée une palette
privée et un ID de sprite privé dans `pch`/`pph`, puis lie le joueur via
`unitbase +0x48/+0x4A`. L'atlas est limité à 15 couleurs opaques plus la
transparence, comme le format natif. La tenue de map reste celle choisie par
le jeu. Les exports de 72 frames d'un modèle natif ont été réimportés et
relus sans différence de pixels ; la ROM écrite a aussi été relue avec succès.
L'explorateur d'assets exporte maintenant les 72 frames des blocs de tête
`pch` et de corps `pcb` en atlas PNG, ainsi que les palettes en PNG. Les anciens
fichiers `.bin` bruts ne sont plus créés dans l'export destiné à l'utilisateur.
Un éditeur plus rapide évite de dessiner les 72 frames : le Studio choisit une
forme de tête `pch` existante, propose les palettes `pph` déjà utilisées avec
cette forme et permet de modifier les 15 couleurs visibles en cliquant sur
l'aperçu ou sur un nuancier. Le choix de forme seul réutilise le sprite et la
palette du jeu ; une recoloration crée uniquement une palette privée et règle
`unitbase +0x48/+0x4A` pour le nouveau joueur. Tous les mouvements natifs
restent identiques. L'atlas PNG manuel reste une option avancée distincte.
Pour les portraits et icônes, le Studio peut ouvrir une image plus grande,
éventuellement retirer le fond blanc relié au bord, recadrer sans déformer les
proportions et produire le 64×64 ou 32×32. Une fenêtre montre le résultat après
conversion à la palette DS, agrandi en pixels nets et à sa taille réelle, avec
deux méthodes de réduction et une marge réglable. La fenêtre propose jusqu'à
32 couleurs candidates ; l'utilisateur choisit celles à garder (15 maximum)
et voit aussitôt le résultat. « Exporter le PNG pour retouche… » enregistre
l'image finale avec sa transparence. Après retouche dans un éditeur d'images,
le bouton « Choisir… » du portrait ou de l'icône réimporte ce PNG à sa taille
native. Tant que l'image retouchée reste à 15 couleurs visibles ou moins,
l'import préserve ses couleurs et ses pixels. Rien n'est retenu avant
« Utiliser ce résultat ». Le PNG approuvé est inclus dans le JSON du projet ;
à la compilation, un fichier temporaire est créé dans l'espace isolé et
supprimé avec lui. Le fichier source reste intact.
Les banques de corps, textures de tenue et animations ne sont pas modifiées.

## Cohérence des têtes dans les écrans du jeu

La fiche/les dialogues utilisent le portrait `face2d/fac` (64×64) ; le modèle
en match et dans l'index 3D utilise `model/char` ; la carte utilise la tête
animée `spr/char/pch` et sa palette `pph`. La petite miniature de l'index
vient de `pic3d/ih`, reliée par `unitbase +0x44`. Sur les 1 010 joueurs
recrutables d'origine, l'identifiant du joueur, `unitbase +0x44` et la clé
`pic3d/ih` coïncident. Harper avait joueur 2931 et visage/icône 3000 : sa
miniature marchait dans l'index, mais restait absente chez Hillman et dans
la liste des joueurs. Le Studio aligne maintenant les ressources complètes
du visage sur l'identifiant du nouveau joueur. Une ROM Harper alignée a été
construite et contrôlée statiquement ; l'affichage Hillman attend encore une
vérification en jeu. La sauvegarde `saves/test_luca.sav` est valide (CRC OK) et
le bit de présence de Harper est activé : elle n'explique pas à elle seule
l'icône vide. Les 1 008 recrues natives contrôlées ont également
`unitbase +0x4A` (palette 2D) égal à l'identifiant joueur ; Harper avait
2931/3000. Le Studio copie maintenant la palette sous 2931 et aligne ce champ
sans modifier la sauvegarde ni les couleurs. `pic3d/ih` ne suit pas automatiquement la
palette `unitbase +0x4A` : sans correction,
elle garde la couleur du modèle d'apparence même si la tête sur la carte change.
Le Studio la reconstruit désormais depuis la première image de la tête animée
finale lorsque l'utilisateur n'a pas fourni d'icône PNG explicite. Une icône
dessinée par l'utilisateur garde la priorité. Les autres icônes et le portrait
ne sont pas touchés. `face2d/fab` ne contient pas de clé pour Harper, Euan ni
Mark dans la ROM contrôlée ; il ne sert pas à cette miniature.

Gabarit : overlay15 0x021360DC assemble le nom p%cb%02d%02d%02d.nsbmd_
avec wearset[8], unitbase[0x54], unitbase[0x4E]. Clé = wear[8]*10000 +
unit[0x54]*100 + unit[0x4E]. Le record de tenue utilisé dépend de l’équipe/de
la scène, pas nécessairement de la tenue par défaut +0x50. Ne pas confondre
0x53 (âge) avec un gabarit. Voir player_profile.body_model_key.
Dans les 2063 fiches d'origine, sept couples ([0x54],[0x4E]) sont utilisés :
(0,0) Mark, (0,1) Axel (col relevé), (0,4) Jim (grande taille),
(0,5) Nelly (gabarit fille), (1,0) Jack,
(1,2) Peter, (2,0) Tod. Le Studio les propose séparément du modèle de tête,
en filtrant ceux dont le corps 3D B/S manque pour la tenue de référence.
Le sprite 2D utilise la variante de corps 1 seulement pour [0x54]=1 ; les
valeurs 0 et 2 partagent la variante 2D standard. Pour les sprites 2D complets,
le corps est déjà dessiné avec la tête et ne peut pas être changé par ce choix.
Dans la fiche joueur, « Vérifier les images… » ouvre toutes les images de tête
du modèle ou de l'atlas PNG chargé : sélection individuelle, zoom et lecture
en boucle de quatre images. Le PNG chargé est montré après conversion de
palette DS, comme lors de la compilation. Ces groupes de quatre sont des
repères de contrôle visuel ; leurs noms et usages exacts dans le jeu ne sont
pas encore attribués.
Le bouton « Voir en 3D… » de la fiche joueur affiche le corps natif choisi,
avec les textures de la tenue de référence, en vues B et S. Il peut aussi
assembler le visage et la coiffure natifs du modèle d'apparence avec ce corps ;
un mode « Corps seul » reste disponible. Il se met à jour quand le gabarit ou
le modèle d'apparence change. Si un fichier Blender est choisi, l'aperçu
assemble directement son visage et sa coiffure sur ce corps avant compilation.
Les textures y gardent leurs couleurs d'origine ; la compilation les adapte
ensuite au format DS. La tenue d'équipe en match peut employer une autre ligne
de `wearset.dat`.

Studio : champ « Tête 3D personnalisée » dans Apparence, sauvegardé dans le
projet sous custom_head_blend ; import après création des joueurs et maps.
Copie de travail et publication atomique de la ROM. Le save sélectionné existant
est désormais prioritaire sur SAVE_SRC, pour conserver le roster utilisateur.
Pour les nouveaux joueurs à tête personnalisée, native_challenge_team=True
garde la clé du défi dans 101..270 (Harper : 161) au lieu d’une copie hors plage.
Les autres joueurs ne sont pas retirés de cette équipe, insertion idempotente.

Projet rom/projets/HarperEvans.json : nouveau joueur ID2939, index2072, profil
provisoire repris de Mark, lieu de test vallée enneigée à Hokkaïdo. Base =
rom/build/mod_complet.nds, sorties test_harper.nds et saves/test_harper.sav.
Source .blend : JoueursPersos/Personnage_3D/Personnage_B.blend.
Rapport + aperçu relu depuis la ROM : JoueursPersos/HarperEvans/.
Vérifications : anciens slots unitbase, tous anciens blocs de tête, corps,
textures de tenue et animations conservés ; ARM9 inchangé ; roster de la save
source conservé ; modèles B/S relus par Apicula et aperçu texturé inspecté.
Tests d’import/isolement, défi natif idempotent, régressions compilation et UX
réussis. Harper 3D et les icônes de la ROM corrigée ont été validés en jeu par
l’utilisateur. Sortie actuelle : rom/build/test_harper_corrige.nds. La correction
de l’en-tête ih.pkh préserve le demi-mot supérieur à +0x12 (indicateur de format).
La base de travail conservait aussi l’ancien détour de la porte 8 de mr10b05
vers mr99i03 ; le Studio restaure ce cas précis depuis la ROM d’origine avant
une nouvelle compilation. ROM Harper avec sortie Hokkaïdo restaurée :
rom/build/test_harper_hokkaido.nds. La sauvegarde test_harper.sav n’a pas changé.

Guide du fichier Blender pour le champ « Tête 3D personnalisée » :
- Trois collections portant exactement les noms minuscules `visage`, `coiffure`
  et `gabarit`. Les noms des objets, matériaux, images et armatures sont libres.
- `visage` et `coiffure` contiennent chacun un seul maillage à importer ; les
  formes personnalisées des os sont ignorées. On peut placer une écharpe ou un
  accessoire attaché à la tête dans le maillage du visage.
- `gabarit` contient une armature de référence avec un os nommé exactement
  `head`. Elle fixe l’origine et l’orientation de la nouvelle tête ; son corps
  et sa géométrie ne sont pas importés.
- Les deux maillages ont des UV actifs et uniquement des triangles/quadrangles
  d’aire non nulle. Plusieurs matériaux sont permis ; chaque matériau utilisé
  possède exactement un nœud Image Texture avec une image accessible. Les images
  ont des dimensions 8, 16, 32, …, 1024 pixels sur chaque axe.
- Les modificateurs géométriques doivent être appliqués. Le modificateur
  Armature est accepté. Enregistrer le `.blend` avant la compilation.
- La tête est actuellement rigide sur l’os `head` ; les poids de peau détaillés
  ne sont pas importés. Une même géométrie est compilée en modèles B et S. Le
  corps, le gabarit, les animations et les images 2D viennent du modèle choisi
  dans le Studio.

Recrutement via lieux à équipe spéciale : certaines scènes affichées dans la
liste (ex. Lugubre ID43 devant la gare de Tokyo) pointent vers les clés 495–498,
absentes de team.dat. L'injection quittait alors le fil de compilation par
SystemExit, sans fenêtre d'erreur et sans remettre l'état de compilation à zéro.
Le Studio choisit maintenant une équipe de défi native du même lieu (pour ID43,
équipe 118 de Noble dans mr02b07), remplace la référence dans le script du
nouveau joueur et y insère son ID une seule fois. La position de rencontre et
les textes du modèle ID43 restent ceux de la gare. Les erreurs d'injection sont
désormais des ValueError affichées par la compilation. Vérification complète du
projet College + destination de carte + 3 PNJ + Harper sur ROM d'origine :
rom/build/test_college_harper.nds, saves/test_college_harper.sav, succès en 91 s.
La porte 8 de Hokkaïdo pointe vers mr10b06. Test en jeu à faire pour le défi.

Projet CollegeDavidEvans+PNJ+HarperEvans : Hillman ne trouve pas Harper après
une compilation pourtant réussie. Deux causes dans usearch : le modèle de
rencontre Lugubre ID43 donnait les conditions de recherche d'une équipe spéciale
(clé 496), et « Harper » était déjà le nom court de Harry Harper ID599 dans la
ROM d'origine. La scène/position et les textes restent ceux d'ID43, tandis que
la ligne de recherche reprend les conditions de Noble ID364 (même map mr02b07,
équipe 118). Si le nom court est déjà utilisé, seule la clé de recherche chez
Hillman prend le nom complet unique « Harper Evans » ; la fiche du joueur garde
« Harper ». Projet mis à jour avec search_model_id 364. Compilation isolée du
projet exact : rom/build/test_college_harper_recrutement.nds et copie de save
saves/test_college_harper_recrutement.sav. Contrôle structurel des champs usearch,
de la scène et de la sauvegarde OK ; validation chez Hillman à faire en jeu.

Transfert d'un joueur entre projets : sélectionner sa fiche dans la liste du
projet, puis « Exporter le joueur ». Le fichier `.ie2perso` contient la fiche,
le portrait, l'icône, l'atlas 2D et le fichier Blender utilisés par ce joueur.
« Importer un joueur » recopie ces fichiers dans `rom/projets/personnages` et
ajoute la fiche au projet courant. Les images préparées intégrées à la fiche
sont également conservées. Une map de recrutement personnalisée reste une
dépendance du projet et doit être importée séparément.

## Chaussures et gants (analyse des tables, non testée en jeu)

- `shoesinfo.dat` (640 octets) : 80 lignes de 8 octets = numéro de modèle de chaussure (octet +1, 0 à 79, quelques
  permutations autour de 15 à 28) puis deux couleurs BGR555. Sur 79 lignes sur 80 les deux couleurs sont identiques
  (`0x1D4E`, `0x4547`) : la table ne fait donc varier que le modèle, pas la teinte.
- `palshoes.dat` (92 octets) : 23 paires de couleurs, presque toutes les mêmes `0x1D4E` / `0x4547`.
- `gloveinfo.dat` (1120 octets) : 35 palettes de 16 couleurs BGR555 distinctes (32 octets chacune).
- `palglove.dat` (24 octets) : 12 couleurs, probablement une palette de base commune.
- Lien avec un personnage : inconnu. Les champs de `wearset.dat` (12 octets par ligne) ne sont décodés que pour le
  groupe de corps (octet +8) ; l'octet qui désignerait les chaussures ou les gants n'est pas identifié.
  Conséquence : un éditeur de chaussures et de gants demande d'abord de retrouver ce lien (comparer des lignes de
  `wearset.dat` ayant des chaussures ou des gants différents en jeu), puis un test en jeu.

Test en jeu (ROM `rom/build/test_chaussures_gants.nds`, 2026-10-30) : toutes les couleurs de `gloveinfo.dat` et
`palglove.dat` passées en magenta → les gants du gardien changent de couleur (**confirmé**). Les deux couleurs de
`shoesinfo.dat` / `palshoes.dat` passées en rouge et jaune → les chaussures ne changent pas : leur couleur vient des
textures (BTX0), pas de ces tables. Reste à trouver quelle palette de gants (parmi 35) est utilisée par quelle ligne
de tenue ou quelle équipe.

Vérification (2026-10-30) : chaque modèle de chaussure (`pbs`/`pss`, 226 modèles chacun) contient sa propre texture
`shoes00` 16×16 en 16 couleurs avec sa palette `shoes00_pl`. Les deux couleurs de `shoesinfo.dat` ne correspondent à
aucune couleur de ces palettes. ROM de test `rom/build/test_chaussures_texture.nds` : palettes de toutes les chaussures
passées en dégradé de rouge (indice 0 conservé). À confirmer en jeu.

**Confirmé en jeu** (`test_chaussures_texture.nds`, 2026-10-30) : toutes les chaussures passent en rouge quand on
change la palette `shoes00_pl` de la texture dans `pbs`/`pss` → la couleur des chaussures est bien dans ces modèles.

Code (overlay 15) : `0x021361A8` forme le nom `p%cs%02d%02d%02d.nsbmd` avec la ligne d'indice *n* de `shoesinfo.dat`
(octets +0 et +1 de la ligne de 8 octets) puis `unitbase[0x54]`. Cet indice *n* vient de l'appelant `0x02148C70` :
valeur fixe `0x17` (23) dans un cas, sinon un demi-mot à +0x2A d'un enregistrement retrouvé par `0x02077BA4`
(non identifié). Pour un éditeur par joueur, il reste à identifier cet enregistrement.

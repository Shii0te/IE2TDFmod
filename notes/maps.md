# Format des maps (en cours, 2026-10-14)

## Correctif minimap / caravane (2026-10-15)

### Retour en jeu et version v2

- Retour suivant : **v2 validee en jeu, plus aucun PNJ parasite**.

### Premier ajout de PNJ (test en jeu en attente)

**Retour utilisateur : la premiere ROM `test_ma_map_pnj.nds` donne un ecran noir
a l'entree. Ne plus utiliser la creation 3058 dans INIT.** Hypothese de travail :
attente du chargement de l'acteur au mauvais stade. 3058 (`02153C9C`) cree l'acteur
et attend le bit 0x10 via `0205C230`. L'echec en jeu est confirme; la cause exacte
reste a confirmer avec le test suivant.

- Correctif suivant : `tools/add_map_npc.py` produit desormais
  **`rom/build/test_ma_map_pnj_v2.nds`**, en repartant de la v2 sans PNJ validee.
  Aucun changement de INIT 25042700. Ajout **NPCSet 25022700 = 25020000 + A2700**,
  absent d'origine pour la caravane. Le moteur distingue MapSetting (base25040000)
  et NPCSet (base25020000), comme le montrent les fonctions initiales des scripts
  communs (ex. eve21010000, records1..25).
- NPCSet reprend le conteneur valide de la gare 25021550 (39 enregistrements),
  conserve declaration fonction1/label8192 et portee racine6001/6002; neutralise
  conditions de chapitre et anciens acteurs, garde uniquement creation8,
  position9, rotation10 pour l'agent1751. EVET ajoute a la meme cle, vide comme
  celui du modele (4 octets nuls).
- Verification : deux tests passent (portee/type/position, insertion d'archive),
  ROM relue : toutes les anciennes entrees eve/evet gardent leurs offsets/tailles,
  tous les octets des anciens pkb sont conserves; seule nouvelle cle25022700.
  Minimap, INIT, autres fichiers et code restent identiques a la v2 fonctionnelle.
  **Chargement, apparition et dialogue encore a confirmer en jeu.**

Historique de la premiere tentative (invalidee par le test d'ecran noir) :

- `python tools/add_map_npc.py` part de la v2 validee et produit
  `rom/build/test_ma_map_pnj.nds`. Premier sujet : **Agent gare 1**, ID personnage
  **1751**, sprite hors match **706**, instance 0, position DS **(3.5,0,10)**,
  orientation 180 degres. Parametres `--character`, `--instance`, `--x`, `--y`,
  `--z`, `--direction`; pas de nouveau personnage ni nouvelle apparence a ce stade.
- Sequence reprise des PNJ ordinaires de `eve[25021550]` : **3058**(ID, instance)
  cree le personnage via unitbase, **305A**(ID, instance, x,y,z) le positionne,
  **305C**(ID, instance, angle) l'oriente. Positions et angle : fx12 (x4096).
  Types SSD 305A : `11 22 02 00`; 305C : `11 02 00 00`.
- Ces commandes occupent les anciens commentaires 49..55 de `eve[25042700]`.
  Les tailles internes sont redistribuees, mais taille totale, ids, commandes avant
  et apres le bloc, en-tete et minimap restent identiques. Aucun ancien PNJ retabli.
- Dialogue existant de l'agent : **eve/evet[26001751]**, conserve tel quel. Le
  declenchement automatique de l'interaction sur la nouvelle map reste a confirmer.
  Aucun dialogue personnalise n'est encore injecte. Les variantes d'instance ont
  des scripts distincts (ex. 26001679,26011679...); ne pas supposer que toutes existent.
- Tests : `tools/test_add_map_npc.py` (types, coordonnees signees, ids, conservation
  des autres commandes, refus d'ecraser des slots deja utilises). ROM relue : seuls
  eve.pkh/pkb changent et une seule cle redirigee, INIT=25042700. Ne pas annoncer
  l'apparition ni l'interaction comme validees avant le retour de l'utilisateur.

### Details de construction de la v2

- L'utilisateur confirme : **deplacements minimap parfaits**, source bleue disparue,
  PNJ toujours presents. Garder exactement origine=(128,136), echelles=(4,16/3).
- Nouveau PNG fourni au meme emplacement `rom/export/ma_minimap.png`, integre
  dans `rom/build/test_ma_map_minimap_v2.nds` (ancienne ROM de test conservee).
- PNJ restants : trois groupes explicitement commentes `キャラバン…配置`
  (placements de caravane), dans les scripts communs recopies dans les evenements.
  Creation **0x3058**, position **0x305A**, rotation **0x305C**; ids 1301/1105/1118,
  groupe 26. Le callback de nettoyage utilise deja **0x3059** pour les retirer.
  Dispatch overlay 15 : 3058->02153C9C, 3059->02153F94, 305A->02153E8C.
- Option `--remove-caravan-crew` : uniquement apres ces commentaires et pour les
  ids/groupe attendus, remplace creation par retrait 3059, puis position/rotation
  par commentaires sans argument. Conserve ids, tailles, flot et autres commandes.
  Traite les copies de ces blocs dans **1251 scripts / 3753 blocs**, sans modifier
  globalement les opcodes du moteur ni les autres apparitions de ces personnages.
- Commande reproductible : `python tools/fix_test_minimap.py --output
  rom/build/test_ma_map_minimap_v2.nds --remove-caravan-crew` (sur une seule ligne).
- Verification : test cible `tools/test_minimap_fix.py` passe; ROM relue, chaque
  script modifie compare au correctif attendu, aucun changement hors archives
  eve/map2d; script INIT identique octet pour octet a celui valide par l'utilisateur;
  minimap egale a l'encodage du nouveau PNG. **Retrait des PNJ v2 a confirmer en jeu.**

### Investigation et premiere version

- **mr99i03 n'est pas une map de test vide** : `SCRIPTINFOMAP.TXT` la nomme
  « イナズマキャラバン内部 » (interieur de la Caravane Inazuma). Pas de bloc mrobj
  a sa cle : absence de mrobj ne signifie donc pas absence de PNJ.
- Le script eve **25042700**, evet associe « Caravane Inazuma », contient enreg. 13,
  opcode **0x4037**, n=8 : `(mode, nom image, type affichage, origine X, origine Y,
  echelle X fx12, echelle Z fx12, drapeau)`. Nom image : `mr99i03_mn`.
  Valeurs originales : origine=(124,140), echelles=(47858,47945)/4096,
  soit environ 11.7 pixels par unite monde. `mapidx.dat` A/B ne contient pas ces echelles.
- Trace code : overlay 15 `0215F86C`, dispatch 0x4037 `0214D4A4`, stockage
  global `020D3FC4+64..70`; overlay 0 copie vers objet minimap +1C8..1D4
  (`02109840`), conversion monde->image `02109D68`. Formule a l'arrondi pres :
  `u=origineX+x*echelleX`, `v=origineY+z*echelleZ`; le scrolling vient ensuite.
- **Index de palette 0 transparent** sur fond DS 4bpp. L'ancien encodeur mettait
  le blanc a l'index 0 : les lignes blanches deviennent noires/transparantes en jeu.
  Encoder maintenant sur 15 couleurs et decaler les indices de +1. Le PNG source
  `ma_minimap.png` contient 760 couleurs : une perte par quantification demeure.
- `tools/fix_test_minimap.py` lit **la ROM deja construite**, ne touche pas
  `rom/extracted`, et produit `rom/build/test_ma_map_minimap.nds` + apercu PNG.
  Premiere calibration **experimentale, non validee en jeu** : origine=(128,136),
  echelles=(4,16/3), reglables en arguments. Elle n'est pas une calibration mesuree
  pixel par pixel : le PNG a ete dessine a la main.
- Ce correctif neutralise les enregistrements 49..55 du script 25042700
  (creation/configuration du PNJ local) en commentaires sans argument, sans changer
  les ids ni les tailles. **Les placements de personnages des scripts communs
  ne sont pas neutralises**; leur presence et celle de la source restent a tester.
  Le nom affiche reste « Caravane Inazuma ». Ne pas annoncer un nettoyage complet.
- Verifications hors jeu : encodage/decompression exacts, aller-retour image sur
  15 couleurs BGR555, aucune utilisation du pixel 0 dans les tuiles. Une validation
  emulation reste necessaire; charger la nouvelle ROM et reentrer dans la map
  depuis la vallee (eviter un savestate contenant deja les anciennes ressources).

Outil : `python tools/map_info.py <K>` liste toutes les ressources d'une map (ROM originale).

## Identité d'une map

- Nom : `mrAAxNN` (AA = région 01-17, x = `b` extérieur / `i` intérieur / `d` donjon..., NN = numéro). Ex. `mr02b05`. 210 maps.
- Clé numérique **K** (4707 … 358203). Exemples vérifiés : `mr01b07` = 4707, `mr01i27` = 5427, `mr01i29` = 5429, `mr02b02` = **8302** (script `mdjd` de 8302 cite `mr02b02m01.imd`…). Hypothèse : K = 100 × (préfixe de groupe) + NN (47 pour mr01b, 54 pour mr01i, 83 pour mr02b) ; à confirmer pour les autres groupes.
- **Règle nom → K (vérifiée sur les 210 maps, `tools/map_names.py`)** : `K = 100 × (11 + 36 × AA + L) + NN`, avec AA = région (2 chiffres), `L = ord(lettre) − ord('b')` (b = 0, d = 2, i = 7), NN = numéro. Ex. `mr02b05` → 100×(11+72+0)+5 = 8305 ; `mr16i03` → 59403 ; `mr99b01` → 357501. Les régions sont espacées de 3 600 (36 lettres possibles par région). Une nouvelle map peut donc prendre un nom libre (ex. `mr98b01` → K = 353 901) et ses clés se calculent.
- Deux maps (9003 et 9013) citent deux noms dans leur `mdjd` (mr02i03/mr02i14 et mr02i01/mr02i13) : ces scripts référencent aussi une map voisine.
- `data_iz/logic/mapidx.dat` : 512 entrées de 12 octets `(nom 8 octets nul-terminé, u16 A, u16 B)` ; 192 maps nommées. Rôle de A (1180, 1450…) et B (45-101) non identifié ; chargé en mémoire par `FUN_020c0700` (aucun appel direct trouvé).
- Les scripts d'événements citent la map par son nom (`mr02b05` dans le bloc `evet`) et par un entier (`MapSetting : %8d`, probablement K).

## Ressources d'une map (6 archives .pkh/.pkb, blocs compressés LZ10)

Formule des clés (vérifiée sur les 4 premières maps) :

| Archive | Clé | Format du bloc décompressé |
|---------|-----|----------------------------|
| `model/obj/fr/mr_nsbmd` | `(36K+22)×100 + n`, n = 1, 2, … (map 8302 : 5 modèles) | **BMD0** : modèle 3D natif DS (NSBMD) |
| `model/obj/fr/mr_nsbtx` | K | **BTX0** : textures natives DS (NSBTX) |
| `model/obj/fr/mr_bcd` | `36K + 10` | `BCD\0` : grille de collisions probable (6 572 octets pour 8302) |
| `script/fr/mr_mbld` | K | `SSD\0` : script (même format que les événements) |
| `script/fr/mr_mdjd` | K | `SSD\0` : liste les modèles par nom (`mr02b02m01.imd`, `mr02b02a.imd`…) et leurs paramètres |
| `map2d/fr/map2d` | K | format maison (en-tête `03 00 00 00 20 00 00 00 20 00 00 00 40 00 00 00`) : carte 2D de l'écran du haut |

Les modèles et textures étant des formats Nintendo standards, des modèles Blender peuvent être exportés en NSBMD/NSBTX par des outils tiers (à choisir et tester).

Code (Ghidra) : chemins chargés par l'ARM9 (`0x0208E244`) pour nsbmd/pac/nsbtx, et par l'overlay 0 pour `mr_mbld` (`0x021062C8`), `mr_mdjd` (`0x02107828`), `mr_bcd` (`0x02113950`) et `map2d` (`0x021093D0`, `0x02109F48`).

## Textures des maps (BTX0) — lecteur validé

`tools/btx0.py` (liste / export PNG) décode les BTX0. La map `mr10b05` (K = 37105, Hokkaido, vallée enneigée) donne 22 textures : sapins enneigés, neige, glace, arbre mort, planches. L'export est visuellement correct.

Structure : en-tête `BTX0` (+0x10 = offset du bloc `TEX0`, ici 0x14). Dans `TEX0` : +0x0C u16 taille des textures / 8, +0x0E u16 offset du dictionnaire de textures, +0x14 offset des données de textures, +0x24 / +0x28 données et infos 4x4 compressées, +0x30 taille des palettes **en blocs de 8 octets** (bit 31 = drapeau à ignorer), +0x34 offset du dictionnaire de palettes, +0x38 offset des données de palettes. Dictionnaire Nitro : octet 1 = nombre n ; u16 à +6 = distance jusqu'à l'en-tête des entrées (u16 taille d'entrée, u16 taille du bloc) ; entrées de textures `(u16 offset/8, u16 paramètres, u32)` avec paramètres : bits 4-6 largeur (8<<n), 7-9 hauteur, 10-12 format (1 A3I5, 2 pal4, 3 pal16, 4 pal256, 5 4x4, 6 A5I3, 7 direct), bit 13 couleur 0 transparente ; entrées de palettes `(u16 offset/8, u16)` ; noms de 16 octets après les entrées. Couleurs en BGR555.

`tools/mapmod.py` remplace un bloc d'archive (recompression LZ10, nouveau bloc ajouté en fin de `.pkb`, entrée du `.pkh` mise à jour). Commande `tint` : inverse rouge/bleu des palettes d'une map (test visuel) ; `restore` remet `mr_nsbtx` d'origine.

## Inconnues à lever

1. Comment une porte / sortie désigne la map de destination (pas dans `mdjd` : aucune clé d'une autre map n'y figure). Piste : scripts `eve` (commande `MapSetting`).
2. Le rôle exact de `mapidx.dat` (A, B) et de `mr_pac`.
3. Format de `bcd` (collisions) et de `map2d`.
4. Ajouter une map = ajouter une clé K dans les 6 archives (+ éventuellement `mapidx.dat`, script d'accès). Plan : cloner une petite map existante sous une nouvelle clé pour valider le circuit, puis remplacer ses modèles.

## Piste porte → map de destination (2026-10-14, suite)

- MapSetting : %8d n'est **pas** une commande du code : c'est un libelle (■ en Shift-JIS) dans les blocs evet, qui ne sont que des tables de textes (id, type 1 = commentaire/message, type 2 = nom de ressource). La logique est dans les blocs eve de meme cle (format SSD, 3 459 blocs, 317 codes de commande). 	ools/ssd_scan_maps.py : aucun argument ne ressort clairement comme cle de map (les coincidences sont du bruit).
- Dans le code : Map_LoadMbld (overlay 0,  21062c8) n'a qu'un appelant, Map_LoadResources ( 2102e78), lui-meme appele par  2104808. Il lit la map dans une structure de l'etat de jeu a l'offset +0x588 (GameState_GetMapInfo,  209df34), pas dans un argument direct.
- Prochaine etape : trouver qui ecrit cette structure ( 2104808 et ses appelants), puis la commande de script qui la remplit. Ecrit probablement aussi dans la sauvegarde.

## RESOLU : les sorties d'une map (2026-10-14)

- **Les portes ne sont ni dans eve ni dans le code** : elles sont dans le script mbld de la map. Apres les enregistrements SSD (le dernier finit a l'offset donne par l'en-tete, +0x10 = 0x4d8 pour 8302, la taille du bloc d'enregistrements etant au +0x08), il y a une **table de noms** : entrees [u16 id d'enregistrement][u16 parametre][u32 0x14][nom de map, 12 octets nul-termine].
- L'id d'enregistrement designe un objet du meme script (ex. 8 et 9 : enregistrements  x4027 de 124 octets = objets de sortie ; 22 : enregistrement  x4021 de 116 octets). Exemple mr02b02 : enreg. 8 -> mr01i02, enreg. 9 -> mr02b13, enreg. 22 -> mr02i11 ; enreg. 5 -> la map elle-meme (point d'arrivee / apparition). Le parametre (12, 12, 7) reste a interpreter.
- Controle : 	ools/map_exits.py lit les 349 sorties des 210 maps ; 312 sont reciproques (la map de destination cite l'origine). Certains interieurs (ex. mr01i02) n'ont pas de mbld propre.
- MapSetting : %8d n'est qu'un libelle (code  x3070, marqueur de commentaire) dans eve/evet : ces blocs servent aux evenements d'histoire, pas aux portes.
- **Pour brancher une map clonee** : ajouter une entree dans la table de noms du mbld de la map voisine (et le reflet dans le mbld du clone), avec un objet de sortie correspondant. Reste a tester en jeu.

## Sorties : redirection VALIDEE en jeu, arrivee = champs de l'objet de sortie (2026-10-14)

- Test : sortie de mr10b05 redirigee vers mr02b02 -> le joueur arrive bien dans la tour (la table de noms de mbld suffit). La porte citee dans la destination n'a **pas** d'effet sur l'arrivee (teste : arrivee identique).
- **Point d'arrivee** : il est dans l'enregistrement  x4027 de la map d'*origine* (code de Map_LoadMbld, overlay 0  21062c8). Champs apres les (n+7)>>3 mots de types (n = octet +6) : f0-f2 position de la porte, f3-f5 taille, f6 id (hache), f7 octet, f8 texte, f9/f10 octets, **f11-f13 = position d'arrivee dans la map de destination** (virgule fixe, 4096 = 1 unite), f15 direction (-1 = inchangee), f16-f24 trois autres triplets (directions). Ex. mr10b05 rec 8 d'origine : arrivee (0, 0, 90112) = point de mr10b06 (tombait sur un banc dans la tour). Entree normale de la tour (depuis mr02b13) : (24576, 13517, -10240).
- Outil : python tools/mapmod.py exit <map> <id> <dest> puis python tools/mapmod.py spawn <map> <id> <x> <y> <z>.
- mr02b02 = la Tour (verifie en jeu).

## Modèles 3D : format BMD0 (NSBMD) et écriture (2026-10-14)

Format d'après apicula (0BSD). Conteneur `BMD0` → section `MDL0` → dictionnaire de modèles → modèle : en-tête de 64 octets (taille, décalages des commandes de rendu / matériaux / pièces / inverse-binds, nombres d'objets / matériaux / pièces, `up_scale` et `down_scale` en 20.12, compteurs `(sommets, surfaces, triangles, quadrilatères)`, boîte englobante), dictionnaire des objets (+ données : T, R, S et S inverse), commandes de rendu, matériaux (dictionnaire, 2 tables d'appariement texture / palette → indices de matériaux, enregistrements de 44 octets), pièces (dictionnaire, en-têtes de 16 octets, flux de commandes GPU). Une map = 1 modèle par fichier, textures dans le BTX0 de la map (liées par le **nom** de texture).

- **Dictionnaires Nitro** = arbre Patricia (Sedgewick) sur les noms de 16 octets lus comme un entier de 128 bits (bit b = octet b/8, bit b%8) ; nœud 0 = tête (bit 127, clé nulle) ; noeud k = k-ième nom inséré ; `tools/nitrodict.py`. Vérifié sur 2 958 dictionnaires : la recherche trouve tous les noms ; mon constructeur donne des arbres valides (identiques aux vrais dans 1 047 cas, les autres n'ont qu'un autre ordre d'insertion).
- **Aller-retour** (`tools/test_bmd0_roundtrip.py`) : les 493 modèles de la ROM sont réécrits identiques octet pour octet, hors nœuds d'arbres.
- **GPU** : 11 641 pièces sur 11 643 n'utilisent que BEGIN/END, COLOR, TEXCOORD, VTX_16/10/XY/XZ/YZ (+ NORMAL rare) ; 2 pièces ont des commandes de matrice. `tools/gxenc.py` ré-encode (quadrilatères conservés, bandes de quadrilatères) ; aller-retour exact sur toutes les pièces. En-tête : compteurs recalculables exactement (493/493) ; boîte englobante = min + dimensions (exact pour 165 modèles, les autres incluent des pièces masquées).
- **Limites DS** : ~2 048 polygones et ~6 144 sommets par image. Un quadrilatère est un polygone, deux triangles en font deux : ne pas trianguler.
- **Scène** (`tools/bmd0scene.py`) : monde = matrice d'objet × échelle haute × sommet ; machine à pile des commandes de rendu.

## Collisions : format BCD (2026-10-14)

`tools/bcd.py` (lecture / écriture, aller-retour exact sur les 210 fichiers). En-tête de 0x20 octets (`BCD\0`, version 0x00020002, 0x20, nombre de groupes, un mot variable à +0x1C) puis des groupes alignés sur 16 octets (sauf le dernier) : boîte (6 s32), +0x28 nb sommets, +0x2C nb triangles, +0x30 offset sommets (0x38), +0x34 offset triangles ; sommets = 3 s16 (1.3.12, espace du modèle) ; triangle = 16 octets : 3 u16 indices, 3 s16 = **triangle voisin de chaque arête** (v0→v1, v1→v2, v2→v0 ; −1 si aucun ; exact pour 21 166 des 21 176 triangles du jeu), 2 s16 de drapeaux (toujours 0). Le jeu recalcule normale et distance des triangles (overlay 0, `02113950`).

Sens des groupes (vu sur `mr02b07`) : **groupe 0 = murs** (triangles verticaux : contours des bâtiments), **groupe 1 = sols** ; 203 fichiers ont 2 groupes, 4 en ont 3, 3 en ont 1. Échelle : monde = collision × 8 (alignement visuel parfait sur `mr02b07` ; 255 des 256 points d'arrivée des portes tombent dans la boîte de collision de la destination avec ×8) ; réglable (`COLLISION_SCALE`).

## Passerelle Blender (2026-10-14) : `tools/mapobj.py`

```
python tools/mapobj.py export <map> <dossier>                  OBJ + MTL + tex/*.png (ROM originale)
python tools/mapobj.py import <map> <fichier.obj> --dest <clone>   modeles + collisions du clone (dans rom/extracted)
```
Conventions : un objet par pièce `modèle__pièce`, un matériau par texture (nom d'origine), coordonnées du **monde**, axes OBJ par défaut de Blender, sommets `v x y z r g b` (couleur = éclairage précalculé), collisions = objets `collision__g<N>` (triangles ; N = groupe BCD). À l'export Blender : **ne pas** cocher « Triangulated Mesh » (les quadrilatères sont des polygones DS). Une pièce dont la géométrie n'a pas changé est conservée octet pour octet (bandes d'origine) ; une pièce modifiée est ré-encodée (quadrilatères + bandes ; les paires de triangles coplanaires à UV affine sont refusionnées en quadrilatères) ; les collisions modifiées sont reconstruites (sommets, triangles, voisins, boîte). L'import affiche le budget polygones / sommets contre les limites de la DS. **Textures** : l'import lit les PNG de `tex/` (à côté de l'OBJ) ; un PNG qui diffère de l'original (tolérance de 3/255) est ré-encodé dans le format d'origine (palette 4/16/256, A3I5, A5I3, couleur directe ; le format 4x4 compressé est converti en couleur directe) et peut changer de taille (puissances de 2, 8 à 1024) : les dimensions des matériaux et les coordonnées de texture sont mises à jour. Un PNG de 16 couleurs ou moins est reproduit exactement ; au-delà, quantification (médiane) vers 16 couleurs. **Palettes** : jamais modifiées sur place (elles peuvent être partagées) ; une texture ré-encodée reçoit un bloc de palette ajouté en fin de BTX0 ; si l'entrée de palette était partagée par plusieurs textures, une nouvelle entrée `<texture>_pl` est créée et l'appariement palette → matériaux des modèles est mis à jour. Tests : `tools/test_btx0write.py` (674 textures de 12 maps ré-encodées à l'identique, tous formats), `tools/test_mapobj_textures.py`. **Association texture ↔ palette : par nom** (jamais par rang) : le jeu utilise l'appariement des matériaux (`mat.palette`) ; `Btx0.palette_for` applique la règle `<texture>_pl`.

**Nouveaux objets** : un objet OBJ nommé `<modèle>__<nom>` sans pièce correspondante devient une **nouvelle pièce** du modèle (matériau = un matériau existant du modèle, `usemtl`) ; ses commandes de rendu sont ajoutées avant la fin (`04 matériau 05 pièce`) et la pièce est dessinée avec la matrice commune du modèle (modèles à plusieurs matrices d'objet : non géré). Maximum 255 pièces. Test : `tools/test_mapobj_newpiece.py`.

Limites actuelles : pas de nouveau matériau ni de nouvelle texture (réutiliser l'existant, ou remplacer une texture existante) ; pas de changement de matériau d'une pièce existante ; le `map2d` (carte de l'écran du haut) n'est pas régénéré ; texture-matrix des matériaux ignorée ; `mbld` / `mdjd` (portes, objets, PNJ de la map) non modifiés.

ROM de test (toutes atteintes par la sortie de la vallée enneigée, save `test_luca.sav`), résultats en jeu **à confirmer** : `test_modeles.nds` (vallée, modèles réécrits), `test_import.nds` (clone de `mr02b07`, parties hautes +3 et rouges), `test_complet.nds` (clone de `mr02b07` + cube jaune solide + texture `t01` inversée ; `tools/make_test_rom_complet.py`).

Tests : `tools/test_mapobj.py`, `tools/test_collision_rebuild.py`, `tools/make_test_roms.py` (ROM `test_import.nds` = clone de `mr02b07` avec hauts relevés et rouges ; `test_modeles.nds` = vallée aux modèles réécrits). Résultats en jeu : **à confirmer**.

## Clonage de map (2026-10-14) : outil 	ools/clonemap.py

python tools/clonemap.py mr10b05 mr98b01 --tint copie les blocs de la map source dans les 6 archives sous les cles du nouveau nom (K = 353 901), remplace le nom dans la table de noms de mbld, ajoute mr98b01 a sa place triee dans mapidx.dat (A,B copies de la source ; 512 entrees, une vide supprimee en fin) et inverse les couleurs du clone (--tint). Les .pkh sont retries (cles croissantes, en-tete : +0x10 taille du fichier, +0x16 nombre d'entrees). Puis mapmod.py exit / spawn pour y mener une porte. Test : om/build/test_clone.nds (sortie de mr10b05 -> clone, arrivee (61440, 0, -118784) = celle de la porte mr10b06 -> mr10b05).

## Import d'une scène Blender complète (scene_import)
Workflow : Blender (MCP) -> `tools/blender_extract.py` (scene.json + tex/*.rgba) -> `tools/scene_import.py <dossier> <map_source> --dest <clone>`.
- Un morceau par matériau, soudure des sommets (position, uv, couleur), fusion triangles->quads ; textures modifiées ré-encodées (btx0write).
- Collisions automatiques : sol à y=0 (groupe 1), murs = faces verticales + murs de bord (groupe 0). Des objets `collision__g0` / `collision__g1` dans la scène les remplacent.
- Limites DS : ~2048 polygones et ~6144 sommets par frame (la scène stv : 1046 polygones, 3512 sommets).
- Portes : `tools/map_doors.py <map>` les liste, `mapmod.py door <map> <rec> x y z` les déplace.
- ROM de test : `python tools/make_test_rom_scene.py rom/export/ma_map_blender` -> rom/build/test_ma_map.nds (accès via la sortie de la vallée enneigee).
- NON confirmé en jeu : orientation des murs, échelle x8, couleurs de sommets, textures traduites, minimap (map2d non régénérée).

## Import de matériaux et textures de plusieurs maps (2026-10-16)

`scene_import.py` accepte maintenant une scène qui mélange les matériaux de plusieurs maps :
- suffixes Blender `.001`, `.005`… retirés (`norm_name`) ; deux matériaux ne sont fusionnés que si nom de base, image
  (contenu identique) et réglage de face cachée sont identiques, sinon suffixe `_1`, `_2`… ;
- l'enregistrement de matériau vient de la map de base, sinon d'une autre map du jeu (`tools/material_index.py` →
  `rom/export/material_index.json`, choix par préfixe `mrAAxNN` du nom), sinon il est créé à partir du matériau le plus
  fréquent de la map de base (13 matériaux `mr52b01t*`, absents de la ROM) ;
- les images de la scène (Blender) sont converties au format DS (format de la texture d'origine si connu, sinon déduit :
  palette 16/256, A5I3/A3I5, couleur directe) et AJOUTÉES au BTX0 (`btx0write.write_btx0(..., additions=...)`, palette
  `<nom>_pl` alignée sur 16 octets) ;
- `map2d.encode` accepte les minimaps 256×192 (complétées vers le bas) ; `fix_test_minimap --remove-caravan-crew`
  ignore (avec message) les scripts ajoutés par un mod dont la structure diffère.
Vérifié sur `rom/export/college_check` : 43 matériaux, 43 textures ajoutées (≈84 Ko), relecture de la ROM sans écart
(couleurs ≤ 1/255 après décodage), 3 portes sur la map, caravane `mr99i03` intacte. NON testé en jeu.
Base par défaut de `make_test_rom_scene.py` : `mr02b07` (pas `mr09i04`).
## Sorties vers la carte globale

Les sorties qui affichent « Où voulez-vous aller ? » avec **Carte**, **Caravane**
et **Retour** ne sont pas des portes `0x4027`. Dans `mr_mbld`, elles sont
formées de deux enregistrements consécutifs :

- `0x4020` décrit le volume de déclenchement (position et dimensions) ;
- `0x4021` contient l'action, avec le type `10` puis l'identifiant du point de
  carte : `13` pour Raimon, `15` pour la rivière, `18` pour la gare, etc.

Cette structure est identique sur la rivière (`mr02b04`), la gare
(`mr02b07`), la cour du collège (`mr07b01`) et Hokkaido. Le script
`tools/add_map_travel_exit.py` clone ce couple depuis une map originale et
l'ajoute proprement avant le marqueur de fin `0x4029`, en mettant à jour les
tailles et le nombre d'enregistrements du SSD.

La paire `16, 431`, d'abord prise pour le voyage, déclenche en réalité le
tutoriel des sources de récupération de PT/PE. Elle est conservée comme
signature connue pour un futur éditeur de points interactifs.

La carte globale est gérée séparément par l'overlay ARM9 48. Il charge :

- `gmapbase_01.dat` : noms des destinations de la carte du Japon ;
- `gmapbase_02.dat` à `gmapbase_10.dat` : noms des zones de Tokyo, Nara,
  Hokkaido, Kyoto, Ehime, Osaka, Fukuoka, Okinawa et Fuji ;
- `MGMap_01.SPF_` à `MGMap_10.SPF_` : fonds et éléments graphiques ;
- des ressources internes `madnpXX.pac` : comportement de chaque point ;
- des tables `gmap_draw_info_XX.dat` : placement/affichage des points.

Les identifiants sont organisés par groupes de 12. Tokyo occupe 13 à 21,
Nara 25 à 33, Hokkaido 37 à 45, etc. Plusieurs noms **Dummy** existent déjà :
ils constituent les meilleurs emplacements pour ajouter une zone sans agrandir
les tableaux fixes du moteur. Il reste à décoder la destination contenue dans
les ressources `madnpXX.pac` et les coordonnées de `gmap_draw_info` avant
d'exposer l'ajout de destination dans le Studio.


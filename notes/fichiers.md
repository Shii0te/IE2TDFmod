# Inventaire des fichiers extraits

ROM : `rom/original/jeu.nds` (Inazuma Eleven 2 - Tempête de Feu, France)  
Extraction via ndspy (Python) → `rom/extracted/`

## Statistiques globales

| Métrique | Valeur |
|---------|--------|
| Total fichiers | 1 411 (data/ + overlays + binaires) |
| Fichiers dans data/ | 1 309 |
| Overlays ARM9 | 98 |
| Overlays ARM7 | 0 |
| Fichiers LZSS compressés (0x10) | 484 |
| Taille arm9.bin | 501 408 octets |
| Taille arm7.bin | 156 716 octets |

## Extensions présentes

| Extension | Nombre | Type probable |
|-----------|--------|---------------|
| `.sad` | 477 | Level-5 archive ? (fort entropie) |
| `.pac_` | 341 | Level-5 PAC archive compressé LZSS |
| `.dat` | 140 | Données binaires structurées |
| `.bin` | 105 | Binaires divers |
| `.pkb` | 70 | Packed Binary (archive Level-5) |
| `.pkh` | 70 | Header des .pkb |
| `.spf_` | 63 | Sprite Frame ? (compressé LZSS) |
| `.mods` | 40 | Vidéo/cutscene Level-5 |
| `.spd` | 40 | Sprite Data ? |
| `.spl` | 40 | Sprite Palette ? |
| `.txt` | 7 | Texte ASCII |
| `.STR` | 6 | String table (ASCII) |
| `.nftr` | 5 | Police de caractères NDS (NFTR) |
| `.pac` | 5 | Level-5 PAC archive |
| `.ini` | 1 | Configuration ASCII |

## Dossiers importants dans `data/data_iz/`

| Dossier | Contenu probable |
|---------|-----------------|
| `logic/fr/` | Tables de données principales (stats persos, items, commandes) |
| `logic01/fr/` | Doublon de `logic/fr/` (partie 2 du jeu) |
| `script/fr/` | Scripts d'événements et dialogues |
| `movie/fr/` et `movie/txt/fr/` | Vidéos et textes de cutscenes |
| `effect3d/fr/` | Effets 3D des techniques |
| `face2d/` | Portraits 2D des personnages |
| `font/` | Polices (custom Level-5 probablement) |
| `sound/` | Données audio |
| `map/` | Données de carte |

## Fichiers clés identifiés

| Fichier | Taille | Rôle confirmé |
|---------|--------|---------------|
| `logic/fr/unitbase.dat` | 230 400 | Noms + métadonnées des 2 400 personnages |
| `logic/fr/unitstat.dat` | 192 000 | Stats numériques des 2 400 personnages |
| `logic/fr/unitbase.STR` | 307 200 | Texte long par personnage |
| `logic/fr/usearch.dat` | 134 400 | Index de recrutement / scouting |
| `logic/fr/command.STR` | 47 264 | Noms des coups/techniques |
| `logic/fr/item.STR` | 54 336 | Descriptions des objets |
| `logic/fr/sp_binder.STR` | 16 944 | Descriptions des capacités spéciales |
| `logic/fr/rpgtitle.STR` | 1 536 | Titres RPG des personnages |
| `logic/fr/JinmyakuData.dat` | 7 623 | Formations ? (nom japonais = "formations tactiques") |
| `logic/fr/fieldinf.dat` | 49 536 | Informations de terrain/map |
| `logic/fr/games.dat` | 24 576 | Données de matchs |
| `script/fr/evet.pkb` | ? | Scripts d'événements (contient "Mark", "Axel") |
| `script/fr/mcht.pkb` | ? | Scripts de matchs (contient "Mark", "Axel") |
| `movie/txt/fr/a2m*.dat` | variés | Textes de cutscenes |

## Notes sur les formats

### LZSS (type 0x10)
Compression NDS standard. Header 4 octets : `10 XX XX XX` où les 3 derniers octets = taille décompressée (24 bits LE). Utilisé dans les `.pac_`, `.spf_`, et d'autres.

### PAC/PKB (Level-5)
Archives regroupant plusieurs fichiers. Le `.pkh` est probablement le header du `.pkb`. Non décompressé pour l'instant — contient des scripts d'événements en texte ASCII.

### STR (string table)
Format simple : entrées de taille fixe (variable selon le fichier), texte ASCII null-terminated dans chaque entrée. Certains fichiers commencent par des entrées en Shift-JIS (noms japonais) puis française.

### sad / spd / spl
Format Level-5 non identifié avec certitude. Haute entropie → probablement compressé ou format propriétaire.

---

*Inventaire généré automatiquement par `tools/inventory.py` et complété manuellement.*
*Liste complète machine dans `search_*.txt` (générés par `tools/search_text.py`).*

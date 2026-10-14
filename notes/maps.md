# Format des maps (en cours, 2026-10-14)

Outil : `python tools/map_info.py <K>` liste toutes les ressources d'une map (ROM originale).

## Identité d'une map

- Nom : `mrAAxNN` (AA = région 01-17, x = `b` extérieur / `i` intérieur / `d` donjon..., NN = numéro). Ex. `mr02b05`. 210 maps.
- Clé numérique **K** (4707 … 358203). Exemples vérifiés : `mr01b07` = 4707, `mr01i27` = 5427, `mr01i29` = 5429, `mr02b02` = **8302** (script `mdjd` de 8302 cite `mr02b02m01.imd`…). Hypothèse : K = 100 × (préfixe de groupe) + NN (47 pour mr01b, 54 pour mr01i, 83 pour mr02b) ; à confirmer pour les autres groupes.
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

## Inconnues à lever

1. Comment une porte / sortie désigne la map de destination (pas dans `mdjd` : aucune clé d'une autre map n'y figure). Piste : scripts `eve` (commande `MapSetting`).
2. Le rôle exact de `mapidx.dat` (A, B) et de `mr_pac`.
3. Format de `bcd` (collisions) et de `map2d`.
4. Ajouter une map = ajouter une clé K dans les 6 archives (+ éventuellement `mapidx.dat`, script d'accès). Plan : cloner une petite map existante sous une nouvelle clé pour valider le circuit, puis remplacer ses modèles.

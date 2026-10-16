# Format de la sauvegarde (ie2tdf.sav, 65 536 octets)

Seuls les 32 premiers Ko sont utilisés (0x7F4C → 0x7FFF et 0x8000+ = 0xFF).

## En-têtes et CRC — CONFIRMÉ (la save d'origine les valide tous)

CRC32 standard (zlib : init 0xFFFFFFFF, réfléchi, xor final). Le jeu le calcule bit à bit dans la fonction ARM9 `0x02039784`. Ses appelants sont dans `0x02038xxx` (module de sauvegarde).

| Offset | Contenu |
|--------|---------|
| 0x00 | CRC32 de [0x04, 0x40) |
| 0x04 | `INAZUMA2_12_EU` |
| 0x14 | `BEBP` (code jeu) |
| 0x18 | date/heure ? (`04 0a 15 19`, aussi présent à 0x48) |
| 0x20 | ? (`0x7E3B8238`, n'est pas un CRC des données) |
| 0x40 | CRC32 de [0x44, 0xC0) |
| 0x44 | CRC32 de [0xC0, 0x7F4C) |
| 0x4C | taille du bloc = 0x7F0C (0x40 + 0x7F0C = 0x7F4C) |

Toute modification d'une donnée doit recalculer dans l'ordre : 0x44, puis 0x40, puis 0x00. Sinon le jeu affiche « Le fichier de sauvegarde est corrompu » (vérifié en jeu). Outil : `tools/patch_save_flags.py`.

## Tableaux de bits par personnage

300 octets chacun, 1 bit par **index unitbase** (octet = index >> 3, bit = index & 7, LSB d'abord). Aucun des 337 slots vides n'a de bit à 1.

| Offset | Bits à 1 (save complète) | Hypothèse |
|--------|--------------------------|-----------|
| 0x0600 | 1 543 | rencontré ? (tous les joueurs recrutables ont 1) |
| 0x072C | 542 | ? |
| 0x0858 | 1 099 | ? |

Observation : Olly Gammy (index 912) a A=1, B=0, C=0 et apparaît dans l'écran Recrutement → B et C ne sont pas nécessaires pour être recrutable.

## Joueurs possedes et extension a 112

Le bloc original contient 100 fiches compactes de `0x70` octets a partir de
`0x13F8`. Les fonctions `0x0206EA80` et `0x0206EC88` l'ecrivent et le relisent.
Le patch 112 conserve ce bloc et place les fiches 101 a 112 dans la zone libre
`0x7000..0x753F`, incluse dans le CRC de `[0xC0,0x7F4C)`. Le 101e joueur a ete
confirme present apres sauvegarde et rechargement. Voir `notes/roster.md`.

# Table des personnages

## Fichiers concernés

| Fichier | Taille | Entrées | Octets/entrée | Rôle |
|---------|--------|---------|--------------|------|
| `data_iz/logic/fr/unitbase.dat` | 230 400 | 2 400 | 96 (0x60) | Nom + métadonnées par perso |
| `data_iz/logic/fr/unitstat.dat` | 192 000 | 2 400 | 80 (0x50) | Stats numériques |
| `data_iz/logic/fr/unitbase.STR` | 307 200 | 2 400 | 128 (0x80) | Texte long (descriptions ?) |
| `data_iz/logic/fr/usearch.dat`  | 134 400 | 2 400 | 56 (0x38)  | Index de recrutement/scouting |

Même chose dans `logic01/fr/` : copies identiques (probablement la "partie 2" du jeu).

---

## PlayerID et indexation

Règle d'indexation : **les fichiers unitbase.dat, unitstat.dat et unitbase.STR utilisent tous l'offset `(PlayerID + 1) * taille_entrée`**. L'entrée 0 est réservée (nulle dans unitstat.dat, non-nulle dans unitbase.dat — contenu indéterminé).

Exemples confirmés :

| PlayerID | Entrée (idx) | Nom (version FR) |
|----------|-------------|------------------|
| 0 | 1 | Mark Evans |
| 1 | 2 | Nathan Swift |
| 2 | 3 | Jack Wallside |
| 9 | 10 | Axel Blaze |

Le fichier `usearch.dat` utilise **un ordre différent** (tri alphabétique ou par ID de recrutement). Il contient un champ à l'offset +0x2A (u16 LE) qui vaut `(PlayerID + 1)`, servant de référence croisée vers les autres fichiers.

---

## Structure de `unitbase.dat` (96 octets/entrée)

```
Offset  Taille  Description
0x00    32      Nom complet en français (ASCII, null-terminated)
0x20    32      Nom court en français (ASCII, null-terminated)
0x40    32      Données (position, élément, équipe, etc.)
```

Champ 0x40, octets connus (hypothèses à confirmer dans l'émulateur) :

| Offset dans entrée | Valeur observée (Axel/Mark) | Hypothèse |
|--------------------|----------------------------|-----------|
| +0x40 | 02 / 06 | Position (02=FW, 06=GK ?) |
| +0x41 | 01 / 01 | Élément (01=feu ?) |
| +0x42 | 0A / 5A | Stat de base |

> **NON CONFIRMÉ** — tester en modifiant une seule valeur et en recompilant la ROM.

---

## Structure de `unitstat.dat` (80 octets/entrée)

Entrée 0 : toute à zéro (réservée). Premières valeurs de l'entrée 1 (Mark Evans) :

```
Offset  Type    Valeur  Hypothèse
0x00    u16 LE  37      FP (Force physique) ?
0x02    u16 LE  191     TP (Points de technique) ?
0x04    u32     1       Élément ?
0x08    u16     41      ?
0x0A    u16     184     ?
```

Source originale de la formule `(PlayerID + 1) * 0x50` : thread GBAtemp
"Inazuma Eleven 2 (EN) - Romhacking for Creativity"
https://gbatemp.net/threads/inazuma-eleven-2-en-romhacking-for-creativity.569921/

---

## Structure de `usearch.dat` (56 octets/entrée, 0x38)

```
Offset  Taille  Description
0x00    16      Nom court (ASCII, null-padded). Parfois 3 bytes custom-encoding + null ("???")
0x10    16      Nom complet (ASCII, null-padded)
0x20    8       Inconnu (souvent zéro)
0x28    2       ? (valeur variable, ex : 3 pour Axel)
0x2A    2       (PlayerID + 1) → référence croisée vers unitbase/unitstat
0x2C    2       Prix de recrutement ?
0x2E    2       ?
0x30    4       ?
0x34    4       Checksum ou pointeur ?
```

Entrées notables confirmées :

| Entrée usearch | Nom complet | (PlayerID+1) at 0x2A | PlayerID |
|---------------|-------------|---------------------|---------|
| 8 | Axel en capuche | ? | ? |
| 101 | Axel Blaze | 10 | 9 |
| 1145 | Mark Evans | ? (à vérifier) | 0 (hypothèse) |

---

## Fichiers STR (tables de chaînes)

Format observé : entrées de taille fixe (unitbase.STR = 0x80 bytes/entrée). Contenu supposé : descriptions, noms de techniques, textes d'aide. À approfondir.

Autres STR confirmés :
- `command.STR` : noms des coups/techniques (japonais + français en alternance)
- `item.STR` : descriptions d'objets en français
- `sp_binder.STR` : descriptions des capacités spéciales en français
- `rpgtitle.STR` : titres RPG des personnages en français

---

## Prochaine étape proposée

1. **Confirmer les champs de position et d'élément** dans `unitbase.dat[0x40]` : modifier la valeur de position d'un perso (ex: changer Axel en GK = 06), reconstruire la ROM, tester dans l'émulateur.
2. **Décoder les champs numériques de `unitstat.dat`** : comparer plusieurs persos connus (FP, TP, Kick, Body, Control) avec les valeurs dans la base communautaire.
3. Seulement ensuite : ajouter un perso (agrandir la table à 2401 entrées, patcher la limite dans le code ARM9).

# Liste des joueurs possedes

## Resultat confirme

La limite originale de 100 joueurs a ete portee a **112**. Tests en jeu :

- recrutement teste jusqu'a 106 joueurs ;
- nouveaux joueurs visibles immediatement ;
- 101e joueur conserve apres sauvegarde et rechargement ;
- navigation correcte sur 14 pages de 8, sans page 0 ;
- affichage correct du compteur jusqu'a `14/14` ;
- menu principal sur 7 pages de 16.

ROM : `rom/build/test_limite_112_pagination_v4.nds`.
Constructeur : `tools/build_roster_112.py`.

Le constructeur v4 remplace aussi le total statique `/13` par `/14`, correction
confirmee en jeu.

## Modele memoire

Le moteur possede **132 fiches runtime** (`0x84`). La limite 100 venait de la
logique, des interfaces et de la sauvegarde.

```c
typedef struct CharacterRuntimeEntry {
    unsigned char metadata[0x60];
    unsigned char saved_record[0x70];
    unsigned char unknown_d0[0x20];
    unsigned short flags;      // +0xF0, bit 0 = possede
    unsigned short unknown_f2;
    unsigned short unit_index; // +0xF4
} CharacterRuntimeEntry;
```

## Creation

Pseudo-code simplifie de `0x01FFDB68` :

```c
bool Roster_CreatePlayer(GameState *game, unsigned flags,
                         unsigned unit_index, int type)
{
    if ((flags & REQUIRED_FLAG) == 0 || unit_index >= 132) return false;
    int count = Roster_CountOwnedByType(game, type);
    if (type == 0 && count >= MAX_OWNED_PLAYERS) return false;
    if (type == 1 && count >= 16) return false;
    CharacterRuntimeEntry *entry =
        CharacterRecord_AllocateForUnitIndex(global_table, unit_index);
    memset(entry->saved_record, 0, 0x70);
    if (!InitializePlayerRecord(game, flags, entry)) return false;
    entry->flags = 1;
    return true;
}
```

Le verrou decisif etait `0x01FFDBD8`. Les premiers essais avaient deverrouille
l'interface, mais cette fonction retournait avant d'activer le bit possede.

## Sauvegarde

`Save_SerializeRoster` (`0x0206EA80`) efface `100 * 0x70`, parcourt les 132
fiches et quittait apres 100 copies. `Save_DeserializeRoster` (`0x0206EC88`)
relisait exactement 100 fiches.

| Fiches | Offset `.sav` | Taille |
|---|---:|---:|
| 1 a 100 | `0x13F8` | `0x2BC0` |
| 101 a 112 | `0x7000..0x753F` | `0x540` |

La zone etendue est dans le CRC principal et est effacee avant serialisation.

## Interfaces

- Overlay 3 : tampon de 112 pointeurs ; compteurs deplaces de `+0xA44/+0xA48`
  vers `+0xA74/+0xA78`.
- Overlay 50 : ecran « Ajout de membre », capacite 112.
- Overlay 59 : autre variante de recrutement, capacite 112.

La navigation originale employait une multiplication magique pour un modulo 13.
Le correctif final utilise un rebouclage explicite sur `0..13`.

Le numero courant est dessine dynamiquement par `0x0216AACC`. Le total, lui,
est cree dans `0x0216A604` avec deux sprites numeriques fixes. L'instruction a
`0x0216A6CC` selectionnait le sprite `3`; elle selectionne maintenant `4`.

## Limites

112 correspond exactement a 7x16 et 14x8. Le multijoueur et toutes les actions
de gestion d'equipe restent a tester au-dela de 100.

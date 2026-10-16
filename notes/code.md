# Fonctions ARM9 et overlays identifiees

Ce fichier indexe les fonctions comprises. `tools/ghidra/names.tsv` est la source
des noms appliques dans Ghidra. Ces noms decrivent le comportement observe.

## Joueurs possedes et sauvegarde

| Adresse | Nom propose | Role | Confiance |
|---|---|---|---|
| `0x0207C0E4` | `Roster_CountOwnedByType` | Parcourt 132 fiches, teste le bit possede et compte un type. | Code + jeu |
| `0x01FFDB68` | `Roster_CreatePlayer` | Controle le plafond, initialise `0x70` octets et active le bit possede. | Code + jeu |
| `0x01FFDE10` | `Roster_CreatePlayerWrapper` | Prepare les parametres puis appelle la creation. | Code |
| `0x02035AA0` | `CharacterRecord_AllocateForUnitIndex` | Alloue une fiche et range son pointeur dans une table de 132 entrees. | Code |
| `0x0206EA80` | `Save_SerializeRoster` | Serialise les joueurs possedes. Limite originale : 100. | Code + jeu |
| `0x0206EC88` | `Save_DeserializeRoster` | Relit les joueurs sauvegardes. Limite originale : 100. | Code + jeu |
| `0x02039784` | `Crc32` | Calcule les CRC de sauvegarde. | Confirme |
| `0x0207BB04` | `UnitId_ToIndex` | Recherche un ID dans `unitno.dat`. | Confirme |

## Cartes et recrutement

| Adresse | Nom propose | Role | Confiance |
|---|---|---|---|
| overlay 0 `0x021062C8` | `Map_LoadMbld` | Charge le script `mr_mbld` courant. | Code |
| overlay 0 `0x02102E78` | `Map_LoadResources` | Orchestre le chargement de la carte. | Code |
| `0x0209DF34` | `GameState_GetMapInfo` | Renvoie la structure de carte a `GameState+0x588`. | Code |
| overlay 0 `0x02116C60` | `Scout_SearchPlayers` | Parcourt `usearch.dat` et produit les resultats. | Code + jeu |

Les overlays partagent parfois les memes adresses. Une adresse d'overlay doit
toujours etre accompagnee de son numero.

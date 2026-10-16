# Base de decompilation d'Inazuma Eleven 2 - Tempete de Feu (FR)

## But

Chaque fonctionnalite comprise doit maintenant produire : un nom stable, du
pseudo-code, un script reproductible et un resultat de test separe des hypotheses.
La ROM originale reste `rom/original/jeu.nds`. Une ROM de test n'est jamais une
source et doit pouvoir etre regeneree depuis `tools/`.

## Etat des sous-systemes

| Sous-systeme | Etat | Documentation | Outils principaux |
|---|---|---|---|
| Personnages et statistiques | Structures principales comprises | `notes/personnages.md` | `add_character.py` |
| Recrutement et defis | Luca valide en jeu | `notes/personnages.md` | `move_luca_recruitment.py` |
| Joueurs possedes | Limite 100 vers 112, sauvegarde comprise | `notes/roster.md` | `build_roster_112.py` |
| Sauvegarde | CRC et blocs joueurs compris | `notes/sauvegarde.md` | `patch_save_flags.py` |
| Cartes, collisions, minimap | Import fonctionnel | `notes/maps.md` | `mapmod.py`, `scene_import.py`, `map2d.py` |
| PNJ, dialogues, rencontres | Valides sur la carte personnalisee | `notes/maps.md` | `add_map_npc.py`, `enable_map_encounters.py` |
| Ghidra | ARM9 et 98 overlays importes | `notes/ghidra.md`, `notes/code.md` | `tools/ghidra/` |

## Niveaux de confiance

- **Confirme en jeu** : comportement observe dans DeSmuME.
- **Confirme par le code** : flot etabli par desassemblage.
- **Hypothese** : interpretation qui exige encore un test.

## Methode

1. Identifier la donnee ou fonction responsable et ses references.
2. Ajouter son nom a `tools/ghidra/names.tsv`.
3. Ecrire le pseudo-code et les structures dans la note du sous-systeme.
4. Construire avec un script qui verifie les octets originaux avant patch.
5. Tester en jeu, avec sauvegarde/rechargement si necessaire.
6. Inscrire le resultat et supprimer les ROMs d'essai obsoletes.

## Problemes ouverts

- Le menu de recrutement navigue correctement sur 14 pages, mais affiche encore
  `/13` sur la page 14. Ce denominateur visuel est distinct du calcul de navigation.
- Exporter les decompilations Ghidra nommees dans le depot.
- Definir progressivement `GameState`, `CharacterRuntimeEntry` et les structures SSD.

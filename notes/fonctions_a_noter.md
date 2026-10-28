# IE2 Studio – fonctions à noter

Mets une note de 1 à 10 dans la colonne « Note /10 » (10 = indispensable). Effort : F = faible (< 1 jour), M = moyen (quelques jours), É = élevé (plus d'une semaine ou recherche d'abord).

## Partie 1 – Personnages

### Équipes et matchs


| # | Fonction                                                                  | Statut actuel                                                                 | Effort | Note /10 |
| - | ------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | ------ | -------- |
| 1 | Éditeur d'équipes générique (adverses, alliées, matchs scénarisés) | Format`team.pkb` décodé ; le Studio ne fait que cloner l'équipe d'un défi | M      | 7        |
| 2 | Éditeur de formations                                                    | Seul`formation2.SPD` repéré, rien d'analysé                                | É     | 4        |
| 3 | Roster au-delà de 106 et gestion d'équipe au-delà de 100               | 112 en place ; prochain objectif                                              | M      | 8        |

### Statistiques et techniques


| #  | Fonction                                                           | Statut actuel                                                                                 | Effort | Note /10 |
| -- | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------- | ------ | -------- |
| 4  | Création de nouvelles techniques (puissance, coût PT, élément) | `command.dat` partiellement décodé ; le Studio choisit seulement un ID parmi 4 emplacements | M      | 8        |
| 5  | Plus de 4 techniques par joueur                                    | Octets`unitstat` +0x3C..0x4F non décodés                                                    | É     | 1        |
| 6  | Courbe de croissance par niveau éditable                          | Seul l'index de courbe (1, 2, 4) est exposé ; formule approximée                            | É     | 1        |
| 7  | Taille et poids                                                    | Aucune trace trouvée dans les données                                                       | É     | 1        |
| 8  | Techniques combinées / spéciales (Binder)                        | Fichiers présents, non analysés                                                             | É     | 1        |
| 9  | Évolution des joueurs                                             | Aucune structure identifiée                                                                  | É     | 1        |
| 10 | Équipement possédé (`item.dat`)                                 | Non décodé                                                                                  | É     | 1        |

### Apparence


| #  | Fonction                                                                          | Statut actuel                                            | Effort | Note /10                                        |
| -- | --------------------------------------------------------------------------------- | -------------------------------------------------------- | ------ | ----------------------------------------------- |
| 11 | Recoloration 3D (palettes des textures : cheveux, peau, maillot)                  | Outils BTX0 existent ; pas d'éditeur                    | M      | 0                                               |
| 12 | Aperçu unifié avant/après (portrait, icône, sprite animé, 3D côte à côte) | Les briques existent, il reste l'assemblage              | F      | 10                                              |
| 13 | Éditeur de tenue (dupliquer une ligne`wearset.dat`)                              | Choix par équipe seulement                              | M      | 6                                               |
| 14 | Chaussures et gants personnalisés                                                | `shoesinfo.dat` / `gloveinfo.dat` connus, aucun éditeur | M      | 6                                               |
| 15 | Variantes de portrait (expressions, ex. 7 pour Mark)                              | Une seule image importable                               | F      | 4                                               |
| 16 | Emblème et icône d'équipe                                                      | Format SFP inconnu                                       | É     | 6                                               |
| 17 | Création / modification de corps 3D                                              | Gabarits existants seulement                             | É     | 3                                               |
| 18 | Import d'animations                                                               | « Conversion non implémentée »                       | É     | (sa viendra avec les technique personnalisées) |
| 19 | Palettes 3D du visage et de la peau séparées                                    | Seule la palette 2D est utilisée                        | M      |                                                 |

### Recrutement et intégration


| #  | Fonction                                                            | Statut actuel                                                      | Effort        | Note /10 |
| -- | ------------------------------------------------------------------- | ------------------------------------------------------------------ | ------------- | -------- |
| 20 | Boutiques : ajouter des objets                                      | `shop.dat`, `item.dat` présents, aucun outil                      | M             | 5        |
| 21 | Recrutement avec dialogue sur une map personnalisée                | Fonctionne mais dépend encore du projet                           | F-M           | 7        |
| 22 | Éditeur de dialogues et de scènes (cinématiques)                 | Seuls les dialogues PNJ et de recrutement sont gérés             | É            | 5        |
| 23 | Bibliothèque de scènes types (réutiliser celles de Caine / Mach) | Non fait                                                           | M             | 5        |
| 24 | Flags de sauvegarde nommés (progression d'histoire)                | Tableaux de bits A/B/C connus, flags d'histoire non cartographiés | M + recherche | 5        |
| 25 | Relations et duos (`JinmyakuData`)                                  | Non analysé                                                       | É            | 4        |
| 26 | Éditeur d'école / club (`schinfo.dat`, `uschool.dat`)             | Formats connus                                                     | F             | 5        |
| 27 | Prix de recrutement (`ScoutSpCode.dat`)                             | Non décodé                                                       | É            | 6        |
| 28 | Apparition d'un modèle 3D personnalisé dans les cinématiques     | Non traité                                                        | É            | 6        |

## Partie 2 – Maps

Les maps ont déjà : import Blender, minimap, portes et liaisons, carte du monde (Tokyo confirmé), PNJ avec dialogues, défis aléatoires. Voici ce qui manque.

### Création et import


| #  | Fonction                                                                                            | Statut actuel                                                                             | Effort | Note /10                                                                                |
| -- | --------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | ------ | --------------------------------------------------------------------------------------- |
| 29 | Pré-validation du budget (polygones, sommets, VRAM, matériaux, UV) dans « Vérifier le projet » | Les limites (~2048 polygones, ~6144 sommets) ne s'affichent qu'après l'import            | F-M    | 8                                                                                       |
| 30 | Add-on Blender (bouton « Exporter pour IE2 », vérif des noms, doc des noms`COL_*`)               | Script lancé via MCP, aucune doc dans l'interface                                        | M      | 8                                                                                       |
| 31 | Aperçu 3D de la map avant compilation                                                              | Seule la minimap 2D est montrée (le moteur de`character_preview3d.py` est réutilisable) | M      | 8                                                                                       |
| 32 | Génération automatique de la minimap depuis le .blend (vue du dessus)                             | Le PNG est fourni à la main                                                              | M      | 0 (non des fois je fait des ajouts de choses qu'on ne vois pas en jeu genre des arbres) |
| 33 | Collisions : surimpression sur la minimap + contrôle des normales                                  | Aucun éditeur ; collisions auto (sol à y=0, murs)                                       | F      | 9                                                                                       |
| 34 | Éditeur de collisions complet (test de marche)                                                     | Non fait                                                                                  | É     | 0 en jeu                                                                                |
| 35 | Hauteurs, escaliers, avertissement sur pentes trop fortes                                           | Y explicite seulement ; jamais testé en jeu sur plusieurs niveaux                        | M      | 0 en jeu                                                                                |
| 36 | Remplacer une vraie map du jeu (garder son nom et ses portes)                                       | Seuls les slots personnalisés sont possibles                                             | M      | 5 je veux un remplacement complet                                                       |
| 37 | Dupliquer une map ou un PNJ                                                                         | `clonemap.py` existe, non exposé                                                         | F      | 5                                                                                       |
| 38 | Annuler / Rétablir dans le projet                                                                  | Aucune pile d'annulation                                                                  | F      | 10                                                                                      |
| 39 | Maps modèles prêtes à l'emploi (rue, collège, intérieur) avec minimap                          | Seulement`RueSimple.blend` et `College.blend`                                             | F-M    | il faudrait ajouter ca a l'appli assets                                                 |
| 40 | Nom affiché d'une map personnalisée, et renommage des maps existantes                             | Seul le titre de zone et le libellé de la carte du monde sont modifiables                | F-M    | 8                                                                                       |
| 41 | Intérieurs reliés (bâtiment avec porte vers une autre map)                                       | Non disponible                                                                            | M      | deja dispo                                                                              |

### Contenu interactif


| #  | Fonction                                                                             | Statut actuel                                                                    | Effort                    | Note /10                              |
| -- | ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------- | ------------------------- | ------------------------------------- |
| 42 | Zones de déclenchement génériques / points interactifs (paire`0x4020` + `0x4021`) | Structure comprise ; seul le voyage est exposé. Base des fonctions 43, 45 et 49 | M                         | 6                                     |
| 43 | Coffres et objets ramassables (`treasurebox.dat`)                                    | Format non décodé                                                              | M-É                      | 8                                     |
| 44 | Flags et conditions de scénario (PNJ visible si flag X, poser un flag)              | Sémantique des flags à décoder ;`add_map_npc.py` les neutralise               | É                        | 6                                     |
| 45 | Boutiques : modifier une boutique, ou lier un PNJ vendeur                            | `shop.dat` et `ShopName.dat` présents, non décodés                            | F (modifier) / M (créer) | 5                                     |
| 46 | Panneaux et objets examinables                                                       | Probablement des enregistrements`mbld` avec texte evet                           | M                         | 5                                     |
| 47 | Musique par map (liste déroulante)                                                  | Aucune fonction ; il faut d'abord trouver où la map désigne sa musique         | F-M                       | 6                                     |
| 48 | Points de sauvegarde                                                                 | Rien trouvé                                                                     | Inconnu                   | on peut sauvegarder n'importe ou deja |
| 49 | Séquenceur de cinématiques (déplacer un PNJ, dialogue, fondu)                     | Opcodes caméra et fondu manquants                                               | É                        | 4                                     |
| 50 | Jour / nuit                                                                          | Rien trouvé, probablement absent hors scripts de chapitre                       | Inconnu                   | 0                                     |

### Carte du monde


| #  | Fonction                                                              | Statut actuel                   | Effort | Note /10 |
| -- | --------------------------------------------------------------------- | ------------------------------- | ------ | -------- |
| 51 | Plusieurs destinations par ville                                      | Une seule destination par ville | M      | 0        |
| 52 | Test en jeu des 8 autres villes (générer une ROM de test par ville) | Seul Tokyo est confirmé        | F      | 5        |

### Données de map à décoder


| #  | Fonction                                   | Statut actuel                                 | Effort  | Note /10 |
| -- | ------------------------------------------ | --------------------------------------------- | ------- | -------- |
| 53 | Caméra par map                            | Non trouvée                                  | É      | 4        |
| 54 | Éclairage et brouillard                   | Seules les couleurs de sommets sont traitées | M-É    | 0        |
| 55 | Ciel et décor                             | Non identifiés                               | M       | 0        |
| 56 | Eau et objets animés                      | Aucune mention dans les notes                 | É      | 3        |
| 57 | Champ B de`mapidx.dat` et fichier `mr_pac` | Rôle inconnu                                 | Inconnu | 2        |

Non confirmé en jeu pour l'instant : orientation des murs, échelle ×8 des collisions, couleurs de sommets, textures ré-encodées, sorties multiples.

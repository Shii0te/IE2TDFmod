# Feuille de route IE2 Studio

Source : les notes de `notes/fonctions_a_noter.md` (0 = inutile, 1 = pas dans les objectifs pour l'instant). Le numéro `#` renvoie à ce fichier. On avance bloc après bloc, dans l'ordre ; cocher quand c'est fait et confirmé.

## Bloc 1 – Joueurs et personnages

- [x] #12 Aperçu unifié avant/après (portrait, icône, sprite animé, 3D) – note 10
- [ ] #3 Roster au-delà de 106 et gestion d'équipe au-delà de 100 – note 8
- [ ] #21 Recrutement avec dialogue sur une map personnalisée – note 7
- [x] #14 Chaussures et gants personnalisés – note 6 (éditeur dans l'onglet Équipement ; couleurs, noms et descriptions confirmés en jeu ; reste à tester la création d'une chaussure, qui demande une boutique ou un coffre : #20, #43, #45)
- [ ] #27 Prix de recrutement (`ScoutSpCode.dat`) – note 6
- [ ] #26 Éditeur d'école / club – note 5
- [ ] #15 Variantes de portrait (expressions) – note 4
- [ ] #17 Création / modification de corps 3D – note 3

## Bloc 2 – Équipes

- [ ] #1 Éditeur d'équipes générique (adverses, alliées, matchs scénarisés) – note 7
- [ ] #13 Éditeur de tenue d'équipe (dupliquer une ligne `wearset.dat`) – note 6
- [ ] #16 Emblème et icône d'équipe – note 6
- [ ] #2 Éditeur de formations – note 4

## Bloc 3 – Techniques (communes à tous les personnages)

- [ ] #4 Création de nouvelles techniques (puissance, coût PT, élément) – note 8
- [ ] #18 Import d'animations (vient avec les techniques personnalisées)

## Bloc 4 – Création de maps

- [ ] #38 Annuler / Rétablir dans le projet – note 10 (à faire en premier : sert à tout le Studio)
- [ ] #33 Collisions affichées sur la minimap + contrôle des normales – note 9
- [ ] #29 Pré-validation du budget (polygones, sommets, VRAM, matériaux, UV) – note 8
- [ ] #31 Aperçu 3D de la map avant compilation – note 8
- [ ] #30 Add-on Blender (bouton d'export, vérif des noms, doc des noms `COL_*`) – note 8
- [ ] #40 Nom affiché d'une map personnalisée et renommage des maps existantes – note 8
- [ ] #36 Remplacement complet d'une vraie map du jeu – note 5
- [ ] #37 Dupliquer une map ou un PNJ – note 5
- [ ] #52 Test en jeu des 8 autres villes de la carte du monde – note 5
- [ ] #39 Maps modèles prêtes à l'emploi, à mettre dans l'appli assets (pas dans le Studio)
- [ ] Test en jeu de l'échelle ×8 des collisions et de l'orientation des murs (ROM de test courte)

## Bloc 5 – Objets

À faire ensemble : mêmes fichiers (`item.dat`, `shop.dat`, `treasurebox.dat`).

- [ ] #43 Coffres et objets ramassables – note 8
- [ ] #20 Boutiques : ajouter des objets – note 5
- [ ] #45 Boutiques : modifier une boutique ou lier un PNJ vendeur – note 5
- [ ] #46 Panneaux et objets examinables – note 5

## Bloc 6 – Histoire et scènes

Dépend des flags et des scènes, donc à la fin.

- [ ] #44 Flags et conditions de scénario (PNJ visible si flag X) – note 6
- [ ] #24 Flags de sauvegarde nommés (progression d'histoire) – note 5
- [ ] #42 Zones de déclenchement génériques / points interactifs – note 6
- [ ] #47 Musique par map – note 6
- [ ] #28 Modèle 3D personnalisé dans les scènes – note 6
- [ ] #22 Éditeur de dialogues et de scènes – note 5
- [ ] #23 Bibliothèque de scènes types (Caine / Mach) – note 5
- [ ] #49 Séquenceur de cinématiques – note 4
- [ ] #25 Relations (`JinmyakuData`) – note 4
- [ ] #53 Caméra par map – note 4
- [ ] #56 Eau et objets animés – note 3
- [ ] #57 Champ B de `mapidx.dat` et fichier `mr_pac` – note 2

## Pas dans les objectifs (note 1)

#5 plus de 4 techniques · #6 courbe de croissance · #8 techniques combinées · #9 évolution · #10 équipement possédé

## Écartés (note 0 ou déjà couvert)

#7 taille et poids (le gabarit de corps joue ce rôle) · #11 recoloration 3D · #19 palettes 3D séparées · #32 minimap automatique · #34 éditeur de collisions complet · #35 hauteurs et escaliers · #41 intérieurs reliés (déjà fait avec les portes) · #48 points de sauvegarde (on sauvegarde déjà partout) · #50 jour/nuit · #51 plusieurs destinations par ville · #54 éclairage et brouillard · #55 ciel et décor

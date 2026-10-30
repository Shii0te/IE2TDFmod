# IE2 Mod Studio

## Etat actuel

Le Studio v6 rassemble les operations deja comprises : joueurs, map 3D,
minimap, portes, spawn, defis aleatoires et PNJ. Un projet peut etre enregistre
en JSON puis reconstruit.

## Garanties de la v6

- le JSON conserve les reglages de sortie et tous les elements du projet ;
- les anciens JSON contenant seulement une liste restent lisibles ;
- le bouton **Verifier le projet** controle les fichiers et les dependances ;
- une seule compilation peut tourner a la fois ;
- la ROM finale reste intacte si une etape echoue ;
- plusieurs maps sont fusionnees dans la meme ROM au lieu de s'ecraser.
- une erreur de demarrage produit `state/mod_studio_crash.log` au lieu de
  disparaitre silencieusement avec `pythonw`.

## Interface simple et avancee

Le mode **Simple** presente le mod comme une arborescence : chaque map contient
ses PNJ et ses joueurs. Il masque les chemins temporaires, les identifiants de
portes, les coordonnees numeriques detaillees, le choix manuel du slot et la
console. Les fichiers Blender et minimap, la calibration, les connexions, les
cartes interactives et le bouton de construction restent accessibles.

Le mode **Avance** restaure tous les champs techniques et la console. Le mode
choisi est conserve dans le projet JSON. Une barre compacte permet de suivre la
compilation dans les deux modes.

Le Studio utilise maintenant une coque moderne basee sur CustomTkinter : barre
d'application claire, navigation laterale sombre, cartes arrondies, selection
Simple/Avancee et actions principales mieux hierarchisees. Les anciens onglets
restent utilises en interne mais sont pilotes par la barre laterale et ne sont
plus affiches. Le panneau Projet garde une largeur compacte afin de laisser la
priorite a l'editeur central. Les formulaires existants conservent ttk avec un
theme harmonise, ce qui permet de moderniser l'ensemble sans casser les outils
de carte, de PNJ et de joueur deja testes.

Les dependances sont listees dans `requirements.txt`. Le lanceur verifie aussi
la presence de `customtkinter` et indique la commande d'installation si elle
manque.

La fusion multi-maps copie seulement les ressources de la map hote temporaire
`mr99i03`. Les maps custom deja presentes, les joueurs et les scripts du projet
restent dans la ROM de travail.

## Limite de PNJ confirmee

Le format de script peut contenir 24 PNJ, mais le moteur ne charge que les 20
premieres entrees. Le test avec 24 PNJ puis le meme test dans un ordre inverse
a confirme cette limite. Le Studio et `add_map_npc.py` refusent donc plus de 20
PNJ sur une meme map.

## Destinations sur les cartes des villes (19 octobre 2026)

Dans l'onglet Maps, la section « Carte de ville · nouvelle destination » permet
de choisir Tokyo, Nara, Hokkaido, Kyoto, Ehime, Osaka, Fukuoka, Okinawa ou Fuji.
Une destination supplémentaire par ville est actuellement prise en charge.
Elle est indépendante de l'import Blender : la map cible peut déjà exister
dans la ROM de départ ou être importée dans le même projet.

La case « Activer la liaison directe avec une autre map » de la section Portes
est facultative. Décochée, elle désactive les réglages de la liaison principale ;
la compilation ne redirige aucune porte d'une map voisine et neutralise la porte
principale héritée du modèle. Les portes supplémentaires restent disponibles.
Avant compilation, chaque map du projet doit avoir au moins une liaison avec
une autre map (principale, supplémentaire ou venant d'une autre map du projet),
ou une destination Carte de ville ciblant son identifiant dans le même projet.
Retirer cette destination sans remettre de liaison bloque donc la compilation.
Les anciens projets conservent par défaut leur liaison principale.

Renseigner le nom (jusqu'à trois lignes), la map cible, le coin supérieur gauche du libellé
sur l'image 256 × 192 de la ville, l'arrivée, l'orientation et la zone de sortie.
Un aperçu lit le fond et les destinations directement dans la ROM de départ
(ou la ROM originale si aucune base n'est choisie), pour les neuf villes.
Le nom saisi est rendu avec la police du jeu. Cliquer place le centre du cadre
sous le curseur, avec alignement sur la grille et maintien
dans l'écran ; les champs X/Y indiquent toujours le coin supérieur gauche.
Molette : zoom ; glisser au clic droit : déplacement. Le cadre bleu ne fait
pas partie des graphismes compilés. Une erreur de ROM, de nom ou de position
est affichée sous l'aperçu sans empêcher de corriger les champs.
La position du libellé suit une grille de 8 pixels et tient compte de sa taille.
Entrée dans le champ Nom ajoute une ligne (trois maximum). Les lignes sont
centrées. Taille réglable de 50 à 200 %, espacement des lettres de -1 à 3 pixels,
et espacement des lignes de 0 à 8 pixels. Le réglage « Cadre ajusté au texte »
réduit les marges ; sinon le cadre mesure au moins 64 × 24 pixels, comme les
anciens projets. Le rendu final est aligné sur des tuiles de 8 pixels, au maximum
248 × 64, et doit rester à l'intérieur de la carte. Le redimensionnement utilise
les pixels les plus proches. Dessin, dimensions graphiques et zone tactile
suivent exactement le même rendu ; les réglages sont enregistrés dans le projet.
Les accents minuscules sont lus via les codes de caractères du jeu.
Tests : `tools/test_worldmap_labels.py` compare notamment les pixels du PAC
exporté à ceux de l'aperçu pour une, deux et trois lignes, avec différents styles.
Les nouvelles tailles restent à vérifier en jeu.
Les positions 3D utilisent les coordonnées du Studio, avec une hauteur explicite
(Y=0 ne signifie pas hauteur automatique pour cette fonction).
Ne pas superposer une porte classique à la sortie Carte/Caravane/Retour.

« Ajouter / mettre à jour » crée un élément Destination dans le projet.
Modifier, supprimer, importer, fusionner et enregistrer le projet gèrent ce
nouveau type. La compilation traite les destinations après les imports de maps,
sur la ROM de travail, avant sa publication. Recompiler met à jour les mêmes
ressources et routes, sans créer de doublons. Les autres destinations et les
fichiers de sauvegarde sources restent conservés. Les villes restent soumises
à leur déblocage normal dans l'histoire.

Exemple chargeable : `state/projet_carte_college.json`, basé sur la ROM College
validée. Compilation vérifiée : `rom/build/mod_studio_college.nds` (copie .sav
issue de test_luca). Pour des maps nouvelles, adapter les coordonnées et choisir
la ROM de départ appropriée ; le Studio ne crée pas de map à partir de ce seul
élément Destination.

Implémentation : `tools/worldmap_destination.py`. Tokyo utilise le point 12 et
la route 24, avec extension validée de l'overlay 48. Les autres villes utilisent
leur premier point graphique libre parmi 1..9 (point 4 pour Nara/Hokkaido,
point 3 pour les autres), sans remplacer les points existants. Les nouveaux
points sont enregistrés en mémoire au chargement, même avec une ancienne save.
L'overlay conserve les autres modifications et refuse une variante inconnue.
Une ROM originale locale est nécessaire pour vérifier/reconstruire cet overlay.

Validation : 17 contrôles automatiques (dont les 12 régressions Tokyo),
construction de l'UI, ajout/modification Tokyo et Nara, sauvegarde/rechargement
et compilation complète via le Studio, puis 12 régressions sur la ROM produite.
Tokyo est confirmé en jeu par l'utilisateur ; les huit autres villes demandent
encore un essai en jeu. Aucun succès en émulateur n'est affirmé pour elles.

## Organisation de l'interface v7

Les trois éditeurs sont désormais des espaces fixes : la navigation et le
bouton d'enregistrement restent visibles. Seul un formulaire local peut
défiler s'il dépasse la hauteur disponible. Les barres de défilement locales
se masquent quand tout tient dans la vue.

- Maps : Visuel ; Portes (liaison principale / autres portes) ; Carte de ville
  (Lieu & arrivée / Sorties vers ce lieu) ; Défis.
- Joueur : Identité & apparence ; Statistiques ; Techniques ; Recrutement.
  Les huit répliques de recrutement se choisissent dans une liste, sans huit
  éditeurs de texte ouverts à la fois.
- PNJ : Personnage ; Placement ; Dialogue. Le choix existant/composé est avant
  la tête et la tenue. Désactiver le dialogue masque son éditeur ; désactiver
  le recrutement sur map personnalisée masque ses champs inutiles.

Le nom de la nouvelle map est dans l'en-tête de son espace. Son emplacement
reste automatique et le choix manuel n'apparaît qu'en Avancé. Les fichiers
ROM/source/sauvegarde sont regroupés derrière « Fichiers du projet » dans
l'en-tête de l'application, avec un résumé toujours visible. Aucun changement
de sous-menu ou de mode Simple/Avancé ne réinitialise les formulaires.

Les aperçus suivent le contexte : minimap pour le visuel et les portes,
aperçu de la map reliée dans un onglet voisin, carte de ville pour le lieu.
Les commandes pour ajouter une map et pour enregistrer un lieu de carte ne
sont plus affichées ensemble. Les portraits gardent des cadres fixes pendant
le chargement des images.

### Sorties partagées vers un lieu

Un élément Destination définit toujours une arrivée principale depuis la
carte de ville. Dans « Sorties vers ce lieu », il possède sa sortie principale
et une liste d'autres sorties, chacune avec sa map, sa position et sa taille.
Ces sorties peuvent se trouver plusieurs fois sur la même map ou dans plusieurs
maps liées, et utilisent toutes le même point sur la carte de ville. Depuis
la carte, on arrive sur la map principale ; les autres zones se rejoignent
par leurs portes habituelles. Les champs 3D utilisent les unités du Studio.

Les autres sorties sont enregistrées dans `extra_exits` (liste de dictionnaires
`target_map`, `exit_position`, `exit_size`). Ce champ est facultatif pour les
anciens projets. La compilation réutilise les zones existantes et neutralise
les sorties retirées de ce lieu, sans réindexer les scripts. Les blocs spéciaux
sans marqueur de fin de l'archive mr_mbld sont laissés intacts.

Validation : 17 contrôles de destinations/Tokyo, 4 contrôles de libellés,
4 contrôles de navigation et conservation des formulaires, 2 contrôles de
sorties partagées. Sauvegarde/rechargement du projet et compilation complète
via le Studio testés avec trois sorties sur deux maps. Save source intacte.
Contrôle visuel des nouveaux éditeurs avec le skill Computer Use Windows.
Les nouvelles sorties multiples restent à confirmer en jeu.

## Fonctions suivantes

1. Editeur d'objets, coffres et points interactifs.
2. Editeur des profils de rencontres, equipes et recompenses.
3. Choix explicite d'une ROM de base et application des correctifs generaux
   comme la limite de joueurs.
4. Projets de batiments/interieurs relies aux cartes exterieures.

## Retours UX — v7.1

- Recrutement : minimap intégrée, filtre géographique et liste triée. Les 65 modèles de rencontre ont une map et une position extraites du jeu. Les positions prédéfinies sont affichées en lecture seule ; les maps personnalisées sont cliquables.
- Indice : champ élargi et aperçu de la phrase complète de Hillman (« D’après ce qu’on m’a dit, … serait … »).
- Fiche joueur : sexe, classe et école modifiables, ou conservation des valeurs du modèle. Dans unitbase.dat (96 octets), +0x52 contient le sexe et +0x53 l’âge ; la classe est dérivée de cet âge. L’école provient de uschool.dat. Les choix scolaires exposés sont 6e/12, 5e/13, 4e/14, 3e/15, ou aucune classe/0.
- Visuel : « scène extraite » devient « Dossier déjà préparé (avancé) », avec explication. Le calculateur accepte les dimensions utiles pour les échelles seules, ou les coins Blender et les bords de l’image pour recalculer aussi l’origine. Blender Y correspond à -Z dans le Studio.
- Portes : liste unique et éditeur commun. Les anciens champs internes restent compatibles avec les projets existants.
- Carte de ville : aperçus cliquables pour l’arrivée et les sorties, y compris les sorties supplémentaires. L’onglet est renommé « Sorties vers la carte ». Le clic règle X/Z ; la hauteur Y reste réglable séparément.
- Validation : 6 tests UX et 4 tests de navigation réussis. Compilation complète isolée d’un joueur avec sexe/classe/école et lecture de la ROM obtenue réussies ; sauvegarde source inchangée et fichiers temporaires supprimés. Contrôle visuel du recrutement effectué. L’affichage en jeu des nouveaux choix de fiche reste à confirmer.


### Simplification Lieu / Entrée & sorties

La fiche propose désormais une seule entrée « Aucune école ». Les identifiants
vides des anciens projets s’affichent avec ce choix commun.
La carte de ville comporte « Lieu » (nom, ville, point et map liée) et
« Entrée & sorties » (apparition unique, orientation, liste de sorties).
Aucune sortie n’est privilégiée : toutes se modifient et se retirent de la même
manière, même si elles sont sur une autre map que celle de l’apparition.
Les nouveaux projets enregistrent cette liste dans `exits`. L’absence de cette
clé conserve la lecture des anciens champs `exit_position`, `exit_size` et
`extra_exits`. Au moins une sortie est requise pour enregistrer ce lieu.

### Correction des noms et identifiants scolaires

schinfo.dat utilise des fiches de 48 octets : nom sur les 40 premiers,
puis 8 octets de métadonnées. Le découpage erroné en tranches de 12 octets
fragmentait les noms et multipliait les identifiants par quatre. Le sélecteur
et les libellés de tenues lisent maintenant les fiches complètes : Raimon=1,
Royal Academy=2, Services secrets=35. Aucune conversion automatique des anciens
choix enregistrés : un identifiant seul ne permet pas de déduire l’intention.


### Générateur de statistiques

Dans Joueur > Statistiques, sélectionner poste, niveau général et atouts,
puis « Générer / Relancer ». Les valeurs de départ et de niveau 99 ainsi que
les courbes sont remplies ; le poste de la fiche est synchronisé. Rien n’est
relancé automatiquement lors d’un changement de choix ou du rechargement.
Les atouts redistribuent le potentiel ; les niveaux changent sa force globale.
Dribble agit sur Précision et Puissance. Il s’agit de profils de création,
pas d’une reproduction de la formule officielle du moteur.
Chaque relance ajoute une faible variation. Les valeurs restent modifiables
manuellement ; les choix sont conservés dans `stat_generator` dans le projet.
Les anciens projets sans ce champ restent compatibles. Les boutons de
préréglages fixes restent disponibles.


### Compilation : map sans porte et échec d’injection

Une map sans porte 0x4027 peut désormais recevoir sa première porte : le script
utilise le format natif neutre à 25 champs, vérifié sur mr02b04/mr02i01.
Les références de destination sont ajoutées à la table locale de la map.
Le Studio vérifie la sauvegarde avant injection (source habituelle, ou fichier
sélectionné existant). Chaque joueur enrichit une copie de travail de la save,
ce qui conserve aussi les bits des joueurs précédents d’une même compilation.
La save n’est publiée qu’à la fin. En cas d’échec, les fichiers d’injection du
joueur sont restaurés et la copie temporaire supprimée. Cela n’efface pas les
entrées déjà laissées par des compilations échouées des versions précédentes.

### Équipes des défis de recrutement

Chaque nouveau joueur reçoit désormais une équipe personnelle, copiée depuis
l’équipe native de son modèle dans la ROM originale. Son ID y est ajouté une
seule fois ; son script de recrutement est redirigé vers cette nouvelle clé.
L’ancienne méthode ajoutait tous les personnages à l’équipe partagée du modèle,
ce qui accumulait Luca, Stella et les versions de Tom Dark après recompilation.
Les équipes existantes ne sont plus modifiées. Les tests vérifient l’isolation
de deux joueurs, l’exclusion de données polluées de compilations précédentes,
et le lien du script. Une injection complète isolée a également été vérifiée.
Les anciennes scènes déjà compilées restent inchangées ; recompiler crée le
nouveau joueur avec son équipe personnelle. Validation finale du match en jeu
encore nécessaire (nouvelle clé d’équipe ajoutée à l’archive).

### ROM de départ choisie avec joueurs

Le Studio accepte désormais une ROM de départ et des joueurs dans le même
projet. Il copie la ROM dans un dossier temporaire `_tmp_studio_base_*`, en
extrait les données, y cherche les slots libres et y applique les injections.
La reconstruction part de cette copie : en-tête, ARM9/ARM7, overlays et fichiers
non concernés viennent de la ROM choisie. Les outils de maps reçoivent les
chemins de travail via IE2_BUILD_DATA et IE2_BUILD_SOURCE, transmis uniquement
aux sous-processus de compilation. Les transferts de maps fusionnent ensuite
la nouvelle zone avec la ROM de travail contenant déjà les joueurs.
Le fichier source et rom/extracted restent intacts ; l’espace temporaire est
nettoyé après succès ou échec. Sans ROM choisie, la ROM originale est copiée et extraite de la même manière. Source et sortie doivent avoir des chemins différents. Les outils
restent spécifiques aux ressources compatibles Inazuma Eleven 2 ; choisir
une autre ROM ne convertit pas son format ou sa version du moteur.


### Base vierge par défaut

La référence par défaut est C:/Users/User/Documents/ie2-modding/rom/original/jeu.nds.
Un ancien projet dont `base_rom` est vide repart maintenant de cette ROM,
et non de rom/extracted. Le bouton « ROM originale » remet ce choix par défaut.
Les aperçus des occupants et minimaps consultent la même source que le compilateur.
Une ROM modifiée peut toujours être choisie explicitement. Les modifications
souhaitées doivent figurer dans le projet ou être déjà présentes dans cette
source choisie ; les injections résiduelles de rom/extracted ne sont pas reprises.
Validation : compilation réelle joueur depuis une source choisie ; compilation
complète College + Tom Dark + trois PNJ depuis une ROM modifiée réussie, sans
modifier la source ni les fichiers extraits habituels.

Deux compilations consécutives depuis la base originale ont été comparées :
les données des joueurs, équipes et scripts produites sont identiques. Le hash
de jeu.nds et celui des données joueur de rom/extracted restent inchangés ;
les copies temporaires sont supprimées après compilation.

### Capacité de l'équipe : 112 joueurs

Le Studio expose l'option dans le premier menu latéral « Paramètres du projet »,
section « Capacité de l'équipe » : « Autoriser jusqu'à 112 joueurs au lieu de
100 ». Ce menu rassemble également les ROM de départ/sortie, la sauvegarde et
le mode d'affichage ; l'ancien bandeau de fichiers en haut a été retiré. Le
réglage fonctionne aussi pour compiler une ROM sans autre élément dans la file.
Elle applique à la ROM de travail le correctif vérifié de
`tools/build_roster_112.py` juste avant publication : recrutement, sauvegarde,
chargement et pagination. L'option est enregistrée dans les paramètres JSON du
projet. Une ROM de départ déjà corrigée est reconnue ; une correction partielle
ou une variante incompatible arrête la compilation sans remplacer la ROM de
sortie. La capacité d'une ROM de départ déjà corrigée demeure à 112 même si la
case est désactivée. Test technique : application sur la ROM originale,
reconstruction, relecture et détection de la correction existante. Tests en jeu
du correctif documentés dans `notes/roster.md` ; multijoueur et gestion d'équipe
au-delà de 100 joueurs restent à vérifier.

## Disponibilité d'un joueur : Hillman, équipe, défi aléatoire

Fiche joueur > « Disponibilité du joueur » (`start_mode`, `tools/player_start_state.py`) :

| Mode | Sauvegarde produite |
|------|---------------------|
| `hillman` (défaut) | bit A à 1, B et C à 0 : le joueur est cherchable chez Hillman |
| `owned` | bits A, B, C à 1 et fiche ajoutée à l'équipe (le patch 112 joueurs est activé tout seul) |
| `encounter` | bits A, B, C à 0 : le joueur est invisible tant qu'on ne l'a pas rencontré |

Le mode `encounter` ajoute aussi une équipe adverse dans les défis aléatoires d'une map
(`tools/player_random_encounter.py`, champs `encounter_map` et `encounter_chance` = 5, 10, 20, 30 ou 50 %) :

- une copie de l'équipe du défi de recrutement est créée dans `team.pkb`, avec le joueur en première place
  (les défis affichent les quatre premiers adversaires) ;
- un nouveau profil est ajouté aux tables `rpgencountf.dat` et `rpgencountb.dat` : les équipes d'origine de la map
  gardent leurs proportions relatives, la nouvelle prend la chance choisie, le total reste 100 ;
- le script de la map (`25040000 + zone`) est redirigé vers ce nouveau profil ; les autres maps ne changent pas.
  Attention : les numéros de profil des scripts commencent à **1** (la ligne du fichier est `numéro - 1`). Vérifié sur 57 lieux :
  l'équipe de défi de chaque lieu est dans la ligne `numéro - 1` pour 35 d'entre eux, contre 5 dans la ligne `numéro`.
  Une première version écrivait la ligne décalée : la map redirigée lisait un autre profil et Harper n'apparaissait jamais.

Limites : 7 joueurs au plus par map, chances cumulées inférieures à 100 %, et la map doit déjà avoir un profil de défis
unique et actif (un lieu du jeu comme `mr02b07`, ou une map du projet avec défis activés).

Confirmé en jeu (ROM `test_harper_random_encounter_v2.nds`, Harper à 50 % sur `mr02b07`) : l'équipe apparaît dans les défis
et le joueur devient recrutable après le défi. Le modèle 3D et le sprite de Harper restent ceux du joueur d'origine
(normal pour ce test).

## Aperçu unifié du joueur

Fiche joueur > Identité & apparence : la carte « Aperçu du joueur » (`tools/player_preview_card.py`) montre côte à côte
le portrait, l'icône, le sprite complet (tête + corps), la tête animée et le personnage 3D (tête et corps du jeu, ou tête
Blender choisie). Elle se met à jour toute seule quand on change l'apparence, le gabarit, les images 2D, la coiffure ou la
tête 3D. La tête animée rejoue les séquences natives (animation et vue réglables). Le sprite complet suit le gabarit choisi.
Sans icône PNG, l'icône affichée est dérivée de la tête 2D, comme à la compilation. Tests : `test_studio_ux.py`.
Reste à voir en jeu : la correspondance exacte entre ces images et le rendu final.

## Équipement : chaussures et gants

Onglet « Équipement » (`tools/equipment_tab.py`, `tools/shoe_assets.py`, `tools/item_assets.py`, tests
`test_shoe_assets.py`, `test_item_assets.py`) :

- **Chaussures** : 76 modèles listés avec l'aperçu de la texture et le **modèle 3D avec les couleurs choisies**
  (le catalogue d'aperçu est une copie en mémoire, rien n'est écrit). On règle les 15 couleurs (l'indice 0 est la
  transparence) ; elles s'appliquent à tous les gabarits en versions B et S (`pbs` / `pss`).
- **Nom et description en jeu** : les objets (`item.dat` + `item.STR`, 512 emplacements de 96 octets, 308 utilisés) sont
  liés à un modèle par la ligne de `shoesinfo.dat` (octet +0x5A, hypothèse à confirmer). On peut renommer l'objet qui
  utilise le modèle et réécrire sa description (3 lignes de 40 caractères au plus, nom de 24 au plus ; limites
  prudentes, non mesurées en jeu).
- **Ajouter une nouvelle chaussure à la base du jeu** : crée un nouveau modèle 3D (numéro libre de 80 à 99, copie du
  modèle choisi avec les couleurs courantes), une nouvelle ligne de `shoesinfo.dat` et un nouvel objet (emplacement
  libre à partir de 308) avec son nom et sa description. Elle n'est obtenable que lorsqu'une boutique ou un coffre la
  donne (non géré pour l'instant).
- **Gants** : 35 palettes de 16 couleurs (`gloveinfo.dat`), modifiables. La palette utilisée par chaque gardien ou
  équipe reste à identifier.
- Chaque modification est un élément « Équipement » du projet (sauvegardé dans le JSON, appliqué à la compilation
  avant les PNJ). Modifier deux fois la même cible remplace l'élément précédent. Compilation de bout en bout vérifiée
  (chaussure modifiée, gants et nouvelle chaussure relus dans la ROM produite).
- **Confirmé en jeu** (2026-10-30, `test_equipement.nds`, écran d'équipement de Paul Siddon) : couleurs de
  chaussures (modèle 3D rouge en match), couleurs de gants (`gloveinfo.dat`), nom de l'objet (« Crampons de test »),
  description sur deux lignes, et le lien objet → modèle de chaussure via `shoesinfo.dat` (+0x5A). À tester : accents
  dans les textes, et la création d'une chaussure (objet obtenable via une boutique).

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

## Prochaines fonctions

1. Editeur d'objets, coffres et points interactifs.
2. Editeur des profils de rencontres, equipes et recompenses.
3. Choix explicite d'une ROM de base et application des correctifs generaux
   comme la limite de joueurs.
4. Projets de batiments/interieurs relies aux cartes exterieures.

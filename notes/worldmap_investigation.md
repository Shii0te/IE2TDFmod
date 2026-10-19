# Investigation des écrans noirs — 19 octobre 2026

## Périmètre et résultats vérifiés

- ROM de référence : `rom/build/test_sortie_carte_college.nds`.
- Sauvegarde lue : `saves/test_luca.sav`, 65536 octets.
- SHA256 sauvegarde : `bd02b792506190e1cfc224a9398d17109e224df8c98d22f1141d5d1b79fe5b04`.
- La map courante enregistrée à 0x5250 est `mr02b05` (quartier résidentiel).
- Aucune sauvegarde modifiée pendant cet audit.
- Audit reproductible en lecture seule : `python tools/audit_worldmap.py`.

## Défaut certain du patch expérimental

Overlay 48, base 0x02169240 : le hook à 0x0216A714 écrasait
`ldrb r3, [r0]` (mot ARM 0xE5D03000). La cave revenait à 0x0216A718 sans
réexécuter cette instruction. Dès 0x0216A720, r3 sert au calcul de la ville
(division par 12), puis le résultat indexe les ressources de carte.
Une valeur de r3 héritée de l'appelant peut donc sélectionner des ressources
hors tableau. C'est une régression démontrée par désassemblage ; l'attribution
de tous les écrans noirs à cette seule cause exige encore un test d'exécution.

La ROM de référence possède toujours l'instruction d'origine. Le dernier essai
`test_zone_clone_tokyo.nds` ne différait de cette référence que par le fichier
d'overlay 48. L'essai `test_zone_college_tokyo_v2.nds` diffère aussi par
`data_iz/logic/fr/gmapbase_02.dat`. ARM9 et toutes les autres ressources sont
identiques dans les deux comparaisons. Ces comparaisons ne prouvent pas à elles
seules le bon fonctionnement en jeu de la référence.

## Organisation des destinations : correction d'une hypothèse

Les 12 enregistrements d'une ville ne sont pas rangés par numéro de destination.
Le patch copiait les positions physiques 7 vers 8 du bloc Tokyo. Ce n'est pas
équivalent à copier la destination 7 vers une destination libre 8.

La fonction 0x0209E6E4 utilise :

- r0 : objet global (0x020D3B60 pour les appels observés) ;
- r1 : identifiant global d'affichage, ville = r1 / 12, affichage = r1 % 12 ;
- r2 : identifiant de destination, stocké modulo 12 ;
- r3 : événement de sélection, conservé s'il vaut zéro lors d'une mise à jour.

Elle cherche d'abord une destination existante et refuse certaines collisions
d'affichage ; sinon elle remplit le premier enregistrement dont l'affichage
vaut zéro. Les données sont à objet + 0xA4 + ville*0x60 + position*8 :
octet affichage, octet destination, deux octets réservés, événement u32.
L'appelant de script se trouve dans l'overlay 15, à 0x0215F0D0.
0x0209E14C, envisagée précédemment, travaille sur une autre table à +0x648 :
ne pas l'utiliser pour ajouter un point de carte.

L'affichage dans l'overlay 48 (0x0216A344) parcourt les positions physiques,
puis indexe la table de sélection avec l'octet affichage ; 0x02169250 retrouve
l'événement par l'octet destination. Les deux champs ont donc des rôles séparés.

## Sauvegarde : correspondance structurelle à confirmer par le chargeur

À 0x4DCC, un bloc de 12 enregistrements a exactement cette forme. Les octets
affichage/destination sont, dans l'ordre physique :
`3,5,1,8,9,6,10,11,2,7,4,0`, les deux octets étant égaux dans chaque entrée.
L'événement vaut 21110000 pour toutes les entrées non nulles sauf 10, qui vaut
zéro. La position physique 8 contient donc la destination 2, déjà occupée.
L'offset de sauvegarde reste candidat tant que la copie du chargeur vers
l'objet global n'a pas été suivie ; ne pas patcher le .sav sur cette seule base.

L'événement 21110000 existe dans l'archive EVE et contient 2436 commandes.
Il est partagé : copier son identifiant ne suffit pas à définir une arrivée
dans la map College. Le routage au sein de cet événement reste à décoder.

## Travail encore nécessaire avant validation finale

1. Suivre le chargement du bloc sauvegardé vers l'objet global.
2. Décoder le routage de l'événement partagé vers les maps et points d'arrivée.
3. Relier explicitement affichage, libellé, zone de clic et destination College.
4. Vérifier l'ouverture depuis `mr02b05`, l'entrée dans College et le retour,
   puis sauvegarder/recharger et vérifier la caravane.

Aucun nouveau test en émulateur n'a été réalisé pendant cet audit. Aucun nouveau
succès en jeu ne doit être déduit de la seule validation des fichiers.

## Nettoyage

`test_zone_clone_tokyo.nds` et sa copie `.sav` supprimés après comparaison.
`test_zone_college_tokyo_v2.nds` est verrouillée par un autre processus :
conservée, sans forcer la fermeture de l'émulateur.

## Extension expérimentale construite après poursuite de l'analyse

Les conclusions graphiques précédentes doivent être corrigées : la ville 0
est le Japon (`MGMap_01.SPF_`), la ville 1 est Tokyo (`MGMap_02.SPF_`).
Tokyo comporte **neuf** zones : le neuvième sprite `MADNP36.PAC` représente
l'hôpital. Ce n'est pas un emplacement libre. Ses ressources sont préservées.

### Route normale trouvée

`EVE/EVET` clé **25010100** est le routeur des arrivées depuis la carte.
Il lit la destination sélectionnée (opcode 0x4053), puis une sélection
0x600B/0x600D choisit le nom de map (0x4019) et les positions/rotations des
équipiers (0x305A/0x305C). La destination 24 n'avait aucun cas existant.
Le prototype ajoute ce cas, vers `mr99i05`, arrivée (-9.5, 4.8, -26),
rotation 0. Les commandes des anciennes routes sont conservées, avec
réindexation des références et des identifiants de textes.

### Fichiers graphiques SFP

Dans le SFP extérieur, +0x10 contient la base du SFP intérieur de ressources.
La première entrée de répertoire donne l'offset de début des noms ; elle
délimite donc aussi le répertoire à 16 octets par entrée, à partir de +0x20.
Une entrée contient : offset du nom, taille, offset en unités de 32 octets
**relatif au SFP intérieur**, drapeaux. Il ne faut pas lire les 264 derniers
octets du fichier : un alignement final existe.

Le prototype ajoute `MADNP37.PAC` (libellé bitmap College), une douzième
géométrie dans `GMAP_DRAW_INFO_02.DAT` et des voisins de navigation. Le point
est dans la partie inférieure droite de Tokyo, au-dessus des boutons de voyage.

### Extension du menu

Le tableau de sélection à objet+0x54 possède 12 octets d'origine ; l'octet
suivant, objet+0x60, n'est jamais relu comme mot dans l'overlay 48. Il devient
le treizième octet de sélection. La mise à zéro passe de 12 à 13 octets.
L'allocation de l'objet reste inchangée (0x174 octets).

La ressource supplémentaire utilise le descripteur 14, déjà compris dans
le tableau de 22 descripteurs et son nettoyage. Les descripteurs 12 et 13
(fond et curseur) restent inchangés. Les boucles de chargement vidéo/dessin
parcourent un point de plus ; deux hooks redirigent uniquement le point 12
vers le descripteur 14. Les autres villes n'ont aucune nouvelle ressource.

Le registre des destinations reste à 12 enregistrements physiques par ville.
Un hook cherche un emplacement libre dans Tokyo et inscrit affichage 12,
destination 12, événement commun 21110000. Il refuse d'écraser une table pleine
et rejoue l'instruction d'origine `ldrb r3,[r0]`. Le point physique libre dans
la sauvegarde test est le dernier (position 11). Aucun agrandissement du .sav.

La sélection produit l'identifiant 24 (1*12+12). La sortie nord du collège
utilise l'identifiant courant 12 ; un hook traite ce reste zéro particulier
comme le nouveau point 12 dans la ville 1. La carte initiale sauvegardée reste
le quartier résidentiel. L'autre sortie de voyage du collège reste inchangée.

### Construction et contrôles

- Construction : `python tools/build_worldmap_college.py`.
- Sortie : `rom/build/test_carte_college.nds` et copie `.sav` de `test_luca.sav`.
- Vérification : `python tools/test_worldmap_college.py` — **9 tests réussis**.
- Exécution interprétée des instructions ARM réellement extraites : chargement
  du registre courant pour 120 identifiants, enregistrement idempotent,
  refus de table pleine, traitement des restes, index des ressources.
- Vérifications de fichiers : toutes les ressources graphiques originales
  identiques sauf la géométrie étendue, toutes les anciennes routes conservées,
  seules les clés d'archives attendues modifiées, ARM9/ARM7 et save source intacts.
- Aucun résultat en jeu confirmé. L'automatisation DeSmuME a ouvert la boîte
  de chargement, mais l'accès au champ de fichier n'a pas fonctionné ; la ROM
  n'a donc pas été chargée par l'automatisation.

Validation encore requise : chargement de la save, sortie résidentielle vers
Tokyo, sélection College au stylet et à la croix, arrivée dans College,
sortie nord, autres villes, hôpital, caravane et sauvegarde/rechargement.

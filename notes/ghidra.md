# Ghidra : analyse et décompilation du code du jeu

Objectif long terme : décompiler tout le code (ARM9 + overlays), puis éventuellement porter le jeu sur PC.

## Installation (2026-10-14, hors du dépôt, dans `C:\Tools\`)

| Élément | Version | Source | Contrôle |
|---------|---------|--------|----------|
| JDK | Eclipse Temurin 21.0.12 | winget `EclipseAdoptium.Temurin.21.JDK` | empreinte vérifiée par winget |
| Ghidra | **12.0.4** (pas la 12.1.4 : l'extension NDS n'est compatible que jusqu'à 12.0.4) | `NationalSecurityAgency/ghidra`, release `Ghidra_12.0.4_build` | SHA-256 identique à celui publié par GitHub |
| NTRGhidra (chargeur NDS) | v1.5.1, build pour Ghidra 12.0.4 | `pedro-javierf/NTRGhidra`, Apache-2.0 | SHA-256 identique à celui publié par GitHub |

- Ghidra : `C:\Tools\ghidra_12.0.4_PUBLIC\` ; l'extension est dépaquetée dans `Ghidra\Extensions\NTRGhidra\` (un zip posé dans `Extensions\Ghidra\` n'est installé que par l'interface graphique, pas en mode headless).
- `support\launch.properties` : `JAVA_HOME_OVERRIDE` pointe vers le JDK 21 (le `java` du PATH est un Java 8, trop ancien).
- Projet Ghidra : `C:\Tools\ghidra_projects\IE2` (programme `jeu.nds`). Le chargeur exige que la ROM reste au chemin d'import : `rom/original/jeu.nds`.
- Au premier import, une fenêtre « Choose CPU » demande ARM7 ou ARM9 : **ARM9** (code du jeu). L'ARM7 (son, tactile) reste à importer séparément si besoin.

## Résultat de l'import (vérifié)

Langage `ARM:LE:32:v5t`. Bloc principal `ARM9_Main_Memory` à `0x02000000`, 794 648 octets (= ARM9 décompressé), 98 blocs `overlay_d_NN` (adresses d'exécution des overlays, qui se recouvrent), mémoire matérielle (E/S `0x04000000`, WRAM partagée, palettes, VRAM).

## Commandes utiles

```
# lister le contenu du programme
C:\Tools\ghidra_12.0.4_PUBLIC\support\analyzeHeadless.bat C:\Tools\ghidra_projects IE2 -process -noanalysis -scriptPath tools\ghidra -postScript ProgramInfo.java
# analyse automatique (longue)
C:\Tools\ghidra_12.0.4_PUBLIC\support\analyzeHeadless.bat C:\Tools\ghidra_projects IE2 -process jeu.nds
```

Scripts Ghidra du projet : `tools/ghidra/`.

## Pistes

- Les fonctions déjà comprises à la main (CRC32 de la save en `0x02039784`, routine de recherche de Hillman dans l'overlay 0 vers `0x02117CAC`, chargeur de `usearch`…) servent d'ancres pour nommer le reste.
- Le jeu utilise le SDK Nintendo (DWC 5.6, WiFi 3.4) et Mobiclip pour les vidéos ; aucune signature de compilateur trouvée.
- Dépôt `morluto/rea` (serveur MCP de rétro-ingénierie) : outil général, ne connaît pas les formats DS ; utile éventuellement pour piloter Ghidra depuis l'agent.

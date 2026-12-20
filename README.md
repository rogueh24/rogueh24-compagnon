# Compagnon PC Rogueh24 (v0.1.0 — Prototype)

Petit logiciel local (Python 3 seul, **rien à installer**) pour relier votre bibliothèque de jeux PC à votre backlog [rogueh24.fr](https://rogueh24.fr) et, en option, à votre dock OBS.

## Ce que fait le prototype

- **Détection locale des launchers** (lecture seule) :
  - **Steam** : registre `HKCU\Software\Valve\Steam`, `libraryfolders.vdf`, `appmanifest_*.acf`, et temps de jeu dans `userdata/*/config/localconfig.vdf` (outils/runtimes exclus automatiquement).
  - **Epic Games** : `C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item`.
  - **GOG** : registre `HKLM\SOFTWARE\WOW6432Node\GOG.com\Games\*`.
  - **Playnite** : `%APPDATA%\Playnite\library\games` ou `%LOCALAPPDATA%\Playnite\library\games`.
- **Détection du jeu en cours** : surveille les processus Windows (`ctypes` `kernel32`, zéro dépendance) et suit la durée de session.
- **Croisement avec les tests Rogueh24** : lit et met en cache (6 h) `https://rogueh24.fr/wp-content/uploads/rh24/recherche.json` pour afficher la note et le lien vers le test de chaque jeu PC détecté.
- **Synchro Backlog** : communique avec les endpoints REST `rogueh24/v1/compagnon/ping` et `/sync` de `rogueh24-ultimate` via un **Mot de passe d'application WordPress** (stocké localement dans `%APPDATA%\Rogueh24Compagnon\config.json`, jamais renvoyé au navigateur ni commité).
- **Pont OBS (optionnel)** : si activé, met à jour uniquement la clé `jeu` dans le dock OBS local (`http://127.0.0.1:8771/`) sans écraser les autres réglages.

## Lancer

Double-cliquez sur **`Compagnon RH24.bat`** ou exécutez :

```powershell
python -X utf8 serveur.py
```

Puis ouvrez <http://127.0.0.1:8772/> (ou laissez le `.bat` ouvrir le navigateur).

## Limites connues (v0.1.0)

- Les endpoints `rogueh24/v1/compagnon/*` sont dans `rogueh24-ultimate` sur `main` mais **pas encore déployés en production** sur `rogueh24.fr`.
- Le temps de jeu local n'est enregistré qu'en mémoire/JSON dans `%APPDATA%\Rogueh24Compagnon\sessions.json` à la fin d'une session.
- Pas encore d'icône dans la zone de notification (systray) ni de lancement automatique au démarrage de Windows.
- La synchro ne crée pas encore de nouvelles fiches IGDB côté serveur : elle met à jour les jeux déjà présents dans votre backlog.

## Tests

```powershell
python -X utf8 scanner.py
python -X utf8 -m unittest discover -s tests -v
```

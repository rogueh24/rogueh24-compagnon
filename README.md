# Compagnon PC Rogueh24 (v0.3.0 — Application Windows)

Application Windows autonome pour relier votre bibliothèque de jeux PC à votre backlog [rogueh24.fr](https://rogueh24.fr) et, en option, à votre dock OBS — **sans rien installer ni Python requis**.

## Télécharger et lancer (`Rogueh24-Compagnon.exe`)

1. Téléchargez **`Rogueh24-Compagnon.exe`** (~19 Mo) depuis la dernière [release GitHub](https://github.com/rogueh24/rogueh24-compagnon/releases/latest).
2. Double-cliquez dessus : une fenêtre native s'ouvre directement (moteur Edge WebView2 intégré à Windows), et une icône **R24** apparaît près de l'horloge (systray).
3. Fermer la fenêtre laisse le Compagnon actif en arrière-plan pour continuer à détecter vos jeux (clic droit sur l'icône **R24** → *Ouvrir*, *Rescanner les jeux*, *Synchroniser le backlog*, *Démarrer avec Windows*, *Quitter*).

> **Avertissement Windows SmartScreen** : comme l'application est gratuite et ne dispose pas encore d'un certificat de signature payant (~100–300 €/an), Windows affiche *« Windows a protégé votre PC »* au premier lancement. Cliquez sur **Informations complémentaires → Exécuter quand même**. Le code source complet et l'empreinte **SHA-256** sont publiés avec chaque release GitHub pour vérification.

## Ce que fait l'application

- **Détection locale des launchers** (lecture seule) :
  - **Steam** : registre `HKCU\Software\Valve\Steam`, `libraryfolders.vdf`, `appmanifest_*.acf`, et temps de jeu dans `userdata/*/config/localconfig.vdf` (outils/runtimes exclus automatiquement).
  - **Epic Games** : `C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item`.
  - **GOG** : registre `HKLM\SOFTWARE\WOW6432Node\GOG.com\Games\*`.
  - **Xbox / PC Game Pass** : `XboxGames\*\Content\MicrosoftGame.config` sur tous les lecteurs locaux.
  - **Ubisoft Connect** : registre `HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs\*`.
  - **EA App / Origin** : registre `HKLM\SOFTWARE\WOW6432Node\Electronic Arts\*` et `EA Games\*`.
  - **Playnite** : `%APPDATA%\Playnite\library\games` ou `%LOCALAPPDATA%\Playnite\library\games`.
- **Dossiers de jeux perso** : pour les jeux installés hors boutique (ex. `C:\Games`), ajoutez le dossier dans Réglages → « Dossiers de jeux ». Chaque sous-dossier qui contient un `.exe` devient un jeu « Perso » (nom nettoyé, renommable), suivi comme les autres (jeu en cours, temps, backlog). Rien ne change si vous n'ajoutez aucun dossier.
- **Historique des sessions** : conserve localement les 200 dernières sessions jouées (`history.json`) avec cumul des 7 derniers jours.
- **Vérification de mise à jour** : interroge silencieusement la dernière release GitHub publique (cache 1 h) et affiche un bandeau discret si une version plus récente est disponible.
- **Détection du jeu en cours** : surveille les processus Windows (`ctypes` `kernel32`, zéro dépendance) et suit la durée de session.
- **Croisement avec les tests Rogueh24** : lit et met en cache (6 h) `https://rogueh24.fr/wp-content/uploads/rh24/recherche.json` pour afficher la note et le lien vers le test de chaque jeu PC détecté.
- **Synchro Backlog** : communique avec les endpoints REST `rogueh24/v1/compagnon/ping` et `/sync` de `rogueh24-ultimate` (actifs en ligne depuis **`v6.10.466`**) via un **Mot de passe d'application WordPress** (stocké localement dans `%APPDATA%\Rogueh24Compagnon\config.json`, jamais renvoyé au navigateur ni commité).
- **Démarrage avec Windows (opt-in)** : case à cocher dans les réglages ou dans le menu du systray (inscrit `Rogueh24-Compagnon.exe --minimized` dans `HKCU\...\Run`, sans droits admin).
- **Carnets de test (v0.9.0)** : pour les comptes qui écrivent des tests sur le site. En jeu, Ctrl+Alt+C garde une capture et Ctrl+Alt+N une note ; en mode automatique, l'IA du site regarde le jeu toutes les 3 minutes et garde les bonnes images, annotées. « Vider » envoie dans la corbeille Windows.
- **Jeux de console (v0.9.7)** : avec le dock OBS et une carte de capture, le jeu de console diffusé ou enregistré compte aussi, et ses captures vont au carnet.
- **Sécurité (v0.9.8)** : le Compagnon ne répond qu'à votre compte Windows, ignore les autres pages web, et oublie la connexion quand on change de site.
- **Pont OBS (optionnel)** : met à jour uniquement la clé `jeu` dans le dock OBS local (`http://127.0.0.1:8771/`) sans écraser les autres réglages. Ce réglage n'apparaît que si le pont est déjà activé ou si un dock OBS répond sur votre PC.

## Lancer depuis les sources / Compiler le `.exe`

```powershell
# Mode source (Python 3 seul)
python -X utf8 app_desktop.py      # fenêtre native + systray (ou Compagnon RH24.bat)
python -X utf8 scanner.py          # scan lecture seule en console
python -X utf8 -m unittest discover -s tests -v

# Recompiler dist/Rogueh24-Compagnon.exe (venv isolé .venv-build)
python -X utf8 build_exe.py
```

## Limites connues (v0.3.0)

- Binaire non signé (avertissement SmartScreen au premier lancement).
- Connexion via Mot de passe d'application WordPress (un bouton « Connecter mon compte en 1 clic » est prévu dans une prochaine version).
- La synchro ne crée pas encore de nouvelles fiches IGDB côté serveur : elle met à jour les jeux déjà présents dans votre backlog.

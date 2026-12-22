**v0.7.5** (release GitHub Latest publiée le 22/12/2026 avec accord du propriétaire ; corrige « Impossible de vérifier les mises à jour » : certificats `certifi` embarqués, empreinte `37f81246…`. La 0.7.4 ne peut pas se mettre à jour seule sur ces PC : téléchargement manuel une fois): application Windows autonome (**`Rogueh24-Compagnon.exe`**, ~19,6 Mo, compilée avec PyInstaller + `pywebview` WebView2 + `pystray` + `Pillow`). Détecte les jeux installés **et non installés** des bibliothèques PC (**7 boutiques** : Steam + `localconfig.vdf`, Epic Games + `catcache.bin`, GOG + Galaxy 2.0 SQLite lecture seule, Playnite bibliothèque complète, Xbox Game Pass, Ubisoft Connect, EA App), fusionne temps de jeu et doublons, suit le jeu en cours et l'historique des sessions (7 j), croise avec le catalogue des tests `rogueh24.fr` (`recherche.json`), propose la **connexion 1-clic navigateur / Google One Tap** (jeton SHA-256 révocable `rh24c_…` via `X-RH24-Compagnon-Token` / `Authorization: Bearer`, modale `? Aide` 4 cartes (5 avec OBS), bouton Déconnecter, Connexion avancée repliée), un **auto-update sécurisé SHA-256** (`SHA256SUMS.txt` + relance en 1 clic), synchronise le backlog via WordPress REST (`rogueh24/v1/compagnon/ping`, `/sync` et `/revoke`, actifs en ligne), et peut prévenir le dock OBS local (`http://127.0.0.1:8771/`). Tests unitaires : `49/49` OK.

**Pont OBS caché aux autres (21/12/2026, dans `v0.6.1`)** : option perso du propriétaire. Case, URL, « Tester OBS », ligne d'état et carte d'aide n'apparaissent que si `obs_bridge` est allumé OU si un dock répond (sonde `pont_obs.dock_repond`, 0,6 s, en fond au démarrage, `obs_visible` dans `/api/etat`). Sinon rien à l'écran, aide renumérotée. Planche : `docs/obs-cache-avant-apres.jpg`.

**Pont OBS rend la main (21/12/2026, bug vu en live, dans `v0.6.1`)** : Wallpaper Engine (toujours lancé) était pris pour le jeu et son titre restait sur le stream. Désormais : les logiciels Steam qui tournent en fond (Wallpaper Engine, Borderless Gaming, Lossless Scaling, SteamVR, OBS Studio, Soundpad) sont exclus (`STEAM_OUTILS_IDS`), et quand le jeu se ferme ou qu'on quitte le Compagnon, la clé `jeu` est retirée du dock (`mettre_a_jour_jeu_obs(url, None)`) : il reprend son réglage `auto` (catégorie Twitch). Un jeu hors boutique n'est détecté que si son dossier est ajouté (dossiers perso, `v0.7.0`) ; sinon le dock garde son réglage.

**Dossiers de jeux perso (21/12/2026, `v0.7.0`)** : `config.dossiers_jeux` (liste, 20 max) et `config.noms_perso` (clé `perso:…` → nom). `scanner.scanner_dossiers_perso` : chaque sous-dossier avec un `.exe` (3 niveaux max, installeurs ignorés) = un jeu `store: "perso"` ; si le dossier choisi a lui-même un `.exe` à sa racine, c'est un seul jeu. Nom nettoyé par `nettoyer_nom_dossier` (versions, crochets, étiquettes de boutique). Clé tirée du nom nettoyé (`perso:valor-mortis`) : deux copies du même jeu restent un seul jeu, l'autre dossier va dans `extra_dirs` (pris en compte par `detecteur.identifier_jeu_actif`). API : `/api/dossiers/ajouter` (sélecteur Windows natif via pywebview, tkinter en lancement depuis les sources), `/api/dossiers/retirer`, `/api/jeux/renommer`. Le site range `perso` dans `other` (rapprochement par titre). Planche : `docs/planche-compagnon-v07.jpg`. Sélecteur essayé sur l'exe compilé.

**Jeux gratuits (22/12/2026, `v0.8.0`, NON publiée)** : panneau « Jeux gratuits » au-dessus de la bibliothèque (caché s'il n'y a rien). `client_site.charger_gratuits` lit `GET rogueh24/v1/gratuits` (plugin 6.10.497 : publier l'exe APRÈS lui) toutes les 30 min, en fond ; `marquer_possedes` compare les titres normalisés à toute la bibliothèque : « Vous l'avez » ou « Pas dans votre bibliothèque » (rien si les jeux non installés sont exclus : la liste est incomplète). Titre à titre : une édition au nom différent peut échapper.

## Règles

1. **Aucun secret dans ce dépôt** : la configuration et le Mot de passe d'application vivent dans `%APPDATA%\Rogueh24Compagnon\config.json` (hors git). Ne jamais les afficher ni les journaliser.
2. **Sécurité réseau** : le serveur embarqué écoute uniquement sur `127.0.0.1:8772`, vérifie l'en-tête `Origin` sur chaque `POST`, et refuse l'envoi du Mot de passe d'application en HTTP non chiffré hors `localhost`/`127.0.0.1`.
3. **Zéro `innerHTML`** sur des données dynamiques dans l'interface web (`textContent` / `createElement` uniquement).
4. **Outils gratuits** : pas de dépendance payante. Ne jamais commiter `.venv-build/`, `build/`, `dist/`, `*.exe`.
5. Répondre **en français**, simplement.

## Commandes utiles

- Lancer depuis les sources : `python -X utf8 app_desktop.py` (ou `Compagnon RH24.bat`).
- Test de détection seul : `python -X utf8 scanner.py`.
- Tests unitaires : `python -X utf8 -m unittest discover -s tests -v`.
- Compiler le `.exe` : `python -X utf8 build_exe.py` → `dist/Rogueh24-Compagnon.exe` + `dist/SHA256SUMS.txt`.
- Vérifier le `.exe` compilé : `dist\Rogueh24-Compagnon.exe --self-test`.

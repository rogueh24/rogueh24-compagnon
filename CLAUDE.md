# Compagnon PC Rogueh24 — consignes

**v0.6.0** : application Windows autonome (**`Rogueh24-Compagnon.exe`**, ~19,6 Mo, compilée avec PyInstaller + `pywebview` WebView2 + `pystray` + `Pillow`). Détecte les jeux installés **et non installés** des bibliothèques PC (**7 boutiques** : Steam + `localconfig.vdf`, Epic Games + `catcache.bin`, GOG + Galaxy 2.0 SQLite lecture seule, Playnite bibliothèque complète, Xbox Game Pass, Ubisoft Connect, EA App), fusionne temps de jeu et doublons, suit le jeu en cours et l'historique des sessions (7 j), croise avec le catalogue des tests `rogueh24.fr` (`recherche.json`), propose la **connexion 1-clic navigateur / Google One Tap** (jeton SHA-256 révocable `rh24c_…` via `X-RH24-Compagnon-Token` / `Authorization: Bearer`, modale `? Aide` 5 cartes, bouton Déconnecter, Connexion avancée repliée), un **auto-update sécurisé SHA-256** (`SHA256SUMS.txt` + relance en 1 clic), synchronise le backlog via WordPress REST (`rogueh24/v1/compagnon/ping`, `/sync` et `/revoke`, actifs en ligne), et peut prévenir le dock OBS local (`http://127.0.0.1:8771/`). Tests unitaires : `24/24` OK.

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

# Compagnon PC Rogueh24 — consignes

**v0.2.0** : application Windows autonome (**`Rogueh24-Compagnon.exe`**, ~19 Mo, compilée avec PyInstaller + `pywebview` WebView2 + `pystray` + `Pillow`). Détecte les jeux installés sur le PC (Steam, Epic Games, GOG, Playnite), suit le jeu en cours, croise avec le catalogue des tests `rogueh24.fr` (`recherche.json`), synchronise le backlog via WordPress REST (`rogueh24/v1/compagnon/ping` et `/sync`, actifs en ligne depuis `rogueh24-ultimate` `v6.10.466`), et peut prévenir le dock OBS local (`http://127.0.0.1:8771/`).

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
- Compiler le `.exe` : `python -X utf8 build_exe.py` → `dist/Rogueh24-Compagnon.exe` + SHA-256.
- Vérifier le `.exe` compilé : `dist\Rogueh24-Compagnon.exe --self-test`.

# Compagnon PC Rogueh24 — consignes

Prototype **v0.1.0** : petit utilitaire local (Python 3 stdlib seul, zéro dépendance pip) qui détecte les jeux installés sur le PC (Steam, Epic Games, GOG, Playnite), suit le jeu en cours d'exécution, croise avec le catalogue des tests `rogueh24.fr` (`recherche.json`), synchronise le backlog via WordPress REST (`rogueh24/v1/compagnon/ping` et `/sync` avec Mot de passe d'application), et peut prévenir le dock OBS local (`http://127.0.0.1:8771/`).

## Règles

1. **Aucun secret dans ce dépôt** : la configuration et le Mot de passe d'application vivent dans `%APPDATA%\Rogueh24Compagnon\config.json` (hors git). Ne jamais les afficher ni les journaliser.
2. **Sécurité réseau** : le serveur écoute uniquement sur `127.0.0.1:8772`, vérifie l'en-tête `Origin` sur chaque `POST`, et refuse l'envoi du Mot de passe d'application en HTTP non chiffré hors `localhost`/`127.0.0.1`.
3. **Zéro `innerHTML`** sur des données dynamiques dans l'interface web (`textContent` / `createElement` uniquement).
4. **Outils gratuits** : Python standard library uniquement.
5. Répondre **en français**, simplement.

## Commandes utiles

- Lancer l'application : double-clic sur `Compagnon RH24.bat` (ou `python -X utf8 serveur.py`).
- Test de détection seul (lecture seule) : `python -X utf8 scanner.py`.
- Tests unitaires : `python -X utf8 -m unittest discover -s tests -v`.

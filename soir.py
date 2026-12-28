"""« Ce soir » : des jeux de la bibliothèque et du backlog, installés ou non, selon le temps qu'on a. Aucune écriture."""
from __future__ import annotations

import os
import random
import re
import time
import webbrowser
from pathlib import Path

from client_site import normaliser_titre_jeu, verifier_url_securisee
from detecteur import _est_exe_auxiliaire

JOUR = 86400
SOIREE = 240  # à partir de là, un long jeu ne gêne plus


def _heures(h: float) -> str:
    return f"{max(1, round(h))} h"


def _raison(j: dict, info: dict, temps: int, maintenant: float) -> tuple[int, str, str]:
    """(score, type, texte) : pourquoi ce jeu, ce soir."""
    joue = int(j.get("playtime_total_minutes") or 0)
    duree = float(info.get("h") or 0)
    reste = duree - joue / 60
    jours = (maintenant - int(j.get("last_played") or 0)) / JOUR
    if joue and duree and 0 < reste * 60 <= temps:
        return 100, "fin", f"À finir : {_heures(reste)}"
    if info.get("s") == "playing" or (joue >= 15 and jours <= 30):
        return 80 - min(30, int(max(0, jours))), "encours", "En cours"
    if duree and duree * 60 <= temps:
        return 75, "court", f"Fini ce soir : {_heures(duree)}"
    if info.get("f"):
        return 60, "coeur", "Coup de cœur"
    if duree and duree <= 8:
        return 52, "court", f"Court : {_heures(duree)}"
    long = -25 if duree > 30 and temps < SOIREE else 0
    if int(info.get("n") or 0) >= 80:
        return 45 + long, "note", f"Bien noté : {int(info['n'])}"
    if joue:
        return 25 + long, "reprise", "À reprendre"
    return 15 + long, "neuf", f"Jamais lancé : {_heures(duree)}" if duree else "Jamais lancé"


def du_backlog(autres: list[dict], jeux: list[dict]) -> tuple[list[dict], dict]:
    """Les jeux du backlog absents du PC (autre titre que ceux déjà là), au format de la bibliothèque."""
    pris = {normaliser_titre_jeu(j["title"]) for j in jeux}
    neufs = [a for a in autres if normaliser_titre_jeu(a["t"]) not in pris]
    return (
        [{"key": f"backlog:{a['i']}", "title": str(a["t"]), "store": "backlog", "installed": False,
          "playtime_total_minutes": int(a.get("p") or 0), "last_played": int(a.get("d") or 0)} for a in neufs],
        {f"backlog:{a['i']}": a for a in neufs},
    )


def proposer(jeux: list[dict], infos: dict, temps: int, *, sans_testes: bool = False, combien: int = 24, maintenant: float | None = None) -> list[dict]:
    """Les jeux du soir, du meilleur au moins bon ; par groupe de 4, deux au plus pour la même raison.

    `sans_testes` : qui écrit des tests a déjà fait les jeux testés. L'ordre change chaque jour, pas à chaque clic."""
    t = time.time() if maintenant is None else maintenant
    alea = random.Random(f"{int(t // JOUR)}-{temps}")
    notes = []
    for j in sorted(jeux, key=lambda x: x["key"]):
        hasard = alea.random() * 12 + (6 if j.get("installed", True) else 0)
        info = infos.get(j["key"]) or {}
        if j.get("playing_now") or info.get("s") == "done" or (sans_testes and j.get("rh24_test")):
            continue
        score, genre, texte = _raison(j, info, temps, t)
        cover = str(info.get("c") or "")
        notes.append((score + hasard, genre, {
            "key": j["key"], "title": j["title"], "store": j["store"], "reason": texte, "installed": bool(j.get("installed", True)),
            "cover": cover if cover.startswith("https://images.igdb.com/") else "",
        }))
    notes.sort(key=lambda n: -n[0])
    choix: list[dict] = []
    while notes and len(choix) < combien:
        groupe: list[str] = []
        for _ in range(4):
            i = next((i for i, n in enumerate(notes) if groupe.count(n[1]) < 2), 0)
            if not notes:
                break
            _, genre, jeu = notes.pop(i)
            groupe.append(genre)
            choix.append(jeu)
    return choix[:combien]


def trouver_exe(dossier: Path, titre: str) -> Path | None:
    """Le programme du jeu, seulement s'il ne fait pas de doute ; sinon None (on ouvrira le dossier)."""
    niveau = [dossier]
    nom = normaliser_titre_jeu(titre).replace(" ", "")
    for _ in range(3):
        exes, suite = [], []
        for d in niveau:
            try:
                for f in d.iterdir():
                    if f.is_dir():
                        suite.append(f)
                    elif f.suffix.lower() == ".exe" and not _est_exe_auxiliaire(f.name) and not re.match(r"unins|setup|vc_?redist|dxsetup|crash", f.name, re.I):
                        exes.append(f)
            except OSError:
                continue
        if len(exes) == 1:
            return exes[0]
        if exes:
            memes = [f for f in exes if len(n := normaliser_titre_jeu(f.stem).replace(" ", "")) >= 3 and (n in nom or nom in n)]
            return memes[0] if len(memes) == 1 else None
        niveau = suite
    return None


def ouvrir_backlog(site: str) -> dict:
    ok, erreur = verifier_url_securisee(site)
    if ok:
        webbrowser.open(site + "/backlog/")
    return {"ok": ok, "opened": "backlog", **({} if ok else {"error": erreur})}


def lancer(jeu: dict) -> dict:
    """Lance un jeu de la bibliothèque (jamais un chemin reçu de la page). Pas installé : Steam et GOG le proposent."""
    try:
        if jeu.get("store") == "steam" and str(jeu.get("steam_appid") or "").isdigit() and int(jeu["steam_appid"]) > 0:
            os.startfile(f"steam://rungameid/{int(jeu['steam_appid'])}")
            return {"ok": True, "opened": "game" if jeu.get("installed", True) else "install"}
        if not jeu.get("installed", True):
            if jeu.get("store") == "gog" and str(jeu.get("store_id") or "").isdigit():
                os.startfile(f"goggalaxy://openGameView/{jeu['store_id']}")
                return {"ok": True, "opened": "install"}
            return {"ok": True, "opened": "none"}
        chemin = str(jeu.get("install_dir") or "").strip()
        if not chemin or not Path(chemin).is_dir():
            return {"ok": False, "error": "Dossier du jeu introuvable."}
        exe = trouver_exe(Path(chemin), jeu["title"]) if jeu.get("store") == "perso" else None
        if exe:
            os.startfile(str(exe), cwd=str(exe.parent))
            return {"ok": True, "opened": "game"}
        os.startfile(chemin)
        return {"ok": True, "opened": "folder"}
    except OSError as err:
        return {"ok": False, "error": f"Windows a refusé : {err.strerror or err}"}

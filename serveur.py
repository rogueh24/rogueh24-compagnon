"""Serveur local du Compagnon PC Rogueh24 (Python 3 seul, rien à installer).

    python -X utf8 serveur.py                  (ou double-clic sur « Compagnon RH24.bat »)
    python -X utf8 serveur.py --no-browser     (ne pas ouvrir le navigateur)
    python -X utf8 serveur.py --port 8779      (port personnalisé pour les tests)
"""
import argparse
import hmac
import html
import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import autostart
import carnet
import compte_windows
import maj
import soir
from client_site import (
    charger_gratuits,
    charger_index_tests,
    infos_soir,
    marquer_possedes,
    origine_url,
    ping,
    revoquer_token,
    sync_games,
    telecharger_et_verifier_maj,
    trouver_test_par_titre,
    verifier_mise_a_jour,
)
from config import (
    APP_VERSION,
    DEFAUT_CONFIG,
    ajouter_historique,
    charger_config,
    charger_historique,
    charger_sessions,
    dernieres_parties,
    minutes_jouees,
    config_publique,
    resumer_historique,
    sauvegarder_config,
    sauvegarder_historique,
    sauvegarder_sessions,
)
from detecteur import SuiveurSession, lister_processus_windows
from fenetre_jeu import FenetreJeu, lire_raccourci
from pont_obs import dock_repond, jeu_de_la_carte, mettre_a_jour_jeu_obs
from scanner import scanner_tout


def dossier_ressources() -> Path:
    """Retourne le dossier embarqué PyInstaller (_MEIPASS) ou le dossier source."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent


RACINE = dossier_ressources()
UI_DIR = RACINE / "ui"
ASSETS_DIR = RACINE / "assets"
PORT_DEFAUT = 8772

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
}


def choisir_dossier_tk() -> str:
    """Sélecteur de dossier de secours (lancement depuis les sources, sans fenêtre native)."""
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return ""
    racine = tkinter.Tk()
    racine.withdraw()
    racine.attributes("-topmost", True)
    try:
        return str(filedialog.askdirectory(title="Dossier de jeux") or "")
    finally:
        racine.destroy()


class EtatCompagnon:
    def __init__(self):
        self.lock = threading.Lock()
        self.cfg = charger_config()
        self.sessions = charger_sessions()
        self.historique = charger_historique()
        self.suiveur = SuiveurSession()
        self.jeux: list[dict] = []
        self.compteurs: dict = {"steam": 0, "epic": 0, "gog": 0, "playnite": 0, "xbox": 0, "ubisoft": 0, "ea": 0, "perso": 0}
        self.index_tests: dict = {}
        self.last_scan: int = 0
        self.exe_vus: set[str] | None = None
        self.scan_demande: bool = False
        self.scan_essaye_a: float = 0.0
        self.last_sync: dict | None = None
        self.last_obs: dict | None = None
        self.obs_dernier_titre: str | None = None
        self.obs_dock_present: bool = False
        self.console: dict | None = None      # jeu de console en direct sur la carte de capture
        self.console_vue_a = 0.0
        self.console_essai_a = 0.0
        self.gratuits: list[dict] = []
        self.gratuits_lus_a: float = 0.0
        self.soir_infos: dict = {}
        self.soir_autres: list[dict] = []
        self.soir_lues_a: float = 0.0
        self.update_cache: dict | None = None
        self.update_checked_at: float = 0.0
        self.auth_state: str = ""
        self.auth_state_exp: float = 0.0
        self.port: int = PORT_DEFAUT
        # Ouvre le sélecteur de dossier Windows ; remplacé par la fenêtre native dans app_desktop.
        self.choisir_dossier = choisir_dossier_tk
        self.ouvrir = lambda: None  # montre la fenêtre du Compagnon ; posé par app_desktop
        self.carnets = carnet.Gestion(self)

    def demarrer_fenetre_jeu(self) -> None:
        """Raccourcis et petite fenêtre par-dessus le jeu (application seulement, pas les essais)."""
        self.carnets.fenetre = FenetreJeu(
            lambda: (self.cfg["raccourci_capture"], self.cfg["raccourci_note"]), self.carnets.capturer, self.carnets.ouvrir_note)
        self.carnets.fenetre.demarrer()

    def poser_config(self, **champs) -> None:
        with self.lock:
            self.cfg = sauvegarder_config({**self.cfg, **champs})

    def carnets_json(self) -> dict:
        g = self.carnets
        if not g.actif():
            return {"ok": True, "carnets": []}
        ouvrir, g.a_ouvrir = g.a_ouvrir, ""  # une seule fois
        return {"ok": True, "ouvrir": ouvrir, "carnets": g.carnets.lister(), "erreur": g.erreur, "ia": g.ia, "regard": g.regard, "refuses": g.fenetre.refuses if g.fenetre else []}

    def action_carnet(self, action: str, body: dict) -> dict:
        g, cle = self.carnets, str(body.get("key") or "")
        if not g.actif():
            return {"ok": False, "error": "Carnets réservés à un compte qui écrit des tests."}
        if action == "capture":
            return g.capturer()
        if action == "note":
            return g.ouvrir_note()
        if action == "mode":
            self.poser_config(carnet_auto=bool(body.get("auto")))
            return self.carnets_json()
        if action == "raccourcis":
            r = [lire_raccourci(body.get(k)) for k in ("capture", "note")]
            if not all(r) or r[0][:2] == r[1][:2]:
                return {"ok": False, "error": "Deux raccourcis différents, par exemple Ctrl+Alt+C et Ctrl+Alt+N."}
            self.poser_config(raccourci_capture=r[0][2], raccourci_note=r[1][2])
            return self.carnets_json()
        if action == "repondre":
            if not g.repondre(cle, str(body.get("q") or ""), body.get("texte")):
                return {"ok": False, "error": "Cette question n'est plus là."}
            return self.carnets_json()
        if action == "short":
            g.carnets.changer(cle, no_short=bool(body.get("no_short")), modifie=time.time())
            return self.carnets_json()
        if action == "vider":
            if not g.carnets.vider(cle):
                return {"ok": False, "error": "La corbeille Windows a refusé. Rien n'est effacé."}
            threading.Thread(target=g.synchroniser, daemon=True).start()
            return self.carnets_json()
        if action == "ecrire":
            res = g.synchroniser()
            lien = g.lien_studio()
            if res.get("ok") and lien:
                webbrowser.open(lien)
            return res if not res.get("ok") or lien else {"ok": False, "error": "Le Studio du site est introuvable."}
        return {"ok": False, "error": "Route inconnue."}

    def demarrer_auth_navigateur(self, open_browser: bool = True) -> dict:
        with self.lock:
            site_url = str(self.cfg.get("site_url") or "https://rogueh24.fr").rstrip("/")
            state = secrets.token_urlsafe(24)
            self.auth_state = state
            self.auth_state_exp = time.time() + 600.0
            port = int(self.port or PORT_DEFAUT)
        qs = urlencode({"rh24_compagnon_auth": "1", "port": str(port), "state": state})
        url = f"{site_url}/?{qs}"
        if open_browser:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        return {"ok": True, "url": url}

    def finaliser_auth_callback(self, token: str, state: str, user: str) -> tuple[bool, str]:
        token = str(token or "").strip()
        state = str(state or "").strip()
        user = str(user or "").strip()[:120]
        with self.lock:
            attendu = self.auth_state
            exp = self.auth_state_exp
            if not attendu or time.time() > exp or not hmac.compare_digest(state, attendu):
                return False, "Demande expirée ou invalide."
            if not token.startswith("rh24c_"):
                return False, "Jeton invalide."
            nouvelle = dict(self.cfg)
            nouvelle["auth_token"] = token
            nouvelle["auth_user"] = user or "Membre"
            self.carnets.dernier_droit = 0.0  # nouveau compte : le site redira s'il écrit des tests
            self.cfg = sauvegarder_config(nouvelle)
            self.auth_state = ""
            self.auth_state_exp = 0.0
            return True, nouvelle["auth_user"]

    def deconnecter_token(self) -> dict:
        with self.lock:
            cfg_courante = dict(self.cfg)
        try:
            revoquer_token(cfg_courante)
        except Exception:
            pass
        with self.lock:
            nouvelle = dict(self.cfg)
            nouvelle["auth_token"] = ""
            nouvelle["carnets_ok"] = False
            nouvelle["auth_user"] = ""
            self.cfg = sauvegarder_config(nouvelle)
            pub = config_publique(self.cfg)
            pub["autostart"] = autostart.est_actif()
        return {"ok": True, "config": pub}

    def enrichir_jeux(self) -> list[dict]:
        resultat = []
        actif_cle = self.suiveur.active_key
        vues = dernieres_parties(self.historique)
        for j in self.jeux:
            copie = dict(j)
            extra = int(self.sessions.get(j["key"], 0))
            copie["local_tracked_minutes"] = extra
            copie["playtime_total_minutes"] = minutes_jouees(j, self.sessions)
            copie["last_played"] = max(int(j.get("last_played") or 0), vues.get(j["key"], 0))
            copie["playing_now"] = (j["key"] == actif_cle)
            test = trouver_test_par_titre(self.index_tests, j["title"]) if self.index_tests else None
            copie["rh24_test"] = test
            resultat.append(copie)
        return resultat

    def jeux_partis(self, presents: set) -> list[dict]:
        """Les jeux joués ici puis désinstallés : leur temps et leur date partent quand même au site."""
        titres = {str(x.get("key") or ""): str(x.get("title") or "") for x in self.historique}
        partis = []
        for cle, at in dernieres_parties(self.historique).items():
            store, sep, ident = cle.partition(":")
            if sep and ident and cle not in presents:
                partis.append({
                    "key": cle, "store": store, "store_id": ident,
                    "steam_appid": int(ident) if store == "steam" and ident.isdigit() else 0,
                    "title": titres[cle], "playtime_total_minutes": int(self.sessions.get(cle, 0)),
                    "last_played": at, "playing_now": False,
                })
        return partis

    def scanner(self, recharger_tests: bool = False) -> dict:
        with self.lock:
            inclure_non_inst = bool(self.cfg.get("include_uninstalled", True))
            site_url = self.cfg.get("site_url", "https://rogueh24.fr")
            dossiers = list(self.cfg.get("dossiers_jeux") or [])
            noms = dict(self.cfg.get("noms_perso") or {})
        res = scanner_tout(include_uninstalled=inclure_non_inst, dossiers_perso=dossiers, noms_perso=noms)
        idx = charger_index_tests(site_url, forcer=recharger_tests)
        with self.lock:
            self.jeux = res["games"]
            self.compteurs = res["counts"]
            if idx:
                self.index_tests = idx
            self.last_scan = int(time.time())
        return self.etat_json()

    def actualiser_gratuits(self) -> None:
        """Relit les jeux offerts, au plus toutes les 30 min (appelé en fond par la détection)."""
        with self.lock:
            if time.time() - self.gratuits_lus_a < 1800:
                return
            self.gratuits_lus_a = time.time()
            site_url = self.cfg.get("site_url", "https://rogueh24.fr")
        offres = charger_gratuits(site_url)
        if offres is not None:
            with self.lock:
                self.gratuits = offres

    def soir(self, minutes: int, installes: bool = False) -> dict:
        """« Ce soir » : la bibliothèque et le backlog, installés ou non. Le site est relu toutes les 10 min ; sans lui, le choix se fait sur le PC."""
        with self.lock:
            jeux = self.enrichir_jeux()
            cfg = dict(self.cfg)
            relire = time.time() - self.soir_lues_a > 600
        if relire:
            # `store:store_id` : la clé du backlog (32 caractères au plus), pas toujours celle du Compagnon.
            cles = {f"{j['store']}:{str(j['store_id'])[:32]}": j["key"] for j in jeux}
            lues = infos_soir(cfg, list(cles))
            with self.lock:
                self.soir_lues_a = time.time()
                if lues is not None:
                    self.soir_infos = {cles[k]: v for k, v in lues[0].items() if k in cles}
                    self.soir_autres = lues[1]
        ajout, infos = soir.du_backlog(self.soir_autres, jeux)
        for j in ajout:
            j["rh24_test"] = trouver_test_par_titre(self.index_tests, j["title"]) if self.index_tests else None
        jeux = [j for j in jeux + ajout if j.get("installed", True) or not installes]
        return {"ok": True, "games": soir.proposer(jeux, {**infos, **self.soir_infos}, max(15, min(600, minutes)), sans_testes=bool(cfg.get("carnets_ok")))}

    def lancer_jeu(self, cle: str) -> dict:
        with self.lock:
            if cle in {f"backlog:{a['i']}" for a in self.soir_autres}:
                site = str(self.cfg.get("site_url") or "https://rogueh24.fr").rstrip("/")
                return soir.ouvrir_backlog(site)
            jeu = next((dict(j) for j in self.jeux if j["key"] == cle), None)
        return soir.lancer(jeu) if jeu else {"ok": False, "error": "Jeu introuvable."}

    def relire_si_besoin(self, chemins: list[str]) -> None:
        """Un jeu installé après le démarrage est trouvé seul : on relit la bibliothèque (0,6 s) dès qu'un programme
        inconnu se lance, sinon toutes les 5 min. Jamais pendant une partie, ni avant le premier scan."""
        windows = os.environ.get("SystemRoot", "C:\\Windows").lower() + "\\"
        exes = {c.lower() for c in chemins if not c.lower().startswith(windows)}
        if self.exe_vus is None:
            self.exe_vus = exes
            return
        self.scan_demande = self.scan_demande or bool(exes - self.exe_vus)
        self.exe_vus |= exes
        age = time.time() - max(self.last_scan, self.scan_essaye_a)
        if not self.last_scan or self.suiveur.active_key or age < 10 or not (self.scan_demande or age >= 300):
            return
        self.scan_demande = False
        self.scan_essaye_a = time.time()
        try:
            self.scanner()
        except Exception:  # un scan raté ne doit pas arrêter la détection ; prochain essai dans 5 min
            pass

    def regarder_console(self) -> None:
        """Toutes les 15 s, si le dock OBS tourne. Une réponse manquée ne coupe pas la partie : il en faut quatre."""
        with self.lock:
            url = self.cfg.get("obs_dock_url", "http://127.0.0.1:8771")
            if not (self.cfg.get("obs_bridge") or self.obs_dock_present) or time.time() - self.console_essai_a < 15:
                return
            self.console_essai_a = time.time()
        jeu = jeu_de_la_carte(url)
        with self.lock:
            if jeu:
                self.console, self.console_vue_a = jeu, time.time()
            elif time.time() - self.console_vue_a > 55:
                self.console = None

    def tick_detection(self) -> None:
        chemins = lister_processus_windows()
        self.relire_si_besoin(chemins)
        self.regarder_console()
        with self.lock:
            jeux = list(self.jeux)
            cfg = dict(self.cfg)
            actif, terminee = self.suiveur.mettre_a_jour(jeux, chemins, console=self.console)
            if terminee and terminee["minutes"] > 0:
                cle = terminee["key"]
                self.sessions[cle] = int(self.sessions.get(cle, 0)) + int(terminee["minutes"])
                sauvegarder_sessions(self.sessions)
                jeu_meta = next((x for x in jeux if x["key"] == cle), None)
                self.historique = ajouter_historique(
                    self.historique,
                    cle,
                    (jeu_meta or {}).get("title") or terminee["title"] or cle,
                    (jeu_meta or {}).get("store") or ("console" if cle.startswith("console:") else "pc"),
                    int(terminee["minutes"]),
                )
                sauvegarder_historique(self.historique)
            # Le jeu de console vient du dock : le lui renvoyer figerait la catégorie du live.
            titre_actif = actif["title"] if actif and actif.get("store") != "console" else None
            doit_obs = cfg.get("obs_bridge") and titre_actif and titre_actif != self.obs_dernier_titre
            # Jeu fermé après un envoi : on rend la main au dock (sinon le titre reste à l'écran).
            doit_rendre = not titre_actif and self.obs_dernier_titre is not None
            if doit_obs:
                self.obs_dernier_titre = titre_actif
            elif not titre_actif:
                self.obs_dernier_titre = None

        if (doit_obs and titre_actif) or doit_rendre:
            rep = mettre_a_jour_jeu_obs(cfg.get("obs_dock_url", "http://127.0.0.1:8771"), titre_actif if doit_obs else None)
            with self.lock:
                self.last_obs = rep

        if cfg.get("auto_sync") and terminee and terminee["minutes"] > 0:
            jeu_t = next((x for x in jeux if x["key"] == terminee["key"]), None)
            if jeu_t:
                self.synchroniser(jeu_t["key"], "")

    def rendre_main_obs(self) -> None:
        """À la fermeture : retire le titre envoyé par le Compagnon, le dock reprend son réglage."""
        with self.lock:
            if self.obs_dernier_titre is None:
                return
            self.obs_dernier_titre = None
            url = self.cfg.get("obs_dock_url", "http://127.0.0.1:8771")
        mettre_a_jour_jeu_obs(url, None)

    def etat_json(self) -> dict:
        with self.lock:
            jeux = self.enrichir_jeux()
            tests_trouves = sum(1 for j in jeux if j.get("rh24_test"))
            installed_count = sum(1 for j in jeux if j.get("installed", True))
            uninstalled_count = len(jeux) - installed_count
            return {
                "ok": True,
                "version": APP_VERSION,
                "active_game": self.suiveur.etat(),
                "games": jeux,
                "counts": dict(self.compteurs),
                "total": len(jeux),
                "installed_count": installed_count,
                "uninstalled_count": uninstalled_count,
                "tests_count": len(self.index_tests),
                "matched_tests": tests_trouves,
                "history": resumer_historique(self.historique),
                "free_games": marquer_possedes(self.gratuits, self.jeux),
                "last_scan": self.last_scan,
                "last_sync": self.last_sync,
                "last_obs": self.last_obs,
                "obs_visible": bool(self.cfg.get("obs_bridge")) or self.obs_dock_present,
                "config": {**config_publique(self.cfg), "autostart": autostart.est_actif()},
            }

    def sonder_dock_obs(self) -> None:
        """Sonde le Dock OBS une fois (en fond) : le bloc OBS ne s'affiche que s'il sert."""
        with self.lock:
            url = self.cfg.get("obs_dock_url", "http://127.0.0.1:8771")
        present = dock_repond(url)
        with self.lock:
            self.obs_dock_present = present

    def verifier_update(self, forcer: bool = False) -> dict:
        with self.lock:
            if not forcer and self.update_cache is not None and (time.time() - self.update_checked_at) < 3600:
                return self.update_cache
        res = verifier_mise_a_jour(APP_VERSION)
        with self.lock:
            self.update_cache = res
            self.update_checked_at = time.time()
        return res

    def installer_mise_a_jour(self) -> dict:
        if not getattr(sys, "frozen", False):
            return {"ok": False, "error": "Mise à jour automatique réservée à l'application Windows (.exe)."}
        info = self.verifier_update(forcer=True)
        if not info.get("ok") or not info.get("update_available"):
            return {"ok": False, "error": "Aucune nouvelle version disponible."}
        dl_url = str(info.get("download_url") or "")
        sum_url = str(info.get("sha256_url") or "")
        if not dl_url or not sum_url:
            return {"ok": False, "error": "Actifs de mise à jour (exe ou SHA256SUMS.txt) absents de la release."}

        exe_path = Path(sys.executable).resolve()
        new_path = maj.chemin_new(exe_path)
        res = telecharger_et_verifier_maj(dl_url, sum_url, new_path)
        if not res.get("ok"):
            return res

        res = maj.remplacer_exe(exe_path, new_path)
        if not res.get("ok"):
            return {**res, "url": info.get("url")}
        args = ["--apres-maj", str(os.getpid())]
        if self.port != PORT_DEFAUT:
            args += ["--port", str(self.port)]
        try:
            maj.relancer(exe_path, args)
        except OSError as err:
            maj.annuler_remplacement(exe_path)
            return {"ok": False, "error": f"Nouvelle version téléchargée mais impossible à lancer ({err}). Ancienne version remise.", "url": info.get("url")}
        threading.Timer(0.8, lambda: os._exit(0)).start()
        return {"ok": True, "restarting": True, "version": info.get("latest")}

    def maj_config(self, payload: dict) -> dict:
        with self.lock:
            nouvelle = dict(self.cfg)
            for cle in ("site_url", "username", "obs_dock_url"):
                if cle in payload and isinstance(payload[cle], str):
                    nouvelle[cle] = payload[cle].strip()
            ancien_inclure = bool(self.cfg.get("include_uninstalled", True))
            for cle in ("auto_sync", "include_uninstalled", "obs_bridge"):
                if cle in payload:
                    nouvelle[cle] = bool(payload[cle])
            if "scan_interval_sec" in payload:
                nouvelle["scan_interval_sec"] = payload["scan_interval_sec"]
            if payload.get("clear_password"):
                nouvelle["app_password"] = ""
            elif isinstance(payload.get("app_password"), str) and payload["app_password"] != "":
                nouvelle["app_password"] = payload["app_password"]
            if origine_url(nouvelle["site_url"] or DEFAUT_CONFIG["site_url"]) != origine_url(self.cfg.get("site_url")):
                # Les identifiants d'un site ne partent jamais vers un autre
                nouvelle["auth_token"] = nouvelle["auth_user"] = ""
                if not payload.get("app_password"):
                    nouvelle["app_password"] = ""
            self.cfg = sauvegarder_config(nouvelle)
            doit_rescan = bool(self.cfg.get("include_uninstalled", True)) != ancien_inclure
            pub = config_publique(self.cfg)
        if doit_rescan:
            self.scanner(recharger_tests=False)
        if "autostart" in payload:
            res_as = autostart.definir_autostart(bool(payload["autostart"]))
            pub["autostart"] = bool(res_as.get("enabled", autostart.est_actif()))
        else:
            pub["autostart"] = autostart.est_actif()
        return pub

    def ajouter_dossier_jeux(self, chemin: str | None = None) -> dict:
        """Ajoute un dossier de jeux perso (sélecteur Windows si aucun chemin) puis rescanne."""
        if chemin is None:
            try:
                chemin = self.choisir_dossier() or ""
            except Exception:
                chemin = ""
        chemin = str(chemin or "").strip()
        if not chemin:
            return {"ok": False, "error": "Aucun dossier choisi."}
        p = Path(chemin)
        if not p.is_dir():
            return {"ok": False, "error": "Ce dossier n'existe pas."}
        with self.lock:
            dossiers = list(self.cfg.get("dossiers_jeux") or [])
            if str(p).lower() not in (d.lower() for d in dossiers):
                dossiers.append(str(p))
            self.cfg = sauvegarder_config({**self.cfg, "dossiers_jeux": dossiers})
        return self.scanner(recharger_tests=False)

    def retirer_dossier_jeux(self, chemin: str) -> dict:
        with self.lock:
            dossiers = [d for d in (self.cfg.get("dossiers_jeux") or []) if d.lower() != str(chemin or "").lower()]
            self.cfg = sauvegarder_config({**self.cfg, "dossiers_jeux": dossiers})
        return self.scanner(recharger_tests=False)

    def renommer_jeu_perso(self, cle: str, titre: str) -> dict:
        """Renomme un jeu des dossiers perso ; un titre vide remet le nom du dossier nettoyé."""
        cle = str(cle or "")
        if not cle.startswith("perso:"):
            return {"ok": False, "error": "Seuls les jeux des dossiers perso se renomment."}
        with self.lock:
            noms = dict(self.cfg.get("noms_perso") or {})
            titre = str(titre or "").strip()[:120]
            if titre:
                noms[cle] = titre
            else:
                noms.pop(cle, None)
            self.cfg = sauvegarder_config({**self.cfg, "noms_perso": noms})
        return self.scanner(recharger_tests=False)

    def synchroniser(self, game_key: str = "", status: str = "") -> dict:
        with self.lock:
            cfg = dict(self.cfg)
            jeux = self.enrichir_jeux()
            if cfg.get("include_uninstalled", True):
                jeux += self.jeux_partis({j["key"] for j in jeux})

        if game_key:
            cibles = [j for j in jeux if j["key"] == game_key]
            if not cibles:
                return {"ok": False, "error": "Jeu introuvable dans le scan local."}
        else:
            cibles = jeux

        lot = []
        for j in cibles:
            entree = {
                "store": j["store"],
                "store_id": j["store_id"],
                "steam_appid": j["steam_appid"],
                "title": j["title"],
                "playtime_minutes": j["playtime_total_minutes"],
                "last_played": j["last_played"],
                "playing_now": j["playing_now"],
            }
            if status in ("todo", "playing", "done"):
                entree["status"] = status
            lot.append(entree)

        res = sync_games(cfg, lot)
        res["at"] = int(time.time())
        with self.lock:
            self.last_sync = res
        return res


def creer_handler(etat: EtatCompagnon, port: int):
    hotes = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origines = {f"http://{h}" for h in hotes}
    # Liste fixe : sous Windows, un chemin tiré de l'adresse (« //hote/partage ») serait contacté avant d'être refusé
    fichiers = {"/ui/" + f.relative_to(UI_DIR).as_posix(): f for f in UI_DIR.rglob("*") if f.is_file()}
    fichiers["/"] = fichiers["/index.html"] = UI_DIR / "index.html"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _envoyer(self, code: int, corps: bytes = b"", type_: str = "application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _envoyer_json(self, code: int, obj: dict):
            self._envoyer(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _hote_refuse(self) -> bool:
            """Un site dont le nom de domaine pointe vers 127.0.0.1 (DNS rebinding) ne doit rien lire ici."""
            if (self.headers.get("Host") or "").lower() in hotes:
                return False
            self._envoyer(403, b"Refuse", "text/plain; charset=utf-8")
            return True

        def do_GET(self):
            if self._hote_refuse():
                return
            parts = urlsplit(self.path)
            chemin = parts.path
            # Une autre page web ne déclenche rien ici, sauf ouvrir l'accueil ou revenir de la connexion
            if chemin not in ("/", "/index.html", "/auth/callback") and self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
                return self._envoyer(403, b"Refuse", "text/plain; charset=utf-8")
            if chemin == "/auth/callback":
                qs = parse_qs(parts.query)
                token = (qs.get("token") or [""])[0]
                state = (qs.get("state") or [""])[0]
                user = (qs.get("user") or [""])[0]
                ok, info = etat.finaliser_auth_callback(token, state, user)
                if ok:
                    safe_user = html.escape(info)
                    page = (
                        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
                        "<title>Compagnon PC connecté</title>"
                        "<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font-family:'Segoe UI',system-ui,sans-serif;background:#faf6ef;color:#1b1815}"
                        ".c{max-width:420px;padding:28px;border:2px solid #1b1815;border-radius:18px;background:#fff;box-shadow:5px 5px 0 rgba(27,24,21,.18);text-align:center}"
                        ".ok{display:inline-block;padding:4px 12px;border-radius:999px;background:#157a42;color:#fff;font-weight:800;font-size:12px;margin-bottom:10px}"
                        "h1{margin:0 0 8px;font-size:22px}p{margin:0;color:#5a524a;font-size:14px}</style></head>"
                        f"<body><div class='c'><span class='ok'>CONNECTÉ</span><h1>Bonjour {safe_user}</h1>"
                        "<p>Compagnon PC est maintenant lié à votre compte. Vous pouvez fermer cet onglet.</p></div></body></html>"
                    )
                    return self._envoyer(200, page.encode("utf-8"), "text/html; charset=utf-8")
                safe_err = html.escape(info)
                page_err = (
                    "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
                    "<title>Erreur de connexion</title>"
                    "<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font-family:'Segoe UI',system-ui,sans-serif;background:#faf6ef;color:#1b1815}"
                    ".c{max-width:420px;padding:28px;border:2px solid #1b1815;border-radius:18px;background:#fff;text-align:center}"
                    "h1{margin:0 0 8px;font-size:20px;color:#c93a32}p{margin:0;color:#5a524a;font-size:14px}</style></head>"
                    f"<body><div class='c'><h1>Lien refusé</h1><p>{safe_err}</p></div></body></html>"
                )
                return self._envoyer(400, page_err.encode("utf-8"), "text/html; charset=utf-8")
            if chemin == "/api/etat":
                return self._envoyer_json(200, etat.etat_json())
            if chemin == "/api/carnets":
                return self._envoyer_json(200, etat.carnets_json())
            if chemin == "/api/carnets/image":
                qs = parse_qs(parts.query)
                f = etat.carnets.carnets.fichier((qs.get("k") or [""])[0], (qs.get("i") or [""])[0], mini="m" in qs)
                return self._envoyer(200, f.read_bytes(), "image/jpeg") if f else self._envoyer(404, b"Introuvable", "text/plain; charset=utf-8")
            if chemin == "/api/update":
                return self._envoyer_json(200, etat.verifier_update())
            f = fichiers.get(chemin)
            if f is None:
                return self._envoyer(404, b"Introuvable", "text/plain; charset=utf-8")
            self._envoyer(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))

        def do_POST(self):
            if self._hote_refuse():
                return
            origine = self.headers.get("Origin")
            if origine not in origines:
                return self._envoyer_json(403, {"ok": False, "error": "Origine refusée."})
            ct = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if ct != "application/json":
                return self._envoyer_json(400, {"ok": False, "error": "JSON requis."})
            try:
                taille = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._envoyer_json(400, {"ok": False, "error": "Taille invalide."})
            if taille > 200_000:
                return self._envoyer_json(413, {"ok": False, "error": "Requête trop volumineuse."})
            try:
                body = json.loads(self.rfile.read(taille) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._envoyer_json(400, {"ok": False, "error": "JSON invalide."})

            chemin = self.path.split("?", 1)[0]
            if chemin == "/api/scanner":
                forcer = bool(body.get("refresh_tests"))
                return self._envoyer_json(200, etat.scanner(recharger_tests=forcer))
            if chemin == "/api/config":
                pub = etat.maj_config(body)
                return self._envoyer_json(200, {"ok": True, "config": pub})
            if chemin == "/api/ping":
                with etat.lock:
                    cfg = dict(etat.cfg)
                return self._envoyer_json(200, ping(cfg))
            if chemin == "/api/soir":
                try:
                    minutes = int(body.get("minutes") or 120)
                except (TypeError, ValueError):
                    return self._envoyer_json(400, {"ok": False, "error": "Durée invalide."})
                return self._envoyer_json(200, etat.soir(minutes, body.get("installed") is True))
            if chemin == "/api/lancer":
                return self._envoyer_json(200, etat.lancer_jeu(str(body.get("key") or "")))
            if chemin == "/api/auth/start":
                ouvrir = body.get("open_browser", True) is not False
                return self._envoyer_json(200, etat.demarrer_auth_navigateur(open_browser=ouvrir))
            if chemin == "/api/auth/logout":
                return self._envoyer_json(200, etat.deconnecter_token())
            if chemin == "/api/update/verifier":
                return self._envoyer_json(200, etat.verifier_update(forcer=True))
            if chemin == "/api/update/install":
                return self._envoyer_json(200, etat.installer_mise_a_jour())
            if chemin == "/api/sync":
                res = etat.synchroniser(str(body.get("game_key") or ""), str(body.get("status") or ""))
                return self._envoyer_json(200, res)
            if chemin == "/api/dossiers/ajouter":
                return self._envoyer_json(200, etat.ajouter_dossier_jeux())
            if chemin == "/api/dossiers/retirer":
                return self._envoyer_json(200, etat.retirer_dossier_jeux(str(body.get("path") or "")))
            if chemin == "/api/jeux/renommer":
                return self._envoyer_json(200, etat.renommer_jeu_perso(str(body.get("key") or ""), str(body.get("title") or "")))
            if chemin.startswith("/api/carnets/"):
                return self._envoyer_json(200, etat.action_carnet(chemin.rsplit("/", 1)[1], body))
            if chemin == "/api/obs/tester":
                with etat.lock:
                    cfg = dict(etat.cfg)
                    actif = etat.suiveur.etat()
                titre = str(body.get("title") or (actif["title"] if actif else "Test Compagnon RH24"))
                res = mettre_a_jour_jeu_obs(cfg.get("obs_dock_url", "http://127.0.0.1:8771"), titre)
                with etat.lock:
                    etat.last_obs = res
                return self._envoyer_json(200, res)
            return self._envoyer_json(404, {"ok": False, "error": "Route inconnue."})

    return Handler


class Serveur(ThreadingHTTPServer):
    allow_reuse_address = False

    def verify_request(self, request, client_address):
        return compte_windows.meme_compte(client_address[1], self.server_address[1])


def boucle_detection(etat: EtatCompagnon, stop_event: threading.Event):
    while not stop_event.is_set():
        threading.Thread(target=etat.actualiser_gratuits, daemon=True).start()
        for tache in (etat.tick_detection, etat.carnets.tick):
            try:
                tache()
            except Exception:
                pass
        with etat.lock:
            delai = int(etat.cfg.get("scan_interval_sec", 5))
        stop_event.wait(max(2, min(60, delai)))


def demarrer_serveur_en_fond(port: int = PORT_DEFAUT, attendre_scan: bool = False):
    """Démarre le serveur HTTP local + détection en arrière-plan (pour app_desktop.py)."""
    etat = EtatCompagnon()
    scan_pret = threading.Event()

    def _scan_initial():
        try:
            etat.scanner(recharger_tests=False)
        finally:
            scan_pret.set()

    t_scan = threading.Thread(target=_scan_initial, daemon=True)
    t_scan.start()
    threading.Thread(target=etat.sonder_dock_obs, daemon=True).start()

    serveur = Serveur(("127.0.0.1", port), creer_handler(etat, port))
    port_reel = serveur.server_address[1]
    etat.port = port_reel
    # Recréer la vérification Origin si port=0 (port aléatoire pour --self-test)
    if port == 0:
        serveur.RequestHandlerClass = creer_handler(etat, port_reel)

    stop_event = threading.Event()
    t_det = threading.Thread(target=boucle_detection, args=(etat, stop_event), daemon=True)
    t_det.start()

    t_srv = threading.Thread(target=serveur.serve_forever, daemon=True)
    t_srv.start()

    if attendre_scan:
        scan_pret.wait(timeout=20)

    return serveur, etat, stop_event, f"http://127.0.0.1:{port_reel}/"


def main():
    parser = argparse.ArgumentParser(description="Compagnon PC Rogueh24")
    parser.add_argument("--port", type=int, default=PORT_DEFAUT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    etat = EtatCompagnon()
    etat.port = args.port
    threading.Thread(target=etat.sonder_dock_obs, daemon=True).start()
    etat.scanner(recharger_tests=False)

    try:
        serveur = Serveur(("127.0.0.1", args.port), creer_handler(etat, args.port))
    except OSError:
        print(f"Le port {args.port} est déjà utilisé : le Compagnon tourne sans doute déjà.")
        sys.exit(1)

    stop_event = threading.Event()
    t = threading.Thread(target=boucle_detection, args=(etat, stop_event), daemon=True)
    t.start()

    url = f"http://127.0.0.1:{args.port}/"
    print(f"Compagnon PC Rogueh24 prêt : {url}  (Ctrl+C pour arrêter)")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        etat.rendre_main_obs()
        serveur.server_close()


if __name__ == "__main__":
    main()

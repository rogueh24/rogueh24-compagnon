"""Carnets de test : captures et notes prises en jouant, gardées sur le PC jusqu'à « Vider ».

Un dossier par jeu dans `%APPDATA%\\Rogueh24Compagnon\\carnets` : `carnet.json`, les captures, leurs
vignettes (`mini`). Rien ne s'efface seul. Le site ne reçoit que des copies réduites.
"""
import base64
import hashlib
import io
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import capture
from client_site import demander_questions, envoyer_capture, envoyer_carnets, ping, regarder_capture
from config import dossier_donnees, minutes_jouees

AUTO_SECONDES = 180      # mode automatique : un regard toutes les 3 minutes de jeu
AUTO_MAX = 60            # captures automatiques gardées par jeu
AUTO_ECARTEES = 5        # après 4 images écartées de suite par l'IA (un quart d'heure), la suivante est gardée quand même
SYNC_SECONDES = 900      # état du test et du short relu tous les quarts d'heure
CAPTURE_ID = re.compile(r"^[a-f0-9]{12}$")


def _jpeg(img, largeur: int, hauteur: int, qualite: int) -> bytes:
    copie = img.copy()
    copie.thumbnail((largeur, hauteur))
    f = io.BytesIO()
    copie.save(f, "JPEG", quality=qualite)
    return f.getvalue()


def ressemble(a, b) -> bool:
    """Deux images presque identiques (même scène, caméra immobile)."""
    from PIL import ImageChops, ImageStat
    p = [x.convert("L").resize((32, 18)) for x in (a, b)]
    return ImageStat.Stat(ImageChops.difference(*p)).mean[0] < 9


class Carnets:
    """Les carnets sur le disque."""

    def __init__(self, racine: Path | None = None):
        self.racine = racine or dossier_donnees() / "carnets"
        self.lock = threading.RLock()

    def dossier(self, cle: str) -> Path:
        lisible = re.sub(r"[^a-z0-9]+", "-", cle.lower()).strip("-")[:40]
        return self.racine / f"{lisible}-{hashlib.sha256(cle.encode()).hexdigest()[:8]}"

    def lire(self, cle: str) -> dict | None:
        try:
            c = json.loads((self.dossier(cle) / "carnet.json").read_text(encoding="utf-8"))
            return c if isinstance(c, dict) and c.get("key") == cle else None
        except (OSError, ValueError):
            return None

    def _ecrire(self, c: dict) -> None:
        d = self.dossier(c["key"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "carnet.tmp"
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, d / "carnet.json")

    def _modifier(self, jeu: dict, minutes: int, faire) -> dict:
        with self.lock:
            c = self.lire(jeu["key"]) or {"key": jeu["key"], "created": int(time.time()), "notes": [], "captures": [], "no_short": False, "etat": {}}
            c.update(title=jeu.get("title") or jeu["key"], store=jeu.get("store") or "", steam_appid=jeu.get("steam_appid") or 0)
            c["minutes"] = max(int(minutes), int(c.get("minutes") or 0))
            c["modifie"] = time.time()
            faire(c)
            self._ecrire(c)
            return c

    def ajouter_note(self, jeu: dict, minutes: int, texte: str) -> dict:
        texte = str(texte or "").strip()[:600]
        if not texte:
            raise ValueError("Note vide.")
        return self._modifier(jeu, minutes, lambda c: c["notes"].append({"text": texte, "play": int(minutes), "at": int(time.time()), "ia": False}))

    def ajouter_capture(self, jeu: dict, minutes: int, img, note: str = "", auto: bool = False) -> dict:
        ident = secrets.token_hex(6)
        d = self.dossier(jeu["key"])

        def faire(c):
            (d / "mini").mkdir(parents=True, exist_ok=True)
            (d / f"{ident}.jpg").write_bytes(_jpeg(img, 2560, 1440, 88))
            (d / "mini" / f"{ident}.jpg").write_bytes(_jpeg(img, 400, 225, 80))
            c["captures"].append({"id": ident, "play": int(minutes), "at": int(time.time()), "auto": auto})
            if note:
                c["notes"].append({"text": note[:600], "play": int(minutes), "at": int(time.time()), "ia": True})

        return self._modifier(jeu, minutes, faire)

    def changer(self, cle: str, **champs) -> dict | None:
        with self.lock:
            c = self.lire(cle)
            if c:
                c.update(champs)
                self._ecrire(c)
            return c

    def fichier(self, cle: str, ident: str, mini: bool = False) -> Path | None:
        if not CAPTURE_ID.match(str(ident)):
            return None
        d = self.dossier(cle)
        f = d / "mini" / f"{ident}.jpg" if mini else d / f"{ident}.jpg"
        return f if f.is_file() else None

    def lister(self) -> list[dict]:
        r = []
        for f in self.racine.glob("*/carnet.json"):
            try:
                c = self.lire(json.loads(f.read_text(encoding="utf-8")).get("key", ""))
            except (OSError, ValueError, AttributeError):
                continue
            if c:
                c["octets"] = sum(x.stat().st_size for x in f.parent.rglob("*") if x.is_file())
                c["a_vider"] = a_vider(c)
                r.append(c)
        return sorted(r, key=lambda c: c.get("modifie") or 0, reverse=True)

    def vides(self) -> list[str]:
        """Carnets vidés que le site ne sait pas encore."""
        try:
            v = json.loads((self.racine / "vides.json").read_text(encoding="utf-8"))
            return [str(x) for x in v] if isinstance(v, list) else []
        except (OSError, ValueError):
            return []

    def noter_vides(self, cles: list[str]) -> None:
        self.racine.mkdir(parents=True, exist_ok=True)
        (self.racine / "vides.json").write_text(json.dumps(cles, ensure_ascii=False), encoding="utf-8")

    def vider(self, cle: str) -> bool:
        with self.lock:
            if not self.lire(cle) or not capture.vers_corbeille(self.dossier(cle)):
                return False
            self.noter_vides([*self.vides(), cle])
            return True


def a_vider(c: dict) -> bool:
    """Test ET short publiés (ou « Pas de short », ou un site qui ne suit aucune chaîne YouTube)."""
    e = c.get("etat") or {}
    return e.get("test") == "publie" and bool(c.get("no_short") or e.get("short") or e.get("short_suivi") is False)


class Gestion:
    """Relie les carnets au jeu en cours, au site et à la petite fenêtre en jeu."""

    def __init__(self, etat, carnets: Carnets | None = None):
        self.etat = etat
        self.carnets = carnets or Carnets()
        self.fenetre = None          # fenetre_jeu.FenetreJeu, posée au démarrage de l'application
        self.derniere_auto = 0.0
        self.regard = None           # dernier regard automatique : {title, quoi, at}, montré dans l'onglet Carnets
        self.ecartees = ("", 0)      # (clé du jeu, images écartées de suite)
        self.derniere_image = None   # (clé du jeu, image) de la dernière capture gardée
        self.derniere_sync = 0.0
        self.dernier_droit = 0.0
        self.erreur = ""
        self.ia = None               # None : inconnu ; False : pas de clé Claude sur le site ou limite du jour
        self.studio = ""
        self.joue = ""               # clé du jeu en cours, pour voir la fin de la partie
        self.a_ouvrir = ""           # carnet à montrer dès que l'écran le demande (annonce cliquée)
        self._auto = threading.Lock()
        self._sync = threading.Lock()

    def actif(self) -> bool:
        return bool(self.etat.cfg.get("carnets_ok"))

    def jeu_en_cours(self) -> tuple[dict, int] | None:
        with self.etat.lock:
            s = self.etat.suiveur.etat()
            jeu = self.etat.suiveur.active_game
            if not s or not jeu:
                return None
            minutes = minutes_jouees(jeu, self.etat.sessions) + s["elapsed_seconds"] // 60
            return dict(jeu), minutes

    def capturer(self) -> dict:
        en_cours = self.jeu_en_cours()
        if not en_cours:
            return {"ok": False, "error": "Aucun jeu en cours."}
        jeu, minutes = en_cours
        try:
            img = capture.capturer(jeu)
            c = self.carnets.ajouter_capture(jeu, minutes, img)
        except (capture.ErreurCapture, OSError) as err:
            self._dire("Capture impossible", str(err))
            return {"ok": False, "error": str(err)}
        self.derniere_image = (jeu["key"], img)
        n = len(c["captures"])
        self._dire("Capture gardée", f"{n} capture{'s' if n > 1 else ''}", img)
        return {"ok": True, "total": n}

    def _dire(self, titre: str, texte: str, img=None) -> None:
        if self.fenetre:
            self.fenetre.annoncer(titre, texte, img)

    def ouvrir_note(self) -> dict:
        en_cours = self.jeu_en_cours()
        if not en_cours or not self.fenetre:
            return {"ok": False, "error": "Aucun jeu en cours."}
        jeu, minutes = en_cours
        self.fenetre.demander_note(minutes, lambda texte: self.carnets.ajouter_note(jeu, minutes, texte))
        return {"ok": True}

    def regard_auto(self) -> str:
        """Mode automatique : regarde le jeu, garde ou non. Rend ce qui a été fait, et le retient pour l'onglet Carnets."""
        jeu = self.jeu_en_cours()
        quoi = "erreur"
        try:
            quoi = self._regarder()
        finally:
            if jeu:
                self.regard = {"title": jeu[0].get("title") or "", "quoi": quoi, "at": int(time.time())}
        return quoi

    def _regarder(self) -> str:
        en_cours = self.jeu_en_cours()
        if not en_cours:
            return "pas de jeu"
        jeu, minutes = en_cours
        c = self.carnets.lire(jeu["key"]) or {}
        if sum(1 for x in c.get("captures", []) if x.get("auto")) >= AUTO_MAX:
            return "plein"
        try:
            img = capture.capturer(jeu, ramener=False)
        except (capture.ErreurCapture, OSError) as err:
            return f"rien : {err}"
        if self.derniere_image and self.derniere_image[0] == jeu["key"] and ressemble(img, self.derniere_image[1]):
            return "semblable"
        deja = [n["text"] for n in c.get("notes", []) if n.get("ia")][-6:]
        rep = regarder_capture(dict(self.etat.cfg), jeu.get("title") or "", base64.b64encode(_jpeg(img, 1280, 720, 80)).decode(), deja)
        self.ia = bool(rep.get("ia"))
        if self.ia and not rep.get("garder"):
            n = self.ecartees[1] + 1 if self.ecartees[0] == jeu["key"] else 1
            self.ecartees = (jeu["key"], n % AUTO_ECARTEES)
            if n < AUTO_ECARTEES:
                return "écartée"
            rep = {}
        else:
            self.ecartees = (jeu["key"], 0)
        # Sans réponse de l'IA (hors ligne, pas de clé), la capture est gardée sans annotation.
        self.carnets.ajouter_capture(jeu, minutes, img, str(rep.get("note") or "") if self.ia else "", auto=True)
        self.derniere_image = (jeu["key"], img)
        return "gardée"

    def verifier_droit(self) -> None:
        """Le site dit si ce compte peut écrire des tests ; hors ligne, le dernier avis reste."""
        self.dernier_droit = time.time()
        rep = ping(dict(self.etat.cfg))
        if rep.get("ok"):
            self.etat.poser_config(carnets_ok=bool(rep.get("carnets")))

    def synchroniser(self) -> dict:
        """Envoie les carnets et leurs captures manquantes ; relit l'état du test et du short."""
        with self._sync:
            self.derniere_sync = time.time()
            cfg = dict(self.etat.cfg)
            liste, vides = self.carnets.lister(), self.carnets.vides()
            if not liste and not vides:
                return {"ok": True}
            rep = envoyer_carnets(cfg, [{k: c.get(k) for k in ("key", "title", "steam_appid", "minutes", "created", "notes", "captures", "no_short")} for c in liste], vides)
            if not rep.get("ok"):
                self.erreur = str(rep.get("error") or "Site injoignable.")
                return {"ok": False, "error": self.erreur}
            if vides:
                self.carnets.noter_vides([v for v in self.carnets.vides() if v not in vides])
            self.ia, self.studio = bool(rep.get("ia")), str(rep.get("studio") or "")
            etats = rep.get("etats") or {}
            for c in liste:
                e = etats.get(c["key"]) if isinstance(etats, dict) else None
                if not isinstance(e, dict):
                    continue
                self.carnets.changer(c["key"], etat={k: e.get(k) for k in ("test", "test_url", "short", "short_suivi")})
                for ident in e.get("manque") or []:
                    f = self.carnets.fichier(c["key"], ident)
                    if not f:
                        continue
                    from PIL import Image
                    with Image.open(f) as img:
                        octets = _jpeg(img, 1920, 1080, 85)
                    r = envoyer_capture(cfg, c["key"], ident, base64.b64encode(octets).decode())
                    if not r.get("ok"):
                        self.erreur = str(r.get("error") or "Envoi interrompu.")
                        return {"ok": False, "error": self.erreur}
            self.erreur = ""
            return {"ok": True}

    def questionner(self, cle: str) -> int:
        """Partie finie : va chercher les questions du site, les garde avec le carnet et les annonce. Rend leur nombre."""
        c = self.carnets.lire(cle)
        if not c or len(c.get("notes") or []) < 3 or (c.get("etat") or {}).get("test") == "publie" or not self.synchroniser().get("ok"):
            return 0
        rep = demander_questions(dict(self.etat.cfg), cle)
        recues = rep.get("questions") if rep.get("ok") else None  # un site plus ancien n'a pas cette route : rien
        with self.carnets.lock:
            c = self.carnets.lire(cle)
            if not c or not isinstance(recues, list):
                return 0
            faites = {n.get("q") for n in c["notes"]}
            qs = [{"q": x["q"][:200], "play": int(x.get("play") or 0)} for x in recues[:4] if isinstance(x, dict) and isinstance(x.get("q"), str) and x["q"] and x["q"] not in faites]
            if not qs or qs == c.get("questions"):
                return 0
            self.carnets.changer(cle, questions=qs)
        if self.fenetre and not self.jeu_en_cours():
            n = len(qs)
            self.fenetre.annoncer(c["title"], f"{n} question{'s' if n > 1 else ''} sur votre partie. Cliquez pour répondre.", clic=lambda: self.montrer(cle))
        return len(qs)

    def montrer(self, cle: str) -> None:
        self.a_ouvrir = cle
        self.etat.ouvrir()

    def repondre(self, cle: str, question: str, texte: str) -> bool:
        """Une réponse devient une note du testeur, au moment de jeu dont parle la question."""
        texte = str(texte or "").strip()[:400]
        with self.carnets.lock:
            c = self.carnets.lire(cle)
            x = next((x for x in (c or {}).get("questions") or [] if x["q"] == question), None)
            if not x or not texte:
                return False
            note = {"text": f"{question} {texte}", "play": x["play"], "at": int(time.time()), "ia": False, "q": question}
            self.carnets.changer(cle, notes=[*c["notes"], note], questions=[y for y in c["questions"] if y is not x], modifie=time.time())
            return True

    def lien_studio(self) -> str:
        """L'adresse du Studio donnée par le site, seulement si elle est bien sur ce site."""
        a, b = urlsplit(self.studio), urlsplit(str(self.etat.cfg.get("site_url") or ""))
        return self.studio if a.scheme in ("http", "https") and a.netloc == b.netloc else ""

    def tick(self) -> None:
        """Appelé par la boucle de détection : lance en fond ce qui est dû, jamais deux fois à la fois."""
        now = time.time()
        jeu = self.jeu_en_cours()
        en_jeu = jeu is not None
        finie, self.joue = self.joue, jeu[0]["key"] if jeu else ""
        if finie and finie != self.joue and self.actif():
            threading.Thread(target=self.questionner, args=(finie,), daemon=True).start()
        if now - self.dernier_droit > 3600:
            self.dernier_droit = now
            threading.Thread(target=self.verifier_droit, daemon=True).start()
        if self.fenetre:
            self.fenetre.ecouter(self.actif() and en_jeu)
        if not self.actif():
            return
        if not en_jeu:
            self.derniere_auto = now  # le premier regard vient 3 min après le lancement
            en_retard = any((c.get("modifie") or 0) > self.derniere_sync for c in self.carnets.lister()) if now - self.derniere_sync > 60 else False
            if (en_retard or now - self.derniere_sync > SYNC_SECONDES) and not self._sync.locked():
                threading.Thread(target=self.synchroniser, daemon=True).start()
        elif self.etat.cfg.get("carnet_auto") and now - self.derniere_auto >= AUTO_SECONDES and self._auto.acquire(blocking=False):
            self.derniere_auto = now

            def regarder():
                try:
                    self.regard_auto()
                finally:
                    self._auto.release()
            threading.Thread(target=regarder, daemon=True).start()

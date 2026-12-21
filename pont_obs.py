"""Pont optionnel vers le Dock OBS local (http://127.0.0.1:8771/)."""
import json
import re
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def est_url_locale(url: str) -> bool:
    parsed = urlsplit(str(url or "").strip())
    return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ("127.0.0.1", "localhost")


def extraire_reglages_js(texte: str) -> dict:
    """Extrait l'objet JSON de `window.RH24_DOCK = {...};` sans perdre les autres clés."""
    m = re.search(r"window\.RH24_DOCK\s*=\s*(.*?)\s*;", texte, flags=re.S)
    if not m:
        return {}
    brut = m.group(1).strip()
    if brut in ("null", ""):
        return {}
    try:
        data = json.loads(brut)
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def dock_repond(dock_url: str, timeout: float = 0.6) -> bool:
    """Sonde courte : un Dock OBS RH24 tourne-t-il à cette adresse locale ?"""
    base = str(dock_url or "").rstrip("/")
    if not est_url_locale(base):
        return False
    try:
        with urlopen(Request(f"{base}/overlays/reglages.js"), timeout=timeout) as resp:
            return 200 <= resp.status < 300 and b"RH24_DOCK" in resp.read(65536)
    except (URLError, OSError, ValueError):
        return False


def mettre_a_jour_jeu_obs(dock_url: str, titre_jeu: str | None) -> dict:
    """Met à jour la clé `jeu` dans le dock OBS local en préservant toutes les autres clés.

    `titre_jeu=None` retire la clé : le dock reprend son propre réglage (config.js, « auto »)."""
    base = str(dock_url or "").rstrip("/")
    if not est_url_locale(base):
        return {"ok": False, "message": "Le pont OBS n'accepte qu'une adresse locale (127.0.0.1 ou localhost)."}

    reglages = {}
    try:
        req_get = Request(f"{base}/overlays/reglages.js", headers={"Origin": base})
        with urlopen(req_get, timeout=3) as resp:
            reglages = extraire_reglages_js(resp.read().decode("utf-8", errors="replace"))
    except (URLError, OSError):
        pass

    if titre_jeu is None:
        reglages.pop("jeu", None)
    else:
        reglages["jeu"] = str(titre_jeu).strip()

    try:
        body = json.dumps(reglages, ensure_ascii=False).encode("utf-8")
        req_post = Request(
            f"{base}/api/enregistrer",
            data=body,
            method="POST",
            headers={"Origin": base, "Content-Type": "application/json"},
        )
        with urlopen(req_post, timeout=3) as resp:
            if 200 <= resp.status < 300:
                if titre_jeu is None:
                    return {"ok": True, "message": "Dock OBS rendu à son réglage."}
                return {"ok": True, "message": f"Dock OBS mis à jour : {reglages['jeu'] or '(vide)'}"}
            return {"ok": False, "message": f"Dock OBS a répondu HTTP {resp.status}."}
    except (URLError, OSError):
        return {"ok": False, "message": "Dock OBS non démarré (127.0.0.1:8771 inaccessible)."}

"""Client HTTP pour rogueh24.fr (catalogue static recherche.json + REST Compagnon)."""
import base64
import json
import re
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from config import APP_VERSION, chemin_cache_tests

CACHE_TTL_SEC = 6 * 3600
USER_AGENT = f"Rogueh24-Compagnon/{APP_VERSION}"


def normaliser_titre_jeu(titre: str) -> str:
    """Même normalisation que rogueh24-extension-chrome/api.js."""
    s = unicodedata.normalize("NFD", str(titre or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower()
    s = re.sub(r"[™®©]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def indexer_tests_recherche(payload: dict) -> dict[str, dict]:
    """Indexe recherche.json (l: [[titre, url, note, vignette, plateformes, annee, est_test, date]])."""
    base = str(payload.get("base") or "https://rogueh24.fr").rstrip("/")
    lignes = payload.get("l") or []
    index: dict[str, dict] = {}
    for row in lignes:
        if not isinstance(row, list) or len(row) < 7:
            continue
        titre, rel_url, note = row[0], row[1], row[2]
        est_test = bool(row[6])
        if not est_test:
            continue
        cle = normaliser_titre_jeu(titre)
        if not cle or cle in index:
            continue
        url = str(rel_url or "")
        if url.startswith("/"):
            url = base + url
        index[cle] = {
            "title": str(titre),
            "url": url,
            "note": note,
            "year": row[5] if len(row) > 5 else None,
        }
    return index


def trouver_test_par_titre(index: dict[str, dict], titre: str) -> dict | None:
    """Trouve le test Rogueh24 correspondant (exact puis sans sous-titre après ':' ou '-')."""
    cle = normaliser_titre_jeu(titre)
    if not cle:
        return None
    if cle in index:
        return index[cle]
    racine = re.split(r"\s*[:\-–—]\s*", str(titre or ""), maxsplit=1)[0]
    cle_racine = normaliser_titre_jeu(racine)
    if cle_racine and cle_racine != cle and cle_racine in index:
        return index[cle_racine]
    return None


def charger_index_tests(site_url: str = "https://rogueh24.fr", cache_path: Path | None = None, forcer: bool = False) -> dict[str, dict]:
    """Télécharge et met en cache (6 h) recherche.json."""
    p = cache_path or chemin_cache_tests()
    if not forcer and p.is_file():
        try:
            age = time.time() - p.stat().st_mtime
            if age < CACHE_TTL_SEC:
                data = json.loads(p.read_text(encoding="utf-8"))
                return indexer_tests_recherche(data)
        except (OSError, ValueError):
            pass

    url = f"{site_url.rstrip('/')}/wp-content/uploads/rh24/recherche.json"
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=12) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(raw, encoding="utf-8")
        return indexer_tests_recherche(data)
    except (OSError, URLError, ValueError):
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return indexer_tests_recherche(data)
            except (OSError, ValueError):
                pass
        return {}


def verifier_url_securisee(site_url: str) -> tuple[bool, str]:
    """Refuse HTTP non chiffré hors localhost / 127.0.0.1 pour protéger le mot de passe d'application."""
    parsed = urlsplit(str(site_url or "").strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        return False, "Adresse du site invalide."
    if scheme == "https":
        return True, ""
    if scheme == "http" and host in ("localhost", "127.0.0.1"):
        return True, ""
    return False, "HTTPS requis hors localhost/127.0.0.1 pour protéger le Mot de passe d'application."


def _headers_auth(cfg: dict) -> dict[str, str]:
    tok = str(cfg.get("auth_token") or "").strip()
    if tok:
        return {
            "Authorization": f"Bearer {tok}",
            "X-RH24-Compagnon-Token": tok,
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
    user = str(cfg.get("username") or "").strip()
    pwd = str(cfg.get("app_password") or "")
    token = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _appel_rest(cfg: dict, methode: str, chemin: str, corps: dict | None = None) -> dict:
    site_url = str(cfg.get("site_url") or "").rstrip("/")
    ok, msg = verifier_url_securisee(site_url)
    if not ok:
        return {"ok": False, "error": msg}
    has_token = bool(str(cfg.get("auth_token") or "").strip())
    has_basic = bool(cfg.get("username") and cfg.get("app_password"))
    if not has_token and not has_basic:
        return {"ok": False, "error": "Connectez-vous via le navigateur (Google / Site) ou renseignez un mot de passe d'application."}

    url = f"{site_url}/wp-json/rogueh24/v1{chemin}"
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = Request(url, data=data, headers=_headers_auth(cfg), method=methode)
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except HTTPError as err:
        detail = ""
        try:
            body = json.loads(err.read().decode("utf-8", errors="replace"))
            detail = body.get("message") or body.get("code") or ""
        except (OSError, ValueError):
            pass
        return {"ok": False, "status": err.code, "error": detail or f"Erreur HTTP {err.code}"}
    except (URLError, OSError, ValueError) as err:
        return {"ok": False, "error": str(err)}


def ping(cfg: dict) -> dict:
    return _appel_rest(cfg, "GET", "/compagnon/ping")


def revoquer_token(cfg: dict) -> dict:
    """Révoque le jeton 1-clic côté site (tolérant aux erreurs réseau)."""
    if not str(cfg.get("auth_token") or "").strip():
        return {"ok": True}
    return _appel_rest(cfg, "POST", "/compagnon/revoke", {})


def sync_games(cfg: dict, games: list[dict]) -> dict:
    """Envoie les jeux par lots de 100 max vers /rogueh24/v1/compagnon/sync."""
    if not games:
        return {"ok": True, "updated": 0, "unchanged": 0, "unmatched_count": 0, "unmatched": [], "details": []}

    total_updated = 0
    total_unchanged = 0
    unmatched = []
    details = []
    for i in range(0, len(games), 100):
        lot = games[i : i + 100]
        res = _appel_rest(cfg, "POST", "/compagnon/sync", {"games": lot})
        if not res.get("ok"):
            return res
        total_updated += int(res.get("updated", 0))
        total_unchanged += int(res.get("unchanged", 0))
        unmatched.extend(res.get("unmatched") or [])
        details.extend(res.get("details") or [])

    return {
        "ok": True,
        "updated": total_updated,
        "unchanged": total_unchanged,
        "unmatched_count": len(unmatched),
        "unmatched": unmatched,
        "details": details,
    }


def _tuple_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def comparer_versions(courante: str, distante: str) -> bool:
    """Retourne True si la version distante (ex. v0.3.1) est strictement supérieure à courante."""
    tc = _tuple_version(courante)
    td = _tuple_version(distante)
    taille = max(len(tc), len(td))
    tc = tc + (0,) * (taille - len(tc))
    td = td + (0,) * (taille - len(td))
    return td > tc


def verifier_mise_a_jour(
    version_courante: str = APP_VERSION,
    repo: str = "rogueh24/rogueh24-compagnon",
    timeout: int = 5,
) -> dict:
    """Vérifie silencieusement la dernière release GitHub publique."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        latest = str(data.get("tag_name") or "").lstrip("v").strip()
        html_url = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
        if not latest:
            return {"ok": False, "update_available": False, "current": version_courante}
        return {
            "ok": True,
            "update_available": comparer_versions(version_courante, latest),
            "current": version_courante,
            "latest": latest,
            "url": html_url,
        }
    except (OSError, URLError, ValueError) as err:
        return {"ok": False, "update_available": False, "current": version_courante, "error": str(err)}

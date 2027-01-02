"""Client HTTP pour rogueh24.fr (catalogue static recherche.json + REST Compagnon)."""
import base64
import hashlib
import hmac
import json
import os
import re
import ssl
import sys
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener, urlopen

def _contexte_ssl() -> ssl.SSLContext:
    """Certificats de certifi : le magasin par défaut de Python rate la chaîne de GitHub sur
    certains PC (« unable to get issuer certificate », vu le 22/12/2026)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


SSL_CTX = _contexte_ssl()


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
        with urlopen(req, context=SSL_CTX, timeout=12) as resp:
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


def charger_gratuits(site_url: str = "https://rogueh24.fr") -> list[dict] | None:
    """Jeux offerts en ce moment (page Jeux gratuits du site). None : pas de réponse, on garde l'ancien relevé."""
    ok, _ = verifier_url_securisee(site_url)
    if not ok:
        return None
    req = Request(f"{site_url.rstrip('/')}/wp-json/rogueh24/v1/gratuits", headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(req, context=SSL_CTX, timeout=12) as resp:
            offres = json.loads(resp.read().decode("utf-8", errors="replace")).get("offres")
    except (OSError, URLError, ValueError, AttributeError):
        return None
    if not isinstance(offres, list):
        return None
    return [
        {"title": str(o["titre"]), "store": str(o.get("boutique") or ""), "url": str(o["lien"]), "end": int(o.get("fin") or 0)}
        for o in offres
        if isinstance(o, dict) and o.get("titre") and str(o.get("lien") or "").startswith("https://")
    ]


def marquer_possedes(offres: list[dict], jeux: list[dict], maintenant: float | None = None) -> list[dict]:
    """Les offres non finies, avec `owned` : le même titre est dans la bibliothèque (toutes boutiques)."""
    t = time.time() if maintenant is None else maintenant
    titres = {normaliser_titre_jeu(j.get("title", "")) for j in jeux}
    return [{**o, "owned": normaliser_titre_jeu(o["title"]) in titres} for o in offres if not o["end"] or o["end"] > t]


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


def origine_url(url: str) -> tuple[str, str, int | None]:
    """Schéma, hôte et port : ce qui distingue un site d'un autre."""
    p = urlsplit(str(url or "").strip())
    try:
        port = p.port
    except ValueError:
        port = -1
    schema = p.scheme.lower()
    return schema, (p.hostname or "").lower(), port or {"https": 443, "http": 80}.get(schema)


class _RedirectionMemeSite(HTTPRedirectHandler):
    """urllib garde Authorization en suivant une redirection : ne jamais le porter à un autre site."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if origine_url(newurl) != origine_url(req.full_url):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OUVREUR = build_opener(HTTPSHandler(context=SSL_CTX), _RedirectionMemeSite)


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


def _appel_rest(cfg: dict, methode: str, chemin: str, corps: dict | None = None, delai: int = 20) -> dict:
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
        with _OUVREUR.open(req, timeout=delai) as resp:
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


def envoyer_carnets(cfg: dict, carnets: list[dict], vides: list[str]) -> dict:
    return _appel_rest(cfg, "POST", "/compagnon/carnets", {"carnets": carnets, "vides": vides})


def envoyer_capture(cfg: dict, cle: str, ident: str, image_b64: str) -> dict:
    return _appel_rest(cfg, "POST", "/compagnon/carnets/image", {"key": cle, "id": ident, "image": image_b64})


def regarder_capture(cfg: dict, titre: str, image_b64: str, deja: list[str]) -> dict:
    """Mode automatique : l'IA du site garde ou écarte la capture, et l'annote."""
    return _appel_rest(cfg, "POST", "/compagnon/carnets/regard", {"title": titre, "image": image_b64, "deja": deja}, delai=60)


def demander_questions(cfg: dict, cle: str) -> dict:
    """Partie finie : l'IA du site pose quelques questions sur les moments du carnet."""
    return _appel_rest(cfg, "POST", "/compagnon/carnets/questions", {"key": cle}, delai=60)


def infos_soir(cfg: dict, cles: list[str]) -> tuple[dict, list[dict]] | None:
    """Ce que le backlog sait des jeux du PC, et ses autres jeux à faire. None : pas de réponse."""
    res = _appel_rest(cfg, "POST", "/compagnon/soir", {"games": cles})
    if not isinstance(res, dict) or not res.get("ok") or "jeux" not in res:
        return None
    jeux, autres = res["jeux"] or {}, res.get("autres") or []
    return (
        {k: v for k, v in jeux.items() if isinstance(v, dict)} if isinstance(jeux, dict) else {},
        [a for a in autres if isinstance(a, dict) and a.get("t") and str(a.get("i") or "").isdigit()],
    )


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
    total_queued = 0
    auto_add = None  # None : site sans file d'import ; "" : le membre n'a pas choisi ; "joues" / "tous"
    unmatched = []
    details = []
    for i in range(0, len(games), 100):
        lot = games[i : i + 100]
        res = _appel_rest(cfg, "POST", "/compagnon/sync", {"games": lot})
        if not res.get("ok"):
            return res
        total_updated += int(res.get("updated", 0))
        total_unchanged += int(res.get("unchanged", 0))
        total_queued += int(res.get("queued", 0) or 0)
        if "auto_add" in res:
            auto_add = str(res.get("auto_add") or "")
        unmatched.extend(res.get("unmatched") or [])
        details.extend(res.get("details") or [])

    return {
        "ok": True,
        "updated": total_updated,
        "unchanged": total_unchanged,
        "unmatched_count": len(unmatched),
        "unmatched": unmatched,
        "details": details,
        "queued": total_queued,
        "auto_add": auto_add,
        "backlog_url": str(cfg.get("site_url") or "https://rogueh24.fr").rstrip("/") + "/backlog/",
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


def _api_maj_essai() -> str:
    """Banc d'essai de bout en bout : RH24_COMPAGNON_MAJ_API, accepté seulement en boucle locale."""
    url = os.environ.get("RH24_COMPAGNON_MAJ_API", "").strip()
    return url if urlsplit(url).hostname in ("127.0.0.1", "localhost") else ""


def url_release_autorisee(url: str) -> bool:
    """N'accepte que les URLs HTTPS GitHub officielles du dépôt Compagnon."""
    p = urlsplit(str(url or "").strip())
    if _api_maj_essai() and p.hostname in ("127.0.0.1", "localhost"):
        return True
    if p.scheme.lower() != "https":
        return False
    host = (p.hostname or "").lower()
    path = p.path or ""
    if host == "github.com":
        return path.startswith("/rogueh24/rogueh24-compagnon/")
    return host in ("objects.githubusercontent.com", "release-assets.githubusercontent.com")


def parser_sha256sums(texte: str, nom_fichier: str = "Rogueh24-Compagnon.exe") -> str:
    """Extrait l'empreinte SHA-256 (64 hex) correspondant à `nom_fichier`."""
    cible = nom_fichier.lower()
    for ligne in str(texte or "").splitlines():
        m = re.match(r"^\s*([a-fA-F0-9]{64})\s+\*?(.+?)\s*$", ligne)
        if not m:
            continue
        nom = m.group(2).strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
        if nom == cible:
            return m.group(1).lower()
    return ""


def telecharger_et_verifier_maj(download_url: str, sha256_url: str, dest_path: Path, timeout: int = 60) -> dict:
    """Télécharge la MAJ et vérifie son empreinte SHA-256 avant remplacement."""
    if not url_release_autorisee(download_url) or not url_release_autorisee(sha256_url):
        return {"ok": False, "error": "Source de mise à jour non autorisée."}

    try:
        req_sum = Request(sha256_url, headers={"User-Agent": USER_AGENT, "Accept": "text/plain"})
        with urlopen(req_sum, context=SSL_CTX, timeout=min(15, timeout)) as r:
            sums_txt = r.read().decode("utf-8", errors="replace")
        attendu = parser_sha256sums(sums_txt, "Rogueh24-Compagnon.exe")
        if not attendu:
            return {"ok": False, "error": "Empreinte SHA-256 introuvable dans SHA256SUMS.txt."}

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256()
        req_bin = Request(download_url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
        with urlopen(req_bin, context=SSL_CTX, timeout=timeout) as r, dest_path.open("wb") as out:
            if not url_release_autorisee(r.geturl()):
                raise ValueError("Redirection non autorisée.")
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                h.update(chunk)
                out.write(chunk)

        calcule = h.hexdigest().lower()
        if not hmac.compare_digest(calcule, attendu):
            dest_path.unlink(missing_ok=True)
            return {"ok": False, "error": "Vérification SHA-256 échouée : fichier supprimé."}

        return {"ok": True, "path": str(dest_path), "sha256": calcule}
    except (OSError, URLError, ValueError) as err:
        try:
            dest_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": str(err)}


def verifier_mise_a_jour(
    version_courante: str = APP_VERSION,
    repo: str = "rogueh24/rogueh24-compagnon",
    timeout: int = 5,
) -> dict:
    """Vérifie silencieusement la dernière release GitHub publique."""
    url = _api_maj_essai() or f"https://api.github.com/repos/{repo}/releases/latest"
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urlopen(req, context=SSL_CTX, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        latest = str(data.get("tag_name") or "").lstrip("v").strip()
        html_url = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
        if not latest:
            return {"ok": False, "update_available": False, "current": version_courante}
        download_url = ""
        sha256_url = ""
        for asset in data.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            nom = str(asset.get("name") or "")
            aurl = str(asset.get("browser_download_url") or "")
            if nom == "Rogueh24-Compagnon.exe" and url_release_autorisee(aurl):
                download_url = aurl
            elif nom == "SHA256SUMS.txt" and url_release_autorisee(aurl):
                sha256_url = aurl
        can_auto = bool(getattr(sys, "frozen", False) and download_url and sha256_url)
        return {
            "ok": True,
            "update_available": comparer_versions(version_courante, latest),
            "current": version_courante,
            "latest": latest,
            "url": html_url,
            "download_url": download_url,
            "sha256_url": sha256_url,
            "can_auto_update": can_auto,
        }
    except (OSError, URLError, ValueError) as err:
        return {"ok": False, "update_available": False, "current": version_courante, "error": str(err)}

"""Configuration locale et persistance des sessions (hors dépôt git)."""
import json
import os
import time
from pathlib import Path

APP_VERSION = "0.9.3"
MAX_HISTORIQUE = 200

DEFAUT_CONFIG = {
    "site_url": "https://rogueh24.fr",
    "username": "",
    "app_password": "",
    "auth_token": "",
    "auth_user": "",
    "auto_sync": False,
    "include_uninstalled": True,
    "obs_bridge": False,
    "obs_dock_url": "http://127.0.0.1:8771",
    "scan_interval_sec": 5,
    "dossiers_jeux": [],
    "noms_perso": {},
    "carnets_ok": False,  # le compte peut écrire des tests (dit par le site) : sans lui, aucun onglet Carnets
    "carnet_auto": False,
    "raccourci_capture": "Ctrl+Alt+C",
    "raccourci_note": "Ctrl+Alt+N",
}


def _propres_dossiers(v) -> list[str]:
    return [str(x).strip() for x in v if isinstance(x, str) and str(x).strip()][:20] if isinstance(v, list) else []


def _propres_noms(v) -> dict:
    if not isinstance(v, dict):
        return {}
    return {str(k): str(n).strip()[:120] for k, n in v.items() if str(k).startswith("perso:") and str(n).strip()}


def dossier_donnees() -> Path:
    """Retourne le dossier utilisateur dédié (%APPDATA%\\Rogueh24Compagnon sous Windows)."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "Rogueh24Compagnon"
    return Path.home() / ".config" / "rogueh24-compagnon"


def chemin_config() -> Path:
    return dossier_donnees() / "config.json"


def chemin_sessions() -> Path:
    return dossier_donnees() / "sessions.json"


def chemin_historique() -> Path:
    return dossier_donnees() / "history.json"


def chemin_cache_tests() -> Path:
    return dossier_donnees() / "recherche-cache.json"


def charger_config(chemin: Path | None = None) -> dict:
    """Charge la config locale fusionnée avec les valeurs par défaut."""
    p = chemin or chemin_config()
    cfg = dict(DEFAUT_CONFIG)
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for cle in DEFAUT_CONFIG:
                    if cle in data:
                        cfg[cle] = data[cle]
        except (OSError, ValueError):
            pass
    cfg["site_url"] = str(cfg.get("site_url") or DEFAUT_CONFIG["site_url"]).rstrip("/")
    cfg["obs_dock_url"] = str(cfg.get("obs_dock_url") or DEFAUT_CONFIG["obs_dock_url"]).rstrip("/")
    try:
        interval = int(cfg.get("scan_interval_sec", 5))
    except (TypeError, ValueError):
        interval = 5
    cfg["scan_interval_sec"] = max(2, min(60, interval))
    cfg["auto_sync"] = bool(cfg.get("auto_sync", False))
    cfg["include_uninstalled"] = bool(cfg.get("include_uninstalled", True))
    cfg["obs_bridge"] = bool(cfg.get("obs_bridge", False))
    cfg["username"] = str(cfg.get("username") or "").strip()
    cfg["app_password"] = str(cfg.get("app_password") or "")
    cfg["auth_token"] = str(cfg.get("auth_token") or "").strip()
    cfg["auth_user"] = str(cfg.get("auth_user") or "").strip()
    cfg["dossiers_jeux"] = _propres_dossiers(cfg.get("dossiers_jeux"))
    cfg["noms_perso"] = _propres_noms(cfg.get("noms_perso"))
    cfg["carnets_ok"], cfg["carnet_auto"] = cfg.get("carnets_ok") is True, cfg.get("carnet_auto") is True
    for cle in ("raccourci_capture", "raccourci_note"):
        cfg[cle] = str(cfg.get(cle) or DEFAUT_CONFIG[cle])
    return cfg


def sauvegarder_config(cfg: dict, chemin: Path | None = None) -> dict:
    """Écrit la configuration de façon atomique."""
    p = chemin or chemin_config()
    p.parent.mkdir(parents=True, exist_ok=True)
    propre = {k: cfg.get(k, DEFAUT_CONFIG[k]) for k in DEFAUT_CONFIG}
    propre["site_url"] = str(propre["site_url"] or DEFAUT_CONFIG["site_url"]).rstrip("/")
    propre["obs_dock_url"] = str(propre["obs_dock_url"] or DEFAUT_CONFIG["obs_dock_url"]).rstrip("/")
    propre["username"] = str(propre["username"] or "").strip()
    propre["app_password"] = str(propre["app_password"] or "")
    propre["auth_token"] = str(propre["auth_token"] or "").strip()
    propre["auth_user"] = str(propre["auth_user"] or "").strip()
    propre["auto_sync"] = bool(propre["auto_sync"])
    propre["include_uninstalled"] = bool(propre["include_uninstalled"])
    propre["obs_bridge"] = bool(propre["obs_bridge"])
    propre["dossiers_jeux"] = _propres_dossiers(propre["dossiers_jeux"])
    propre["noms_perso"] = _propres_noms(propre["noms_perso"])
    try:
        propre["scan_interval_sec"] = max(2, min(60, int(propre["scan_interval_sec"])))
    except (TypeError, ValueError):
        propre["scan_interval_sec"] = 5

    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(propre, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return propre


def config_publique(cfg: dict) -> dict:
    """Version sûre pour le navigateur : ne retourne jamais app_password ni auth_token."""
    return {
        "site_url": cfg.get("site_url", DEFAUT_CONFIG["site_url"]),
        "username": cfg.get("username", ""),
        "has_password": bool(cfg.get("app_password")),
        "has_token": bool(cfg.get("auth_token")),
        "auth_user": str(cfg.get("auth_user") or ""),
        "auto_sync": bool(cfg.get("auto_sync", False)),
        "include_uninstalled": bool(cfg.get("include_uninstalled", True)),
        "obs_bridge": bool(cfg.get("obs_bridge", False)),
        "obs_dock_url": cfg.get("obs_dock_url", DEFAUT_CONFIG["obs_dock_url"]),
        "scan_interval_sec": int(cfg.get("scan_interval_sec", 5)),
        "dossiers_jeux": list(cfg.get("dossiers_jeux") or []),
        **{k: cfg.get(k, DEFAUT_CONFIG[k]) for k in ("carnets_ok", "carnet_auto", "raccourci_capture", "raccourci_note")},
    }


def charger_sessions(chemin: Path | None = None) -> dict:
    """Charge le temps suivi localement par clé de jeu ({store}:{store_id})."""
    p = chemin or chemin_sessions()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def minutes_jouees(jeu: dict, sessions: dict) -> int:
    """Le temps de la boutique OU celui compté ici, le plus grand : la boutique compte déjà les parties vues ici."""
    return max(int(jeu.get("playtime_minutes") or 0), int(sessions.get(jeu["key"], 0)))


def sauvegarder_sessions(sessions: dict, chemin: Path | None = None) -> None:
    p = chemin or chemin_sessions()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def charger_historique(chemin: Path | None = None) -> list[dict]:
    """Charge l'historique des sessions jouées (liste triée du plus récent au plus ancien)."""
    p = chemin or chemin_historique()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def sauvegarder_historique(hist: list[dict], chemin: Path | None = None) -> None:
    p = chemin or chemin_historique()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(hist[:MAX_HISTORIQUE], ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def ajouter_historique(hist: list[dict], cle: str, titre: str, source: str, minutes: int, ts: int | None = None) -> list[dict]:
    """Ajoute une session terminée en tête de l'historique (plafonné à MAX_HISTORIQUE)."""
    mins = int(minutes or 0)
    if mins <= 0:
        return hist
    entree = {
        "key": str(cle),
        "title": str(titre),
        "store": str(source),
        "minutes": mins,
        "at": int(ts if ts is not None else time.time()),
    }
    nouvelle = [entree] + list(hist)
    nouvelle.sort(key=lambda x: int(x.get("at") or 0), reverse=True)
    return nouvelle[:MAX_HISTORIQUE]


def dernieres_parties(hist: list[dict]) -> dict:
    """La date de la dernière partie vue ici, par clé de jeu : hors Steam, aucune boutique ne la donne."""
    r: dict = {}
    for x in hist:
        cle = str(x.get("key") or "")
        r[cle] = max(r.get(cle, 0), int(x.get("at") or 0))
    return r


def resumer_historique(hist: list[dict], now: int | None = None) -> dict:
    """Calcule le total des 7 derniers jours et les 10 dernières sessions."""
    t = int(now if now is not None else time.time())
    seuil_7j = t - 7 * 86400
    week_min = 0
    week_cnt = 0
    for x in hist:
        at = int(x.get("at") or 0)
        if at >= seuil_7j:
            week_min += int(x.get("minutes") or 0)
            week_cnt += 1
    return {
        "week_minutes": week_min,
        "week_sessions": week_cnt,
        "total_sessions": len(hist),
        "recent": hist[:10],
    }

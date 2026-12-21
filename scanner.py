"""Scanner local des bibliothèques de jeux PC (Steam, Epic, GOG, Playnite).

Lecture seule : ne modifie aucun fichier de jeu ni de launcher.
Exécutable directement : `python -X utf8 scanner.py`.
"""
import base64
import json
import os
import re
import sqlite3
import string
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import winreg
except ImportError:
    winreg = None

STEAM_OUTILS_IDS = {
    "228980",   # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime
    "1391110",  # Steam Linux Runtime - Soldier
    "1628350",  # Steam Linux Runtime - Sniper
    "1493710",  # Proton Experimental
    "1887720",  # Proton 7.0
    "2180100",  # Proton Hotfix
    "2348590",  # Proton 8.0
    "2805730",  # Proton 9.0
    # Logiciels vendus sur Steam qui tournent en fond : jamais « le jeu en cours ».
    "431960",   # Wallpaper Engine
    "388080",   # Borderless Gaming
    "993090",   # Lossless Scaling
    "250820",   # SteamVR
    "1905180",  # OBS Studio
    "629520",   # Soundpad
}

STEAM_PREFIXES_EXCLUS = (
    "proton ",
    "steam linux runtime",
    "steamworks common",
    "soundtrack",
    "dedicated server",
)


def parse_vdf(texte: str) -> dict:
    """Parse un fichier Valve KeyValues / VDF / ACF en dictionnaire imbriqué."""
    tokens = []
    i = 0
    n = len(texte)
    while i < n:
        c = texte[i]
        if c in " \t\r\n":
            i += 1
        elif c == "/" and i + 1 < n and texte[i + 1] == "/":
            while i < n and texte[i] != "\n":
                i += 1
        elif c in "{}":
            tokens.append(c)
            i += 1
        elif c == '"':
            i += 1
            buf = []
            while i < n:
                ch = texte[i]
                if ch == "\\" and i + 1 < n:
                    nxt = texte[i + 1]
                    if nxt in ('"', "\\"):
                        buf.append(nxt)
                    elif nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                elif ch == '"':
                    i += 1
                    break
                else:
                    buf.append(ch)
                    i += 1
            tokens.append("".join(buf))
        else:
            start = i
            while i < n and texte[i] not in ' \t\r\n{}"':
                i += 1
            tokens.append(texte[start:i])

    def _lire_bloc(idx: int) -> tuple[dict, int]:
        obj = {}
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "}":
                return obj, idx + 1
            if tok == "{":
                idx += 1
                continue
            cle = tok
            idx += 1
            if idx >= len(tokens):
                break
            if tokens[idx] == "{":
                sous, idx = _lire_bloc(idx + 1)
                obj[cle] = sous
            else:
                obj[cle] = tokens[idx]
                idx += 1
        return obj, idx

    racine, _ = _lire_bloc(0)
    return racine


def _trouver_dossier_steam() -> Path | None:
    if winreg is not None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                val, _ = winreg.QueryValueEx(k, "SteamPath")
                if val:
                    p = Path(str(val))
                    if p.is_dir():
                        return p
        except OSError:
            pass
    for candidat in (Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")):
        if candidat.is_dir():
            return candidat
    return None


def _est_outil_steam(appid: str, nom: str) -> bool:
    if appid in STEAM_OUTILS_IDS:
        return True
    bas = nom.strip().lower()
    return any(bas.startswith(pref) for pref in STEAM_PREFIXES_EXCLUS)


def lire_bibliotheques_steam(vdf_path: Path) -> list[Path]:
    """Extrait tous les dossiers de bibliothèque depuis libraryfolders.vdf."""
    if not vdf_path.is_file():
        return []
    try:
        data = parse_vdf(vdf_path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []

    bloc = None
    for cle, val in data.items():
        if cle.lower() == "libraryfolders" and isinstance(val, dict):
            bloc = val
            break
    if bloc is None:
        bloc = data

    dossiers = []
    vus = set()
    for _, val in bloc.items():
        chemin = None
        if isinstance(val, dict):
            chemin = val.get("path")
        elif isinstance(val, str) and (":\\" in val or val.startswith("/")):
            chemin = val
        if chemin:
            norm = str(Path(chemin))
            cle_norm = norm.lower()
            if cle_norm not in vus:
                vus.add(cle_norm)
                dossiers.append(Path(norm))
    return dossiers


def lire_temps_steam_local(steam_dir: Path) -> dict[str, dict]:
    """Lit Playtime (minutes) et LastPlayed dans userdata/*/config/localconfig.vdf."""
    stats: dict[str, dict] = {}
    userdata = steam_dir / "userdata"
    if not userdata.is_dir():
        return stats

    def _cherche_apps(node: dict) -> None:
        for k, v in node.items():
            if not isinstance(v, dict):
                continue
            if k.lower() == "apps":
                for appid, info in v.items():
                    if not appid.isdigit() or not isinstance(info, dict):
                        continue
                    pt_raw = info.get("Playtime") or info.get("playtime")
                    lp_raw = info.get("LastPlayed") or info.get("lastplayed")
                    try:
                        pt = int(pt_raw) if pt_raw is not None else 0
                    except (TypeError, ValueError):
                        pt = 0
                    try:
                        lp = int(lp_raw) if lp_raw is not None else 0
                    except (TypeError, ValueError):
                        lp = 0
                    if pt > 0 or lp > 0:
                        actuel = stats.get(appid, {"playtime_minutes": 0, "last_played": 0})
                        stats[appid] = {
                            "playtime_minutes": max(actuel["playtime_minutes"], pt),
                            "last_played": max(actuel["last_played"], lp),
                        }
            elif k.lower() in (
                "userlocalconfigstore",
                "software",
                "valve",
                "steam",
            ):
                _cherche_apps(v)

    for vdf in userdata.glob("*/config/localconfig.vdf"):
        try:
            data = parse_vdf(vdf.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        _cherche_apps(data)
    return stats


def scanner_steam(steam_dir: Path | None = None, include_uninstalled: bool = False) -> list[dict]:
    """Détecte tous les jeux Steam installés (et, en option, ceux joués non installés)."""
    racine = steam_dir or _trouver_dossier_steam()
    if racine is None:
        return []

    vdf_path = racine / "steamapps" / "libraryfolders.vdf"
    bibliotheques = lire_bibliotheques_steam(vdf_path)
    if not bibliotheques:
        bibliotheques = [racine]

    temps_locaux = lire_temps_steam_local(racine)
    jeux = []
    vus = set()

    for bib in bibliotheques:
        apps_dir = bib / "steamapps"
        if not apps_dir.is_dir():
            continue
        for acf in sorted(apps_dir.glob("appmanifest_*.acf")):
            try:
                data = parse_vdf(acf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            state = None
            for k, v in data.items():
                if k.lower() == "appstate" and isinstance(v, dict):
                    state = v
                    break
            if not state:
                continue
            appid = str(state.get("appid") or "").strip()
            nom = str(state.get("name") or "").strip()
            installdir = str(state.get("installdir") or "").strip()
            if not appid or not nom or appid in vus:
                continue
            if _est_outil_steam(appid, nom):
                continue
            vus.add(appid)
            chemin_jeu = str(apps_dir / "common" / installdir) if installdir else ""
            try:
                taille = int(state.get("SizeOnDisk") or 0)
            except (TypeError, ValueError):
                taille = 0
            try:
                maj = int(state.get("LastUpdated") or 0)
            except (TypeError, ValueError):
                maj = 0
            st = temps_locaux.get(appid, {})
            jeux.append({
                "key": f"steam:{appid}",
                "store": "steam",
                "store_id": appid,
                "steam_appid": int(appid) if appid.isdigit() else 0,
                "title": nom,
                "install_dir": chemin_jeu,
                "size_bytes": taille,
                "last_updated": maj,
                "playtime_minutes": int(st.get("playtime_minutes", 0)),
                "last_played": int(st.get("last_played", 0)),
                "installed": True,
            })

    if include_uninstalled:
        for appid, st in sorted(temps_locaux.items()):
            if appid in vus or appid in STEAM_OUTILS_IDS:
                continue
            pt = int(st.get("playtime_minutes", 0))
            if pt <= 0:
                continue
            vus.add(appid)
            jeux.append({
                "key": f"steam:{appid}",
                "store": "steam",
                "store_id": appid,
                "steam_appid": int(appid) if appid.isdigit() else 0,
                "title": f"Steam #{appid}",
                "install_dir": "",
                "size_bytes": 0,
                "last_updated": 0,
                "playtime_minutes": pt,
                "last_played": int(st.get("last_played", 0)),
                "installed": False,
            })
    return jeux


def _lire_epic_catcache(catcache_path: Path) -> list[dict]:
    """Lit les jeux possédés depuis le cache Epic catcache.bin (JSON encodé base64)."""
    if not catcache_path.is_file():
        return []
    try:
        brut = catcache_path.read_text(encoding="utf-8", errors="ignore").strip()
        if not brut:
            return []
        if brut.startswith(("[", "{")):
            decoded = json.loads(brut)
        else:
            decoded = json.loads(base64.b64decode(brut).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return []
    if isinstance(decoded, list):
        return [x for x in decoded if isinstance(x, dict)]
    if isinstance(decoded, dict):
        if isinstance(decoded.get("items"), dict):  # lanceur Epic v2 : {"items": {id: {"item": {...}}}}
            return [x["item"] for x in decoded["items"].values() if isinstance(x, dict) and isinstance(x.get("item"), dict)]
        return [x for x in decoded.values() if isinstance(x, dict)]
    return []


def _caches_epic() -> list[Path]:
    """Ancien lanceur (catcache.bin) puis lanceur v2 (com.epicgames.eglv2)."""
    caches = [Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Catalog\catcache.bin")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        caches.append(Path(local) / "com.epicgames.eglv2" / "cache" / "prod" / "catalog-cache.json")
    return caches


def scanner_epic(
    manifests_dir: Path | None = None,
    include_uninstalled: bool = False,
    catcache_path: Path | None = None,
) -> list[dict]:
    """Détecte les jeux Epic Games installés (.item) et, en option, la bibliothèque (catcache.bin)."""
    dossier = manifests_dir or Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
    jeux = []
    vus = set()
    if dossier.is_dir():
        for item in sorted(dossier.glob("*.item")):
            try:
                d = json.loads(item.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            if d.get("bIsIncompleteInstall"):
                continue
            app_name = str(d.get("AppName") or "").strip()
            main_app = str(d.get("MainGameAppName") or app_name).strip()
            if not app_name or main_app != app_name or app_name in vus:
                continue
            titre = str(d.get("DisplayName") or "").strip()
            install = str(d.get("InstallLocation") or "").strip()
            if not titre or not install:
                continue
            vus.add(app_name)
            try:
                taille = int(d.get("InstallSize") or 0)
            except (TypeError, ValueError):
                taille = 0
            jeux.append({
                "key": f"epic:{app_name}",
                "store": "epic",
                "store_id": app_name[:32],
                "steam_appid": 0,
                "title": titre,
                "install_dir": install,
                "size_bytes": taille,
                "last_updated": 0,
                "playtime_minutes": 0,
                "last_played": 0,
                "installed": True,
            })

    if include_uninstalled:
        caches = [catcache_path] if catcache_path else _caches_epic()
        items = [item for c in caches for item in _lire_epic_catcache(c)]
        vus_titres_epic = {_normaliser_titre_dedup(j["title"]) for j in jeux if j.get("title")}
        for item in items:
            if item.get("mainGameItem"):
                continue
            cats = item.get("categories") or []
            cat_paths = {str(c.get("path") or "").lower() for c in cats if isinstance(c, dict)}
            if any(p in cat_paths for p in ("engines", "dlc", "plugins", "assets")):
                continue
            if cat_paths and "games" not in cat_paths:
                continue
            titre = str(item.get("title") or "").strip()
            iid = str(item.get("id") or "").strip()
            if not titre or not iid or iid in vus:
                continue
            t_norm = _normaliser_titre_dedup(titre)
            if t_norm and t_norm in vus_titres_epic:
                continue
            vus.add(iid)
            if t_norm:
                vus_titres_epic.add(t_norm)
            jeux.append({
                "key": f"epic:{iid[:32]}",
                "store": "epic",
                "store_id": iid[:32],
                "steam_appid": 0,
                "title": titre,
                "install_dir": "",
                "size_bytes": 0,
                "last_updated": 0,
                "playtime_minutes": 0,
                "last_played": 0,
                "installed": False,
            })
    return jeux


def scanner_gog() -> list[dict]:
    """Détecte les jeux GOG installés depuis le registre Windows."""
    if winreg is None:
        return []
    jeux = []
    vus = set()
    chemins_reg = (
        r"SOFTWARE\WOW6432Node\GOG.com\Games",
        r"SOFTWARE\GOG.com\Games",
    )
    for racine_reg in chemins_reg:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, racine_reg) as base:
                idx = 0
                while True:
                    try:
                        sous = winreg.EnumKey(base, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(base, sous) as gk:
                            gid = str(winreg.QueryValueEx(gk, "gameID")[0]).strip()
                            nom = str(winreg.QueryValueEx(gk, "gameName")[0]).strip()
                            install = str(winreg.QueryValueEx(gk, "path")[0]).strip()
                    except OSError:
                        continue
                    if not gid or not nom or gid in vus:
                        continue
                    vus.add(gid)
                    jeux.append({
                        "key": f"gog:{gid}",
                        "store": "gog",
                        "store_id": gid[:32],
                        "steam_appid": 0,
                        "title": nom,
                        "install_dir": install,
                        "size_bytes": 0,
                        "last_updated": 0,
                        "playtime_minutes": 0,
                        "last_played": 0,
                        "installed": True,
                    })
        except OSError:
            continue
    return jeux


# Préfixe des releaseKey de GOG Galaxy → boutique du Compagnon.
# ponytail: itch (bundles de centaines de jeux gratuits) et psn (console) sont laissés de côté exprès.
GALAXY_BOUTIQUES = {
    "gog": "gog", "steam": "steam", "epic": "epic", "xboxone": "xbox", "origin": "ea",
    "uplay": "ubisoft", "battlenet": "battlenet", "humble": "humble", "rockstar": "rockstar",
}


def scanner_galaxy(db_path: Path | None = None) -> list[dict]:
    """Lit en lecture seule la bibliothèque GOG Galaxy 2.0 : GOG et toutes les boutiques qui y sont reliées."""
    p = db_path or Path(r"C:\ProgramData\GOG.com\Galaxy\storage\galaxy-2.0.db")
    if not p.is_file():
        return []
    jeux = []
    conn = None
    try:
        uri = f"file:{p.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        cur = conn.cursor()
        tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        temps_map: dict[str, int] = {}
        cols_temps = {r[1] for r in cur.execute("PRAGMA table_info(GameTimes)")} if "GameTimes" in tables else set()
        col_temps = next((c for c in ("minutesInGame", "timeInMinutes") if c in cols_temps), "")
        if col_temps:
            for rk, mins in cur.execute(f"SELECT releaseKey, {col_temps} FROM GameTimes"):
                try:
                    t = max(0, int(mins or 0))
                except (TypeError, ValueError):
                    t = 0
                if rk and t > temps_map.get(str(rk), 0):
                    temps_map[str(rk)] = t
        lignes = []
        if {"LibraryReleases", "GamePieces", "GamePieceTypes"} <= tables:
            # Galaxy récent : bibliothèque dans LibraryReleases, titres JSON dans GamePieces
            requete = (
                "SELECT lr.releaseKey, gp.value FROM LibraryReleases lr "
                "JOIN GamePieces gp ON gp.releaseKey = lr.releaseKey "
                "JOIN GamePieceTypes t ON t.id = gp.gamePieceTypeId "
                "WHERE t.type IN ('title', 'originalTitle') "
                "ORDER BY t.type DESC"  # 'title' (nom choisi) avant 'originalTitle'
            )
            for rk, valeur in cur.execute(requete):
                try:
                    titre = json.loads(valeur or "{}").get("title")
                except (ValueError, AttributeError):
                    titre = None
                if titre:
                    lignes.append((rk, titre))
        cols_ld = {r[1] for r in cur.execute("PRAGMA table_info(LimitedDetails)")} if "LimitedDetails" in tables else set()
        if not lignes and {"releaseKey", "title"} <= cols_ld:  # ancien Galaxy : GOG seulement
            lignes = cur.execute("SELECT releaseKey, title FROM LimitedDetails WHERE releaseKey LIKE 'gog_%'").fetchall()
        vus = set()
        for rk, titre in lignes:
            rk_s = str(rk or "").strip()
            prefixe, _, ident = rk_s.partition("_")
            store = GALAXY_BOUTIQUES.get(prefixe)
            nom = str(titre or "").strip()
            if not store or not ident or not nom or "@subscription" in ident or rk_s in vus:
                continue  # @subscription : jeu prêté par un abonnement (EA Play), pas possédé
            vus.add(rk_s)
            appid = int(ident) if store == "steam" and ident.isdigit() else 0
            jeux.append({
                "key": f"{store}:{ident[:32]}",
                "store": store,
                "store_id": ident[:32],
                "steam_appid": appid,
                "title": nom,
                "install_dir": "",
                "size_bytes": 0,
                "last_updated": 0,
                "playtime_minutes": int(temps_map.get(rk_s, 0)),
                "last_played": 0,
                "installed": False,
            })
    except sqlite3.Error:
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    return jeux


def scanner_playnite(dossiers: list[Path] | None = None, include_uninstalled: bool = False) -> list[dict]:
    """Détecte les jeux depuis une bibliothèque Playnite locale (installés ou bibliothèque entière)."""
    candidats = dossiers
    if candidats is None:
        candidats = []
        for var in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                candidats.append(Path(base) / "Playnite" / "library" / "games")
    jeux = []
    vus = set()
    for d in candidats:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            est_installe = bool(data.get("IsInstalled"))
            if not est_installe and not include_uninstalled:
                continue
            titre = str(data.get("Name") or "").strip()
            gid = str(data.get("GameId") or data.get("Id") or f.stem).strip()
            install = str(data.get("InstallDirectory") or "").strip()
            if not titre or not gid or gid in vus:
                continue
            vus.add(gid)
            try:
                playtime_sec = int(data.get("Playtime") or 0)
            except (TypeError, ValueError):
                playtime_sec = 0
            jeux.append({
                "key": f"playnite:{gid[:32]}",
                "store": "playnite",
                "store_id": gid[:32],
                "steam_appid": 0,
                "title": titre,
                "install_dir": install,
                "size_bytes": 0,
                "last_updated": 0,
                "playtime_minutes": playtime_sec // 60,
                "last_played": 0,
                "installed": est_installe,
            })
    return jeux


def _normaliser_titre_dedup(titre: str) -> str:
    s = unicodedata.normalize("NFD", str(titre or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


MOTS_PARASITES_DOSSIER = re.compile(
    r"\b(v\d+(\.\d+)*[a-z]?|build\s*\d+|gog|steam|epic|portable|multi\d*|x64|x86|win(64|32)?|setup|update\s*\d*|goty|deluxe edition)\b",
    re.I,
)


def nettoyer_nom_dossier(nom: str) -> str:
    """« Valor.Mortis.v1.2-GOG [Deluxe] » -> « Valor Mortis »."""
    s = re.sub(r"[\[(].*?[\])]", " ", str(nom or ""))
    s = re.sub(r"(?<![a-z])v\d+(\.\d+)+[a-z]?", " ", s, flags=re.I)  # v1.2.3 avant de toucher aux points
    s = re.sub(r"\b(?:[A-Za-z]\.){2,}[A-Za-z]?\.?", lambda m: m.group(0).replace(".", ""), s)  # S.T.A.L.K.E.R.
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"\s+-\s*|-(?=\S*$)", " ", s)
    s = MOTS_PARASITES_DOSSIER.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -")
    return s or str(nom or "").strip()


def _contient_exe(dossier: Path, profondeur: int = 3) -> bool:
    """Vrai s'il y a un .exe (hors installeurs/outils) à `profondeur` niveaux au plus."""
    base = len(dossier.parts)
    try:
        for racine, sous, fichiers in os.walk(dossier):
            if len(Path(racine).parts) - base >= profondeur:
                sous[:] = []
            for f in fichiers:
                bas = f.lower()
                if bas.endswith(".exe") and not bas.startswith(("unins", "setup", "vc_redist", "dxsetup", "crashhandler")):
                    return True
    except OSError:
        return False
    return False


def _jeu_perso(dossier: Path, noms_perso: dict) -> dict:
    # Clé tirée du nom nettoyé : deux copies du même jeu partagent la clé (et le renommage).
    nom = nettoyer_nom_dossier(dossier.name)
    ident = re.sub(r"[^a-z0-9]+", "-", _normaliser_titre_dedup(nom)).strip("-")[:32]
    if not ident:
        import hashlib
        ident = hashlib.sha1(str(dossier).lower().encode("utf-8")).hexdigest()[:12]
    cle = f"perso:{ident}"
    return {
        "key": cle,
        "store": "perso",
        "store_id": ident,
        "steam_appid": 0,
        "title": str(noms_perso.get(cle) or "").strip() or nom,
        "install_dir": str(dossier),
        "size_bytes": 0,
        "last_updated": 0,
        "playtime_minutes": 0,
        "last_played": 0,
        "installed": True,
    }


def scanner_dossiers_perso(dossiers: list[str] | None, noms_perso: dict | None = None) -> list[dict]:
    """Dossiers ajoutés par l'utilisateur : chaque sous-dossier qui contient un .exe = un jeu.

    Si le dossier choisi contient lui-même un .exe à sa racine, c'est un jeu à lui seul."""
    jeux = []
    noms_perso = noms_perso or {}
    for brut in dossiers or []:
        d = Path(str(brut))
        if not d.is_dir():
            continue
        try:
            if any(f.suffix.lower() == ".exe" for f in d.iterdir() if f.is_file()):
                jeux.append(_jeu_perso(d, noms_perso))
                continue
            sous = sorted((x for x in d.iterdir() if x.is_dir()), key=lambda x: x.name.lower())
        except OSError:
            continue
        for s in sous:
            if _contient_exe(s):
                jeux.append(_jeu_perso(s, noms_perso))
    return jeux


def _dossiers_xbox_defaut() -> list[Path]:
    dossiers = []
    if os.name == "nt":
        for lettre in string.ascii_uppercase:
            p = Path(f"{lettre}:\\XboxGames")
            if p.is_dir():
                dossiers.append(p)
    return dossiers


def scanner_xbox(dossiers: list[Path] | None = None) -> list[dict]:
    """Détecte les jeux Xbox / PC Game Pass installés via Content/MicrosoftGame.config."""
    candidats = dossiers if dossiers is not None else _dossiers_xbox_defaut()
    jeux = []
    vus = set()
    for racine in candidats:
        if not racine.is_dir():
            continue
        try:
            sous_dossiers = sorted(racine.iterdir())
        except OSError:
            continue
        for d in sous_dossiers:
            if not d.is_dir():
                continue
            content_dir = d / "Content"
            cfg = content_dir / "MicrosoftGame.config"
            if not cfg.is_file():
                continue
            titre = ""
            store_id = d.name
            try:
                tree = ET.parse(cfg)
                root = tree.getroot()
                # Ignorer les namespaces XML éventuels
                for elem in root.iter():
                    tag = elem.tag.split("}")[-1]
                    if tag == "ShellVisuals" and elem.attrib.get("DefaultDisplayName"):
                        titre = str(elem.attrib["DefaultDisplayName"]).strip()
                    elif tag == "Identity" and elem.attrib.get("Name"):
                        store_id = str(elem.attrib["Name"]).strip()
                    elif not titre and tag == "DisplayName" and elem.text:
                        titre = elem.text.strip()
            except (ET.ParseError, OSError):
                continue
            # Éviter les clés ressources ms-resource:
            if not titre or titre.lower().startswith("ms-resource:"):
                titre = d.name.strip()
            if not titre or store_id in vus:
                continue
            vus.add(store_id)
            jeux.append({
                "key": f"xbox:{store_id[:48]}",
                "store": "xbox",
                "store_id": store_id[:48],
                "steam_appid": 0,
                "title": titre,
                "install_dir": str(content_dir),
                "size_bytes": 0,
                "last_updated": 0,
                "playtime_minutes": 0,
                "last_played": 0,
                "installed": True,
            })
    return jeux


def scanner_ubisoft() -> list[dict]:
    """Détecte les jeux Ubisoft Connect installés via le registre Windows."""
    if winreg is None:
        return []
    jeux = []
    vus = set()
    chemin = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, chemin) as key:
            nb = winreg.QueryInfoKey(key)[0]
            for i in range(nb):
                sub_id = winreg.EnumKey(key, i)
                try:
                    with winreg.OpenKey(key, sub_id) as sk:
                        install_dir, _ = winreg.QueryValueEx(sk, "InstallDir")
                except OSError:
                    continue
                p = Path(str(install_dir or "").strip().rstrip("\\/"))
                if not p.name or not p.is_dir() or sub_id in vus:
                    continue
                vus.add(sub_id)
                titre = re.sub(r"[_]+", " ", p.name).strip()
                jeux.append({
                    "key": f"ubisoft:{sub_id}",
                    "store": "ubisoft",
                    "store_id": sub_id,
                    "steam_appid": 0,
                    "title": titre,
                    "install_dir": str(p),
                    "size_bytes": 0,
                    "last_updated": 0,
                    "playtime_minutes": 0,
                    "last_played": 0,
                    "installed": True,
                })
    except OSError:
        pass
    return jeux


def scanner_ea() -> list[dict]:
    """Détecte les jeux EA App / Origin installés via le registre Windows."""
    if winreg is None:
        return []
    exclus = {"ea desktop", "origin", "core", "ea games", "electronic arts", "installer", "redist"}
    jeux = []
    vus = set()
    for racine_cle in (r"SOFTWARE\WOW6432Node\Electronic Arts", r"SOFTWARE\WOW6432Node\EA Games"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, racine_cle) as key:
                nb = winreg.QueryInfoKey(key)[0]
                for i in range(nb):
                    nom = winreg.EnumKey(key, i)
                    if nom.lower().strip() in exclus:
                        continue
                    try:
                        with winreg.OpenKey(key, nom) as sk:
                            install_dir = ""
                            for val_name in ("Install Dir", "InstallDir"):
                                try:
                                    v, _ = winreg.QueryValueEx(sk, val_name)
                                    if v:
                                        install_dir = str(v).strip()
                                        break
                                except OSError:
                                    continue
                    except OSError:
                        continue
                    p = Path(install_dir.rstrip("\\/")) if install_dir else None
                    if not p or not p.is_dir():
                        continue
                    sid = _normaliser_titre_dedup(nom).replace(" ", "-")[:40]
                    if not sid or sid in vus:
                        continue
                    vus.add(sid)
                    jeux.append({
                        "key": f"ea:{sid}",
                        "store": "ea",
                        "store_id": sid,
                        "steam_appid": 0,
                        "title": nom.strip(),
                        "install_dir": str(p),
                        "size_bytes": 0,
                        "last_updated": 0,
                        "playtime_minutes": 0,
                        "last_played": 0,
                        "installed": True,
                    })
        except OSError:
            continue
    return jeux


def _fusionner_doublon(cible: dict, source: dict) -> None:
    """Fusionne les métadonnées utiles (temps de jeu, dernier lancement, statut installé)."""
    cible["playtime_minutes"] = max(int(cible.get("playtime_minutes", 0)), int(source.get("playtime_minutes", 0)))
    cible["last_played"] = max(int(cible.get("last_played", 0)), int(source.get("last_played", 0)))
    cible["installed"] = bool(cible.get("installed", True) or source.get("installed", True))
    if not cible.get("install_dir") and source.get("install_dir"):
        cible["install_dir"] = source["install_dir"]
    elif source.get("install_dir") and source["install_dir"] != cible.get("install_dir"):
        # Deux copies du même jeu (ex. boutique + dossier perso) : les deux comptent pour la détection.
        cible.setdefault("extra_dirs", []).append(source["install_dir"])
    if str(cible.get("title") or "").startswith("Steam #") and not str(source.get("title") or "").startswith("Steam #"):
        cible["title"] = source["title"]


def scanner_tout(include_uninstalled: bool = False, dossiers_perso: list[str] | None = None, noms_perso: dict | None = None) -> dict:
    """Lance tous les scanners (7 boutiques), fusionne les doublons et renvoie compteurs."""
    bruts = []
    bruts.extend(scanner_steam(include_uninstalled=include_uninstalled))
    bruts.extend(scanner_epic(include_uninstalled=include_uninstalled))
    bruts.extend(scanner_gog())
    if include_uninstalled:
        bruts.extend(scanner_galaxy())
    bruts.extend(scanner_xbox())
    bruts.extend(scanner_ubisoft())
    bruts.extend(scanner_ea())
    bruts.extend(scanner_playnite(include_uninstalled=include_uninstalled))
    bruts.extend(scanner_dossiers_perso(dossiers_perso, noms_perso))

    # Fusion intelligente par clé boutique puis par titre normalisé
    jeux = []
    par_cle: dict[tuple[str, str], dict] = {}
    par_titre: dict[str, dict] = {}
    for j in bruts:
        j.setdefault("installed", True)
        cle_b = (str(j.get("store") or ""), str(j.get("store_id") or ""))
        t_norm = _normaliser_titre_dedup(j.get("title", ""))
        est_placeholder = str(j.get("title") or "").startswith("Steam #")
        existant = par_cle.get(cle_b) if cle_b[1] else None
        if existant is None and t_norm and not est_placeholder:
            existant = par_titre.get(t_norm)
        if existant is not None:
            _fusionner_doublon(existant, j)
            continue
        jeux.append(j)
        if cle_b[1]:
            par_cle[cle_b] = j
        if t_norm and not est_placeholder:
            par_titre[t_norm] = j

    jeux.sort(key=lambda j: (0 if j.get("installed", True) else 1, str(j.get("title") or "").lower()))
    compteurs = {"steam": 0, "epic": 0, "gog": 0, "playnite": 0, "xbox": 0, "ubisoft": 0, "ea": 0, "battlenet": 0, "humble": 0, "rockstar": 0, "perso": 0}
    installed_count = 0
    uninstalled_count = 0
    for j in jeux:
        if j.get("installed", True):
            installed_count += 1
        else:
            uninstalled_count += 1
        if j["store"] in compteurs:
            compteurs[j["store"]] += 1
    return {
        "games": jeux,
        "counts": compteurs,
        "total": len(jeux),
        "installed_count": installed_count,
        "uninstalled_count": uninstalled_count,
    }


if __name__ == "__main__":
    res = scanner_tout()
    print(f"Jeux détectés : {res['total']} {res['counts']}")
    for j in res["games"][:50]:
        pt = f"{j['playtime_minutes']} min" if j["playtime_minutes"] else "—"
        print(f"  [{j['store']:8}] {j['title']} (id={j['store_id']}, temps={pt})")
    if res["total"] > 50:
        print(f"  ... et {res['total'] - 50} autres jeux.")

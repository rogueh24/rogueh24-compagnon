"""Détecteur du jeu PC en cours d'exécution (Windows ctypes, 0 dépendance)."""
import ctypes
from ctypes import wintypes
import os
import time

MOTS_EXCLUS_EXE = (
    "crash",
    "redist",
    "vcredist",
    "dxsetup",
    "unins",
    "easyanticheat",
    "battleye",
    "overlay",
    "ueprereq",
    "vc_redist",
    "updater",
    "bugreport",
    "cefsharp",
    "webhelper",
)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def lister_processus_windows() -> list[str]:
    """Retourne les chemins complets des processus accessibles sous Windows."""
    if os.name != "nt":
        return []
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wintypes.HANDLE(-1).value or not snap:
        return []
    chemins = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not k32.Process32FirstW(snap, ctypes.byref(pe)):
            return []
        buf = ctypes.create_unicode_buffer(1024)
        while True:
            pid = pe.th32ProcessID
            if pid > 4:
                h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if h:
                    try:
                        taille = wintypes.DWORD(len(buf))
                        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(taille)):
                            chemins.append(buf.value)
                    finally:
                        k32.CloseHandle(h)
            if not k32.Process32NextW(snap, ctypes.byref(pe)):
                break
    finally:
        k32.CloseHandle(snap)
    return chemins


def _normaliser_chemin(p: str) -> str:
    return p.replace("/", "\\").rstrip("\\").lower()


def _est_exe_auxiliaire(exe_name: str) -> bool:
    bas = exe_name.lower()
    return any(mot in bas for mot in MOTS_EXCLUS_EXE)


def identifier_jeu_actif(chemins_exe: list[str], jeux: list[dict]) -> dict | None:
    """Associe les processus actifs au jeu installé dont le dossier est le préfixe le plus long."""
    bases = []
    for j in jeux:
        for d in [j.get("install_dir"), *(j.get("extra_dirs") or [])]:
            d = str(d or "").strip()
            if not d:
                continue
            norm = _normaliser_chemin(d)
            if len(norm) >= 4:
                bases.append((norm + "\\", j))
    if not bases:
        return None
    bases.sort(key=lambda item: len(item[0]), reverse=True)

    candidats = []
    for raw in chemins_exe:
        norm = _normaliser_chemin(raw)
        exe_name = raw.replace("/", "\\").rsplit("\\", 1)[-1]
        if _est_exe_auxiliaire(exe_name):
            continue
        for prefixe, jeu in bases:
            if norm.startswith(prefixe):
                est_launcher = "launcher" in exe_name.lower()
                candidats.append((est_launcher, -len(prefixe), jeu, exe_name))
                break

    if not candidats:
        return None
    candidats.sort(key=lambda c: (c[0], c[1]))
    _, _, jeu, exe_name = candidats[0]
    return {"game": jeu, "exe_name": exe_name}


class SuiveurSession:
    """Suit le jeu en cours et accumule le temps de session."""

    def __init__(self):
        self.active_key: str | None = None
        self.active_game: dict | None = None
        self.exe_name: str = ""
        self.started_at: float = 0.0

    def mettre_a_jour(self, jeux: list[dict], chemins_exe: list[str] | None = None, maintenant: float | None = None, console=None) -> tuple[dict | None, dict | None]:
        """Met à jour la session. Retourne (session_active, session_terminee). `console` : jeu vu par la carte de capture ; un jeu du PC passe avant."""
        now = time.time() if maintenant is None else maintenant
        procs = lister_processus_windows() if chemins_exe is None else chemins_exe
        trouve = identifier_jeu_actif(procs, jeux) or (console and {"game": console, "exe_name": "Carte de capture"})
        terminee = None

        nouvelle_cle = trouve["game"]["key"] if trouve else None
        if self.active_key and self.active_key != nouvelle_cle:
            duree = max(0, int(now - self.started_at))
            if duree >= 60:
                terminee = {
                    "key": self.active_key,
                    "title": self.active_game.get("title", "") if self.active_game else "",
                    "seconds": duree,
                    "minutes": duree // 60,
                    "ended_at": int(now),
                }
            self.active_key = None
            self.active_game = None
            self.exe_name = ""
            self.started_at = 0.0

        if trouve and self.active_key is None:
            self.active_key = trouve["game"]["key"]
            self.active_game = trouve["game"]
            self.exe_name = trouve["exe_name"]
            self.started_at = now
        elif trouve and self.active_key == trouve["game"]["key"]:
            self.active_game = trouve["game"]
            self.exe_name = trouve["exe_name"]

        return self.etat(now), terminee

    def etat(self, maintenant: float | None = None) -> dict | None:
        if not self.active_game:
            return None
        now = time.time() if maintenant is None else maintenant
        return {
            "key": self.active_key,
            "store": self.active_game.get("store", ""),
            "store_id": self.active_game.get("store_id", ""),
            "title": self.active_game.get("title", ""),
            "exe_name": self.exe_name,
            "started_at": int(self.started_at),
            "elapsed_seconds": max(0, int(now - self.started_at)),
        }

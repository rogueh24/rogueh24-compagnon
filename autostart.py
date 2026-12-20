"""Gestion du démarrage automatique avec Windows (registre utilisateur HKCU, sans admin)."""
import os
import sys
from pathlib import Path

try:
    import winreg
except ImportError:
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "Rogueh24Compagnon"


def commande_demarrage(frozen: bool | None = None, executable: str | None = None, script_path: Path | None = None) -> str:
    """Construit la ligne de commande inscrite dans Run (toujours avec --minimized)."""
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    exe = executable or sys.executable
    if is_frozen:
        return f'"{exe}" --minimized'

    script = script_path or (Path(__file__).resolve().parent / "app_desktop.py")
    exe_p = Path(exe)
    pythonw = exe_p.with_name("pythonw.exe")
    lanceur = str(pythonw) if pythonw.is_file() else str(exe_p)
    return f'"{lanceur}" "{script}" --minimized'


def est_actif() -> bool:
    if os.name != "nt" or winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, APP_VALUE_NAME)
            return bool(str(val).strip())
    except OSError:
        return False


def definir_autostart(actif: bool) -> dict:
    if os.name != "nt" or winreg is None:
        return {"ok": False, "enabled": False, "message": "Démarrage automatique disponible sous Windows uniquement."}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if actif:
                winreg.SetValueEx(k, APP_VALUE_NAME, 0, winreg.REG_SZ, commande_demarrage())
            else:
                try:
                    winreg.DeleteValue(k, APP_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return {
            "ok": True,
            "enabled": bool(actif),
            "message": "Démarrage avec Windows activé." if actif else "Démarrage avec Windows désactivé.",
        }
    except OSError as err:
        return {"ok": False, "enabled": est_actif(), "message": str(err)}

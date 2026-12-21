"""Échange de l'exe après une mise à jour vérifiée (SHA-256), sans script batch.

Windows permet de RENOMMER un exe en cours d'exécution (pas de l'écraser) :
1. l'ancienne instance renomme `X.exe` → `X.exe.old`, puis `X.exe.new` → `X.exe` ;
2. elle lance le nouvel `X.exe --apres-maj <pid>` avec un environnement PyInstaller remis à zéro, puis se ferme ;
3. le nouvel exe attend la fin de l'ancien processus (port libéré) et supprime `X.exe.old`.
En cas d'échec, l'ancien exe est remis en place et `X.exe.new` supprimé.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path


def chemin_new(exe: Path) -> Path:
    return exe.with_name(exe.name + ".new")


def chemin_old(exe: Path) -> Path:
    return exe.with_name(exe.name + ".old")


def _reessayer(action, essais: int = 20, pause: float = 0.5):
    """Antivirus ou ancien processus qui se ferme : le fichier peut rester bloqué quelques secondes."""
    for i in range(essais):
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            if i == essais - 1:
                raise
            time.sleep(pause)


def _supprimer(chemin: Path, essais: int = 1) -> bool:
    try:
        _reessayer(lambda: chemin.unlink(missing_ok=True), essais=essais)
        return True
    except OSError:
        return False


def remplacer_exe(exe: Path, neuf: Path, essais: int = 20) -> dict:
    """Met `neuf` à la place de `exe` (qui peut tourner). Remet tout en place en cas d'échec."""
    old = chemin_old(exe)
    erreur_bloque = (
        "Mise à jour impossible : le fichier du Compagnon est bloqué (antivirus ou droits du dossier). "
        "Le téléchargement a été supprimé, l'ancienne version reste en place : "
        "téléchargez la nouvelle avec le lien du bandeau."
    )
    if not neuf.is_file():
        return {"ok": False, "error": "Fichier de mise à jour introuvable."}
    if not _supprimer(old, essais=3):
        _supprimer(neuf)
        return {"ok": False, "error": erreur_bloque}
    try:
        _reessayer(lambda: os.replace(exe, old), essais=essais)
    except OSError:
        _supprimer(neuf)
        return {"ok": False, "error": erreur_bloque}
    try:
        _reessayer(lambda: os.replace(neuf, exe), essais=essais)
    except OSError:
        try:
            _reessayer(lambda: os.replace(old, exe), essais=essais)
        except OSError:
            pass
        _supprimer(neuf)
        return {"ok": False, "error": erreur_bloque}
    return {"ok": True}


def annuler_remplacement(exe: Path) -> None:
    """Remet l'ancien exe si le nouveau n'a pas pu être lancé."""
    old = chemin_old(exe)
    if old.is_file():
        try:
            os.replace(old, exe)
        except OSError:
            pass


def env_instance_independante() -> dict:
    """Sans ça, l'exe relancé croit être un sous-processus de l'ancien et cherche son dossier _MEI supprimé."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def relancer(exe: Path, args: list[str]) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [str(exe), *args],
        cwd=str(exe.parent),
        env=env_instance_independante(),
        creationflags=flags,
        close_fds=True,
    )


def attendre_fin_processus(pid: int, timeout_s: float = 20.0) -> None:
    if pid <= 0 or sys.platform != "win32":
        return
    import ctypes

    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if not h:
        return  # déjà terminé
    try:
        k32.WaitForSingleObject(h, int(timeout_s * 1000))
    finally:
        k32.CloseHandle(h)


def finir_au_demarrage(exe: Path, pid_ancien: int = 0) -> None:
    """Au démarrage : attend l'ancienne instance, supprime `.old` et un `.new` resté d'un échange raté."""
    if pid_ancien:
        attendre_fin_processus(pid_ancien)
    _supprimer(chemin_old(exe), essais=20 if pid_ancien else 1)
    _supprimer(chemin_new(exe))

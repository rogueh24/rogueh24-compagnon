"""Compile Rogueh24-Compagnon.exe via PyInstaller dans un venv dédié (.venv-build)."""
import hashlib
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent
VENV_DIR = RACINE / ".venv-build"
DIST_EXE = RACINE / "dist" / "Rogueh24-Compagnon.exe"


def python_venv() -> Path:
    return VENV_DIR / "Scripts" / "python.exe"


def assurer_venv() -> Path:
    py = python_venv()
    if not py.is_file():
        print(f"Création de {VENV_DIR}...")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV_DIR)])
    print("Installation des dépendances de compilation...")
    subprocess.check_call([str(py), "-m", "pip", "install", "--upgrade", "pip", "-q"])
    subprocess.check_call([str(py), "-m", "pip", "install", "-r", str(RACINE / "requirements-build.txt"), "-q"])
    return py


def sha256_fichier(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compiler() -> None:
    if not (RACINE / "assets" / "icon.ico").is_file():
        subprocess.check_call([sys.executable, "-X", "utf8", str(RACINE / "tools" / "gen_icon.py")])

    py = assurer_venv()
    cmd = [
        str(py), "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--onefile",
        "--name", "Rogueh24-Compagnon",
        "--icon", str(RACINE / "assets" / "icon.ico"),
        "--add-data", f"{RACINE / 'ui'};ui",
        "--add-data", f"{RACINE / 'assets'};assets",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "webview.platforms.edgechromium",
        "--hidden-import", "webview.platforms.winforms",
        "--collect-submodules", "webview",
        str(RACINE / "app_desktop.py"),
    ]
    print("Compilation PyInstaller...")
    subprocess.check_call(cmd, cwd=str(RACINE))

    if not DIST_EXE.is_file():
        raise SystemExit(f"Exécutable introuvable : {DIST_EXE}")

    taille_mo = DIST_EXE.stat().st_size / (1024 * 1024)
    digest = sha256_fichier(DIST_EXE)
    sums_path = DIST_EXE.parent / "SHA256SUMS.txt"
    sums_path.write_text(f"{digest}  {DIST_EXE.name}\n", encoding="utf-8")
    print(f"\nOK {DIST_EXE}")
    print(f"Taille : {taille_mo:.2f} Mo ({DIST_EXE.stat().st_size} octets)")
    print(f"SHA-256 : {digest}")
    print(f"Empreinte écrite : {sums_path}")


if __name__ == "__main__":
    compiler()

"""Capture de la fenêtre du jeu et corbeille Windows (ctypes + Pillow)."""
import ctypes
import os
import struct
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from detecteur import PROCESS_QUERY_LIMITED_INFORMATION, identifier_jeu_actif
from pont_obs import image_de_la_carte

U32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
K32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
G32 = ctypes.WinDLL("gdi32", use_last_error=True) if os.name == "nt" else None
if U32:
    U32.GetForegroundWindow.restype = wintypes.HWND
    for nom in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
        getattr(U32, nom).argtypes = [wintypes.HWND]
    U32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    U32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    U32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    U32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    U32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    U32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    U32.GetDC.argtypes, U32.GetDC.restype = [wintypes.HWND], wintypes.HDC
    U32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    G32.CreateCompatibleDC.argtypes, G32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    G32.CreateCompatibleBitmap.argtypes, G32.CreateCompatibleBitmap.restype = [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.HBITMAP
    G32.SelectObject.argtypes, G32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
    G32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    G32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    G32.DeleteDC.argtypes = [wintypes.HDC]
    K32.OpenProcess.restype = wintypes.HANDLE
    K32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    K32.CloseHandle.argtypes = [wintypes.HANDLE]
    K32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]


class ErreurCapture(Exception):
    """Message lisible par l'utilisateur."""


@contextmanager
def vrais_pixels():
    """Coordonnées réelles de l'écran, quel que soit le zoom de Windows."""
    avant = U32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        yield
    finally:
        if avant:
            U32.SetThreadDpiAwarenessContext(avant)


def _exe_de(hwnd) -> str:
    pid = wintypes.DWORD()
    U32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():  # nos propres fenêtres ne sont jamais « le jeu »
        return ""
    h = K32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(len(buf))
        return buf.value if K32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        K32.CloseHandle(h)


def est_du_jeu(hwnd, jeu: dict) -> bool:
    exe = _exe_de(hwnd) if hwnd else ""
    return bool(exe) and identifier_jeu_actif([exe], [jeu]) is not None


def _zone(hwnd) -> tuple[int, int, int, int]:
    r, p = wintypes.RECT(), wintypes.POINT(0, 0)
    U32.GetClientRect(hwnd, ctypes.byref(r))
    U32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom


def fenetre_du_jeu(jeu: dict):
    """La fenêtre du jeu : celle au premier plan, sinon sa plus grande fenêtre visible, sinon None."""
    devant = U32.GetForegroundWindow()
    if est_du_jeu(devant, jeu):
        return devant
    trouvees = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def voir(hwnd, _):
        if U32.IsWindowVisible(hwnd):
            x0, y0, x1, y1 = _zone(hwnd)
            if (U32.IsIconic(hwnd) or (x1 - x0 > 320 and y1 - y0 > 200)) and est_du_jeu(hwnd, jeu):
                trouvees.append(((x1 - x0) * (y1 - y0), hwnd))
        return True

    with vrais_pixels():
        U32.EnumWindows(voir, 0)
    return max(trouvees, key=lambda t: t[0])[1] if trouvees else None


def image_vide(img) -> bool:
    """Écran noir ou uni (chargement, ou plein écran exclusif illisible). Un jeu sombre n'est pas une image vide."""
    from PIL import ImageStat
    s = ImageStat.Stat(img.convert("L").resize((64, 36)))
    return s.stddev[0] < 4 or s.mean[0] < 2


def _peindre(hwnd):
    """La fenêtre demandée à Windows elle-même : le jeu seul, même derrière une autre fenêtre. None si elle refuse."""
    from PIL import Image
    r = wintypes.RECT()
    U32.GetClientRect(hwnd, ctypes.byref(r))
    if r.right < 100 or r.bottom < 100:
        return None
    ecran = U32.GetDC(None)
    dc = G32.CreateCompatibleDC(ecran)
    bmp = G32.CreateCompatibleBitmap(ecran, r.right, r.bottom)
    avant = G32.SelectObject(dc, bmp)
    try:
        ok = U32.PrintWindow(hwnd, dc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
        G32.SelectObject(dc, avant)
        entete = struct.pack("<IiiHHIIiiII", 40, r.right, -r.bottom, 1, 32, 0, 0, 0, 0, 0, 0)
        octets = ctypes.create_string_buffer(r.right * r.bottom * 4)
        lignes = G32.GetDIBits(dc, bmp, 0, r.bottom, octets, ctypes.create_string_buffer(entete, 44), 0) if ok else 0
        return Image.frombuffer("RGB", (r.right, r.bottom), octets, "raw", "BGRX", 0, 1).copy() if lignes == r.bottom else None
    finally:
        G32.DeleteObject(bmp)
        G32.DeleteDC(dc)
        U32.ReleaseDC(None, ecran)


def _de_la_carte(jeu: dict):
    """La console n'a pas de fenêtre ici : OBS donne l'image de la carte de capture, sans l'habillage du live."""
    import io
    from PIL import Image
    octets = image_de_la_carte(jeu.get("obs_dock_url") or "http://127.0.0.1:8771")
    if not octets:
        raise ErreurCapture("OBS ne montre pas la console.")
    img = Image.open(io.BytesIO(octets)).convert("RGB")
    if image_vide(img):
        raise ErreurCapture("Image noire.")
    return img


def capturer(jeu: dict, ramener: bool = True):
    """Image Pillow du jeu seul. `ramener` : remettre le jeu devant si besoin ; sinon, sa fenêtre est lue là où elle est."""
    from PIL import ImageGrab
    if jeu.get("store") == "console":
        return _de_la_carte(jeu)
    hwnd = fenetre_du_jeu(jeu)
    if not hwnd:
        raise ErreurCapture("La fenêtre du jeu est introuvable.")
    if U32.GetForegroundWindow() != hwnd:
        if not ramener:
            if U32.IsIconic(hwnd):
                raise ErreurCapture("Le jeu est réduit.")
            with vrais_pixels():
                img = _peindre(hwnd)
            if img is None or image_vide(img):
                raise ErreurCapture("Le jeu n'est pas au premier plan.")
            return img
        if U32.IsIconic(hwnd):
            U32.ShowWindow(wintypes.HWND(hwnd), 9)
        U32.SetForegroundWindow(hwnd)
        time.sleep(0.7)
        if U32.GetForegroundWindow() != hwnd:
            raise ErreurCapture("Revenez dans le jeu, puis utilisez le raccourci.")
    with vrais_pixels():
        zone = _zone(hwnd)
        if zone[2] - zone[0] < 100 or zone[3] - zone[1] < 100:
            raise ErreurCapture("La fenêtre du jeu est trop petite.")
        img = ImageGrab.grab(bbox=zone, all_screens=True).convert("RGB")
        if image_vide(img):  # certains pleins écrans sont noirs à la copie d'écran
            img = _peindre(hwnd) or img
    if image_vide(img):
        raise ErreurCapture("Image noire. Passez le jeu en « plein écran fenêtré », ou réessayez hors chargement.")
    return img


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", ctypes.c_int), ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def vers_corbeille(chemin: Path) -> bool:
    """Envoie un dossier dans la corbeille Windows. FOF_WANTNUKEWARNING : Windows demande avant tout effacement définitif."""
    if os.name != "nt" or not Path(chemin).exists():
        return False
    op = _SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = str(Path(chemin).resolve()) + "\0"
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400 | 0x4000  # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI, WANTNUKEWARNING
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return code == 0 and not op.fAnyOperationsAborted and not Path(chemin).exists()

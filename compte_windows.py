"""Qui se connecte au serveur local ? 127.0.0.1 est commun à tous les comptes Windows du PC,
et un script écrit ce qu'il veut dans Host et Origin : on compare donc les comptes (SID)."""
import ctypes
import os
import socket
import struct
import sys
from ctypes import wintypes

if sys.platform == "win32":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _adv = ctypes.WinDLL("advapi32", use_last_error=True)
    _ip = ctypes.WinDLL("iphlpapi")
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.LocalFree.argtypes = [wintypes.HLOCAL]
    _adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    _adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    _adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    _ip.GetExtendedTcpTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL, wintypes.ULONG, ctypes.c_int, wintypes.ULONG]


def pid_du_client(port_client: int, port_serveur: int) -> int:
    """Processus qui tient le bout client de la connexion locale ; 0 si introuvable."""
    taille = wintypes.DWORD(0)
    for _ in range(5):   # la table peut grandir entre les deux appels
        tampon = ctypes.create_string_buffer(taille.value + 4096)
        taille.value = len(tampon)
        code = _ip.GetExtendedTcpTable(tampon, ctypes.byref(taille), False, socket.AF_INET, 4, 0)   # 4 : connexions avec PID
        if code == 0:
            break
        if code != 122:   # 122 : tampon trop petit
            return 0
    else:
        return 0
    local = socket.inet_aton("127.0.0.1")
    nombre = struct.unpack_from("<I", tampon)[0]
    for i in range(nombre):
        _, adr_l, port_l, adr_d, port_d, pid = struct.unpack_from("<I4sI4sII", tampon, 4 + 24 * i)
        if adr_l == adr_d == local and socket.ntohs(port_l & 0xFFFF) == port_client and socket.ntohs(port_d & 0xFFFF) == port_serveur:
            return pid
    return 0


def sid_du_processus(pid: int) -> str:
    """Compte du processus ; vide si Windows refuse de le dire (c'est alors un autre compte)."""
    proc = _k32.OpenProcess(0x1000, False, pid) if pid else None   # PROCESS_QUERY_LIMITED_INFORMATION
    if not proc:
        return ""
    jeton = wintypes.HANDLE()
    try:
        if not _adv.OpenProcessToken(proc, 0x8, ctypes.byref(jeton)):   # TOKEN_QUERY
            return ""
        tampon, lu, texte = ctypes.create_string_buffer(256), wintypes.DWORD(), wintypes.LPWSTR()
        if not _adv.GetTokenInformation(jeton, 1, tampon, len(tampon), ctypes.byref(lu)):   # TokenUser
            return ""
        if not _adv.ConvertSidToStringSidW(ctypes.c_void_p.from_buffer(tampon), ctypes.byref(texte)):
            return ""
        sid = texte.value or ""
        _k32.LocalFree(ctypes.cast(texte, ctypes.c_void_p))
        return sid
    finally:
        if jeton:
            _k32.CloseHandle(jeton)
        _k32.CloseHandle(proc)


_MON_SID = sid_du_processus(os.getpid()) if sys.platform == "win32" else ""


def meme_compte(port_client: int, port_serveur: int) -> bool:
    """Dans le doute, non : le navigateur et la fenêtre du Compagnon tournent sous notre compte."""
    if sys.platform != "win32":
        return True
    return bool(_MON_SID) and sid_du_processus(pid_du_client(port_client, port_serveur)) == _MON_SID

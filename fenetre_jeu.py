"""Par-dessus le jeu : raccourcis clavier, « Capture gardée » et la note rapide (tkinter + ctypes).

Les raccourcis ne sont pris que pendant une partie. La fenêtre est exclue des captures d'écran :
ni les captures du carnet ni un stream « capture d'écran » ne la montrent.
"""
import ctypes
import queue
import re
import threading
import time
from ctypes import wintypes

from capture import U32, vrais_pixels

FOND, CADRE, CHAMP, TXT, DOUX, ACCENT = "#1c1c22", "#3d3d4a", "#121216", "#f5f1ea", "#b6b0a6", "#d94a42"
MODS = {"ctrl": 2, "alt": 1, "maj": 4}


def lire_raccourci(texte: str) -> tuple[int, int, str] | None:
    """« Ctrl+Alt+C » → (modificateurs, touche, forme propre). Une lettre ou un chiffre exige Ctrl ou Alt."""
    morceaux = [m.strip().lower() for m in str(texte or "").split("+") if m.strip()]
    if not morceaux:
        return None
    *mods, touche = morceaux
    mods = ["maj" if m in ("shift", "maj") else m for m in mods]
    if any(m not in MODS for m in mods) or len(set(mods)) != len(mods):
        return None
    if re.fullmatch(r"[a-z0-9]", touche):
        vk = ord(touche.upper())
        if not {"ctrl", "alt"} & set(mods):
            return None
    elif re.fullmatch(r"f([1-9]|1[0-2])", touche):
        vk = 0x6F + int(touche[1:])
    else:
        return None
    propre = "+".join([m.capitalize() for m in MODS if m in mods] + [touche.upper()])
    return sum(MODS[m] for m in mods), vk, propre


class FenetreJeu:
    def __init__(self, raccourcis, sur_capture, sur_note):
        """`raccourcis` : fonction rendant (capture, note) en texte."""
        self.raccourcis, self.sur_capture, self.sur_note = raccourcis, sur_capture, sur_note
        self.file: queue.Queue = queue.Queue()
        self.voulu = False
        self.refuses: list[str] = []
        self.arret = threading.Event()

    def demarrer(self) -> None:
        threading.Thread(target=self._clavier, daemon=True).start()
        threading.Thread(target=self._ecran, daemon=True).start()

    def ecouter(self, oui: bool) -> None:
        self.voulu = oui

    def annoncer(self, titre: str, texte: str, img=None, clic=None) -> None:
        self.file.put(("annonce", titre, texte, img, clic))

    def demander_note(self, minutes: int, garder) -> None:
        self.file.put(("note", minutes, garder, U32.GetForegroundWindow()))

    # ---- Clavier -------------------------------------------------------------------------------
    def _clavier(self) -> None:
        msg, poses = wintypes.MSG(), None
        while not self.arret.wait(0.04):
            voulus = tuple(self.raccourcis()) if self.voulu else None
            if voulus != poses:
                for i in (1, 2):
                    U32.UnregisterHotKey(None, i)
                self.refuses = []
                for i, t in enumerate(voulus or (), 1):
                    r = lire_raccourci(t)
                    if not r or not U32.RegisterHotKey(None, i, r[0] | 0x4000, r[1]):  # MOD_NOREPEAT
                        self.refuses.append(t)
                poses = voulus
            while U32.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 1):  # WM_HOTKEY
                f = self.sur_capture if msg.wParam == 1 else self.sur_note
                threading.Thread(target=f, daemon=True).start()

    # ---- Écran ---------------------------------------------------------------------------------
    def _ecran(self) -> None:
        with vrais_pixels():
            import tkinter as tk
            self.tk = tk
            racine = tk.Tk()
            racine.withdraw()
            self.racine, self.cadre, self.fin = racine, None, 0.0
            self._pomper()
            racine.mainloop()

    def _pomper(self) -> None:
        try:
            while True:
                quoi, *reste = self.file.get_nowait()
                try:
                    (self._annonce if quoi == "annonce" else self._note)(*reste)
                except Exception:  # une fenêtre ratée ne doit pas arrêter les suivantes
                    self._fermer()
        except queue.Empty:
            pass
        if self.fin and time.time() > self.fin:
            self._fermer()
        if self.arret.is_set():
            self.racine.destroy()
            return
        self.racine.after(40, self._pomper)

    def _fermer(self) -> None:
        if self.cadre:
            self.cadre.destroy()
        self.cadre, self.fin = None, 0.0

    def _fenetre(self, largeur: int):
        """Une carte en haut à droite de l'écran du jeu, sans prendre le clavier."""
        self._fermer()

        class INFO(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("ecran", wintypes.RECT), ("travail", wintypes.RECT), ("f", wintypes.DWORD)]
        U32.MonitorFromWindow.restype = ctypes.c_void_p
        info = INFO(cb=ctypes.sizeof(INFO))
        U32.GetMonitorInfoW(ctypes.c_void_p(U32.MonitorFromWindow(wintypes.HWND(U32.GetForegroundWindow()), 2)), ctypes.byref(info))
        e = info.ecran
        self.z = max(1.0, (e.bottom - e.top) / 1080)
        f = self.tk.Toplevel(self.racine, bg=CADRE)
        f.withdraw()
        f.overrideredirect(True)
        f.attributes("-topmost", True)
        dedans = self.tk.Frame(f, bg=FOND, padx=self._p(16), pady=self._p(14))
        dedans.pack(fill="both", expand=True, padx=self._p(2), pady=self._p(2))
        self.cadre, self.coin = f, (e.right - self._p(largeur) - self._p(24), e.top + self._p(24), self._p(largeur))
        return f, dedans

    def _p(self, n: float) -> int:
        return round(n * self.z)

    def _texte(self, parent, texte: str, taille: int, couleur=TXT, gras=False, **k):
        return self.tk.Label(parent, text=texte, bg=k.pop("bg", FOND), fg=couleur, font=("Segoe UI", -self._p(taille), "bold" if gras else "normal"), **k)

    def _montrer(self, f, actif: bool, souris: bool = False) -> None:
        f.update_idletasks()
        x, y, l = self.coin
        f.geometry(f"{l}x{f.winfo_reqheight()}+{x}+{y}")
        f.update_idletasks()
        h = wintypes.HWND(int(f.wm_frame(), 16))
        if not actif:  # WS_EX_NOACTIVATE | WS_EX_LAYERED, et WS_EX_TRANSPARENT sauf si elle se clique : ne prend pas le clavier
            U32.SetWindowLongW(h, -20, U32.GetWindowLongW(h, -20) | 0x08000000 | 0x80000 | (0 if souris else 0x20))
            f.attributes("-alpha", 0.97)
        U32.SetWindowDisplayAffinity(h, 0x11)  # invisible dans les captures
        coins = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 33, ctypes.byref(coins), 4)
        f.deiconify()

    def _annonce(self, titre: str, texte: str, img, clic=None) -> None:
        if self.cadre and not self.fin:  # une note est en cours d'écriture : on ne la remplace pas
            return
        f, d = self._fenetre(380)
        if img is not None:
            from PIL import ImageTk
            v = img.copy()
            v.thumbnail((self._p(112), self._p(63)))
            f.vignette = ImageTk.PhotoImage(v, master=f)
            self.tk.Label(d, image=f.vignette, bg=FOND, bd=0).pack(side="left", padx=(0, self._p(14)))
        if clic:  # elle reste plus longtemps : une croix la ferme
            x = self._texte(d, "✕", 16, DOUX, cursor="hand2", padx=self._p(10), pady=self._p(6))
            x.pack(side="right", anchor="n")
            x.bind("<Button-1>", lambda _: self._fermer())
        c = self.tk.Frame(d, bg=FOND)
        c.pack(side="left", fill="x", expand=True)
        self._texte(c, titre, 16, gras=True, anchor="w").pack(fill="x")
        self._texte(c, texte, 14, DOUX, anchor="w", justify="left", wraplength=self._p(210 if img is not None else 290 if clic else 330)).pack(fill="x")
        if clic:
            def ouvrir(_):
                self._fermer()
                threading.Thread(target=clic, daemon=True).start()
            for w in (d, c, *c.winfo_children()):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", ouvrir)
        self._montrer(f, False, bool(clic))
        self.fin = time.time() + (30 if clic else 2.2 if img is not None else 5)

    def _note(self, minutes: int, garder, jeu_hwnd) -> None:
        f, d = self._fenetre(400)
        self._texte(d, "Note", 16, gras=True, anchor="w").pack(fill="x", pady=(0, self._p(8)))
        bord = self.tk.Frame(d, bg=ACCENT)
        bord.pack(fill="x")
        t = self.tk.Text(bord, height=3, wrap="word", bg=CHAMP, fg=TXT, insertbackground=TXT, bd=0, padx=self._p(10), pady=self._p(8), undo=True, font=("Segoe UI", -self._p(16)))
        t.pack(fill="x", padx=self._p(2), pady=self._p(2))
        bas = self.tk.Frame(d, bg=FOND)
        bas.pack(fill="x", pady=(self._p(8), 0))
        self._texte(bas, f"{minutes // 60} h {minutes % 60:02d} de jeu", 14, DOUX).pack(side="left")
        self._texte(bas, "Entrée : garder   Échap : annuler", 14, DOUX).pack(side="right")

        def finir(ok: bool):
            texte = t.get("1.0", "end").strip()
            self._fermer()
            U32.SetForegroundWindow(wintypes.HWND(jeu_hwnd))
            if ok and texte:
                garder(texte)
                self.annoncer("Note gardée", texte if len(texte) < 60 else texte[:57] + "…")
            return "break"

        t.bind("<Return>", lambda _: finir(True))
        t.bind("<Shift-Return>", lambda _: None)
        t.bind("<Escape>", lambda _: finir(False))
        self._montrer(f, True)
        U32.SetForegroundWindow(wintypes.HWND(int(f.wm_frame(), 16)))
        t.focus_force()

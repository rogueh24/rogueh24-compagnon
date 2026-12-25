"""Point d'entrée bureau de Rogueh24 Compagnon (fenêtre native WebView2 + systray).

    python -X utf8 app_desktop.py
    python -X utf8 app_desktop.py --minimized
    python -X utf8 app_desktop.py --browser
    python -X utf8 app_desktop.py --self-test
"""
import argparse
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import autostart
import maj
from serveur import ASSETS_DIR, PORT_DEFAUT, demarrer_serveur_en_fond


def _repondre_instance_existante(port: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/etat", timeout=1.5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(data.get("ok"))
    except (URLError, OSError, ValueError):
        return False
    return False


def _executer_self_test(port: int) -> int:
    """Vérifie le démarrage complet du serveur embarqué, du scan et de /api/etat."""
    try:
        serveur, etat, stop_event, url = demarrer_serveur_en_fond(port=port, attendre_scan=True)
    except OSError as err:
        print(f"SELF_TEST_FAIL bind: {err}")
        return 1

    try:
        with urlopen(f"{url}api/etat", timeout=5) as resp:
            if resp.status != 200:
                print(f"SELF_TEST_FAIL http={resp.status}")
                return 1
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if not data.get("ok") or int(data.get("total", -1)) < 0:
            print(f"SELF_TEST_FAIL payload={data}")
            return 1
        import tkinter  # la note rapide en jeu : doit être dans le .exe
        from PIL import ImageGrab, ImageTk  # noqa: F401
        tkinter.Tcl()
        print(f"SELF_TEST_OK url={url} total={data['total']} counts={data.get('counts')} tests_count={data.get('tests_count')}")
        return 0
    except (URLError, OSError, ValueError, ImportError, RuntimeError) as err:
        print(f"SELF_TEST_FAIL request: {err}")
        return 1
    finally:
        stop_event.set()
        serveur.shutdown()
        serveur.server_close()


def _charger_image_icone():
    from PIL import Image, ImageDraw

    ico_png = ASSETS_DIR / "icon.png"
    if ico_png.is_file():
        return Image.open(ico_png).convert("RGBA")

    img = Image.new("RGBA", (64, 64), (201, 58, 50, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, 62, 62], radius=12, outline=(23, 21, 19, 255), width=4)
    d.text((16, 22), "R24", fill=(255, 255, 255, 255))
    return img


def main() -> int:
    parser = argparse.ArgumentParser(description="Compagnon PC Rogueh24")
    parser.add_argument("--port", type=int, default=PORT_DEFAUT)
    parser.add_argument("--minimized", action="store_true", help="Démarrer dans la zone de notification.")
    parser.add_argument("--browser", action="store_true", help="Ouvrir dans le navigateur au lieu de la fenêtre native.")
    parser.add_argument("--self-test", action="store_true", help="Vérifie le serveur embarqué puis quitte.")
    parser.add_argument("--apres-maj", type=int, default=0, metavar="PID", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.self_test:
        test_port = 0 if args.port == PORT_DEFAUT else args.port
        return _executer_self_test(test_port)

    if getattr(sys, "frozen", False):
        maj.finir_au_demarrage(Path(sys.executable).resolve(), args.apres_maj)

    port = int(args.port)
    try:
        serveur, etat, stop_event, url = demarrer_serveur_en_fond(port=port, attendre_scan=False)
    except OSError:
        if _repondre_instance_existante(port):
            if not args.minimized:
                webbrowser.open(f"http://127.0.0.1:{port}/")
            return 0
        return 1

    etat.demarrer_fenetre_jeu()
    quitter_demande = threading.Event()
    fenetre_ref = {"window": None}
    icone_ref = {"icon": None}

    def arreter_tout():
        if quitter_demande.is_set():
            return
        quitter_demande.set()
        stop_event.set()
        try:
            etat.rendre_main_obs()
        except Exception:
            pass
        try:
            serveur.shutdown()
            serveur.server_close()
        except Exception:
            pass
        ic = icone_ref["icon"]
        if ic is not None:
            try:
                ic.stop()
            except Exception:
                pass
        w = fenetre_ref["window"]
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass

    def ouvrir_fenetre():
        w = fenetre_ref["window"]
        if w is not None:
            try:
                w.show()
                w.restore()
                return
            except Exception:
                pass
        webbrowser.open(url)

    etat.ouvrir = ouvrir_fenetre

    def action_rescanner():
        threading.Thread(target=lambda: etat.scanner(recharger_tests=True), daemon=True).start()

    def action_sync():
        threading.Thread(target=lambda: etat.synchroniser("", ""), daemon=True).start()

    def action_autostart():
        autostart.definir_autostart(not autostart.est_actif())

    def creer_icone_systray():
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem("Ouvrir Compagnon PC", lambda icon, item: ouvrir_fenetre(), default=True),
            pystray.MenuItem("Rescanner les jeux", lambda icon, item: action_rescanner()),
            pystray.MenuItem("Synchroniser le backlog", lambda icon, item: action_sync()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Démarrer avec Windows",
                lambda icon, item: action_autostart(),
                checked=lambda item: autostart.est_actif(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quitter", lambda icon, item: arreter_tout()),
        )
        return pystray.Icon("Rogueh24Compagnon", _charger_image_icone(), "Compagnon PC Rogueh24", menu)

    # Mode navigateur forcé
    if args.browser:
        if not args.minimized:
            threading.Timer(0.3, lambda: webbrowser.open(url)).start()
        try:
            ic = creer_icone_systray()
            icone_ref["icon"] = ic
            ic.run()
        except Exception:
            try:
                while not quitter_demande.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                arreter_tout()
        return 0

    # Mode fenêtre native WebView2 (avec fallback navigateur + systray si WebView2 indisponible)
    try:
        import webview

        icon = None
        try:
            icon = creer_icone_systray()
            icone_ref["icon"] = icon
            icon.run_detached()
        except Exception:
            icone_ref["icon"] = None

        window = webview.create_window(
            "Compagnon PC Rogueh24",
            url,
            width=1240,
            height=820,
            min_size=(820, 600),
            hidden=bool(args.minimized),
        )
        fenetre_ref["window"] = window

        def choisir_dossier_natif() -> str:
            mode = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
            choix = window.create_file_dialog(mode)
            return str(choix[0]) if choix else ""

        etat.choisir_dossier = choisir_dossier_natif

        def on_closing():
            if quitter_demande.is_set():
                return True
            if icone_ref["icon"] is not None:
                try:
                    window.hide()
                    return False
                except Exception:
                    return True
            arreter_tout()
            return True

        window.events.closing += on_closing
        webview.start(gui="edgechromium")
        arreter_tout()
        return 0
    except Exception:
        if not args.minimized:
            threading.Timer(0.3, lambda: webbrowser.open(url)).start()
        try:
            if icone_ref["icon"] is None:
                ic = creer_icone_systray()
                icone_ref["icon"] = ic
                ic.run()
            else:
                while not quitter_demande.is_set():
                    time.sleep(0.5)
        except Exception:
            try:
                while not quitter_demande.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
        finally:
            arreter_tout()
        return 0


if __name__ == "__main__":
    os._exit(main())

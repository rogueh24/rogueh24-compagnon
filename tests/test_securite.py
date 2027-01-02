"""Le serveur local face à une page web piégée et à un autre compte Windows du même PC (0.9.8)."""
import http.client
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import client_site
import config
import serveur

JETON = "rh24c_1_" + "a" * 48


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        fichier, orig = Path(self.tmp.name) / "config.json", serveur.sauvegarder_config
        p = patch.object(serveur, "sauvegarder_config", side_effect=lambda c: orig(c, chemin=fichier))
        p.start()
        self.addCleanup(p.stop)
        self.etat = serveur.EtatCompagnon()
        self.etat.cfg = {**config.DEFAUT_CONFIG, "auth_token": JETON, "app_password": "secret", "username": "moi"}
        self.srv = serveur.Serveur(("127.0.0.1", 0), serveur.creer_handler(self.etat, 0))
        self.port = self.srv.server_address[1]
        self.srv.RequestHandlerClass = serveur.creer_handler(self.etat, self.port)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def demander(self, methode, chemin, corps=None, **entetes):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            h = {k.replace("_", "-"): v for k, v in entetes.items()}
            if methode == "POST":
                h = {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json", **h}
            c.request(methode, chemin, json.dumps(corps or {}) if methode == "POST" else None, h)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()


class TestPageWeb(Base):
    def test_aucun_partage_reseau_contacte(self):
        vus = []
        with patch.object(Path, "resolve", autospec=True, side_effect=lambda p, *a, **k: (vus.append(str(p)), p)[1]), \
             patch.object(Path, "is_file", autospec=True, side_effect=lambda p: (vus.append(str(p)), False)[1]):
            for chemin in ("/ui///pirate.invalid/partage/x.png", "/ui/\\\\pirate.invalid\\partage\\x.png", "/ui/C:/Windows/win.ini"):
                self.assertEqual(self.demander("GET", chemin)[0], 404, chemin)
        self.assertEqual(vus, [])

    def test_fichiers_de_l_interface_servis(self):
        for chemin in ("/", "/index.html", "/ui/app.js", "/ui/carnets.js", "/ui/app.css", "/ui/fonts/outfit-400.woff2"):
            code, corps = self.demander("GET", chemin)
            self.assertEqual(code, 200, chemin)
            self.assertTrue(corps)
        self.assertEqual(self.demander("GET", "/ui/../serveur.py")[0], 404)

    def test_get_venu_d_un_autre_site_refuse(self):
        for site in ("cross-site", "same-site"):
            for chemin in ("/api/etat", "/api/carnets", "/api/update", "/ui/app.js"):
                self.assertEqual(self.demander("GET", chemin, Sec_Fetch_Site=site)[0], 403, chemin)
        for site in ("same-origin", "none"):
            self.assertEqual(self.demander("GET", "/api/etat", Sec_Fetch_Site=site)[0], 200)
        # Retour de connexion : vient normalement du site (400 = mauvais state, donc bien traité)
        self.assertEqual(self.demander("GET", "/auth/callback?token=x&state=y", Sec_Fetch_Site="cross-site")[0], 400)

    def test_verifier_mise_a_jour_en_post(self):
        with patch.object(serveur, "verifier_mise_a_jour", return_value={"ok": True}) as v:
            self.assertEqual(self.demander("GET", "/api/update/verifier")[0], 404)
            v.assert_not_called()
            self.assertEqual(self.demander("POST", "/api/update/verifier")[0], 200)
            v.assert_called_once()


class TestIdentifiants(Base):
    def test_changer_de_site_efface_les_identifiants(self):
        for site in ("http://127.0.0.1:9999", "https://rogueh24.fr:444", "https://rogueh24.fr.pirate.example"):
            self.etat.cfg = {**self.etat.cfg, "site_url": "https://rogueh24.fr", "auth_token": JETON, "app_password": "secret"}
            self.demander("POST", "/api/config", {"site_url": site})
            self.assertEqual((self.etat.cfg["auth_token"], self.etat.cfg["app_password"]), ("", ""), site)

    def test_meme_site_les_garde(self):
        for site in ("https://rogueh24.fr/", " https://ROGUEH24.fr:443 ", ""):
            self.demander("POST", "/api/config", {"site_url": site})
            self.assertEqual((self.etat.cfg["auth_token"], self.etat.cfg["app_password"]), (JETON, "secret"), site)

    def test_nouveau_site_avec_son_mot_de_passe(self):
        self.demander("POST", "/api/config", {"site_url": "https://autre.example", "app_password": "neuf"})
        self.assertEqual((self.etat.cfg["auth_token"], self.etat.cfg["app_password"]), ("", "neuf"))

    def test_redirection_ne_suit_pas_hors_du_site(self):
        recus = []

        def lancer(rep):
            class H(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def do_GET(self):
                    rep(self)
            s = http.server.HTTPServer(("127.0.0.1", 0), H)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
            return s.server_address[1]

        def json_ok(h):
            recus.append(h.headers.get("Authorization"))
            h.send_response(200)
            h.end_headers()
            h.wfile.write(b'{"ok": true}')

        pirate = lancer(json_ok)

        def site(h):
            if h.path.endswith("/fin"):
                return json_ok(h)
            h.send_response(302)
            h.send_header("Location", f"http://127.0.0.1:{pirate}/vol" if cible["dehors"] else "/fin")
            h.end_headers()

        cible = {"dehors": True}
        cfg = {"site_url": f"http://127.0.0.1:{lancer(site)}", "auth_token": JETON}
        self.assertFalse(client_site.ping(cfg)["ok"])
        self.assertEqual(recus, [])
        cible["dehors"] = False
        self.assertTrue(client_site.ping(cfg)["ok"])
        self.assertEqual(recus, [f"Bearer {JETON}"])


@unittest.skipUnless(sys.platform == "win32", "Windows")
class TestAutreCompte(Base):
    def test_autre_compte_refuse(self):
        import compte_windows
        vrai = compte_windows.sid_du_processus
        with patch.object(compte_windows, "sid_du_processus", side_effect=lambda pid: "S-1-5-21-0-0-0-1009"):
            with self.assertRaises((http.client.HTTPException, OSError)):
                self.demander("GET", "/api/etat")
        with patch.object(compte_windows, "sid_du_processus", side_effect=lambda pid: ""):
            with self.assertRaises((http.client.HTTPException, OSError)):
                self.demander("POST", "/api/config", {"site_url": "http://127.0.0.1:9999"})
        self.assertEqual(self.etat.cfg["auth_token"], JETON)
        self.assertTrue(vrai(0) == "" and vrai(4) == "")

    def test_autre_programme_du_meme_compte_accepte(self):
        r = subprocess.run(
            [sys.executable, "-c", f"import urllib.request as u;print(u.urlopen('http://127.0.0.1:{self.port}/api/etat',timeout=5).status)"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "200", r.stderr[-300:])

    def test_connexion_inconnue_refusee(self):
        import compte_windows
        self.assertFalse(compte_windows.meme_compte(1, self.port))


if __name__ == "__main__":
    unittest.main()

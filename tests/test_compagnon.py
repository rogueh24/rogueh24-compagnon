"""Tests unitaires du Compagnon PC Rogueh24."""
import json
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from unittest.mock import patch
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import autostart  # noqa: E402
import client_site  # noqa: E402
import config  # noqa: E402
import detecteur  # noqa: E402
import maj  # noqa: E402
import pont_obs  # noqa: E402
import scanner  # noqa: E402
import serveur  # noqa: E402
import soir  # noqa: E402


class TestScannerSteam(unittest.TestCase):
    def test_parse_vdf_et_multi_bibliotheques(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            steam_a = racine / "SteamA"
            steam_b = racine / "SteamB"
            (steam_a / "steamapps").mkdir(parents=True)
            (steam_b / "steamapps").mkdir(parents=True)

            vdf = f'''"libraryfolders"
{{
    "0"
    {{
        "path"        "{str(steam_a).replace(chr(92), chr(92)*2)}"
    }}
    "1"
    {{
        "path"        "{str(steam_b).replace(chr(92), chr(92)*2)}"
    }}
}}
'''
            (steam_a / "steamapps" / "libraryfolders.vdf").write_text(vdf, encoding="utf-8")

            # Jeu normal dans bibliothèque B
            acf_jeu = '''"AppState"
{
    "appid"      "1245620"
    "name"       "ELDEN RING"
    "installdir" "ELDEN RING"
    "SizeOnDisk" "65000000000"
    "LastUpdated" "1700000000"
}
'''
            (steam_b / "steamapps" / "appmanifest_1245620.acf").write_text(acf_jeu, encoding="utf-8")

            # Outil Steamworks à exclure
            acf_outil = '''"AppState"
{
    "appid"      "228980"
    "name"       "Steamworks Common Redistributables"
    "installdir" "Steamworks Shared"
}
'''
            (steam_a / "steamapps" / "appmanifest_228980.acf").write_text(acf_outil, encoding="utf-8")

            # Temps de jeu local dans localconfig.vdf
            lc_dir = steam_a / "userdata" / "12345" / "config"
            lc_dir.mkdir(parents=True)
            (lc_dir / "localconfig.vdf").write_text('''"UserLocalConfigStore"
{
    "Software"
    {
        "Valve"
        {
            "Steam"
            {
                "apps"
                {
                    "1245620"
                    {
                        "Playtime"   "245"
                        "LastPlayed" "1700001234"
                    }
                }
            }
        }
    }
}
''', encoding="utf-8")

            jeux = scanner.scanner_steam(steam_a)
            self.assertEqual(len(jeux), 1)
            self.assertEqual(jeux[0]["store"], "steam")
            self.assertEqual(jeux[0]["steam_appid"], 1245620)
            self.assertEqual(jeux[0]["title"], "ELDEN RING")
            self.assertEqual(jeux[0]["playtime_minutes"], 245)
            self.assertEqual(jeux[0]["last_played"], 1700001234)


class TestScannerEpic(unittest.TestCase):
    def test_parse_epic_item_filtre_dlc_et_incomplets(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier = Path(tmp)
            jeu = {
                "AppName": "HadesApp",
                "MainGameAppName": "HadesApp",
                "DisplayName": "Hades",
                "InstallLocation": r"C:\Games\Hades",
                "InstallSize": 12000000,
                "bIsIncompleteInstall": False,
            }
            dlc = {
                "AppName": "HadesDLC",
                "MainGameAppName": "HadesApp",
                "DisplayName": "Hades OST",
                "InstallLocation": r"C:\Games\Hades\OST",
                "bIsIncompleteInstall": False,
            }
            incomplet = {
                "AppName": "BrokenApp",
                "MainGameAppName": "BrokenApp",
                "DisplayName": "Broken",
                "InstallLocation": r"C:\Games\Broken",
                "bIsIncompleteInstall": True,
            }
            (dossier / "1.item").write_text(json.dumps(jeu), encoding="utf-8")
            (dossier / "2.item").write_text(json.dumps(dlc), encoding="utf-8")
            (dossier / "3.item").write_text(json.dumps(incomplet), encoding="utf-8")

            jeux = scanner.scanner_epic(dossier)
            self.assertEqual(len(jeux), 1)
            self.assertEqual(jeux[0]["title"], "Hades")
            self.assertEqual(jeux[0]["store"], "epic")


class TestClientSite(unittest.TestCase):
    def test_normalisation_et_matching_recherche(self):
        payload = {
            "base": "https://rogueh24.fr",
            "l": [
                ["DOOM Eternal", "/test-doom-eternal/", 9, "", "PC", 2020, 1, "2020-03-20"],
                ["The Talos Principle", "/test-talos/", 8, "", "PC", 2014, 1, "2014-12-11"],
                ["Actu quelconque", "/actu/", None, "", "PC", 2026, 0, "2026-01-01"],
            ],
        }
        idx = client_site.indexer_tests_recherche(payload)
        self.assertEqual(len(idx), 2)
        self.assertIsNotNone(client_site.trouver_test_par_titre(idx, "DOOM Eternal™"))
        self.assertIsNotNone(client_site.trouver_test_par_titre(idx, "The Talos Principle: Deluxe Edition"))
        self.assertIsNone(client_site.trouver_test_par_titre(idx, "Actu quelconque"))
        self.assertIsNone(client_site.trouver_test_par_titre(idx, "Jeu Inexistant"))

    def test_garde_https(self):
        self.assertTrue(client_site.verifier_url_securisee("https://rogueh24.fr")[0])
        self.assertTrue(client_site.verifier_url_securisee("http://localhost:8890")[0])
        self.assertTrue(client_site.verifier_url_securisee("http://127.0.0.1:8890")[0])
        self.assertFalse(client_site.verifier_url_securisee("http://rogueh24.fr")[0])

    def test_config_publique_masque_mot_de_passe(self):
        pub = config.config_publique({"site_url": "https://rogueh24.fr", "username": "u", "app_password": "secret"})
        self.assertNotIn("app_password", pub)
        self.assertTrue(pub["has_password"])


class TestDetecteur(unittest.TestCase):
    def test_exclusion_crash_handler_et_prefixe_long(self):
        jeux = [
            {"key": "steam:1", "store": "steam", "store_id": "1", "title": "Jeu Base", "install_dir": r"D:\Games\Base"},
            {"key": "steam:2", "store": "steam", "store_id": "2", "title": "Jeu Sub", "install_dir": r"D:\Games\Base\Sub"},
        ]
        procs = [
            r"D:\Games\Base\CrashHandler.exe",
            r"D:\Games\Base\Sub\Game.exe",
            r"C:\Windows\System32\notepad.exe",
        ]
        trouve = detecteur.identifier_jeu_actif(procs, jeux)
        self.assertIsNotNone(trouve)
        self.assertEqual(trouve["game"]["key"], "steam:2")
        self.assertEqual(trouve["exe_name"], "Game.exe")


class TestPontObs(unittest.TestCase):
    def test_extraction_non_destructive(self):
        js = '// commentaire\nwindow.RH24_DOCK = {"jeu": "Ancien", "sousTitre": "Live", "minutes": 5};\n'
        data = pont_obs.extraire_reglages_js(js)
        self.assertEqual(data["sousTitre"], "Live")
        self.assertEqual(data["minutes"], 5)
        self.assertEqual(pont_obs.extraire_reglages_js("window.RH24_DOCK = null;"), {})

    def test_refus_url_distante(self):
        res = pont_obs.mettre_a_jour_jeu_obs("http://example.com:8771", "Hades")
        self.assertFalse(res["ok"])


class TestDesktop(unittest.TestCase):
    def test_dossier_ressources_source(self):
        p = serveur.dossier_ressources()
        self.assertTrue((p / "ui" / "index.html").is_file())

    def test_commande_demarrage_frozen_et_source(self):
        cmd_frozen = autostart.commande_demarrage(frozen=True, executable=r"C:\Apps\Rogueh24-Compagnon.exe")
        self.assertEqual(cmd_frozen, r'"C:\Apps\Rogueh24-Compagnon.exe" --minimized')
        cmd_src = autostart.commande_demarrage(frozen=False, executable=r"C:\Python\python.exe", script_path=Path(r"C:\Claude\rogueh24-compagnon\app_desktop.py"))
        self.assertIn("--minimized", cmd_src)
        self.assertIn("app_desktop.py", cmd_src)

    def test_demarrer_serveur_en_fond_et_api_etat(self):
        from urllib.request import urlopen
        srv, _, stop_event, url = serveur.demarrer_serveur_en_fond(port=0, attendre_scan=True)
        try:
            with urlopen(f"{url}api/etat", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data["ok"])
                self.assertIn("autostart", data["config"])
                self.assertEqual(data["version"], config.APP_VERSION)
                self.assertIn("history", data)
                self.assertIn("week_minutes", data["history"])
                for store in ("steam", "epic", "gog", "playnite", "xbox", "ubisoft", "ea"):
                    self.assertIn(store, data["counts"])
        finally:
            stop_event.set()
            srv.shutdown()
            srv.server_close()


class TestNouvellesFonctionsV03(unittest.TestCase):
    def test_scanner_xbox_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp) / "XboxGames"
            content = racine / "ForzaHorizon5" / "Content"
            content.mkdir(parents=True)
            cfg_xml = '''<?xml version="1.0" encoding="utf-8"?>
<Game configVersion="1">
  <Identity Name="Microsoft.624F8B84B80" Publisher="CN=Microsoft" Version="1.0.0.0"/>
  <ShellVisuals DefaultDisplayName="Forza Horizon 5" PublisherDisplayName="Xbox Game Studios"/>
</Game>
'''
            (content / "MicrosoftGame.config").write_text(cfg_xml, encoding="utf-8")
            jeux = scanner.scanner_xbox([racine])
            self.assertEqual(len(jeux), 1)
            self.assertEqual(jeux[0]["store"], "xbox")
            self.assertEqual(jeux[0]["title"], "Forza Horizon 5")
            self.assertEqual(jeux[0]["store_id"], "Microsoft.624F8B84B80")

    def test_comparer_versions(self):
        self.assertTrue(client_site.comparer_versions("0.3.0", "v0.3.1"))
        self.assertTrue(client_site.comparer_versions("0.3.0", "0.4.0"))
        self.assertTrue(client_site.comparer_versions("0.3.9", "0.10.0"))
        self.assertFalse(client_site.comparer_versions("0.3.0", "v0.3.0"))
        self.assertFalse(client_site.comparer_versions("0.3.1", "0.3.0"))

    def test_historique_sessions_et_resume_7j(self):
        now = 1_800_000_000
        h = []
        h = config.ajouter_historique(h, "steam:1", "Hades", "steam", 45, ts=now - 3600)
        h = config.ajouter_historique(h, "xbox:2", "Halo", "xbox", 90, ts=now - 2 * 86400)
        h = config.ajouter_historique(h, "gog:3", "Witcher 3", "gog", 120, ts=now - 10 * 86400)
        h = config.ajouter_historique(h, "steam:4", "Zero", "steam", 0, ts=now)
        res = config.resumer_historique(h, now=now)
        self.assertEqual(res["total_sessions"], 3)
        self.assertEqual(res["week_sessions"], 2)
        self.assertEqual(res["week_minutes"], 135)
        self.assertEqual(res["recent"][0]["title"], "Hades")

    def test_date_de_derniere_partie_envoyee_hors_steam(self):
        etat = serveur.EtatCompagnon()
        base = {"steam_appid": 0, "playtime_minutes": 0}
        etat.jeux = [
            {**base, "key": "perso:rayman", "store": "perso", "store_id": "rayman", "title": "Rayman", "last_played": 0},
            {**base, "key": "steam:1", "store": "steam", "store_id": "1", "title": "Hades", "last_played": 900},
            {**base, "key": "gog:3", "store": "gog", "store_id": "3", "title": "Jamais vu", "last_played": 0},
        ]
        etat.historique = [{"key": "perso:rayman", "at": 500}, {"key": "perso:rayman", "at": 700}, {"key": "steam:1", "at": 800}]
        with mock.patch.object(serveur, "sync_games", return_value={"ok": True}) as envoi:
            etat.synchroniser()
        self.assertEqual([j["last_played"] for j in envoi.call_args[0][1]], [700, 900, 0])
        # Désinstallé une fois fini : toujours envoyé, avec son nom, son temps et sa date.
        etat.jeux = etat.jeux[1:]
        etat.historique[0]["title"] = etat.historique[1]["title"] = "Rayman"
        etat.sessions = {"perso:rayman": 138}
        with mock.patch.object(serveur, "sync_games", return_value={"ok": True}) as envoi:
            etat.synchroniser()
        parti = envoi.call_args[0][1][-1]
        self.assertEqual((parti["store_id"], parti["title"], parti["playtime_minutes"], parti["last_played"]), ("rayman", "Rayman", 138, 700))


class TestAuthNavigateurV04(unittest.TestCase):
    def test_headers_bearer_et_x_token(self):
        tok = "rh24c_7_" + "a" * 48
        h = client_site._headers_auth({"auth_token": tok, "username": "u", "app_password": "p"})
        self.assertEqual(h["Authorization"], f"Bearer {tok}")
        self.assertEqual(h["X-RH24-Compagnon-Token"], tok)

    def test_config_publique_masque_auth_token(self):
        pub = config.config_publique({"auth_token": "rh24c_1_" + "b" * 48, "auth_user": "Rogueh", "app_password": "secret"})
        self.assertTrue(pub["has_token"])
        self.assertEqual(pub["auth_user"], "Rogueh")
        self.assertNotIn("auth_token", pub)
        self.assertNotIn("app_password", pub)

    def test_flux_auth_start_callback_logout(self):
        import urllib.error
        import urllib.parse
        import urllib.request
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            orig_save = serveur.sauvegarder_config
            orig_revoke = serveur.revoquer_token
            with patch.object(serveur, "sauvegarder_config", side_effect=lambda c: orig_save(c, chemin=cfg_file)), \
                 patch.object(serveur, "revoquer_token", return_value={"ok": True}):
                etat = serveur.EtatCompagnon()
                etat.cfg = dict(config.DEFAUT_CONFIG)
                srv = serveur.Serveur(("127.0.0.1", 0), serveur.creer_handler(etat, 0))
                port = srv.server_address[1]
                etat.port = port
                srv.RequestHandlerClass = serveur.creer_handler(etat, port)
                import threading
                th = threading.Thread(target=srv.serve_forever, daemon=True)
                th.start()
                try:
                    origin = f"http://127.0.0.1:{port}"
                    req_start = urllib.request.Request(
                        f"{origin}/api/auth/start",
                        data=json.dumps({"open_browser": False}).encode("utf-8"),
                        headers={"Origin": origin, "Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_start, timeout=5) as r:
                        data = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(data["ok"])
                    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(data["url"]).query)
                    state = qs["state"][0]
                    self.assertEqual(qs["port"][0], str(port))

                    # Mauvais state -> 400
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"{origin}/auth/callback?token=rh24c_1_{'c'*48}&state=mauvais&user=Bob", timeout=5)
                    self.assertEqual(ctx.exception.code, 400)

                    # Bon state -> 200 et jeton stocké mais masqué
                    tok = "rh24c_1_" + "d" * 48
                    cb_url = f"{origin}/auth/callback?token={tok}&state={urllib.parse.quote(state)}&user=RoguehTest"
                    with urllib.request.urlopen(cb_url, timeout=5) as r:
                        self.assertEqual(r.status, 200)
                        body = r.read().decode("utf-8")
                        self.assertIn("RoguehTest", body)

                    with urllib.request.urlopen(f"{origin}/api/etat", timeout=5) as r:
                        et = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(et["config"]["has_token"])
                    self.assertEqual(et["config"]["auth_user"], "RoguehTest")
                    self.assertNotIn("auth_token", et["config"])

                    # Autre nom d'hôte (DNS rebinding) -> 403 ; localhost accepté
                    for hote, attendu in ((f"pirate.example:{port}", 403), (f"localhost:{port}", 200)):
                        rq = urllib.request.Request(f"{origin}/api/etat", headers={"Host": hote})
                        try:
                            with urllib.request.urlopen(rq, timeout=5) as r:
                                code, cadre = r.status, r.headers["X-Frame-Options"]
                        except urllib.error.HTTPError as e:
                            code, cadre = e.code, e.headers["X-Frame-Options"]
                        self.assertEqual((code, cadre), (attendu, "DENY"))

                    # Déconnexion -> jeton effacé
                    req_out = urllib.request.Request(
                        f"{origin}/api/auth/logout",
                        data=b"{}",
                        headers={"Origin": origin, "Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_out, timeout=5) as r:
                        out = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(out["ok"])
                    self.assertFalse(out["config"]["has_token"])
                finally:
                    srv.shutdown()
                    srv.server_close()


class TestAutoUpdateV05(unittest.TestCase):
    def test_url_release_autorisee(self):
        self.assertTrue(client_site.url_release_autorisee("https://github.com/rogueh24/rogueh24-compagnon/releases/download/v0.5.0/Rogueh24-Compagnon.exe"))
        self.assertTrue(client_site.url_release_autorisee("https://objects.githubusercontent.com/github-production-release-asset/123"))
        self.assertTrue(client_site.url_release_autorisee("https://release-assets.githubusercontent.com/abc"))
        self.assertFalse(client_site.url_release_autorisee("http://github.com/rogueh24/rogueh24-compagnon/releases/download/v0.5.0/a.exe"))
        self.assertFalse(client_site.url_release_autorisee("https://evil.example/Rogueh24-Compagnon.exe"))
        self.assertFalse(client_site.url_release_autorisee("https://github.com/other/repo/releases/download/v1/a.exe"))

    def test_parser_sha256sums(self):
        digest = "a" * 64
        txt = f"deadbeef  autre.txt\n{digest}  Rogueh24-Compagnon.exe\n"
        self.assertEqual(client_site.parser_sha256sums(txt), digest)
        self.assertEqual(client_site.parser_sha256sums(f"{digest} *dist/Rogueh24-Compagnon.exe\n"), digest)
        self.assertEqual(client_site.parser_sha256sums("rien ici"), "")

    def test_telecharger_et_verifier_maj_ok_et_ko(self):
        import hashlib
        from io import BytesIO
        from unittest.mock import patch

        payload = b"MZ-fake-compagnon-binary-v050"
        bon_hash = hashlib.sha256(payload).hexdigest()
        dl = "https://github.com/rogueh24/rogueh24-compagnon/releases/download/v0.5.0/Rogueh24-Compagnon.exe"
        sm = "https://github.com/rogueh24/rogueh24-compagnon/releases/download/v0.5.0/SHA256SUMS.txt"

        class FakeResp(BytesIO):
            def __init__(self, data, final_url):
                super().__init__(data)
                self._final_url = final_url
            def geturl(self):
                return self._final_url
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.close()

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "Rogueh24-Compagnon.exe.new"

            def fake_ok(req, timeout=15, context=None):
                if req.full_url == sm:
                    return FakeResp(f"{bon_hash}  Rogueh24-Compagnon.exe\n".encode("utf-8"), sm)
                return FakeResp(payload, dl)

            with patch.object(client_site, "urlopen", side_effect=fake_ok):
                r = client_site.telecharger_et_verifier_maj(dl, sm, dest)
            self.assertTrue(r["ok"])
            self.assertEqual(r["sha256"], bon_hash)
            self.assertTrue(dest.is_file())

            dest2 = Path(tmp) / "bad.exe.new"
            def fake_ko(req, timeout=15, context=None):
                if req.full_url == sm:
                    return FakeResp(f"{'b' * 64}  Rogueh24-Compagnon.exe\n".encode("utf-8"), sm)
                return FakeResp(payload, dl)

            with patch.object(client_site, "urlopen", side_effect=fake_ko):
                r2 = client_site.telecharger_et_verifier_maj(dl, sm, dest2)
            self.assertFalse(r2["ok"])
            self.assertFalse(dest2.exists())


class TestSyncFileImport(unittest.TestCase):
    def test_sync_additionne_queued_et_garde_le_choix(self):
        from unittest.mock import patch

        reponses = [
            {"ok": True, "updated": 2, "unchanged": 1, "unmatched": [{"title": "A"}] * 97, "queued": 97, "auto_add": "tous"},
            {"ok": True, "updated": 0, "unchanged": 0, "unmatched": [{"title": "B"}] * 5, "queued": 5, "auto_add": "tous"},
        ]
        jeux = [{"title": f"J{i}"} for i in range(105)]
        with patch.object(client_site, "_appel_rest", side_effect=reponses):
            r = client_site.sync_games({"site_url": "https://exemple.fr/"}, jeux)
        self.assertEqual((r["queued"], r["auto_add"], r["unmatched_count"]), (102, "tous", 102))
        self.assertEqual(r["backlog_url"], "https://exemple.fr/backlog/")

        ancien_site = {"ok": True, "updated": 0, "unchanged": 0, "unmatched": [{"title": "A"}]}
        with patch.object(client_site, "_appel_rest", return_value=ancien_site):
            r = client_site.sync_games({}, [{"title": "A"}])
        self.assertIsNone(r["auto_add"])
        self.assertEqual(r["queued"], 0)


class TestEchangeMaj(unittest.TestCase):
    def test_remplacer_exe_ok_et_nettoyage_au_demarrage(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Rogueh24 Compagnon é.exe"
            exe.write_bytes(b"ancien")
            maj.chemin_new(exe).write_bytes(b"neuf")
            self.assertTrue(maj.remplacer_exe(exe, maj.chemin_new(exe))["ok"])
            self.assertEqual(exe.read_bytes(), b"neuf")
            self.assertFalse(maj.chemin_new(exe).exists())
            self.assertTrue(maj.chemin_old(exe).exists())
            maj.chemin_new(exe).write_bytes(b"reste d'un echange rate")
            maj.finir_au_demarrage(exe)
            self.assertFalse(maj.chemin_old(exe).exists())
            self.assertFalse(maj.chemin_new(exe).exists())
            self.assertEqual(exe.read_bytes(), b"neuf")

    def test_remplacer_exe_echec_remet_l_ancien_et_supprime_new(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Rogueh24-Compagnon.exe"
            exe.write_bytes(b"ancien")
            neuf = maj.chemin_new(exe)
            neuf.write_bytes(b"neuf")
            vrai_replace = maj.os.replace

            def replace_bloque(src, dst):
                if Path(src) == neuf:
                    raise PermissionError("bloque")
                return vrai_replace(src, dst)

            with patch.object(maj.os, "replace", side_effect=replace_bloque):
                r = maj.remplacer_exe(exe, neuf, essais=2)
            self.assertFalse(r["ok"])
            self.assertIn("ancienne version reste en place", r["error"])
            self.assertEqual(exe.read_bytes(), b"ancien")
            self.assertFalse(neuf.exists())
            self.assertFalse(maj.chemin_old(exe).exists())

    def test_env_instance_independante(self):
        from unittest.mock import patch

        with patch.dict(maj.os.environ, {"_PYI_APPLICATION_HOME_DIR": "x", "_MEIPASS2": "y"}):
            env = maj.env_instance_independante()
        self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertNotIn("_PYI_APPLICATION_HOME_DIR", env)
        self.assertNotIn("_MEIPASS2", env)

    def test_api_maj_essai_boucle_locale_seulement(self):
        from unittest.mock import patch

        with patch.dict(client_site.os.environ, {"RH24_COMPAGNON_MAJ_API": "http://exemple.com/x"}):
            self.assertFalse(client_site.url_release_autorisee("http://exemple.com/x.exe"))
        with patch.dict(client_site.os.environ, {"RH24_COMPAGNON_MAJ_API": "http://127.0.0.1:9/latest"}):
            self.assertTrue(client_site.url_release_autorisee("http://127.0.0.1:9/x.exe"))
        self.assertFalse(client_site.url_release_autorisee("http://127.0.0.1:9/x.exe"))


class TestBibliothequesCompletes(unittest.TestCase):
    def test_steam_non_installe_depuis_localconfig(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            cfg_dir = racine / "userdata" / "12345" / "config"
            cfg_dir.mkdir(parents=True)
            (racine / "steamapps").mkdir(parents=True)
            (cfg_dir / "localconfig.vdf").write_text(
                '''"UserLocalConfigStore"
{
    "Software"
    {
        "Valve"
        {
            "Steam"
            {
                "apps"
                {
                    "1091500" { "Playtime" "3600" "LastPlayed" "1700000100" }
                    "228980"  { "Playtime" "999" }
                    "570"     { "Playtime" "0" "LastPlayed" "1700000000" }
                }
            }
        }
    }
}
''',
                encoding="utf-8",
            )
            seuls = scanner.scanner_steam(steam_dir=racine, include_uninstalled=False)
            self.assertEqual(seuls, [])
            tous = scanner.scanner_steam(steam_dir=racine, include_uninstalled=True)
            self.assertEqual(len(tous), 1)
            self.assertEqual(tous[0]["store_id"], "1091500")
            self.assertEqual(tous[0]["playtime_minutes"], 3600)
            self.assertFalse(tous[0]["installed"])

    def test_playnite_non_installe(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "g1.json").write_text(
                json.dumps({"Id": "p1", "GameId": "gp1", "Name": "Hades", "IsInstalled": False, "Playtime": 7200}),
                encoding="utf-8",
            )
            (d / "g2.json").write_text(
                json.dumps({"Id": "p2", "GameId": "gp2", "Name": "Balatro", "IsInstalled": True, "Playtime": 1800}),
                encoding="utf-8",
            )
            seuls = scanner.scanner_playnite(dossiers=[d], include_uninstalled=False)
            self.assertEqual([g["title"] for g in seuls], ["Balatro"])
            self.assertTrue(seuls[0]["installed"])
            tous = scanner.scanner_playnite(dossiers=[d], include_uninstalled=True)
            self.assertEqual(len(tous), 2)
            hades = next(g for g in tous if g["title"] == "Hades")
            self.assertFalse(hades["installed"])
            self.assertEqual(hades["playtime_minutes"], 120)

    def test_gog_galaxy_sqlite_et_fusion(self):
        import sqlite3
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "galaxy-2.0.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE LimitedDetails (releaseKey TEXT, title TEXT)")
            conn.execute("CREATE TABLE GameTimes (releaseKey TEXT, timeInMinutes INTEGER)")
            conn.execute("INSERT INTO LimitedDetails VALUES ('gog_1207664643', 'The Witcher 3')")
            conn.execute("INSERT INTO LimitedDetails VALUES ('gog_1446213994', 'Disco Elysium')")
            conn.execute("INSERT INTO LimitedDetails VALUES ('steam_999', 'Ignored Non GOG')")
            conn.execute("INSERT INTO GameTimes VALUES ('gog_1207664643', 4200)")
            conn.execute("INSERT INTO GameTimes VALUES ('gog_1446213994', 900)")
            conn.commit()
            conn.close()

            galaxy = scanner.scanner_galaxy(db_path=db)
            self.assertEqual(len(galaxy), 2)
            self.assertEqual({g["title"]: g["playtime_minutes"] for g in galaxy}, {"The Witcher 3": 4200, "Disco Elysium": 900})

            inst = [{"key": "gog:1207664643", "store": "gog", "store_id": "1207664643", "steam_appid": 0, "title": "The Witcher 3", "install_dir": "C:/Games/W3", "size_bytes": 0, "last_updated": 0, "playtime_minutes": 0, "last_played": 0, "installed": True}]
            with patch.object(scanner, "scanner_steam", return_value=[]), \
                 patch.object(scanner, "scanner_epic", return_value=[]), \
                 patch.object(scanner, "scanner_gog", return_value=inst), \
                 patch.object(scanner, "scanner_galaxy", return_value=galaxy), \
                 patch.object(scanner, "scanner_xbox", return_value=[]), \
                 patch.object(scanner, "scanner_ubisoft", return_value=[]), \
                 patch.object(scanner, "scanner_ea", return_value=[]), \
                 patch.object(scanner, "scanner_playnite", return_value=[]):
                res = scanner.scanner_tout(include_uninstalled=True)
            self.assertEqual(res["total"], 2)
            self.assertEqual(res["installed_count"], 1)
            self.assertEqual(res["uninstalled_count"], 1)
            w3 = next(g for g in res["games"] if g["title"] == "The Witcher 3")
            self.assertTrue(w3["installed"])
            self.assertEqual(w3["playtime_minutes"], 4200)

    def test_gog_galaxy_schema_recent(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "galaxy-2.0.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE LimitedDetails (id INTEGER, productId INTEGER, title TEXT)")
            conn.execute("CREATE TABLE LibraryReleases (id INTEGER, userId INTEGER, releaseKey TEXT)")
            conn.execute("CREATE TABLE GamePieceTypes (id INTEGER, type TEXT)")
            conn.execute("CREATE TABLE GamePieces (releaseKey TEXT, gamePieceTypeId INTEGER, userId INTEGER, value TEXT)")
            conn.execute("CREATE TABLE GameTimes (userId INTEGER, releaseKey TEXT, minutesInGame INTEGER)")
            conn.executemany("INSERT INTO GamePieceTypes VALUES (?, ?)", [(11, "originalTitle"), (13, "title")])
            cles = ["gog_1", "gog_2", "epic_x", "steam_620", "itch_9", "origin_A@subscription"]
            conn.executemany("INSERT INTO LibraryReleases VALUES (?, 1, ?)", list(enumerate(cles)))
            conn.executemany("INSERT INTO GamePieces VALUES (?, ?, 1, ?)", [
                ("gog_1", 11, '{"title":"Hob original"}'), ("gog_1", 13, '{"title":"Hob"}'),
                ("gog_2", 11, '{"title":"Broforce"}'), ("epic_x", 11, '{"title":"Sable"}'),
                ("steam_620", 11, '{"title":"Portal 2"}'), ("itch_9", 11, '{"title":"Bundle"}'),
                ("origin_A@subscription", 11, '{"title":"Pret EA Play"}'),
            ])
            conn.execute("INSERT INTO GameTimes VALUES (1, 'gog_2', 487)")
            conn.commit()
            conn.close()
            galaxy = scanner.scanner_galaxy(db_path=db)
            self.assertEqual(
                {g["title"]: (g["store"], g["playtime_minutes"]) for g in galaxy},
                {"Hob": ("gog", 0), "Broforce": ("gog", 487), "Sable": ("epic", 0), "Portal 2": ("steam", 0)},
            )
            self.assertEqual([g["steam_appid"] for g in galaxy if g["store"] == "steam"], [620])

    def test_epic_lanceur_v2_catalog_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cf = Path(tmp) / "catalog-cache.json"
            cf.write_text(json.dumps({"schemaVersion": 1, "items": {
                "a": {"item": {"id": "a", "title": "Sable", "categories": [{"path": "games"}, {"path": "applications"}]}},
                "b": {"item": {"id": "b", "title": "Un DLC", "categories": [{"path": "addons"}]}},
            }}), encoding="utf-8")
            jeux = scanner.scanner_epic(manifests_dir=Path(tmp) / "absent", include_uninstalled=True, catcache_path=cf)
            self.assertEqual([j["title"] for j in jeux], ["Sable"])
            self.assertFalse(jeux[0]["installed"])

    def test_epic_catcache_non_installe(self):
        import base64

        with tempfile.TemporaryDirectory() as tmp:
            mdir = Path(tmp) / "Manifests"
            mdir.mkdir()
            (mdir / "a.item").write_text(
                json.dumps({"AppName": "inst1", "MainGameAppName": "inst1", "DisplayName": "Alan Wake 2", "InstallLocation": "C:/Epic/AW2"}),
                encoding="utf-8",
            )
            cat = [
                {"id": "inst1", "title": "Alan Wake 2", "categories": [{"path": "games"}]},
                {"id": "lib2", "title": "Control", "categories": [{"path": "games"}]},
                {"id": "dlc1", "title": "Control DLC", "mainGameItem": {"id": "lib2"}, "categories": [{"path": "dlc"}]},
                {"id": "eng1", "title": "Unreal Engine", "categories": [{"path": "engines"}]},
            ]
            cf = Path(tmp) / "catcache.bin"
            cf.write_text(base64.b64encode(json.dumps(cat).encode("utf-8")).decode("ascii"), encoding="ascii")

            jeux = scanner.scanner_epic(manifests_dir=mdir, include_uninstalled=True, catcache_path=cf)
            self.assertEqual(len(jeux), 2)
            ctrl = next(g for g in jeux if g["title"] == "Control")
            self.assertFalse(ctrl["installed"])
            aw2 = next(g for g in jeux if g["title"] == "Alan Wake 2")
            self.assertTrue(aw2["installed"])


class TestJeuxGratuitsV08(unittest.TestCase):
    OFFRES = [
        {"title": "Hadès II", "store": "Epic", "url": "https://a.fr/", "end": 0},
        {"title": "Autre", "store": "Steam", "url": "https://b.fr/", "end": 200},
        {"title": "Fini", "store": "Steam", "url": "https://c.fr/", "end": 50},
    ]

    def test_possede_et_fini(self):
        r = client_site.marquer_possedes(self.OFFRES, [{"title": "HADES II™"}], maintenant=100)
        self.assertEqual([(o["title"], o["owned"]) for o in r], [("Hadès II", True), ("Autre", False)])

    def test_lecture_reseau(self):
        import io
        from unittest.mock import patch
        corps = {"offres": [{"titre": "A", "boutique": "Epic", "lien": "https://a.fr/", "fin": 5}, {"titre": "B", "lien": "javascript:1"}, "x"]}
        with patch.object(client_site, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(corps).encode())):
            self.assertEqual(client_site.charger_gratuits(), [{"title": "A", "store": "Epic", "url": "https://a.fr/", "end": 5}])
        with patch.object(client_site, "urlopen", side_effect=OSError):
            self.assertIsNone(client_site.charger_gratuits())

    def test_panne_garde_ancien_et_pas_de_rafale(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as appdata, patch.dict("os.environ", {"APPDATA": appdata}):
            etat = serveur.EtatCompagnon()
            with patch.object(serveur, "charger_gratuits", return_value=self.OFFRES[:1]) as m:
                etat.actualiser_gratuits()
                etat.actualiser_gratuits()
                self.assertEqual(m.call_count, 1)
            etat.gratuits_lus_a = 0
            with patch.object(serveur, "charger_gratuits", return_value=None):
                etat.actualiser_gratuits()
            self.assertEqual(len(etat.etat_json()["free_games"]), 1)


class TestCarnets(unittest.TestCase):
    JEU = {"key": "steam:391220", "title": "Rise of the Tomb Raider", "store": "steam", "steam_appid": 391220}

    def setUp(self):
        from PIL import Image
        import carnet
        self.carnet, self.tmp = carnet, tempfile.TemporaryDirectory()
        self.c = carnet.Carnets(Path(self.tmp.name) / "carnets")
        self.img = Image.radial_gradient("L").resize((3840, 2160)).convert("RGB")
        self.etat = serveur.EtatCompagnon()
        self.etat.cfg = {**config.DEFAUT_CONFIG, "carnets_ok": True}
        self.g = carnet.Gestion(self.etat, self.c)
        self.etat.carnets = self.g

    def tearDown(self):
        self.tmp.cleanup()

    def test_capture_note_place_et_fichiers(self):
        from PIL import Image
        self.c.ajouter_note(self.JEU, 100, "  La caméra se perd  ")
        c = self.c.ajouter_capture(self.JEU, 90, self.img)
        self.assertEqual((c["minutes"], c["notes"][0]["text"]), (100, "La caméra se perd"))
        f = self.c.fichier(self.JEU["key"], c["captures"][0]["id"])
        with Image.open(f) as i:
            self.assertEqual(i.size, (2560, 1440))
        self.assertGreater(self.c.lister()[0]["octets"], f.stat().st_size)
        self.assertIsNone(self.c.fichier(self.JEU["key"], "../carnet"))
        with self.assertRaises(ValueError):
            self.c.ajouter_note(self.JEU, 1, "  ")

    def test_alerte_vider(self):
        a = self.carnet.a_vider
        self.assertFalse(a({"etat": {"test": "publie", "short": "", "short_suivi": True}}))
        self.assertFalse(a({"etat": {"test": "brouillon", "short": "https://x"}}))
        self.assertTrue(a({"etat": {"test": "publie", "short": "https://x", "short_suivi": True}}))
        self.assertTrue(a({"no_short": True, "etat": {"test": "publie"}}))
        self.assertTrue(a({"etat": {"test": "publie", "short_suivi": False}}))

    def test_vider_corbeille_refusee_ne_perd_rien(self):
        self.c.ajouter_note(self.JEU, 1, "x")
        with mock.patch.object(self.carnet.capture, "vers_corbeille", return_value=False):
            self.assertFalse(self.c.vider(self.JEU["key"]))
        self.assertEqual((len(self.c.lister()), self.c.vides()), (1, []))

    def test_synchro_envoie_ce_qui_manque_et_oublie_les_vides(self):
        ident = self.c.ajouter_capture(self.JEU, 5, self.img)["captures"][0]["id"]
        self.c.noter_vides(["steam:1"])
        etats = {self.JEU["key"]: {"test": "", "short": "", "short_suivi": True, "manque": [ident, "../../secret"]}}
        with mock.patch.object(self.carnet, "envoyer_carnets", return_value={"ok": True, "etats": etats, "studio": "https://rogueh24.fr/wp-admin/x"}) as env, \
                mock.patch.object(self.carnet, "envoyer_capture", return_value={"ok": True}) as cap:
            self.assertTrue(self.g.synchroniser()["ok"])
        self.assertEqual(env.call_args.args[2], ["steam:1"])
        self.assertEqual([x.args[2] for x in cap.call_args_list], [ident])
        self.assertEqual(self.c.vides(), [])
        self.assertTrue(self.g.lien_studio())
        self.g.studio = "https://mechant.fr/wp-admin/x"
        self.assertEqual(self.g.lien_studio(), "")

    def test_mode_automatique(self):
        self.etat.suiveur.active_game, self.etat.suiveur.active_key = self.JEU, self.JEU["key"]
        autre = self.img.rotate(180).crop((0, 0, 1920, 1080))
        with mock.patch.object(self.carnet.capture, "capturer", side_effect=[self.img, self.img, autre, autre]) as cap, \
                mock.patch.object(self.carnet, "regarder_capture", side_effect=[{"ia": True, "garder": True, "note": "Une grotte."}, {"ia": True, "garder": False}, {"ok": False}]):
            self.assertEqual([self.g.regard_auto() for _ in range(4)], ["gardée", "semblable", "écartée", "gardée"])
        self.assertFalse(cap.call_args.kwargs["ramener"])
        c = self.c.lire(self.JEU["key"])
        self.assertEqual((len(c["captures"]), [n["ia"] for n in c["notes"]]), (2, [True]))

    def test_mode_automatique_ne_reste_jamais_vide(self):
        """Nocturnal, 25/12/2026 : deux heures de jeu, aucune capture, et rien ne disait pourquoi."""
        from PIL import Image
        self.etat.suiveur.active_game, self.etat.suiveur.active_key = self.JEU, self.JEU["key"]
        with mock.patch.object(self.carnet.capture, "capturer", return_value=self.img), \
                mock.patch.object(self.carnet, "regarder_capture", return_value={"ia": True, "garder": False, "note": "non"}):
            self.assertEqual([self.g.regard_auto() for _ in range(5)], ["écartée"] * 4 + ["gardée"])
        c = self.c.lire(self.JEU["key"])
        self.assertEqual((len(c["captures"]), c["notes"]), (1, []))
        with mock.patch.object(self.carnet.capture, "capturer", side_effect=self.carnet.capture.ErreurCapture("Le jeu est réduit.")):
            self.g.regard_auto()
        self.assertEqual(self.etat.carnets_json()["regard"]["quoi"], "rien : Le jeu est réduit.")
        vide = self.carnet.capture.image_vide
        sombre = Image.new("RGB", (640, 360), (1, 1, 2))
        sombre.paste((60, 60, 90), (200, 100, 320, 220))
        self.assertFalse(vide(sombre))
        self.assertTrue(vide(Image.new("RGB", (640, 360))))

    def test_questions_a_la_fin_de_la_partie(self):
        cle = self.JEU["key"]
        for i, t in enumerate(("Une grotte", "Un boss", "Un pont")):
            self.c.ajouter_note(self.JEU, 10 * i, t)
        q = [{"q": "Le boss ?", "play": 10}, {"q": "Le pont ?", "play": 20}, {"q": 5}, "x"]
        self.g.fenetre, ouvert = mock.Mock(), []
        self.etat.ouvrir = lambda: ouvert.append(1)
        with mock.patch.object(self.carnet, "envoyer_carnets", return_value={"ok": True, "etats": {}}), \
                mock.patch.object(self.carnet, "demander_questions", return_value={"ok": True, "questions": q}) as dem:
            self.assertEqual([self.g.questionner(cle), self.g.questionner(cle)], [2, 0])  # mêmes questions : pas deux annonces
            self.assertEqual(self.g.fenetre.annoncer.call_count, 1)
            self.g.fenetre.annoncer.call_args.kwargs["clic"]()
            self.assertEqual((ouvert, self.etat.carnets_json()["ouvrir"], self.etat.carnets_json()["ouvrir"]), ([1], cle, ""))
            r = self.etat.action_carnet("repondre", {"key": cle, "q": "Le boss ?", "texte": " Trois essais. "})
            c = r["carnets"][0]
            self.assertEqual((c["questions"], c["notes"][-1]["text"], c["notes"][-1]["play"], c["notes"][-1]["ia"]), ([{"q": "Le pont ?", "play": 20}], "Le boss ? Trois essais.", 10, False))
            self.assertFalse(self.etat.action_carnet("repondre", {"key": cle, "q": "Le boss ?", "texte": "encore"})["ok"])
            self.assertFalse(self.etat.action_carnet("repondre", {"key": cle, "q": "Le pont ?", "texte": "  "})["ok"])
            self.assertEqual((self.g.questionner(cle), len(self.c.lire(cle)["questions"])), (0, 1))  # une question répondue ne revient pas
            dem.return_value = {"ok": False, "status": 404}  # site plus ancien : ce qui est là reste
            self.assertEqual((self.g.questionner(cle), len(self.c.lire(cle)["questions"])), (0, 1))
            self.c.changer(cle, etat={"test": "publie"})
            n = dem.call_count
            self.g.questionner(cle)
            self.assertEqual(dem.call_count, n)

    def test_fin_de_partie_vue_une_fois(self):
        self.g.dernier_droit = self.g.derniere_sync = time.time()
        vus = []
        with mock.patch.object(self.g, "questionner", side_effect=vus.append):
            for jeu in ({"key": "a"}, {"key": "a"}, None, None, {"key": "b"}, {"key": "c"}):
                with mock.patch.object(self.g, "jeu_en_cours", return_value=(jeu, 1) if jeu else None):
                    self.g.tick()
            time.sleep(0.2)
        self.assertEqual(vus, ["a", "b"])

    def test_temps_boutique_pas_compte_deux_fois(self):
        self.assertEqual(config.minutes_jouees({"key": "steam:1", "playtime_minutes": 121}, {"steam:1": 121}), 121)
        self.assertEqual(config.minutes_jouees({"key": "perso:x"}, {"perso:x": 40}), 40)

    def test_sans_droit_rien(self):
        self.etat.cfg["carnets_ok"] = False
        self.assertFalse(self.etat.action_carnet("capture", {})["ok"])
        self.assertEqual(self.etat.carnets_json()["carnets"], [])

    def test_raccourcis(self):
        from fenetre_jeu import lire_raccourci
        self.assertEqual(lire_raccourci("alt+ctrl+c")[2], "Ctrl+Alt+C")
        self.assertEqual(lire_raccourci("F9"), (0, 120, "F9"))
        for mauvais in ("", "a", "Maj+A", "Ctrl+", "Ctrl+Ctrl+A", "Ctrl+Suppr"):
            self.assertIsNone(lire_raccourci(mauvais), mauvais)


class TestCeSoir(unittest.TestCase):
    """« Ce soir » (28/12/2026) : le bon jeu selon le temps, et jamais un programme douteux."""
    T = 1_800_000_000.0

    def _jeu(self, cle, joue=0, il_y_a=0, **plus):
        return {"key": cle, "title": cle, "store": "perso", "installed": True, "playtime_total_minutes": joue,
                "last_played": int(self.T - il_y_a * 86400) if il_y_a else 0, **plus}

    def _cles(self, jeux, infos, temps, **o):
        return [j["key"] for j in soir.proposer(jeux, infos, temps, maintenant=self.T, **o)]

    def test_a_finir_puis_en_cours_puis_court(self):
        jeux = [self._jeu("neuf"), self._jeu("court"), self._jeu("encours", 300, 2), self._jeu("afinir", 300, 40)]
        infos = {"afinir": {"h": 6.5, "s": "playing"}, "court": {"h": 1.5}}
        r = soir.proposer(jeux, infos, 120, maintenant=self.T)
        self.assertEqual(r[0]["key"], "afinir")
        self.assertEqual(r[0]["reason"], "À finir : 2 h")
        self.assertEqual(r[-1]["key"], "neuf")

    def test_ecartes(self):
        jeux = [self._jeu("fini"), self._jeu("lance", playing_now=True), self._jeu("teste", rh24_test={"url": "x"}), self._jeu("bon")]
        self.assertEqual(self._cles(jeux, {"fini": {"s": "done"}}, 60, sans_testes=True), ["bon"])
        self.assertIn("teste", self._cles(jeux, {}, 60))
        self.assertEqual(self._cles([], {}, 60), [])

    def test_long_jeu_recule_sauf_en_soiree(self):
        jeux = [self._jeu("long"), self._jeu("moyen")]
        infos = {"long": {"h": 90, "n": 95}, "moyen": {"h": 12, "n": 85}}
        self.assertEqual(self._cles(jeux, infos, 60)[0], "moyen")
        s = {j["key"]: soir._raison(j, infos[j["key"]], 240, self.T)[0] for j in jeux}
        self.assertEqual(s["long"], s["moyen"])

    def test_raisons_melangees_et_ordre_stable(self):
        jeux = [self._jeu(f"e{i}", 60, 1) for i in range(9)] + [self._jeu(f"n{i}") for i in range(9)]
        r = soir.proposer(jeux, {}, 120, maintenant=self.T)
        self.assertEqual(sum(j["reason"] == "En cours" for j in r[:4]), 2)
        self.assertEqual(len({j["key"] for j in r}), 18)
        self.assertEqual(r, soir.proposer(list(reversed(jeux)), {}, 120, maintenant=self.T))

    def test_non_installes_et_backlog(self):
        etat = serveur.EtatCompagnon.__new__(serveur.EtatCompagnon)
        etat.lock, etat.cfg, etat.soir_infos, etat.soir_lues_a = threading.Lock(), {}, {}, 0.0
        etat.soir_autres, etat.index_tests, etat.jeux = [], {}, []
        etat.enrichir_jeux = lambda: [self._jeu("ici", store_id="ici"), self._jeu("parti", store_id="parti", installed=False)]
        autres = [{"i": 7, "t": "Sur console", "s": "todo"}, {"i": 8, "t": "ICI", "s": "todo"}]
        with patch.object(serveur, "infos_soir", return_value=({}, autres)):
            r = {j["key"]: j["installed"] for j in etat.soir(120)["games"]}
            self.assertEqual(r, {"ici": True, "parti": False, "backlog:7": False})
            self.assertEqual([j["key"] for j in etat.soir(120, True)["games"]], ["ici"])
        with patch("soir.webbrowser.open") as ouvre:
            self.assertEqual(etat.lancer_jeu("backlog:7")["opened"], "backlog")
            self.assertFalse(etat.lancer_jeu("backlog:99")["ok"])
            ouvre.assert_called_once_with("https://rogueh24.fr/backlog/")
        self.assertEqual(soir.lancer({"store": "epic", "title": "x", "installed": False})["opened"], "none")

    def test_jaquette_igdb_seulement(self):
        r = soir.proposer([self._jeu("a")], {"a": {"c": "https://ailleurs.test/x.jpg"}}, 60, maintenant=self.T)
        self.assertEqual(r[0]["cover"], "")

    def test_programme_sans_doute_sinon_dossier(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "Hollow Knight"
            (d / "bin").mkdir(parents=True)
            (d / "unins000.exe").touch()
            (d / "bin" / "outil.exe").touch()
            self.assertEqual(soir.trouver_exe(d, "Hollow Knight").name, "outil.exe")
            (d / "hollow_knight.exe").touch()
            (d / "config.exe").touch()
            self.assertEqual(soir.trouver_exe(d, "Hollow Knight").name, "hollow_knight.exe")
            (d / "hollow_knight.exe").unlink()
            (d / "autre.exe").touch()
            self.assertIsNone(soir.trouver_exe(d, "Hollow Knight"))
            with patch("soir.os.startfile", create=True) as ouvre:
                self.assertEqual(soir.lancer({"store": "perso", "title": "Hollow Knight", "install_dir": str(d)})["opened"], "folder")
                ouvre.assert_called_once_with(str(d))
                soir.lancer({"store": "steam", "steam_appid": 620, "title": "Portal 2"})
                ouvre.assert_called_with("steam://rungameid/620")
            self.assertFalse(soir.lancer({"store": "perso", "title": "x", "install_dir": str(d / "absent")})["ok"])

    def test_site_muet_le_choix_reste(self):
        etat = serveur.EtatCompagnon.__new__(serveur.EtatCompagnon)
        etat.lock, etat.cfg, etat.soir_infos, etat.soir_lues_a = threading.Lock(), {}, {}, 0.0
        etat.soir_autres, etat.index_tests = [], {}
        etat.enrichir_jeux = lambda: [self._jeu("a", store_id="a")]
        with patch.object(serveur, "infos_soir", return_value=None) as lit:
            self.assertEqual([j["key"] for j in etat.soir(120)["games"]], ["a"])
            etat.soir(60)
            lit.assert_called_once()
        etat.jeux = []
        self.assertFalse(etat.lancer_jeu("perso:absent")["ok"])


if __name__ == "__main__":
    unittest.main()


class TestBlocObsCache(unittest.TestCase):
    """Le bloc OBS n'apparaît que pour qui s'en sert (pont allumé ou dock qui répond)."""

    def _etat(self, obs_bridge: bool):
        etat = serveur.EtatCompagnon()
        etat.cfg = {**config.DEFAUT_CONFIG, "obs_bridge": obs_bridge}
        return etat

    def test_sans_dock_bloc_cache(self):
        from unittest.mock import patch
        etat = self._etat(False)
        with patch.object(serveur, "dock_repond", return_value=False):
            etat.sonder_dock_obs()
        self.assertFalse(etat.etat_json()["obs_visible"])

    def test_pont_allume_ou_dock_present_bloc_visible(self):
        from unittest.mock import patch
        self.assertTrue(self._etat(True).etat_json()["obs_visible"])
        etat = self._etat(False)
        with patch.object(serveur, "dock_repond", return_value=True):
            etat.sonder_dock_obs()
        self.assertTrue(etat.etat_json()["obs_visible"])

    def test_html_cache_par_defaut(self):
        html = (serveur.dossier_ressources() / "ui" / "index.html").read_text(encoding="utf-8")
        for marque in ('id="obs-bloc" hidden', 'id="btn-obs-test" class="btn btn-sec" hidden',
                       'id="info-obs-row" hidden', 'id="aide-obs" hidden'):
            self.assertIn(marque, html)

    def test_sonde_refuse_url_distante(self):
        self.assertFalse(pont_obs.dock_repond("http://example.com:8771"))


class TestConsole(unittest.TestCase):
    """La Switch passe par la carte de capture : le jeu et les images viennent d'OBS, par le dock."""

    def test_du_dock_au_carnet(self):
        import io
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from unittest import mock
        from PIL import Image
        import capture
        import serveur
        from detecteur import SuiveurSession
        from pont_obs import image_de_la_carte, jeu_de_la_carte
        tampon = io.BytesIO()
        Image.effect_noise((640, 360), 90).convert("RGB").save(tampon, "PNG")
        dit = {"jeu": "Pokémon Écarlate"}

        class Dock(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _rend(self, corps):
                self.send_response(200); self.end_headers(); self.wfile.write(corps)
            def do_GET(self): self._rend(json.dumps(dit).encode())
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"])); self._rend(tampon.getvalue())
        srv = HTTPServer(("127.0.0.1", 0), Dock)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}"
        try:
            jeu = jeu_de_la_carte(url)
            self.assertEqual((jeu["key"], jeu["store"], jeu["title"]), ("console:pokemon-ecarlate", "console", "Pokémon Écarlate"))
            self.assertEqual(capture.capturer(jeu, ramener=False).size, (640, 360))
            self.assertIsNone(jeu_de_la_carte("http://exemple.fr"))
            self.assertEqual(image_de_la_carte("http://exemple.fr"), b"")
            dit["jeu"] = ""
            self.assertIsNone(jeu_de_la_carte(url))
        finally:
            srv.shutdown(); srv.server_close()
        # Un jeu du PC passe avant la console ; le jeu de console ne repart pas vers le dock.
        s = SuiveurSession(); pc = [{"key": "steam:1", "title": "PC", "install_dir": r"C:\Jeux\PC"}]
        actif, _ = s.mettre_a_jour(pc, [], 1000, console=jeu)
        self.assertEqual(actif["key"], jeu["key"])
        actif, finie = s.mettre_a_jour(pc, [r"C:\Jeux\PC\pc.exe"], 1600, console=jeu)
        self.assertEqual((actif["key"], finie["title"], finie["minutes"]), ("steam:1", "Pokémon Écarlate", 10))
        e = serveur.EtatCompagnon.__new__(serveur.EtatCompagnon)
        e.lock = threading.RLock(); e.cfg = {"obs_bridge": True}; e.jeux = []; e.suiveur = SuiveurSession(); e.obs_dernier_titre = None
        e.obs_dock_present = True; e.console = None; e.console_vue_a = e.console_essai_a = 0.0
        with mock.patch.object(serveur, "lister_processus_windows", return_value=[]), mock.patch.object(e, "relire_si_besoin"), \
             mock.patch.object(serveur, "jeu_de_la_carte", return_value=jeu) as lu, mock.patch.object(serveur, "mettre_a_jour_jeu_obs") as envoi:
            e.tick_detection(); e.tick_detection()
            self.assertEqual((e.suiveur.active_key, lu.call_count, envoi.call_count), (jeu["key"], 1, 0))
            lu.return_value = None; e.console_essai_a = 0; e.tick_detection()
            self.assertEqual(e.suiveur.active_key, jeu["key"])          # une réponse manquée ne coupe pas
            e.console_essai_a = 0; e.console_vue_a -= 60; e.tick_detection()
            self.assertIsNone(e.suiveur.active_key)


class TestObsRendLaMain(unittest.TestCase):
    """Live du 21/12/2026 : Wallpaper Engine pris pour le jeu, et titre resté sur le stream."""

    def test_wallpaper_engine_n_est_pas_un_jeu(self):
        self.assertTrue(scanner._est_outil_steam("431960", "Wallpaper Engine"))

    def test_retrait_de_la_cle_jeu(self):
        from io import BytesIO
        from unittest.mock import MagicMock, patch
        envoye = {}

        def faux_urlopen(req, timeout=0, context=None):
            rep = MagicMock(status=200)
            if req.data is None:
                rep.read.return_value = b'window.RH24_DOCK = {"jeu": "Wallpaper Engine", "theme": "nuit"};'
            else:
                envoye.update(json.loads(req.data))
            rep.__enter__.return_value = rep
            return rep

        with patch.object(pont_obs, "urlopen", faux_urlopen):
            res = pont_obs.mettre_a_jour_jeu_obs("http://127.0.0.1:8771", None)
        self.assertTrue(res["ok"])
        self.assertEqual(envoye, {"theme": "nuit"})

    def test_jeu_ferme_puis_quitter_rend_la_main(self):
        from unittest.mock import patch
        etat = serveur.EtatCompagnon()
        etat.cfg = {**config.DEFAUT_CONFIG, "obs_bridge": True}
        appels = []
        actif = {"title": "Valor Mortis"}
        with patch.object(serveur, "mettre_a_jour_jeu_obs", lambda url, t: appels.append(t) or {"ok": True}), \
             patch.object(etat.suiveur, "mettre_a_jour", lambda jeux, chemins=None, console=None: (actif["title"] and {"title": actif["title"]}, None)):
            etat.tick_detection()
            actif["title"] = None
            etat.tick_detection()
            etat.tick_detection()
            self.assertEqual(appels, ["Valor Mortis", None])
            actif["title"] = "Valor Mortis"
            etat.tick_detection()
            etat.rendre_main_obs()
            etat.rendre_main_obs()
            self.assertEqual(appels, ["Valor Mortis", None, "Valor Mortis", None])


class TestDossiersPersoV07(unittest.TestCase):
    """Jeux installés à la main (ex. C:\\Games) : un sous-dossier avec un .exe = un jeu « Perso »."""

    def _arbo(self, racine: Path):
        for chemin in ("Valor.Mortis.v1.2-GOG/bin/Game.exe", "Hades II [Deluxe]/Hades2.exe",
                       "Hades II [Deluxe]/unins000.exe", "Sauvegardes/notes.txt", "Setups/setup.exe"):
            f = racine / chemin
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"")

    def test_nettoyage_des_noms(self):
        n = scanner.nettoyer_nom_dossier
        self.assertEqual(n("Valor.Mortis.v1.2-GOG"), "Valor Mortis")
        self.assertEqual(n("Hades II [Deluxe]"), "Hades II")
        self.assertEqual(n("Cyberpunk.2077.v2.12.GOG"), "Cyberpunk 2077")
        self.assertEqual(n("Half-Life 2"), "Half-Life 2")
        self.assertEqual(n("S.T.A.L.K.E.R. 2"), "STALKER 2")

    def test_sous_dossiers_sans_exe_ignores(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._arbo(Path(tmp))
            jeux = scanner.scanner_dossiers_perso([tmp])
        self.assertEqual(sorted(j["title"] for j in jeux), ["Hades II", "Valor Mortis"])
        self.assertTrue(all(j["store"] == "perso" and j["key"].startswith("perso:") for j in jeux))

    def test_dossier_d_un_seul_jeu_et_renommage(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._arbo(Path(tmp))
            seul = Path(tmp) / "Hades II [Deluxe]"
            (jeu,) = scanner.scanner_dossiers_perso([str(seul)])
            (renomme,) = scanner.scanner_dossiers_perso([str(seul)], {jeu["key"]: "Hades 2"})
        self.assertEqual(jeu["title"], "Hades II")
        self.assertEqual(renomme["title"], "Hades 2")

    def test_rien_ne_change_sans_dossier(self):
        self.assertEqual(scanner.scanner_dossiers_perso([]), [])
        self.assertEqual(config.DEFAUT_CONFIG["dossiers_jeux"], [])

    def test_jeu_perso_detecte_en_cours(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._arbo(Path(tmp))
            jeux = scanner.scanner_dossiers_perso([tmp])
            exe = str(Path(tmp) / "Valor.Mortis.v1.2-GOG" / "bin" / "Game.exe")
            res = detecteur.identifier_jeu_actif([exe], jeux)
        self.assertEqual(res["game"]["title"], "Valor Mortis")

    def test_jeu_installe_apres_le_demarrage_detecte_seul(self):
        """24/12/2026 : il fallait relancer un scan à la main après chaque installation."""
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as appdata:
            bureau, exe = r"C:\Windows\explorer.exe", str(Path(tmp) / "Nouveau Jeu" / "Game.exe")
            procs, scans, heure = [bureau], [], [1000.0]
            def faux_scan(**k):
                scans.append(1)
                jeux = scanner.scanner_dossiers_perso([tmp])
                return {"games": jeux, "counts": {}}
            with patch.dict("os.environ", {"APPDATA": appdata}), patch.object(serveur, "charger_index_tests", lambda *a, **k: {}), \
                 patch.object(serveur, "scanner_tout", faux_scan), patch.object(serveur, "lister_processus_windows", lambda: list(procs)), \
                 patch.object(serveur, "mettre_a_jour_jeu_obs", lambda *a: {}), patch.object(serveur.time, "time", lambda: heure[0]):
                etat = serveur.EtatCompagnon()
                etat.cfg = {**config.DEFAUT_CONFIG, "obs_bridge": False, "auto_sync": False}
                etat.scanner()
                def tour(secondes):
                    heure[0] += secondes
                    etat.tick_detection()
                    return len(scans)
                self.assertEqual([tour(5), tour(5), tour(5)], [1, 1, 1])  # rien de neuf : pas de scan
                Path(exe).parent.mkdir()
                Path(exe).write_bytes(b"MZ")
                procs.append(exe)
                self.assertEqual(tour(5), 2)
                self.assertEqual(etat.suiveur.active_game["title"], "Nouveau Jeu")
                procs.append(r"D:\Outil\outil.exe")
                self.assertEqual(tour(400), 2)  # en pleine partie : jamais de scan
                procs.remove(exe)
                self.assertEqual([tour(5), tour(5)], [2, 3])  # partie finie : le scan en attente part
                self.assertEqual([tour(200), tour(101)], [3, 4])  # et toutes les 5 min
                with patch.object(serveur, "scanner_tout", side_effect=OSError):
                    procs.append(exe)
                    tour(400)
                self.assertEqual(etat.suiveur.active_game["title"], "Nouveau Jeu")  # scan raté : la détection continue

    def test_deux_copies_du_meme_jeu_restent_detectees(self):
        a = {"key": "perso:a", "store": "perso", "store_id": "a", "title": "Valor Mortis", "install_dir": r"C:\Games\Valor Mortis"}
        b = {"key": "perso:b", "store": "perso", "store_id": "b", "title": "Valor Mortis", "install_dir": r"C:\Games\Valor Mortis [v1.2]"}
        scanner._fusionner_doublon(a, b)
        res = detecteur.identifier_jeu_actif([r"C:\Games\Valor Mortis [v1.2]\VM.exe"], [a])
        self.assertEqual(res["game"]["key"], "perso:a")

    def test_api_ajout_renommage_retrait(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as appdata:
            self._arbo(Path(tmp))
            with patch.dict("os.environ", {"APPDATA": appdata}), \
                 patch.object(serveur, "charger_index_tests", lambda *a, **k: {}):
                etat = serveur.EtatCompagnon()
                etat.cfg = dict(config.DEFAUT_CONFIG)
                etat.choisir_dossier = lambda: tmp
                res = etat.ajouter_dossier_jeux()
                self.assertEqual(res["counts"]["perso"], 2)
                self.assertEqual(res["config"]["dossiers_jeux"], [str(Path(tmp))])
                cle = next(j["key"] for j in res["games"] if j["store"] == "perso" and j["title"] == "Hades II")
                res = etat.renommer_jeu_perso(cle, "Hades 2")
                self.assertIn("Hades 2", [j["title"] for j in res["games"]])
                self.assertFalse(etat.renommer_jeu_perso("steam:1", "X")["ok"])
                etat.choisir_dossier = lambda: ""
                self.assertFalse(etat.ajouter_dossier_jeux()["ok"])
                res = etat.retirer_dossier_jeux(str(Path(tmp)))
                self.assertEqual(res["counts"]["perso"], 0)


class TestRenommageDeuxCopies(unittest.TestCase):
    def test_renommer_garde_les_copies_ensemble(self):
        with tempfile.TemporaryDirectory() as tmp:
            for d in ("Valor Mortis", "Valor Mortis [Deluxe]"):
                (Path(tmp) / d).mkdir()
                (Path(tmp) / d / "VM.exe").write_bytes(b"")
            jeux = scanner.scanner_dossiers_perso([tmp])
            self.assertEqual({j["key"] for j in jeux}, {"perso:valor-mortis"})
            res = scanner.scanner_tout(False, [tmp], {"perso:valor-mortis": "Valor Mortis (essai)"})
            perso = [j for j in res["games"] if j["store"] == "perso"]
        self.assertEqual(len(perso), 1)
        self.assertEqual(perso[0]["title"], "Valor Mortis (essai)")
        self.assertEqual(len(perso[0]["extra_dirs"]), 1)

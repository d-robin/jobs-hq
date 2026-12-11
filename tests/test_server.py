import json
import os
import unittest

from tests.harness import ROOT, Server


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server()
        cls.hdr = {"Host": f"127.0.0.1:{cls.s.port}"}

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()


class TestConfig(ServerCase):
    def test_shape_and_app_name(self):
        code, c = self.s.req("GET", "/api/config")
        self.assertEqual(code, 200)
        for k in ("app", "features", "settings", "export_url", "tour_version"):
            self.assertIn(k, c)
        with open(os.path.join(ROOT, "app.json"), encoding="utf-8") as f:
            self.assertEqual(c["app"]["name"], json.load(f)["name"])
        self.assertNotIn("features", c["app"])
        for k in ("linkedin_fetch", "autofill", "imap_sweep"):
            self.assertFalse(c["features"][k]["enabled"])


class TestGates(ServerCase):
    def test_profile_disabled(self):
        self.assertEqual(self.s.req("GET", "/api/profile")[0], 403)

    def test_sweep_disabled(self):
        self.assertEqual(self.s.req("POST", "/api/sweep/run", {})[0], 403)

    def test_fetch_disabled(self):
        self.assertEqual(self.s.req("POST", "/api/posting/123/fetch", {})[0], 403)


class TestConsent(ServerCase):
    def test_consent_flow(self):
        code, _ = self.s.req("POST", "/api/settings", {"feature": "linkedin_fetch", "enabled": True})
        self.assertEqual(code, 400)
        code, _ = self.s.req("POST", "/api/settings", {"feature": "linkedin_fetch", "enabled": True, "consent_version": 99})
        self.assertEqual(code, 400)
        code, _ = self.s.req("POST", "/api/settings", {"feature": "linkedin_fetch", "enabled": True, "consent_version": 1})
        self.assertEqual(code, 200)
        c = self.s.req("GET", "/api/config")[1]
        self.assertTrue(c["features"]["linkedin_fetch"]["enabled"])
        self.assertEqual([x["feature"] for x in c["settings"]["consents"]], ["linkedin_fetch"])
        code, _ = self.s.req("POST", "/api/settings", {"feature": "linkedin_fetch", "enabled": False})
        self.assertEqual(code, 200)
        self.assertFalse(self.s.req("GET", "/api/config")[1]["features"]["linkedin_fetch"]["enabled"])


class TestGuards(ServerCase):
    def test_foreign_host(self):
        self.assertEqual(self.s.req("GET", "/api/config", headers={"Host": "evil.example.com"})[0], 403)
        self.assertEqual(self.s.req("POST", "/api/suggest", {"role": "x"}, {"Host": "evil.example.com"})[0], 403)

    def test_cross_site_origin(self):
        h = dict(self.hdr, Origin="https://evil.example.com")
        self.assertEqual(self.s.req("POST", "/api/suggest", {"role": "x"}, h)[0], 403)
        h = dict(self.hdr, Origin="null")
        self.assertEqual(self.s.req("POST", "/api/suggest", {"role": "x"}, h)[0], 403)

    def test_same_origin_ok(self):
        h = dict(self.hdr, Origin=f"http://127.0.0.1:{self.s.port}")
        self.assertEqual(self.s.req("POST", "/api/suggest", {"role": "x"}, h)[0], 200)

    def test_allowed_hosts_env(self):
        s2 = Server({"HQ_ALLOWED_HOSTS": "jobs.example.com"})
        try:
            self.assertEqual(s2.req("GET", "/api/config", headers={"Host": "jobs.example.com"})[0], 200)
            self.assertEqual(s2.req("GET", "/api/config", headers={"Host": "other.example.com"})[0], 403)
        finally:
            s2.stop()


class TestFiles(ServerCase):
    def test_traversal(self):
        for path in ("/files/../applications.json", "/files/resumes/../applications.json",
                     "/files/%2e%2e/applications.json", "/files/resumes/%2e%2e/applications.json",
                     "/files/resumes/..%2fapplications.json", "/files/resumes\\..\\applications.json",
                     "/files/resumes/..%5capplications.json", "/files/secrets/imap_password",
                     "/files/settings.json"):
            self.assertEqual(self.s.raw("GET " + path), 404, path)

    def test_serves_real_file(self):
        with open(os.path.join(self.s.data, "resumes", "r.txt"), "w") as f:
            f.write("hello")
        code, body = self.s.req("GET", "/files/resumes/r.txt")
        self.assertEqual((code, body), (200, "hello"))


class TestOverlay(unittest.TestCase):
    def test_private_content_overrides(self):
        s = Server()
        try:
            self.assertNotEqual(s.req("GET", "/prep.json")[1], {"private": True})
            with open(os.path.join(s.data, "content", "prep.json"), "w") as f:
                json.dump({"private": True}, f)
            self.assertEqual(s.req("GET", "/prep.json")[1], {"private": True})
            self.assertEqual(s.req("GET", "/glossary.json")[0], 200)  # untouched file falls back to the bundled one
        finally:
            s.stop()


class TestDemoAndImport(ServerCase):
    def test_fresh_install_is_empty(self):
        code, st = self.s.req("GET", "/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(st.get("applications"), [])
        with open(os.path.join(self.s.data, "profile.json"), encoding="utf-8") as f:
            pr = json.load(f)
        self.assertEqual((pr["name"], pr["email"], pr["resume_variants"], pr["target_roles"]), ("", "", [], []))

    def test_demo_round_trip(self):
        s = Server()
        try:
            self.assertEqual(s.req("POST", "/api/demo/load", {})[0], 200)
            apps = s.req("GET", "/api/state")[1]["applications"]
            self.assertGreaterEqual(len(apps), 5)
            self.assertTrue(all(a.get("demo") for a in apps))
            self.assertIn("Northwind Labs", {a.get("company") for a in apps})
            self.assertTrue(s.req("GET", "/api/setup")[1]["demo"])
            self.assertEqual(s.req("POST", "/api/demo/remove", {})[0], 200)
            self.assertEqual(s.req("GET", "/api/state")[1]["applications"], [])
            self.assertFalse(s.req("GET", "/api/setup")[1]["demo"])
            with open(os.path.join(s.data, "profile.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["name"], "")
        finally:
            s.stop()

    def test_import_parse(self):
        text = ("company,role,status\n"
                "Acme Corp,Staff Engineer,Applied\n"
                "Globex,Data Architect,Interview\n")
        code, r = self.s.req("POST", "/api/import/parse", {"text": text})
        self.assertEqual(code, 200)
        rows = r["rows"]
        self.assertEqual(rows[0]["company"], "Acme Corp")
        self.assertEqual(rows[0]["role"], "Staff Engineer")
        self.assertEqual(rows[1]["company"], "Globex")
        self.assertEqual(len(rows), 2)
        code, r = self.s.req("POST", "/api/import/parse", {"text": "Senior Engineer at Initech"})
        row = r["rows"][0]
        self.assertEqual(row["company"], "Initech")
        self.assertEqual(row["role"], "Senior Engineer")
        self.assertEqual(row["status"], "Applied")


if __name__ == "__main__":
    unittest.main()

import io
import json
import os
import tempfile
import unittest
import zipfile
import http.client

from tests.harness import Server
from tests.test_kits import CAREER

COACH = {"schema_version": 1, "for": "Refresh SQL", "lesson": [["Joins", "Inner joins keep matching rows."], ["Indexes", "Indexes speed up reads."]],
         "questions": [{"q": "What does an index do?", "o": ["Speeds reads", "Deletes rows"], "a": [0], "x": "Reads.", "lv": 1}],
         "sources": [{"title": "Docs", "url": "https://example.com/sql"}]}


class CoachBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pd = tempfile.mkdtemp()
        cls.s = Server({"HQ_PROMPTS_DIR": cls.pd})
        cls.s.req("POST", "/api/setup/targets", {"target_roles": [
            {"title": "Senior Data Engineer", "keywords": ["Python", "Kubernetes", "Terraform"]}, {"title": "Analytics Lead"}]})
        cls.s.req("POST", "/api/setup/career", {"career": CAREER, "save": True})
        cls.s.req("POST", "/api/applications", {"company": "Z", "role": "Platform Engineer Kubernetes", "status": "To apply"})

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()


class TestCoaching(CoachBase):
    def test_a_suggestions(self):
        code, r = self.s.req("GET", "/api/coaching")
        self.assertEqual(code, 200)
        self.assertEqual(r["items"], [])
        by = {s["id"]: s for s in r["suggestions"]}
        self.assertEqual((by["role-r1"]["kind"], by["role-r1"]["target"]), ("role", "Senior Data Engineer"))
        self.assertIn("role-r2", by)
        self.assertIn("gap-kubernetes", by)
        self.assertIn("gap-terraform", by)
        self.assertNotIn("gap-python", by)  # Python is in the achievements and skills
        self.assertLessEqual(len([s for s in by.values() if s["kind"] == "gap"]), 8)

    def test_b_prompt(self):
        q = "/api/coaching/prompt?kind=role&target=Senior%20Data%20Engineer"
        self.assertEqual(self.s.req("GET", q)[0], 503)
        with open(os.path.join(self.pd, "coaching.v1.md"), "w") as f:
            f.write("{{KIND}}|{{TARGET}}|{{CAREER_SUMMARY}}|{{SCHEMA}}")
        code, r = self.s.req("GET", q)
        self.assertEqual(code, 200)
        self.assertIn("role|Senior Data Engineer|Titles: Data Engineer", r["prompt"])
        self.assertNotIn("Jane", r["prompt"])
        self.assertEqual(self.s.req("GET", "/api/coaching/prompt?kind=x&target=y")[0], 400)

    def test_c_save_validation_and_prep(self):
        bad = dict(COACH, lesson=[["only one", "x"]])
        r = self.s.req("POST", "/api/coaching", {"kind": "role", "target": "Senior Data Engineer", "content": bad, "save": True})[1]
        self.assertTrue(r["errors"] and "item" not in r)
        self.assertIn("AI-written study material: check facts before relying on it.", r["warnings"])
        r = self.s.req("POST", "/api/coaching", {"kind": "gap", "target": "x", "content": dict(COACH, sources=[{"title": "t", "url": "javascript:1"}]), "save": True})[1]
        self.assertTrue(r["errors"])
        r = self.s.req("POST", "/api/coaching", {"kind": "role", "target": "Senior Data Engineer", "content": dict(COACH, questions=[{"q": "q", "o": ["a", "b"], "a": [5]}]), "save": True})[1]
        self.assertTrue(r["errors"])
        r = self.s.req("POST", "/api/coaching", {"kind": "role", "target": "Senior Data Engineer", "content": COACH, "save": False})[1]
        self.assertEqual((r["errors"], "item" in r), ([], False))
        r = self.s.req("POST", "/api/coaching", {"kind": "role", "target": "Senior Data Engineer", "content": COACH, "save": True})[1]
        it = r["item"]
        self.assertEqual((it["id"], it["name"], it["generated_by"], len(it["career_hash"])), ("role-r1", "Refresher: Senior Data Engineer", "paste", 12))
        lst = self.s.req("GET", "/api/coaching")[1]
        self.assertEqual([(i["id"], i["status"], i["stale"]) for i in lst["items"]], [("role-r1", "built", False)])
        self.assertNotIn("role-r1", [x["id"] for x in lst["suggestions"]])
        prep = self.s.req("GET", "/api/prep")[1]
        t = next(t for t in prep["tracks"] if t["id"] == "role-r1")
        self.assertEqual((t["name"], t["lesson"][0], len(t["questions"])), ("Refresher: Senior Data Engineer", ["Joins", "Inner joins keep matching rows."], 1))
        self.assertTrue(set(["id", "name", "icon", "for", "lesson", "questions"]) <= set(t))
        self.assertEqual(self.s.req("DELETE", "/api/coaching/role-r1")[1], {"ok": True})
        self.assertEqual(self.s.req("DELETE", "/api/coaching/role-r1")[0], 404)
        self.assertNotIn("role-r1", [t["id"] for t in self.s.req("GET", "/api/prep")[1]["tracks"]])

    def test_d_generic(self):
        bank = self.s.req("GET", "/api/prep")[1]["tracks"]
        word = bank[0]["name"].split()[0]
        code, r = self.s.req("POST", "/api/coaching/generic", {"kind": "gap", "target": word})
        if code == 200:
            it = r["item"]
            self.assertTrue(it["links"] and it["generated_by"] == "generic" and "lesson" not in it)
            lst = self.s.req("GET", "/api/coaching")[1]["items"]
            self.assertEqual(next(i for i in lst if i["id"] == it["id"])["status"], "generic")
            self.assertNotIn(it["id"], [t["id"] for t in self.s.req("GET", "/api/prep")[1]["tracks"]])
        code, r = self.s.req("POST", "/api/coaching/generic", {"kind": "gap", "target": "Zzqxv"})
        self.assertEqual(code, 404)
        code, r = self.s.req("POST", "/api/coaching/generic", {"kind": "role", "target": "LLM"})
        self.assertEqual(code, 200)
        self.assertIn("llm", r["item"]["links"])


class TestRealPrompt(unittest.TestCase):
    def test_real_prompt_when_present(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.exists(os.path.join(root, "prompts", "coaching.v1.md")):
            self.skipTest("prompts/coaching.v1.md not written yet")
        s = Server()
        try:
            code, r = s.req("GET", "/api/coaching/prompt?kind=role&target=Data%20Engineer")
            self.assertEqual(code, 200)
            self.assertNotIn("{{", r["prompt"])
        finally:
            s.stop()


class TestBackup(CoachBase):
    def test_backup_zip(self):
        os.makedirs(os.path.join(self.s.data, "secrets"), exist_ok=True)
        os.makedirs(os.path.join(self.s.data, "fonts"), exist_ok=True)
        for rel, data in (("secrets/imap_password", "hunter2"), ("fonts/a.woff2", "x"), ("stray.json.tmp", "t"), ("notes.txt", "keep")):
            with open(os.path.join(self.s.data, rel), "w") as f:
                f.write(data)
        c = http.client.HTTPConnection("127.0.0.1", self.s.port, timeout=10)
        c.request("GET", "/api/backup")
        r = c.getresponse()
        raw = r.read()
        self.assertEqual(r.status, 200)
        self.assertRegex(r.getheader("Content-Disposition"), r'attachment; filename="HQ-backup-\d{4}-\d\d-\d\d\.zip"')
        names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        self.assertIn("applications.json", names)
        self.assertIn("notes.txt", names)
        self.assertIn("career.json", names)
        for n in names:
            self.assertFalse(n.startswith(("secrets/", "fonts/", ".backups/")) or n.endswith(".tmp"), n)


if __name__ == "__main__":
    unittest.main()

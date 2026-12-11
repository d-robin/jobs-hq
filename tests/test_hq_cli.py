"""tools/hq.py, the command line that AI agents use to set Jobs HQ up."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from tests.harness import ROOT, Server

RESUME = "Jane Doe\nSenior Engineer at Acme (2020 - Present)\n- Cut costs by 30% by moving jobs to spot instances\n- Led a team of 5"
CAREER = {"roles": [{"id": "role-1", "company": "Acme", "title": "Senior Engineer", "start": "2020", "end": "Present",
                     "achievements": [{"id": "a-1-1", "text": "Cut costs by 30% by moving jobs to spot instances",
                                       "source": {"file": "jane.txt", "line": 3}, "verbatim": True, "flags": []}]}],
          "education": [], "certifications": [], "skills": ["AWS"], "gaps": [], "contact": {"name": "Jane Doe"}}


class HQCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server()
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def hq(self, *args, stdin=None):
        env = dict(os.environ, HQ_URL=f"http://127.0.0.1:{self.s.port}")
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "hq.py"), *args], input=stdin, env=env,
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr

    def file(self, name, content):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))
        return p

    def test_setup_flow(self):
        rc, out, _ = self.hq("doctor")
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["server_up"])
        rc, out, _ = self.hq("upload", self.file("jane.txt", RESUME))
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out)[0]["name"], "jane.txt")
        rc, out, _ = self.hq("text", "jane.txt")
        self.assertIn("3| - Cut costs by 30%", out)
        rc, out, _ = self.hq("settext", "jane.txt", "-", stdin=RESUME + "\n")
        self.assertEqual(rc, 0, out)
        rc, out, _ = self.hq("targets", "-", stdin='[{"title":"Staff Engineer","keywords":["Kubernetes"]}]')
        self.assertEqual(json.loads(out)["target_roles"][0]["id"], "r1")
        # consent must come from the user: refused without the explicit flag
        rc, _, err = self.hq("ack")
        self.assertEqual(rc, 1)
        self.assertIn("explicit yes", err)
        self.assertEqual(self.hq("ack", "--user-agreed")[0], 0)
        rc, out, _ = self.hq("prompt", "profile")
        self.assertIn("=== FILE: jane.txt ===", out)
        self.assertNotIn("{{", out)
        bad = json.loads(json.dumps(CAREER))
        bad["roles"][0]["achievements"][0]["source"]["line"] = 99  # no such line: a hard error
        rc, out, _ = self.hq("career", self.file("bad.json", bad), "--save")
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(out)["saved"])
        rc, out, _ = self.hq("career", self.file("career.json", CAREER), "--save")
        self.assertEqual(rc, 0, out)
        self.assertTrue(json.loads(out)["saved"])
        rc, out, _ = self.hq("coaching", "suggestions")
        self.assertIn("gap-kubernetes", [x["id"] for x in json.loads(out)["suggestions"]])
        v = {"name": "Staff Engineer resume", "markdown": "# Jane Doe", "source_achievement_ids": ["a-1-1"]}
        rc, out, _ = self.hq("variant", self.file("v.json", dict(v, source_achievement_ids=["a-9-9"])), "--role", "r1", "--save")
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(out)["saved"])
        rc, out, _ = self.hq("variant", self.file("v.json", v), "--role", "r1")
        self.assertEqual((rc, json.loads(out)["saved"]), (0, False))
        rc, out, _ = self.hq("variant", self.file("v.json", v), "--role", "r1", "--save")
        self.assertTrue(json.loads(out)["saved"])
        rc, out, _ = self.hq("finish")
        self.assertTrue(json.loads(out)["done"])

    def test_day_to_day(self):
        self.s.req("POST", "/api/demo/load", {})
        rc, out, _ = self.hq("jobs", "--unscored")
        jobs = json.loads(out)
        self.assertTrue(jobs and all(j["match"] in (None, "") for j in jobs))
        jid = jobs[0]["id"]
        rc, out, _ = self.hq("update", str(jid), "-", stdin='{"match": 77, "match_why": "test"}')
        self.assertEqual(rc, 0, out)
        self.assertEqual(str(json.loads(self.hq("job", str(jid))[1])["match"]), "77")
        rc, _, err = self.hq("sweep")  # mail is off by default
        self.assertEqual(rc, 1)
        self.assertIn("imap_sweep", err)
        rc, out, _ = self.hq("scan")  # empty watchlist: runs, finds nothing
        r = json.loads(out)
        self.assertFalse(r["running"])
        self.assertIn("Nothing to scan", r["out"])
        self.assertEqual(self.hq("review")[0], 0)
        self.assertEqual(self.hq("inbox")[0], 0)

    def test_unknown_command(self):
        rc, _, err = self.hq("bogus")
        self.assertEqual(rc, 1)
        self.assertIn("unknown command", err)


if __name__ == "__main__":
    unittest.main()

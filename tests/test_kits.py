import json
import os
import tempfile
import unittest

from tests.harness import Server

CAREER = {"roles": [{"id": "role-1", "company": "Acme", "title": "Data Engineer", "start": "2020", "end": "2024", "location": "",
                     "achievements": [
                         {"id": "a-1-1", "text": "Built Python data pipelines on Airflow that cut runtime by 40%", "source": {"file": "user", "line": 0}},
                         {"id": "a-1-2", "text": "Led a team of 5 engineers through a warehouse migration", "source": {"file": "user", "line": 0}},
                         {"id": "a-1-3", "text": "Wrote documentation and training for analysts", "source": {"file": "user", "line": 0}}]}],
          "skills": ["Python", "Airflow"], "education": [], "certifications": [], "gaps": [], "contact": {"name": "Jane"}}
POSTING = "About Acme\nRequirements\n- Python data pipelines experience\n- Kubernetes operations\n- Warehouse migration leadership\nBenefits\nhttps://acme.example/about"


def kit(**over):
    k = {"schema_version": 1, "company_brief": [], "fit_map": [], "questions": [], "reading": [], "quiz": []}
    k.update(over)
    return k


class KitBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pd = tempfile.mkdtemp()
        cls.s = Server({"HQ_PROMPTS_DIR": cls.pd})
        os.makedirs(os.path.join(cls.s.data, "postings"), exist_ok=True)
        with open(os.path.join(cls.s.data, "postings", "p1.json"), "w") as f:
            json.dump({"description": POSTING}, f)
        r = cls.s.req("POST", "/api/applications", {"company": "Acme", "role": "Data Engineer", "status": "Interviewing", "posting_key": "p1",
                                                    "url": "https://acme.example/jobs/1", "interview_at": "2026-12-20 10:00",
                                                    "interview_with": "Sam"})[1]
        cls.jid = r["added"][0]["id"]

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def career(self, c=CAREER):
        self.s.req("POST", "/api/setup/career", {"career": c, "save": True})

    def post(self, k, save=False):
        return self.s.req("POST", f"/api/packs/{self.jid}", {"kit": k, "save": save, "generated_by": "paste"})[1]


class TestPrompt(KitBase):
    def test_prompt_flow(self):
        base = f"/api/packs/{self.jid}/prompt"
        self.assertEqual(self.s.req("GET", "/api/packs/9999/prompt")[0], 404)
        code, r = self.s.req("GET", base)
        self.assertEqual((code, r), (409, {"error": "build your profile first"}))
        self.career()
        code, r = self.s.req("GET", base)
        self.assertEqual(code, 503)
        with open(os.path.join(self.pd, "prep-kit.v1.md"), "w") as f:
            f.write("J:{{JOB}}\nP:{{POSTING}}\nC:{{CAREER}}\nL:{{LIBRARY}}\nS:{{SCHEMA}}")
        code, r = self.s.req("GET", base)
        self.assertEqual((code, r["prompt_version"]), (200, "v1"))
        p = r["prompt"]
        self.assertIn('"company": "Acme"', p)
        self.assertIn("3| - Python data pipelines experience", p)
        self.assertIn("a-1-2", p)
        self.assertIn("schema_version", p)
        self.assertNotIn("{{", p)


class TestRealPrompt(unittest.TestCase):
    def test_real_prompt_when_present(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.exists(os.path.join(root, "prompts", "prep-kit.v1.md")):
            self.skipTest("prompts/prep-kit.v1.md not written yet")
        s = Server()
        try:
            s.req("POST", "/api/setup/career", {"career": CAREER, "save": True})
            jid = s.req("POST", "/api/applications", {"company": "A", "role": "B"})[1]["added"][0]["id"]
            code, r = s.req("GET", f"/api/packs/{jid}/prompt")
            self.assertEqual(code, 200)
            self.assertNotIn("{{", r["prompt"])
        finally:
            s.stop()


class TestValidate(KitBase):
    def setUp(self):
        self.career()

    def errs(self, k):
        return self.post(k)["errors"]

    def test_errors(self):
        self.assertTrue(self.errs(kit(schema_version=2)))
        self.assertTrue(self.errs(kit(fit_map="x")))
        self.assertTrue(any("claim id" in e for e in self.errs(kit(questions=[{"q": "Q", "claim_ids": ["nope"]}]))))
        self.assertTrue(any("gap" in e for e in self.errs(kit(fit_map=[{"requirement": "r", "status": "gap", "claim_ids": ["a-1-1"]}]))))
        self.assertTrue(any("needs at least one" in e for e in self.errs(kit(fit_map=[{"requirement": "r", "status": "met", "claim_ids": []}]))))
        self.assertTrue(any("status" in e for e in self.errs(kit(fit_map=[{"requirement": "r", "status": "wow"}]))))
        self.assertTrue(self.errs(kit(quiz=[{"q": "q", "o": ["a", "b"], "a": [2]}])))
        self.assertTrue(self.errs(kit(quiz=[{"q": "q", "o": ["a"], "a": [0]}])))
        self.assertTrue(self.errs(kit(quiz=[{"q": "q", "o": ["a", "b"], "a": [0], "lv": 4}])))
        self.assertTrue(self.errs(kit(quiz=[{"q": "q", "o": ["a", "b"], "a": [0]}] * 31)))
        self.assertEqual(self.errs(kit(quiz=[{"q": "q", "o": ["a", "b"], "a": [1]}])), [])
        self.assertTrue(self.s.req("POST", f"/api/packs/{self.jid}", {"kit": [], "save": True})[1]["errors"])

    def test_warnings(self):
        r = self.post(kit(
            company_brief=[{"text": "ok", "source": "posting:1"}, {"text": "bad line", "source": "posting:99"},
                           {"text": "url in job", "source": "https://acme.example/jobs/1"}, {"text": "made up", "source": "https://evil.example"}],
            questions=[{"q": "Q", "type": "behavioral", "outline": ["Cut cost 40%", "Saved 90%"], "claim_ids": ["a-1-1"]}],
            reading=[{"library_id": "role-zzz", "why": "x"}]))
        self.assertEqual(r["errors"], [])
        w = " | ".join(r["warnings"])
        self.assertIn("company_brief 2", w)
        self.assertIn("company_brief 4", w)
        self.assertNotIn("company_brief 1", w)
        self.assertNotIn("company_brief 3", w)
        self.assertIn("number '90%' not in your claims", w)
        self.assertNotIn("'40%'", w)
        self.assertIn("role-zzz", w)

    def test_save_derives_sections(self):
        k = kit(company_brief=[{"text": "Fact", "source": "none"}],
                fit_map=[{"requirement": "Python", "status": "met", "claim_ids": ["a-1-1"]}, {"requirement": "Kubernetes", "status": "gap", "claim_ids": []}],
                questions=[{"q": "Tell me about X", "type": "behavioral", "outline": ["point"], "claim_ids": ["a-1-2"]}],
                quiz=[{"q": "q", "o": ["a", "b"], "a": [0], "x": "y"}])
        r = self.post(k, save=True)
        pk = r["pack"]
        self.assertEqual([s["id"] for s in pk["sections"]], ["logistics", "company", "fit", "q1"])
        self.assertEqual([s["group"] for s in pk["sections"]], ["Logistics", "Know the company", "Why you fit", "Likely questions"])
        self.assertEqual(pk["sections"][0]["bullets"][0], "Next round: Sun Dec 20, 10:00 AM with Sam")
        self.assertEqual(pk["sections"][1]["bullets"], ["(unverified) Fact"])
        self.assertTrue(pk["sections"][2]["bullets"][0].startswith("Met: Python. Evidence: Built Python"))
        self.assertTrue(pk["sections"][2]["bullets"][1].startswith("Gap: Kubernetes. Prepare an honest answer"))
        self.assertEqual(pk["sections"][3]["bullets"][0], "point")
        self.assertTrue(pk["sections"][3]["bullets"][1].startswith("Evidence: Led a team"))
        self.assertEqual((pk["title"], pk["generated_by"], pk["questions"][0]["lv"], len(pk["career_hash"])), ("Acme, Data Engineer", "paste", 1, 12))
        lst = self.s.req("GET", "/api/packs")[1]["packs"]
        e = next(x for x in lst if x["job"] == self.jid)
        self.assertEqual((e["kit"], e["stale"], e["unverified"], e["generated_by"]), (True, False, 1, "paste"))

    def test_stale_and_delete_and_legacy(self):
        self.post(kit(), save=True)
        c2 = json.loads(json.dumps(CAREER))
        c2["roles"][0]["achievements"][0]["text"] += " (updated)"
        self.career(c2)
        e = next(x for x in self.s.req("GET", "/api/packs")[1]["packs"] if x["job"] == self.jid)
        self.assertTrue(e["stale"])
        # legacy pack without kit still lists
        with open(os.path.join(self.s.data, "packs", "777.json"), "w") as f:
            json.dump({"title": "Old", "sections": [], "questions": []}, f)
        e = next(x for x in self.s.req("GET", "/api/packs")[1]["packs"] if x["job"] == 777)
        self.assertEqual((e["kit"], e["stale"], e["unverified"]), (False, False, 0))
        self.assertEqual(self.s.req("DELETE", f"/api/packs/{self.jid}")[1], {"ok": True})
        self.assertEqual(self.s.req("DELETE", f"/api/packs/{self.jid}")[0], 404)
        self.career()


class TestSkeleton(KitBase):
    def test_skeleton(self):
        self.assertIn(self.s.req("POST", f"/api/packs/{self.jid}/skeleton", {})[0], (200, 409))
        self.career()
        code, r = self.s.req("POST", f"/api/packs/{self.jid}/skeleton", {})
        self.assertEqual(code, 200)
        pk = r["pack"]
        fit = pk["kit"]["fit_map"]
        self.assertEqual([f["requirement"] for f in fit], ["Python data pipelines experience", "Kubernetes operations", "Warehouse migration leadership"])
        self.assertEqual([f["status"] for f in fit], ["met", "gap", "met"])
        self.assertEqual(fit[0]["claim_ids"][0], "a-1-1")
        self.assertEqual(fit[0]["posting_ref"], "posting:3")
        self.assertEqual(fit[1]["claim_ids"], [])
        self.assertEqual(len(pk["kit"]["questions"]), 8)
        self.assertEqual(pk["generated_by"], "manual")
        self.assertEqual(pk["kit"]["quiz"], [])
        self.assertTrue(pk["kit"]["company_brief"][0]["unverified"])
        r2 = self.s.req("POST", f"/api/packs/{self.jid}/skeleton", {})[1]["pack"]
        self.assertEqual(r2["kit"], pk["kit"])
        self.assertTrue(any(b.startswith("Use: ") for q in pk["kit"]["questions"] for b in q["outline"]))
        self.s.req("DELETE", f"/api/packs/{self.jid}")


if __name__ == "__main__":
    unittest.main()

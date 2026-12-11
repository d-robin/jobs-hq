import base64
import io
import json
import os
import tempfile
import unittest
import zipfile

from tests.harness import Server


def b64(b):
    return base64.b64encode(b).decode()


def make_docx(paras):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


RESUME = "Jane Doe\nSenior Engineer at Acme\nCut costs by 30% and saved $1,200 per month\nLed a team of 5"


class OB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def upload(self, name="resume.txt", data=RESUME.encode()):
        return self.s.req("POST", "/api/setup/upload", {"name": name, "data_b64": b64(data)})


class TestFresh(OB):
    def test_fresh_empty_and_config(self):
        self.assertEqual(self.s.req("GET", "/api/state")[1]["applications"], [])
        st = self.s.req("GET", "/api/setup")[1]
        self.assertEqual((st["state"]["done"], st["originals"], st["target_roles"], st["career"], st["demo"]),
                         (False, [], [], False, False))
        self.assertIn(st["pdf_extract"], ("pdftotext", "pypdf", "none"))
        self.assertEqual(self.s.req("GET", "/api/config")[1]["setup"], {"done": False, "skipped": False, "demo": False})
        code, st = self.s.req("POST", "/api/setup/state", {"step": 3, "path": "ai"})
        self.assertEqual((code, st["state"]["step"], st["state"]["path"]), (200, 3, "ai"))
        self.s.req("POST", "/api/setup/state", {"done": True})
        self.assertTrue(self.s.req("GET", "/api/config")[1]["setup"]["done"])


class TestUpload(OB):
    def test_txt_and_text_roundtrip(self):
        code, r = self.upload()
        self.assertEqual(code, 200)
        self.assertEqual((r["file"]["name"], r["file"]["ext"], r["file"]["extract"]), ("resume.txt", "txt", "txt"))
        code, t = self.s.req("GET", "/api/setup/originals/resume.txt/text")
        self.assertEqual((t["text"], t["lines"]), (RESUME, 4))
        code, t = self.s.req("PUT", "/api/setup/originals/resume.txt/text", {"text": "a  \r\nb"})
        self.assertEqual((t["text"], t["lines"]), ("a\nb", 2))
        names = [o["name"] for o in self.s.req("GET", "/api/setup")[1]["originals"]]
        self.assertEqual(names.count("resume.txt"), 1)
        self.assertNotIn("resume.txt.txt", names)

    def test_docx(self):
        code, r = self.upload("cv.docx", make_docx(["First line", "Second line"]))
        self.assertEqual(code, 200)
        self.assertEqual(r["file"]["extract"], "docx")
        t = self.s.req("GET", "/api/setup/originals/cv.docx/text")[1]
        self.assertEqual((t["text"], t["lines"]), ("First line\nSecond line", 2))
        self.assertEqual(self.upload("bad.docx", b"not a zip")[0], 400)

    def test_bad_extension_and_empty(self):
        self.assertEqual(self.upload("evil.exe")[0], 400)
        self.assertEqual(self.upload("noext")[0], 400)
        self.assertEqual(self.s.req("POST", "/api/setup/upload", {"name": "a.txt", "data_b64": ""})[0], 400)

    def test_traversal_and_collision_and_delete(self):
        code, r = self.upload("../../evil name!.txt")
        self.assertEqual(code, 200)
        n = r["file"]["name"]
        self.assertEqual(n, "evil name_.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.s.data, "resumes", "originals", n)))
        self.assertFalse(os.path.exists(os.path.join(self.s.data, "evil name_.txt")))
        self.assertEqual(self.upload("..\\x\\.hidden.txt")[1]["file"]["name"], "hidden.txt")
        self.assertEqual(self.upload("evil name!.txt")[1]["file"]["name"], "evil name_-2.txt")
        self.assertEqual(self.s.req("GET", "/api/setup/originals/..%2Fsettings.json/text")[0], 404)
        self.assertEqual(self.s.req("DELETE", "/api/setup/originals/" + "evil%20name_.txt")[0], 200)
        self.assertFalse(os.path.exists(os.path.join(self.s.data, "resumes", "originals", n + ".txt")))
        self.assertEqual(self.s.req("DELETE", "/api/setup/originals/nope.txt")[0], 404)


class TestTargetsAndPrompts(OB):
    def test_targets_get_ids(self):
        code, r = self.s.req("POST", "/api/setup/targets", {"target_roles": [
            {"title": "Staff Engineer", "notes": "remote", "keywords": ["python", "go"]}, {"title": " "}, {"title": "Architect"}]})
        self.assertEqual(code, 200)
        self.assertEqual([t["id"] for t in r["target_roles"]], ["r1", "r2"])
        self.assertEqual(self.s.req("GET", "/api/setup")[1]["target_roles"][0]["keywords"], ["python", "go"])

    def test_prompt_missing_503_and_custom_dir(self):
        d = tempfile.mkdtemp()
        s = Server({"HQ_PROMPTS_DIR": d})
        try:
            self.assertEqual(s.req("GET", "/api/setup/prompt?kind=profile")[0], 503)
            self.assertEqual(s.req("GET", "/api/setup/prompt?kind=tailor&role=r1")[0], 503)
            with open(os.path.join(d, "profile-builder.v3.md"), "w") as f:
                f.write("R:\n{{RESUMES}}\nT:{{TARGET_ROLES}}\nS:{{SCHEMA}}")
            s.req("POST", "/api/setup/targets", {"target_roles": [{"title": "Staff Engineer"}]})
            s.req("POST", "/api/setup/upload", {"name": "r.txt", "data_b64": b64(b"alpha\n\nbeta")})
            code, r = s.req("GET", "/api/setup/prompt?kind=profile")
            self.assertEqual((code, r["prompt_version"]), (200, "v3"))
            self.assertIn("=== FILE: r.txt ===\n1| alpha\n2| \n3| beta", r["prompt"])
            self.assertIn("Staff Engineer", r["prompt"])
            self.assertIn('"achievements"', r["prompt"])
            self.assertNotIn("{{", r["prompt"])
            self.assertEqual(s.req("GET", "/api/setup/prompt?kind=zzz")[0], 400)
        finally:
            s.stop()

    def test_real_prompts_if_present(self):
        from tests.harness import ROOT
        self.upload("real.txt", b"one\ntwo")
        self.s.req("POST", "/api/setup/targets", {"target_roles": [{"title": "Principal Engineer"}]})
        code, r = self.s.req("GET", "/api/setup/prompt?kind=profile")
        if os.path.exists(os.path.join(ROOT, "prompts", "profile-builder.v1.md")):
            self.assertEqual(code, 200)
            self.assertIn("1| one", r["prompt"])
            self.assertIn("Principal Engineer", r["prompt"])
            self.assertEqual(r["prompt_version"], "v1")
        else:
            self.assertEqual(code, 503)


def career(source, text="Cut costs by 30%", **extra):
    ach = {"text": text}
    if source is not None:
        ach["source"] = source
    return {"roles": [{"company": "Acme", "title": "Eng", "achievements": [ach]}],
            "skills": ["Python"], "contact": {"name": "Jane Doe", "email": "j@example.com"}, **extra}


class TestCareer(OB):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.s.req("POST", "/api/setup/upload", {"name": "resume.txt", "data_b64": b64(RESUME.encode())})

    def check(self, c, save=False):
        code, r = self.s.req("POST", "/api/setup/career", {"career": c, "save": save})
        self.assertEqual(code, 200)
        return r

    def test_errors(self):
        self.assertTrue(self.check([])["errors"])
        self.assertTrue(self.check({"roles": "x"})["errors"])
        self.assertTrue(self.check(career(None))["errors"])
        self.assertTrue(self.check(career({"file": "missing.txt", "line": 3}))["errors"])
        self.assertTrue(self.check(career({"file": "resume.txt", "line": 99}))["errors"])
        self.assertTrue(self.check(career({"file": "resume.txt", "line": 0}))["errors"])

    def test_number_warning(self):
        r = self.check(career({"file": "resume.txt", "line": 3}, "Cut costs by 45%"))
        self.assertEqual(r["errors"], [])
        self.assertTrue(any("45%" in w for w in r["warnings"]))
        r = self.check(career({"file": "resume.txt", "line": 3}, "Cut costs by 30% and saved $1,200."))
        self.assertEqual((r["errors"], r["warnings"]), ([], []))
        r = self.check(career({"file": "user", "line": 0}, "Won 7 awards"))
        self.assertEqual((r["errors"], r["warnings"]), ([], []))

    def test_save_fills_profile_and_variant(self):
        r = self.check(career({"file": "resume.txt", "line": 3}, gaps=[{"question": "Dates?", "context": "x"}]), save=True)
        self.assertTrue(r["ok"])
        self.assertTrue(any("open question" in w for w in r["warnings"]))
        self.assertEqual(r["career"]["roles"][0]["id"], "role-1")
        self.assertEqual(r["career"]["roles"][0]["achievements"][0]["id"], "a-1-1")
        self.assertEqual(self.s.req("GET", "/api/career")[1]["roles"][0]["company"], "Acme")
        with open(os.path.join(self.s.data, "profile.json"), encoding="utf-8") as f:
            pr = json.load(f)
        self.assertEqual((pr["name"], pr["email"], pr["skills"]), ("Jane Doe", "j@example.com", ["Python"]))
        # an existing profile value is not overwritten
        self.check(career({"file": "resume.txt", "line": 3}, skills=["Python", "Go"]) | {"contact": {"name": "Other"}}, save=True)
        with open(os.path.join(self.s.data, "profile.json"), encoding="utf-8") as f:
            pr = json.load(f)
        self.assertEqual(pr["name"], "Jane Doe")

        self.s.req("POST", "/api/setup/targets", {"target_roles": [{"title": "Staff Engineer"}]})
        bad = {"target_role_id": "r1", "name": "Staff v1", "markdown": "# Jane", "source_achievement_ids": ["nope"], "prompt_version": "v1"}
        self.assertEqual(self.s.req("POST", "/api/setup/variant", bad)[0], 400)
        good = dict(bad, source_achievement_ids=["a-1-1"])
        code, v = self.s.req("POST", "/api/setup/variant", good)
        self.assertEqual(code, 200)
        self.assertTrue(v["ai_generated"])
        self.assertFalse(v["reviewed_by_user"])
        self.assertEqual(v["file"], "resumes/staff-v1.md")
        self.assertTrue(os.path.isfile(os.path.join(self.s.data, "resumes", "staff-v1.md")))
        res = [x for x in self.s.req("GET", "/api/state")[1]["resumes"] if x["name"] == "Staff v1"]
        self.assertFalse(res[0]["reviewed_by_user"])

        code, v = self.s.req("POST", "/api/variants/Staff%20v1/reviewed", {})
        self.assertEqual((code, v["reviewed_by_user"]), (200, True))
        self.assertEqual(self.s.req("POST", "/api/variants/Nope/reviewed", {})[0], 404)
        res = self.s.req("GET", "/api/state")[1]["resumes"]  # the cached state must reflect the review at once
        self.assertTrue(next(r for r in res if r["name"] == "Staff v1")["reviewed_by_user"])
        cons = self.s.req("GET", "/api/config")[1]["settings"]["consents"]
        self.assertTrue(any(c["feature"] == "variant_reviewed" and c["variant"] == "Staff v1" for c in cons))

    def test_variant_from_original_and_ack(self):
        code, v = self.s.req("POST", "/api/setup/variant-from-original", {"original": "resume.txt", "name": "Mine", "for": "all"})
        self.assertEqual((code, v["ai_generated"], v["reviewed_by_user"]), (200, False, True))
        self.assertEqual(self.s.req("POST", "/api/setup/variant-from-original", {"original": "zzz.txt", "name": "x"})[0], 400)
        self.assertEqual(self.s.req("POST", "/api/settings", {"ack": "other"})[0], 400)
        code, c = self.s.req("POST", "/api/settings", {"ack": "ai_content_responsibility", "prompt_version": "v1"})
        self.assertEqual(code, 200)
        e = [x for x in c["settings"]["consents"] if x["feature"] == "ai_content_responsibility"]
        self.assertEqual((len(e), e[0]["text_version"]), (1, "v1"))


class TestGuards(OB):
    def test_guards_apply(self):
        h = {"Host": f"127.0.0.1:{self.s.port}", "Origin": "https://evil.example.com"}
        self.assertEqual(self.s.req("POST", "/api/setup/state", {"step": 2}, h)[0], 403)
        self.assertEqual(self.s.req("POST", "/api/demo/load", {}, h)[0], 403)
        self.assertEqual(self.s.req("GET", "/api/setup", headers={"Host": "evil.example.com"})[0], 403)
        self.assertEqual(self.s.req("DELETE", "/api/setup/originals/a.txt", headers=h)[0], 403)


if __name__ == "__main__":
    unittest.main()

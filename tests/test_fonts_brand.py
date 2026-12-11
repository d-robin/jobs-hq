"""Local fonts (no outside requests by default) and brand assets. The real download needs the network
and is not run here."""
import unittest

from tests.harness import Server


class TestFontsAndBrand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def test_fonts_css_empty_until_installed(self):
        self.assertEqual(self.s.req("GET", "/fonts/fonts.css"), (200, ""))
        self.assertEqual(self.s.req("GET", "/api/fonts")[1]["installed"], False)

    def test_font_paths_are_strict(self):
        for p in ("/fonts/../settings.json", "/fonts/..%2Fsettings.json", "/fonts/abc.woff2", "/fonts/x.css"):
            self.assertEqual(self.s.req("GET", p)[0], 404, p)

    def test_remove_is_idempotent(self):
        code, st = self.s.req("DELETE", "/api/fonts")
        self.assertEqual((code, st["installed"]), (200, False))

    def test_page_loads_nothing_from_google(self):
        html = self.s.req("GET", "/")[1]
        self.assertNotIn("googleapis", html)
        self.assertIn('href="/fonts/fonts.css"', html)

    def test_brand_icon_served(self):
        code, body = self.s.req("GET", "/brand/icon.svg")
        self.assertEqual(code, 200)
        self.assertIn("<svg", body)
        self.assertEqual(self.s.req("GET", "/brand/../server.py")[0], 404)


if __name__ == "__main__":
    unittest.main()

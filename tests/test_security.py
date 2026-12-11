"""Link schemes, request size cap and security headers."""
import http.client
import socket
import unittest

from tests.harness import Server


class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server()

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def test_unsafe_link_schemes_are_dropped(self):
        st, r = self.s.req("POST", "/api/applications", {"company": "Acme", "role": "Engineer",
                                                          "url": "javascript:alert(1)", "apply_url": "data:text/html,x",
                                                          "portal_url": "https://portal.example.com/me"})
        self.assertEqual(st, 200, r)
        a = r["added"][0]
        self.assertEqual((a["url"], a["apply_url"], a["portal_url"]), ("", "", "https://portal.example.com/me"))
        st, _ = self.s.req("PUT", f"/api/applications/{a['id']}", {"url": " JavaScript:alert(1)", "notes": "javascript: is fine in notes"})
        self.assertEqual(st, 200)
        st, b = self.s.req("GET", f"/api/applications/{a['id']}")
        self.assertEqual(b["url"], "")
        self.assertEqual(b["notes"], "javascript: is fine in notes")
        self.s.req("PUT", f"/api/applications/{a['id']}", {"url": "https://jobs.example.com/1"})
        self.assertEqual(self.s.req("GET", f"/api/applications/{a['id']}")[1]["url"], "https://jobs.example.com/1")

    def test_oversized_body_is_refused(self):
        with socket.create_connection(("127.0.0.1", self.s.port), timeout=10) as c:
            c.sendall((f"POST /api/applications HTTP/1.1\r\nHost: 127.0.0.1:{self.s.port}\r\n"
                       "Content-Type: application/json\r\nContent-Length: 999999999\r\nConnection: close\r\n\r\n{").encode())
            head = c.recv(4096)
        self.assertIn(b" 413 ", head.split(b"\r\n", 1)[0] + b" ")

    def test_security_headers(self):
        c = http.client.HTTPConnection("127.0.0.1", self.s.port, timeout=10)
        c.request("GET", "/")
        r = c.getresponse()
        r.read()
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("Referrer-Policy"), "no-referrer")
        c.close()


if __name__ == "__main__":
    unittest.main()

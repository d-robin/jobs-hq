import imaplib
import os
import sys
import tempfile
import unittest
from unittest import mock

from tests.harness import ROOT


class TestReadOnlyIMAP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="hq-test-")
        os.environ["DATA_DIR"] = cls.tmp
        sys.path.insert(0, os.path.join(ROOT, "app"))
        sys.path.insert(0, os.path.join(ROOT, "tracker"))
        import config  # noqa: F401
        import mail_sweep
        cls.ms = mail_sweep

    def conn(self):
        c = self.ms.ReadOnlyIMAPPlain.__new__(self.ms.ReadOnlyIMAPPlain)  # no socket
        c.state, c.untagged_responses, c.is_readonly, c._encoding = "AUTH", {}, False, "ascii"
        return c

    def test_refuses_writes(self):
        c = self.conn()
        for cmd in ("STORE", "EXPUNGE", "COPY", "MOVE", "APPEND", "DELETE", "SELECT", "CREATE", "RENAME"):
            with self.assertRaises(PermissionError, msg=cmd):
                c._simple_command(cmd, "1")
        for sub in ("STORE", "COPY", "MOVE", "EXPUNGE"):
            with self.assertRaises(PermissionError, msg=sub):
                c._simple_command("UID", sub, "1", "+FLAGS", "\\Deleted")
        with self.assertRaises(PermissionError):
            c._simple_command("UID", "FETCH", "1", "(BODY[])")  # marks as read; PEEK required

    def test_select_is_examine(self):
        c = self.conn()
        seen = []
        with mock.patch.object(imaplib.IMAP4, "_simple_command", lambda s, name, *a: (seen.append(name), ("OK", [b"1"]))[1]):
            c.select("INBOX", readonly=True)
            c._simple_command("UID", "FETCH", "1", "(BODY.PEEK[])")
        self.assertEqual(seen, ["EXAMINE", "UID"])
        with self.assertRaises(PermissionError):
            c.select("INBOX", readonly=False)  # would send SELECT


if __name__ == "__main__":
    unittest.main()

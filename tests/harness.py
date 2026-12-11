"""Shared helpers: start app/server.py in a subprocess against a throwaway DATA_DIR."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, env=None):
        self.data = tempfile.mkdtemp(prefix="hq-test-")
        self.port = free_port()
        e = dict(os.environ, DATA_DIR=self.data, PORT=str(self.port), HOST="127.0.0.1")
        e.pop("HQ_ALLOWED_HOSTS", None)
        e.update(env or {})
        self.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "server.py")], env=e, cwd=ROOT,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 15
        while time.time() < end:
            try:
                if self.req("GET", "/api/config")[0] == 200:
                    return
            except OSError:
                pass
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        self.stop()
        raise RuntimeError("server did not start")

    def req(self, method, path, body=None, headers=None):
        """Returns (status, parsed-json-or-text)."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read().decode("utf-8", "replace")
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def raw(self, request_line):
        """Send a raw request line (so ../ is not normalised by a client); returns the status code."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(f"{request_line} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode())
            buf = b""
            while True:
                d = s.recv(65536)
                if not d:
                    break
                buf += d
        return int(buf.split(b" ", 2)[1])

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        shutil.rmtree(self.data, ignore_errors=True)

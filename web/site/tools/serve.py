"""Local preview of site/dist with the real CSP header from deploy/nginx.conf and a tiny /api stub.

python site/tools/serve.py [port]          (default 8787)
GS_API_FAIL=1 python site/tools/serve.py   every /api/report and /api/lead answers 503 (test "text is kept")
Not for production: nginx serves the release (deploy/nginx.conf).
"""
import json
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
CONF = (ROOT.parent / "deploy" / "nginx.conf").read_text(encoding="utf-8")
CSP = re.search(r'map \$uri \$gigasplat_csp \{\s*default "([^"]+)";', CONF).group(1)
LANGS = ("en", "es", "pl", "ru")
FAIL = os.environ.get("GS_API_FAIL") == "1"
LOG = []


class H(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".md": "text/markdown; charset=utf-8",
                      ".js": "application/javascript", ".mjs": "application/javascript", ".woff2": "font/woff2",
                      ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8", ".json": "application/json"}

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(DIST), **k)

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._redirect("/en/")
        if re.fullmatch(r"/(en|es|pl|ru)", path):
            return self._redirect(path + "/")
        if path == "/api/access":
            return self._json(200, {"open": True})
        if path.startswith("/api/"):
            return self._json(404, {"ok": False})
        fs = DIST / path.lstrip("/")
        if path.endswith("/"):
            fs = fs / "index.html"
        if not fs.exists():
            body = (DIST / "404.html").read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return super().do_GET()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._json(400, {"ok": False})
        LOG.append((self.path, body))
        print("POST", self.path, json.dumps(body)[:160], flush=True)
        if self.path == "/api/e":
            self.send_response(204)
            self.end_headers()
            return
        if FAIL:
            return self._json(503, {"ok": False})
        if self.path == "/api/report":
            if body.get("kind") not in ("bug", "idea", "error") or not body.get("message"):
                return self._json(400, {"ok": False})
            return self._json(200, {"ok": True, "id": "R-20261216-0001", "diagnostics": bool(body.get("diagnosticsConsent")), "delivered": True})
        if self.path == "/api/lead":
            if body.get("consent") is not True or "@" not in str(body.get("email")):
                return self._json(400, {"ok": False})
            return self._json(200, {"ok": True, "id": "L-20261216-abcd1234", "delivered": True})
        if self.path == "/api/access":
            return self._json(200 if "@" in str(body.get("email")) else 400, {"ok": True})
        if self.path in ("/api/access/confirm", "/api/access/leave"):
            good = str(body.get("token")).startswith("good")
            return self._json(200 if good else 404, {"ok": good})
        return self._json(404, {"ok": False})

    def _redirect(self, to):
        self.send_response(302)
        self.send_header("Location", to)
        self.end_headers()

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    print(f"http://127.0.0.1:{port}/  (CSP from deploy/nginx.conf){' API FAIL mode' if FAIL else ''}", flush=True)
    ThreadingHTTPServer.request_queue_size = 128   # a browser opens many connections at once
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()

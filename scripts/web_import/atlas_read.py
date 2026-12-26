"""Read-only Atlas client for the web import. Free calls only; every path is checked against a read whitelist.

The key comes from the environment of the process or, on Windows, from HKCU\\Environment. The variable is WLT_API_KEY
or the one named in WLT_KEY_VAR. It is never printed, logged or written.
Allowed (docs/research/atlas-openapi.json): GET /operations, GET /operations/{id}, GET /operations/{id}:trace,
GET /assets/{id}, POST /assets/{id}:createReadUrl, POST /assets:createReadPrefix. Task submission is impossible here.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
import os

BASE = "https://api.atlas.worldlabs.ai/api/v2"
_ALLOWED = [
    ("GET", re.compile(r"^/operations(\?[^/]*)?$")),
    ("GET", re.compile(r"^/operations/[A-Za-z0-9_-]+(:trace)?$")),
    ("GET", re.compile(r"^/assets/[A-Za-z0-9_-]+$")),
    ("POST", re.compile(r"^/assets/[A-Za-z0-9_-]+:createReadUrl$")),
    ("POST", re.compile(r"^/assets:createReadPrefix$")),
]


def _key() -> str:
    name = os.environ.get("WLT_KEY_VAR", "WLT_API_KEY")
    if os.environ.get(name):
        return os.environ[name].strip()
    try:
        import winreg  # Windows only
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0].strip()
    except (ImportError, OSError):
        raise RuntimeError(f"no key: set the environment variable {name}") from None


_KEY = None


def call(method: str, path: str):
    global _KEY
    if not any(m == method and rx.match(path) for m, rx in _ALLOWED):
        raise PermissionError(f"not a whitelisted read call: {method} {path}")
    if _KEY is None:
        _KEY = _key()
    data = b"{}" if method == "POST" else None
    for attempt in range(5):
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"WLT-Api-Key": _KEY, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(2 ** (attempt + 1))
                continue
            raise RuntimeError(f"{method} {path.split('?')[0]} -> HTTP {e.code}") from None


def fetch_signed(url: str) -> bytes:
    """Download a signed URL without credentials."""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** (attempt + 1))
                continue
            raise RuntimeError(f"signed GET -> HTTP {e.code}") from None

"""Check of a running MCP server against the files of this repository: every file it hands out is the one in skills/splat-scene.

    python deploy/tests/mcp_live.py [https://gigasplat.flyreelstudio.eu]        from web/; stdlib only; its calls are marked as tests and not counted
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://gigasplat.flyreelstudio.eu").rstrip("/")
SKILL = Path(__file__).resolve().parents[3] / "skills" / "splat-scene"
bad = 0


def check(what: str, good: bool, seen: object = "") -> None:
    global bad
    bad += not good
    print("PASS " if good else "FAIL ", what, "" if good else repr(seen)[:300])


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(method: str, body: bytes | None = None, **headers) -> tuple[int, dict, bytes]:
    r = urllib.request.Request(BASE + "/mcp", data=body, method=method, headers={"X-Gigasplat-Test": "1", "User-Agent": "gigasplat-check", **headers})
    try:
        with urllib.request.build_opener(Stay).open(r, timeout=20) as a:
            return a.status, dict(a.headers), a.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def rpc(method: str, params: dict | None = None, **headers) -> dict:
    status, _, raw = http("POST", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode(),
                          **{"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers})
    return {"status": status, **(json.loads(raw) if raw[:1] == b"{" else {"raw": raw[:200]})}


hello = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "gigasplat-check", "version": "1"}})
check("initialize", hello["status"] == 200 and "tools" in hello.get("result", {}).get("capabilities", {}), hello)
tools = rpc("tools/list").get("result", {}).get("tools", [])
check("two read-only tools", [t["name"] for t in tools] == ["splat_scene_guide", "splat_scene_guide_file"] and all(t["annotations"]["readOnlyHint"] for t in tools), tools)

there = {f"skill://splat-scene/{p.relative_to(SKILL).as_posix()}": p.read_bytes().replace(b"\r\n", b"\n") for p in SKILL.rglob("*") if p.is_file()}
skills = rpc("skills/list").get("result", {}).get("skills", [])
digests = {r["uri"]: r["digest"] for s in skills for r in s["resources"]}
check("the list of files is that of the repository", set(digests) == set(there), set(digests) ^ set(there))
for uri, raw in there.items():
    got = rpc("resources/read", {"uri": uri}).get("result", {}).get("contents", [{}])[0].get("text", "").encode()
    check(uri, got == raw and digests.get(uri) == "sha256:" + hashlib.sha256(raw).hexdigest(), (len(got), len(raw)))
guide = rpc("tools/call", {"name": "splat_scene_guide", "arguments": {}}).get("result", {}).get("content", [{}])[0].get("text", "")
check("the tool returns SKILL.md", guide.encode() == there["skill://splat-scene/SKILL.md"], len(guide))

check("a web page of someone else is refused", rpc("tools/list", Origin="https://example.com")["status"] == 403)
status, h, _ = http("GET", Accept="text/html")
check("a browser goes to the page", status == 303 and h.get("Location", "").endswith("#connect"), (status, h.get("Location")))
status, h, _ = http("GET", Accept="text/event-stream")
check("a program's GET is 405", status == 405, status)
check("70 KB is refused", http("POST", b"a" * 70000)[0] == 413)
print("all good" if not bad else f"{bad} failed")
sys.exit(bool(bad))

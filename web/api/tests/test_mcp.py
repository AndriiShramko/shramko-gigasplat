"""Tests of api/mcp_skills.py and of POST /mcp: the skill files that a person's agent gets from our server are the ones in the repository.

Run from web/:   python -m unittest discover -s api/tests -v        Stdlib only, no network.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
import mcp_skills as m  # noqa: E402
import server  # noqa: E402

SKILL = API.parents[1] / "skills" / "splat-scene"
MAP = "skill://splat-scene/SKILL.md"
V = m.MODERN


def ask(method, params=None, headers=None, modern=True, name=None, **over):
    """One request as a client of the new revision (or an old one) sends it."""
    params, h = dict(params or {}), {}
    if modern:
        params["_meta"] = {m.META + "protocolVersion": V, m.META + "clientCapabilities": {}, m.META + "clientInfo": {"name": "claude-code", "version": "1"}}
        h = {"MCP-Protocol-Version": V, "Mcp-Method": method}
        if name:
            h["Mcp-Name"] = name
    h |= headers or {}
    body = {"jsonrpc": "2.0", "id": 7, "method": method, "params": params} | over
    return m.answer({k: v for k, v in h.items() if v is not None}, json.dumps(body).encode())


class Protocol(unittest.TestCase):
    def test_odd_input_gets_an_answer_and_never_an_exception(self):
        odd = [None, True, 1, 1.5, "x", "\ud800", [], ["x"], {}, {"name": 1}, {"a": []}]
        for method in [*m.METHODS, *m.ONLY_LEGACY, *m.ONLY_MODERN, "nope", "\ud800"]:
            for v in odd:
                for params in (v, {"uri": v}, {"name": v}, {"name": "splat_scene_guide_file", "arguments": v}, {"name": "splat_scene_guide_file", "arguments": {"path": v}},
                               {"_meta": v}, {"clientInfo": v}, {"clientInfo": {"name": v}}, {"protocolVersion": v}, {"_meta": {m.META + "protocolVersion": v}}):
                    for mid in (1, "\ud800", v):
                        status, obj, _ = m.answer({}, json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}).encode())
                        self.assertIn(status, (200, 400, 404))
                        json.dumps(obj).encode()

    def test_the_files_are_those_of_the_repository_and_their_digests_match(self):
        status, a, _ = ask("skills/list")
        self.assertEqual(status, 200)
        entry = next(e for e in a["result"]["skills"] if e["uri"] == MAP)
        there = {f"skill://splat-scene/{p.relative_to(SKILL).as_posix()}": p.read_bytes().replace(b"\r\n", b"\n") for p in SKILL.rglob("*") if p.is_file()}
        self.assertEqual({r["uri"] for r in entry["resources"]}, set(there))
        for r in entry["resources"]:
            _, got, _ = ask("resources/read", {"uri": r["uri"]}, name=r["uri"])
            (c,) = got["result"]["contents"]
            raw = c["text"].encode()
            self.assertEqual((c["uri"], raw, len(raw), "sha256:" + hashlib.sha256(raw).hexdigest()), (r["uri"], there[r["uri"]], r["size"], r["digest"]))
        self.assertEqual(ask("skills/get", {"uri": MAP})[1]["result"]["skill"], entry)

    def test_the_head_is_what_a_yaml_reader_sees(self):
        head = m.SKILLS.entries[MAP]["frontmatter"]
        self.assertEqual(head["name"], "splat-scene")
        self.assertLessEqual(len(head["description"]), 1024)
        try:
            import yaml
        except ImportError:
            return
        self.assertEqual(yaml.safe_load((SKILL / "SKILL.md").read_text(encoding="utf-8").split("---\n")[1]), head)

    def test_a_head_that_needs_a_real_yaml_reader_stops_the_start(self):
        ok = "---\nname: a-b\ndescription: Use for \"x\", y's and z.\n---\n"
        self.assertEqual(m.head_of(ok), {"name": "a-b", "description": "Use for \"x\", y's and z."})
        for bad in ("description: a: b", "description: 'x'", "description: >", "version: 1.0", "on: yes", "list:\n  - a", "description: a #b", "description: [a]"):
            with self.assertRaises(ValueError, msg=bad):
                m.head_of(f"---\nname: a\n{bad}\n---\n")
        with self.assertRaises(ValueError):
            m.head_of("# no head\n")

    def test_new_results_carry_what_the_revision_demands_and_old_ones_do_not_need_it(self):
        for method, params, name in (("skills/list", {}, None), ("skills/get", {"uri": MAP}, None), ("resources/read", {"uri": MAP}, MAP), ("resources/list", {}, None),
                                     ("tools/list", {}, None), ("server/discover", {}, None)):
            r = ask(method, params, name=name)[1]["result"]
            self.assertEqual((r["resultType"], r["cacheScope"], type(r["ttlMs"])), ("complete", "public", int), method)
        d = ask("server/discover")[1]["result"]
        self.assertEqual(d["supportedVersions"], [V])
        self.assertIn(m.SKILLS_EXTENSION, d["capabilities"]["extensions"])
        self.assertLess(len(d["instructions"]), 4096)
        self.assertNotIn("resultType", ask("tools/list", modern=False)[1]["result"])

    def test_every_door_says_keep_to_the_named_programs(self):
        """An agent without the trainer took another one that was installed. It must read the rule whichever way it comes in."""
        guide = ask("tools/call", {"name": "splat_scene_guide", "arguments": {}}, name="splat_scene_guide")[1]["result"]["content"][0]["text"]
        for text in (ask("server/discover")[1]["result"]["instructions"], ask("initialize", {"protocolVersion": "2025-06-18"}, modern=False)[1]["result"]["instructions"], guide):
            self.assertIn("installed", text)
            self.assertRegex(text, r"(?i)never take another|do not take another")
        self.assertIn("Keep to the programs", m.TOOLS[0]["description"])

    def test_old_clients(self):
        for asked, got in (("2025-06-18", "2025-06-18"), ("2025-11-25", "2025-11-25"), ("1999-01-01", "2025-11-25"), (V, "2025-11-25")):
            s, a, count = ask("initialize", {"protocolVersion": asked, "clientInfo": {"name": "Cursor"}}, modern=False)
            self.assertEqual((s, a["result"]["protocolVersion"], count), (200, got, ("mcp_hello", "cursor")))
        self.assertEqual(ask("tools/list", modern=False, headers={"MCP-Protocol-Version": "2025-06-18"})[0], 200)
        # an unknown method is no 404 for them: they would read it as a lost session
        self.assertEqual([ask("nope", modern=x)[0] for x in (False, True)], [200, 404])
        self.assertEqual(ask("nope")[1]["error"]["code"], -32601)
        self.assertEqual(ask("server/discover", modern=False)[1]["error"]["code"], -32601)
        self.assertEqual(ask("initialize")[1]["error"]["code"], -32601)

    def test_header_and_body_must_agree(self):
        def code(*a, **k):
            s, r, _ = ask(*a, **k)
            return s, r.get("error", {}).get("code")
        self.assertEqual(code("skills/list"), (200, None))
        self.assertEqual(code("skills/list", headers={"Mcp-Method": "tools/list"}), (400, -32020))
        self.assertEqual(code("skills/list", headers={"Mcp-Method": None}), (400, -32020))
        self.assertEqual(code("skills/list", headers={"MCP-Protocol-Version": None}), (400, -32020))
        self.assertEqual(code("skills/list", headers={"MCP-Protocol-Version": "2025-06-18"}), (400, -32020))
        self.assertEqual(code("resources/read", {"uri": MAP}, name="skill://other"), (400, -32020))
        self.assertEqual(code("resources/read", {"uri": MAP}), (400, -32020))
        self.assertEqual(code("resources/read", {"uri": MAP}, name="=?base64?" + base64.b64encode(MAP.encode()).decode() + "?="), (200, None))
        self.assertEqual(code("resources/read", {"uri": MAP}, name="=?base64?###?="), (400, -32020))
        self.assertEqual(code("skills/list", modern=False, headers={"MCP-Protocol-Version": V}), (400, -32602))
        s, r, _ = ask("skills/list", modern=False, headers={"MCP-Protocol-Version": "2031-01-01"})
        self.assertEqual((s, r["error"]["code"], r["error"]["data"]), (400, -32022, {"supported": [V, *m.LEGACY], "requested": "2031-01-01"}))

    def test_the_tools(self):
        tools = ask("tools/list")[1]["result"]["tools"]
        for t in tools:
            self.assertTrue(t["title"] and t["description"] and t["annotations"]["readOnlyHint"] is True and t["annotations"]["destructiveHint"] is False)
        s, a, count = ask("tools/call", {"name": "splat_scene_guide"}, name="splat_scene_guide")
        text = a["result"]["content"][0]["text"]
        self.assertEqual((s, a["result"]["isError"], count), (200, False, ("mcp_guide", "claude")))
        self.assertEqual(text, m.SKILLS.files[MAP][0])
        enum = tools[1]["inputSchema"]["properties"]["path"]["enum"]
        for path in enum:
            self.assertIn(path + ":", tools[1]["inputSchema"]["properties"]["path"]["description"], "a file the description does not explain")
            self.assertIn(path, text, "a file the guide does not name")
            r = ask("tools/call", {"name": "splat_scene_guide_file", "arguments": {"path": path}}, name="splat_scene_guide_file")[1]["result"]
            self.assertEqual(r["content"][0]["text"], m.SKILLS.files[m.GUIDE + path][0])
        for path in ("SKILL.md", "../../AGENTS.md", "references/../SKILL.md", "/etc/passwd", None, 3, ["references/why.md"]):
            r = ask("tools/call", {"name": "splat_scene_guide_file", "arguments": {"path": path}}, name="splat_scene_guide_file")[1]["result"]
            self.assertTrue(r["isError"], path)
        self.assertEqual(ask("tools/call", {"name": "rm"}, name="rm")[1]["error"]["code"], -32602)
        self.assertEqual(ask("tools/call", {"name": "splat_scene_guide", "arguments": [1]}, name="splat_scene_guide")[1]["error"]["code"], -32602)

    def test_only_listed_addresses_can_be_read(self):
        for uri in ("skill://splat-scene/../../AGENTS.md", "file:///etc/passwd", "skill://splat-scene/", "", None, 5, {"a": 1}):
            for method in ("resources/read", "skills/get"):
                s, a, _ = ask(method, {"uri": uri}, modern=False)
                self.assertEqual((s, a["error"]["code"]), (200, -32602), (method, uri))

    def test_odd_bodies(self):
        for deep in (b"[" * 65, b'{"a":' * 65, b'["]",' * 65):
            with self.assertRaisesRegex(ValueError, "too deep"):
                m.shallow_json(deep)
        self.assertEqual(m.shallow_json(b'{"a": "' + b"[" * 900 + b'\\"{"}'), {"a": "[" * 900 + '"{'})
        t = time.perf_counter()
        for slow in (b'"' * 400000, b'"' + b'\\"' * 200000, b"[]" * 200000):
            with self.assertRaises(ValueError):
                m.shallow_json(slow)
        self.assertLess(time.perf_counter() - t, 3)
        for raw, code in ((b"", -32700), (b"{", -32700), (b"\xff\xfe", -32700), (b"[" * 40000, -32700), (b"[]", -32600), (b"3", -32600), (b"null", -32600), (b"{}", -32600),
                          (b'{"jsonrpc":"2.0","id":null,"method":"ping"}', -32600), (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', -32600),
                          (b'{"jsonrpc":"2.0","id":1,"method":5}', -32600), (b'{"jsonrpc":"2.0","id":1,"method":"ping","params":[]}', -32600),
                          (b'{"jsonrpc":"1.0","id":1,"method":"ping"}', -32600), (b'[{"jsonrpc":"2.0","id":1,"method":"ping"}]', -32600)):
            s, a, count = m.answer({}, raw)
            self.assertEqual((s, a["error"]["code"], count), (400, code, None), raw[:40])
        self.assertEqual(m.answer({}, b'{"jsonrpc":"2.0","id":"x","method":"ping"}')[1], {"jsonrpc": "2.0", "id": "x", "result": {}})
        self.assertEqual(m.answer({}, b'{"jsonrpc":"2.0","method":"notifications/initialized"}'), (202, None, None))
        for meta in (None, [], "x", {m.META + "clientInfo": "x"}):
            self.assertEqual(ask("ping", {"_meta": meta}, modern=False)[0], 200)

    def test_a_page_of_someone_else_is_refused(self):
        for origin, status in ((None, 200), (m.OUR_ORIGIN, 200), ("https://evil.example", 403), ("null", 403), (m.OUR_ORIGIN + ".evil.example", 403)):
            self.assertEqual(ask("tools/list", headers={"Origin": origin})[0], status, origin)


class OverHttp(unittest.TestCase):
    """The same through server.py: statuses, limits, and only daily totals are kept."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (server.DATA_DIR, server.Handler.log_request)
        server.DATA_DIR, server.Handler.log_request = Path(self.tmp.name), lambda *a, **k: None
        server.reset_state()
        self.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.DATA_DIR, server.Handler.log_request = self.saved
        self.tmp.cleanup()

    def send(self, verb, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        c.request(verb, "/mcp", body=body, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        out = r.status, r.read(), dict(r.getheaders())
        c.close()
        return out

    def test_statuses(self):
        ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(self.send("POST", ping)[0], 200)
        self.assertEqual(self.send("POST", json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))[:2], (202, b""))
        self.assertEqual(self.send("POST", ping, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.send("POST", "x" * (m.MAX_BODY + 1))[0], 413)
        self.assertEqual(self.send("POST")[0], 400)
        for verb in ("GET", "DELETE"):
            s, _, h = self.send(verb, Accept="text/event-stream")
            self.assertEqual((s, h["Allow"]), (405, "POST"), verb)
        s, _, h = self.send("GET", Accept="text/html,application/xhtml+xml")
        self.assertEqual((s, h["Location"]), (303, "/#connect"))

    def test_only_totals_by_kind_of_client_are_kept(self):
        hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Secret Name Cursor 9"}}})
        self.send("POST", hello)
        self.send("POST", hello, X_Gigasplat_Test="1")   # our own check is not a visitor
        (day,) = server.stats(1)["days"].values()
        self.assertEqual(day, {"counts": {"mcp_hello": 1}, "props": {"mcp_hello": {"cursor": 1}}})
        self.assertNotIn("Secret", "".join(p.read_text(encoding="utf-8") for p in Path(self.tmp.name).glob("*")))


if __name__ == "__main__":
    unittest.main()

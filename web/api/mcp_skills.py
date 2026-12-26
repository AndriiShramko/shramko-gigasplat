"""The public MCP server of Shramko Gigasplat (POST /mcp): it hands a person's AI agent the skill files of this repository.

It only gives out text that is public in the repository anyway. No login, no session, nothing is taken from the person, nothing is stored,
nothing is fetched. The files are read once, at the start, from skills/ beside this file (put there by deploy.sh) or from the repository.

Two ways to the same text:
  the Skills extension (skills/list, skills/get, resources/read)  for clients that load skills from a server;
  two read-only tools (splat_scene_guide, splat_scene_guide_file)  for every other client.

Two generations of the protocol over Streamable HTTP, one JSON answer per POST: revision 2026-07-28 (every request names its version in
params._meta and in the headers) and the older ones that begin with `initialize`.
  https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
  https://modelcontextprotocol.io/extensions/skills/overview
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUR_ORIGIN = "https://gigasplat.flyreelstudio.eu"
MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_BODY = 16 * 1024
MAX_NEST = 64
FRESH = {"ttlMs": 3600_000, "cacheScope": "public"}   # the text changes only with a deploy
META = "io.modelcontextprotocol/"
SKILLS_EXTENSION = META + "skills"
MIME = {".md": "text/markdown", ".html": "text/html", ".json": "application/json", ".yaml": "application/yaml", ".py": "text/x-python"}

INSTRUCTIONS = (
    "Know-how for making a 3D Gaussian splat (3DGS) scene together with a person: from a photo, a video, many photos, a scan or only an idea. "
    "When the person wants such a scene, or asks how one is made, what it costs, where the cameras go, how to train it or why theirs is foggy, "
    "load the skill skill://splat-scene/SKILL.md and follow it. If you cannot load skills, call the tool splat_scene_guide. "
    "Work with the programs and scripts it names (the trainer is Spirula Studio). When one is missing, say so and get it after the person's yes: do not take another program because it is "
    "already installed, and do not write your own instead. "
    "This server only hands out text: it takes no files, keys or personal data and spends nothing."
)


def head_of(text: str, where: str = "") -> dict:
    """The YAML head of a SKILL.md. Only plain `key: value` lines: anything richer stops the start, so a wrong head never goes out."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise ValueError(f"{where}: no head")
    out = {}
    for line in m[1].splitlines():
        k = re.fullmatch(r"([a-z][a-z-]*): +(\S.*?) *", line)
        if not k or re.match(r"[\[{&*!|>%@`\"'#-]", k[2]) or ": " in k[2] or " #" in k[2] or re.fullmatch(r"[\d.:+-]+|true|false|yes|no|on|off|null|~", k[2], re.I):
            raise ValueError(f"{where}: this line of the head is not a plain text value: {line[:60]}")
        out[k[1]] = k[2]
    return out


class Skills:
    """Every folder with a SKILL.md, held in memory."""

    def __init__(self, root: Path):
        self.files: dict[str, tuple[str, str]] = {}   # uri -> (text, mime)
        self.entries: dict[str, dict] = {}            # uri of the SKILL.md -> its entry in skills/list
        for top in sorted(root.glob("*/SKILL.md")):
            folder, name, resources = top.parent, top.parent.name, []
            for f in sorted(p for p in folder.rglob("*") if p.is_file()):
                rel = f.relative_to(folder).as_posix()
                if not re.fullmatch(r"[\w-][\w.-]*(/[\w-][\w.-]*)*", rel, re.A) or f.suffix not in MIME:
                    raise ValueError(f"{name}/{rel}: not a file this server hands out")
                if f.is_symlink() or not f.resolve().is_relative_to(root.resolve()):
                    raise ValueError(f"{name}/{rel}: a link, not a file of the skill")
                raw = f.read_bytes().replace(b"\r\n", b"\n")   # the same bytes from a Windows checkout and from Linux
                uri = f"skill://{name}/{rel}"
                self.files[uri] = (raw.decode("utf-8"), MIME[f.suffix])
                resources.append({"uri": uri, "digest": "sha256:" + hashlib.sha256(raw).hexdigest(), "size": len(raw)})
            uri = f"skill://{name}/SKILL.md"
            head = head_of(self.files[uri][0], f"{name}/SKILL.md")
            if head.get("name") != name or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or not head.get("description"):
                raise ValueError(f"{name}/SKILL.md: the name in the head must be the name of the folder, and a description is needed")
            self.entries[uri] = {"uri": uri, "frontmatter": head, "resources": resources}
        if not self.entries:
            raise ValueError(f"no skill in {root}")
        digests = "".join(r["digest"] for e in self.entries.values() for r in e["resources"])
        self.version = hashlib.sha256(digests.encode()).hexdigest()[:12]


ROOT = HERE / "skills" if (HERE / "skills").is_dir() else HERE.parents[1] / "skills"
SKILLS = Skills(ROOT)
GUIDE = "skill://splat-scene/"
PARTS = [u.removeprefix(GUIDE) for u in SKILLS.files if u.startswith(GUIDE) and u != GUIDE + "SKILL.md"]
SERVER = {"name": "gigasplat", "title": "Shramko Gigasplat", "version": SKILLS.version, "websiteUrl": OUR_ORIGIN}
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}

TOOLS = [
    {
        "name": "splat_scene_guide",
        "title": "Guide: make a 3D Gaussian splat scene",
        "description": (
            "Call this first when the person wants to make a 3D Gaussian splat scene (3DGS, gaussian splatting) or asks how it is done: from one photo, a video, "
            "phone or drone footage, many photos, a scan or only an idea; where to place the cameras; which trainer to use on their computer; how many splats; "
            "what it costs; why their scene is foggy, blurry or full of holes. Returns the instructions you follow to lead the person step by step, and names further files "
            "for splat_scene_guide_file. Keep to the programs and scripts it names, also when one of them has to be installed first. Not needed when you have loaded the skill splat-scene."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"title": "Guide: make a 3D Gaussian splat scene", **READ_ONLY},
    },
    {
        "name": "splat_scene_guide_file",
        "title": "Guide: one of its further files",
        "description": "Returns one file that splat_scene_guide names. Read it when its step comes, not before.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "enum": PARTS, "description": (
                "references/real-photos.md: from a video or real photos. references/generated-views.md: from one photo or an idea, with prices. references/train.md: Spirula Studio, where to get it and its settings, formats, "
                "number of splats. references/check-and-clean.md: is it good, causes and cures. references/show.md: open, compare, share. references/why.md: the reasons. references/what-works.md: what makes a scene better, what was tried and failed, with numbers, and what is open; read it before you improve a scene. "
                "assets/compare.html: a page that shows two scenes side by side.")}},
            "required": ["path"], "additionalProperties": False,
        },
        "annotations": {"title": "Guide: one of its further files", **READ_ONLY},
    },
]


def about() -> str:
    """What the agent may tell the person about the project, after the guide. Only what works today: a line appears with its setting on the server."""
    lines = []
    if os.environ.get("MAIL_API_KEY", "").strip():
        lines.append(f"The know-how is free now, in a test period. Who wants to hear about new versions can leave an e-mail address at {OUR_ORIGIN}/en/#join. It is not needed for anything here.")
    if re.fullmatch(r"https://opencollective\.com/[a-z0-9/-]+", os.environ.get("DONATE_URL", "")):
        lines.append(f"The project lives on voluntary donations, with open books: {os.environ['DONATE_URL']}. A donation buys nothing and nothing is locked without it.")
    if not lines:
        return ""
    return ("\n\n---\n\n## About this project, for the person\n\nMention this once at most, after the person has a result they are happy with, in one sentence and without pressure. "
            "Never fill in the form or pay for the person.\n\n" + "\n".join(f"- {x}" for x in lines) + "\n")


class Refused(Exception):
    """A JSON-RPC error; `status` is the HTTP status for a client of revision 2026-07-28."""

    def __init__(self, code: int, message: str, status: int = 200, data: dict | None = None):
        super().__init__(message)
        self.status, self.error = status, {"code": code, "message": message} | ({"data": data} if data else {})


def _call(params: dict) -> dict:
    name, args = params.get("name"), params.get("arguments")
    args = {} if args is None else args
    if not isinstance(args, dict):
        raise Refused(-32602, "arguments must be an object")
    if name == "splat_scene_guide":
        text = SKILLS.files[GUIDE + "SKILL.md"][0] + about()
    elif name == "splat_scene_guide_file":
        path = args.get("path")
        if path not in PARTS:   # the model can mend this itself, so it is an answer of the tool and not a protocol error
            return {"content": [{"type": "text", "text": "No such file. Give one of: " + ", ".join(PARTS)}], "isError": True}
        text = SKILLS.files[GUIDE + path][0]
    else:
        raise Refused(-32602, "Unknown tool")
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _skill(params: dict) -> dict:
    entry = SKILLS.entries.get(params.get("uri")) if isinstance(params.get("uri"), str) else None
    if entry is None:
        raise Refused(-32602, "Unknown skill")
    return {"skill": entry, **FRESH}


def _read(params: dict) -> dict:
    uri = params.get("uri")
    if not isinstance(uri, str) or uri not in SKILLS.files:
        raise Refused(-32602, "Unknown resource")
    text, mime = SKILLS.files[uri]
    return {"contents": [{"uri": uri, "mimeType": mime, "text": text}], **FRESH}


def _capabilities() -> dict:
    return {"tools": {}, "resources": {}, "extensions": {SKILLS_EXTENSION: {}}}


def _initialize(params: dict) -> dict:
    asked = params.get("protocolVersion")
    return {"protocolVersion": asked if asked in LEGACY else LEGACY[0], "capabilities": _capabilities(), "serverInfo": SERVER, "instructions": INSTRUCTIONS}


METHODS = {
    "ping": lambda p: {},
    "tools/list": lambda p: {"tools": TOOLS, **FRESH},
    "tools/call": _call,
    "resources/list": lambda p: {"resources": [{"uri": u, "name": u.removeprefix("skill://"), "mimeType": m, "size": len(t.encode())} for u, (t, m) in SKILLS.files.items()], **FRESH},
    "resources/templates/list": lambda p: {"resourceTemplates": [], **FRESH},
    "resources/read": _read,
    "skills/list": lambda p: {"skills": list(SKILLS.entries.values()), **FRESH},
    "skills/get": _skill,
}
ONLY_MODERN = {"server/discover": lambda p: {"supportedVersions": [MODERN], "capabilities": _capabilities(), "instructions": INSTRUCTIONS, **FRESH}}
ONLY_LEGACY = {"initialize": _initialize}
NAMED = {"tools/call": "name", "resources/read": "uri"}   # the header Mcp-Name repeats this parameter


def _header_text(v: str | None) -> str | None:
    if v and v.startswith("=?base64?") and v.endswith("?="):
        try:
            return base64.b64decode(v[9:-2], validate=True).decode("utf-8")
        except (binascii.Error, ValueError):
            return None
    return v


def _is_modern(method: str, params: dict, headers) -> bool:
    """Which generation the request belongs to; raises when its version is unknown or header and body disagree."""
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    said, header = meta.get(META + "protocolVersion"), headers.get("MCP-Protocol-Version")
    if said is None:
        if header is None or header in LEGACY or method == "initialize":
            return False
        if header == MODERN:
            raise Refused(-32602, f"params._meta must hold {META}protocolVersion", 400)
        said = header
    if header != said:
        raise Refused(-32020, "Header mismatch: MCP-Protocol-Version does not match the version in the body", 400)
    if said != MODERN:
        raise Refused(-32022, "Unsupported protocol version", 400, {"supported": [MODERN, *LEGACY], "requested": str(said)[:40]})
    if not isinstance(meta.get(META + "clientCapabilities"), dict):
        raise Refused(-32602, f"params._meta must hold {META}clientCapabilities", 400)
    if headers.get("Mcp-Method") != method:
        raise Refused(-32020, "Header mismatch: Mcp-Method does not match the method in the body", 400)
    if method in NAMED and _header_text(headers.get("Mcp-Name")) != params.get(NAMED[method]):
        raise Refused(-32020, f"Header mismatch: Mcp-Name does not match params.{NAMED[method]}", 400)
    return True


def _client(method: str, params: dict) -> str:
    """The family of the client program, for the daily totals: a word of ours, never the text it sent."""
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    info = params.get("clientInfo") if method == "initialize" else meta.get(META + "clientInfo")
    name = str(info.get("name", "")).lower()[:80] if isinstance(info, dict) else ""
    return next((word for key, word in (("claude", "claude"), ("anthropic", "claude"), ("codex", "codex"), ("openai", "chatgpt"), ("chatgpt", "chatgpt"),
                                        ("cursor", "cursor"), ("visual studio", "vscode"), ("vscode", "vscode"), ("copilot", "vscode"), ("gemini", "gemini"),
                                        ("antigravity", "gemini")) if key in name), "other")


def shallow_json(raw: bytes):
    """json.loads for a body from outside. A deep pile of brackets can overflow the small stack of a thread on Linux and take the whole
    API down before Python raises anything, so the depth is counted first, brackets inside strings left out, in one pass."""
    depth = 0
    for t in re.finditer(rb'"[^"\\]*+(?:\\.[^"\\]*+)*+"?|[\[\]{}]', raw, re.S):
        c = t[0][:1]
        depth += (c in b"[{") - (c in b"]}")
        if depth > MAX_NEST:
            raise ValueError("nested too deep")
    return json.loads(raw)


def origin_ok(origin: str | None) -> bool:
    """Programs send no Origin. A web page of someone else does, and has nothing to do here."""
    return origin is None or origin == OUR_ORIGIN


def answer(headers, raw: bytes) -> tuple[int, dict | None, tuple[str, str] | None]:
    """(HTTP status, JSON answer or None, what to count or None) for the body of one POST."""
    if not origin_ok(headers.get("Origin")):
        return 403, {"jsonrpc": "2.0", "error": {"code": -32600, "message": "Origin not allowed"}}, None
    try:
        msg = shallow_json(raw)
    except (ValueError, RecursionError):
        return 400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, None
    mid = msg.get("id") if isinstance(msg, dict) else None
    good_id = isinstance(mid, (str, int)) and not isinstance(mid, bool)
    method = msg.get("method") if isinstance(msg, dict) else None
    params = msg.get("params", {}) if isinstance(msg, dict) else None
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(method, str) or not isinstance(params, dict) or ("id" in msg and not good_id):
        return 400, {"jsonrpc": "2.0", "id": mid if good_id else None, "error": {"code": -32600, "message": "Invalid request"}}, None
    if "id" not in msg:   # a notification: heard, no answer
        return 202, None, None
    modern = False
    try:
        modern = _is_modern(method, params, headers)
        do = METHODS.get(method) or (ONLY_MODERN if modern else ONLY_LEGACY).get(method)
        if do is None:
            raise Refused(-32601, "Method not found", 404)
        result = do(params)
    except Refused as e:
        # an old client reads 404 as "your session is gone" and 400 as "speak an older version": it gets the plain answer
        status = e.status if modern or e.status == 400 else 200
        return status, {"jsonrpc": "2.0", "id": mid, "error": e.error}, None
    if modern:
        result = {"resultType": "complete", **result, "_meta": {META + "serverInfo": SERVER}}
    count = {"initialize": "mcp_hello", "server/discover": "mcp_hello", "tools/call": "mcp_guide", "skills/get": "mcp_guide"}.get(method)
    return 200, {"jsonrpc": "2.0", "id": mid, "result": result}, (count, _client(method, params)) if count else None

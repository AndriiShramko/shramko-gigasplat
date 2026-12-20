"""Build ``gigasplat/data/worldlabs_api.json`` (spec Appendix B, D14, D20).

Sources: ``docs/research/worldlabs_api_facts.json`` (research, dated) and ``docs/research/atlas-openapi.json``
(API truth, copied verbatim to ``gigasplat/data/atlas-openapi.json``).

Rule: free text becomes a number only through one row of ``ROWS`` (facts path -> data key -> parser ->
expected value); the expected value is the row's test case. Anything the table does not map is written as
unknown (``known: false`` / ``unverified: true``) and is covered by the UNVERIFIED list (Appendix D).

    python -X utf8 tools/build_api_data.py           # write the data file and the OpenAPI copy
    python -X utf8 tools/build_api_data.py --check   # exit 1 if the committed files are stale
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
FACTS = ROOT / "docs" / "research" / "worldlabs_api_facts.json"
OPENAPI = ROOT / "docs" / "research" / "atlas-openapi.json"
OUT = ROOT / "gigasplat" / "data" / "worldlabs_api.json"
OPENAPI_COPY = ROOT / "gigasplat" / "data" / "atlas-openapi.json"

API_PREFIX = "/api/v2"

# Calibration and client defaults are product choices, not API facts (Appendix B).
PRODUCT_DEFAULTS = {
    "k_splats_per_px2": 0.25,
    "roi_share": 0.5,
    "wait_timeout_s": 30,
    "source": "product default",
}


class BuildError(Exception):
    pass


# ---------------------------------------------------------------- parsers (one per kind of text)

def _need_str(v: Any) -> str:
    if not isinstance(v, str):
        raise BuildError(f"expected text, got {type(v).__name__}: {v!r}")
    return v


def _search(pattern: str, v: Any) -> re.Match:
    m = re.search(pattern, _need_str(v))
    if not m:
        raise BuildError(f"pattern {pattern!r} not found in {v!r}")
    return m


def p_str(v: Any) -> str:
    return _need_str(v)


def p_int(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise BuildError(f"expected an integer, got {v!r}")
    return v


def p_header_name(v: Any) -> str:
    """'WLT-Api-Key: <project API key>' -> 'WLT-Api-Key'."""
    return _search(r"^([A-Za-z0-9-]+):", v).group(1)


def p_credits_per_usd(v: Any) -> int:
    """'1000 credits = $1; ...' -> 1000."""
    return int(_search(r"(\d+) credits = \$1\b", v).group(1))


def p_max_chars(v: Any) -> int:
    """'Idempotency-Key (string <=128 chars) ...' -> 128."""
    return int(_search(r"<=\s*(\d+) chars", v).group(1))


def p_resolutions(v: Any) -> list[list[int]]:
    """'1280x720 | 720x1280 | ...' -> [[1280, 720], [720, 1280], ...]."""
    found = re.findall(r"(\d+)x(\d+)", _need_str(v))
    if not found:
        raise BuildError(f"no WxH in {v!r}")
    return [[int(w), int(h)] for w, h in found]


def p_first_resolution(v: Any) -> list[int]:
    m = _search(r"(\d+)x(\d+)", v)
    return [int(m.group(1)), int(m.group(2))]


def p_le(word: str) -> Callable[[Any], int]:
    """'<=11 context and <=32 targets' with word 'targets' -> 32."""
    def parse(v: Any) -> int:
        return int(_search(r"<=\s*(\d+)\s+" + re.escape(word), v).group(1))
    parse.__name__ = f"p_le_{word}"
    return parse


def p_not_resolution(v: Any) -> list[int]:
    """'... and not 720x1280; ...' -> [720, 1280]."""
    m = _search(r"not (\d+)x(\d+)", v)
    return [int(m.group(1)), int(m.group(2))]


def p_approx_int(v: Any) -> int:
    """'depends on context; ~1500 with 8 context frames' -> 1500."""
    return int(_search(r"~\s*(\d+)", v).group(1))


def p_n_views(v: Any) -> int:
    """'14B params, 128 views at 1280x720' -> 128."""
    return int(_search(r"(\d+) views", v).group(1))


def p_range(v: Any) -> list[int]:
    """'2-512' -> [2, 512]."""
    m = _search(r"^\s*(\d+)\s*-\s*(\d+)\b", v)
    return [int(m.group(1)), int(m.group(2))]


def p_range_max(v: Any) -> int:
    """'OrientedBoundingBox or 1-16 of them ...' -> 16."""
    return int(_search(r"\b(\d+)\s*-\s*(\d+)\s+of them", v).group(2))


def p_min_max_items(v: Any) -> list[int]:
    """OpenAPI array schema -> [minItems, maxItems]."""
    if not isinstance(v, dict) or "minItems" not in v or "maxItems" not in v:
        raise BuildError(f"expected an array schema with minItems/maxItems, got {v!r}")
    return [p_int(v["minItems"]), p_int(v["maxItems"])]


def p_first_plus_next(v: Any) -> dict[str, int]:
    """'40 + 8' -> first frame 40, each next frame 8 (never their sum)."""
    m = _search(r"^\s*(\d+)\s*\+\s*(\d+)\s*$", v)
    return {"credits_first": int(m.group(1)), "credits_each_next": int(m.group(2))}


def p_unpublished(v: Any) -> None:
    """Text that says the number is not public -> None (unknown). Any other text is an error."""
    if re.search(r"unverified|unpublished", _need_str(v), re.IGNORECASE):
        return None
    raise BuildError(f"expected an 'unpublished'/'UNVERIFIED' note, got {v!r}")


# ---------------------------------------------------------------- the table

@dataclass(frozen=True)
class Row:
    source: str          # "facts" | "openapi"
    path: str            # dotted; list items by selector "name[field=value]"
    key: tuple           # data key (tuple: price keys contain dots)
    parser: Callable[[Any], Any]
    expected: Any


GEN = "endpoints[path=/api/v2/tasks:atlasGenerate]"
CHISEL = "endpoints[path=/api/v2/tasks:atlasChisel]"
I2P = "endpoints[path=/api/v2/tasks:images2PosedRGBD]"
P2S = "endpoints[path=/api/v2/tasks:posedImages2Splats]"

ROWS: list[Row] = [
    Row("facts", "api.base_url", ("base_url",), p_str, "https://api.atlas.worldlabs.ai/api/v2"),
    Row("facts", "api.auth_header", ("auth_header",), p_header_name, "WLT-Api-Key"),
    Row("facts", "pricing.credit_to_usd.atlas", ("credits_per_usd",), p_credits_per_usd, 1000),
    Row("facts", f"{I2P}.limits.targetResolution", ("limits", "resolutions"), p_resolutions,
        [[1280, 720], [720, 1280], [960, 720], [528, 704]]),
    Row("facts", "detail_caps.max_generated_view_resolution.value", ("limits", "default_resolution"),
        p_first_resolution, [1280, 720]),
    Row("facts", f"{CHISEL}.request.targetFrames", ("limits", "chisel_resolution"), p_first_resolution, [1280, 720]),
    Row("facts", f"{GEN}.limits.in_call_depth", ("limits", "generate_depth_max_context"), p_le("context"), 11),
    Row("facts", f"{GEN}.limits.in_call_depth", ("limits", "generate_depth_max_targets"), p_le("targets"), 32),
    Row("facts", f"{GEN}.limits.in_call_depth", ("limits", "generate_depth_forbidden_resolution"),
        p_not_resolution, [720, 1280]),
    Row("facts", f"{GEN}.limits.targets_per_request", ("limits", "generate_targets_8_context_approx"),
        p_approx_int, 1500),
    Row("facts", "detail_caps.model_native_context.value", ("limits", "long_rollout_max_views"), p_n_views, 128),
    Row("facts", f"{CHISEL}.limits.rollout_budget_views_per_request", ("limits", "chisel_max_slots"), p_int, 128),
    Row("facts", "detail_caps.frames_per_reconstruction.refined", ("limits", "recon_frames_refined"), p_range,
        [2, 512]),
    Row("facts", "detail_caps.frames_per_reconstruction.draft", ("limits", "recon_frames_draft"), p_range, [2, 32]),
    Row("facts", f"{P2S}.request.regionOfInterest", ("limits", "roi_max_boxes"), p_range_max, 16),
    Row("facts", "detail_caps.splats_per_reconstruction.value", ("limits", "splats_per_run"), p_int, 2000000),
    Row("facts", f"{I2P}.limits.images", ("limits", "images2posed_frames"), p_range, [1, 64]),
    Row("openapi", "components.schemas.AtlasComposePromptRequest.properties.frames", ("limits", "compose_frames"),
        p_min_max_items, [1, 32]),
    Row("facts", "api.idempotency_header", ("limits", "idempotency_key_max"), p_max_chars, 128),
    Row("facts", f"{CHISEL}.limits.views_per_target_with_depth_or_image",
        ("slots", "atlasChisel", "target_with_depth_or_image"), p_int, 4),
    Row("facts", f"{CHISEL}.limits.views_per_camera_only_target", ("slots", "atlasChisel", "target_camera_only"),
        p_int, 1),
    Row("facts", f"{CHISEL}.limits.views_per_context_photo", ("slots", "atlasChisel", "context"), p_int, 1),
    Row("facts", f"{CHISEL}.limits.rollout_budget_views_per_request", ("slots", "atlasChisel", "max"), p_int, 128),
    Row("facts", "pricing.posedImages2Splats_refined.credits", ("prices", "posedImages2Splats.refined", "credits"),
        p_int, 5000),
    Row("facts", "pricing.posedImages2Splats_draft.credits", ("prices", "posedImages2Splats.draft", "credits"),
        p_int, 500),
    Row("facts", "pricing.atlasGenerate_per_frame.credits", ("prices", "atlasGenerate"), p_first_plus_next,
        {"credits_first": 40, "credits_each_next": 8}),
    Row("facts", "pricing.atlasGenerate_per_frame.with_depth", ("prices", "atlasGenerate.returnDepth", "credits"),
        p_unpublished, None),
    Row("facts", "pricing.atlasChisel.usd", ("prices", "atlasChisel", "credits"), p_unpublished, None),
    Row("facts", "pricing.images2PosedRGBD.usd", ("prices", "images2PosedRGBD", "credits"), p_unpublished, None),
]

# Price keys and their billing unit. A key without a numeric row stays unknown (Appendix B, D20).
PRICE_KEYS: dict[str, str] = {
    "posedImages2Splats.refined": "run",
    "posedImages2Splats.draft": "run",
    "atlasGenerate": "request",
    "atlasGenerate.returnDepth": "slot",
    "atlasChisel": "slot",
    "images2PosedRGBD": "slot",
    "atlasComposePrompt": "slot",
}
UNKNOWN_PRICE_NOTE = "unpublished: per-task prices are only in the signed-in platform (U2)"

# Our names -> (method, OpenAPI path). Schemas are read from the OpenAPI file.
ENDPOINTS: dict[str, tuple[str, str]] = {
    "health": ("GET", "/api/v2/health"),
    "assets.create": ("POST", "/api/v2/assets"),
    "assets.get": ("GET", "/api/v2/assets/{asset}"),
    "assets.createUploadUrl": ("POST", "/api/v2/assets/{asset}:createUploadUrl"),
    "assets.completeUpload": ("POST", "/api/v2/assets/{asset}:completeUpload"),
    "assets.createReadUrl": ("POST", "/api/v2/assets/{asset}:createReadUrl"),
    "operations.list": ("GET", "/api/v2/operations"),
    "operations.get": ("GET", "/api/v2/operations/{operation}"),
    "operations.wait": ("POST", "/api/v2/operations/{operation}:wait"),
    "operations.cancel": ("POST", "/api/v2/operations/{operation}:cancel"),
    "images2PosedRGBD": ("POST", "/api/v2/tasks:images2PosedRGBD"),
    "atlasComposePrompt": ("POST", "/api/v2/tasks:atlasComposePrompt"),
    "atlasGenerate": ("POST", "/api/v2/tasks:atlasGenerate"),
    "atlasChisel": ("POST", "/api/v2/tasks:atlasChisel"),
    "posedImages2Splats": ("POST", "/api/v2/tasks:posedImages2Splats"),
}

FREE = ["health", "assets.*", "operations.*"]

# Slot rules the facts do not give (Appendix B): written as unverified.
UNMAPPED_SLOTS = {
    "atlasGenerate": {"formula": "targets+context", "unverified": True},
    "images2PosedRGBD": {"per_frame": 1, "unverified": True},
    "atlasComposePrompt": {"per_frame": 1, "unverified": True},
}

# Appendix D of docs/build-spec.md.
UNVERIFIED = [
    {"id": "U1", "what": "images2PosedRGBD output is metric (default scale_hint.factor 1.0)", "experiment": "E1"},
    {"id": "U2", "what": "API prices of atlasGenerate with depth, atlasChisel, images2PosedRGBD, atlasComposePrompt; "
                         "enhancePrompt false bills nothing extra (default 40 x slots, printed >=)", "experiment": "E0, E1"},
    {"id": "U3", "what": "atlasGenerate press price 40 + 8 (known, low-medium)", "experiment": "E1"},
    {"id": "U4", "what": "atlasGenerate slot formula targets + context", "experiment": "E1"},
    {"id": "U5", "what": "roi_share 0.5 and whether ROI densifies the box", "experiment": "E2"},
    {"id": "U6", "what": "k splats per px^2 = 0.25", "experiment": "E2"},
    {"id": "U7", "what": "ROI halfExtents in metres vs world units when factor != 1", "experiment": "E2"},
    {"id": "U8", "what": "Atlas SPZ axes and version vs the camera frame (read v2-v3, as stored)", "experiment": "E1"},
    {"id": "U9", "what": "Refined output splat count ~2,000,000", "experiment": "E2"},
    {"id": "U10", "what": "Renders of the previous level accepted and useful as context", "experiment": "E1, E3"},
    {"id": "U11", "what": "long-rollout automatic depth step beyond 32 targets; long_rollout_max_views 128",
     "experiment": "E1"},
    {"id": "U12", "what": "EXR channel name of Atlas depth (Z, else the only channel)", "experiment": "E1"},
    {"id": "U13", "what": "GET /operations and /assets are free", "experiment": "E0"},
    {"id": "U14", "what": "Idempotency-Key retention time (journal is the source of truth)",
     "experiment": "not tested live"},
    {"id": "U15", "what": "Blender Z pass on splat point clouds (voxel-mesh fallback)", "experiment": "S6"},
    {"id": "U16", "what": "Blender Lab MCP URL and version", "experiment": "S8 docs"},
]


# ---------------------------------------------------------------- resolution and provenance

_SELECTOR = re.compile(r"^(?P<name>[^\[]+)\[(?P<field>[^=\]]+)=(?P<value>[^\]]+)\]$")


def _split(path: str) -> list[str]:
    parts, buf, depth = [], "", 0
    for ch in path:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "." and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return parts


def resolve(doc: Any, path: str) -> tuple[Any, list[Any]]:
    """Value at ``path`` and the chain of containers from the root to the value's parent."""
    chain = [doc]
    cur = doc
    for part in _split(path):
        m = _SELECTOR.match(part)
        if m:
            items = cur[m["name"]]
            hits = [it for it in items if isinstance(it, dict) and str(it.get(m["field"])) == m["value"]]
            if len(hits) != 1:
                raise BuildError(f"selector {part!r} matched {len(hits)} items")
            cur = hits[0]
        else:
            if not isinstance(cur, dict) or part not in cur:
                raise BuildError(f"path {path!r}: no key {part!r}")
            cur = cur[part]
        chain.append(cur)
    return cur, chain[:-1]


def provenance(row: Row, facts: dict) -> dict:
    """{url, checked, inherited}: nearest container with its own source_url / checked (Appendix B)."""
    if row.source == "openapi":
        return {"url": facts["schemas"]["openapi_url"], "checked": facts["schemas"]["checked"], "inherited": False}
    _, chain = resolve(facts, row.path)
    containers = [c for c in reversed(chain) if isinstance(c, dict)]
    own = containers[0]
    url = next((c["source_url"] for c in containers if "source_url" in c), None)
    checked = next((c["checked"] for c in containers if "checked" in c), None)
    if url is None:  # the facts root: primary source named in _meta
        url = facts["products"][0]["docs"]
    if checked is None:
        checked = facts["_meta"]["checked"]
    inherited = not ("source_url" in own and "checked" in own)
    return {"url": url, "checked": checked, "inherited": inherited}


def parse_row(row: Row, facts: dict, openapi: dict) -> Any:
    doc = facts if row.source == "facts" else openapi
    value, _ = resolve(doc, row.path)
    return row.parser(value)


def _set(out: dict, key: tuple, value: Any) -> None:
    cur = out
    for k in key[:-1]:
        cur = cur.setdefault(k, {})
    if isinstance(value, dict) and isinstance(cur.get(key[-1]), dict):
        cur[key[-1]].update(value)
    else:
        cur[key[-1]] = value


def _confidence(row: Row, facts: dict) -> str:
    _, chain = resolve(facts, row.path)
    own = chain[-1]
    text = own.get("confidence", "none") if isinstance(own, dict) else "none"
    return text.split()[0]


# ---------------------------------------------------------------- build

def build(facts: dict, openapi: dict) -> dict:
    paths = openapi["paths"]
    endpoints = {}
    for name, (method, path) in ENDPOINTS.items():
        op = paths.get(path, {}).get(method.lower())
        if op is None:
            raise BuildError(f"{method} {path} not in the OpenAPI file")

        def ref(schema: dict) -> str | None:
            r = schema.get("$ref")
            return r.rsplit("/", 1)[-1] if r else None

        req = ref(op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {}))
        resp = None
        for code, r in sorted(op.get("responses", {}).items()):
            if code.startswith("2"):
                resp = ref(r.get("content", {}).get("application/json", {}).get("schema", {}))
                break
        endpoints[name] = {"method": method, "path": path[len(API_PREFIX):], "request_schema": req,
                           "response_schema": resp}

    unknown_source = facts["pricing"]["credit_to_usd"]["source_url"]
    out: dict = {
        "schema_version": 1,
        "checked": facts["_meta"]["checked"],
        "source": ["docs/research/worldlabs_api_facts.json", "docs/research/atlas-openapi.json"],
        "base_url": None,
        "auth_header": None,
        "credits_per_usd": None,
        "endpoints": endpoints,
        "free": list(FREE),
        "limits": {},
        "slots": {"atlasChisel": {}, **copy.deepcopy(UNMAPPED_SLOTS)},
        "prices": {k: {"credits": None, "unit": unit, "known": False, "confidence": "none",
                       "source": unknown_source, "note": UNKNOWN_PRICE_NOTE} for k, unit in PRICE_KEYS.items()},
        "unknown_price_rule": {"credits_per_slot": None,
                               "basis": "atlasGenerate first frame, highest known generation price per view"},
        "mock_prices": {},
        "calibration": {k: PRODUCT_DEFAULTS[k] for k in ("k_splats_per_px2", "roi_share", "source")},
        "sources": {},
        "unverified": copy.deepcopy(UNVERIFIED),
    }
    for row in ROWS:
        value = parse_row(row, facts, openapi)
        if value != row.expected:
            raise BuildError(f"row {row.path} -> {'.'.join(row.key)}: parsed {value!r}, expected {row.expected!r}")
        _set(out, row.key, value)
        prov = provenance(row, facts)
        out["sources"][".".join(row.key)] = prov
        if row.key[0] == "prices" and value is not None:
            entry = out["prices"][row.key[1]]
            entry.update(known=True, confidence=_confidence(row, facts), source=prov["url"])
            entry.pop("note", None)

    out["limits"]["wait_timeout_s"] = PRODUCT_DEFAULTS["wait_timeout_s"]
    out["sources"]["limits.wait_timeout_s"] = {"url": PRODUCT_DEFAULTS["source"], "checked": facts["_meta"]["checked"],
                                               "inherited": False}
    out["sources"]["calibration"] = {"url": PRODUCT_DEFAULTS["source"], "checked": facts["_meta"]["checked"],
                                     "inherited": False}
    gen = out["prices"]["atlasGenerate"]
    out["unknown_price_rule"]["credits_per_slot"] = gen["credits_first"]
    out["limits"] = dict(sorted(out["limits"].items()))
    out["mock_prices"] = {k: {**copy.deepcopy(v), "unit": "mock_credit"} for k, v in out["prices"].items()}
    return out


def render(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed outputs differ from a fresh build")
    args = ap.parse_args(argv)
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    openapi_bytes = OPENAPI.read_bytes()
    text = render(build(facts, json.loads(openapi_bytes)))
    if args.check:
        stale = []
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            stale.append(str(OUT.relative_to(ROOT)))
        if not OPENAPI_COPY.exists() or OPENAPI_COPY.read_bytes() != openapi_bytes:
            stale.append(str(OPENAPI_COPY.relative_to(ROOT)))
        print("stale: " + ", ".join(stale) if stale else "up to date")
        return 1 if stale else 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    OPENAPI_COPY.write_bytes(openapi_bytes)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(ROWS)} rows) and {OPENAPI_COPY.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

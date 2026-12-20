"""In-process Atlas mock (spec §5.1): an ``httpx.MockTransport`` with in-memory assets and operations.

Routes are the OpenAPI ``paths`` of ``gigasplat/data/atlas-openapi.json``; every JSON body is validated (Draft 2020-12)
against the route's request schema → 422 ``HTTPValidationError`` on mismatch (``additionalProperties: false``
catches typos), and with ``check_responses`` every 2xx JSON answer of the mock is validated against the route's
response schema too (a mock bug raises). API routes need the key header; the upload and read URLs
(``https://mock.invalid/...``, same transport) refuse it.

Behaviour: ``images2PosedRGBD`` → the synthetic input camera (at ``targetResolution``) and a numpy depth render;
Outputs depend on the body with every ``assetId`` replaced by the sha256 of its bytes (``content``), never on asset ids,
so a resumed run that re-uploads its frames under new ids gets the same outputs.
``atlasComposePrompt`` → ``enhancedPrompt = "mock:<sha8 of the content>"``; ``atlasGenerate``/``atlasChisel`` → JPEG
and (``returnDepth``) EXR renders of the scene splats at the target cameras, rendered at 1/``render_downscale``
of the size and repeated up; ``posedImages2Splats`` → SPZ v2 of ``splats_per_run`` splats drawn from the scene inside
the ROI (whole scene without one), under ``refinedSplats["<count>"]`` or ``draftSplat`` (``refine: false``).
Operations finish after ``polls_until_done`` polls (wait or GET). ``inject(task, status)`` queues errors per task
(402, 422, 429 + ``Retry-After``, 500, or ``"op_error"`` for an operation that ends with an error). Same
``Idempotency-Key`` → same operation; ``posts_by_key`` / ``posts_by_task`` count every task POST.
"""
from __future__ import annotations

import hashlib
import io
import itertools
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import httpx
import numpy as np
from jsonschema import Draft202012Validator

from gigasplat.api import convert
from gigasplat.geometry import spz
from gigasplat.geometry.camera import Camera
from gigasplat.geometry.exr import write_depth
from gigasplat.geometry.render import render_scaled
from gigasplat.jobs.prices import api_data, openapi

FILE_HOST = "mock.invalid"
EXPIRES = "2099-01-01T00:00:00Z"
OWNER = "mock-owner"
DEFAULT_SPLATS_PER_RUN = 200_000
HTTP_METHODS = ("get", "post", "put", "delete", "patch")
TASKS = ("images2PosedRGBD", "atlasComposePrompt", "atlasGenerate", "atlasChisel", "posedImages2Splats")

_VALIDATORS: dict[str, Draft202012Validator] = {}


def validator(schema: dict) -> Draft202012Validator:
    """A validator for an OpenAPI schema fragment (``$ref`` into ``#/components/schemas``)."""
    key = json.dumps(schema, sort_keys=True)
    v = _VALIDATORS.get(key)
    if v is None:
        v = _VALIDATORS[key] = Draft202012Validator({**schema, "components": openapi()["components"]})
    return v


def schema_errors(schema: dict, instance) -> list[dict]:
    """``ValidationError`` items (loc, msg, type) of ``instance`` against ``schema``; empty = valid."""
    errs = sorted(validator(schema).iter_errors(instance), key=lambda e: (list(map(str, e.absolute_path)), e.message))
    return [{"loc": ["body", *e.absolute_path], "msg": e.message, "type": str(e.validator)} for e in errs]


def component(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def _json_schema(node: dict | None) -> dict | None:
    return ((node or {}).get("content") or {}).get("application/json", {}).get("schema")


@dataclass
class Route:
    method: str
    template: str
    regex: re.Pattern
    op: dict

    @property
    def request_schema(self) -> dict | None:
        return _json_schema(self.op.get("requestBody"))

    def response_schema(self, status: int) -> dict | None:
        return _json_schema(self.op.get("responses", {}).get(str(status)))


def routes() -> list[Route]:
    out = []
    for path, ops in openapi()["paths"].items():
        pattern = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/:]+)", re.escape(path))
        for method, op in ops.items():
            if method in HTTP_METHODS:
                out.append(Route(method.upper(), path, re.compile(pattern), op))
    return out


def _asset_ids(node) -> list[str]:
    if isinstance(node, dict):
        out = [node["assetId"]] if isinstance(node.get("assetId"), str) else []
        for v in node.values():
            out += _asset_ids(v)
        return out
    if isinstance(node, list):
        return [a for v in node for a in _asset_ids(v)]
    return []


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def _error(status: int, detail, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json={"detail": detail}, headers=headers)


class MockAtlas:
    def __init__(self, splats=None, *, density_per_m2: float = 20.0, seed: int = 0,
                 splats_per_run: int = DEFAULT_SPLATS_PER_RUN, polls_until_done: int = 1, input_camera=None,
                 render_downscale: int = 8, check_responses: bool = True):
        self._splats = splats
        self.density_per_m2, self.seed = density_per_m2, seed
        self.splats_per_run = int(splats_per_run)
        self.polls_until_done = int(polls_until_done)
        self._input_camera = input_camera
        self.render_downscale = int(render_downscale)
        self.check_responses = check_responses
        self.key_header = api_data()["auth_header"]
        self.prefix = httpx.URL(api_data()["base_url"]).path.rstrip("/")
        self.routes = routes()
        self.assets: dict[str, dict] = {}
        self.operations: dict[str, dict] = {}
        self.ops_by_key: dict[str, str] = {}
        self.posts_by_key: Counter = Counter()
        self.posts_by_task: Counter = Counter()
        self.requests: list[dict] = []  # method, host, path, headers (lower-case, key value masked), body
        self._errors: dict[str, list] = defaultdict(list)
        self._ids = itertools.count(1)
        self._tmp = tempfile.TemporaryDirectory(prefix="gigasplat-mock-")
        self.transport = httpx.MockTransport(self.handle)

    # ---- scene ----

    @property
    def splats(self):
        if self._splats is None:
            from gigasplat.examples.synthetic_canal import make_canal

            self._splats = make_canal(self.density_per_m2, self.seed)
        return self._splats

    @property
    def input_camera(self) -> Camera:
        if self._input_camera is None:
            from gigasplat.examples.synthetic_canal import input_camera

            self._input_camera = input_camera()
        return self._input_camera

    # ---- test hooks ----

    def inject(self, task: str, status, *, retry_after: float | None = None, times: int = 1,
               message: str = "injected") -> None:
        if task not in TASKS:
            raise ValueError(f"unknown task {task!r}")
        self._errors[task] += [(status, retry_after, message)] * times

    def task_requests(self, task: str) -> list[dict]:
        return [r for r in self.requests if r["path"] == f"{self.prefix}/tasks:{task}"]

    # ---- dispatch ----

    def handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        content = request.content
        try:
            body = json.loads(content) if content else None
        except ValueError:
            body = ValueError
        headers = {k.lower(): ("***" if k.lower() == self.key_header.lower() else v) for k, v in request.headers.items()}
        self.requests.append({"method": request.method, "host": request.url.host, "path": request.url.path,
                              "headers": headers, "body": None if body is ValueError else body})
        if request.url.host == FILE_HOST:
            return self._file(request, headers)
        for route in self.routes:
            m = route.regex.fullmatch(request.url.path)
            if m and route.method == request.method:
                break
        else:
            return _error(404, f"no route {request.method} {request.url.path}")
        if self.key_header.lower() not in headers:
            return _error(401, "missing API key")
        task = route.template.split("/tasks:", 1)[1] if "/tasks:" in route.template else None
        if task:
            self.posts_by_task[task] += 1
            if headers.get("idempotency-key"):
                self.posts_by_key[headers["idempotency-key"]] += 1
        if body is ValueError:
            return _error(422, [{"loc": ["body"], "msg": "invalid JSON", "type": "json"}])
        schema = route.request_schema
        if schema is not None:
            if body is None and route.op["requestBody"].get("required"):
                return _error(422, [{"loc": ["body"], "msg": "body required", "type": "missing"}])
            errs = schema_errors(schema, body) if body is not None else []
            if errs:
                return _error(422, errs)
        if task:
            status, payload, extra = self._task(task, headers.get("idempotency-key"), body)
        else:
            status, payload, extra = self._api(request.method, route.template, m.groupdict(), body, request)
        if status < 300 and self.check_responses:
            rs = route.response_schema(status)
            errs = schema_errors(rs, payload) if rs is not None else []
            if errs:
                raise AssertionError(f"mock answer of {route.method} {route.template} breaks its schema: {errs[:3]}")
        return httpx.Response(status, json=payload, headers=extra) if status < 300 else _error(status, payload, extra)

    # ---- assets and files ----

    def content(self, node):
        """``node`` with every known ``assetId`` replaced by ``sha256:<hash of the asset's bytes>``."""
        if isinstance(node, dict):
            return {k: ("sha256:" + hashlib.sha256(self.assets[v]["data"] or b"").hexdigest()
                        if k == "assetId" and isinstance(v, str) and v in self.assets else self.content(v))
                    for k, v in node.items()}
        if isinstance(node, list):
            return [self.content(v) for v in node]
        return node

    def _new_id(self, kind: str) -> str:
        return f"{kind}_{next(self._ids):06d}"

    def add_asset(self, data: bytes, mime: str, name: str, width: int | None = None,
                  height: int | None = None) -> str:
        aid = self._new_id("asset")
        self.assets[aid] = {"id": aid, "displayName": name, "mimeType": mime, "state": "READY", "data": data,
                            "width": width, "height": height}
        return aid

    def _asset_json(self, a: dict) -> dict:
        return {k: a[k] for k in ("id", "displayName", "mimeType", "state")} | {
            k: a[k] for k in ("width", "height") if a.get(k) is not None}

    def _file(self, request: httpx.Request, headers: dict) -> httpx.Response:
        parts = request.url.path.strip("/").split("/")
        if len(parts) != 2 or parts[1] not in self.assets:
            return _error(404, "no such file")
        if self.key_header.lower() in headers:
            return _error(400, "do not send the API key to a file URL")
        a = self.assets[parts[1]]
        if parts[0] == "upload" and request.method == "PUT":
            if len(request.content) != a.get("expected_length"):
                return _error(400, f"length {len(request.content)} != declared {a.get('expected_length')}")
            a["data"] = request.content
            return httpx.Response(200)
        if parts[0] == "read" and request.method == "GET":
            if a["state"] != "READY":
                return _error(409, "asset not ready")
            return httpx.Response(200, content=a["data"], headers={"Content-Type": a["mimeType"]})
        return _error(405, "method not allowed")

    def _api(self, method: str, template: str, params: dict, body, request) -> tuple[int, dict, dict | None]:
        t = template[len(self.prefix):]
        if t == "/health":
            return 200, {"status": "ok"}, None
        if t == "/assets" and method == "POST":
            aid = self._new_id("asset")
            self.assets[aid] = {"id": aid, "displayName": body["asset"].get("displayName"),
                                "mimeType": "application/octet-stream", "state": "CREATED", "data": None}
            return 201, self._asset_json(self.assets[aid]), None
        if t.startswith("/assets/{asset}"):
            a = self.assets.get(params["asset"])
            if a is None:
                return 404, f"no asset {params['asset']}", None
            if t == "/assets/{asset}" and method == "GET":
                return 200, self._asset_json(a), None
            if t == "/assets/{asset}:createUploadUrl":
                a.update(state="UPLOADING", mimeType=body["contentType"], expected_length=body["contentLength"])
                return 200, {"uploadUrl": f"https://{FILE_HOST}/upload/{a['id']}", "method": "PUT",
                             "headers": {"Content-Type": body["contentType"]}, "expiresAt": EXPIRES}, None
            if t == "/assets/{asset}:completeUpload":
                if a.get("data") is None:
                    return 409, "nothing uploaded", None
                a.update(state="READY", width=body.get("width"), height=body.get("height"))
                return 200, self._asset_json(a), None
            if t == "/assets/{asset}:createReadUrl":
                if a["state"] != "READY":
                    return 409, "asset not ready", None
                return 200, {"readUrl": f"https://{FILE_HOST}/read/{a['id']}", "expiresAt": EXPIRES}, None
        if t == "/operations" and method == "GET":
            n = int(request.url.params.get("pageSize", 10))
            ops = [self._op_json(o, listed=True) for o in list(self.operations.values())[::-1][:n]]
            return 200, {"operations": ops}, None
        if t.startswith("/operations/{operation}"):
            o = self.operations.get(params["operation"])
            if o is None:
                return 404, f"no operation {params['operation']}", None
            if t in ("/operations/{operation}", "/operations/{operation}:wait"):
                self._poll(o)
                return 200, self._op_json(o), None
            if t == "/operations/{operation}:cancel":
                if not o["done"]:
                    o.update(done=True, error={"code": 1, "message": "cancelled"}, response=None)
                return 200, self._op_json(o), None
        return 501, f"{method} {template} is not mocked", None

    # ---- operations ----

    def _op_json(self, o: dict, listed: bool = False) -> dict:
        d = {"id": o["id"], "ownerId": OWNER, "name": f"operations/{o['id']}", "done": o["done"],
             "error": o["error"], "metadata": {"task": o["task"]}, "createdAtSecs": o["created"]}
        if not listed:
            d["response"] = o["response"]
        return d

    def _poll(self, o: dict) -> None:
        o["polls"] += 1
        if not o["done"] and o["polls"] >= self.polls_until_done:
            o["done"] = True
            if o["fail"]:
                o["error"] = {"code": 13, "message": o["fail"]}
            else:
                o["response"] = o["pending"]

    def _task(self, task: str, key: str | None, body: dict) -> tuple[int, dict, dict | None]:
        if self._errors[task]:
            status, retry_after, message = self._errors[task].pop(0)
            if status != "op_error":
                extra = {"Retry-After": f"{retry_after:g}"} if retry_after is not None else None
                return int(status), message, extra
            fail = message
        else:
            fail = None
        missing = [a for a in _asset_ids(body) if self.assets.get(a, {}).get("state") != "READY"]
        if missing:
            return 422, [{"loc": ["body"], "msg": f"unknown or not ready assets: {missing[:5]}", "type": "asset"}], None
        if key and key in self.ops_by_key:
            return 201, self._op_json(self.operations[self.ops_by_key[key]]), None
        pending = None if fail else getattr(self, f"_do_{task}")(body)
        oid = self._new_id("op")
        o = {"id": oid, "task": task, "polls": 0, "done": False, "error": None, "response": None,
             "pending": pending, "fail": fail, "created": len(self.operations), "key": key, "body": body}
        self.operations[oid] = o
        if key:
            self.ops_by_key[key] = oid
        if self.polls_until_done <= 0:
            self._poll(o)
        return 201, self._op_json(o), None

    # ---- task outputs ----

    def _render(self, cam: Camera) -> tuple[np.ndarray, np.ndarray]:
        """(RGB uint8 H×W×3, depth float32 H×W) at the camera size, rendered at 1/render_downscale (radius cap
        64/k px, the full-size cap)."""
        rgb, depth = render_scaled(self.splats, cam, self.render_downscale)
        return np.clip(np.rint(rgb * 255), 0, 255).astype(np.uint8), depth.astype(np.float32)

    def _jpeg(self, rgb: np.ndarray, name: str) -> str:
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, "JPEG", quality=90)
        return self.add_asset(buf.getvalue(), "image/jpeg", name, rgb.shape[1], rgb.shape[0])

    def _exr(self, depth: np.ndarray, name: str) -> str:
        path = Path(self._tmp.name) / f"{next(self._ids)}.exr"
        write_depth(path, depth)
        data = path.read_bytes()
        path.unlink()
        return self.add_asset(data, "image/x-exr", name, depth.shape[1], depth.shape[0])

    def _frame(self, camera: dict, return_depth: bool, name: str) -> dict:
        rgb, depth = self._render(convert.pinhole_to_camera(camera))
        out = {"imageAsset": {"assetId": self._jpeg(rgb, f"{name}.jpg")}, "camera": camera}
        if return_depth:
            out["depth"] = {"depthAsset": {"assetId": self._exr(depth, f"{name}.exr")}}
        return out

    def _do_images2PosedRGBD(self, body: dict) -> dict:
        c = self.input_camera
        w, h = body.get("targetResolution") or (c.width, c.height)
        cam = Camera(c.id, c.level, c.c2w, c.fx * w / c.width, c.fy * h / c.height, c.cx * w / c.width,
                     c.cy * h / c.height, int(w), int(h))
        rgb, depth = self._render(cam)
        v, u = np.nonzero(np.isfinite(depth))
        if v.size:
            z = depth[v, u].astype(np.float64)
            local = np.stack([(u + 0.5 - cam.cx) / cam.fx * z, -(v + 0.5 - cam.cy) / cam.fy * z, -z], 1)
            centroid = (local @ cam.c2w[:3, :3].T + cam.c2w[:3, 3]).mean(0)
        else:
            centroid = cam.c2w[:3, 3]
        frames = []
        for i, f in enumerate(body["frames"]):
            frames.append({"imageAsset": f["imageAsset"],
                           "camera": convert.camera_to_pinhole(cam).model_dump(mode="json"),
                           "depth": {"depthAsset": {"assetId": self._exr(depth, f"input-{i}-depth.exr")}},
                           "centroidWorld": [float(x) for x in centroid]})
        return {"frames": frames}

    def _do_atlasComposePrompt(self, body: dict) -> dict:
        return {"enhancedPrompt": f"mock:{_sha(self.content(body))[:8]}",
                "frames": [{"caption": json.dumps({"frame": i})} for i in range(len(body["frames"]))]}

    def _do_atlasGenerate(self, body: dict) -> dict:
        rd = bool(body.get("returnDepth", False))
        return {"frames": [self._frame(c, rd, f"gen-{i}") for i, c in enumerate(body["targetCameras"])],
                "promptUsed": body.get("prompt")}

    def _do_atlasChisel(self, body: dict) -> dict:
        rd = bool(body.get("returnDepth", False))
        return {"frames": [self._frame(t["camera"], rd, f"chisel-{i}") for i, t in enumerate(body["targetFrames"])],
                "promptUsed": body.get("prompt")}

    def _do_posedImages2Splats(self, body: dict) -> dict:
        s = self.splats
        roi = body.get("regionOfInterest")
        boxes = [] if roi is None else (roi if isinstance(roi, list) else [roi])
        inside = np.ones(len(s.pos), bool) if not boxes else np.any(
            [convert.roi_contains(b, s.pos) for b in boxes], axis=0)
        idx = np.nonzero(inside)[0]
        rng = np.random.default_rng(int(_sha(self.content(body))[:8], 16))
        count = self.splats_per_run if idx.size else 0
        sel = rng.choice(idx, size=count, replace=count > idx.size) if count else idx
        aid = self.add_asset(spz.encode(s.take(np.sort(sel))), "application/octet-stream", "splats.spz")
        if body.get("refine", True):
            return {"refinedSplats": {str(count): {"assetId": aid}}}
        return {"draftSplat": {"assetId": aid}}

"""Atlas HTTP client (spec §5.2, §6 errors, Appendix C).

Endpoints and limits come from ``gigasplat/data/worldlabs_api.json``. Every API call carries the profile key in the
``auth_header``; upload and download URLs are called by a second client that never has the key. Task POSTs carry
``Idempotency-Key`` (the journal key) and go through ``jobs.journal.execute`` (write-ahead journal + budget guard)
in ``run_task``. One task in flight per profile within a process (a thread lock per profile name); across processes
``run_scene`` holds one lock file per project (``jobs/lock.py``).

Errors (§6): 402 → failed, the run stops (``RunStopped``; also 401 and 403: every later call would fail the same
way); 422 and other 4xx → failed, no retry; 429 → wait ``Retry-After`` (default 10 s), same key, at most 5 tries;
5xx / timeout / transport error → same key, backoff 2, 4, 8, 16, 32 s. Retries exhausted raise ``TransientError``
and leave the journal at ``submitting`` (a POST) or ``submitted`` (a wait), so a resume repeats the same key.
"""
from __future__ import annotations

import base64
import re
import threading
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable

import httpx
from pydantic import BaseModel

from gigasplat.api import models as M
from gigasplat.api.assets import AssetCache, LocalAsset, sha256_bytes
from gigasplat.jobs import journal as J
from gigasplat.jobs.budget import BudgetGuard
from gigasplat.jobs.prices import api_data
from gigasplat.jobs.profiles import SecretKey

IDEMPOTENCY_HEADER = "Idempotency-Key"
STOP_CODES = frozenset({"401", "402", "403"})
RETRY_AFTER_DEFAULT_S = 10.0
MAX_429_TRIES = 5
BACKOFF_S = (2, 4, 8, 16, 32)

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


class AtlasError(Exception):
    def __init__(self, message: str, status: int | str | None = None):
        self.status = status
        super().__init__(message)


class TransientError(AtlasError):
    """429 / 5xx / timeout retries exhausted; safe to resume with the same key."""


class RunStopped(AtlasError):
    """A task POST got 401, 402 or 403: the run must stop (journal line ``failed``)."""

    def __init__(self, line: dict, message: str | None = None):
        self.line = line
        super().__init__(message or f"run stopped: {line.get('task')} {line.get('request_id')} answered "
                                    f"{line.get('error_code')}", line.get("error_code"))


GONE_CODES = frozenset({404, 410})  # a wait on an expired or unknown operation (review m5)


def key_pattern(secret: str) -> re.Pattern | None:
    """Tokens shaped like the key (review m6): its prefix (letters up to a ``_``/``-`` in the first 9 characters)
    followed by at least min(16, rest) characters of its alphabet; without a prefix, a run of that alphabet at least
    as long as the key."""
    if not secret:
        return None
    alphabet = "A-Za-z0-9" + "".join(re.escape(c) for c in sorted(set(secret) & set("_-.")))
    m = re.match(r"[A-Za-z]{1,8}[_-]", secret)
    if m:
        rest = len(secret) - m.end()
        return re.compile(re.escape(m.group(0)) + f"[{alphabet}]{{{max(3, min(16, rest))},}}")
    return re.compile(f"(?<![{alphabet}])[{alphabet}]{{{max(16, len(secret))},}}(?![{alphabet}])")


def scrub(text: str, secret: str | None, pattern: re.Pattern | None = None) -> str:
    """``text`` without the key and without anything matching the key's format."""
    if secret:
        text = text.replace(secret, "<key>")
    return pattern.sub("<key>", text) if pattern is not None else text


def profile_lock(profile: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(profile, threading.Lock())


def retry_after_s(response: httpx.Response) -> float:
    value = response.headers.get("Retry-After")
    if value is None:
        return RETRY_AFTER_DEFAULT_S
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone

        return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        return RETRY_AFTER_DEFAULT_S


@dataclass
class TaskResult:
    line: dict
    operation: M.Operation | None

    @property
    def succeeded(self) -> bool:
        return self.line["state"] == "succeeded"

    def response(self) -> BaseModel | None:
        if self.operation is None or self.operation.response is None:
            return None
        return M.TASKS[self.line["task"]][1].model_validate(self.operation.response)


class AtlasClient:
    def __init__(self, api_key: SecretKey, *, profile: str, backend: str = "atlas", base_url: str | None = None,
                 transport: httpx.BaseTransport | None = None, asset_cache: AssetCache | None = None,
                 sleep: Callable[[float], None] = time.sleep, wait_timeout_s: int | None = None,
                 max_polls: int | None = None):
        data = api_data()
        self.profile, self.backend = profile, backend
        self.endpoints = data["endpoints"]
        self.base_url = base_url or data["base_url"]
        self.wait_timeout_s = int(wait_timeout_s or data["limits"]["wait_timeout_s"])
        self.max_polls = max_polls
        self.sleep = sleep
        self.asset_cache = asset_cache
        self.asset_hashes: dict[str, str] = {}  # assetId -> sha256 of its bytes (journal canonical bodies)
        self._key_header = data["auth_header"]
        timeout = httpx.Timeout(60.0, read=self.wait_timeout_s + 30.0)
        self._api = httpx.Client(base_url=self.base_url, headers={self._key_header: api_key.reveal()},
                                 transport=transport, timeout=timeout)
        self._scrub_key = (api_key.reveal(), key_pattern(api_key.reveal()))  # error texts only (review m6)
        self._raw = httpx.Client(transport=transport, timeout=timeout)  # upload / read URLs: never the key

    @classmethod
    def for_mock(cls, mock, **kwargs) -> "AtlasClient":
        kwargs.setdefault("profile", "mock")
        return cls(SecretKey("mock-key"), backend="mock", transport=mock.transport, **kwargs)

    def close(self) -> None:
        self._api.close()
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- transport with the §6 retry policy ----

    def _send(self, client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
        tries_429 = tries_5xx = 0
        while True:
            try:
                r = client.request(method, url, **kwargs)
            except httpx.TransportError as exc:  # includes timeouts
                status, detail = "timeout", type(exc).__name__
            else:
                if r.status_code == 429:
                    tries_429 += 1
                    if tries_429 >= MAX_429_TRIES:
                        raise TransientError(f"{method} {_short(url)}: 429 after {tries_429} tries", 429)
                    self.sleep(retry_after_s(r))
                    continue
                if r.status_code < 500:
                    return r
                status, detail = r.status_code, r.text[:200]
            if tries_5xx >= len(BACKOFF_S):
                raise TransientError(self._clean(f"{method} {_short(url)}: {status} after {tries_5xx + 1} tries "
                                                 f"({detail})"), status)
            self.sleep(BACKOFF_S[tries_5xx])
            tries_5xx += 1

    def _route(self, name: str, **params) -> tuple[str, str]:
        ep = self.endpoints[name]
        return ep["method"], ep["path"].format(**params)

    def _call(self, name: str, body: dict | None = None, **params) -> dict:
        method, path = self._route(name, **params)
        r = self._send(self._api, method, path, json=body)
        if r.status_code >= 400:
            raise AtlasError(self._clean(f"{method} {path}: {r.status_code} {r.text[:300]}"), r.status_code)
        return r.json() if r.content else {}

    def _clean(self, text: str) -> str:
        return scrub(text, *self._scrub_key)

    # ---- free calls ----

    def health(self) -> bool:
        method, path = self._route("health")
        return self._send(self._api, method, path).status_code == 200

    def get_operation(self, op_id: str) -> M.Operation:
        return M.Operation.model_validate(self._call("operations.get", operation=op_id))

    def wait(self, op_id: str) -> M.Operation:
        """POST ``/operations/{id}:wait`` ``{timeoutSecs}`` until ``done``."""
        body = M.body(M.WaitOperationRequest(timeoutSecs=self.wait_timeout_s))
        polls = 0
        while True:
            op = M.Operation.model_validate(self._call("operations.wait", body=body, operation=op_id))
            polls += 1
            if op.done:
                return op
            if self.max_polls is not None and polls >= self.max_polls:
                raise TransientError(f"operation {op_id} not done after {polls} polls")

    def upload(self, asset: LocalAsset) -> str:
        """create → createUploadUrl → PUT bytes (no key) → completeUpload; cached per profile by sha256."""
        cached = self.asset_cache.get(self.profile, asset.sha256, backend=self.backend) if self.asset_cache else None
        if cached:
            self.asset_hashes[cached] = asset.sha256
            return cached
        data = asset.read_bytes()
        created = M.CreateAssetResponse.model_validate(self._call(
            "assets.create", M.body(M.CreateAssetRequest(asset=M.AssetCreate(displayName=asset.path.name[:256])))))
        up = M.CreateUploadUrlResponse.model_validate(self._call(
            "assets.createUploadUrl", M.body(M.CreateUploadUrlRequest(contentType=asset.content_type,
                                                                      contentLength=len(data))), asset=created.id))
        headers = {k: v for k, v in up.headers.items() if k.lower() != self._key_header.lower()}
        r = self._send(self._raw, up.method.upper(), up.uploadUrl, content=data, headers=headers)
        if r.status_code >= 300:
            raise AtlasError(self._clean(f"upload of {asset.path.name}: {r.status_code} {r.text[:200]}"), r.status_code)
        size = asset.image_size()
        done = M.Asset.model_validate(self._call(
            "assets.completeUpload", M.body(M.CompleteUploadRequest(width=size[0] if size else None,
                                                                    height=size[1] if size else None)),
            asset=created.id))
        if done.state != "READY":
            raise AtlasError(f"asset {created.id} is {done.state} after completeUpload")
        if self.asset_cache:
            self.asset_cache.put(self.profile, asset.sha256, created.id, asset.content_type, backend=self.backend)
        self.asset_hashes[created.id] = asset.sha256
        return created.id

    def read_url(self, asset_id: str) -> str:
        return M.CreateReadUrlResponse.model_validate(self._call("assets.createReadUrl", asset=asset_id)).readUrl

    def download(self, task_asset: M.TaskAsset | dict, dest) -> Path:
        """``TaskAsset.url``, else ``createReadUrl`` → ``readUrl``; the GET never carries the key."""
        ta = M.TaskAsset.model_validate(task_asset) if isinstance(task_asset, dict) else task_asset
        if ta.base64:
            data = base64.b64decode(ta.base64)
        else:
            if not (ta.url or ta.assetId):
                raise AtlasError("task asset has neither url nor assetId")
            url = ta.url or self.read_url(ta.assetId)
            r = self._send(self._raw, "GET", url)
            if r.status_code != 200:
                raise AtlasError(f"download {ta.assetId or 'url'}: {r.status_code}", r.status_code)
            data = r.content
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if ta.assetId:
            self.asset_hashes[ta.assetId] = sha256_bytes(data)
        return dest

    # ---- paid calls: only through the journal ----

    def submit(self, task: str, body: dict, idem_key: str) -> str:
        """POST ``/tasks:<task>`` with ``Idempotency-Key``; -> operation id. Terminal 4xx -> ``PostRejected``."""
        method, path = self._route(task)
        r = self._send(self._api, method, path, json=body, headers={IDEMPOTENCY_HEADER: idem_key})
        if r.status_code in (200, 201):
            return M.Operation.model_validate(r.json()).id
        raise J.PostRejected(str(r.status_code), self._clean(r.text[:500]))

    def settle_submitted(self, journal: J.Journal) -> list[dict]:
        """Review m1: on resume, wait on every operation the journal shows as ``submitted`` for this backend and
        profile before any budget check or new POST, so a budget refusal never hides a maybe-paid request."""
        out = []
        for line in list(journal.last_by_key().values()):
            if line["state"] != "submitted" or (line.get("backend"), line.get("profile")) != (self.backend,
                                                                                           self.profile):
                continue
            keep = {k: line.get(k) for k in J.FIELDS if k not in ("ts", "state", "op_id", "error_code")}
            try:
                op = self.wait(line["op_id"])
            except AtlasError as exc:
                if exc.status not in GONE_CODES:
                    raise
                gone = journal.append(state="expired", op_id=line["op_id"], error_code=str(exc.status), **keep)
                raise RunStopped(gone, "run stopped: " + J.expired_message(gone)) from None
            err = None if op.error is None else (str(op.error.code) if op.error.code is not None else "operation_error")
            out.append(journal.append(state="succeeded" if err is None else "failed", op_id=line["op_id"],
                                      error_code=err, **keep))
        return out

    def run_task(self, journal: J.Journal, req: J.TaskRequest, guard: BudgetGuard,
                 retry_failed: bool = False) -> TaskResult:
        """One task through the write-ahead journal; raises ``RunStopped`` after 401/402/403."""
        ops: dict[str, M.Operation] = {}

        def post(key: str) -> str:
            return self.submit(req.task, req.body, key)

        def wait(op_id: str) -> str | None:
            try:
                op = ops[op_id] = self.wait(op_id)
            except AtlasError as exc:
                if exc.status in GONE_CODES:
                    raise J.OperationGone(str(exc.status)) from None
                raise
            if op.error is None:
                return None
            return str(op.error.code) if op.error.code is not None else "operation_error"

        with profile_lock(self.profile):
            try:
                line = J.execute(journal, req, post=post, wait=wait, guard=guard, retry_failed=retry_failed)
            except J.OperationExpired as exc:
                raise RunStopped(exc.line, f"run stopped: {exc}") from None
        if line["state"] in ("failed", "needs_check") and line.get("error_code") in STOP_CODES:
            raise RunStopped(line)
        op = ops.get(line.get("op_id") or "")
        if op is None and line["state"] == "succeeded":
            op = self.get_operation(line["op_id"])
        return TaskResult(line, op)


def _short(url: str) -> str:
    return str(httpx.URL(url).copy_with(query=None)) if "://" in url else url

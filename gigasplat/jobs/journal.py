"""Write-ahead job journal with idempotency keys (spec §6 Journal, D6, D24).

One ``work/<project>/journal.jsonl`` per project; every line is appended, flushed and fsynced.
States: planned -> submitting (fsynced BEFORE the POST) -> submitted (op_id) -> succeeded | failed; refused.
The journal key is the ``Idempotency-Key`` header value.
"""
from __future__ import annotations

import enum
import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from gigasplat.jobs.budget import BudgetGuard, BudgetRefused

STATES = ("planned", "submitting", "submitted", "succeeded", "failed", "refused")
FIELDS = ("ts", "project", "scene", "level", "request_id", "idem_key", "task", "request_sha256", "state", "op_id",
          "credits_est", "price_known", "credits_actual", "profile", "backend", "error_code")


def _replace_asset_ids(obj: Any, asset_hashes: dict[str, str]) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "assetId" and isinstance(v, str):
                if v not in asset_hashes:
                    raise ValueError(f"assetId {v!r} has no file hash: keys must not depend on account asset ids")
                out[k] = "sha256:" + asset_hashes[v]
            else:
                out[k] = _replace_asset_ids(v, asset_hashes)
        return out
    if isinstance(obj, list):
        return [_replace_asset_ids(v, asset_hashes) for v in obj]
    return obj


def canonical(body: Any, asset_hashes: dict[str, str] | None = None) -> str:
    """``json.dumps(sort_keys, compact, ensure_ascii=False)`` after replacing assetId values by file hashes."""
    return json.dumps(_replace_asset_ids(body, asset_hashes or {}), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def idem_key(task: str, body: Any, asset_hashes: dict[str, str] | None = None, *, backend: str,
             profile: str | None) -> str:
    """``sha256(backend + "\\n" + profile + "\\n" + task + "\\n" + canonical(body))``: the backend id and the profile
    name (never the key) are part of every key, so mock work can never satisfy a paid run (review B1)."""
    head = f"{backend}\n{profile or ''}\n{task}\n"
    return hashlib.sha256((head + canonical(body, asset_hashes)).encode("utf-8")).hexdigest()


def retry_key(key: str, attempt: int) -> str:
    """Key of retry ``attempt`` (1, 2, ...) after a terminal failure."""
    return hashlib.sha256(f"{key}:{attempt}".encode("utf-8")).hexdigest()


def request_sha256(body: Any, asset_hashes: dict[str, str] | None = None) -> str:
    return hashlib.sha256(canonical(body, asset_hashes).encode("utf-8")).hexdigest()


class Journal:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)

    def append(self, **fields: Any) -> dict:
        unknown = set(fields) - set(FIELDS)
        if unknown:
            raise ValueError(f"unknown journal fields: {sorted(unknown)}")
        line = {name: fields.get(name) for name in FIELDS}
        if line["ts"] is None:
            line["ts"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        if line["state"] not in STATES:
            raise ValueError(f"bad journal state {line['state']!r}")
        if not line["idem_key"]:
            raise ValueError("journal line needs idem_key")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return line

    def lines(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with open(self.path, encoding="utf-8") as f:
            for raw in f:
                raw = raw.strip()
                if raw:
                    out.append(json.loads(raw))
        return out

    def last_by_key(self) -> dict[str, dict]:
        last: dict[str, dict] = {}
        for line in self.lines():
            last[line["idem_key"]] = line
        return last


class Action(enum.Enum):
    POST = "post"            # never sent, planned or refused: budget check, then POST
    REPOST = "repost"        # crashed at submitting: same key again
    WAIT = "wait"            # submitted: wait on op_id, no POST
    REUSE = "reuse"          # succeeded: reuse outputs
    SKIP_FAILED = "skip"     # failed, no --retry-failed
    RETRY = "retry"          # failed + --retry-failed: new key, new budget check


def resume_action(last: dict | None, retry_failed: bool = False) -> Action:
    state = None if last is None else last["state"]
    if state in (None, "planned", "refused"):
        return Action.POST
    if state == "submitting":
        return Action.REPOST
    if state == "submitted":
        return Action.WAIT
    if state == "succeeded":
        return Action.REUSE
    if state == "failed":
        return Action.RETRY if retry_failed else Action.SKIP_FAILED
    raise ValueError(f"bad journal state {state!r}")


def current_attempt(last_by_key: dict[str, dict], base_key: str) -> tuple[str, int, dict | None]:
    """Follow retries base_key -> retry_key(base, 1) -> ... to the newest attempt in the journal."""
    key, attempt = base_key, 0
    while retry_key(base_key, attempt + 1) in last_by_key:
        attempt += 1
        key = retry_key(base_key, attempt)
    return key, attempt, last_by_key.get(key)


class PostRejected(Exception):
    """The POST got a terminal answer (e.g. 402, 422): the request is journaled as failed."""

    def __init__(self, error_code: str):
        self.error_code = error_code
        super().__init__(error_code)


@dataclass
class TaskRequest:
    project: str
    scene: str
    level: int
    request_id: str
    task: str
    body: dict
    credits_est: float
    price_known: bool
    profile: str | None
    backend: str
    asset_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return idem_key(self.task, self.body, self.asset_hashes, backend=self.backend, profile=self.profile)

    def line_fields(self, key: str) -> dict:
        return dict(project=self.project, scene=self.scene, level=self.level, request_id=self.request_id,
                    idem_key=key, task=self.task, request_sha256=request_sha256(self.body, self.asset_hashes),
                    credits_est=self.credits_est, price_known=self.price_known, profile=self.profile,
                    backend=self.backend)


def execute(journal: Journal, req: TaskRequest, *, post: Callable[[str], str],
            wait: Callable[[str], str | None], guard: BudgetGuard, retry_failed: bool = False) -> dict:
    """Run one task request through the write-ahead journal; returns its final journal line.

    ``post(idempotency_key) -> op_id``; ``wait(op_id) -> error_code or None`` (None = succeeded).
    """
    last = journal.last_by_key()
    key, attempt, line = current_attempt(last, req.key)
    action = resume_action(line, retry_failed)
    if action in (Action.REUSE, Action.SKIP_FAILED):
        return line
    if action is Action.WAIT:
        op_id = line["op_id"]
    else:
        if action in (Action.RETRY,):
            key = retry_key(req.key, attempt + 1)
        try:
            guard.check(last, scene=req.scene, idem_key=key, est=req.credits_est)
        except BudgetRefused as exc:
            journal.append(state="refused", error_code=exc.cap, **req.line_fields(key))
            raise
        guard.reserve(key)
        journal.append(state="submitting", **req.line_fields(key))
        try:
            op_id = post(key)
        except PostRejected as exc:
            return journal.append(state="failed", error_code=exc.error_code, **req.line_fields(key))
        journal.append(state="submitted", op_id=op_id, **req.line_fields(key))
    error_code = wait(op_id)
    state = "succeeded" if error_code is None else "failed"
    return journal.append(state=state, op_id=op_id, error_code=error_code, **req.line_fields(key))

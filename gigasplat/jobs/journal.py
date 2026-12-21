"""Write-ahead job journal with idempotency keys (spec §6 Journal, D6, D24).

One ``work/<project>/journal.jsonl`` per project; every line is appended, flushed and fsynced.
States: planned -> submitting (fsynced BEFORE the POST) -> submitted (op_id) -> succeeded | failed; refused.
The journal key is the ``Idempotency-Key`` header value.

Logical steps (review M1): every line names its ``step`` (``<scope>/L<level>/<request id>``; scope = ``L0@<l0_hash>``
or ``<scene>@<scene_hash>``). A step whose last line (same backend and profile) is submitting, submitted or succeeded
is frozen: it is never POSTed under another key, even when the body it would get now differs (an earlier batch was
retried); its lines keep the first body hash and ``frozen: body changed, not resent`` is printed. Only a failed step
is sent again, and only with ``--retry-failed``.
"""
from __future__ import annotations

import enum
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from gigasplat.jobs.budget import BudgetGuard, BudgetRefused

STATES = ("planned", "submitting", "submitted", "succeeded", "failed", "refused", "needs_check", "expired")
FIELDS = ("ts", "project", "scene", "level", "request_id", "step", "idem_key", "task", "request_sha256", "state",
          "op_id", "credits_est", "price_known", "credits_actual", "profile", "backend", "error_code",
          "error_detail", "note")
FROZEN_MESSAGE = "frozen: body changed, not resent"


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
    HOLD = "hold"            # needs_check: charge unknown, never sent again by any flag (review m3)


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
    if state in ("needs_check", "expired"):
        return Action.HOLD
    raise ValueError(f"bad journal state {state!r}")


def current_attempt(last_by_key: dict[str, dict], base_key: str) -> tuple[str, int, dict | None]:
    """Follow retries base_key -> retry_key(base, 1) -> ... to the newest attempt in the journal."""
    key, attempt = base_key, 0
    while retry_key(base_key, attempt + 1) in last_by_key:
        attempt += 1
        key = retry_key(base_key, attempt)
    return key, attempt, last_by_key.get(key)


class OperationGone(Exception):
    """A wait on a submitted operation got 404/410: it expired or is unknown; whether it was charged is unknown."""

    def __init__(self, error_code: str):
        self.error_code = error_code
        super().__init__(error_code)


class OperationExpired(Exception):
    """Raised by ``execute`` after journaling ``expired`` (review m5): the run must stop, nothing is resent."""

    def __init__(self, line: dict):
        self.line = line
        super().__init__(expired_message(line))


def expired_message(line: dict) -> str:
    return (f"{line.get('task')} {line.get('request_id')}: operation {line.get('op_id')} is gone "
            f"({line.get('error_code')}): expired, charge unknown; journal state expired (counted as spent), never "
            "resent; check the World Labs dashboard for it")


class PostRejected(Exception):
    """The POST got a terminal answer (e.g. 402, 422): the request is journaled as failed.
    ``detail`` is the API's reason with the key already scrubbed."""

    def __init__(self, error_code: str, detail: str = ""):
        self.error_code = error_code
        self.detail = detail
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
    step: str | None = None  # logical step id; default ``<scene>/L<level>/<request id>``
    note: str | None = None  # why this body differs from the planned one (e.g. an asset dropped after CONTENT_POLICY)

    @property
    def key(self) -> str:
        return idem_key(self.task, self.body, self.asset_hashes, backend=self.backend, profile=self.profile)

    @property
    def step_id(self) -> str:
        return self.step or f"{self.scene}/L{self.level}/{self.request_id}"

    def line_fields(self, key: str) -> dict:
        return dict(project=self.project, scene=self.scene, level=self.level, request_id=self.request_id,
                    step=self.step_id, idem_key=key, task=self.task,
                    request_sha256=request_sha256(self.body, self.asset_hashes), credits_est=self.credits_est,
                    price_known=self.price_known, profile=self.profile, backend=self.backend, note=self.note)


def step_lines(lines: list[dict], req: TaskRequest) -> list[dict]:
    """Every line of ``req``'s logical step (same step id, backend and profile), in journal order."""
    sid = req.step_id
    return [ln for ln in lines
            if ln.get("step") == sid and ln.get("backend") == req.backend and ln.get("profile") == req.profile]


def notice(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def execute(journal: Journal, req: TaskRequest, *, post: Callable[[str], str],
            wait: Callable[[str], str | None], guard: BudgetGuard, retry_failed: bool = False) -> dict:
    """Run one task request through the write-ahead journal; returns its final journal line.

    ``post(idempotency_key) -> op_id``; ``wait(op_id) -> error_code or None`` (None = succeeded).
    The step's last line decides (review M1): a frozen step (submitting, submitted, succeeded) keeps its key and first
    body hash whatever the body is now; a submitting step whose body changed is not POSTed at all.
    """
    lines = journal.lines()
    last = {ln["idem_key"]: ln for ln in lines}
    base = req.key
    hist = step_lines(lines, req)
    if hist:
        line = hist[-1]
        key = line["idem_key"]
    else:  # a journal line without ``step`` (written before S10): follow the key chain of this body
        key, _, line = current_attempt(last, base)
        hist = [] if line is None else [line]
    tried = list(dict.fromkeys(ln["idem_key"] for ln in hist))
    fields = req.line_fields(key)
    action = resume_action(line, retry_failed)
    if line is not None and line["state"] == "refused" and not retry_failed:
        failed = [ln for ln in hist if ln["state"] == "failed"]
        if failed:  # a refused retry of a failed step: still failed without --retry-failed
            return failed[-1]
    changed = line is not None and line.get("request_sha256") != fields["request_sha256"]
    if changed and action in (Action.REUSE, Action.WAIT, Action.REPOST):
        notice(f"{req.request_id}: {FROZEN_MESSAGE} ({line['state']}, key {key[:12]})")
        fields.update(request_sha256=line["request_sha256"], credits_est=line["credits_est"],
                      price_known=line["price_known"])
        if action is Action.REPOST:
            return line  # the first body is not stored: its key is never sent with another body
    if action is Action.HOLD:
        notice(f"{req.request_id}: {line['state']} (charge unknown, op {line.get('op_id') or '-'}), not resent")
        return line
    if action in (Action.REUSE, Action.SKIP_FAILED):
        return line
    if action is Action.WAIT:
        op_id = line["op_id"]
    else:
        if action is Action.RETRY or (action is Action.POST and changed):
            key, n = base, len(tried)
            while key in last:
                key, n = retry_key(base, n), n + 1
            fields = req.line_fields(key)
        try:
            guard.check(last, scene=req.scene, idem_key=key, est=req.credits_est)
        except BudgetRefused as exc:
            if action is Action.REPOST:  # review m1: the first POST may be paid; its line stays submitting (counted)
                notice(f"{req.request_id}: re-POST refused by {exc.cap}; the journal keeps it at submitting "
                       "(it may already be paid)")
                raise
            journal.append(state="refused", error_code=exc.cap, **fields)
            raise
        guard.reserve(key)
        journal.append(state="submitting", **fields)
        try:
            op_id = post(key)
        except PostRejected as exc:
            if action is Action.REPOST:  # review m3: the first POST of this key may have run and been charged
                op = next((ln["op_id"] for ln in reversed(hist) if ln.get("op_id")), None)
                notice(f"{req.request_id}: re-POST answered {exc.error_code}; journal: needs_check (charge unknown), "
                       "never resent")
                return journal.append(state="needs_check", op_id=op, error_code=exc.error_code, **fields)
            return journal.append(state="failed", error_code=exc.error_code, error_detail=exc.detail or None, **fields)
        journal.append(state="submitted", op_id=op_id, **fields)
    try:
        error_code = wait(op_id)
    except OperationGone as exc:  # review m5
        raise OperationExpired(journal.append(state="expired", op_id=op_id, error_code=exc.error_code, **fields))
    state = "succeeded" if error_code is None else "failed"
    return journal.append(state=state, op_id=op_id, error_code=error_code, **fields)

"""``gigasplat doctor`` (spec §8, S9): free connectivity and key check, GET only.

1. ``GET /health`` without a key (is the Atlas API reachable from here?).
2. With a profile: ``GET /operations?pageSize=1`` with the profile key (does the key work?). This is experiment E0.

The HTTP client sits on ``GetOnlyTransport``: any non-GET request is refused before it leaves the process, so the
doctor can never start a paid task. The key is sent only in the auth header of step 2; it is never printed or
logged, and any response text shown is scrubbed of it.

Outcomes (first word of ``DoctorResult.outcome``): ``ok``, ``no key`` (health checked, auth skipped), ``no network``,
``401``, ``403 REGION_NOT_DECLARED`` (or another status and code), ``health <status>``, ``profile error``.
Exit codes: 0 ok, 3 no key (auth skipped, like ``export`` when a tool is missing), 1 anything else.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from gigasplat.jobs.prices import api_data
from gigasplat.jobs.profiles import ProfileError, get_profile, load_profiles, profiles_path

TIMEOUT_S = 15.0
E0_COMMAND = "python -X utf8 -m gigasplat doctor --profile {name}"
_CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")


class NonGetRefused(RuntimeError):
    """The doctor client refused a request that is not a GET."""


class GetOnlyTransport(httpx.BaseTransport):
    """Passes GET requests to ``inner``; refuses every other method before anything is sent."""

    def __init__(self, inner: httpx.BaseTransport):
        self.inner = inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            raise NonGetRefused(f"doctor sends GET only: refused {request.method} {request.url.path}")
        return self.inner.handle_request(request)

    def close(self) -> None:
        self.inner.close()


def default_transport() -> httpx.BaseTransport:
    return httpx.HTTPTransport()


def doctor_client(transport: httpx.BaseTransport | None = None, base_url: str | None = None) -> httpx.Client:
    """The only client the doctor uses: GET-only transport, no key in its default headers."""
    return httpx.Client(base_url=base_url or api_data()["base_url"],
                        transport=GetOnlyTransport(transport or default_transport()), timeout=TIMEOUT_S)


@dataclass
class DoctorResult:
    outcome: str
    exit_code: int
    lines: list[str] = field(default_factory=list)


def _home(path: Path) -> str:
    """Path for printing: the home folder as ``~`` (no user name in output or pasted logs)."""
    try:
        return "~/" + Path(path).resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(path)


def _scrub(text: str, secret: str | None) -> str:
    return text.replace(secret, "<key>") if secret else text


def _error_code(r: httpx.Response, secret: str | None) -> str:
    """The upper-case error code in the body (``REGION_NOT_DECLARED``), else a short scrubbed excerpt."""
    text = _scrub(r.text or "", secret)
    m = _CODE.search(text)
    if m:
        return m.group(0)
    return " ".join(text.split())[:120]


def _next_step_no_profile() -> list[str]:
    name = "main"
    return [
        f"next step: put ONE paid World Labs key in your own profile file {_home(profiles_path())} (outside any repo):",
        f"    [profiles.{name}]",
        '    key_env = "WLT_API_KEY"      # the key itself stays in your environment, not in the file',
        '    access_tier = "paid"',
        "    default = true",
        "  set WLT_API_KEY in your shell to that key, then run E0 (free: GET only, no credits):",
        "    " + E0_COMMAND.format(name=name),
    ]


def run_doctor(profile: str | None = None, *, transport: httpx.BaseTransport | None = None,
               profiles_file: str | Path | None = None) -> DoctorResult:
    data = api_data()
    eps, header = data["endpoints"], data["auth_header"]
    lines = [f"gigasplat doctor: {data['base_url']} (GET only, free)"]

    def done(outcome: str, code: int, *extra: str) -> DoctorResult:
        lines.append(f"outcome: {outcome}")
        lines.extend(extra)
        return DoctorResult(outcome, code, lines)

    with doctor_client(transport) as client:
        # 1. health, no key
        path = eps["health"]["path"]
        t0 = time.perf_counter()
        try:
            r = client.get(path)
        except httpx.TransportError as exc:
            lines.append(f"health: GET {path} -> no answer ({type(exc).__name__})")
            return done("no network", 1, "next step: connect this machine to the internet (or set HTTPS_PROXY), "
                                         "then run `python -X utf8 -m gigasplat doctor` again")
        lines.append(f"health: GET {path} -> {r.status_code} ({time.perf_counter() - t0:.1f} s)")
        if r.status_code != 200:
            return done(f"health {r.status_code}", 1, "next step: the Atlas API answers but is not healthy; "
                                                      "run `python -X utf8 -m gigasplat doctor` again later")

        # 2. key from the profile (never printed)
        try:
            known = load_profiles(profiles_file)
        except ProfileError as e:
            lines.append(f"auth: skipped: {e}")
            return done("profile error", 1, f"next step: fix {_home(profiles_path() if profiles_file is None else Path(profiles_file))}, "
                                            "then run the doctor again")
        if not known:
            lines.append(f"auth: skipped: no profile in {_home(profiles_path() if profiles_file is None else Path(profiles_file))}")
            return done("no key, endpoints reachable", 3, *_next_step_no_profile())
        try:
            prof = get_profile(profile, profiles_file)
        except ProfileError as e:
            lines.append(f"auth: skipped: {e}")
            return done("profile error", 1, "next step: pass --profile <name> of one profile above, then run E0: "
                        + E0_COMMAND.format(name="<name>"))
        try:
            key = prof.api_key()
        except ProfileError as e:
            lines.append(f"auth: skipped: {e}")
            return done("no key, endpoints reachable", 3,
                        f"next step: set {prof.key_env} in your shell to your paid World Labs key, then run E0: "
                        + E0_COMMAND.format(name=prof.name))

        # 3. E0: one free authenticated read
        secret = key.reveal()
        path = eps["operations.list"]["path"]
        shown = f"GET {path}?pageSize=1 (profile {prof.name}, tier {prof.access_tier})"
        try:
            r = client.get(path, params={"pageSize": 1}, headers={header: secret})
        except httpx.TransportError as exc:
            lines.append(f"auth: {shown} -> no answer ({type(exc).__name__})")
            return done("no network", 1, "next step: check the connection, then run E0 again: "
                        + E0_COMMAND.format(name=prof.name))
    if r.status_code == 200:
        from gigasplat.api.models import ListedOperationsResponse

        n = len(ListedOperationsResponse.model_validate(r.json()).operations)
        lines.append(f"auth: {shown} -> 200, key accepted ({n} operation listed)")
        return done("ok", 0, "next step: `python -X utf8 -m gigasplat estimate <scene.yaml>`, then a capped paid run: "
                             f"`python -X utf8 -m gigasplat run <scene.yaml> --backend atlas --profile {prof.name} "
                             "--budget <credits>`")
    code = _error_code(r, key.reveal())
    lines.append(f"auth: {shown} -> {r.status_code} {code}".rstrip())
    if r.status_code == 401:
        return done("401", 1, f"next step: the key was refused; put a valid paid key in {prof.key_env or 'the profile'}, "
                              "then run E0 again: " + E0_COMMAND.format(name=prof.name))
    if r.status_code == 403 and code == "REGION_NOT_DECLARED":
        return done("403 REGION_NOT_DECLARED", 1, "next step: an admin of the World Labs account picks the data region "
                    "in the World Labs web app, then run E0 again: " + E0_COMMAND.format(name=prof.name))
    return done(f"{r.status_code} {code}".rstrip(), 1, "next step: see docs/research/worldlabs_api_facts.json "
                "(rate_limits.other_errors) for this code, then run E0 again: " + E0_COMMAND.format(name=prof.name))

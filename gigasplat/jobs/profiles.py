"""World Labs key profiles (spec §6 Profiles, D11, D19).

``~/.gigasplat/profiles.toml`` (override with ``GIGASPLAT_PROFILES``)::

    [profiles.main]
    key_env = "WLT_API_KEY"      # or: key = "..."
    access_tier = "paid"         # free | paid
    default = true

One account per installation; one profile per job; no pooling or rotation of keys. Keys are never printed,
logged or journaled: they live in ``SecretKey`` whose repr is masked.
"""
from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

ALLOWED_KEYS = {"key_env", "key", "access_tier", "default"}
TIERS = ("free", "paid")


class ProfileError(Exception):
    pass


class SecretKey:
    """An API key that never shows itself in repr, str, format or logs."""

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def reveal(self) -> str:
        """Only for the HTTP header."""
        return self._value

    def __repr__(self) -> str:
        return "SecretKey('***')"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce__(self):
        raise TypeError("SecretKey cannot be pickled")


@dataclass(frozen=True)
class Profile:
    name: str
    access_tier: str
    default: bool = False
    key_env: str | None = None
    key_literal: SecretKey | None = None

    def api_key(self) -> SecretKey:
        if self.key_literal is not None:
            return self.key_literal
        value = os.environ.get(self.key_env or "")
        if not value:
            raise ProfileError(f"profile {self.name!r}: environment variable {self.key_env} is not set")
        return SecretKey(value)


def profiles_path() -> Path:
    env = os.environ.get("GIGASPLAT_PROFILES")
    return Path(env) if env else Path.home() / ".gigasplat" / "profiles.toml"


def load_profiles(path: str | os.PathLike | None = None) -> dict[str, Profile]:
    p = Path(path) if path is not None else profiles_path()
    if not p.exists():
        log.debug("profiles: no file at %s", p)
        return {}
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:  # message has line/column only, no content
        raise ProfileError(f"profiles file {p} is not valid TOML: {exc}") from None
    table = doc.get("profiles", {})
    if set(doc) - {"profiles"}:
        raise ProfileError(f"profiles file {p}: only [profiles.<name>] tables are allowed")
    out: dict[str, Profile] = {}
    for name, entry in table.items():
        if not isinstance(entry, dict):
            raise ProfileError(f"profile {name!r} must be a table")
        extra = set(entry) - ALLOWED_KEYS
        if extra:
            raise ProfileError(f"profile {name!r}: unknown keys {sorted(extra)}")
        if ("key_env" in entry) == ("key" in entry):
            raise ProfileError(f"profile {name!r}: set exactly one of key_env or key")
        tier = entry.get("access_tier")
        if tier not in TIERS:
            raise ProfileError(f"profile {name!r}: access_tier must be one of {TIERS}")
        default = entry.get("default", False)
        if not isinstance(default, bool):
            raise ProfileError(f"profile {name!r}: default must be true or false")
        literal = entry.get("key")
        out[name] = Profile(name=name, access_tier=tier, default=default, key_env=entry.get("key_env"),
                            key_literal=SecretKey(literal) if literal is not None else None)
        log.debug("profile %s: tier %s, key from %s", name, tier,
                  f"env {entry['key_env']}" if "key_env" in entry else "file")
    if sum(p_.default for p_ in out.values()) > 1:
        raise ProfileError("more than one profile has default = true")
    log.info("profiles: %d loaded from %s", len(out), p)
    return out


def get_profile(name: str | None = None, path: str | os.PathLike | None = None) -> Profile:
    profiles = load_profiles(path)
    if not profiles:
        raise ProfileError(f"no profile: create {profiles_path()} with a [profiles.<name>] table")
    if name is not None:
        if name not in profiles:
            raise ProfileError(f"profile {name!r} not found; known: {sorted(profiles)}")
        return profiles[name]
    defaults = [p for p in profiles.values() if p.default]
    if len(defaults) == 1:
        return defaults[0]
    if len(profiles) == 1:
        return next(iter(profiles.values()))
    raise ProfileError("several profiles and none is default: pass --profile")

"""Local files sent to Atlas (spec §5 ``LocalAsset``): path, sha256, content type; assetId cached per profile.

The cache is an append-only ``assets.jsonl`` (one line per upload: profile, sha256, asset_id, content_type); the last
line per (profile, sha256) wins. A file already uploaded with this profile is not uploaded again.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

CONTENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                 ".exr": "image/x-exr", ".spz": "application/octet-stream", ".ply": "application/octet-stream"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass(frozen=True)
class LocalAsset:
    path: Path
    sha256: str
    content_type: str

    @classmethod
    def from_path(cls, path, content_type: str | None = None) -> "LocalAsset":
        path = Path(path)
        ctype = content_type or CONTENT_TYPES.get(path.suffix.lower())
        if ctype is None:
            raise ValueError(f"{path.name}: unknown content type for suffix {path.suffix!r}")
        return cls(path, sha256_file(path), ctype)

    @property
    def size(self) -> int:
        return self.path.stat().st_size

    def read_bytes(self) -> bytes:
        return self.path.read_bytes()

    def image_size(self) -> tuple[int, int] | None:
        """(width, height) for PNG/JPEG/WebP (sent with completeUpload), else None."""
        if not self.content_type.startswith("image/") or self.content_type == "image/x-exr":
            return None
        from PIL import Image

        with Image.open(self.path) as im:
            return int(im.width), int(im.height)


class AssetCache:
    """``assets.jsonl``: (backend, profile, sha256) -> assetId (review B1: the backend id is part of every cache key;
    a line without ``backend`` was written by an atlas client, the only one with a cache before)."""

    def __init__(self, path):
        self.path = Path(path)
        self._map: dict[tuple[str, str, str], str] = {}
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    d = json.loads(line)
                    self._map[(d.get("backend", "atlas"), d["profile"], d["sha256"])] = d["asset_id"]

    def get(self, profile: str, sha256: str, *, backend: str) -> str | None:
        return self._map.get((backend, profile, sha256))

    def put(self, profile: str, sha256: str, asset_id: str, content_type: str, *, backend: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"backend": backend, "profile": profile, "sha256": sha256, "asset_id": asset_id,
                           "content_type": content_type}, sort_keys=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        self._map[(backend, profile, sha256)] = asset_id

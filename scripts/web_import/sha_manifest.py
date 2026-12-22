"""sha256 manifest of every file in a web-import folder (downloaded data and what we built from it). Offline.

Usage: python -X utf8 scripts/web_import/sha_manifest.py --out work/web_t2
Writes <out>/manifest_sha256.json: [{"file", "bytes", "sha256"}] sorted by path (the manifest itself is left out).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wi_out  # noqa: E402

out = wi_out.out_dir()
NAME = "manifest_sha256.json"
rows = []
for p in sorted(x for x in out.rglob("*") if x.is_file() and x.name != NAME):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    rows.append({"file": p.relative_to(out).as_posix(), "bytes": p.stat().st_size, "sha256": h.hexdigest()})
(out / NAME).write_text(json.dumps(rows, indent=1), encoding="utf-8")
print(f"{len(rows)} files, {sum(r['bytes'] for r in rows) / 1e6:.1f} MB -> {out / NAME}")

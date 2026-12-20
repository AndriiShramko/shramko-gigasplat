"""Step 1a: list every operation (all pages) and save each trace. Read-only, free. Key never printed.

Usage: python -X utf8 scripts/web_import/fetch_ops.py [work/web]
Writes <out>/index.json (no key, no signed URLs) and <out>/ops/<id>.trace.json.
"""
from __future__ import annotations

import collections
import datetime
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import atlas_read as ar  # noqa: E402

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "work/web")
(out / "ops").mkdir(parents=True, exist_ok=True)

ops, token, pages = [], None, 0
while True:
    q = "?pageSize=50" + (f"&pageToken={token}" if token else "")
    d = ar.call("GET", "/operations" + q)
    pages += 1
    ops += d.get("operations") or []
    token = d.get("nextPageToken")
    if not token:
        break
print("pages:", pages, "operations:", len(ops))

index = []
for o in sorted(ops, key=lambda o: o.get("createdAtSecs") or 0):
    meta = o.get("metadata") or {}
    p = out / "ops" / f"{o['id']}.trace.json"
    if not p.exists():
        tr = ar.call("GET", f"/operations/{o['id']}:trace")
        p.write_text(json.dumps(tr, indent=1), encoding="utf-8")
    index.append({"id": o["id"], "task": meta.get("task"), "surface": meta.get("surface"),
                  "session": meta.get("session"), "createdAtSecs": o.get("createdAtSecs"),
                  "time": datetime.datetime.fromtimestamp(o.get("createdAtSecs") or 0).isoformat(),
                  "done": o.get("done"), "error": bool(o.get("error")),
                  "metadata_keys": sorted(meta.keys())})
(out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
print("tasks:", dict(collections.Counter(i["task"] for i in index)))
print("surfaces:", dict(collections.Counter(i["surface"] for i in index)))
print("sessions:", dict(collections.Counter(str(i["session"])[:8] for i in index)))
print("errors:", sum(i["error"] for i in index), "not done:", sum(not i["done"] for i in index))
print("time span:", index[0]["time"], "->", index[-1]["time"])


def shape(x, depth=0, maxd=6):
    if depth > maxd:
        return "..."
    if isinstance(x, dict):
        return {k: shape(v, depth + 1, maxd) for k, v in x.items()}
    if isinstance(x, list):
        return [f"list[{len(x)}]", shape(x[0], depth + 1, maxd) if x else None]
    if isinstance(x, str):
        return "url" if x.startswith("http") else f"str({len(x)})"
    return type(x).__name__


seen = set()
for i in index:
    if i["task"] in seen:
        continue
    seen.add(i["task"])
    tr = json.loads((out / "ops" / f"{i['id']}.trace.json").read_text(encoding="utf-8"))
    s = shape(tr)
    print("==", i["task"])
    print(json.dumps(s)[:2500])

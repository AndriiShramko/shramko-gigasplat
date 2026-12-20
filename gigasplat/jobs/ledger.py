"""Ledger [B4] (spec §6): ``gigasplat journal`` scans ``work/**/journal.jsonl`` and sums ``credits_est`` by profile,
task and state, over the last line per idempotency key (a key's earlier states are its history, not new spend)."""
from __future__ import annotations

from pathlib import Path

from gigasplat.jobs.journal import Journal


def ledger(work="work", profile: str | None = None) -> list[dict]:
    rows: dict[tuple, dict] = {}
    for path in sorted(Path(work).glob("**/journal.jsonl")):
        for line in Journal(path).last_by_key().values():
            if profile is not None and line.get("profile") != profile:
                continue
            key = (str(line.get("profile")), line["task"], line["state"])
            r = rows.setdefault(key, {"profile": key[0], "task": key[1], "state": key[2], "requests": 0,
                                      "credits_est": 0.0, "price_known": True})
            r["requests"] += 1
            r["credits_est"] += float(line.get("credits_est") or 0.0)
            r["price_known"] = r["price_known"] and bool(line.get("price_known", True))
    return [rows[k] for k in sorted(rows)]


def format_ledger(rows: list[dict]) -> str:
    if not rows:
        return "no journal lines"
    out = [f"{'profile':<12} {'task':<20} {'state':<11} {'requests':>8} {'credits_est':>14}"]
    for r in rows:
        mark = "" if r["price_known"] else "≥ "
        out.append(f"{r['profile']:<12} {r['task']:<20} {r['state']:<11} {r['requests']:>8} "
                   f"{mark + format(r['credits_est'], ',.0f'):>14}")
    total = sum(r["credits_est"] for r in rows)
    out.append(f"{'total':<45} {sum(r['requests'] for r in rows):>8} {total:>14,.0f}")
    return "\n".join(out)

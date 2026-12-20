"""The panel's estimate summary from ``gigasplat estimate --json`` (pure Python: runs inside Blender too).

Numbers come from the total row of the first strategy block, the same row ``format_estimate`` prints as ``total``;
``≥`` marks a total with an unpublished price (spec §6 unknown-price rule).
"""
from __future__ import annotations

CREDITS_PER_USD_DEFAULT = 1000.0


def estimate_summary(est: dict) -> dict:
    block = est["blocks"][0]
    if block.get("refused"):
        return {"refused": block["refused"], "strategy": block["strategy"]}
    t = block["total"]
    per_usd = float(est.get("credits_per_usd") or CREDITS_PER_USD_DEFAULT)
    ge = "" if t["price_known"] else "≥ "
    return {"strategy": block["strategy"], "cameras": int(t["cameras"]), "requests": int(t["requests"]),
            "chunks": int(t["chunks"]), "splats": float(t["splats"]), "credits_refined": float(t["credits_refined"]),
            "credits_auto": float(t["credits_auto"]), "price_known": bool(t["price_known"]), "ge": ge,
            "usd_refined": float(t["credits_refined"]) / per_usd, "usd_auto": float(t["credits_auto"]) / per_usd,
            "levels": len([r for r in block["rows"] if r["level"] != 0]), "levels_need_l0": bool(est["levels_need_l0"]),
            "recon_quality": est.get("recon_quality")}


def summary_lines(s: dict) -> list[str]:
    """Short lines for a narrow sidebar."""
    if "refused" in s:
        return [f"Refused by caps: {s['refused']}"]
    ge = s["ge"]
    lines = [f"Cameras {s['cameras']:,} in {s['levels']} levels",
             f"Requests {s['requests']:,}, chunks {s['chunks']:,}",
             f"Splats {s['splats'] / 1e6:,.1f} M",
             f"Credits refined {ge}{s['credits_refined']:,.0f} ({ge}{s['usd_refined']:,.2f} USD)",
             f"Credits auto {ge}{s['credits_auto']:,.0f} ({ge}{s['usd_auto']:,.2f} USD)"]
    if ge:
        lines.append("≥ = some prices unpublished: real cost at least this")
    if s["levels_need_l0"]:
        lines.append("Levels need the L0 first (upper bound)")
    return lines


def journal_total(text: str) -> str:
    """The ``total`` line of ``gigasplat journal`` as 'N requests, C credits'."""
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == "total" and len(parts) >= 3:
            return f"{parts[-2]} requests, {parts[-1]} credits (estimated)"
    return text.strip().splitlines()[-1] if text.strip() else "no journal lines"

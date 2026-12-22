"""Free estimate (spec §4.5): one table per strategy, one row per level.

Columns: level · samples · uncovered · area m² · target GSD mm min–max · cameras · requests · slots · chunks ·
splats (k-estimate) · cloud ceiling (chunks × splats_per_run) · credits · USD (credits / credits_per_usd) · binding cap.
Prices are the Atlas table (``prices``); unknown prices are 40 × slots and print with ``≥`` and their source note.
L0 row: images2PosedRGBD, atlasComposePrompt, the L0 batches and one recon; its GSD is the achieved L0 GSD.
A ``generate`` scene without L0 prints the L0 block (upper bound: every L0 camera kept) and "levels need L0".
"""
from __future__ import annotations

import time

import numpy as np

from gigasplat.jobs.prices import api_data
from gigasplat.plan import pipeline
from gigasplat.plan.batching import STRATEGIES, Request, price_request
from gigasplat.plan.relax import CapsRefused, relax_caps

COLUMNS = ("level", "samples", "uncovered", "area m2", "GSD mm min-max", "cameras", "requests", "slots", "chunks",
           "splats", "cloud ceiling", "credits", "USD", "binding cap")


def usd(credits: float) -> float:
    return credits / float(api_data()["credits_per_usd"])


def _sum_requests(reqs) -> tuple[int, int, float, bool]:
    return (len(reqs), int(sum(r.slots for r in reqs)), float(sum(r.credits_est for r in reqs)),
            all(r.price_known for r in reqs))


def level_row(lr, strategy: str) -> dict:
    gen, recon = lr.requests[strategy], lr.recon
    n_req, slots, credits, known = _sum_requests(gen + recon)
    g = lr.cover.g_l_m * 1000.0
    per_run = api_data()["limits"]["splats_per_run"]
    return {"level": lr.level, "samples": int(len(lr.cover.samples)), "uncovered": int(len(lr.cover.uncovered_ids)),
            "area_m2": lr.area_m2, "gsd_mm_min": float(g.min()) if len(g) else None,
            "gsd_mm_max": float(g.max()) if len(g) else None, "cameras": len(lr.cover.cameras), "requests": n_req,
            "slots": slots, "chunks": len(lr.chunks), "splats": float(lr.expected.sum()),
            "max_frames": max((len(c.frame_ids) for c in lr.chunks), default=0),
            "cloud_ceiling": len(lr.chunks) * per_run, "credits": credits, "price_known": known, "usd": usd(credits),
            "binding": "", "seconds": round(lr.seconds, 1), **quality_credits(lr, gen)}


def recon_price(refine: bool) -> float:
    return price_request(Request("price", "posedImages2Splats", 1, targets=[{"camera_id": "price"}]),
                         refine=refine).credits_est


def quality_credits(lr, gen) -> dict:
    """Credits of the level with every chunk refined and with ``recon.quality: auto`` (lead S4c 2)."""
    g = float(sum(r.credits_est for r in gen))
    p_ref, p_draft = recon_price(True), recon_price(False)
    n_draft = sum(1 for c in lr.chunks if c.draftable)
    return {"credits_refined": g + p_ref * len(lr.chunks),
            "credits_auto": g + p_ref * (len(lr.chunks) - n_draft) + p_draft * n_draft, "draft_auto": n_draft}


def l0_row(prep, reqs) -> dict:
    n_req, slots, credits, known = _sum_requests(reqs)
    per_run = api_data()["limits"]["splats_per_run"]
    row = {"level": 0, "samples": None, "uncovered": None, "area_m2": None, "gsd_mm_min": None, "gsd_mm_max": None,
           "cameras": 0, "requests": n_req, "slots": slots, "chunks": 1 if reqs else 0, "splats": None,
           "cloud_ceiling": per_run if reqs else 0, "credits": credits, "price_known": known, "usd": usd(credits),
           "binding": "", "credits_refined": credits, "credits_auto": credits, "draft_auto": 0}
    gen = [r for r in reqs if r.task == "atlasGenerate"]
    row["cameras"] = len({t["camera_id"] for r in gen for t in r.targets})
    if prep.has_l0:
        area = prep.area_m2
        row.update(samples=int(len(area)), area_m2=float(area.sum()))
        if prep.g_ach_l0_m is not None:
            g = prep.g_ach_l0_m
            row.update(gsd_mm_min=float(g.min() * 1000), gsd_mm_max=float(g.max() * 1000),
                       splats=float(np.sum(prep.k * area / g ** 2)))
    return row


def total_row(rows, binding: str) -> dict:
    """Sums over all rows; samples and area are the L0 proxy's (level samples overlap), uncovered sums the levels."""
    lv = [r for r in rows if r["level"] != 0]
    l0 = next((r for r in rows if r["level"] == 0), None)
    tot = {"level": "total", "binding": binding,
           "samples": l0["samples"] if l0 else (lv[0]["samples"] if lv else None),
           "area_m2": l0["area_m2"] if l0 else (lv[0]["area_m2"] if lv else None),
           "uncovered": int(sum(r["uncovered"] for r in lv)) if lv else None}
    for k in ("cameras", "requests", "slots", "chunks", "cloud_ceiling"):
        tot[k] = int(sum(r[k] for r in rows))
    gmin = [r["gsd_mm_min"] for r in lv if r["gsd_mm_min"] is not None]
    gmax = [r["gsd_mm_max"] for r in lv if r["gsd_mm_max"] is not None]
    tot["gsd_mm_min"], tot["gsd_mm_max"] = (min(gmin), max(gmax)) if gmin else (None, None)
    tot["splats"] = float(sum(r["splats"] or 0.0 for r in rows))
    tot["credits"] = float(sum(r["credits"] for r in rows))
    for k in ("credits_refined", "credits_auto"):
        tot[k] = float(sum(r[k] for r in rows))
    tot["draft_auto"] = int(sum(r["draft_auto"] for r in rows))
    tot["price_known"] = all(r["price_known"] for r in rows)
    tot["usd"] = usd(tot["credits"])
    return tot


def _unverified(blocks, prep) -> list[dict]:
    data = {u["id"]: u for u in api_data()["unverified"]}
    used = set()
    for b in blocks:
        if any(not r["price_known"] for r in b["rows"]):
            used.add("U2")
        if b["rows"] and b["strategy"] in ("anchored-batches", "long-rollout"):
            used.update({"U3", "U4"})
        if any(r["level"] not in (0, "total") for r in b["rows"]):
            used.update({"U5", "U6", "U9"})
        if b.get("render_context"):
            used.add("U10")
        if b["strategy"] == "long-rollout":
            used.add("U11")
    if prep.scene.scale_hint.factor is None and not prep.scene.scale_hint.points:
        used.add("U1")
    return [{"id": i, "what": data[i]["what"] if i in data else ""} for i in sorted(used, key=lambda s: int(s[1:]))]


def request_limit(req) -> str:
    """'' when ``req`` fits the documented per-request limits of the data file, else why not (E1). A run checks the
    same limits only when it builds the body, i.e. after the requests before it were paid."""
    lim = api_data()["limits"]
    nt, nc = len(req.targets), len(req.context)
    if req.task == "posedImages2Splats":
        key = "recon_frames_refined" if req.refine is not False else "recon_frames_draft"
        lo, hi = lim[key]
        if not lo <= nt <= hi:
            return f"{'refined' if req.refine is not False else 'draft'} takes {lo}-{hi} frames, this has {nt}"
    elif req.task == "images2PosedRGBD":
        lo, hi = lim["images2posed_frames"]
        if not lo <= nt <= hi:
            return f"takes {lo}-{hi} frames, this has {nt}"
    elif req.task == "atlasComposePrompt":
        lo, hi = lim["compose_frames"]
        if not lo <= nt <= hi:
            return f"takes {lo}-{hi} frames, this has {nt}"
    elif req.task == "atlasGenerate" and req.return_depth and nt <= int(lim["generate_depth_max_targets"]):
        if nc > int(lim["generate_depth_max_context"]):
            return f"with depth takes <= {lim['generate_depth_max_context']} context frames, this has {nc}"
    elif req.task == "atlasChisel" and req.slots > int(lim["chisel_max_slots"]):
        return f"takes <= {lim['chisel_max_slots']} slots, this has {req.slots}"
    return ""


def request_rows(reqs) -> list[dict]:
    """One dict per request in sending order (``estimate --requests``)."""
    out = []
    for r in reqs:
        out.append({"id": r.id, "task": r.task, "level": r.level, "targets": len(r.targets),
                    "context": len(r.context), "slots": r.slots, "credits": r.credits_est,
                    "price_known": r.price_known, "return_depth": r.return_depth,
                    "quality": None if r.refine is None else ("refined" if r.refine else "draft"),
                    "limit": request_limit(r)})
    return out


def _block(prep, strategy, levels, l0reqs, rounds, binding) -> dict:
    rows = ([l0_row(prep, l0reqs)] if l0reqs else []) + [level_row(lr, strategy) for lr in levels]
    render = any(c.startswith("render:") for lr in levels for r in lr.requests[strategy] for c in r.context)
    reqs = list(l0reqs or []) + [r for lr in levels for r in lr.requests[strategy] + lr.recon]
    return {"strategy": strategy, "rows": rows, "total": total_row(rows, binding), "relaxations": rounds,
            "render_context": render, "requests": request_rows(reqs)}


def strategies_for(scene, strategy: str | None) -> list[str]:
    if scene.mode == "restyle":
        return ["chisel-depth"]
    if strategy is None:
        return [scene.strategy]
    if strategy == "all":
        return list(STRATEGIES)
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}; one of {', '.join(STRATEGIES)} or all")
    return [strategy]


def plan_with_caps(prep, strategy: str, l0reqs=None):
    """Levels for one strategy after the caps loop -> (levels, rounds, binding cap); raises ``CapsRefused``."""
    scene = prep.scene
    l0reqs = pipeline.l0_requests(prep) if l0reqs is None else l0reqs
    if scene.caps.max_splats is None and scene.caps.max_credits is None:
        return pipeline.plan_levels(prep, prep.g_mm, [strategy]), [], "none"

    def evaluate(g):
        lv = pipeline.plan_levels(prep, g, [strategy])
        tot = _block(prep, strategy, lv, l0reqs, [], "")["total"]
        return lv, tot["splats"], tot["credits"]

    rel = relax_caps(prep.g_mm, prep.field.g_min_mm, lambda g: pipeline.has_level_work(prep, g), evaluate,
                     scene.caps.max_splats, scene.caps.max_credits)
    return rel.result, rel.rounds, rel.binding


def estimate_scene(scene, strategy: str | None = None, splats=None, prep=None) -> dict:
    t0 = time.perf_counter()
    strategies = strategies_for(scene, strategy)
    prep = pipeline.prepare(scene, splats) if prep is None else prep
    l0reqs = pipeline.l0_requests(prep)
    data = api_data()
    head = {"scene": scene.name, "project": scene.project, "preset": scene.preset, "mode": scene.mode,
            "l0_source": scene.l0.source, "prices": "atlas", "voxel_m": prep.v_m, "sample_spacing_m": prep.s_m,
            "k_splats_per_px2": prep.k, "splats_per_run": data["limits"]["splats_per_run"],
            "roi_share": data["calibration"]["roi_share"], "credits_per_usd": data["credits_per_usd"],
            "caps": {"max_splats": scene.caps.max_splats, "max_credits": scene.caps.max_credits},
            "levels_need_l0": not prep.has_l0, "unknown_price_rule": data["unknown_price_rule"],
            "viewer": dict(prep.viewer), "base_gsd_mm": scene.detail.base_gsd_mm, "recon_quality": scene.recon.quality}
    blocks, refused = [], None
    if not prep.has_l0:
        blocks = [_block(prep, st, [], l0reqs, [], "none") for st in strategies]
    elif scene.caps.max_splats is None and scene.caps.max_credits is None:
        levels = pipeline.plan_levels(prep, prep.g_mm, strategies)
        blocks = [_block(prep, st, levels, l0reqs, [], "none") for st in strategies]
    else:
        for st in strategies:
            try:
                levels, rounds, binding = plan_with_caps(prep, st, l0reqs)
                blocks.append(_block(prep, st, levels, l0reqs, rounds, binding))
            except CapsRefused as e:
                refused = {"strategy": st, "reason": e.reason, "rounds": e.rounds}
                blocks.append({"strategy": st, "rows": [], "total": None, "relaxations": e.rounds,
                               "refused": e.reason, "render_context": False})
    head["blocks"] = blocks
    head["refused"] = refused
    head["unverified"] = _unverified([b for b in blocks if b["rows"]], prep)
    head["timings_s"] = {**{k: round(v, 1) for k, v in prep.timings.items()},
                         "total": round(time.perf_counter() - t0, 1)}
    return head


def _fmt_num(x, spec=",.0f") -> str:
    return "-" if x is None else format(x, spec)


def _fmt_row(r) -> list[str]:
    ge = "" if r["price_known"] else "≥ "
    gsd = "-" if r["gsd_mm_min"] is None else f"{r['gsd_mm_min']:.2f}-{r['gsd_mm_max']:.2f}"
    lvl = "L0" if r["level"] == 0 else str(r["level"])
    return [lvl, _fmt_num(r["samples"], ","), _fmt_num(r["uncovered"], ","), _fmt_num(r["area_m2"], ",.1f"), gsd,
            f"{r['cameras']:,}", f"{r['requests']:,}", f"{r['slots']:,}", f"{r['chunks']:,}",
            _fmt_num(r["splats"]), f"{r['cloud_ceiling']:,}", ge + f"{r['credits']:,.0f}", ge + f"{r['usd']:,.2f}",
            r["binding"] or "-"]


def _fmt_requests(reqs) -> list[str]:
    head = ["id", "task", "quality", "targets", "context", "slots", "credits", "limit"]
    rows = [head]
    for r in reqs:
        ge = "" if r["price_known"] else "≥ "
        q = r["quality"] or ("+depth" if r["return_depth"] else "-")
        rows.append([r["id"], r["task"], q, str(r["targets"]), str(r["context"]), str(r["slots"]),
                     ge + f"{r['credits']:,.0f}", ("OVER: " + r["limit"]) if r["limit"] else "ok"])
    width = [max(len(x[i]) for x in rows) for i in range(len(head))]
    return ["  ".join(c.ljust(w) for c, w in zip(x, width)).rstrip() for x in rows]


def format_estimate(est: dict, timings: bool = False, requests: bool = False) -> str:
    rule = est["unknown_price_rule"]
    lines = [f"Estimate: {est['scene']} (project {est['project']}, preset {est['preset']}, mode {est['mode']}, "
             f"L0 {est['l0_source']}, Atlas prices)",
             f"voxel {est['voxel_m']:.3f} m, sample spacing {est['sample_spacing_m']:.3f} m, k {est['k_splats_per_px2']:g} "
             f"splats/px^2, splats_per_run {est['splats_per_run']:,}, roi_share {est['roi_share']:g}, "
             f"caps max_splats {est['caps']['max_splats']} max_credits {est['caps']['max_credits']}"]
    for b in est["blocks"]:
        lines.append("")
        lines.append(f"Strategy {b['strategy']}")
        if b.get("refused"):
            lines.append(f"REFUSED: {b['refused']}")
        rows = [list(COLUMNS)] + [_fmt_row(r) for r in b["rows"]] + ([_fmt_row(b["total"])] if b["total"] else [])
        width = [max(len(r[i]) for r in rows) for i in range(len(COLUMNS))]
        for r in rows:
            lines.append("  ".join(c.rjust(w) for c, w in zip(r, width)).rstrip())
        if est["levels_need_l0"]:
            lines.append("levels need L0 (run the L0 step first; L0 block = upper bound, every L0 camera kept)")
        if b["total"] and not est["levels_need_l0"]:
            t, ge = b["total"], "" if b["total"]["price_known"] else "≥ "
            lines.append(f"Recon quality (scene: {est['recon_quality']}): refined {ge}{t['credits_refined']:,.0f} credits "
                         f"({ge}{usd(t['credits_refined']):,.2f} USD) | auto {ge}{t['credits_auto']:,.0f} credits "
                         f"({ge}{usd(t['credits_auto']):,.2f} USD), {t['draft_auto']} of "
                         f"{sum(r['chunks'] for r in b['rows'] if r['level'] != 0)} level chunks draft; "
                         f"draft vs refined quality UNVERIFIED (E2)")
        if b["relaxations"]:
            lines.append("Relaxations (round: tier, samples, binding cap, splats, credits before):")
            for rd in b["relaxations"]:
                lines.append(f"  {rd['round']}: tier {rd['tier']}, {rd['samples']:,} samples, {rd['binding']}, "
                             f"{rd['splats']:,.0f} splats, {rd['credits']:,.0f} credits")
        else:
            lines.append("Relaxations: none")
        reqs = b.get("requests") or []
        if requests and reqs:
            lines.append(f"Requests in sending order ({len(reqs)}):")
            lines += ["  " + x for x in _fmt_requests(reqs)]
        for r in (r for r in reqs if r["limit"]):
            lines.append(f"LIMIT {r['id']} {r['task']}: {r['limit']}; a run refuses it only when it builds this "
                         f"request, after the requests before it are paid")
    if any(not r["price_known"] for b in est["blocks"] for r in b["rows"]):
        lines.append(f"≥ = unknown price (U2): {rule['credits_per_slot']} credits per slot ({rule['basis']})")
    vz = est.get("viewer") or {}
    if vz.get("zones"):
        lines.append(f"Viewer zones: {vz['zones']} (eye height {vz['eye_height_m']:g} m, {vz['probes']:,} probes); "
                     f"{vz['hidden']:,} of {vz['affected']:,} zone-detailed samples are seen by no probe and drop "
                     f"the zones (base {est['base_gsd_mm']:g} mm unless another primitive is finer)")
    lines.append("UNVERIFIED used: " + "; ".join(f"{u['id']} {u['what']}" for u in est["unverified"]))
    if timings:
        lines.append(f"timings s: {est['timings_s']}")
    return "\n".join(lines)


def level_json(lr, strategy: str) -> dict:
    """``plan/level_<l>.json``: cameras, requests of the strategy, chunks, uncovered sample ids."""
    cams = [{"id": c.id, "level": c.level, "c2w": c.c2w.tolist(), "fx": c.fx, "fy": c.fy, "cx": c.cx, "cy": c.cy,
             "width": c.width, "height": c.height} for c in lr.cover.cameras]
    return {"level": lr.level, "strategy": strategy, "samples": int(len(lr.cover.samples)),
            "uncovered_ids": [int(i) for i in lr.cover.uncovered_ids], "cameras": cams,
            "requests": [r.to_json() for r in lr.requests[strategy] + lr.recon],
            "chunks": [c.to_json() for c in lr.chunks]}


def l0_json(prep, l0reqs) -> dict:
    out = {"level": 0, "requests": [r.to_json() for r in l0reqs]}
    if prep.l0 is not None:
        out["cameras"] = [{"id": c.id, "level": 0, "c2w": c.c2w.tolist(), "fx": c.fx, "fy": c.fy, "cx": c.cx,
                           "cy": c.cy, "width": c.width, "height": c.height}
                          for c in [prep.l0.input_camera] + [prep.l0.cameras[k] for k in sorted(prep.l0.cameras)]]
        out["dropped"] = prep.l0.dropped
        out["repeats"] = prep.l0.repeats
    return out

"""Growth tree in Blender, S16 C4: keys that move between cameras and nodes, colour by order / branch level / height
tier, tier marks on the number labels, nodes per tier. No bpy here, so the logic is testable outside Blender; the
panel (``growth_panel``) and the builder (``scripts/proto/growth_tree_blend.py``) use it.

Contract v3 (S16d H5): node ``tier`` (−3…3), ``ring``, ``geo_dist``; view ``ring``, ``tier``. A tree without them is
all tier 0.
"""
from __future__ import annotations

import colorsys
import re

# ------------------------------------------------------------------------------------------------------- keys
# (action, Blender key, shown key). Every key needs Alt; with Shift as well the view also looks through the camera.
# Checked against Blender 5.3.1's default keymap (keymap_data/blender_default.py): no item in the 3D View, Object
# Mode, Window, Screen, Frames or Animation keymaps uses Alt / Shift+Alt with these keys. Only the text edit mode of
# a text object (keymap «Font») has Alt+←/→; the operator's poll wants Object Mode, so there the event passes on.
KEYS = (("next", "RIGHT_ARROW", "→"), ("prev", "LEFT_ARROW", "←"), ("parent", "UP_ARROW", "↑"),
        ("child", "DOWN_ARROW", "↓"), ("trunk", "HOME", "Home"), ("last", "END", "End"))
ACTIONS = tuple(a for a, _, _ in KEYS)
ACTION_RU = {"next": "следующая генерация", "prev": "предыдущая генерация", "parent": "родительский узел",
             "child": "первая ветка узла", "trunk": "ствол", "last": "последняя генерация"}
# the panel's help box: (keys, what they do), short lines for the sidebar
HELP = (("Alt+→", "след. генерация"), ("Alt+←", "пред. генерация"), ("Alt+↑", "родительский узел"),
        ("Alt+↓", "первая ветка узла"), ("Alt+Home", "ствол"), ("Alt+End", "последняя генерация"),
        ("+ Shift", "ещё и вид из камеры"))


def keymap_items():
    """[(action, key type, alt, shift, look)] for the add-on keymap «3D View»."""
    return [(a, k, True, look, look) for a, k, _ in KEYS for look in (False, True)]


def first_views(views: dict) -> dict:
    """node id -> the order of its first generated view (``views``: {order: {"node": id, ...}})."""
    first: dict = {}
    for o in sorted(views):
        first.setdefault(views[o]["node"], o)
    return first


def gen_info(views: dict) -> dict | None:
    """C6 generations (growth-planner S17c E4): views grouped by ``gen`` (band, round), each with a global Atlas
    ``request``. ``views``: {order: {"gen": g, "request": r, ...}}. Returns {"of": {order: (gen, k, m, request)},
    "n": last generation, "first": {gen: its first order}, "last": {gen: its last order}}, k = the view's 1-based
    place inside its generation by order, m = views in it. None when any view lacks ``gen`` (a plan before S17c):
    then every view is its own generation, as before."""
    if not views or any(views[o].get("gen") is None for o in views):
        return None
    by: dict = {}
    for o in sorted(views):
        by.setdefault(int(views[o]["gen"]), []).append(o)
    of = {o: (g, k, len(os_), views[o].get("request")) for g, os_ in by.items() for k, o in enumerate(os_, 1)}
    return {"of": of, "n": max(by), "first": {g: os_[0] for g, os_ in by.items()},
            "last": {g: os_[-1] for g, os_ in by.items()}}


def gen_line(views: dict, step: int, gi: dict | None = None) -> str | None:
    """The panel line under the slider: «генерация 2 из 3 · кадр 1 из 4 · запрос 5»; None without generations."""
    gi = gi if gi is not None else gen_info(views)
    if gi is None or step not in gi["of"]:
        return None
    g, k, m, r = gi["of"][step]
    return f"генерация {g} из {gi['n']} · кадр {k} из {m}" + (f" · запрос {r}" if r is not None else "")


def pct(x) -> int:
    return round(100 * float(x))


def caption(v: dict) -> str:
    """The card / overlay caption of one view (its meta): «2·4 · #9 · узел N2 · смотрит вперёд · известно 41 % ·
    запрос 3 · небо 5 % · близко 0 %». S20 plans add the view's ``request`` (also without ``gen``), ``sky`` and
    ``near`` (tree.json ``sky_share`` / ``near_share``); an older plan lacks them and the caption ends earlier."""
    # SH3: a plan without a known share per view (test-bed skeleton plans D, D-wide) gives known None: no part
    known = "фото" if v["order"] == 1 else (f"известно {pct(v['known'])} %" if v.get("known") is not None else "")
    known = f" · {known}" if known else ""
    tier = f" · ярус {tier_mark(v['tier'])}" if v.get("tier") else ""
    gk = f"{v['gen']}·{v['k']} · " if v.get("gen") is not None else ""  # C6: «gen·k» as on the label
    extra = ""
    if v.get("request") is not None:
        extra += f" · запрос {v['request']}"
    if v.get("sky") is not None:
        extra += f" · небо {pct(v['sky'])} %"
    if v.get("near") is not None:
        extra += f" · близко {pct(v['near'])} %"
    return f"{gk}#{v['order']} · узел {v['node']} · {look_ru(v['dir'])}{known}{tier}{extra}"


def move(views: dict, nodes: dict, step: int, action: str) -> tuple[int, int, str]:
    """(step, camera, note): where «Шаг генерации» goes, which view's camera is selected / framed, and a note when
    the key cannot move. With generations (``gen_info``) next / prev go to the next / previous generation: the
    camera is its first view and the step its last, so the whole generation shows. Without them, and for every other
    key, the camera is the step's view (``target``)."""
    gi = gen_info(views)
    if gi is None or action not in ("next", "prev") or not views:
        s, note = target(views, nodes, step, action)
        return s, s, note
    orders = sorted(views)
    step = min(max(int(step), orders[0]), orders[-1])
    gens = sorted(gi["first"])
    i = gens.index(gi["of"][step][0]) + (1 if action == "next" else -1)
    if not 0 <= i < len(gens):
        return step, step, "это последняя генерация" if action == "next" else "это первая генерация"
    return gi["last"][gens[i]], gi["first"][gens[i]], ""


def target(views: dict, nodes: dict, step: int, action: str) -> tuple[int, str]:
    """The step a key moves to, and a note when it cannot move («у ствола нет родителя»). One view at a time for
    next / prev: ``move`` does generations.

    ``views``: {order: {"node": id}}, ``nodes``: {id: {"parent": id or None}}. next / prev: one view; parent:
    the parent node's first view; child: the first view of the node's earliest child (by its first view); trunk:
    the root node's first view; last: N."""
    if not views:
        return step, "в дереве нет видов"
    orders = sorted(views)
    lo, hi = orders[0], orders[-1]
    step = min(max(int(step), lo), hi)
    first = first_views(views)
    node = views[step]["node"]
    if action == "next":
        return (step + 1, "") if step < hi else (step, "это последняя генерация")
    if action == "prev":
        return (step - 1, "") if step > lo else (step, "это первая генерация")
    if action == "last":
        return hi, ""
    if action == "trunk":
        root = next((k for k in first if not (nodes.get(k) or {}).get("parent")), views[lo]["node"])
        return first[root], ""
    if action == "parent":
        p = (nodes.get(node) or {}).get("parent")
        while p and p not in first:  # a node with no generated view: its parent
            p = (nodes.get(p) or {}).get("parent")
        return (first[p], "") if p else (step, "у ствола нет родителя")
    if action == "child":
        kids = [first[k] for k, nd in nodes.items() if nd.get("parent") == node and k in first]
        return (min(kids), "") if kids else (step, "у этого узла нет веток")
    raise ValueError(f"unknown action {action!r}; one of {ACTIONS}")


# ---------------------------------------------------------------------------------------------------- colours
COLOUR_MODES = (("order", "генерация", "Температура: синий — первая генерация, красный — последняя"),
                ("level", "уровень ветки", "Свой цвет у ствола и у каждого уровня веток"),
                ("tier", "ярус высоты", "Синие — ниже земли узла, зелёный — ярус 0, оранжевые и красные — выше"),
                ("request", "запрос", "Свой цвет у каждого запроса к генератору (легенда в названии плана), фото белое"))
MODES = tuple(m for m, _, _ in COLOUR_MODES)
# SH-T2: request k's colour and its name for the Russian legend («запрос 1 из 2 синие»); no orange (his path is
# orange, as in his light blend); a view without a request (the source photo) is white
REQUEST_COLOURS = (("синие", (0.2, 0.45, 1.0)), ("зелёные", (0.3, 0.85, 0.3)), ("фиолетовые", (0.75, 0.45, 1.0)),
                   ("жёлтые", (1.0, 0.9, 0.2)))
NO_REQUEST = ("белое", (1.0, 1.0, 1.0))
DEFAULT_MODE = "order"
LEVEL_PALETTE = ((1.0, 0.8, 0.2), (0.35, 0.7, 1.0), (0.45, 0.85, 0.4), (1.0, 0.45, 0.45), (0.75, 0.5, 1.0),
                 (1.0, 0.6, 0.2), (0.3, 0.9, 0.85), (0.95, 0.5, 0.85))
TIER_COLOURS = {-3: (0.15, 0.25, 0.85), -2: (0.3, 0.5, 1.0), -1: (0.55, 0.75, 1.0), 0: (0.55, 0.85, 0.55),
                1: (1.0, 0.8, 0.45), 2: (1.0, 0.55, 0.25), 3: (0.9, 0.25, 0.15)}


def order_colour(order: int, n: int) -> tuple[float, float, float]:
    """Blue (first generation) through cyan, green, yellow to red (last): hue 240° -> 0°."""
    t = 0.0 if n <= 1 else min(max((order - 1) / (n - 1), 0.0), 1.0)
    return tuple(round(c, 4) for c in colorsys.hsv_to_rgb((2.0 / 3.0) * (1.0 - t), 0.85, 1.0))


def level_colour(level: int) -> tuple[float, float, float]:
    return LEVEL_PALETTE[int(level) % len(LEVEL_PALETTE)]


def tier_colour(tier: int) -> tuple[float, float, float]:
    return TIER_COLOURS[min(max(int(tier), -3), 3)]


def request_colour(request) -> tuple[float, float, float]:
    if request is None:
        return NO_REQUEST[1]
    return REQUEST_COLOURS[(int(request) - 1) % len(REQUEST_COLOURS)][1]


def request_name(request) -> str:
    return NO_REQUEST[0] if request is None else REQUEST_COLOURS[(int(request) - 1) % len(REQUEST_COLOURS)][0]


def request_legend(requests) -> str:
    """«запрос 1 из 2 синие · запрос 2 из 2 зелёные» for the request numbers in a plan."""
    rq = sorted({int(r) for r in requests if r is not None})
    return " · ".join(f"запрос {r} из {len(rq)} {request_name(r)}" for r in rq)


def view_colours(order: int, n: int, level: int, tier: int, request=None) -> dict:
    return {"order": list(order_colour(order, n)), "level": list(level_colour(level)), "tier": list(tier_colour(tier)),
            "request": list(request_colour(request))}


def lum(rgb) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


# ----------------------------------------------------------------------------------------------------- tiers
def tier_mark(tier: int) -> str:
    """«↑1», «↓2», «0»."""
    t = int(tier or 0)
    return f"↑{t}" if t > 0 else f"↓{-t}" if t < 0 else "0"


def label_text(order: int, tier: int, gen: int | None = None, k: int | None = None) -> str:
    """The number on a view's label: «57», or «57 ↑1» / «88 ↓1» when its tier is not 0; with generations (C6)
    «gen·k» instead of the order: «2·3», «2·3 ↑1»."""
    base = f"{gen}·{k}" if gen is not None else str(order)
    return f"{base} {tier_mark(tier)}" if int(tier or 0) else base


# ---------------------------------------------------------------------------------------------- view words
# Where a view looks, in words only: arrows and bare row numbers belong to the height tier («ярус ↑2»).
LOOK_RU = {"F": "вперёд", "R": "вправо", "L": "влево", "U": "вверх", "D": "вниз", "B": "назад"}
_LOOK = re.compile(r"^(W)?(?:([UD])(\d+))?([FRLBUD])(\d*)$")  # W = trunk fill (wide), U1 / D1 = row, R2 = 2nd right


def look_ru(d: str) -> str:
    """«смотрит вперёд», «смотрит вправо 2», «смотрит вниз, назад» (D1B), «смотрит вверх (ряд 2), влево» (U2L),
    «… (широкий)» for the trunk's wide fill views (W…). An unknown code is returned as it is."""
    m = _LOOK.match(d or "")
    if not m or (m.group(2) and m.group(4) in "UD"):
        return d
    wide, row, n_row, base, n = m.groups()
    parts = []
    if row:
        parts.append(LOOK_RU[row] + (f" (ряд {n_row})" if n_row != "1" else ""))
    parts.append(LOOK_RU[base] + (f" {n}" if n else ""))
    return "смотрит " + ", ".join(parts) + (" (широкий)" if wide else "")


def label_width(text: str) -> float:
    """Approximate width of ``text`` in Blender's Bfont at size 1 (digits 0.5, space and «·» 0.25, arrows 0.65)."""
    return sum(0.65 if ch in "↑↓" else 0.25 if ch in " ·" else 0.5 for ch in text)


def view_fov(view: dict, node: dict | None) -> float:
    """S16d H7: a view's own ``fov_h_deg`` (the trunk mixes narrow views and ``trunk_fill_fov`` ones); the node's
    only when the view lacks it."""
    f = view.get("fov_h_deg")
    if f is None and node:
        f = node.get("fov_h_deg")
    if f is None:
        raise KeyError(f"view {view.get('id')}: no fov_h_deg, nor on its node")
    return float(f)


def view_tier(view: dict, node: dict | None) -> int:
    t = view.get("tier")
    if t is None and node:
        t = node.get("tier")
    return int(t or 0)


def tier_counts(nodes) -> list[tuple[int, int]] | None:
    """[(tier, nodes)] sorted by tier, or None when no node carries ``tier`` (a tree before S16d)."""
    nodes = list(nodes)
    if not any("tier" in nd for nd in nodes):
        return None
    acc: dict = {}
    for nd in nodes:
        t = int(nd.get("tier") or 0)
        acc[t] = acc.get(t, 0) + 1
    return sorted(acc.items())


def tier_line(counts) -> str:
    """«Ярусы, узлов: ↓1 5 · 0 80 · ↑1 8»."""
    if not counts:
        return "Ярусы: нет в дереве"
    return "Ярусы, узлов: " + " · ".join(f"{tier_mark(t)} {k}" for t, k in counts)

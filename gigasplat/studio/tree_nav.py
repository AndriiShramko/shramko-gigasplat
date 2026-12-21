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


def target(views: dict, nodes: dict, step: int, action: str) -> tuple[int, str]:
    """The step a key moves to, and a note when it cannot move («у ствола нет родителя»).

    ``views``: {order: {"node": id}}, ``nodes``: {id: {"parent": id or None}}. next / prev: one generation; parent:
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
COLOUR_MODES = (("order", "порядок", "Температура: синий — первая генерация, красный — последняя"),
                ("level", "уровень ветки", "Свой цвет у ствола и у каждого уровня веток"),
                ("tier", "ярус высоты", "Синие — ниже земли узла, зелёный — ярус 0, оранжевые и красные — выше"))
MODES = tuple(m for m, _, _ in COLOUR_MODES)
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


def view_colours(order: int, n: int, level: int, tier: int) -> dict:
    return {"order": list(order_colour(order, n)), "level": list(level_colour(level)), "tier": list(tier_colour(tier))}


def lum(rgb) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


# ----------------------------------------------------------------------------------------------------- tiers
def tier_mark(tier: int) -> str:
    """«↑1», «↓2», «0»."""
    t = int(tier or 0)
    return f"↑{t}" if t > 0 else f"↓{-t}" if t < 0 else "0"


def label_text(order: int, tier: int) -> str:
    """The number on a view's label: «57», or «57 ↑1» / «88 ↓1» when its tier is not 0."""
    return f"{order} {tier_mark(tier)}" if int(tier or 0) else str(order)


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
    """Approximate width of ``text`` in Blender's Bfont at size 1 (digits 0.5, space 0.25, arrows 0.65)."""
    return sum(0.65 if ch in "↑↓" else 0.25 if ch == " " else 0.5 for ch in text)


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

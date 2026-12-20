"""Pictures for docs/studio.md, made in background Blender with the real add-on on the synthetic Egypt hero-boat.

    python -X utf8 tools/studio_pictures.py [--out docs/assets/studio]

Runs ``tests/studio_session.py`` (open, add a focus point, show the world, Estimate, Plan, record the panels' draw
calls, render two views), then draws the six panels from the recorded layout with Pillow: background Blender has no
window, so ``panel.png`` is the panel as its ``draw()`` lays it out, not a screen capture. No World Labs output is used.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]
BG, HEAD, FIELD, BUTTON, TEXT, DIM, BLUE = (40, 40, 40), (58, 58, 58), (29, 29, 29), (84, 84, 84), (222, 222, 222), \
    (130, 130, 130), (71, 114, 179)
W, LINE, PAD = 380, 24, 8


def _font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


FONT, BOLD = _font(14), _font(15)


def _fit(d, text: str, w: int) -> str:
    while text and d.textlength(text, font=FONT) > w - 10:
        text = text[:-2] + "…" if len(text) > 2 else ""
    return text


def _value(item) -> str:
    v = item["value"]
    if item["subtype"] in ("FILE_PATH", "DIR_PATH") and v:
        return Path(v).name or v
    if item["type"] == "FLOAT":
        return f"{v:,.3f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.0f}"
    if item["type"] == "ENUM":
        return dict(item.get("choices", [])).get(v, v)
    return str(v)


def draw_items(d, items, x, y, w, horizontal=False) -> int:
    """Draw recorded layout items in a column (or a row) at (x, y), width w; returns the height used."""
    if horizontal and items:
        cw = (w - 4 * (len(items) - 1)) // len(items)
        return max(draw_items(d, [it], x + k * (cw + 4), y, cw) for k, it in enumerate(items))
    y0 = y
    for it in items:
        k = it["kind"]
        if k in ("row", "column"):
            y += draw_items(d, it["items"], x, y, w, horizontal=k == "row")
        elif k == "box":
            h = draw_items(d, it["items"], x + PAD, y + PAD, w - 2 * PAD)
            d.rounded_rectangle([x, y, x + w, y + h + 2 * PAD], radius=4, outline=(70, 70, 70))
            y += h + 2 * PAD + 4
        elif k == "sep":
            y += 8
        elif k == "label":
            d.text((x + 2, y + 3), _fit(d, it["text"], w), font=FONT, fill=TEXT)
            y += LINE
        elif k == "operator":
            d.rounded_rectangle([x, y + 1, x + w, y + LINE - 1], radius=4, fill=BUTTON)
            t = _fit(d, it["text"], w)
            d.text((x + (w - d.textlength(t, font=FONT)) / 2, y + 3), t, font=FONT,
                   fill=TEXT if it.get("enabled", True) else DIM)
            y += LINE + 2
        elif k == "prop":
            y += _draw_prop(d, it, x, y, w)
    return y - y0


def _draw_prop(d, it, x, y, w) -> int:
    if it["type"] == "BOOLEAN":
        d.rounded_rectangle([x + 2, y + 4, x + 17, y + 19], radius=3, fill=BLUE if it["value"] else FIELD)
        if it["value"]:
            d.line([(x + 5, y + 11), (x + 9, y + 15), (x + 15, y + 7)], fill=TEXT, width=2)
        d.text((x + 24, y + 3), _fit(d, it["text"], w - 24), font=FONT, fill=TEXT)
        return LINE
    if it["type"] == "ENUM" and it["expand"]:
        ch = it["choices"]
        cw = w // max(1, len(ch))
        for k, (ident, name) in enumerate(ch):
            d.rectangle([x + k * cw, y + 1, x + (k + 1) * cw - 1, y + LINE - 1], fill=BLUE if ident == it["value"] else BUTTON)
            d.text((x + k * cw + (cw - d.textlength(name, font=FONT)) / 2, y + 3), name, font=FONT, fill=TEXT)
        return LINE + 2
    label_w = min(int(w * 0.45), int(d.textlength(it["text"], font=FONT)) + 12)
    if it["type"] in ("FLOAT", "INT"):
        d.rounded_rectangle([x, y + 1, x + w, y + LINE - 1], radius=4, fill=FIELD)
        t = _fit(d, f"{it['text']}: {_value(it)}", w)
        d.text((x + (w - d.textlength(t, font=FONT)) / 2, y + 3), t, font=FONT, fill=TEXT)
        return LINE + 2
    d.text((x + 2, y + 3), _fit(d, it["text"], label_w), font=FONT, fill=TEXT)
    d.rounded_rectangle([x + label_w, y + 1, x + w, y + LINE - 1], radius=4, fill=FIELD)
    d.text((x + label_w + 6, y + 3), _fit(d, _value(it), w - label_w - 16), font=FONT,
           fill=TEXT if it["value"] else DIM)
    if it["type"] == "ENUM":
        _triangle(d, x + w - 14, y + 9)
    return LINE + 2


def _triangle(d, x, y) -> None:
    """A small down-pointing triangle (the fonts lack the ▾ glyph)."""
    d.polygon([(x, y), (x + 9, y), (x + 4.5, y + 6)], fill=TEXT)


def panel_png(panels: list[dict], path: Path) -> None:
    img = Image.new("RGB", (W, 3000), BG)
    d = ImageDraw.Draw(img)
    y = 0
    d.rectangle([0, 0, W, 30], fill=(30, 30, 30))
    d.text((PAD, 6), "Sidebar (N) › Gigasplat", font=BOLD, fill=TEXT)
    y = 36
    for p in panels:
        d.rectangle([0, y, W, y + 26], fill=HEAD)
        _triangle(d, PAD, y + 10)
        d.text((PAD + 16, y + 4), p["label"], font=BOLD, fill=TEXT)
        y += 32
        y += draw_items(d, p["items"], PAD, y, W - 2 * PAD) + 10
    img.crop((0, 0, W, y)).save(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "assets" / "studio")
    ap.add_argument("--blender", default=None)
    a = ap.parse_args()
    from gigasplat.blender.run import blender_or_raise

    work = REPO / "work" / "studio-docs"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    scene = work / "hero-boat.yaml"
    shutil.copyfile(REPO / "examples" / "egypt-canal" / "hero-boat.yaml", scene)
    boat = [24.0, 1.0, 0.6]  # the inscription in Blender axes
    args = {"steps": ["register", "open", "focus", "world", "estimate", "plan", "panels", "picture"],
            "scene": str(scene), "work": str(work / "work"), "out_dir": str(work), "result_path": str(work / "res.json"),
            "cursor": [70.0, -6.0, 1.0], "finest_mm": 5.0, "falloff_mm": 50.0, "point_size": 0.09, "marker_r": 1.2,
            "pictures": [
                {"name": "world", "eye": [-22.0, -48.0, 30.0], "target": [55.0, 0.0, 0.0], "lens_mm": 24.0,
                 "hide": ["Gigasplat plan"]},
                {"name": "plan", "eye": [boat[0] - 55.0, boat[1] - 85.0, 75.0], "target": [boat[0] + 25.0, boat[1], 0.0],
                 "lens_mm": 28.0, "hide": ["Gigasplat world"]}]}
    (work / "args.json").write_text(json.dumps(args), encoding="utf-8")
    env = dict(os.environ, GIGASPLAT_PYTHON=sys.executable, GIGASPLAT_REPO=str(REPO))
    t0 = time.time()
    proc = subprocess.run([str(blender_or_raise(a.blender)), "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(REPO / "tests" / "studio_session.py"), "--", str(work / "args.json")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=900)
    (work / "blender.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        print((proc.stdout + proc.stderr)[-2000:])
        return 1
    res = json.loads((work / "res.json").read_text(encoding="utf-8"))
    a.out.mkdir(parents=True, exist_ok=True)
    panel_png(res["panels"], a.out / "panel.png")
    for p in res["pictures"]:
        shutil.copyfile(p, a.out / Path(p).name)
    print(json.dumps({"seconds": round(time.time() - t0, 1), "steps": res["seconds"], "world": res["world"]["info"],
                      "estimate": res["estimate"]["summary"], "plan": res["plan"]["info"],
                      "collections": res["plan"]["collections"], "focus": res["focus"]["message"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

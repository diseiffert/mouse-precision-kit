# -*- coding: utf-8 -*-
"""Coordinate-grid layer for Alexa UI Kit.

* Invisible math mode: cell 'G4', sub-cell 'G4.55' / 'G4:5,5', direct 'x,y'  -> exact (x, y) pixels.
* grid-shot : screenshot + labelled grid (A1..P9 default 16x9) + pixel rulers; --zoom <cell> crops a cell,
              enlarges it and draws a 10x10 sub-grid.
* grid-uia  : grid-shot + numbered boxes (#1, #2...) on real UIA elements + JSON id -> element.
All drawings happen on the captured image in memory; nothing is drawn on the real screen.
Imported lazily by ui_kit.py only for grid-* commands.
"""
import json
import math
import os
import re
import string

from PIL import Image, ImageDraw, ImageFont

DEFAULT_COLS = 16
DEFAULT_ROWS = 9
SUB = 10


# ------------------------------------------------------------------ geometry
def screen_bounds():
    """Primary monitor bounds in physical pixels (x, y, w, h)."""
    import mss
    with mss.MSS() as sct:
        m = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        return (m["left"], m["top"], m["width"], m["height"])


def col_label(i):
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = string.ascii_uppercase[r] + s
    return s


def col_index(label):
    n = 0
    for ch in label.upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def cell_rect(col, row, bounds, cols=DEFAULT_COLS, rows=DEFAULT_ROWS):
    ox, oy, W, H = bounds
    cw, ch = W / cols, H / rows
    left = ox + col * cw
    top = oy + row * ch
    return (left, top, left + cw, top + ch)


_RE_XY = re.compile(r"^\(?\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*(-?\d+(?:\.\d+)?)\s*\)?$")
_RE_CELL = re.compile(r"^([A-Za-z]{1,2})(\d{1,3})(?:(?:\.(\d)(\d))|(?::(\d)\s*,\s*(\d)))?$")


def resolve(ref, bounds=None, cols=DEFAULT_COLS, rows=DEFAULT_ROWS):
    """Resolve a reference to dict {x, y, kind, ref, cell, subcell?}. x,y are integer pixels (rounded)."""
    if bounds is None:
        bounds = screen_bounds()
    s = str(ref).strip()
    m = _RE_XY.match(s)
    if m:
        x, y = float(m.group(1)), float(m.group(2))
        return {"ref": s, "kind": "xy", "x": int(round(x)), "y": int(round(y)),
                "cell": cell_of(x, y, bounds, cols, rows)}
    m = _RE_CELL.match(s)
    if not m:
        raise ValueError(f"invalid grid reference: {ref!r} (use 'G4', 'G4.55', 'G4:5,5' or 'x,y')")
    col = col_index(m.group(1))
    row = int(m.group(2)) - 1
    if not (0 <= col < cols and 0 <= row < rows):
        raise ValueError(f"cell {s!r} outside {cols}x{rows} grid")
    l, t, r, b = cell_rect(col, row, bounds, cols, rows)
    cell = f"{col_label(col)}{row + 1}"
    sx = m.group(3) if m.group(3) is not None else m.group(5)
    sy = m.group(4) if m.group(4) is not None else m.group(6)
    if sx is None:
        x, y = (l + r) / 2, (t + b) / 2
        return {"ref": s, "kind": "cell", "cell": cell, "x": int(round(x)), "y": int(round(y)),
                "rect": [round(v, 2) for v in (l, t, r, b)]}
    sx, sy = int(sx), int(sy)
    sw, sh = (r - l) / SUB, (b - t) / SUB
    x, y = l + (sx + 0.5) * sw, t + (sy + 0.5) * sh
    return {"ref": s, "kind": "subcell", "cell": cell, "subcell": [sx, sy],
            "x": int(round(x)), "y": int(round(y)),
            "rect": [round(v, 2) for v in (l + sx * sw, t + sy * sh, l + (sx + 1) * sw, t + (sy + 1) * sh)]}


def cell_of(x, y, bounds=None, cols=DEFAULT_COLS, rows=DEFAULT_ROWS, with_sub=True):
    if bounds is None:
        bounds = screen_bounds()
    ox, oy, W, H = bounds
    fx = (x - ox) / (W / cols)
    fy = (y - oy) / (H / rows)
    col = min(cols - 1, max(0, int(math.floor(fx))))
    row = min(rows - 1, max(0, int(math.floor(fy))))
    lab = f"{col_label(col)}{row + 1}"
    if with_sub:
        sx = min(SUB - 1, max(0, int((fx - col) * SUB)))
        sy = min(SUB - 1, max(0, int((fy - row) * SUB)))
        lab_sub = f"{lab}.{sx}{sy}"
        return lab_sub
    return lab


def cell_map(bounds, cols=DEFAULT_COLS, rows=DEFAULT_ROWS):
    out = {}
    for c in range(cols):
        for r in range(rows):
            l, t, rr, b = cell_rect(c, r, bounds, cols, rows)
            out[f"{col_label(c)}{r + 1}"] = {"rect": [round(v, 2) for v in (l, t, rr, b)],
                                             "center": [int(round((l + rr) / 2)), int(round((t + b) / 2))]}
    return out


# ------------------------------------------------------------------ drawing
def _font(size):
    for name in ("arialbd.ttf", "arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", name), size)
        except Exception:
            continue
    return ImageFont.load_default()


def _text_box(dr, xy, text, font, fill=(255, 255, 0), bg=(0, 0, 0, 170), anchor="mm"):
    try:
        bb = dr.textbbox(xy, text, font=font, anchor=anchor)
    except Exception:
        bb = (xy[0] - 10, xy[1] - 7, xy[0] + 10, xy[1] + 7)
    dr.rectangle([bb[0] - 2, bb[1] - 1, bb[2] + 2, bb[3] + 1], fill=bg)
    dr.text(xy, text, font=font, fill=fill, anchor=anchor)


def draw_cell_grid(img, origin, bounds, cols=DEFAULT_COLS, rows=DEFAULT_ROWS, ruler=True, alpha=150):
    """Overlay cols x rows labelled grid + pixel rulers on the image (image coords = screen - origin)."""
    base = img.convert("RGBA")
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    ox, oy = origin
    bx, by, W, H = bounds
    cw, ch = W / cols, H / rows
    f = _font(max(12, int(min(cw, ch) / 5)))
    for c in range(cols + 1):
        x = bx + c * cw - ox
        dr.line([(x, by - oy), (x, by + H - oy)], fill=(255, 60, 60, alpha if c not in (0, cols) else 230), width=1)
    for r in range(rows + 1):
        y = by + r * ch - oy
        dr.line([(bx - ox, y), (bx + W - ox, y)], fill=(0, 210, 255, alpha if r not in (0, rows) else 230), width=1)
    for c in range(cols):
        for r in range(rows):
            cx = bx + (c + 0.5) * cw - ox
            cy = by + (r + 0.5) * ch - oy
            _text_box(dr, (cx, cy), f"{col_label(c)}{r + 1}", f, bg=(0, 0, 0, 120))
    if ruler:
        fr = _font(12)
        step = 100
        x = bx - (bx % step) + (step if bx % step else 0)
        while x < bx + W:
            xi = x - ox
            dr.line([(xi, by - oy), (xi, by - oy + 8)], fill=(255, 255, 255, 255), width=1)
            dr.line([(xi, by + H - oy - 8), (xi, by + H - oy)], fill=(255, 255, 255, 255), width=1)
            _text_box(dr, (xi + 2, by - oy + 9), str(x), fr, fill=(255, 255, 255), anchor="lt")
            _text_box(dr, (xi + 2, by + H - oy - 9), str(x), fr, fill=(255, 255, 255), anchor="lb")
            x += step
        y = by - (by % step) + (step if by % step else 0)
        while y < by + H:
            yi = y - oy
            dr.line([(bx - ox, yi), (bx - ox + 8, yi)], fill=(255, 255, 255, 255), width=1)
            dr.line([(bx + W - ox - 8, yi), (bx + W - ox, yi)], fill=(255, 255, 255, 255), width=1)
            _text_box(dr, (bx - ox + 10, yi + 1), str(y), fr, fill=(255, 255, 255), anchor="lt")
            _text_box(dr, (bx + W - ox - 10, yi + 1), str(y), fr, fill=(255, 255, 255), anchor="rt")
            y += step
    return Image.alpha_composite(base, ov).convert("RGB")


def draw_zoom(img, origin, bounds, cell, cols=DEFAULT_COLS, rows=DEFAULT_ROWS, target=900):
    """Crop one cell, enlarge, draw 10x10 sub-grid labelled 00..99 (sx sy) and pixel rulers."""
    info = resolve(cell, bounds, cols, rows)
    if info["kind"] == "xy":
        raise ValueError("--zoom expects a cell like G4")
    l, t, r, b = info["rect"]
    ox, oy = origin
    W, H = img.size
    # pad by 1 sub-cell? no: exact cell, but clamp to image
    cl, ct = max(0, int(math.floor(l - ox))), max(0, int(math.floor(t - oy)))
    cr, cb = min(W, int(math.ceil(r - ox))), min(H, int(math.ceil(b - oy)))
    crop = img.crop((cl, ct, cr, cb))
    scale = max(1, int(target / max(1, max(crop.size))))
    big = crop.resize((crop.size[0] * scale, crop.size[1] * scale), Image.NEAREST).convert("RGBA")
    ov = Image.new("RGBA", big.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    cw, ch = (r - l), (b - t)
    f = _font(max(12, int(min(big.size) / 22)))
    fr = _font(11)
    for i in range(SUB + 1):
        x = (l + i * cw / SUB - ox - cl) * scale
        y = (t + i * ch / SUB - oy - ct) * scale
        major = i in (0, SUB)
        dr.line([(x, 0), (x, big.size[1])], fill=(255, 60, 60, 240 if major else 170), width=2 if major else 1)
        dr.line([(0, y), (big.size[0], y)], fill=(0, 210, 255, 240 if major else 170), width=2 if major else 1)
    subs = {}
    for sx in range(SUB):
        for sy in range(SUB):
            cxp = l + (sx + 0.5) * cw / SUB
            cyp = t + (sy + 0.5) * ch / SUB
            X = (cxp - ox - cl) * scale
            Y = (cyp - oy - ct) * scale
            _text_box(dr, (X, Y), f"{sx}{sy}", f, bg=(0, 0, 0, 120))
            subs[f"{info['cell']}.{sx}{sy}"] = {"center": [int(round(cxp)), int(round(cyp))]}
    # pixel ruler every 10 px along top/left
    step = 10
    px = int(math.ceil((cl + ox) / step) * step)
    while px < cr + ox:
        X = (px - ox - cl) * scale
        dr.line([(X, 0), (X, 6)], fill=(255, 255, 255, 255))
        if (px // step) % 2 == 0:
            _text_box(dr, (X + 1, 7), str(px), fr, fill=(255, 255, 255), anchor="lt")
        px += step
    py = int(math.ceil((ct + oy) / step) * step)
    while py < cb + oy:
        Y = (py - oy - ct) * scale
        dr.line([(0, Y), (6, Y)], fill=(255, 255, 255, 255))
        if (py // step) % 2 == 0:
            _text_box(dr, (7, Y + 1), str(py), fr, fill=(255, 255, 255), anchor="lt")
        py += step
    _text_box(dr, (big.size[0] - 4, 4), f"ZOOM {info['cell']}", _font(16), fill=(0, 255, 120), anchor="rt")
    out = Image.alpha_composite(big, ov).convert("RGB")
    return out, {"cell": info["cell"], "crop": [cl + ox, ct + oy, cr - cl, cb - ct], "scale": scale,
                 "subcells": subs}


def draw_uia_boxes(img, origin, elements):
    base = img.convert("RGBA")
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    f = _font(14)
    ox, oy = origin
    for k, el in elements.items():
        r = el.get("rect")
        if not r:
            continue
        box = [r["left"] - ox, r["top"] - oy, r["right"] - ox, r["bottom"] - oy]
        dr.rectangle(box, outline=(0, 255, 80, 255), width=2)
        _text_box(dr, (box[0] + 1, box[1] + 1), f"#{k}", f, fill=(0, 0, 0), bg=(0, 255, 80, 230), anchor="lt")
    return Image.alpha_composite(base, ov).convert("RGB")


def save_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=str)

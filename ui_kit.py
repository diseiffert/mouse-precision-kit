# -*- coding: utf-8 -*-
"""Alexa UI Kit - precise Windows GUI automation helper.

Tools: pywinauto (UIA), AutoHotkey v2 (portable), PyAutoGUI, mss, Pillow.
Usage (from the kit folder):
  .venv\\Scripts\\python.exe ui_kit.py <command> [options]
Commands: windows | tree | find | uia-click | screenshot | cursor | click | drag | ahk | self-test
Grid layer (grid.py, lazy-loaded): grid-resolve | grid-shot | grid-uia | grid-click | grid-drag | grid-path
Grid refs: cell 'G4' (16x9 A1..P9), sub-cell 'G4.55' or 'G4:5,5' (10x10), direct pixels 'x,y'.
Every command prints JSON to stdout.
"""
import sys

# ---- DPI awareness MUST be set before any GUI/screen library is imported ----
DPI_MODE = "none"
try:
    import ctypes
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            DPI_MODE = "per-monitor-v2"
    except Exception:
        pass
    if DPI_MODE == "none":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            DPI_MODE = "per-monitor"
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
            DPI_MODE = "system"
except Exception as _e:  # pragma: no cover
    DPI_MODE = "error: %s" % _e

import argparse
import json
import os
import subprocess
import math
import tempfile
import time
from datetime import datetime

KIT_DIR = os.path.dirname(os.path.abspath(__file__))
AHK_EXE = os.path.join(KIT_DIR, "ahk", "AutoHotkey64.exe")
AHK_DIR = os.path.join(KIT_DIR, "ahk-scripts")
SHOT_DIR = os.path.join(KIT_DIR, "screenshots")

import mss
from PIL import Image, ImageChops, ImageDraw


# ---------------------------------------------------------------- helpers
def out(obj, code=0):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n")
    sys.exit(code)


def ts():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def grab(region=None):
    """Capture screen (physical pixels, DPI-aware). region = (x, y, w, h)."""
    with mss.MSS() as sct:
        if region:
            x, y, w, h = region
            mon = {"left": int(x), "top": int(y), "width": int(w), "height": int(h)}
        else:
            mon = sct.monitors[0]  # virtual screen (all monitors)
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return img, (mon["left"], mon["top"])


def parse_region(s):
    if not s:
        return None
    parts = [int(float(p)) for p in s.replace(";", ",").split(",")]
    if len(parts) != 4:
        raise ValueError("--region must be x,y,w,h")
    return tuple(parts)


def diff_images(a, b, threshold=12):
    if a.size != b.size:
        return {"changed_pixels": None, "note": "size mismatch"}
    d = ImageChops.difference(a, b).convert("L")
    mask = d.point(lambda v: 255 if v > threshold else 0)
    bbox = mask.getbbox()
    hist = mask.histogram()
    changed = hist[255] if len(hist) > 255 else 0
    total = a.size[0] * a.size[1]
    return {
        "changed_pixels": changed,
        "changed_percent": round(100.0 * changed / total, 4) if total else 0,
        "changed_bbox": list(bbox) if bbox else None,
    }


def cursor_pos():
    import pyautogui
    p = pyautogui.position()
    return [int(p.x), int(p.y)]


def dpi_info():
    info = {"dpi_mode": DPI_MODE}
    try:
        info["system_dpi"] = int(ctypes.windll.user32.GetDpiForSystem())
        info["scale_percent"] = round(info["system_dpi"] / 96.0 * 100)
    except Exception:
        pass
    try:
        info["virtual_screen"] = [ctypes.windll.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79)]
    except Exception:
        pass
    return info


def run_ahk(script_text, args=None, timeout=30):
    """Run an AutoHotkey v2 script text from a temp file in ahk-scripts. Returns (rc, stdout, stderr)."""
    os.makedirs(AHK_DIR, exist_ok=True)
    fd, path = tempfile.mkstemp(suffix=".ahk", prefix="run-", dir=AHK_DIR)
    with os.fdopen(fd, "w", encoding="utf-8-sig") as f:  # BOM => AHK reads UTF-8
        f.write(script_text)
    try:
        cmd = [AHK_EXE, "/ErrorStdOut=UTF-8", path] + [str(a) for a in (args or [])]
        p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        dec = lambda b: b.decode("utf-8", "replace").strip()
        return p.returncode, dec(p.stdout), dec(p.stderr)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def ahk_quote(s):
    return '"' + str(s).replace('"', '""') + '"'


# ---------------------------------------------------------------- UIA
def desktop():
    from pywinauto import Desktop
    return Desktop(backend="uia")


def rect_of(r):
    return {"left": r.left, "top": r.top, "right": r.right, "bottom": r.bottom,
            "width": r.width(), "height": r.height(),
            "center": [(r.left + r.right) // 2, (r.top + r.bottom) // 2]}


def list_windows(include_hidden=False):
    res = []
    for w in desktop().windows(visible_only=not include_hidden):
        try:
            ei = w.element_info
            title = ei.name or ""
            if not title and not include_hidden:
                continue
            res.append({"title": title, "hwnd": ei.handle, "class": ei.class_name,
                        "pid": ei.process_id, "rect": rect_of(ei.rectangle)})
        except Exception:
            continue
    return res


def find_window(substr, exact=False):
    subs = substr.casefold()
    wins = list_windows()
    for w in wins:
        if (w["title"] == substr) if exact else (subs in w["title"].casefold()):
            return w
    return None


def wrap(hwnd):
    from pywinauto import Desktop
    return Desktop(backend="uia").window(handle=hwnd).wrapper_object()


def elem_dict(ei, depth):
    try:
        r = ei.rectangle
        rect = rect_of(r)
    except Exception:
        rect = None
    d = {"depth": depth, "name": ei.name, "control_type": ei.control_type,
         "automation_id": ei.automation_id, "class": ei.class_name, "rect": rect}
    try:
        d["enabled"] = ei.enabled
    except Exception:
        pass
    return d


def walk(ei, depth, max_depth, acc, limit):
    if len(acc) >= limit:
        return
    acc.append(elem_dict(ei, depth))
    if depth >= max_depth:
        return
    try:
        children = ei.children()
    except Exception:
        children = []
    for c in children:
        walk(c, depth + 1, max_depth, acc, limit)


def find_elements(hwnd, name=None, control_type=None, automation_id=None, exact=False, max_depth=12):
    root = wrap(hwnd).element_info
    found = []
    stack = [(root, 0)]
    while stack:
        ei, d = stack.pop()
        try:
            ok = True
            if name is not None:
                n = (ei.name or "")
                ok = ok and ((n == name) if exact else (name.casefold() in n.casefold()))
            if control_type is not None:
                ok = ok and ((ei.control_type or "").casefold() == control_type.casefold())
            if automation_id is not None:
                ok = ok and ((ei.automation_id or "") == automation_id)
            if ok and (name is not None or control_type is not None or automation_id is not None) and d > 0:
                found.append(elem_dict(ei, d) | {"_ei": ei})
        except Exception:
            pass
        if d < max_depth:
            try:
                for c in reversed(ei.children()):
                    stack.append((c, d + 1))
            except Exception:
                pass
    return found


# ---------------------------------------------------------------- verify helpers
class Verifier:
    def __init__(self, verify_dir, tag, region=None):
        self.dir = verify_dir
        self.tag = tag
        self.region = region
        self.before = None
        self.stamp = ts()

    def snap_before(self):
        if not self.dir:
            return
        os.makedirs(self.dir, exist_ok=True)
        self.before, _ = grab(self.region)
        self.before_path = os.path.join(self.dir, f"{self.tag}-{self.stamp}-before.png")
        self.before.save(self.before_path)

    def snap_after(self, settle=0.4):
        if not self.dir:
            return {}
        time.sleep(settle)
        after, _ = grab(self.region)
        after_path = os.path.join(self.dir, f"{self.tag}-{self.stamp}-after.png")
        after.save(after_path)
        res = {"before": self.before_path, "after": after_path}
        res.update(diff_images(self.before, after))
        return res


# ---------------------------------------------------------------- commands
def cmd_windows(a):
    out({"ok": True, "dpi": dpi_info(), "windows": list_windows(a.all)})


def cmd_tree(a):
    w = find_window(a.title)
    if not w:
        out({"ok": False, "error": f"window not found: {a.title}"}, 2)
    acc = []
    walk(wrap(w["hwnd"]).element_info, 0, a.depth, acc, a.limit)
    out({"ok": True, "window": w, "depth": a.depth, "count": len(acc), "elements": acc})


def cmd_find(a):
    w = find_window(a.title)
    if not w:
        out({"ok": False, "error": f"window not found: {a.title}"}, 2)
    els = find_elements(w["hwnd"], a.name, a.control_type, a.automation_id, a.exact, a.max_depth)
    for e in els:
        e.pop("_ei", None)
    out({"ok": True, "window": w, "count": len(els), "matches": els})


def cmd_uia_click(a):
    w = find_window(a.title)
    if not w:
        out({"ok": False, "error": f"window not found: {a.title}"}, 2)
    els = find_elements(w["hwnd"], a.name, a.control_type, a.automation_id, a.exact, a.max_depth)
    if not els:
        out({"ok": False, "error": "element not found", "window": w}, 2)
    if a.index >= len(els):
        out({"ok": False, "error": f"index {a.index} out of range ({len(els)} matches)"}, 2)
    el = els[a.index]
    ei = el.pop("_ei")
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "uia-click", region)
    v.snap_before()
    method = a.method
    used = None
    err = None
    if method in ("auto", "invoke"):
        # InvokePattern / TogglePattern: acts on the control without moving the physical mouse
        for pat in ("invoke", "toggle", "select", "expand_collapse"):
            try:
                wrapper = wrap(w["hwnd"]).__class__(ei)
                if pat == "invoke":
                    wrapper.iface_invoke.Invoke()
                elif pat == "toggle":
                    wrapper.iface_toggle.Toggle()
                elif pat == "select":
                    wrapper.iface_selection_item.Select()
                else:
                    st = wrapper.iface_expand_collapse.CurrentExpandCollapseState
                    (wrapper.iface_expand_collapse.Collapse if st == 1 else wrapper.iface_expand_collapse.Expand)()
                used = "uia-" + pat
                break
            except Exception as e:
                err = str(e)
        if used is None and method == "invoke":
            out({"ok": False, "error": "no invokable UIA pattern: %s" % err, "element": el}, 3)
    if used is None:
        cx, cy = el["rect"]["center"]
        do_click(cx, cy, a.button, False, "ahk")
        used = "mouse-center"
    res = {"ok": True, "window": w, "element": el, "matches": len(els), "method": used,
           "cursor": cursor_pos()}
    res["verify"] = v.snap_after()
    out(res)


def draw_grid(img, origin, step, label_step):
    img = img.copy()
    dr = ImageDraw.Draw(img)
    ox, oy = origin
    W, H = img.size
    # vertical lines at screen x multiples of step
    x0 = (-ox) % step
    for x in range(x0, W, step):
        sx = x + ox
        major = (sx % label_step == 0)
        dr.line([(x, 0), (x, H)], fill=(255, 0, 0) if major else (255, 160, 160), width=1)
        if major:
            dr.text((x + 2, 2), str(sx), fill=(255, 255, 0))
    y0 = (-oy) % step
    for y in range(y0, H, step):
        sy = y + oy
        major = (sy % label_step == 0)
        dr.line([(0, y), (W, y)], fill=(0, 200, 255) if major else (160, 220, 255), width=1)
        if major:
            dr.text((2, y + 2), str(sy), fill=(255, 255, 0))
    return img


def cmd_screenshot(a):
    region = parse_region(a.region)
    img, origin = grab(region)
    if a.grid:
        img = draw_grid(img, origin, a.grid_step, a.grid_step * 2)
    path = a.out or os.path.join(SHOT_DIR, f"shot-{ts()}.png")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    out({"ok": True, "path": path, "size": list(img.size), "origin": list(origin),
         "region": region, "grid": bool(a.grid), "dpi": dpi_info()})


def cmd_cursor(a):
    import pyautogui
    s = pyautogui.size()
    out({"ok": True, "cursor": cursor_pos(), "screen": [s.width, s.height], "dpi": dpi_info()})


def do_click(x, y, button="left", double=False, engine="ahk"):
    x, y = int(round(x)), int(round(y))
    if engine == "ahk" and os.path.exists(AHK_EXE):
        btn = {"left": "Left", "right": "Right", "middle": "Middle"}[button]
        script = (
            'CoordMode "Mouse", "Screen"\n'
            'SendMode "Event"\n'
            f'MouseMove {x}, {y}, 0\n'
            f'Click "{btn}"' + (' 2' if double else '') + '\n'
            'ExitApp\n'
        )
        rc, so, se = run_ahk(script)
        if rc != 0:
            raise RuntimeError(f"AHK click failed rc={rc}: {se}")
        return "ahk"
    import pyautogui
    pyautogui.FAILSAFE = False
    if double:
        pyautogui.doubleClick(x, y, button=button)
    else:
        pyautogui.click(x, y, button=button)
    return "pyautogui"


def cmd_click(a):
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "click", region)
    v.snap_before()
    used = do_click(a.x, a.y, a.button, a.double, a.engine)
    res = {"ok": True, "x": a.x, "y": a.y, "button": a.button, "double": a.double,
           "engine": used, "cursor_after": cursor_pos()}
    res["verify"] = v.snap_after()
    out(res)


def cmd_drag(a):
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "drag", region)
    v.snap_before()
    x1, y1, x2, y2 = [int(round(t)) for t in (a.x1, a.y1, a.x2, a.y2)]
    speed = max(0, min(100, int(a.speed)))
    btn = {"left": "Left", "right": "Right", "middle": "Middle"}[a.button]
    used = "ahk"
    if os.path.exists(AHK_EXE) and a.engine == "ahk":
        # smooth: interpolate in small steps while holding the button
        steps = max(2, int(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / max(1, (101 - speed) / 4)))
        delay = max(5, int((101 - speed) / 2))
        script = (
            'CoordMode "Mouse", "Screen"\n'
            'SendMode "Event"\n'
            f'MouseMove {x1}, {y1}, 0\n'
            f'Click "{btn} Down"\n'
            f'Loop {steps} {{\n'
            f'    nx := Round({x1} + ({x2} - {x1}) * A_Index / {steps})\n'
            f'    ny := Round({y1} + ({y2} - {y1}) * A_Index / {steps})\n'
            f'    MouseMove nx, ny, 0\n'
            f'    Sleep {delay}\n'
            '}\n'
            f'MouseMove {x2}, {y2}, 0\n'
            f'Click "{btn} Up"\n'
            'ExitApp\n'
        )
        rc, so, se = run_ahk(script, timeout=120)
        if rc != 0:
            raise RuntimeError(f"AHK drag failed rc={rc}: {se}")
    else:
        import pyautogui
        pyautogui.FAILSAFE = False
        pyautogui.moveTo(x1, y1)
        pyautogui.dragTo(x2, y2, duration=max(0.2, (100 - speed) / 50.0), button=button)
        used = "pyautogui"
    res = {"ok": True, "from": [x1, y1], "to": [x2, y2], "speed": speed, "button": a.button,
           "engine": used, "cursor_after": cursor_pos()}
    res["verify"] = v.snap_after()
    out(res)


def cmd_ahk(a):
    """Run an arbitrary AutoHotkey v2 script file with the portable AutoHotkey64.exe."""
    p = subprocess.run([AHK_EXE, "/ErrorStdOut=UTF-8", a.script] + a.args, capture_output=True)
    out({"ok": p.returncode == 0, "rc": p.returncode,
         "stdout": p.stdout.decode("utf-8", "replace"), "stderr": p.stderr.decode("utf-8", "replace")},
        0 if p.returncode == 0 else 1)


def cmd_self_test(a):
    """Non-destructive: never moves the cursor and never changes window focus."""
    results = {}
    cur0 = None
    try:
        cur0 = cursor_pos()
    except Exception:
        pass

    # 1 DPI
    d = dpi_info()
    results["dpi_awareness"] = {"pass": DPI_MODE not in ("none",) and not DPI_MODE.startswith("error"), **d}

    # 2 pywinauto UIA window listing
    try:
        import pywinauto
        wins = list_windows()
        sample = None
        tree_count = None
        if wins:
            sample = wins[0]["title"]
            acc = []
            walk(wrap(wins[0]["hwnd"]).element_info, 0, 2, acc, 500)
            tree_count = len(acc)
        results["pywinauto_uia"] = {"pass": len(wins) > 0, "version": pywinauto.__version__,
                                    "visible_windows": len(wins), "sample_window": sample,
                                    "sample_tree_depth2_elements": tree_count,
                                    "titles": [w["title"] for w in wins][:15]}
    except Exception as e:
        results["pywinauto_uia"] = {"pass": False, "error": repr(e)}

    # 3 mss screenshot
    try:
        os.makedirs(SHOT_DIR, exist_ok=True)
        path = os.path.join(SHOT_DIR, "test-capture.png")
        img, origin = grab()
        img.save(path, optimize=True)
        extrema = img.convert("L").getextrema()
        results["mss_screenshot"] = {"pass": img.size[0] > 0 and extrema[1] > extrema[0],
                                     "mss_version": mss.__version__, "path": path,
                                     "size": list(img.size), "origin": list(origin),
                                     "bytes": os.path.getsize(path)}
        # grid variant for visual targeting check
        gpath = os.path.join(SHOT_DIR, "test-capture-grid.png")
        draw_grid(img, origin, 50, 100).save(gpath, optimize=True)
        results["screenshot_grid"] = {"pass": os.path.exists(gpath), "path": gpath,
                                      "bytes": os.path.getsize(gpath)}
    except Exception as e:
        results["mss_screenshot"] = {"pass": False, "error": repr(e)}

    # 4 pyautogui read-only
    try:
        import pyautogui
        s = pyautogui.size()
        p = pyautogui.position()
        import PIL
        results["pyautogui"] = {"pass": s.width > 0 and s.height > 0, "version": pyautogui.__version__,
                                "screen": [s.width, s.height], "cursor": [int(p.x), int(p.y)],
                                "pillow_version": PIL.__version__}
        try:
            import cv2
            results["opencv"] = {"pass": True, "version": cv2.__version__}
        except Exception as e:
            results["opencv"] = {"pass": False, "error": repr(e)}
    except Exception as e:
        results["pyautogui"] = {"pass": False, "error": repr(e)}

    # 5 AutoHotkey v2 eval (no mouse/focus change)
    try:
        exists = os.path.exists(AHK_EXE)
        rc, so, se = run_ahk('FileAppend A_AhkVersion "|" (A_PtrSize*8) "-bit|" A_CoordModeMouse, "*"\nExitApp\n')
        ver = so.split("|")[0] if so else ""
        results["autohotkey_v2"] = {"pass": exists and rc == 0 and ver.startswith("2."), "path": AHK_EXE,
                                    "exists": exists, "rc": rc, "eval_output": so, "stderr": se,
                                    "file_version": None}
        try:
            import win32api  # from pywin32
            info = win32api.GetFileVersionInfo(AHK_EXE, "\\")
            ms, ls = info["FileVersionMS"], info["FileVersionLS"]
            results["autohotkey_v2"]["file_version"] = f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
        except Exception:
            pass
    except Exception as e:
        results["autohotkey_v2"] = {"pass": False, "error": repr(e)}

    cur1 = cursor_pos()
    results["cursor_unchanged"] = {"pass": cur0 == cur1, "before": cur0, "after": cur1}
    results["python"] = sys.version.split()[0]
    all_pass = all(v.get("pass") for k, v in results.items() if isinstance(v, dict))
    out({"ok": all_pass, "results": results}, 0 if all_pass else 1)


# ---------------------------------------------------------------- grid layer (lazy)
def _grid():
    if KIT_DIR not in sys.path:
        sys.path.insert(0, KIT_DIR)
    import grid
    return grid


def _grid_bounds(a):
    g = _grid()
    if getattr(a, "bounds", None):
        return parse_region(a.bounds)
    return g.screen_bounds()


def _resolve_ref(a, ref):
    g = _grid()
    return g.resolve(ref, _grid_bounds(a), a.cols, a.rows)


def _foreground_window_info():
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    from pywinauto import Desktop
    w = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
    ei = w.element_info
    return {"title": ei.name or "", "hwnd": hwnd, "class": ei.class_name, "pid": ei.process_id,
            "rect": rect_of(ei.rectangle)}


def _uia_elements(hwnd, max_depth=8, limit=400, min_size=4):
    """Collect visible, sized descendant elements (excluding the window itself)."""
    root = wrap(hwnd).element_info
    acc = []
    stack = [(root, 0)]
    while stack and len(acc) < limit:
        ei, d = stack.pop()
        if d > 0:
            try:
                r = ei.rectangle
                if r.width() >= min_size and r.height() >= min_size and not getattr(ei, "visible", True) is False:
                    try:
                        offscreen = bool(ei.element.CurrentIsOffscreen)
                    except Exception:
                        offscreen = False
                    if not offscreen:
                        acc.append(elem_dict(ei, d))
            except Exception:
                pass
        if d < max_depth:
            try:
                for c in reversed(ei.children()):
                    stack.append((c, d + 1))
            except Exception:
                pass
    return acc


def _uia_numbered(a):
    g = _grid()
    if getattr(a, "title", None):
        w = find_window(a.title)
        if not w:
            raise LookupError(f"window not found: {a.title}")
    else:
        w = _foreground_window_info()
    bounds = _grid_bounds(a)
    els = _uia_elements(w["hwnd"], a.max_depth, a.limit)
    elements = {}
    for i, e in enumerate(els, 1):
        r = e["rect"]
        c = r["center"] if r else None
        elements[str(i)] = {"name": e["name"], "control_type": e["control_type"],
                            "automation_id": e["automation_id"], "class": e["class"],
                            "enabled": e.get("enabled"), "depth": e["depth"], "rect": r, "center": c,
                            "grid_cell": g.cell_of(c[0], c[1], bounds, a.cols, a.rows) if c else None}
    return w, bounds, elements


def cmd_grid_resolve(a):
    g = _grid()
    bounds = _grid_bounds(a)
    res = [g.resolve(r, bounds, a.cols, a.rows) for r in a.refs]
    out({"ok": True, "bounds": list(bounds), "cols": a.cols, "rows": a.rows, "resolved": res})


def cmd_grid_shot(a):
    g = _grid()
    bounds = _grid_bounds(a)
    img, origin = grab(None)
    stamp = ts()
    res = {"ok": True, "bounds": list(bounds), "origin": list(origin), "cols": a.cols, "rows": a.rows,
           "cell_size": [round(bounds[2] / a.cols, 2), round(bounds[3] / a.rows, 2)]}
    if a.zoom:
        out_img, zinfo = g.draw_zoom(img, origin, bounds, a.zoom, a.cols, a.rows, a.zoom_size)
        path = a.out or os.path.join(SHOT_DIR, f"grid-zoom-{zinfo['cell']}-{stamp}.png")
        res.update({"zoom": zinfo["cell"], "crop": zinfo["crop"], "scale": zinfo["scale"]})
        jdata = {"zoom": zinfo, "bounds": list(bounds), "cols": a.cols, "rows": a.rows}
    else:
        out_img = g.draw_cell_grid(img, origin, bounds, a.cols, a.rows, ruler=not a.no_ruler)
        path = a.out or os.path.join(SHOT_DIR, f"grid-shot-{stamp}.png")
        jdata = {"bounds": list(bounds), "cols": a.cols, "rows": a.rows, "cells": g.cell_map(bounds, a.cols, a.rows)}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    out_img.save(path)
    res["path"] = path
    res["size"] = list(out_img.size)
    if a.json:
        jp = a.json if isinstance(a.json, str) else os.path.splitext(path)[0] + ".json"
        g.save_json(jp, jdata)
        res["json"] = jp
    out(res)


def cmd_grid_uia(a):
    g = _grid()
    w, bounds, elements = _uia_numbered(a)
    img, origin = grab(None)
    img = g.draw_cell_grid(img, origin, bounds, a.cols, a.rows)
    img = g.draw_uia_boxes(img, origin, elements)
    stamp = ts()
    path = a.out or os.path.join(SHOT_DIR, f"grid-uia-{stamp}.png")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    jp = a.json or os.path.splitext(path)[0] + ".json"
    g.save_json(jp, {"window": w, "bounds": list(bounds), "cols": a.cols, "rows": a.rows, "elements": elements})
    out({"ok": True, "window": w, "count": len(elements), "path": path, "json": jp,
         "cols": a.cols, "rows": a.rows,
         "elements": {k: {kk: v[kk] for kk in ("name", "control_type", "center", "grid_cell")} for k, v in elements.items()}})


def _uia_target(a):
    """Return (x, y, info) from UIA if requested, else None."""
    if getattr(a, "uia_id", None) is None and not getattr(a, "name", None) and not getattr(a, "automation_id", None):
        return None
    if a.uia_id is not None:
        w, bounds, elements = _uia_numbered(a)
        el = elements.get(str(a.uia_id))
        if not el:
            raise LookupError(f"uia id {a.uia_id} not found ({len(elements)} elements)")
        return el["center"][0], el["center"][1], {"window": w, "element": el, "uia_id": a.uia_id}
    if not a.title:
        raise ValueError("--name/--automation-id requires --title")
    w = find_window(a.title)
    if not w:
        raise LookupError(f"window not found: {a.title}")
    els = find_elements(w["hwnd"], a.name, None, a.automation_id, a.exact, a.max_depth)
    if not els:
        raise LookupError("element not found")
    el = els[min(a.index, len(els) - 1)]
    el.pop("_ei", None)
    return el["rect"]["center"][0], el["rect"]["center"][1], {"window": w, "element": el, "matches": len(els)}


def cmd_grid_click(a):
    target = None
    method = "grid"
    info = None
    uia_err = None
    try:
        u = _uia_target(a)
    except Exception as e:
        u = None
        uia_err = repr(e)
        if not a.target:
            out({"ok": False, "error": uia_err}, 2)
    if u:
        x, y, info = u
        method = "uia"
    elif a.target:
        rr = _resolve_ref(a, a.target)
        x, y = rr["x"], rr["y"]
        info = rr
        method = "grid-fallback" if uia_err else "grid"
    else:
        out({"ok": False, "error": "give a target (cell/subcell/x,y) or --uia-id / --title+--name"}, 2)
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "grid-click", region)
    v.snap_before()
    used = do_click(x, y, a.button, a.double, a.engine)
    res = {"ok": True, "method": method, "x": x, "y": y, "target": info, "engine": used, "cursor_after": cursor_pos()}
    if uia_err:
        res["uia_error"] = uia_err
    res["verify"] = v.snap_after()
    out(res)


def _ahk_path(points, drag=False, duration=0.6, button="left"):
    """Move (optionally dragging) through points [(x,y),...]; each segment takes duration seconds."""
    btn = {"left": "Left", "right": "Right", "middle": "Middle"}[button]
    lines = ['CoordMode "Mouse", "Screen"', 'SendMode "Event"', f'MouseMove {points[0][0]}, {points[0][1]}, 0']
    if drag:
        lines.append(f'Click "{btn} Down"')
        lines.append('Sleep 40')
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        seglen = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, min(200, int(seglen / 6)))
        delay = max(1, int(duration * 1000 / steps))
        lines += [f'Loop {steps} {{',
                  f'    nx := Round({x1} + ({x2} - {x1}) * A_Index / {steps})',
                  f'    ny := Round({y1} + ({y2} - {y1}) * A_Index / {steps})',
                  '    MouseMove nx, ny, 0',
                  f'    Sleep {delay}',
                  '}',
                  f'MouseMove {x2}, {y2}, 0',
                  'Sleep 30']
    if drag:
        lines.append('Sleep 40')
        lines.append(f'Click "{btn} Up"')
    lines.append('ExitApp')
    rc, so, se = run_ahk("\n".join(lines) + "\n", timeout=180)
    if rc != 0:
        raise RuntimeError(f"AHK path failed rc={rc}: {se}")


def cmd_grid_drag(a):
    ra = _resolve_ref(a, a.origin)
    rb = _resolve_ref(a, a.dest)
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "grid-drag", region)
    v.snap_before()
    p1 = (ra["x"], ra["y"])
    p2 = (rb["x"], rb["y"])
    if a.duration is None:
        # same feel as the original 'drag' default speed=10
        import types
        ns = types.SimpleNamespace(x1=p1[0], y1=p1[1], x2=p2[0], y2=p2[1], speed=a.speed, button=a.button,
                                   engine="ahk", verify_dir=None, region=None)
        # reuse original implementation by calling AHK directly through cmd_drag would print JSON; replicate call:
        _orig_drag_ahk(p1, p2, a.speed, a.button)
    else:
        _ahk_path([p1, p2], drag=True, duration=a.duration, button=a.button)
    res = {"ok": True, "from": list(p1), "to": list(p2), "origin": ra, "dest": rb,
           "duration": a.duration, "speed": a.speed, "cursor_after": cursor_pos()}
    res["verify"] = v.snap_after()
    out(res)


def _orig_drag_ahk(p1, p2, speed, button="left"):
    x1, y1 = p1
    x2, y2 = p2
    speed = max(0, min(100, int(speed)))
    btn = {"left": "Left", "right": "Right", "middle": "Middle"}[button]
    steps = max(2, int(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / max(1, (101 - speed) / 4)))
    delay = max(5, int((101 - speed) / 2))
    script = (
        'CoordMode "Mouse", "Screen"\n'
        'SendMode "Event"\n'
        f'MouseMove {x1}, {y1}, 0\n'
        f'Click "{btn} Down"\n'
        f'Loop {steps} {{\n'
        f'    nx := Round({x1} + ({x2} - {x1}) * A_Index / {steps})\n'
        f'    ny := Round({y1} + ({y2} - {y1}) * A_Index / {steps})\n'
        f'    MouseMove nx, ny, 0\n'
        f'    Sleep {delay}\n'
        '}\n'
        f'MouseMove {x2}, {y2}, 0\n'
        f'Click "{btn} Up"\n'
        'ExitApp\n'
    )
    rc, so, se = run_ahk(script, timeout=120)
    if rc != 0:
        raise RuntimeError(f"AHK drag failed rc={rc}: {se}")


def cmd_grid_path(a):
    if len(a.points) < 1:
        out({"ok": False, "error": "need at least one point"}, 2)
    rs = [_resolve_ref(a, p) for p in a.points]
    pts = [(r["x"], r["y"]) for r in rs]
    region = parse_region(a.region)
    v = Verifier(a.verify_dir, "grid-path", region)
    v.snap_before()
    if len(pts) == 1:
        pts2 = [pts[0], pts[0]]
    else:
        pts2 = pts
    _ahk_path(pts2, drag=a.drag, duration=a.duration, button=a.button)
    res = {"ok": True, "points": [list(p) for p in pts], "resolved": rs, "drag": a.drag,
           "duration_per_segment": a.duration, "cursor_after": cursor_pos()}
    res["verify"] = v.snap_after()
    out(res)


def main():
    ap = argparse.ArgumentParser(description="Alexa UI Kit - precise Windows GUI automation")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("windows"); p.add_argument("--all", action="store_true", help="include untitled/hidden")
    p.set_defaults(fn=cmd_windows)

    p = sp.add_parser("tree"); p.add_argument("--title", required=True); p.add_argument("--depth", type=int, default=3)
    p.add_argument("--limit", type=int, default=2000); p.set_defaults(fn=cmd_tree)

    def elem_args(p):
        p.add_argument("--title", required=True)
        p.add_argument("--name")
        p.add_argument("--control-type")
        p.add_argument("--automation-id")
        p.add_argument("--exact", action="store_true", help="exact name match")
        p.add_argument("--max-depth", type=int, default=12)

    p = sp.add_parser("find"); elem_args(p); p.set_defaults(fn=cmd_find)

    p = sp.add_parser("uia-click"); elem_args(p)
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--method", choices=["auto", "invoke", "mouse"], default="auto")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--verify-dir"); p.add_argument("--region")
    p.set_defaults(fn=cmd_uia_click)

    p = sp.add_parser("screenshot"); p.add_argument("--out"); p.add_argument("--region")
    p.add_argument("--grid", action="store_true"); p.add_argument("--grid-step", type=int, default=50)
    p.set_defaults(fn=cmd_screenshot)

    p = sp.add_parser("cursor"); p.set_defaults(fn=cmd_cursor)

    p = sp.add_parser("click"); p.add_argument("--x", type=float, required=True); p.add_argument("--y", type=float, required=True)
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--double", action="store_true"); p.add_argument("--verify-dir"); p.add_argument("--region")
    p.add_argument("--engine", choices=["ahk", "pyautogui"], default="ahk"); p.set_defaults(fn=cmd_click)

    p = sp.add_parser("drag")
    for n in ("x1", "y1", "x2", "y2"):
        p.add_argument("--" + n, type=float, required=True)
    p.add_argument("--speed", type=int, default=10, help="0 (slow) .. 100 (fast)")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--verify-dir"); p.add_argument("--region")
    p.add_argument("--engine", choices=["ahk", "pyautogui"], default="ahk"); p.set_defaults(fn=cmd_drag)

    p = sp.add_parser("ahk"); p.add_argument("script"); p.add_argument("args", nargs="*"); p.set_defaults(fn=cmd_ahk)

    p = sp.add_parser("self-test"); p.set_defaults(fn=cmd_self_test)

    def grid_args(p, bounds=True):
        p.add_argument("--cols", type=int, default=16)
        p.add_argument("--rows", type=int, default=9)
        p.add_argument("--bounds", help="grid area x,y,w,h (default: primary monitor)")

    p = sp.add_parser("grid-resolve"); p.add_argument("refs", nargs="+"); grid_args(p)
    p.set_defaults(fn=cmd_grid_resolve)

    p = sp.add_parser("grid-shot"); grid_args(p); p.add_argument("--out")
    p.add_argument("--json", nargs="?", const=True, help="write cell map JSON (optional path)")
    p.add_argument("--zoom", help="cell to crop and enlarge with 10x10 sub-grid, e.g. G4")
    p.add_argument("--zoom-size", type=int, default=900)
    p.add_argument("--no-ruler", action="store_true")
    p.set_defaults(fn=cmd_grid_shot)

    p = sp.add_parser("grid-uia"); grid_args(p); p.add_argument("--title", help="window title (default: foreground)")
    p.add_argument("--out"); p.add_argument("--json")
    p.add_argument("--max-depth", type=int, default=8); p.add_argument("--limit", type=int, default=400)
    p.set_defaults(fn=cmd_grid_uia)

    p = sp.add_parser("grid-click"); grid_args(p); p.add_argument("target", nargs="?")
    p.add_argument("--uia-id", type=int); p.add_argument("--title"); p.add_argument("--name")
    p.add_argument("--automation-id"); p.add_argument("--exact", action="store_true")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--max-depth", type=int, default=8); p.add_argument("--limit", type=int, default=400)
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--double", action="store_true"); p.add_argument("--verify-dir"); p.add_argument("--region")
    p.add_argument("--engine", choices=["ahk", "pyautogui"], default="ahk")
    p.set_defaults(fn=cmd_grid_click)

    p = sp.add_parser("grid-drag"); grid_args(p); p.add_argument("origin"); p.add_argument("dest")
    p.add_argument("--duration", type=float, help="seconds (default: original drag speed profile)")
    p.add_argument("--speed", type=int, default=10)
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--verify-dir"); p.add_argument("--region")
    p.set_defaults(fn=cmd_grid_drag)

    p = sp.add_parser("grid-path"); grid_args(p); p.add_argument("points", nargs="+")
    p.add_argument("--drag", action="store_true"); p.add_argument("--duration", type=float, default=0.4,
                                                                 help="seconds per segment")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--verify-dir"); p.add_argument("--region")
    p.set_defaults(fn=cmd_grid_path)

    a = ap.parse_args()
    try:
        a.fn(a)
    except SystemExit:
        raise
    except Exception as e:
        out({"ok": False, "error": repr(e)}, 1)


if __name__ == "__main__":
    main()

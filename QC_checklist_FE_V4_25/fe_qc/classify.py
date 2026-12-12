"""Step 2b: decide what every closed cell is.

CABINET / OPEN / EQUIPMENT_REMOVABLE / EQUIPMENT_PERMANENT / WALL / PANEL / TRIM / UNKNOWN / OUTSIDE
"""
import math
import re
import cv2
import numpy as np
from . import config as C


def _any(patterns, s):
    return next((p for p in patterns if re.search(p, s)), None)


def _label_at(lab, x, y):
    if 0 <= y < lab.shape[0] and 0 <= x < lab.shape[1]:
        return int(lab[y, x])
    return 0


def _nearest_label(lab, x, y, r=3):
    for d in range(r + 1):
        for dy in range(-d, d + 1):
            for dx in range(-d, d + 1):
                v = _label_at(lab, x + dx, y + dy)
                if v:
                    return v
    return 0


def merge_bubbles(lab, cells, texts, ppi):
    """Tag bubbles (PL-C etc.) are tiny closed cells: hand their text to the enclosing cell."""
    parent = {}
    for cid, c in cells.items():
        w, h = (c["x1"] - c["x0"]) / ppi, (c["y1"] - c["y0"]) / ppi
        if w > 14 or h > 6 or c["touches_border"]:
            continue
        cy, cx = (c["y0"] + c["y1"]) // 2, (c["x0"] + c["x1"]) // 2
        probes = [(c["x0"] - 5, cy), (c["x1"] + 5, cy), (cx, c["y0"] - 5), (cx, c["y1"] + 5)]
        labs = {_nearest_label(lab, px, py, 2) for px, py in probes} - {0, cid}
        if len(labs) == 1:
            parent[cid] = labs.pop()
    return parent


def _sheet_ref(t, texts):
    from .geometry import is_sheet_ref
    return is_sheet_ref(t, texts)


def assign_texts(lab, cells, texts, parent, bubbles=()):
    for c in cells.values():
        c["texts"] = []
    for t in texts:
        if re.match(C.SHEET_REF_PATTERN, t.text.strip().upper()) or (
                re.match(C.SHEET_REF_NODOT_PATTERN, t.text.strip().upper()) and _sheet_ref(t, texts)):
            continue                     # MW2.2 / MW14 in a bubble = a sheet, not a microwave
        if any(b[0] <= t.cx <= b[2] and b[1] <= t.cy <= b[3] for b in bubbles):
            continue                     # section / detail callout bubble text
        cid = _nearest_label(lab, int(t.cx), int(t.cy), 4)
        cid = parent.get(cid, cid)
        if cid in cells:
            cells[cid]["texts"].append(t)


def diagonal_marks(ink, h, v, texts, lab, cells, ignore_boxes=()):
    """Door-swing / drawer chevrons = diagonal lines inside a cell."""
    res = cv2.subtract(ink, cv2.dilate(h | v, np.ones((3, 3), np.uint8)))
    for t in texts:
        res[int(t.y0) - 1:int(t.y1) + 2, int(t.x0) - 1:int(t.x1) + 2] = 0
    for x0, y0, x1, y1 in ignore_boxes:  # callout bubbles
        res[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
    for c in cells.values():
        c["diag_len"], c["diag_pos"], c["diag_neg"] = 0.0, 0.0, 0.0
        c["diag_signs"] = []
    # Deterministic: every thin stroke left after removing straight H/V lines and text is measured
    # as a connected component (dashes bridged first). No random sampling -> same answer every run.
    res = cv2.morphologyEx(res, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, clab, st, _ = cv2.connectedComponentsWithStats(res, connectivity=8)
    for i in range(1, n):
        x, y, w, h_, a = st[i]
        if w < 5 or h_ < 5 or a > 4 * max(w, h_):       # dots, short H/V bits, filled blobs
            continue
        ys, xs = np.nonzero(clab[y:y + h_, x:x + w] == i)
        labs = lab[ys + y, xs + x]
        labs = labs[labs > 0]
        if not len(labs):
            continue
        cid = int(np.bincount(labs).argmax())
        if cid not in cells:
            continue
        c = cells[cid]
        L = math.hypot(w, h_)
        c["diag_len"] += L
        if len(xs) >= 4:
            c["diag_signs"].append(int(np.sign(np.cov(xs, ys)[0, 1])))
        mid = np.median(ys)
        for part in (ys <= mid, ys > mid):              # a chevron '<' = one slope per half
            if part.sum() < 4:
                continue
            cov = np.cov(xs[part], ys[part])[0, 1]
            if cov > 0:
                c["diag_pos"] += L / 2
            elif cov < 0:
                c["diag_neg"] += L / 2


def classify(cells, ppi, parent, floor_y, top_y=0, bubbles=()):
    for cid, c in cells.items():
        w_in = (c["x1"] - c["x0"] + 1) / ppi
        h_in = (c["y1"] - c["y0"] + 1) / ppi
        c["w_in"], c["h_in"] = round(w_in, 1), round(h_in, 1)
        txt = " ".join(t.text.upper() for t in c["texts"])
        c["text"] = txt
        reason = ""
        if cid in parent:
            kind, reason = "BUBBLE", "tag bubble"
        elif any(b[0] - 2 <= c["x0"] and c["x1"] <= b[2] + 2 and b[1] - 2 <= c["y0"] and c["y1"] <= b[3] + 2
                 for b in bubbles):
            kind, reason = "BUBBLE", "inside a section / detail callout bubble"
        elif c["touches_border"]:
            kind, reason = "OUTSIDE", "touches drawing boundary"
        elif top_y and c["y1"] <= top_y + 3:
            kind, reason = "OUTSIDE", "above the top line of the elevation"
        elif abs(c["y1"] - floor_y) <= 3 and h_in <= C.TOE_KICK_MAX_IN and w_in > h_in:
            kind, reason = "TRIM", "toe kick / base strip"
        elif min(w_in, h_in) < C.TRIM_MAX_IN and not (w_in <= C.PANEL_MAX_IN and h_in >= C.PANEL_MIN_H_IN):
            kind, reason = "TRIM", "thin strip"
        elif h_in <= 8 and w_in >= 48 and w_in >= 6 * h_in:
            kind, reason = "TRIM", "countertop / long horizontal strip"
        elif (p := _any(C.WALL_LABEL_PATTERNS, txt)):
            kind, reason = "WALL", f"label '{p}' (building structure)"
        elif (p := _any(C.OPEN_AREA_PATTERNS, txt)):
            kind, reason = "OPEN", f"label '{p}'"
        elif (p := _any(C.REMOVABLE_EQUIPMENT_PATTERNS, txt)) and not re.search(r"\bFIXED\b", txt):
            kind, reason = "EQUIPMENT_REMOVABLE", f"label '{p}'"
        elif (p := _any(C.PERMANENT_EQUIPMENT_PATTERNS, txt)):
            kind, reason = "EQUIPMENT_PERMANENT", f"label '{p}'"
        else:
            w_px, h_px = c["x1"] - c["x0"], c["y1"] - c["y0"]
            sg = c.get("diag_signs", [])
            if (top_y and c["y0"] <= top_y + 3 and len(sg) >= C.HATCH_MIN_STROKES
                    and len(set(sg)) == 1 and sg[0] != 0):
                # parallel one-slope lines in a box at the ceiling: sloped ceiling / soffit, no swing
                c["diag_len"] = c["diag_pos"] = c["diag_neg"] = 0.0
            swing = ((c["diag_pos"] > 0 and c["diag_neg"] > 0 and c["diag_len"] >= 0.5 * min(w_px, h_px))
                     or c["diag_len"] >= C.SWING_MIN_FRAC * max(w_px, h_px))
            weak_swing = c["diag_len"] >= 0.4 * min(w_px, h_px)
            tag = next((t.text for t in c["texts"]
                        if _any(C.CABINET_TEXT_PATTERNS, t.text.upper().strip())), None)
            narrow_tall = w_in <= C.WALL_MAX_IN and h_in >= C.WALL_MIN_H_IN
            if w_in <= C.PANEL_MAX_IN and h_in >= C.PANEL_MIN_H_IN:
                kind, reason = "PANEL", "narrow full-height element"
            elif narrow_tall and not (tag or c["diag_len"] >= C.SWING_MIN_FRAC * max(w_px, h_px)):
                kind, reason = "WALL", "narrow full-height element without cabinet marks"
            elif swing or tag:
                kind, reason = "CABINET", "door/drawer swing lines" if swing else f"tag '{tag}'"
            elif w_in <= C.WALL_MAX_IN and h_in >= C.WALL_MIN_H_IN:
                kind, reason = "WALL", "narrow full-height element without cabinet marks"
            elif weak_swing and c["diag_len"] > 0:
                kind, reason = "CABINET", "partial door/drawer swing lines"
            elif w_in * h_in >= C.OPEN_MIN_AREA_IN2:
                kind, reason = "OPEN", "large unmarked area"
            else:
                kind, reason = "UNKNOWN", "no cabinet / equipment / open-area evidence"
        c["kind"], c["reason"] = kind, reason


def open_knee_space(lab, cells, ppi):
    """Knee space (e.g. under a sink, 'OPEN TO WALL'): a panel drawn above the labelled opening, with
    a finish tag but no door/drawer swing, is the back wall / back panel seen through the opening -
    it is open too. Then only the apron above is cabinet, and the ends beside the opening are exposed."""
    reach = int(2 * ppi) + 4
    todo = [c for c in cells.values() if c["kind"] == "OPEN" and c["reason"].startswith("label")
            and not c["touches_border"] and c["w_in"] * c["h_in"] < C.OPEN_MIN_AREA_IN2 * 4]
    while todo:
        c = todo.pop()
        cx = (c["x0"] + c["x1"]) // 2
        y = c["y0"] - 1
        for _ in range(reach):
            k = _label_at(lab, cx, y)
            y -= 1
            if not k or k == c["id"] or k not in cells or cells[k]["kind"] in ("TRIM", "BUBBLE"):
                continue
            a = cells[k]
            same_w = abs(a["x0"] - c["x0"]) <= 0.1 * (c["x1"] - c["x0"]) and \
                abs(a["x1"] - c["x1"]) <= 0.1 * (c["x1"] - c["x0"])
            if a["kind"] == "CABINET" and same_w and a["reason"].startswith(("tag", "part of the cabinet")):
                a["kind"], a["reason"] = "OPEN", "back panel seen through the knee space below"
                a["knee_space"] = True
                todo.append(a)
            break
    for c in cells.values():
        if c["kind"] == "OPEN" and c["reason"].startswith("label") and re.search(
                r"OPEN|KNEE", c.get("text", "")):
            c["knee_space"] = True


def mark_housed_equipment(lab, cells, ppi):
    """Equipment with cabinet directly above AND below (e.g. built-in microwave) is part of
    that cabinet: its sides are cabinet sides."""
    reach = int(6 * ppi)
    for c in cells.values():
        if not c["kind"].startswith("EQUIPMENT"):
            continue

        def first(direction):
            found = []
            for f in (0.25, 0.5, 0.75):       # several columns: handles / pulls can block one
                cx = int(c["x0"] + f * (c["x1"] - c["x0"]))
                y = c["y0"] - 1 if direction < 0 else c["y1"] + 1
                for _ in range(reach):
                    k = _label_at(lab, cx, y)
                    if k and k != c["id"] and k in cells and cells[k]["kind"] not in ("TRIM", "BUBBLE"):
                        found.append(cells[k]["kind"])
                        break
                    y += direction
            return "CABINET" if "CABINET" in found else (found[0] if found else None)
        if first(-1) == "CABINET" and first(1) == "CABINET":
            c["housed_equipment"] = c["kind"]
            c["kind"], c["reason"] = "CABINET", f"housed {c['kind'].lower()} ({c['reason']})"


def propagate_cabinet(lab, cells, ppi, floor_y=None):
    """Door leaves split by shelf lines, drawer fronts, filler strips: an UNKNOWN cell that sits in
    the same column as a cabinet box directly above/below it, or between cabinet boxes of the same
    height left and right, is part of that cabinet."""
    reach = int(3 * ppi)

    def scan(c, dx, dy):
        if dx:
            x, ys = (c["x0"] - 1 if dx < 0 else c["x1"] + 1), (c["y0"] + c["y1"]) // 2
            pts = [(x, ys)]
        else:
            y = c["y0"] - 1 if dy < 0 else c["y1"] + 1
            pts = [((c["x0"] + c["x1"]) // 2, y)]
        x, y = pts[0]
        for _ in range(reach):
            k = _label_at(lab, x, y)
            if k and k != c["id"] and k in cells and barrier(cells[k]):
                return None
            if k and k != c["id"] and k in cells and cells[k]["kind"] not in ("TRIM", "BUBBLE"):
                return cells[k]
            x += dx
            y += dy
        return None

    def barrier(n):
        """A long thin strip (ceiling / soffit line band, countertop) separates zones: a box beyond it
        is not part of the cabinet on this side. A rail inside one cabinet is never this long."""
        return n["kind"] == "TRIM" and (n["x1"] - n["x0"]) / ppi >= C.BARRIER_STRIP_MIN_IN

    def overlap(a, b, axis):
        lo, hi = ("x0", "x1") if axis == "x" else ("y0", "y1")
        return (min(a[hi], b[hi]) - max(a[lo], b[lo])) / max(1, a[hi] - a[lo])

    changed = True
    while changed:
        changed = False
        for c in cells.values():
            if c["kind"] == "OPEN" and c["reason"] == "large unmarked area":
                lf, rt = scan(c, -1, 0), scan(c, 1, 0)
                if all(n and n["kind"] == "CABINET" and overlap(c, n, "y") >= 0.9 and overlap(n, c, "y") >= 0.9
                       for n in (lf, rt)):
                    c["kind"] = "CABINET"
                    c["reason"] = "unmarked box between cabinets of the same height"
                    changed = True
                continue
            if c["kind"] != "UNKNOWN":
                continue
            up, dn = scan(c, 0, -1), scan(c, 0, 1)
            lf, rt = scan(c, -1, 0), scan(c, 1, 0)
            col = [n for n in (up, dn) if n and n["kind"] == "CABINET" and overlap(c, n, "x") >= 0.8]
            if not col:
                # the box above / below may be split by a stile into two cabinet cells: sample
                # columns across the width and count cabinet cells straight above (or below)
                for dy in (-1, 1):
                    hits = 0
                    for f in (0.1, 0.3, 0.5, 0.7, 0.9):
                        x = int(c["x0"] + f * (c["x1"] - c["x0"]))
                        y = c["y0"] - 1 if dy < 0 else c["y1"] + 1
                        for _ in range(reach):
                            k = _label_at(lab, x, y)
                            if k and k != c["id"] and k in cells and barrier(cells[k]):
                                break
                            if k and k != c["id"] and k in cells and cells[k]["kind"] not in ("TRIM", "BUBBLE"):
                                hits += cells[k]["kind"] == "CABINET"
                                break
                            y += dy
                    if hits >= 4:
                        col = [True]
                        break
            row = [n for n in (lf, rt) if n and n["kind"] == "CABINET" and overlap(c, n, "y") >= 0.8]
            if col or len(row) == 2:
                c["kind"] = "CABINET"
                c["reason"] = "part of the cabinet " + ("above/below" if col else "left/right")
                changed = True
        # door frames / stiles / rails (glass doors, framed doors), also when leader lines cut the
        # frame into pieces: a cell that is thin everywhere and is bordered mostly by cabinet cells
        # is part of that cabinet
        if floor_y is not None:
            pad = int(max(5, 1.0 * ppi))   # reach across the line between cells
            for c in cells.values():
                if c["kind"] not in ("UNKNOWN", "PANEL") or abs(c["y1"] - floor_y) <= 3:
                    continue
                X0, Y0 = max(0, c["x0"] - pad), max(0, c["y0"] - pad)
                X1, Y1 = min(lab.shape[1], c["x1"] + pad + 1), min(lab.shape[0], c["y1"] + pad + 1)
                crop = lab[Y0:Y1, X0:X1]
                m = (crop == c["id"]).astype(np.uint8)
                if cv2.distanceTransform(m, cv2.DIST_L2, 3).max() > 0.75 * C.TRIM_MAX_IN * ppi:
                    continue                      # not thin (half-width > 1.5")
                ring = cv2.dilate(m, np.ones((2 * pad + 1, 2 * pad + 1), np.uint8)) & (1 - m)
                labs = crop[ring > 0]
                labs = labs[(labs > 0) & (labs != c["id"])]
                if not len(labs):
                    continue
                cab = sum(int(n) for k, n in zip(*np.unique(labs, return_counts=True))
                          if k in cells and cells[k]["kind"] == "CABINET")
                box = (c["x1"] - c["x0"] + 1) * (c["y1"] - c["y0"] + 1)
                ring_like = c["area_px"] < 0.6 * box          # frame ring or L-shaped piece of one
                over = 0
                if ring_like:
                    for o in cells.values():
                        if o["kind"] == "CABINET":
                            ix = min(o["x1"], c["x1"]) - max(o["x0"], c["x0"])
                            iy = min(o["y1"], c["y1"]) - max(o["y0"], c["y0"])
                            if ix > 0 and iy > 0:
                                over += ix * iy
                vertical = (c["y1"] - c["y0"]) >= (c["x1"] - c["x0"])   # stile, not a countertop / shelf strip
                if (ring_like and over >= 0.25 * box) or (vertical and cab >= 0.6 * len(labs)):
                    c["kind"], c["reason"] = "CABINET", "door frame / stile strip of the cabinet around it"
                    changed = True

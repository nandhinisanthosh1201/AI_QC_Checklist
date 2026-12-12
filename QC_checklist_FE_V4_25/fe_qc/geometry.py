"""Step 2a: linework, floor line, drawing scale and closed cells of an elevation (OpenCV only)."""
import re
import cv2
import numpy as np
from . import config as C


_NUM = re.compile(r"^-?\s*(\d+(?:\.\d+)?)")


def masks(img):
    """struct = dark black linework (cabinets, walls); ink = all non-coloured ink."""
    f = img.astype(np.int16)
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    gray = 0.114 * b + 0.587 * g + 0.299 * r
    colored = (np.abs(b - r) > C.COLOR_DIFF) | (np.abs(g - r) > C.COLOR_DIFF)
    struct = ((gray < C.STRUCT_DARK_MAX) & ~colored).astype(np.uint8) * 255
    ink = ((gray < C.INK_MAX) & ~colored).astype(np.uint8) * 255
    return struct, ink


def _open(m, k):
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))


def _close(m, k):
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, k))


def segments(m, horizontal, min_len):
    k = (min_len, 1) if horizontal else (1, min_len)
    _, _, st, _ = cv2.connectedComponentsWithStats(_open(m, k))
    out = []
    for x, y, w, h, _ in st[1:]:
        if horizontal:
            out.append({"y": int(y + h // 2), "x0": int(x), "x1": int(x + w - 1)})
        else:
            out.append({"x": int(x + w // 2), "y0": int(y), "y1": int(y + h - 1)})
    return out


def line_masks(struct, texts, region, ink=None, k=1.0):
    """Horizontal and vertical line masks. Solid black lines come from the raw mask (so a label
    touching an edge cannot erase it); dashed black lines are bridged on a copy with text removed.
    Long SOLID grey lines (floor, countertop, base drawn 'by others' in grey) are added too, but
    grey DASHED outlines (appliances / TV by others) are not, so they never split a cell."""
    x0, y0, x1, y1 = region
    roi = np.zeros_like(struct)
    roi[y0:y1, x0:x1] = 255
    s = struct & roi
    s_notext = s.copy()
    for t in texts:
        s_notext[int(t.y0):int(t.y1) + 1, int(t.x0):int(t.x1) + 1] = 0
    # k = drawing resolution relative to the ~3.4 px/inch the defaults were tuned on
    L = int(round(C.MIN_LINE_PX * k))
    D = int(round(C.DASH_GAP_PX * k))
    h = _open(s, (L, 1)) | _open(_close(s_notext, (D, 1)), (L, 1))
    v = _open(s, (1, L)) | _open(_close(s_notext, (1, D)), (1, L))
    if ink is not None:
        g = ink & roi
        G = int(round(C.GREY_SOLID_MIN_PX * k))
        # thin anti-aliased grey lines have 1-2 px breaks: bridge those (dash gaps are far larger)
        h |= _solid_only(_open(_close(g, (3, 1)), (G, 1)), g, s, vertical=False)
        v |= _solid_only(_open(_close(g, (1, 3)), (1, G)), g, s, vertical=True)
    return h, v


def _solid_only(cand, g, black, vertical):
    """Drop grey DASHED lines that the small gap-closing turned solid. On low-resolution drawings
    the dash gaps of an appliance outline (fridge, hood 'by others') are only 1-2 px, like the
    anti-aliasing breaks of a solid grey line - but they repeat: >= 6 breaks per 100 px, where a
    solid line has a few at most (where other lines cross it)."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand)
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        part = g[y:y + h, x:x + w] > 0
        prof = part.any(axis=1) if vertical else part.any(axis=0)
        gaps = int(((~prof[1:]) & prof[:-1]).sum())
        if 100.0 * gaps / max(len(prof), 1) >= 6 and (black[y:y + h, x:x + w] > 0).mean() < 0.5:
            cand[lab == i] = 0
    return cand


def _dimension_numbers(s, texts):
    """How many dimension numbers (>= 2") are written along line s. Small vertical-dimension labels
    (e.g. 1 1/4) next to a line do not count."""
    n = 0
    for t in texts:
        m = _NUM.match(t.text.strip())
        if not m or float(m.group(1)) < 2 or (t.y1 - t.y0) > 1.5 * (t.x1 - t.x0):
            continue
        if s["x0"] <= t.cx <= s["x1"] and abs(t.cy - s["y"]) <= 12:
            n += 1
    return n


def _is_dimension_line(s, texts):
    return _dimension_numbers(s, texts) > 0


def find_floor(h, v, region, texts):
    """Floor = the lowest long horizontal line (not a dimension line) on which >= 2 long vertical
    lines end."""
    x0, y0, x1, y1 = region
    hs = sorted(segments(h, True, max(30, int((x1 - x0) * 0.3))), key=lambda s: -s["y"])
    vs = [t for t in segments(v, False, 25) if t["y1"] - t["y0"] >= 40]
    cand = []
    for s in hs:
        ends = [t for t in vs if abs(t["y1"] - s["y"]) <= 4 and s["x0"] - 4 <= t["x"] <= s["x1"] + 4]
        # a dimension line carries its numbers along it; one stray number next to a line that many
        # cabinet / wall lines stand on (e.g. the 4" of a vertical toe-kick dimension) does not
        # make the floor a dimension line
        nums = _dimension_numbers(s, texts)
        if nums >= 2 or (nums == 1 and len(ends) < C.FLOOR_MIN_ENDS_WITH_LABEL):
            continue
        if len(ends) >= 2:
            cand.append((s, ends))
    for s, ends in cand:                                   # lowest first
        # a dimension line below the floor (number unread by OCR) collects cabinet lines that run on
        # through the floor into its extension lines: they cross a higher floor candidate
        through = [t for t in ends if any(o is not s and o["y"] < s["y"] - 4 and t["y0"] < o["y"] - 4
                                          and o["x0"] - 4 <= t["x"] <= o["x1"] + 4 for o, _ in cand)]
        if len(through) < len(ends):
            return s
    return cand[0][0] if cand else None


def _edge_of_lines(h, x, y0, y1, min_len, need=2):
    """At least `need` horizontal lines END at this vertical (an outer edge: ceiling, cabinet tops and
    bottoms stop at it). A section cut is crossed by the lines it passes, not ended by them."""
    _, _, st, _ = cv2.connectedComponentsWithStats(h)
    ends = 0
    for sx, sy, sw, sh, _a in st[1:]:
        if sw < min_len or not (y0 <= sy + sh // 2 <= y1):
            continue
        left_end, right_end = abs(sx - x) <= 3, abs(sx + sw - 1 - x) <= 3
        if left_end or right_end:
            ends += 1
    return ends >= need


def remove_section_lines(h, v, floor, bubbles=(), k=1.0, texts=None):
    """Section-cut / leader lines run straight through the floor line: drop them."""
    """Section-cut / leader lines are thin and either run straight through the floor line or start
    above the top of the elevation (at a section bubble). Thick lines (walls, break lines) stay."""
    fy = floor["y"]
    fw = floor["x1"] - floor["x0"]
    if texts is not None:
        top = elevation_top(h, floor, texts, v)
    else:
        tops = [s["y"] for s in segments(h, True, max(30, int(fw * 0.3)))
                if s["y"] < fy - 20 and min(s["x1"], floor["x1"]) - max(s["x0"], floor["x0"]) >= 0.5 * fw]
        top = min(tops) if tops else 0
    removed = []
    _, lab, st, _ = cv2.connectedComponentsWithStats(v)
    for i, (x, y, w, hh, a) in enumerate(st[1:], start=1):
        if a / max(hh, 1) > 2.2 * k:      # mean stroke width: thick lines are walls / break lines
            continue
        crosses_floor = y < fy - 20 and y + hh - 1 >= fy + 5
        above_top = y < top - 6 and y + hh - 1 > top + 10
        # a section-cut line ends at its section bubble; a cabinet edge that merely continues as a
        # dimension extension line does not
        ends = [(x + w // 2, y), (x + w // 2, y + hh - 1)]
        at_bubble = any(leaves_bubble(ex, ey, b, True) for ex, ey in ends for b in bubbles)
        # a bubble cut off by the sheet edge (not visible, so not detected): its line starts at the
        # sheet's top edge and comes down through the top of the elevation. The outer edge of the
        # elevation also reaches the sheet edge, but long lines (ceiling, cabinet tops) end at it.
        from_edge = above_top and y <= C.SHEET_EDGE_PX
        if ((crosses_floor or above_top) and at_bubble) or (
                from_edge and not _edge_of_lines(h, x + w // 2, y, y + hh - 1, int(0.1 * fw))):
            v[lab == i] = 0
            removed.append(int(x + w // 2))
    return v, removed


def remove_horizontal_section_lines(h, floor, bubbles=(), k=1.0):
    """Section cuts drawn from the side (bubble beside the elevation, line running in over the
    cabinets) cut walls and panels into pieces: drop thin horizontal lines that start at a bubble
    outside the elevation and cross its left or right end."""
    fx0, fx1 = floor["x0"], floor["x1"]
    _, lab, st, _ = cv2.connectedComponentsWithStats(h)
    for i, (x, y, w, hh, a) in enumerate(st[1:], start=1):
        if a / max(w, 1) > 2.2 * k or y >= floor["y"] - 3:
            continue
        crosses = (x < fx1 - 10 and x + w - 1 > fx1 + 5) or (x < fx0 - 5 and x + w - 1 > fx0 + 10)
        if not crosses:
            continue
        ends = [(x, y + hh // 2), (x + w - 1, y + hh // 2)]
        if any(b[0] - 10 <= ex <= b[2] + 10 and b[1] - 10 <= ey <= b[3] + 10
               for ex, ey in ends for b in bubbles if not (fx0 + 10 < (b[0] + b[2]) / 2 < fx1 - 10)):
            h[lab == i] = 0
    return h


def leaves_bubble(ex, ey, b, vertical):
    """True if a line end (ex, ey) lies inside callout bubble box b, on the bubble's centre axis -
    i.e. the line starts in the bubble. A cabinet edge that merely starts near a bubble (at the
    countertop just below it) does not."""
    w, h = b[2] - b[0], b[3] - b[1]
    if not (b[0] + 0.05 * w <= ex <= b[2] - 0.05 * w and b[1] + 0.05 * h <= ey <= b[3] - 0.05 * h):
        return False
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return abs(ex - cx) <= 0.12 * w if vertical else abs(ey - cy) <= 0.2 * h


def is_sheet_ref(t, texts):
    """Sheet / detail reference in a callout bubble: 'MW8.3', or 'MW14' with the bubble's own label
    ('F', '2', 'A') written right above it."""
    import re
    from . import config as C
    s = t.text.strip().upper()
    # 'MW2.2' is a sheet ref; 'H-7.1' / 'HW-7.1' (hyphen) is a boxed hardware tag unless a bubble
    # label sits right above it
    if re.match(C.SHEET_REF_PATTERN, s) and "-" not in s:
        return True
    if not (re.match(C.SHEET_REF_NODOT_PATTERN, s) or re.match(C.SHEET_REF_PATTERN, s)):
        return False
    th = t.y1 - t.y0
    for o in texts:
        if o is t:
            continue
        lab = o.text.strip()
        if 1 <= len(lab) <= 2 and lab.isalnum() and abs(o.cx - t.cx) <= 0.6 * max(t.x1 - t.x0, th) \
                and 0 <= t.y0 - o.y1 <= 1.5 * th:
            return True
    return False


def text_bubbles(texts, floor_y=None, top_y=None):
    """Callout bubbles found from their sheet reference (e.g. 'MW8.3' in the lower half of a section
    bubble). Works when leader lines crossing the circle hide it from the circle detector."""
    import re
    from . import config as C
    boxes = []
    for t in texts:
        if not is_sheet_ref(t, texts):
            # 'MW2' (dot and digit lost by OCR, bubble letter unread) below the floor or above the
            # elevation top can only be a callout bubble's sheet reference
            outside = (floor_y is not None and t.y0 > floor_y + 3) or (top_y and t.y1 < top_y - 3)
            if not (outside and re.match(C.SHEET_REF_NODOT_PATTERN, t.text.strip().upper())
                    and re.search(r"[A-Z]{2}", t.text.upper())):
                continue
        w = max(t.x1 - t.x0, 2.5 * (t.y1 - t.y0))
        cx, cy = t.cx, t.y0                       # circle centre ~ the divider line above the ref
        r = 0.7 * w
        boxes.append([int(cx - 1.6 * r), int(cy - 1.3 * r), int(cx + 1.6 * r), int(cy + 1.3 * r)])
    return boxes


def remove_bubble_lines(h, v, bubbles, k=1.0):
    """Lines leaving a callout bubble from its centre (section cut / view reference lines) are not
    cabinet edges, wherever they run (down into a cabinet run, across a toe kick, sideways...)."""
    removed = []
    for m, vertical in ((v, True), (h, False)):
        _, lab, st, _ = cv2.connectedComponentsWithStats(m)
        for i, (x, y, w, hh, a) in enumerate(st[1:], start=1):
            length, width = (hh, w) if vertical else (w, hh)
            if a / max(length, 1) > 2.2 * k:          # thick: wall / break line
                continue
            if vertical:
                ends = [(x + w / 2, y), (x + w / 2, y + hh - 1)]
            else:
                ends = [(x, y + hh / 2), (x + w - 1, y + hh / 2)]
            for b in bubbles:
                if any(leaves_bubble(ex, ey, b, vertical) for ex, ey in ends):
                    m[lab == i] = 0
                    removed.append(int(x + w // 2) if vertical else int(y + hh // 2))
                    break
    return h, v, removed


def _boxed(t, ink):
    """True if the label has a drawn outline around it (tag box / rounded rectangle)."""
    th = t.y1 - t.y0
    H, W = ink.shape
    xa, xb = int(t.x0), int(t.x1)
    if xb - xa < 3:
        return False
    hits = []
    for edge in (t.y0 - 0.4 * th, t.y1 + 0.4 * th):          # top and bottom outline
        ya, yb = max(0, int(edge - 0.45 * th) - 1), min(H, int(edge + 0.45 * th) + 2)
        band = ink[ya:yb, max(0, xa):min(W, xb + 1)] > 0
        hits.append(band.any(axis=0).mean() if band.size else 0)
    return min(hits) >= 0.7


def remove_tag_leaders(h, v, texts, k=1.0, ink=None, floor_y=None):
    """Leader lines run from a tag box (PL-8, BD-2, N-73 ...) to the item it names. They often
    cross other items on the way (e.g. over a refrigerator to the cabinet beside it), cutting false
    cells. A thin straight line with one end at a short label and the other end well away from it is a
    leader (or a dimension line broken around its number): it never bounds a cabinet."""
    from .fe_detect import is_fe_text
    tags = [t for t in texts if 1 <= len(t.text.strip()) <= 8 and not is_fe_text(t.text)
            and (ink is None or _boxed(t, ink))]      # leaders come from boxed tags, not dimensions
    for m, vertical in ((h, False), (v, True)):
        n, lab, st, _ = cv2.connectedComponentsWithStats(m)
        for i in range(1, n):
            x, y, w, hh, a = st[i]
            length = hh if vertical else w
            if a / max(length, 1) > 2.2 * k:          # thick: wall / cabinet line
                continue
            # a vertical crossing the floor line is a panel / cabinet edge carried on as a dimension
            # extension line (its end may touch a dimension number such as 1 1/2"), never a leader
            if vertical and floor_y is not None and y + 3 * k < floor_y < y + hh - 1 - 3 * k:
                continue
            ends = [(x + w / 2, y), (x + w / 2, y + hh - 1)] if vertical else                 [(x, y + hh / 2), (x + w - 1, y + hh / 2)]
            for t in tags:
                th = t.y1 - t.y0
                bx0, bx1 = t.x0 - 0.8 * th, t.x1 + 0.8 * th
                by0, by1 = t.y0 - 0.6 * th, t.y1 + 0.6 * th
                # the leader leaves the tag box from its side, in line with the box: a horizontal
                # leader within the tag's height, a vertical one within its width
                if vertical:
                    at = [t.x0 - 2 <= ex <= t.x1 + 2 and by0 <= ey <= by1 for ex, ey in ends]
                else:
                    at = [bx0 <= ex <= bx1 and t.y0 - 2 <= ey <= t.y1 + 2 for ex, ey in ends]
                # one end at the label, the line running away from it (not passing through it)
                if sum(at) == 1 and length >= 1.5 * (t.x1 - t.x0) and not (
                        (not vertical and x < t.x0 and x + w - 1 > t.x1) or
                        (vertical and y < t.y0 and y + hh - 1 > t.y1)):
                    m[lab == i] = 0
                    break
    return h, v


def callout_mask(img, ppi_guess=3.0):
    """Section / detail callout bubbles (circles + pointer triangle): their lines must not count
    as door swings. Returns a list of boxes to ignore."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    k = max(1.0, img.shape[1] / 900.0)
    dark = cv2.dilate((g < 160).astype(np.uint8), np.ones((3, 3), np.uint8))
    raw = (g < 160).astype(np.uint8)
    boxes, centres = [], []

    def drawn_circle(x, y, r):
        # keep only real drawn circles: ink on most of the circumference
        ang = np.linspace(0, 2 * np.pi, 72, endpoint=False)
        px = np.clip((x + r * np.cos(ang)).astype(int), 0, g.shape[1] - 1)
        py = np.clip((y + r * np.sin(ang)).astype(int), 0, g.shape[0] - 1)
        return dark[py, px].mean() >= 0.75

    def divider(x, y, r):
        # section / detail bubble: a horizontal line through the centre (label above, sheet below)
        xs = slice(max(0, int(x - 0.7 * r)), int(x + 0.7 * r) + 1)
        return max(raw[int(yy), xs].mean() for yy in range(int(y - 2), int(y + 3))
                   if 0 <= yy < g.shape[0]) >= 0.85

    # strict pass; then a looser pass (small, low-resolution bubbles) that must show the divider
    for p2, need_divider in ((28, False), (22, True)):
        cs = cv2.HoughCircles(cv2.medianBlur(g, 3), cv2.HOUGH_GRADIENT, dp=1, minDist=int(20 * k),
                              param1=120, param2=p2, minRadius=int(8 * k), maxRadius=int(40 * k))
        if cs is None:
            continue
        for x, y, r in cs.reshape(-1, 3).tolist():
            if any(abs(x - a) < r and abs(y - b) < r for a, b in centres):
                continue
            if not drawn_circle(x, y, r) or (need_divider and not divider(x, y, r)):
                continue
            centres.append((x, y))
            boxes.append([int(x - 1.9 * r), int(y - 1.4 * r), int(x + 1.9 * r), int(y + 1.4 * r)])
    return boxes


def estimate_scale(texts, ink, floor, region, bubbles=()):
    """px/inch: pair each dimension number under the floor with its two extension lines."""
    x0, y0, x1, y1 = region
    below = np.zeros_like(ink)
    below[floor["y"] + 2:y1, x0:x1] = ink[floor["y"] + 2:y1, x0:x1]
    for t in texts:                      # digit strokes ("1" of 11/16) are not extension lines
        below[max(0, int(t.y0) - 1):int(t.y1) + 2, max(0, int(t.x0) - 1):int(t.x1) + 2] = 0
    _hs = sorted(t.y1 - t.y0 for t in texts if t.cy > floor["y"] and _NUM.match(t.text.strip())
                 and (t.y1 - t.y0) <= 1.5 * (t.x1 - t.x0) + 2)
    # an extension line runs from the drawing down to its dimension line: at least ~ one text height.
    # Digit strokes of unread fractions and bubble-line stubs below the floor are shorter.
    _min = max(8, int(0.9 * _hs[len(_hs) // 2])) if _hs else 8
    ext = segments(below, False, _min)
    # a section line running down into its callout bubble is not an extension line
    ext = [e for e in ext if not any(leaves_bubble(e["x"], e["y1"], b, True) for b in bubbles)]
    nums = [t for t in texts if t.cy > floor["y"] and _NUM.match(t.text.strip())
            and (t.y1 - t.y0) <= 1.5 * (t.x1 - t.x0) + 2]
    hmed = float(np.median([t.y1 - t.y0 for t in nums])) if nums else 0
    cands = []                                   # one list of candidate px/inch per dimension text
    for t in nums:
        if (t.y1 - t.y0) < 0.7 * hmed:          # small font = numerator/denominator of a fraction
            continue
        digits = _NUM.match(t.text.strip()).group(1)
        vals = {float(digits)}
        if "." not in digits and len(digits) >= 3:
            vals.add(float(digits[:-1]))         # stacked fraction read into the number: 29 1/2 -> "291"
        vals = [x for x in vals if x >= 6]
        if not vals:
            continue
        span = [e for e in ext if e["y0"] - 6 <= t.cy <= e["y1"] + 6]
        left = [e["x"] for e in span if e["x"] < t.x0 - 1]
        right = [e["x"] for e in span if e["x"] > t.x1 + 1]
        if left and right:
            d = min(right) - max(left)
            rs = [d / x for x in vals if 0.5 <= d / x <= 200]     # px/inch sanity range
            if rs:
                cands.append(rs)
    # the readings scatter (OCR, fractions, mis-paired extension lines): take the largest group of
    # dimensions that agree - tight first, then looser
    for tol in (0.06, 0.12):
        best = []
        for rs in cands:
            for r in rs:
                grp = []
                for other in cands:
                    m = min(other, key=lambda q: abs(q - r))
                    if abs(m - r) / r < tol:
                        grp.append(m)
                if len(grp) > len(best) or (len(grp) == len(best) and grp and np.std(grp) < np.std(best)):
                    best = grp
        if len(best) >= 2 or (len(cands) == 1 and best):
            return float(np.mean(best)), f"dimension_text ({len(best)}/{len(cands)} dims agree)"
    return C.FALLBACK_PX_PER_IN, "fallback_config"


def elevation_top(h, floor, texts, v=None):
    """Top line of the elevation (e.g. ceiling / wall top): highest long horizontal line over at
    least half the floor that is not a dimension line. Cells above it are outside the drawing."""
    fy = floor["y"]
    fw = floor["x1"] - floor["x0"]
    segs = [s for s in segments(h, True, max(30, int(fw * 0.3)))
            if s["y"] < fy - 20 and min(s["x1"], floor["x1"]) - max(s["x0"], floor["x0"]) >= 0.5 * fw
            and not _is_dimension_line(s, texts)]
    # the ceiling / wall top is where the walls standing on the floor end. A dimension line above the
    # elevation (even one whose number OCR could not read) has no wall running down to the floor.
    if v is not None:
        walls = [t for t in segments(v, False, 25) if abs(t["y1"] - fy) <= 4]
        walled = [s["y"] for s in segs
                  if any(abs(t["y0"] - s["y"]) <= 4 and s["x0"] - 4 <= t["x"] <= s["x1"] + 4
                         and t["y1"] - t["y0"] >= 0.6 * (fy - s["y"]) for t in walls)]
        if walled:
            return min(walled)
    # the wall / soffit top normally ends where the floor ends; dimension lines above don't
    tol = max(12, 0.03 * fw)
    same = [s["y"] for s in segs if abs(s["x0"] - floor["x0"]) <= tol and abs(s["x1"] - floor["x1"]) <= tol]
    if same:
        return min(same)
    return min(s["y"] for s in segs) if segs else 0


def build_cells(h, v, floor, region):
    """Closed regions between lines, above the floor. Returns label image and cell dicts."""
    x0, y0, x1, y1 = region
    fy = floor["y"]
    barrier = cv2.dilate(h | v, np.ones((3, 3), np.uint8))
    barrier[fy - 1:fy + 2, x0:x1] = 255           # close the floor
    free = (barrier == 0).astype(np.uint8)
    free[:y0, :] = 0
    free[fy + 1:, :] = 0
    free[:, :x0] = 0
    free[:, x1:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
    cells = {}
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        if a < 6:
            continue
        cells[i] = {"id": i, "x0": int(x), "y0": int(y), "x1": int(x + w - 1), "y1": int(y + hh - 1),
                    "area_px": int(a),
                    "touches_border": bool(x <= x0 + 1 or y <= y0 + 1 or x + w >= x1 - 1)}
    return lab, cells, barrier


def panel_strips(v, floor, ppi, black=None):
    """Thin finished panels (e.g. 1" refrigerator end panel) are too narrow to form a cell: find
    them as two close parallel verticals, full-height, at least one standing on the floor."""
    from . import config as C
    fy = floor["y"]
    # join collinear pieces split by a small break (a crossing leader / tag removed from the line)
    pieces = sorted(segments(v, False, 8), key=lambda t: (t["x"], t["y0"]))
    vs = []
    for t in pieces:
        last = next((u for u in reversed(vs) if abs(u["x"] - t["x"]) <= 1 and t["y0"] - u["y1"] <= 4 * ppi + 1), None)
        if last and t["y0"] >= last["y0"]:
            last["y1"] = max(last["y1"], t["y1"])
        else:
            vs.append(dict(t))
    vs = [t for t in vs if t["y1"] - t["y0"] >= C.PANEL_MIN_H_IN * ppi]
    strips = []
    for a in vs:
        for b in vs:
            gap = b["x"] - a["x"]
            if not (2 <= gap <= C.PANEL_MAX_IN * ppi):
                continue
            # reaches the floor (it may run on below it into a dimension extension line)
            if not (a["y1"] >= fy - 4 or b["y1"] >= fy - 4):
                continue
            y0, y1 = max(a["y0"], b["y0"]), min(a["y1"], b["y1"], fy)
            if y1 - y0 >= C.PANEL_MIN_H_IN * ppi:
                st = {"x0": a["x"], "x1": b["x"], "y0": y0, "y1": y1}
                if black is not None:
                    # grey double line = a panel by others (e.g. solid-surface waterfall)
                    band = black[y0:y1 + 1, max(0, a["x"] - 1):b["x"] + 2] > 0
                    st["grey"] = bool(band.any(axis=1).mean() < 0.5)
                strips.append(st)
    return strips


def segments_mask(m, region, horizontal=True):
    """Solid straight lines of any ink inside the region."""
    x0, y0, x1, y1 = region
    roi = np.zeros_like(m)
    roi[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    k = (C.MIN_LINE_PX, 1) if horizontal else (1, C.MIN_LINE_PX)
    return _open(roi, k)


def wall_to_wall(texts, ink, floor_y, ppi):
    """Wall faces from a horizontal 'VIF' (verify in field) dimension under or over the elevation:
    such a dimension runs wall face to wall face. Returns (x_left, x_right) or None. The dimension
    line is read from the drawing on both sides of its text, and its length must agree with the
    number written on it."""
    best = None
    for t in texts:
        u = t.text.upper()
        m = re.search(r"(\d+(?:\.\d+)?)", u)
        if "VIF" not in u or not m or (t.y1 - t.y0) > (t.x1 - t.x0) or abs(t.cy - floor_y) < 20:
            continue
        val = float(m.group(1))
        H, W = ink.shape
        for y in range(max(0, int(t.y0) - 6), min(H, int(t.y1) + 7)):
            row = ink[y] > 0

            def run(x, step):
                gap = 0
                last = x
                while 0 <= x < W and gap <= 3:
                    if row[x]:
                        last, gap = x, 0
                    else:
                        gap += 1
                    x += step
                return last
            x0 = run(int(t.x0) - 2, -1)
            x1 = run(int(t.x1) + 2, 1)
            span = (x1 - x0) / ppi
            if (t.x0 - x0) < 10 or (x1 - t.x1) < 10 or abs(span - val) > C.WALL_DIM_TOL * val:
                continue
            if best is None or x1 - x0 > best[1] - best[0]:
                best = (int(x0), int(x1))
    return best


def mark_beyond_walls(cells, walls, ppi):
    """Boxes lying wholly beyond the wall faces (wall section, dimension strings, notes) are wall /
    annotation, never open space beside a cabinet."""
    if not walls:
        return
    x0, x1 = walls
    slack = C.WALL_DIM_SLACK_IN * ppi            # arrowheads / ticks overshoot the wall face a little
    # millwork drawn beyond a wall (a second unit in the same view, e.g. a side elevation of the
    # alcove) is not bounded by this dimension: only what lies past the outermost such unit is wall
    cab = [c for c in cells.values() if c["kind"] == "CABINET"]
    left = min([c["x0"] for c in cab if c["x1"] <= x0 + slack], default=x0)
    right = max([c["x1"] for c in cab if c["x0"] >= x1 - slack], default=x1)
    for c in cells.values():
        if c["kind"] in ("OPEN", "UNKNOWN", "OUTSIDE") and (
                c["x1"] <= x0 + slack and c["x1"] <= left + slack
                or c["x0"] >= x1 - slack and c["x0"] >= right - slack):
            c["kind"], c["reason"] = "WALL", "beyond the wall-to-wall (VIF) dimension"

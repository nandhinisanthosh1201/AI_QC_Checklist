"""Steps 5-6: attach each FE tag to the cabinet side it marks, then compare with the expectation."""
import re
from . import config as C

_FE_RES = [re.compile(p, re.I) for p in C.FE_PATTERNS]


def is_fe_text(s):
    return any(r.match(s.strip()) for r in _FE_RES)


def find_missed_fe(img, texts, min_score=0.93):
    """OCR misses some tiny 2-letter tags on low-resolution drawings. Every FE tag on one drawing is
    written in the same CAD font, so the FE tags OCR did read are used as templates (glyph pixels
    only, with a blank margin) to find the identical tags it skipped."""
    import cv2
    import numpy as np
    from .ocr import Text
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    ink = (g < 170).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    fes = [t for t in texts if is_fe_text(t.text) and re.sub(r"[^A-Z]", "", t.text.upper()) == "FE"]
    tmpls = []
    for t in fes:
        x0, y0, x1, y1 = int(t.x0) - 1, int(t.y0) - 1, int(t.x1) + 1, int(t.y1) + 1
        ids = set(np.unique(lab[max(0, y0):y1 + 1, max(0, x0):x1 + 1])) - {0}
        # only glyph strokes fully inside the tag box (never a leader / cabinet line crossing it)
        comps = [i for i in ids if st[i][0] >= x0 and st[i][1] >= y0 and st[i][0] + st[i][2] - 1 <= x1
                 and st[i][1] + st[i][3] - 1 <= y1]
        if not comps:
            continue
        m = np.isin(lab, comps).astype(np.uint8)
        ys, xs = np.where(m)
        tp = np.pad(m[ys.min():ys.max() + 1, xs.min():xs.max() + 1], 1).astype(np.float32)
        if tp.shape[0] >= 5 and tp.shape[1] >= 5:
            tmpls.append(tp)
    if not tmpls:
        return []
    inkf = ink.astype(np.float32)
    hits = []
    for tp in tmpls:
        r = cv2.matchTemplate(inkf, tp, cv2.TM_CCOEFF_NORMED)
        th, tw = tp.shape
        for py, px in np.argwhere(r >= min_score):
            hits.append((float(r[py, px]), px + 1, py + 1, px + tw - 2, py + th - 2))
    found = []
    for sc, x0, y0, x1, y1 in sorted(hits, reverse=True):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if any(t.x0 - 2 <= cx <= t.x1 + 2 and t.y0 - 2 <= cy <= t.y1 + 2 for t in texts + found):
            continue                         # already read (FE or part of another word)
        found.append(Text("FE", sc, float(x0), float(y0), float(x1), float(y1)))
    return found


def assign_fe_tags(texts, runs, ppi):
    """A tag belongs to the nearest run whose height range covers it, within FE_SEARCH_IN of the
    edge. Ties prefer the tag sitting outside the cabinet (on the exposed face) and exposed sides."""
    reach = C.FE_SEARCH_IN * ppi
    unassigned = []
    for run in runs:
        run["fe_tags"] = []
    for t in texts:
        if not is_fe_text(t.text):
            continue
        cands = []
        for ri, run in enumerate(runs):
            if run["side"] == "bottom":
                # tag just above (inside the cabinet) or just below its bottom line, within its width
                if not (run["x0"] - 0.25 * reach <= t.cx <= run["x1"] + 0.25 * reach):
                    continue
                ey = run["edge_y"]
                d = 0 if ey - reach <= t.cy <= ey else abs(t.cy - ey)
                if d > reach:
                    continue
                score = d
            else:
                pad = max(4, 0.1 * (run["y1"] - run["y0"]))
                if not (run["y0"] - pad <= t.cy <= run["y1"] + pad):
                    continue
                ex = run["edge_x"]
                d = 0 if t.x0 <= ex <= t.x1 else min(abs(t.x0 - ex), abs(t.x1 - ex))
                if d > reach:
                    continue
                outside = (t.cx < ex) if run["side"] == "left" else (t.cx > ex)
                score = d + (0 if outside else 6)
            needed = run["eval"]["expected_fe"] == "REQUIRED"
            cands.append((0 if needed else 1, score, ri, run))   # ri: stable tie-break
        if cands:
            min(cands)[3]["fe_tags"].append(t)      # an FE counts first where an FE is needed
        else:
            unassigned.append(t)
    return unassigned


def compare(expected, present):
    if expected == "REQUIRED":
        if present:
            return "PASS", "FE required and indicated."
        return "FAIL", "FE NEEDED - open space / equipment beside this cabinet end, no FE indicated."
    if expected == "NOT_REQUIRED":
        if not present:
            return "PASS", "Wall / cabinet beside this end - no FE needed."
        return "INFO", "FE indicated although wall / cabinet is beside this end (not required)."
    if present:
        return "PASS", "FE indicated."
    return "REVIEW", "Verify: neighbour not identified."

"""Step 1: detect drawing views (ELEVATION / PLAN / SECTION ...) and their regions."""
import re
import cv2
import numpy as np
from . import config


def _title_texts(texts):
    """View titles only. Note text that merely refers to a view ("COUNTERTOP PER DETAIL 13/A10.12",
    "SEE SECTION 3/A5.1") is not a title of a view on this sheet."""
    pat = re.compile(config.VIEW_TITLE_PATTERN, re.I)
    ref = re.compile(config.VIEW_REFERENCE_PATTERN, re.I)
    return [t for t in texts if pat.search(t.text) and not ref.search(t.text)]


def detect_views(img, texts):
    h, w = img.shape[:2]
    titles = _title_texts(texts)
    if not titles:
        return [{"view_id": "V1", "title": "UNTITLED", "type": "UNKNOWN",
                 "region": [0, 0, w, h], "title_bbox": None}]

    # line-art components (text removed), merged with a small dilation
    bw = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) < 200).astype(np.uint8)
    for t in texts:
        bw[int(t.y0):int(t.y1) + 1, int(t.x0):int(t.x1) + 1] = 0
    bw = cv2.dilate(bw, np.ones((9, 9), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(bw)
    comps = [s for s in st[1:] if s[2] * s[3] > 0.002 * w * h]

    regions = {i: None for i in range(len(titles))}
    for x, y, cw, ch, _ in comps:
        cx, bottom = x + cw / 2, y + ch
        # nearest title lying below this component
        cands = [(abs(cx - t.cx) + 0.5 * abs(t.y0 - bottom), i)
                 for i, t in enumerate(titles) if t.y0 >= bottom - 5]
        if not cands:
            # the drawing, its dimensions and the title underline can merge into one component that
            # reaches below its own title: use the title inside it nearest its bottom
            cands = [(abs(t.y0 - bottom), i) for i, t in enumerate(titles)
                     if y <= t.cy <= bottom and x <= t.cx <= x + cw]
        if not cands:
            continue
        _, i = min(cands)
        r = regions[i]
        box = [x, y, x + cw, y + ch]
        regions[i] = box if r is None else [min(r[0], box[0]), min(r[1], box[1]),
                                            max(r[2], box[2]), max(r[3], box[3])]

    views = []
    for i, t in enumerate(titles):
        r = regions[i] or [0, 0, w, int(t.y0)]
        vtype = re.search(config.VIEW_TITLE_PATTERN, t.text, re.I).group(1).upper()
        views.append({"view_id": f"V{i + 1}", "title": t.text, "type": vtype,
                      "region": [int(v) for v in r],
                      "title_bbox": [round(t.x0), round(t.y0), round(t.x1), round(t.y1)]})
    return views


def check_required_views(views):
    found = {v["type"] for v in views}
    missing = [v for v in config.REQUIRED_VIEWS if v not in found]
    return {"found": sorted(found), "missing_required": missing,
            "helpful_present": [v for v in config.HELPFUL_VIEWS if v in found],
            "status": "PASS" if not missing else "FAIL"}

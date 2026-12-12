"""Annotated QC image: cell types tinted, every checked side coloured by status, FE tags boxed."""
import cv2
import numpy as np

STATUS = {"PASS": (40, 170, 40), "FAIL": (0, 0, 230), "REVIEW": (0, 140, 255),
          "WARNING": (0, 200, 220), "N/A": (160, 160, 160), "INFO": (160, 120, 60)}
KIND = {"CABINET": (255, 220, 170), "OPEN": (235, 255, 235), "EQUIPMENT_REMOVABLE": (200, 200, 255),
        "EQUIPMENT_PERMANENT": (190, 160, 255), "WALL": (200, 200, 200), "PANEL": (170, 230, 255),
        "UNKNOWN": (150, 240, 255)}


def annotate(img, page, vizs, path):
    out = img.copy()
    tint = img.copy()
    for viz in vizs:
        lab, cells = viz["lab"], viz["cells"]
        x,y = viz.get("offset", (0,0))
        target = tint[y:y+lab.shape[0], x:x+lab.shape[1]]
        for cid, c in cells.items():
            col = KIND.get(c["kind"])
            if col:
                target[lab == cid] = col
    out = cv2.addWeighted(tint, 0.55, out, 0.45, 0)
    for v in page["views"]:
        x0, y0, x1, y1 = v["region"]
        cv2.rectangle(out, (x0, y0), (x1, y1), (200, 120, 0), 1)
    for viz in vizs:
        f = viz["floor"]
        cv2.line(out, (f["x0"], f["y"]), (f["x1"], f["y"]), (255, 0, 255), 1)
        for run in viz["runs"]:
            col = STATUS[run["status"]]
            wide = 3 if run["status"] != "PASS" or run["eval"]["exposure"] != "CONCEALED" else 1
            if run["side"] == "bottom":
                ey = run["edge_y"]
                cv2.line(out, (run["x0"], ey), (run["x1"], ey), col, wide)
                for t in run["fe_tags"]:
                    cv2.rectangle(out, (int(t.x0) - 2, int(t.y0) - 2), (int(t.x1) + 2, int(t.y1) + 2), col, 2)
                    cv2.line(out, (int(t.cx), int(t.cy)), (int(t.cx), ey), col, 1)
                continue
            x = run["edge_x"]
            cv2.line(out, (x, run["y0"]), (x, run["y1"]), col, wide)
            for t in run["fe_tags"]:
                cv2.rectangle(out, (int(t.x0) - 2, int(t.y0) - 2), (int(t.x1) + 2, int(t.y1) + 2), col, 2)
                cv2.line(out, (int(t.cx), int(t.cy)), (x, int(t.cy)), col, 1)
    # legend
    y = 14
    for k, col in list(STATUS.items()):
        cv2.rectangle(out, (4, y - 9), (14, y), col, -1)
        cv2.putText(out, k, (18, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 1)
        y += 13
    for k, col in KIND.items():
        cv2.rectangle(out, (4, y - 9), (14, y), col, -1)
        cv2.putText(out, k, (18, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 1)
        y += 13
    cv2.imwrite(path, out)


# --------------------------------------------------------------------------------------------
# Reviewer redline markup: the original drawing with clouds and notes where action is needed.
# --------------------------------------------------------------------------------------------
RED, ORANGE, AMBER, GREEN, GREY = (0, 0, 220), (0, 120, 255), (0, 170, 200), (30, 150, 30), (120, 120, 120)
MARK = {
    "FAIL": (RED, "FE NEEDED"),
    "REVIEW": (ORANGE, "VERIFY FE"),
    "WARNING": (AMBER, "CONFIRM FE"),
    "N/A": (GREY, "SEE CONT. VIEW"),
}
FONT = cv2.FONT_HERSHEY_DUPLEX
CAB_BLUE = (200, 110, 20)
NICE = {"OPEN": "open space", "EQUIPMENT_REMOVABLE": "removable equipment",
        "EQUIPMENT_PERMANENT": "fixed equipment", "UNKNOWN": "unidentified item",
        "CABINET": "cabinet", "WALL": "wall", "PANEL": "panel", "CONTINUATION": "continuation"}


def _cloud(img, x0, y0, x1, y1, col, r, th):
    """Revision cloud around a rectangle."""
    def arcs(a, b, fixed, horizontal, start, end):
        n = max(1, int(abs(b - a) / (2 * r)))
        step = (b - a) / n
        for i in range(n):
            c = a + step * (i + 0.5)
            ctr = (int(c), int(fixed)) if horizontal else (int(fixed), int(c))
            cv2.ellipse(img, ctr, (int(abs(step) / 2) + 1, r), 0 if horizontal else 90, start, end, col, th,
                        cv2.LINE_AA)
    arcs(x0, x1, y0, True, 180, 360)   # top bulges up
    arcs(x0, x1, y1, True, 0, 180)     # bottom bulges down
    arcs(y0, y1, x0, False, 0, 180)    # left bulges left
    arcs(y0, y1, x1, False, 180, 360)  # right bulges right


def _label_box(lines, scale, th):
    sizes = [cv2.getTextSize(t, FONT, s, th)[0] for t, s in zip(lines, scale)]
    w = max(s[0] for s in sizes) + 10
    h = sum(s[1] + 8 for s in sizes) + 4
    return w, h, sizes


def _place(box, placed, H, region=None, anchor=None, W=None):
    """Prefer nearby collision-free labels, bounded to the owning view."""
    x, y, w, h = map(int, box)
    l,t,r,b = region or (0,0,W or max(x+w,w),H)
    l,t,r,b = map(int,(l,t,r,b))
    if r-l < w or b-t < h:
        return (max(l,min(x,r-w)),max(t,min(y,b-h)),w,h)
    ax,ay = anchor or (x+w//2,y+h//2)
    candidates=[]
    for xx in (x, 2*ax-x-w, ax-w//2):
        for dy in (0,-h-4,h+4,-2*h-8,2*h+8):
            bx=max(l,min(xx,r-w)); by=max(t,min(y+dy,b-h))
            overlap=sum(max(0,min(bx+w,p[0]+p[2])-max(bx,p[0]))*max(0,min(by+h,p[1]+p[3])-max(by,p[1])) for p in placed)
            distance=(bx+w/2-ax)**2+(by+h/2-ay)**2
            candidates.append((overlap,distance,(bx,by,w,h)))
    return min(candidates)[2]

def _bottom_mark(out, run, S, ppi, th, col, head, placed, W, H, region=None):
    """Visible bottom of a run of upper cabinets: cloud along the bottom edge, note below it."""
    x0, x1, ey = run["x0"] * S, run["x1"] * S, run["edge_y"] * S
    _cloud(out, x0 + 4 * S, ey - 6 * S, x1 - 4 * S, ey + 6 * S, col, 4 * S, th)
    ids = run.get("cabinet_ids", [run["cabinet_id"]])
    name = ids[0] if len(ids) == 1 else f"{ids[0]}..{ids[-1]}"
    lines = [head, f"{name} UPPER bottom - FE-10",
             "bottom visible - add finished bottom" if head == "FE NEEDED" else "check bottom finish"]
    scales = [0.42 * S, 0.3 * S, 0.3 * S]
    bw, bh, sizes = _label_box(lines, scales, th)
    cx = int((x0 + x1) / 2)
    bx = min(max(0, cx - bw // 2), W - bw)
    by = min(int(ey + 1.5 * ppi) + 12 * S, H - bh)
    bx, by, bw, bh = _place((bx, by, bw, bh), placed, H, region, (cx, ey), W)
    placed.append((bx, by, bw, bh))
    cv2.rectangle(out, (bx, by), (bx + bw, by + bh), (255, 255, 255), -1)
    cv2.rectangle(out, (bx, by), (bx + bw, by + bh), col, th)
    ty = by + 4
    for (t, sc), (tw, tht) in zip(zip(lines, scales), sizes):
        ty += tht + 6
        cv2.putText(out, t, (bx + 5, ty), FONT, sc, col if t == head else (40, 40, 40),
                    th if t == head else 1, cv2.LINE_AA)
    tip_y = ey + 8 * S if by > ey else ey - 8 * S
    cv2.arrowedLine(out, (bx + bw // 2, by if by > ey else by + bh), (cx, tip_y), col, th, cv2.LINE_AA,
                    tipLength=0.15)


def markup(img, vizs, path, title="", review=False):
    S = 2 if img.shape[1] < 1600 else 1
    out = cv2.resize(img, None, fx=S, fy=S, interpolation=cv2.INTER_CUBIC)
    H, W = out.shape[:2]
    placed, counts = [], {"FAIL": 0, "REVIEW": 0, "WARNING": 0, "PASS": 0, "N/A": 0, "INFO": 0}
    th = max(1, S)

    for viz in vizs:
        ppi = viz.get("ppi", 3.4) * S
        region = tuple(int(q*S) for q in viz.get("region", (0,0,img.shape[1],img.shape[0])))
        # 1) every detected cabinet: thin blue outline + ID, so cabinet detection can be checked
        for u in viz.get("units", []):
            if u.get("kind") == "OPEN_BELOW":
                continue
            p0, p1 = (u["x0"] * S + 2, u["y0"] * S + 2), (u["x1"] * S - 2, u["y1"] * S - 2)
            cv2.rectangle(out, p0, p1, CAB_BLUE, 1, cv2.LINE_AA)
            tag = u["cabinet_id"]
            (tw, tht), _ = cv2.getTextSize(tag, FONT, 0.3 * S, 1)
            cv2.rectangle(out, p0, (p0[0] + tw + 6, p0[1] + tht + 6), CAB_BLUE, -1)
            cv2.putText(out, tag, (p0[0] + 3, p0[1] + tht + 3), FONT, 0.3 * S, (255, 255, 255), 1,
                        cv2.LINE_AA)
        # 2) cabinet ends: FE needed (red) / verify (orange) / FE ok (green ring)
        for run in viz["runs"]:                      # reserve every cloud's area before any label
            if run["status"] in ("FAIL", "REVIEW") and run["side"] != "bottom":
                xs_, rows_ = run["edge_x"] * S, [r[1] for r in run.get("rows", [])
                                                 if r[2] not in ("CABINET", "WALL", "PANEL", "CONTINUATION")]
                ya, yb = (min(rows_), max(rows_)) if rows_ else (run["y0"], run["y1"])
                placed.append((xs_ - 12 * S, ya * S - 4 * S, 24 * S, (yb - ya) * S + 8 * S))
        for run in viz["runs"]:
            st = run["status"]
            counts[st] = counts.get(st, 0) + 1
            if st in ("INFO", "N/A"):        # wall / cabinet beside this end: nothing to mention
                continue
            if st == "PASS":
                for t in run["fe_tags"]:          # confirmed FE: small green ring
                    c = (int(t.cx * S), int(t.cy * S))
                    ax = (int((t.x1 - t.x0) * S / 2) + 6, int((t.y1 - t.y0) * S / 2) + 5)
                    cv2.ellipse(out, c, ax, 0, 0, 360, GREEN, th, cv2.LINE_AA)
                continue
            col, head = MARK[st]
            e = run["eval"]
            if run["side"] == "bottom":
                _bottom_mark(out, run, S, ppi, th, col, head, placed, W, H, region)
                continue
            x = run["edge_x"] * S
            y0, y1 = run["y0"] * S, run["y1"] * S
            # cloud only the exposed part of the end (open space / equipment / unidentified beside it)
            hot = ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT") if st == "FAIL" else                 ("OPEN", "EQUIPMENT_REMOVABLE", "EQUIPMENT_PERMANENT", "UNKNOWN")
            ys = [r[1] for r in run.get("rows", []) if r[2] in hot]
            if ys:
                y0, y1 = min(ys) * S, max(ys) * S
            _cloud(out, x - 7 * S, y0 + 2, x + 7 * S, y1 - 2, col, 4 * S, 1 if st == "N/A" else th)
            placed.append((x - 12 * S, y0 - 4 * S, 24 * S, y1 - y0 + 8 * S))   # labels keep off clouds
            e = run["eval"]
            sub = (run.get("label") or f"{run['cabinet_id']} {run['zone']} {run['side']} end") + (
                f" - {'/'.join(e['rule_ids'])}" if e["rule_ids"] else "")
            nb = NICE.get(e["neighbor"], e["neighbor"].lower())
            why = {"FAIL": f"add FE - side exposed to {nb}",
                   "REVIEW": f"next to {nb} - check client std",
                   "WARNING": "looks concealed - depth diff?",
                   "N/A": "continues in other view"}[st]
            lines, scales = [head, sub, why], [0.42 * S, 0.3 * S, 0.3 * S]
            if st == "N/A":
                lines, scales = [head, sub], [0.3 * S, 0.26 * S]
            bw, bh, sizes = _label_box(lines, scales, th)
            gap = int(1.2 * ppi) + 14 * S
            bx = x - gap - bw if run["side"] == "left" else x + gap
            if bx < 0 or bx + bw > W:                       # no room on that side: flip
                bx = x + gap if bx < 0 else x - gap - bw
            bx = min(max(0, bx), W - bw)
            by = int((y0 + y1) / 2 - bh / 2)
            bx, by, bw, bh = _place((bx, by, bw, bh), placed, H, region, (x, int((y0+y1)/2)), W)
            placed.append((bx, by, bw, bh))
            cv2.rectangle(out, (bx, by), (bx + bw, by + bh), (255, 255, 255), -1)
            cv2.rectangle(out, (bx, by), (bx + bw, by + bh), col, th)
            ty = by + 4
            for (t, s), (tw, tht) in zip(zip(lines, scales), sizes):
                ty += tht + 6
                cv2.putText(out, t, (bx + 5, ty), FONT, s, col if t == head else (40, 40, 40),
                            th if t == head else 1, cv2.LINE_AA)
            box_left = bx + bw / 2 < x
            ax_ = bx + bw if box_left else bx
            cv2.arrowedLine(out, (ax_, by + bh // 2), (x + (-8 * S if box_left else 8 * S),
                                                      int((y0 + y1) / 2)), col, th, cv2.LINE_AA, tipLength=0.15)
        for t in viz.get("unassigned", []):
            counts["REVIEW"] += 1
            p0, p1 = (int(t.x0 * S) - 4, int(t.y0 * S) - 4), (int(t.x1 * S) + 4, int(t.y1 * S) + 4)
            cv2.rectangle(out, p0, p1, ORANGE, th)
            cv2.putText(out, "FE TAG - NO SIDE FOUND", (p0[0], p0[1] - 4), FONT, 0.3 * S, ORANGE, 1,
                        cv2.LINE_AA)

    from .toe_kick import draw
    tk = [c for v in vizs for c in v.get('toe_kick_checks', [])]
    draw(out, tk, S, placed, _place, FONT, _cloud)
    # header band with summary + legend
    band = 34 * S
    canvas = np.full((H + band, W, 3), 255, np.uint8)
    canvas[band:] = out
    overall = "FAIL" if counts["FAIL"] or any(c["status"]=="FAIL" for c in tk) else "REVIEW" if (any(c["status"]=="REVIEW" for c in tk) or review or counts["REVIEW"] or not any(v.get("runs") for v in vizs) or any(v.get("issues") for v in vizs)) else "PASS"
    ocol = {"FAIL": RED, "REVIEW": ORANGE, "WARNING": AMBER, "PASS": GREEN}[overall]
    cv2.putText(canvas, f"FE QC MARKUP  {title}", (8, 13 * S), FONT, 0.42 * S, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(canvas, f"RESULT: {overall}", (8, 28 * S), FONT, 0.45 * S, ocol, th, cv2.LINE_AA)
    lx = int(W * 0.42)
    items = [(RED, "FE NEEDED (missing)"), (ORANGE, "VERIFY"), (CAB_BLUE, "CABINET (detected)"),
             (GREEN, "FE OK")]
    for i, (c, t) in enumerate(items):
        xx = lx + (i % 2) * int(W * 0.27)
        yy = (12 if i < 2 else 26) * S
        cv2.circle(canvas, (xx, yy - 4 * S), 4 * S, c, -1)
        n = {RED: counts["FAIL"], ORANGE: counts["REVIEW"],
             CAB_BLUE: sum(len(v.get("units", [])) for v in vizs)}.get(c)
        cv2.putText(canvas, t + (f": {n}" if n is not None else ""), (xx + 8 * S, yy), FONT, 0.32 * S,
                    (0, 0, 0), 1, cv2.LINE_AA)
    cv2.line(canvas, (0, band - 1), (W, band - 1), (0, 0, 0), 1)
    cv2.imwrite(path, canvas)

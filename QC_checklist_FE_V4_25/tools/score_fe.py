"""Score FE QC results against ground truth derived from w_fe vs wo_fe PDF diffs.
usage: python3 score.py <w_fe_dir> <wo_fe_dir> <out_wo_json_dir> <out_w_json_dir> <report_dir>
"""
import sys, os, re, glob, json, csv
import numpy as np, cv2, pymupdf

W_DIR, WO_DIR, OUT_WO, OUT_W, REP = sys.argv[1:6]
os.makedirs(REP, exist_ok=True)
DPI = 200
MATCH_PX = 140  # max distance from FE blob to a cabinet side edge (page px at 200 dpi)


def render(path):
    p = pymupdf.open(path)[0]
    pix = p.get_pixmap(dpi=DPI, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), img


def fe_blobs(a, b):
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    d = ((b[:h, :w].astype(np.int16) - a[:h, :w].astype(np.int16)) > 60).astype(np.uint8)  # ink present in original, gone in wo_fe
    d = cv2.morphologyEx(d, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(d)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        if area < 40 or bw > w * 0.3 or bh > h * 0.3:
            continue
        out.append(dict(bbox=[int(x), int(y), int(x + bw), int(y + bh)], c=(float(cen[i][0]), float(cen[i][1]))))
    return out


def text_fe(w, wo):
    k = DPI / 72
    words = lambda p: [x for x in pymupdf.open(p)[0].get_text("words") if re.fullmatch(r"F\.?E\.?", x[4].strip(), re.I)]
    a, b = words(w), words(wo)
    out = []
    for x in a:
        if not any(abs(x[0] - y[0]) < 2 and abs(x[1] - y[1]) < 2 for y in b):
            out.append(dict(bbox=[int(x[0] * k), int(x[1] * k), int(x[2] * k), int(x[3] * k)],
                            c=((x[0] + x[2]) / 2 * k, (x[1] + x[3]) / 2 * k)))
    return out


def side_segs(cab):
    x0, y0, x1, y1 = cab["bbox_px"]
    return {"left": ((x0, y0), (x0, y1)), "right": ((x1, y0), (x1, y1)), "bottom": ((x0, y1), (x1, y1))}


def dist(p, seg):
    (ax, ay), (bx, by) = seg
    px, py = p
    vx, vy = bx - ax, by - ay
    t = 0 if vx == vy == 0 else max(0, min(1, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy)))
    return ((px - ax - t * vx) ** 2 + (py - ay - t * vy) ** 2) ** .5


def sides(rep):
    out = []
    for pg in rep["pages"]:
        for e in pg["elevations"]:
            for c in e["cabinets"]:
                for s, seg in side_segs(c).items():
                    if c.get(s):
                        out.append(dict(view=e["view_id"], cab=c["cabinet_id"], zone=c["zone"], side=s, seg=seg,
                                        status=c[s]["status"], neighbor=c[s]["neighbor"], expected=c[s]["expected_fe"],
                                        actual=c[s]["actual_fe"]))
    return out


def tk(rep):
    return sum(1 for pg in rep["pages"] for e in pg["elevations"] for t in e.get("toe_kick_checks", []) if t.get("status") == "FAIL")


rows, details = [], []
pairs = []
for wo in sorted(glob.glob(os.path.join(WO_DIR, "*.pdf")), key=lambda s: int(re.search(r"test(\d+)", s).group(1))):
    num = re.search(r"test(\d+)", os.path.basename(wo)).group(1)
    w = os.path.join(W_DIR, f"test{num}.pdf")
    if os.path.exists(w):
        pairs.append((w, wo))

for w, wo in pairs:
    stem = os.path.splitext(os.path.basename(wo))[0]
    ga, _ = render(w)
    gb, colour = render(wo)
    rwo = json.load(open(os.path.join(OUT_WO, stem + "_fe_qc.json")))
    rw = json.load(open(os.path.join(OUT_W, os.path.splitext(os.path.basename(w))[0] + "_fe_qc.json")))
    regions = [v["region"] for r_ in (rw, rwo) for pg in r_["pages"] for v in pg.get("views", []) if v.get("type") == "ELEVATION"]
    inside = lambda c: any(x0 <= c[0] <= x1 and y0 <= c[1] <= y1 for x0, y0, x1, y1 in regions)
    blobs = text_fe(w, wo)
    gt_src = "text"
    if not blobs:  # FE drawn as vectors/outlines: fall back to removed ink inside elevation views
        blobs = [b for b in fe_blobs(ga, gb) if inside(b["c"])]
        gt_src = "pixel"

    sw, sx = sides(rwo), sides(rw)
    # ground-truth side for each FE blob = nearest cabinet side edge (in the wo_fe run)
    gt_sides, unmatched = {}, []
    for b in blobs:
        best = min(((dist(b["c"], s["seg"]), i) for i, s in enumerate(sw)), default=(1e9, None))
        if best[0] <= MATCH_PX:
            gt_sides.setdefault(best[1], []).append(b)
        else:
            unmatched.append(b)
    tp = sum(1 for i in gt_sides if sw[i]["status"] == "FAIL")
    rv = sum(1 for i in gt_sides if sw[i]["status"] == "REVIEW")
    miss = sum(1 for i in gt_sides if sw[i]["status"] not in ("FAIL", "REVIEW"))
    fp = [s for i, s in enumerate(sw) if s["status"] == "FAIL" and i not in gt_sides]
    w_fail = [s for s in sx if s["status"] == "FAIL"]
    gt_n = len(gt_sides) + len(unmatched)
    rows.append(dict(file=stem, gt_src=gt_src, gt_fe=gt_n, caught_FAIL=tp, flagged_REVIEW=rv, missed_on_cabinet=miss,
                     missed_no_cabinet=len(unmatched), false_FAIL=len(fp), toe_kick_FAIL=tk(rwo),
                     with_FE_overall=rw["overall_status"], with_FE_side_FAILs=len(w_fail),
                     recall_FAIL=round(tp / gt_n, 2) if gt_n else ""))
    for i, bl in gt_sides.items():
        s = sw[i]
        details.append([stem, "GT_FE", s["view"], s["cab"], s["zone"], s["side"], s["neighbor"], s["expected"], s["status"]])
    for bl in unmatched:
        details.append([stem, "GT_FE_no_cabinet", "", "", "", "", "", "", f"bbox={bl['bbox']}"])
    for s in fp:
        details.append([stem, "FALSE_FAIL", s["view"], s["cab"], s["zone"], s["side"], s["neighbor"], s["expected"], s["status"]])
    for s in w_fail:
        details.append([stem, "FAIL_on_original", s["view"], s["cab"], s["zone"], s["side"], s["neighbor"], s["expected"], s["status"]])
    # overlay: green = true FE location, red box = FAIL side, orange = REVIEW
    vis = cv2.cvtColor(colour, cv2.COLOR_RGB2BGR).copy()
    for s in sw:
        col = {"FAIL": (0, 0, 255), "REVIEW": (0, 165, 255)}.get(s["status"])
        if col:
            cv2.line(vis, tuple(map(int, s["seg"][0])), tuple(map(int, s["seg"][1])), col, 6)
    for b in blobs:
        x0, y0, x1, y1 = b["bbox"]
        cv2.rectangle(vis, (x0 - 8, y0 - 8), (x1 + 8, y1 + 8), (0, 180, 0), 4)
    cv2.imwrite(os.path.join(REP, stem + "_score.jpg"), vis, [cv2.IMWRITE_JPEG_QUALITY, 70])

keys = list(rows[0].keys())
with open(os.path.join(REP, "score_summary.csv"), "w", newline="") as f:
    wr = csv.DictWriter(f, keys); wr.writeheader(); wr.writerows(rows)
with open(os.path.join(REP, "score_details.csv"), "w", newline="") as f:
    wr = csv.writer(f); wr.writerow(["file", "type", "view", "cabinet", "zone", "side", "neighbor", "expected_fe", "status"]); wr.writerows(details)
for r in rows:
    print(" ".join(f"{k}={v}" for k, v in r.items()))
T = {k: sum(r[k] for r in rows) for k in ["gt_fe", "caught_FAIL", "flagged_REVIEW", "missed_on_cabinet", "missed_no_cabinet", "false_FAIL", "with_FE_side_FAILs"]}
print("TOTAL", T, "files_with_FE_PASS=", sum(r["with_FE_overall"] == "PASS" for r in rows), "/", len(rows))

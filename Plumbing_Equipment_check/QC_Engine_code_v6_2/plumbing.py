"""Port of project plumbing.py (submittal 'BY OTHERS' schedule extractor, PyMuPDF, no OCR).
Logic unchanged; docstrings trimmed. Usage: python plumbing.py <pdf> --all --out <dir>"""
import os, re, json, argparse, bisect
from collections import defaultdict
import pymupdf as fitz

# GENERALIZED: also catches FIXTURE / APPLIANCE / ACCESSORY schedule titles used by other vendors
SIMPLE_SCHEDULE_TITLES = {
    "plumbing":  re.compile(r'\b(PLUMBING|FIXTURES?)\s+SCHEDULE\b', re.I),
    "equipment": re.compile(r'\b(EQUIPMENT|APPLIANCES?|ACCESSOR(Y|IES))\s+SCHEDULE\b', re.I),
}

def _merge_vals(vals, tol=3):
    merged = []
    for v in sorted(vals):
        if merged and abs(v - merged[-1]) <= tol:
            merged[-1] = (merged[-1] + v) / 2
        else:
            merged.append(v)
    return merged

def _build_contiguous_line_tokens(words, y_tol=3.0, max_x_gap=25.0):
    if not words:
        return []
    sw = sorted(words, key=lambda w: (w[1], w[0]))
    bands, cur, cy = [], [], None
    for w in sw:
        if cy is None or abs(w[1] - cy) > y_tol:
            if cur: bands.append(cur)
            cur, cy = [w], w[1]
        else:
            cur.append(w)
    if cur: bands.append(cur)
    res = []
    for band in bands:
        band.sort(key=lambda w: w[0])
        line = [band[0]]
        for w in band[1:]:
            if w[0] - line[-1][2] > max_x_gap:
                res.append(line); line = [w]
            else:
                line.append(w)
        res.append(line)
    return [{"text": " ".join(w[4] for w in l), "x0": min(w[0] for w in l), "x1": max(w[2] for w in l),
             "y0": min(w[1] for w in l), "y1": max(w[3] for w in l)} for l in res]

def _find_title_match(page, title_re, words):
    for ln in _build_contiguous_line_tokens([w[:5] for w in words]):
        if title_re.search(ln["text"].upper()):
            return ln
    return None

def _table_bounds_from_title(title_box, paths, other_title_ys=()):
    all_h = [(p['rect'].x0, p['rect'].x1, p['rect'].y0) for p in paths
             if p.get('rect') is not None and p['rect'].height < 2 and p['rect'].width > 20]
    cx = (title_box["x0"] + title_box["x1"]) / 2
    cand = [(x0, x1, y) for x0, x1, y in all_h if y >= title_box["y1"] - 2 and x0 - 5 <= cx <= x1 + 5]
    if not cand:
        return None
    TX0, TX1, y_sep = min(cand, key=lambda t: t[2])
    ys = sorted(set(y for a, b, y in all_h if a <= TX0 + 10 and b >= TX1 - 10 and y >= title_box["y0"] - 2))
    if not ys:
        return None
    border = [ys[0]]
    for y in ys[1:]:
        # FIX: stacked schedules on one sheet — stop before another title's band
        if any(t > title_box["y1"] + 2 and t < y for t in other_title_ys): break
        if y - border[-1] <= 45: border.append(y)
        else: break
    return {"TX0": TX0, "TX1": TX1, "header_sep_y": y_sep, "border_ys": border,
            "y_top": title_box["y0"] - 3, "y_bot": border[-1] + 3}

def _table_columns_below(paths, TX0, TX1, y_from, y_to):
    vx = sorted(set(round(p['rect'].x0, 1) for p in paths if p.get('rect') is not None
                    and p['rect'].width < 2 and p['rect'].height > 5
                    and TX0 - 2 <= p['rect'].x0 <= TX1 + 2 and p['rect'].y1 > y_from - 2 and p['rect'].y0 < y_to + 2))
    cols = [vx[0]] if vx else [TX0]
    for x in vx[1:]:
        if x - cols[-1] > 5: cols.append(x)
    if cols[-1] < TX1 - 5: cols.append(TX1)
    if cols[0] > TX0 + 5: cols.insert(0, TX0)
    return cols

def extract_simple_schedule_table(page, title_re, paths, words):
    tb = _find_title_match(page, title_re, words)
    if not tb: return None
    others = [ln["y0"] for ln in _build_contiguous_line_tokens([w[:5] for w in words])
              if any(r.search(ln["text"].upper()) for r in SIMPLE_SCHEDULE_TITLES.values())]
    geo = _table_bounds_from_title(tb, paths, others)
    if geo is None: return None
    TX0, TX1 = geo["TX0"], geo["TX1"]
    col_xs = _table_columns_below(paths, TX0, TX1, geo["header_sep_y"], geo["border_ys"][-1])
    tw = [w[:5] for w in words if TX0 - 5 <= w[0] <= TX1 + 10 and geo["y_top"] <= w[1] <= geo["y_bot"]]
    if not tw: return None
    rys = _merge_vals([w[1] for w in tw], 3)
    by_y = defaultdict(list)
    for x0, y0, x1, y1, t in tw:
        by_y[min(rys, key=lambda r: abs(r - y0))].append(((x0 + x1) / 2, t))   # FIX: word centre, not x0
    n = len(col_xs) - 1
    rows = []
    for ry in sorted(by_y):
        cw = defaultdict(list)
        for wx, wt in sorted(by_y[ry]):
            ci = n - 1
            for j in range(n):
                if col_xs[j] <= wx < col_xs[j + 1]: ci = j; break     # FIX: no overlapping +/-5 tolerance
            cw[ci].append(wt)
        rows.append({"y": ry, "cells": [" ".join(cw.get(j, [])) for j in range(n)]})
    headers, data = None, []
    for r in rows:
        if r["y"] < geo["header_sep_y"] - 5: continue
        if headers is None: headers = [c.strip() for c in r["cells"]]; continue
        data.append(r)
    if not headers: return None
    # FIX (CPH): wrapped cells — group text lines into the ruled row band they sit in,
    # and drop anything below the last border (e.g. the next stacked schedule's title).
    bys = [y for y in geo["border_ys"] if y >= geo["header_sep_y"] - 1]
    if len(bys) >= 2:
        data = [r for r in data if r["y"] < bys[-1] - 1]
        grouped = defaultdict(list)
        for r in data:
            grouped[bisect.bisect_right(bys, r["y"])].append(r)
        merged = []
        for b in sorted(grouped):
            lines = sorted(grouped[b], key=lambda r: r["y"]); cells = [""] * n
            for ln in lines:
                for j in range(n):
                    c = ln["cells"][j].strip()
                    if not c: continue
                    if not cells[j]: cells[j] = c
                    elif j < len(headers) and "MODEL" in headers[j].upper() and re.search(r'[A-Z0-9]$', cells[j]) \
                            and re.match(r'[A-Z0-9-]', c) and re.search(r'[-.]', cells[j].split()[-1]) and " " not in c:
                        cells[j] += c                     # SF-2350-BAT-CP-0.35GP + M-MLM-FCT
                    else: cells[j] += " " + c
            merged.append({"y": lines[0]["y"], "cells": cells})
        data = merged
    out = []
    for r in data:
        cells = [c.strip() for c in r["cells"]]
        if not any(cells): continue
        rec = {headers[j]: (cells[j] if j < len(cells) else "") for j in range(len(headers))}
        rec["raw_cells"] = cells
        out.append(rec)
    return {"title": tb["text"].strip(), "headers": headers, "rows": out, "table_bbox": [TX0, geo["y_top"], TX1, geo["y_bot"]]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_file"); ap.add_argument("--out", default="table extraction output")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    doc = fitz.open(a.input_file)
    presence, tables = {}, {}
    for i, page in enumerate(doc):
        paths, words = page.get_drawings(), page.get_text("words")
        found = {k: extract_simple_schedule_table(page, r, paths, words) for k, r in SIMPLE_SCHEDULE_TITLES.items()}
        presence[i + 1] = {k: bool(v) for k, v in found.items()}
        found = {k: v for k, v in found.items() if v}
        if found: tables[i + 1] = found
    json.dump({"input_file": a.input_file, "total_pages": doc.page_count, "page_presence": presence,
               "tables_by_page": tables}, open(os.path.join(a.out, "ALL_PAGES_summary.json"), "w"), indent=2)
    print("Plumbing pages:", [p for p, v in presence.items() if v["plumbing"]])
    print("Equipment pages:", [p for p, v in presence.items() if v["equipment"]])

if __name__ == "__main__":
    main()


def extract_all_simple_schedules_for_page(page) -> dict:
    """Run extract_simple_schedule_table() for every known schedule type on a fitz.Page."""
    paths, words = page.get_drawings(), page.get_text("words")
    return {name: extract_simple_schedule_table(page, rx, paths, words) for name, rx in SIMPLE_SCHEDULE_TITLES.items()}

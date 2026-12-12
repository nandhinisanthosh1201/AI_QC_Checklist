"""Port of project task3_extractor.py (architectural schedules with SECTION sub-headers).
Logic unchanged except (marked FIX):
  1. --pages limits which PDF pages are scanned (1-based).
  2. Wrapped lines above a tag's first line are attached to that tag (vertically-centred tags).
  3. Column bounds come from vertical lines at the header row, restricted to the table's x-range.
  4. Core logic is in process_page(page, ...) so it can run on a cropped region
     (qc_engine.py crops each auto-detected schedule -> side-by-side tables don't mix).
"""
import pdfplumber, json, re, argparse, os
from collections import defaultdict

TAGP = re.compile(r'^[A-Z]{1,4}-?\d{1,3}[A-Z]?(\.\d{1,2})?$')   # GENERALIZED: WC-1, PF-7.1, A1, FEC1

def gutter_bounds(merged, bounds, vl, words, hy):
    """FIX 10: tables without vertical grid lines (centred headers over left-aligned data). Where no grid line
    separates two headers, cut the columns at the widest vertical whitespace channel that runs through all
    tag rows between the two header centres."""
    xmin, xmax = int(merged[0]['x0'] - 60), int(merged[-1]['x1'] + 400)
    rows = defaultdict(list)
    for w in words:
        if w['top'] > hy + 4 and xmin <= w['x0'] <= xmax: rows[round(w['top'] / 2) * 2].append(w)
    tag_rows = [sorted(r, key=lambda w: w['x0']) for r in rows.values()]
    tag_rows = [r for r in tag_rows if TAGP.match(r[0]['text'].strip('[]|()'))]
    if len(tag_rows) < 2: return bounds
    cov = bytearray(xmax - xmin + 1)
    for r in tag_rows:
        for w in r:
            for x in range(max(0, int(w['x0']) - xmin), min(len(cov), int(w['x1']) - xmin + 1)): cov[x] = 1
    gutters, start = [], None
    for i, c in enumerate(cov):
        if not c and start is None: start = i
        if c and start is not None:
            if i - start >= 4: gutters.append((start + xmin, i + xmin))
            start = None
    out = list(bounds)
    for i in range(len(merged) - 1):
        a, b = merged[i], merged[i + 1]
        if any(a['x1'] - 2 <= x <= b['x0'] + 2 for x in vl): continue        # a real grid line separates them
        ca, cb = (a['x0'] + a['x1']) / 2, (b['x0'] + b['x1']) / 2
        cand = [g for g in gutters if ca < (g[0] + g[1]) / 2 < cb]
        if cand:
            g = max(cand, key=lambda g: g[1] - g[0]); cut = (g[0] + g[1]) / 2
            out[i] = (out[i][0], cut); out[i + 1] = (cut, out[i + 1][1])
    return out

def process_page(page, titles, header_keywords=("TAG", "MARK", "CODE", "CODE/ARCH", "ARCH.TAG", "TYPE", "NO."), section_keyword="SECTION",
                 skip_keyword="NOT USED", tag_columns=("TAG", "ARCH. TAG", "ARCH.TAG", "MARK", "TYPE", "NO.", "ITEM NO."), all_schedules=None):
    all_schedules = {} if all_schedules is None else all_schedules
    words = page.extract_words(keep_blank_chars=False, x_tolerance=2, y_tolerance=3)
    y_groups = defaultdict(list)
    for w in words: y_groups[round(w['top'] / 2) * 2].append(w)
    st = {"sched": None, "headers": None, "bounds": None, "section": None, "items": [], "pending": [], "hl": []}
    import bisect
    def band(yy):
        return bisect.bisect_right(st["hl"], yy + 1) if len(st["hl"]) >= 3 else None

    def save():
        if st["sched"] and st["items"]:
            d = all_schedules.setdefault(st["sched"], {})
            for it in st["items"]:
                if it.get('_ignore'): continue
                d.setdefault(it.get('_section', 'GENERAL'), []).append({k: v for k, v in it.items() if not k.startswith('_')})

    xmin = xmax = 0
    for y in sorted(y_groups):
        rw = sorted(y_groups[y], key=lambda w: w['x0'])
        txt = " ".join(w['text'] for w in rw).upper()
        found = None
        if titles:
            found = next((t for t in titles if txt.strip() == t.upper() or (txt.startswith(t.upper()) and len(txt) < len(t) + 5)), None)
        elif "SCHEDULE" in txt and len(txt.split()) < 8:
            found = txt.strip()
        if found:
            save(); st.update(sched=found, headers=None, bounds=None, section=None, items=[], pending=[]); continue
        if st["sched"] and not st["headers"]:
            if any(h.upper() in txt.split() for h in header_keywords):
                # FIX 12: header text a few px apart is one header row; stacked upper header words
                # (e.g. 'ITEM' over 'NO.') are prefixed to the single column they sit over
                base = sorted([w for w in words if abs(w['top'] - y) <= 6], key=lambda w: w['x0'])
                rw = base or rw; st["hdr_y"] = max(w['top'] for w in rw)
                upper = [w for w in words if y - 24 < w['top'] < y - 6]
                merged = []; cur = dict(rw[0])
                for w in rw[1:]:
                    gap_tol = min(15, 0.55 * max(1, w['bottom'] - w['top']))   # FIX 6: scale with font size
                    qualifier = w['text'].upper().strip(':') in ("NO", "NO.", "#", "NUMBER", "NUM")   # 'CODE/ARCH NO', 'ITEM #'
                    if w['x0'] - cur['x1'] < (gap_tol * 4 if qualifier else gap_tol): cur['text'] += " " + w['text']; cur['x1'] = w['x1']
                    else: merged.append(cur); cur = dict(w)
                merged.append(cur)
                phrases = []
                for u in sorted(upper, key=lambda w: (round(w['top']), w['x0'])):
                    if phrases and abs(u['top'] - phrases[-1]['top']) < 3 and u['x0'] - phrases[-1]['x1'] < 8:
                        phrases[-1]['text'] += " " + u['text']; phrases[-1]['x1'] = u['x1']
                    else: phrases.append(dict(u))
                for u in phrases:                       # a phrase spanning several columns is a group label: skip
                    over = [m for m in merged if u['x0'] < m['x1'] and u['x1'] > m['x0']]
                    if len(over) == 1 and len(u['text']) > 1:
                        over[0]['text'] = u['text'] + " " + over[0]['text']
                        over[0]['x0'] = min(over[0]['x0'], u['x0']); over[0]['x1'] = max(over[0]['x1'], u['x1'])
                vl = sorted(set(round(e['x0']) for e in page.edges if e.get('width', 0) < 2 and e.get('height', 0) > 15
                                and e['top'] <= y + 5 and e['bottom'] >= y - 5 and merged[0]['x0'] - 20 <= e['x0'] <= merged[-1]['x1'] + 400))
                headers, bounds = [], []
                for i, h in enumerate(merged):
                    headers.append(h['text'])
                    L = [x for x in vl if x <= h['x0'] + 5]; R = [x for x in vl if x >= h['x1'] - 5]
                    prev_x1 = merged[i - 1]['x1'] if i else None
                    nxt_x0 = merged[i + 1]['x0'] if i + 1 < len(merged) else None
                    # FIX 7: use a grid line only if it actually separates this header from its neighbours
                    xs = L[-1] if L and (prev_x1 is None or L[-1] >= prev_x1 - 2) else (h['x0'] - 3 if prev_x1 is not None else h['x0'] - 45)
                    xe = R[0] if R and (nxt_x0 is None or R[0] <= nxt_x0 + 2) else (nxt_x0 - 3 if nxt_x0 else h['x1'] + 300)
                    bounds.append((xs, xe))
                bounds = gutter_bounds(merged, bounds, vl, words, y)          # FIX 10
                # FIX 11: horizontal row lines of this table -> a wrapped line belongs to the row whose lines enclose it
                hx0, hx1 = merged[0]['x0'] - 50, merged[-1]['x1']
                st["hl"] = sorted({round(e['top']) for e in page.edges if e.get('height', 0) < 2 and e.get('width', 0) > 40
                                   and e['x0'] <= hx0 + 60 and e['x1'] >= hx1 - 60 and e['top'] > y})
                st.update(headers=headers, bounds=bounds); xmin, xmax = bounds[0][0] - 5, bounds[-1][1] + 5
            continue
        if st["sched"] and st["headers"]:
            if y <= st.get("hdr_y", -1) + 1: continue
            headers, bounds = st["headers"], st["bounds"]
            rw = [w for w in rw if xmin <= w['x0'] <= xmax]
            if not rw: continue
            txt = " ".join(w['text'] for w in rw).upper()
            if section_keyword and txt.startswith(section_keyword.upper()):
                st["section"] = txt; st["pending"] = []; continue
            row = {h: " ".join(w['text'] for w in rw if bounds[i][0] <= w['x0'] < bounds[i][1]).strip() for i, h in enumerate(headers)}
            row['_section'] = st["section"] or 'GENERAL'
            tcols = [tc for tc in tag_columns if tc in headers] or [headers[0]]     # FIX 5: MARK / CODE / first column
            tagv = next((row.get(tc) for tc in tcols if row.get(tc)), "")
            tagv = re.sub(r'[|\[\]{}()]', ' ', tagv).strip()
            items = st["items"]
            if tagv and TAGP.match(tagv.split()[0]):
                if skip_keyword and skip_keyword.upper() in txt: row['_status'] = 'SKIP'
                for p in st["pending"]:
                    # FIX 9/11: fold into this tag if in the same grid row (or, without row lines, right above it)
                    b = band(y)
                    same = (band(p.get('_y', y)) == b) if b is not None else (y - p.get('_y', y)) <= 10
                    tgt_row = row if same or not items else items[-1]
                    for h in headers:
                        if p.get(h) and h not in tcols:
                            tgt_row[h] = ((p[h] + " " + tgt_row.get(h, "")) if tgt_row is row else (tgt_row.get(h, "") + " " + p[h])).strip()
                st["pending"] = []; row['_last_y'] = y; items.append(row)
            elif tagv and sum(1 for h in headers if row.get(h)) >= 3 and re.match(r'^[A-Z0-9-]{2,6}$', tagv.split()[0]):
                # FIX 8: a real row whose tag isn't TAG-shaped (e.g. 'AED'): starts its own (ignored) block so its
                # wrap lines don't fold into the next tag
                st["pending"] = []; row['_last_y'] = y; row['_ignore'] = True; items.append(row)
            elif any(row.get(h) for h in headers):
                b = band(y)
                if items and ((b is not None and band(items[-1]['_last_y']) == b) or (b is None and abs(y - items[-1]['_last_y']) < 14)):
                    for h in headers:
                        if row.get(h): items[-1][h] = (items[-1].get(h, "") + " " + row[h]).strip()
                    items[-1]['_last_y'] = y
                else:
                    row['_y'] = y; st["pending"].append(row)
    save()
    return all_schedules

def extract_tables_tier1(pdf_path, output_dir, config):
    os.makedirs(output_dir, exist_ok=True)
    all_schedules = {}
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            if config.get('pages') and i + 1 not in config['pages']: continue
            process_page(page, config.get('titles', []), config.get('header_keywords', ['TAG']),
                         config.get('section_keyword', 'SECTION'), config.get('skip_keyword', 'NOT USED'),
                         config.get('tag_columns', ['TAG', 'ARCH. TAG']), all_schedules)
    out = os.path.join(output_dir, "extracted_schedules.json")
    json.dump(all_schedules, open(out, "w"), indent=2)
    print(f"Extraction complete. Saved to {out}")
    return all_schedules

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True); ap.add_argument("--out", default="table extraction output")
    ap.add_argument("--titles", nargs="+"); ap.add_argument("--header_keywords", nargs="+", default=["TAG"])
    ap.add_argument("--section_keyword", default="SECTION"); ap.add_argument("--skip_keyword", default="NOT USED")
    ap.add_argument("--tag_columns", nargs="+", default=["TAG", "ARCH. TAG"]); ap.add_argument("--pages", nargs="+", type=int)
    a = ap.parse_args()
    extract_tables_tier1(a.pdf, a.out, {"titles": a.titles or [], "header_keywords": a.header_keywords, "section_keyword": a.section_keyword,
                                        "skip_keyword": a.skip_keyword, "tag_columns": a.tag_columns, "pages": a.pages})

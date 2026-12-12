"""
qc_engine.py — Generalized Plumbing & Equipment Schedule QC Engine  (v2)
=========================================================================
    python qc_engine.py --submittal SUB1.pdf [SUB2.pdf ...] \
                        [--plumbing PLUMB.pdf ...] [--arch ARCH.pdf ...] [--set PERMIT_SET.pdf ...] \
                        --out qc_out

Nothing project-specific is hard-coded: pages, sheet numbers, schedule titles, header names and tag formats
are discovered. Tested on DGS SREOC Costa Mesa (separate Arch + Plumbing sets, TAG headers, WC-1 style tags)
and WBD Santa Clara (one combined permit set, MARK / CODE headers, A1 style tags, rotated sheet with
outlined text, three submittal files incl. a re-issued MOD).

Pipeline
  1 SCAN       every page once: words in *display* coordinates (handles rotated sheets), title-block sheet
               number (P501, AE620, AN-5.0, 8P1.1, 4.5 …), discipline from the sheet prefix
               (P→PLUMBING, M→MECHANICAL, E→ELECTRICAL, else ARCH), submittal MOD, submittal date/revision.
  2 SUPERSEDE  when several submittal files contain the same MOD, the latest submittal date wins; older
               pages are indexed but marked SUPERSEDED and excluded from checks.
  3 DISCOVER   • nested fixture schedules (TAG + FIXTURE + MANUFACTURER/BASIS)       -> plumbing16_extractor
               • titled "... SCHEDULE" tables whose header has TAG/MARK/CODE + MAKE/MODEL/MFR/DESCRIPTION
                 -> task3_extractor on a crop of that table
               • titled in-scope schedules with no extractable text (outlined CAD text)
                 -> OCR (tesseract) of the crop + the table's vector grid -> task3_extractor   [Tier-2]
               • submittal "BY OTHERS" tables -> plumbing.py
               Cells holding two tags ("IM-1 / B1") define both tags and are recorded as aliases.
  4 INDEX      every occurrence of every submittal tag in every set: source, discipline, sheet, page, MOD,
               role (SCHEDULE DEFINITION / SUBMITTAL SCHEDULE ROW / REFERENCE / DRAWING CALLOUT).
               Hyphen-less tags (A1, S1, D1) are only counted as callouts when the surrounding text supports it
               (BY OTHERS / the item name), so section bubbles like "S1" or detail "D1" are not confused.
  5 VERIFY     each submittal row against every master that defines the tag (+ aliases, + items that
               reference it): make (spelling tolerant), model (boundary safe), finish, TBD / missing values.
  6 CHECKS     cross-page inconsistency, callout not scheduled, near-miss model labels, mounting conflicts,
               arch↔plumbing coordination, dangling references, undefined tags with candidate matches.
  7 REPORT     QC_Report.xlsx + QC_Report.json
"""
import argparse, contextlib, difflib, io, json, os, re, subprocess, sys
from collections import defaultdict

import pymupdf as fitz
import pdfplumber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plumbing as SUBX
import plumbing16_extractor as P16
import task3_extractor as T3
import cutsheet_check as CS
import text_submittal as TS
from qc_cross_check import (fuzzy_make, model_match, finish_eq, norm_model, norm_text, verify,
                            master_finish, dims, MATERIAL_WORDS, COMMENT_TO_ROLE)

# ───────────────────────── configuration (edit per company standard) ─────────────────────────
TAG_RE      = re.compile(r'^[A-Z]{1,4}-?\d{1,3}[A-Z]?(?:\.\d{1,2})?$')   # WC-1, PF-7.1, A1, FEC1, P8A, TA-9B
TAG_FIND_RE = re.compile(r'(?<![A-Z0-9.-])([A-Z]{1,4}-?\d{1,3}[A-Z]?(?:\.\d{1,2})?)(?![A-Z0-9-]|\.\d)')
SCOPE_RE    = re.compile(r'PLUMBING|FIXTURE|EQUIPMENT|APPLIANCE|SPECIALT|ACCESSOR|TOILET|WATER FILTER|WATER HEATER', re.I)
HDR_TAG     = {"TAG", "MARK", "CODE", "CODE/ARCH", "ARCH.TAG", "SYMBOL", "TYPE", "NO."}
HDR_DESIGN  = re.compile(r'MANUFACTURER|MAKE|MODEL|MFR|DESCRIPTION')
SHEET_RE    = re.compile(r'^(?:\d{0,2}[A-Z]{1,3}-?\d{1,4}(?:\.\d+)*|\d{1,2}\.\d{1,2}|[A-Z]{1,3}\.\d+|[A-Z]{2,3})$')
DEFER_RE    = re.compile(r'\bSEE\b[^.]{0,40}\b(SPEC|SPECS|SPECIFICATION|DRAWINGS?|DWGS?|FS|ARCH|PLUMBING)\b|^SAD\b|\bSAD FOR\b', re.I)
TBD_VALUES  = {"TBD", "TBC", "N/A", "NA", "?", "-", "--"}
F_MAKE, F_MODEL, F_FINISH = ("MANUFACTURER", "MFR", "MAKE"), ("MODEL NO.", "MODEL NUMBER", "MODEL", "PART NUMBER"), ("FINISH",)
F_DESC = ("DESCRIPTION", "ITEM", "COMMENTS")

def similar(a, b, r=0.88):
    a, b = " ".join(norm_text(a)), " ".join(norm_text(b))
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= r

def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)

def pick(rec, keys):
    for k in keys:
        if rec.get(k): return rec[k]
    for k in keys:
        for rk, v in rec.items():
            if k in rk.upper() and v and not isinstance(v, (list, dict)): return v
    return ""

def remarks(rec): return " ".join(str(v) for k, v in rec.items() if re.search(r'REMARK|COMMENT|NOTE', k.upper()) and isinstance(v, str))

def discipline(sheet, default):
    s = re.sub(r'^\d+', '', sheet or "")
    if not re.match(r'[A-Z]', s): return default
    two = {"FP": "FIRE", "FA": "FIRE", "ID": "ARCH", "QF": "FOODSERVICE", "BA": "MECHANICAL"}   # BAS = building automation
    return two.get(s[:2]) or {"P": "PLUMBING", "M": "MECHANICAL", "E": "ELECTRICAL", "F": "FIRE", "S": "STRUCTURAL",
            "T": "TECHNOLOGY", "Q": "FOODSERVICE", "G": "GENERAL", "C": "CIVIL", "L": "LANDSCAPE"}.get(s[:1], "ARCH")

# ───────────────────────── 1. SCAN ─────────────────────────
def sheet_id(page, M):
    sid = _sheet_id(page, M, page.rect.width, page.rect.height)
    if not sid and page.rotation:     # content already drawn rotated: title block is bottom-right in unrotated space
        sid = _sheet_id(page, fitz.Identity, page.mediabox.width, page.mediabox.height)
    return sid

def _sheet_id(page, M, W, H):
    best = None
    for b in page.get_text("dict", flags=0)["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                t = s["text"].strip(); r = fitz.Rect(s["bbox"]) * M
                if r.x0 > 0.8 * W and r.y0 > 0.6 * H and SHEET_RE.match(t) and (any(c.isdigit() for c in t) or len(t) >= 3):
                    if not best or s["size"] > best[0]: best = (s["size"], t)
    return best[1] if best else None

def scan_pdf(paths, label):
    pages = []
    for path in paths:
        doc = fitz.open(path); fshort = os.path.basename(path)[:40]
        first = doc[0].get_text() if doc.page_count else ""
        dm = re.search(r'Submittal Date:.*?(\d{2}/\d{2}/\d{4})', first, re.S)
        sub_date = "/".join(reversed(dm.group(1).split("/"))) if dm else ""          # yyyy/dd/mm sortable enough
        if dm: y, m_, d_ = dm.group(1)[6:], dm.group(1)[:2], dm.group(1)[3:5]; sub_date = f"{y}{m_}{d_}"
        for i, pg in enumerate(doc):
            M = pg.rotation_matrix
            words = [tuple(fitz.Rect(w[:4]) * M) + (w[4],) for w in pg.get_text("words")] if pg.rotation else [w[:5] for w in pg.get_text("words")]
            t = pg.get_text(); sh = sheet_id(pg, M) or f"p{i+1}"
            m = re.search(r'Mod_(\d+)_', t)
            mod = f"MOD {m.group(1)}" if m else ("SECTIONS/DETAILS" if re.search(r'(Sections|Details) Room', t) else "")
            pages.append({"page": len(pages) + 1, "lp": i + 1, "file": fshort, "path": path, "sheet": sh, "words": words,
                          "text": t, "mod": mod if label == "SUBMITTAL" else "", "disc": discipline(sh, label),
                          "w": pg.rect.width, "h": pg.rect.height, "rot": pg.rotation, "sub_date": sub_date, "superseded": False})
        print(f"  [scan] {label:9s} {fshort}: {doc.page_count} pages" + (f" (submittal date {sub_date})" if sub_date else ""))
    return {"label": label, "paths": paths, "pages": pages}

def mark_superseded(sub):
    files_by_mod = defaultdict(set)
    for p in sub["pages"]:
        if p["mod"].startswith("MOD"): files_by_mod[p["mod"]].add((p["sub_date"], p["file"]))
    notes = []
    for mod, fs in files_by_mod.items():
        if len(fs) > 1:
            latest = max(fs)[1]
            for p in sub["pages"]:
                if p["mod"] == mod and p["file"] != latest: p["superseded"] = True
            notes.append(f"{mod}: using {latest}; superseded " + ", ".join(f for _, f in sorted(fs) if f != latest))
    for n in notes: print("  [supersede]", n)
    return notes

def ref(p): return {"file": p["file"], "page": p["lp"], "sheet": p["sheet"], "mod": p["mod"], "disc": p["disc"]}
def where(refs): return "; ".join(sorted({f'{r["sheet"]} [{r["file"][:18]} p{r["page"]}]' for r in refs}))

# ───────────────────────── 2. DISCOVER ─────────────────────────
def lines_of(words):
    return SUBX._build_contiguous_line_tokens([w[:5] for w in words], y_tol=3.0, max_x_gap=25.0)

class ShimPage:
    """Minimal pdfplumber-like page (extract_words + edges) in display coordinates, so task3_extractor can run
    on rotated sheets and on OCR output exactly as it runs on a normal pdfplumber page."""
    def __init__(self, words, edges): self._w, self.edges = words, edges
    def extract_words(self, **kw): return self._w

def disp_paths(fpage):
    M = fpage.rotation_matrix
    return [{"rect": (p["rect"] * M) if fpage.rotation else p["rect"]} for p in fpage.get_drawings() if p.get("rect") is not None]

def edges_in(paths, bbox):
    x0, y0, x1, y1 = bbox; out = []
    for p in paths:
        r = p["rect"]
        if r.x1 < x0 - 2 or r.x0 > x1 + 2 or r.y1 < y0 - 2 or r.y0 > y1 + 2: continue
        if r.height < 2 or r.width < 2:
            out.append({"x0": r.x0, "x1": r.x1, "top": r.y0, "bottom": r.y1, "width": r.width, "height": r.height})
    return out

def ocr_words(fpage, bbox, dpi=300):
    clip = fitz.Rect(bbox); pix = fpage.get_pixmap(dpi=dpi, clip=clip)
    try:
        tsv = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"], input=pix.tobytes("png"),
                             capture_output=True, timeout=180).stdout.decode("utf-8", "ignore")
    except Exception as e:
        print("    [ocr] tesseract unavailable:", e); return []
    s = 72.0 / dpi; out = []
    for row in list(csv_rows(tsv))[1:]:
        if len(row) < 12 or not row[11].strip() or row[10] in ("-1",) or float(row[10] or 0) < 10: continue
        t = ocr_fix(re.sub(r'[\u2014\u2013_~]', '-', row[11].strip()).upper())
        x, y, w, h = (int(row[6]), int(row[7]), int(row[8]), int(row[9]))
        out.append({"text": t, "x0": clip.x0 + x * s, "x1": clip.x0 + (x + w) * s, "top": clip.y0 + y * s, "bottom": clip.y0 + (y + h) * s})
    return out

def ocr_fix(t):
    """Typical OCR confusions inside tag-like tokens: [E1] -> E1, 'ET' -> E1, 'IM@-1' -> IM-1, 'DL' -> D1."""
    t = t.strip("[]|{}()!")
    m = re.match(r'^([A-Z@]{1,4}?)(-?)([0-9ILT|!]{1,3})$', t)
    if m and (m.group(2) or len(m.group(1)) <= 2) and (m.group(2) or re.search(r'[0-9]', m.group(3)) or len(m.group(1)) == 1):
        digits = re.sub(r'[ILT|!]', '1', m.group(3))
        if digits.isdigit(): return m.group(1).replace("@", "") + m.group(2) + digits
    return t

def csv_rows(tsv):
    for line in tsv.splitlines(): yield line.split("\t")

def discover_schedules(doc):
    found = []; fdocs = {}
    for p in doc["pages"]:
        words = p["words"]; up = {w[4].upper() for w in words}
        if not ({"SCHEDULE", "TAG", "MARK", "CODE"} & up or any("SCHEDULE" in u for u in up)): continue
        lines = lines_of(words)
        # nested fixture schedule (P501 style)
        for tw in [w for w in words if w[4] == "TAG"]:
            band = {w[4].upper() for w in words if abs(w[1] - tw[1]) < 25 and w[0] >= tw[0] - 5}
            if "FIXTURE" in band and ({"MANUFACTURER", "BASIS"} & band) and not any(
                    l["text"].upper().endswith("SCHEDULE") and abs(l["y0"] - tw[1]) < 60 and l["x0"] - 50 < tw[0] < l["x1"] + 50 for l in lines):
                if not p["rot"]: found.append({"kind": "fixture", "page": p, "title": "PLUMBING FIXTURES"}); break
        titles = [l for l in lines if re.search(r'SCHEDULE\b', l["text"].upper()) and len(l["text"].split()) <= 8
                  and not re.search(r'\b(SEE|REFER|PER|AS|WITH)\b', l["text"].upper())]
        paths = None
        for t in titles:
            if paths is None:
                key = p["path"]; fdocs.setdefault(key, fitz.open(key)); paths = disp_paths(fdocs[key][p["lp"] - 1])
            geo = SUBX._table_bounds_from_title(t, paths)
            gx0, gx1 = (geo["TX0"] - 5, geo["TX1"] + 5) if geo and geo["TX1"] - geo["TX0"] > (t["x1"] - t["x0"]) else (t["x0"] - 1500, t["x1"] + 2500)
            below = [l for l in lines if t["y0"] + 5 < l["y0"] < t["y1"] + 70 and l["x0"] < t["x1"] and l["x1"] > t["x0"] - 50]
            mode = None
            if below:
                # header row = first row under the title that carries a tag keyword (skips note rows)
                kw_rows = [l["y0"] for l in lines if t["y0"] + 5 < l["y0"] < t["y1"] + 90 and gx0 <= l["x0"] and l["x1"] <= gx1
                           and HDR_TAG & set(l["text"].upper().split())]
                hy = min(kw_rows) - 10 if kw_rows else min(l["y0"] for l in below)
                # header may span 2-3 text rows (e.g. "MINIMUM BRANCH CONNECTION" above "SAN V CW HW")
                hdr = [l for l in lines if hy - 2 < l["y0"] < hy + 24 and gx0 <= l["x0"] and l["x1"] <= gx1]   # inside the table border
                htxt = " ".join(l["text"].upper() for l in hdr)
                if (HDR_TAG & set(htxt.replace("/", " / ").split() + htxt.split())) and (HDR_DESIGN.search(htxt) or SCOPE_RE.search(t["text"])): mode = "text"
            elif SCOPE_RE.search(t["text"]):
                mode = "ocr"; hdr = []
            if not mode: continue
            x0, x1 = (geo["TX0"], geo["TX1"]) if geo else (t["x0"], max([l["x1"] for l in hdr] or [t["x1"]]))
            if hdr:
                x0 = min(x0, t["x0"], min(l["x0"] for l in hdr)); x1 = max(x1, max(l["x1"] for l in hdr) + 20)
            x1 = min(p["w"], x1)
            nxt = [o["y0"] for o in titles if o["y0"] > t["y1"] + 5 and o["x0"] < x1 and o["x1"] > x0]
            y1 = min(nxt) - 2 if nxt else p["h"]
            if mode == "ocr" and geo: y1 = min(y1, geo["y_bot"] + 2)
            found.append({"kind": mode, "page": p, "title": t["text"].strip(), "paths": paths,
                          "bbox": (max(0, x0 - 15), max(0, t["y0"] - 5), min(p["w"], x1 + 15), y1)})
    return found

def tags_in(cell):
    cell = re.sub(r'[—–]', '-', cell or "").upper()
    return [t for t in TAG_FIND_RE.findall(cell) if TAG_RE.match(t)]

def build_masters(doc, workdir):
    defs = defaultdict(list); used = []; fdocs = {}
    for s in discover_schedules(doc):
        p = s["page"]; base = {"source": p["disc"], "page": p["lp"], "file": p["file"], "sheet": p["sheet"], "ref": ref(p)}
        if s["kind"] == "fixture":
            out = os.path.join(workdir, f'{p["file"][:20]}_{p["sheet"]}_fixtures.json'.replace("/", "_"))
            quiet(P16.extract_table, p["path"], out, f'{p["sheet"]} PLUMBING FIXTURES', p["lp"] - 1)
            n = 0
            for it in json.load(open(out))[f'{p["sheet"]} PLUMBING FIXTURES']["GENERAL"]:
                for tag in tags_in(it["TAG"])[:1]:
                    defs[tag].append({**base, "schedule": s["title"], "section": "", "kind": "nested", "record": it, "aliases": []}); n += 1
            used.append({**s, "rows": n}); continue
        if not SCOPE_RE.search(s["title"]): continue
        key = p["path"]; fdocs.setdefault(key, fitz.open(key)); fpage = fdocs[key][p["lp"] - 1]
        x0, y0, x1, y1 = s["bbox"]
        if s["kind"] == "ocr":
            words = ocr_words(fpage, s["bbox"])
            # snap OCR words to the table's horizontal grid rows (OCR baselines jitter by a few px)
            hy = sorted({round(e["top"]) for e in edges_in(s["paths"], s["bbox"]) if e["height"] < 2 and e["width"] > 30})
            for w in words:
                above = [y for y in hy if y <= (w["top"] + w["bottom"]) / 2]
                if above: w["top"] = above[-1] + 2; w["bottom"] = w["top"] + 8
        else:
            words = [{"text": w[4], "x0": w[0], "x1": w[2], "top": w[1], "bottom": w[3]} for w in p["words"]
                     if x0 <= w[0] <= x1 and y0 <= w[1] <= y1]
        res = quiet(T3.process_page, ShimPage(words, edges_in(s["paths"], s["bbox"])), [s["title"]])
        n = 0
        for sched, secs in res.items():
            for sec, items in secs.items():
                for it in items:
                    tagcell = next(iter(it.values()), "")
                    if "NOT USED" in " ".join(map(str, it.values())).upper(): continue
                    tg = tags_in(tagcell)
                    xr = [x for k, v in list(it.items())[1:] if "TAG" in k.upper() and isinstance(v, str) for x in tags_in(v)]
                    for tag in tg:
                        defs[tag].append({**base, "schedule": sched, "section": sec, "kind": "flat", "record": it,
                                          "aliases": [a for a in tg if a != tag], "xrefs": xr, "ocr": s["kind"] == "ocr"}); n += 1
        if n: used.append({**s, "rows": n})
    for s in used:
        p = s["page"]
        print(f'  [master] {p["disc"]:10s} {p["sheet"]:>8s} p{p["lp"]:<4d} {s["kind"]:7s} {s["rows"]:3d} rows  {s["title"]}')
    return defs, [{"source": s["page"]["disc"], "sheet": s["page"]["sheet"], "page": s["page"]["lp"], "file": s["page"]["file"],
                   "kind": s["kind"], "title": s["title"], "rows": s["rows"]} for s in used]

def extract_submittal(sub):
    rows, boxes = [], []; fdocs = {}
    for ts in sub.get("txt", []):                      # text-mode submittals
        for r in TS.extract_rows(ts):
            raw = r["tag_cell"]; tl = tags_in(raw) or ([raw] if re.fullmatch(r'[A-Z]{2,4}|\d{1,3}[A-Z]{1,2}', raw) else [])
            p = next(x for x in sub["pages"] if x is not None and x.get("textmode") and x["file"] == r["file"] and x["lp"] == r["lp"])
            boxes.append((p["page"], r["type"], [-1, r["line"] * 10.0 - 2, 1e6, r["line"] * 10.0 + 9]))
            for tag in tl:
                rows.append({"tag": tag, "raw_tag": raw, "page": p["page"], "lp": p["lp"], "file": p["file"], "sheet": p["sheet"], "mod": p["mod"],
                             "superseded": p["superseded"], "schedule": r["schedule"], "type": r["type"], "make": r["make"], "model": r["model"],
                             "finish": r["finish"], "comments": r["comments"]})
    for p in sub["pages"]:
        if p.get("textmode"): continue
        fdocs.setdefault(p["path"], fitz.open(p["path"]))
        res = SUBX.extract_all_simple_schedules_for_page(fdocs[p["path"]][p["lp"] - 1])
        for stype, t in res.items():
            if not t: continue
            boxes.append((p["page"], stype, t["table_bbox"]))
            tcol = next((h for h in t["headers"] if "TAG" in h.upper() or h.upper() in ("MARK", "CODE")), t["headers"][0])
            for r in t["rows"]:
                raw = r.get(tcol, "")
                if not raw or "TAG" in raw.upper(): continue
                tl = tags_in(raw)
                if not tl and re.fullmatch(r'[A-Z]{2,4}', raw.strip()) and raw.strip() not in ("TAG", "MARK", "NO", "TBD", "NA"):
                    tl = [raw.strip()]                                 # digit-less tags in a TAG column (SD, MR, GB)
                for tag in tl:
                    rows.append({"tag": tag, "raw_tag": raw, "page": p["page"], "lp": p["lp"], "file": p["file"], "sheet": p["sheet"],
                                 "mod": p["mod"], "superseded": p["superseded"], "schedule": t["title"], "type": stype,
                                 "make": re.sub(r'\s*\(?\bTYP(?:ICAL|\.)?\)?$', '', pick(r, ("MAKE", "MANUFACTURER", "MFR"))), "model": pick(r, ("MODEL",)),
                                 "finish": pick(r, ("FINISH",)), "comments": pick(r, ("COMMENTS", "DESCRIPTION", "REMARKS"))})
    live = [r for r in rows if not r["superseded"]]
    print(f"  [submittal] {len(live)} schedule rows on {len({r['page'] for r in live})} pages ({len(rows)-len(live)} superseded)")
    return rows, boxes

# ───────────────────────── 3. INDEX ─────────────────────────
def index_tags(doc, universe, def_pages, masters, sched_boxes=None):
    occ = []
    kw = {t: set(w for d in masters.get(t, []) for w in norm_text(pick(d["record"], F_DESC) if d["kind"] == "flat" else d["record"].get("FIXTURE", ""))
                 if len(w) > 3) | {"OTHERS"} for t in universe}
    for p in doc["pages"]:
        ws = p["words"]
        for w in ws:
            raw = w[4].strip("()[]{},;:*\"'|").upper()
            parts = [x for x in re.split(r'[/&]', raw) if x] if "/" in raw or "&" in raw else [raw]
            for tok in parts:
              if tok not in universe: continue
              ctx = " ".join(x[4] for x in sorted([x for x in ws if abs(x[1] - w[1]) < 3 and -150 < x[0] - w[0] < 260], key=lambda x: x[0]))
              role = "DRAWING CALLOUT"
              if sched_boxes is not None and any(pp == p["page"] and b[0] - 5 <= w[0] <= b[2] + 5 and b[1] - 5 <= w[1] <= b[3] + 5 for pp, _, b in sched_boxes):
                  role = "SUBMITTAL SCHEDULE ROW"
              elif sched_boxes is None and (tok, p["file"], p["lp"]) in def_pages:
                  role = "SCHEDULE DEFINITION" if not re.search(r'\bSEE\b|\bREFER\b', ctx.upper()) else "REFERENCE"
              if role == "DRAWING CALLOUT" and re.search(r'\bSEE\b|\bREFER\b|SHEET', ctx.upper()): role = "REFERENCE"
              if role in ("DRAWING CALLOUT", "REFERENCE") and "-" not in tok:
                  # hyphen-less tags (A1, S1, D1) collide with section/detail bubbles: need supporting words nearby
                  if not (set(norm_text(ctx)) & kw.get(tok, {"OTHERS"})): continue
              if p.get("superseded"): role += " (SUPERSEDED)"
              occ.append({"tag": tok, "source": doc["label"] if doc["label"] == "SUBMITTAL" else p["disc"], "file": p["file"],
                          "page": p["lp"], "gpage": p["page"], "sheet": p["sheet"], "mod": p["mod"], "role": role, "context": ctx[:160]})
    return list({(o["tag"], o["file"], o["page"], o["role"], o["context"]): o for o in occ}.values())

# ───────────────────────── 4. VERIFY ─────────────────────────
def strip_model(m, make):
    m = re.sub(r'\(.*?\)|OR SIMILAR|OR EQUAL|OR APPROVED EQUAL', '', m or "", flags=re.I).strip()
    if make and m.upper().startswith(make.split()[0].upper()): m = m[len(make.split()[0]):].strip()
    return m

def check_row(row, d):
    out = []; rec = d["record"]
    for f in ("make", "model", "finish"):
        if not row[f].strip(): out.append((f, "MISSING IN SUBMITTAL", "", "", ""))
    if d["kind"] == "nested":
        want = next((r for k, r in COMMENT_TO_ROLE.items() if k in row["comments"].upper()), None)
        comps = rec.get("COMPONENTS", [])
        cands = [c for c in comps if c["role"] == want] or comps
        if not cands: return out + [("component", "NO DATA", row["comments"], "", "")]
        c = min(cands, key=lambda c: (not fuzzy_make(row["make"], c["manufacturer"])) + (not model_match(row["model"], c["model"] or c["manufacturer"])))
        res = verify(row["tag"], row, c)
        out.append(("make", "MATCH" if fuzzy_make(row["make"], c["manufacturer"]) else "MISMATCH", row["make"], c["manufacturer"], c["role"]))
        md_ok = model_match(row["model"], c["model"]) or model_match(row["model"], c["manufacturer"])
        out.append(("model", "MATCH" if md_ok else "MISMATCH", row["model"], c["model"], c["role"] + ("" if not res["is_discrepancy"] else " | " + res["reasoning"])))
        mf = master_finish(c)
        if row["finish"] and mf and not mf.startswith("WHITE ("):
            ok = finish_eq(row["finish"], mf) or (mf in row["finish"].upper())
            note = "model suffix CP = polished chrome" if norm_model(c["model"]).endswith("CP") and not ok else ""
            out.append(("finish", "MATCH" if ok else "MISMATCH", row["finish"], mf, c["role"] + (" | " + note if note else "")))
        return out
    mk, md, fn = pick(rec, F_MAKE), pick(rec, F_MODEL), pick(rec, F_FINISH)
    if not (mk or md) and row["model"].upper() not in TBD_VALUES and remarks(rec):
        txt = " ".join(str(v) for v in rec.values() if isinstance(v, str))
        if DEFER_RE.search(remarks(rec)):
            return out + [("model", "DEFERRED", row["model"], remarks(rec)[:120], "master defers the spec to another document")]
        found = model_in_text(row["model"], txt)
        out.append(("model", "MATCH" if found else "MISMATCH", row["model"], remarks(rec)[:120],
                    "model found in master REMARKS" if found else "model not found in master REMARKS"))
        if row["make"].upper() not in TBD_VALUES:
            out.append(("make", "MATCH" if row["make"].split()[0].upper() in txt.upper() else "MISMATCH", row["make"], "(in REMARKS)", ""))
        return out
    if not (mk or md or fn):
        desc = pick(rec, F_DESC)
        ok = bool(set(norm_text(desc)) & set(norm_text(row["comments"]))) or not desc
        return out + [("description", "MATCH" if ok else "CHECK", row["comments"], desc,
                       f"master lists the item only (no make/model columns){' - ' + remarks(rec)[:80] if remarks(rec) else ''}")]
    if row["make"].upper() not in TBD_VALUES and mk:
        mk_ok = fuzzy_make(row["make"], mk)
        spelled = mk_ok and row["make"] and row["make"].split()[0].upper() not in mk.upper()
        out.append(("make", "MISMATCH" if not mk_ok else ("SPELLING" if spelled else "MATCH"), row["make"], mk, ""))
    if row["model"].upper() not in TBD_VALUES:
        if re.search(r'SEE PLUMBING|SEE SPEC|BY OTHERS|^SAD\b', md or "", re.I) or not md:
            out.append(("model", "DEFERRED", row["model"], md, "master defers model to another document"))
        else:
            out.append(("model", "MATCH" if model_match(row["model"], strip_model(md, row["make"])) else "MISMATCH", row["model"], md, ""))
    if fn and row["finish"].upper() not in TBD_VALUES and not (set(norm_text(fn)) & MATERIAL_WORDS):
        st = "MATCH" if finish_eq(row["finish"], fn) else ("SPELLING" if similar(row["finish"], fn) else "MISMATCH")
        out.append(("finish", st, row["finish"], fn, "typo" if st == "SPELLING" else ""))
    return out

def linked_items(tag, masters):
    """Items reached through 'TAG ON xx DRAWINGS' style columns (e.g. P0.02 KS-2 -> FS items B07, C01)."""
    out = []
    for d in masters.get(tag, []):
        for x in d.get("xrefs", []):
            for e in masters.get(x, [])[:1]:
                out.append(f'{x} {pick(e["record"], F_DESC)}' + (f' - {remarks(e["record"])}' if remarks(e["record"]) else "") + f' ({e["source"]} {e["sheet"]})')
    return sorted(set(out))

def model_in_text(model, text):
    n = norm_model(model)
    if len(n) < 4: return False
    toks = [norm_model(t) for t in re.split(r'[\s,;]+', (text or "").upper()) if t]
    return any(model_match(n, t) and len(t) >= 4 for t in toks) or n in norm_model(text)

def all_models(masters):
    """tag -> list of (model, source sheet) across every master, incl. models mentioned in REMARKS."""
    out = defaultdict(list)
    for t, ds in masters.items():
        for d in ds:
            rec = d["record"]
            if d["kind"] == "nested":
                ms = [c["model"] for c in rec.get("COMPONENTS", []) if c.get("model")]
            else:
                ms = [pick(rec, F_MODEL)] + re.findall(r'\b[A-Z]{1,5}-?\d{2,}[A-Z0-9-]*\b', remarks(rec).upper())
            for m in ms:
                if m and len(norm_model(m)) >= 5: out[t].append((m, f'{d["source"]} {d["sheet"]}'))
    return out

def references_to(tag, masters):
    refs = []
    for t, defs in masters.items():
        for d in defs:
            if d["kind"] == "flat" and re.search(r'\bSEE\b|\bREFER\b', remarks(d["record"]).upper()) and \
               re.search(r'(?<![\w.-])' + re.escape(tag) + r'(?![\w.]|-\d)', remarks(d["record"])):
                refs.append(d)
    return refs

# ───────────────────────── 5. EXTRA CHECKS ─────────────────────────
def extra_checks(sub, rows, sub_occ, masters, findings):
    pg = {p["page"]: p for p in sub["pages"]}
    # cross-page consistency
    g = defaultdict(lambda: defaultdict(list))
    for r in rows: g[(r["tag"], r["comments"].upper())][(r["make"], norm_model(r["model"]), r["finish"].upper(), r["model"])].append(r["page"])
    for (tag, item), var in g.items():
        if len({k[:3] for k in var}) > 1:
            ks = list(var)   # spelling-only if the model numbers are identical and make/finish differ by a typo
            spelling = len({k[1] for k in ks}) == 1 and all(similar(a[0] + " " + a[2], b[0] + " " + b[2], 0.9) for a in ks for b in ks)
            findings.append({"severity": "LOW" if spelling else "HIGH", "check": "Cross-page inconsistency" + (" (spelling)" if spelling else ""), "tag": tag,
                "detail": f"{item}: " + " | ".join(f"{k[0]} {k[3]} {k[2]} ({', '.join(sorted({pg[x]['sheet'] for x in v}))})" for k, v in var.items()),
                "refs": [ref(pg[x]) for v in var.values() for x in v]})
    # callout not scheduled in its MOD
    sched_by_mod = defaultdict(set)
    for r in rows: sched_by_mod[r["mod"]].add(r["tag"])
    co = defaultdict(set)
    for o in sub_occ:
        if o["role"] == "DRAWING CALLOUT" and o["mod"].startswith("MOD"): co[(o["tag"], o["mod"])].add(o["gpage"])
    for (tag, mod), pgs in co.items():
        if tag not in sched_by_mod[mod]:
            w = sorted({f'{d["source"]} {d["sheet"]}' for d in masters.get(tag, [])})
            findings.append({"severity": "MEDIUM", "check": "Callout not scheduled", "tag": tag,
                "detail": f"{tag} is called out on {mod} drawings but has no row in that MOD's plumbing/equipment schedule. Defined in: {', '.join(w) or 'NO SOURCE'}",
                "refs": [ref(pg[x]) for x in pgs]})
    # near-miss model labels
    mm = {}
    for tag, defs in masters.items():
        for d in defs:
            rec = d["record"]
            ms = [c["model"] for c in rec.get("COMPONENTS", []) if c.get("model")] if d["kind"] == "nested" else [pick(rec, F_MODEL)]
            for m in ms:
                n = norm_model(m)
                if len(n) >= 6: mm[n] = (tag, m, d["sheet"])
    sched_models = {norm_model(r["model"]) for r in rows}; seen = set()
    for p in sub["pages"]:
        if p["superseded"]: continue
        txt = re.sub(r'(?<=[\d-])\s*\n\s*(?=[\d-])', '', p["text"].upper())
        for tok in {w.strip("()[],;:.\"'") for w in txt.split()}:
            if not re.match(r'^[A-Z]{1,4}-?\d{3,}[-A-Z0-9.]*$', tok): continue
            n = norm_model(tok)
            if n in mm or n in sched_models or len(n) < 6: continue
            pre = re.match(r'[A-Z]*', n).group(0)
            close = [c for c in mm if abs(len(c) - len(n)) <= 1 and re.match(r'[A-Z]*', c).group(0) == pre
                     and ((len(os.path.commonprefix([c, n])) >= max(3, len(n) // 2) and difflib.SequenceMatcher(None, c, n).ratio() >= 0.6)
                          or difflib.SequenceMatcher(None, c, n).ratio() >= 0.85)]
            if close and (tok, p["page"]) not in seen:
                seen.add((tok, p["page"])); t, m, sh = mm[close[0]]
                findings.append({"severity": "HIGH", "check": "Near-miss model on drawing label", "tag": t,
                    "detail": f"Label '{tok}' is not a scheduled model; closest is {t} '{m}' ({sh}). Likely typo.", "refs": [ref(p)]})
    # mounting conflicts
    for p in sub["pages"]:
        if p["superseded"]: continue
        T = p["text"].upper()
        note_mt = "DROP-IN" if re.search(r'DROP-IN\s+SINK', T) else ("UNDERMOUNT" if re.search(r'UNDER-?(MOUNT|COUNTER)\s+SINK', T) else "")
        if not note_mt: continue
        for tag in {o["tag"] for o in sub_occ if o["gpage"] == p["page"]}:
            for d in masters.get(tag, []):
                desc = (" ".join(c["description"] for c in d["record"].get("COMPONENTS", []) if c["role"] == "FIXTURE")
                        if d["kind"] == "nested" else pick(d["record"], ("DESCRIPTION",))).upper()
                mt = "UNDERMOUNT" if re.search(r'UNDER\s?-?(MOUNT|COUNTER)', desc) else ("DROP-IN" if re.search(r'DROP.IN', desc) else "")
                if mt and mt != note_mt:
                    findings.append({"severity": "HIGH", "check": "Mounting type conflict", "tag": tag,
                        "detail": f"Submittal note assumes {note_mt} sink; {d['source']} {d['sheet']} specifies {mt}.", "refs": [ref(p)]})

def coordination_checks(masters, findings):
    plumb = {t: [d for d in ds if d["kind"] == "nested"] for t, ds in masters.items()}
    for t, ds in masters.items():
        for d in ds:
            if d["kind"] != "flat": continue
            rem = remarks(d["record"])
            if not re.search(r'\bSEE\b|\bREFER\b', rem, re.I): continue
            for rt in re.findall(r'\b([A-Z]{1,4}-\d{1,3})\b', rem):
                if rt == t: continue
                tgt = plumb.get(rt)
                if not tgt:
                    if not masters.get(rt):
                        findings.append({"severity": "MEDIUM", "check": "Dangling reference", "tag": t,
                            "detail": f"{d['source']} {d['sheet']} {t} refers to {rt}, which no source defines.", "refs": [d["ref"]]})
                    continue
                p = tgt[0]; rec = p["record"]; item = pick(d["record"], ("ITEM", "DESCRIPTION")).upper()
                if "FAUCET" in item or "VALVE" in item: continue
                fdesc = (" ".join(c["description"] for c in rec["COMPONENTS"] if c["role"] == "FIXTURE") + " " + rec["FIXTURE"]).upper()
                adesc = pick(d["record"], ("DESCRIPTION",)).upper(); probs = []
                am = "UNDERMOUNT" if re.search(r'UNDER\s?-?MOUNT|UNDERCOUNTER', adesc) else ("DROP-IN" if "DROP" in adesc else "")
                pm = "UNDERMOUNT" if re.search(r'UNDER\s?-?MOUNT|UNDERCOUNTER', fdesc) else ("DROP-IN" if "DROP IN" in fdesc else "")
                if am and pm and am != pm: probs.append(f"mounting {am} vs {pm}")
                a3, p3 = dims(adesc), dims(fdesc)
                if len(a3) == 3 and len(p3) == 3 and any(abs(x - y) > 1.5 for x, y in zip(a3, p3)): probs.append(f"size ~{a3} vs {p3}")
                if "ACCESSIBLE" in item and "ACCESSIBLE" not in rec["FIXTURE"].upper(): probs.append(f"{t} is ACCESSIBLE but {rt} is '{rec['FIXTURE']}'")
                if probs:
                    findings.append({"severity": "MEDIUM", "check": "Arch vs Plumbing coordination", "tag": rt,
                        "detail": f"{d['source']} {d['sheet']} {t} ({pick(d['record'], ('ITEM',))}) -> {rt} on {p['source']} {p['sheet']}: " + "; ".join(probs),
                        "refs": [d["ref"]]})

def candidates_for(row, masters):
    """For an undefined tag, suggest master items with the same kind of item (e.g. SINK -> SK-1, SK-2 on 8P1.1)."""
    words = {w for w in norm_text(row["comments"]) if len(w) > 3}
    c = set()
    for t, ds in masters.items():
        for d in ds:
            desc = pick(d["record"], F_DESC) if d["kind"] == "flat" else d["record"].get("FIXTURE", "")
            if words and words <= set(norm_text(desc)): c.add(f'{t} ({d["source"]} {d["sheet"]}: {desc[:30]})')
    return sorted(c)

# ───────────────────────── 6. MAIN ─────────────────────────
CLASSIFICATION = {}

def run(submittals, plumbing_pdfs, arch_pdfs, set_pdfs, out, cutsheet_pdfs=()):
    os.makedirs(out, exist_ok=True); work = os.path.join(out, "_work"); os.makedirs(work, exist_ok=True)
    print("[1] Scanning")
    txt_subs = [x for x in submittals if x.lower().endswith(".txt")]
    sub = scan_pdf([x for x in submittals if not x.lower().endswith(".txt")], "SUBMITTAL") if len(txt_subs) < len(submittals) else {"label": "SUBMITTAL", "paths": [], "pages": []}
    for t in txt_subs:
        ts = TS.scan_txt(t)
        for p in ts["pages"]: p["page"] = len(sub["pages"]) + 1; sub["pages"].append(p)
        sub.setdefault("txt", []).append(ts)
    mdocs = [scan_pdf([p], "PLUMBING") for p in plumbing_pdfs] + [scan_pdf([p], "ARCH") for p in arch_pdfs] + [scan_pdf([p], "SET") for p in set_pdfs]
    supersede_notes = mark_superseded(sub)
    print("[2] Discovering & extracting schedules")
    masters, used = defaultdict(list), []
    for d in mdocs:
        m, u = build_masters(d, work)
        for k, v in m.items(): masters[k].extend(v)
        used += u
    all_rows, boxes = extract_submittal(sub)
    rows = [r for r in all_rows if not r["superseded"]]

    print("[3] Indexing tag locations")
    universe = set(masters) | {r["tag"] for r in all_rows}
    occ = index_tags(sub, universe, set(), masters, boxes)
    sub_tags = {o["tag"] for o in occ if "SUPERSEDED" not in o["role"]} | {r["tag"] for r in rows}
    for d in mdocs:
        dp = {(t, x["file"], x["page"]) for t, ds in masters.items() for x in ds}
        occ += index_tags(d, sub_tags, dp, masters)
    have = {(o["tag"], o["file"], o["page"]) for o in occ if o["role"].startswith("SCHEDULE DEFINITION")}
    for t in sub_tags:                     # definitions read by OCR have no text layer -> add them from the masters
        for d in masters.get(t, []):
            if (t, d["file"], d["page"]) not in have:
                occ.append({"tag": t, "source": d["source"], "file": d["file"], "page": d["page"], "gpage": None, "sheet": d["sheet"],
                            "mod": "", "role": "SCHEDULE DEFINITION" + (" (OCR)" if d.get("ocr") else ""),
                            "context": " | ".join(str(v) for v in d["record"].values() if v and isinstance(v, str))[:160]})
                have.add((t, d["file"], d["page"]))
    print(f"    {len(occ)} occurrences of {len(sub_tags)} submittal tags")

    print("[4] Cross-verifying")
    pg = {p["page"]: p for p in sub["pages"]}
    cross, findings = [], []
    for r in rows:
        defs = masters.get(r["tag"], [])
        if not defs and mdocs:
            cand = candidates_for(r, masters)
            findings.append({"severity": "HIGH", "check": "Not defined in any source", "tag": r["tag"],
                "detail": f"{r['comments']} ({r['make']} {r['model']}) is not in any plumbing/arch schedule." +
                          (f" Possible equivalents: {'; '.join(cand)}" if cand else ""), "refs": [ref(pg[r["page"]])]})

        for d in defs:
            for f, st, sv, mv, note in check_row(r, d):
                if st == "DEFERRED" and d.get("xrefs"): note += " -> linked: " + "; ".join(linked_items(r["tag"], masters))
                cross.append({"tag": r["tag"], "item": r["comments"], "file": r["file"], "submittal_page": r["lp"], "submittal_sheet": r["sheet"],
                              "mod": r["mod"], "field": f, "status": st, "submittal_value": sv, "master_value": mv,
                              "master_source": f'{d["source"]} {d["sheet"]}' + (f' (as {"/".join([r["tag"]] + d["aliases"])})' if d.get("aliases") else ""),
                              "master_schedule": d["schedule"] + (" [OCR]" if d.get("ocr") else ""), "note": note, "_g": r["page"]})
        for d in references_to(r["tag"], masters):
            item = pick(d["record"], ("ITEM", "DESCRIPTION")).upper()
            kind = "FAUCET" if "FAUCET" in item else ("SINK" if re.search(r'SINK|BASIN|LAVATORY', item) else "")
            fn = pick(d["record"], F_FINISH)
            if kind and kind in r["comments"].upper() and fn and not (set(norm_text(fn)) & MATERIAL_WORDS):
                cross.append({"tag": r["tag"], "item": r["comments"], "file": r["file"], "submittal_page": r["lp"], "submittal_sheet": r["sheet"],
                              "mod": r["mod"], "field": "finish", "status": "MATCH" if finish_eq(r["finish"], fn) else "MISMATCH",
                              "submittal_value": r["finish"], "master_value": fn,
                              "master_source": f'{d["source"]} {d["sheet"]} ({next(iter(d["record"].values()))} refers to {r["tag"]})',
                              "master_schedule": d["schedule"], "note": pick(d["record"], ("ITEM",)), "_g": r["page"]})
    # manufacturer cut sheets / spec pages / templates
    cuts = [CS.parse_cutsheet(p) for p in cutsheet_pdfs]
    if cuts:
        print(f"  [cutsheet] {len(cuts)} sheet(s): " + ", ".join(f'{c["file"][:34]} ({c["type"]}, tag {c["tag_hint"] or "-"})' for c in cuts))
        cf, cc = CS.check(sub, rows, cuts, ref); findings += cf; cross += cc
        findings += CS.unused_sheets(rows, cuts)
    # open Architect Response Form questions that concern plumbing / the scheduled tags
    for it in TS.arf_items(sub["pages"], sorted({r["tag"] for r in rows})):
        refs_s = re.findall(r'\(([A-Z]{0,3}\d+(?:\.\d+)?[A-Z]?)\)', it["mod"])
        mt = re.match(r'MOD (\d+)', it["mod"])
        kws = [k for k in ("SINK", "FAUCET", "LAV", "LAVATORY", "REFRIGERATOR", "MICROWAVE", "DISHWASHER", "ICE MAKER", "DISPENSER", "WATER") if re.search(rf'\b{k}\b', it["text"])]
        named = {r["tag"] for r in rows if re.search(rf'(?<![A-Z0-9-]){re.escape(r["tag"])}(?![A-Z0-9])', it["text"])}
        fits = lambda r: any(re.search(rf'\b{k}\b', r["comments"]) for k in kws)
        tg = set(named) | {r["tag"] for r in rows if mt and r["mod"] == f"MOD {mt.group(1)}" and fits(r)}
        if not tg and refs_s:
            tg = {r["tag"] for r in rows if fits(r) for pp in sub["pages"] if pp["sheet"] in refs_s
                  and re.search(rf'\b{re.escape(r["tag"])}\b', pp["text"])}
        tg = sorted(tg)
        findings.append({"severity": "HIGH" if re.search(r'CONFLICT|OUT OF ADA|NOT ADA|MODEL NUMBER|DOES NOT (?:FIT|MATCH)|MISSING', it["text"]) else "MEDIUM",
                         "check": "Open ARF question (architect response required)", "tag": ", ".join(tg) or "-",
                         "detail": f'{it["mod"]}: {it["text"]}' + (f" [applies to {', '.join(tg)}: " + "; ".join(sorted({f'{r["make"]} {r["model"]}' for r in rows if r["tag"] in tg and (fits(r) or r["tag"] in named)})) + "]" if tg else ""),
                         "refs": [ref(it["page"])] + [ref(pp) for pp in sub["pages"] if pp["sheet"] in refs_s]})
    # TBD / not-yet-selected values: one finding per tag + item
    tbd = defaultdict(lambda: [set(), []])
    for r in rows:
        f = [x for x in ("make", "model", "finish") if r[x].strip().upper() in TBD_VALUES]
        if f: tbd[(r["raw_tag"], r["comments"])][0].update(f); tbd[(r["raw_tag"], r["comments"])][1].append(r)
    for (rt, item), (fields, rs) in tbd.items():
        defd = [d for t in tags_in(rt) for d in masters.get(t, [])]
        mm = sorted({f'{m} ({src})' for t in tags_in(rt) for m, src in all_models(masters).get(t, [])})
        findings.append({"severity": "HIGH" if {"make", "model"} & fields else "MEDIUM", "check": "TBD in submittal", "tag": rs[0]["tag"],
            "detail": f"{item} ({rt}): {', '.join(sorted(fields))} = TBD." +
                      (f" Design documents specify: {'; '.join(mm)}." if mm else (" No design documents were provided for this project." if not mdocs else " No design document defines it." if not defd else " Design documents give no make/model.")),
            "refs": [ref(pg[r["page"]]) for r in rs]})
    # dual-tag rows (e.g. LV-1/P3): do the arch and plumbing items the tags point to agree with each other?
    am = all_models(masters); seen2 = set()
    for r in rows:
        tg = tags_in(r["raw_tag"])
        if len(tg) < 2 or r["model"].upper() in TBD_VALUES or (r["raw_tag"], norm_model(r["model"])) in seen2: continue
        per = {}
        for t in tg:
            ms = am.get(t, [])
            if ms: per[t] = (any(model_match(r["model"], m) for m, _ in ms), ms)
        neither = len(per) >= 2 and not any(ok for ok, _ in per.values())
        if len(per) >= 2 and (len({ok for ok, _ in per.values()}) == 2 or neither):
            seen2.add((r["raw_tag"], norm_model(r["model"])))
            det = "; ".join(f'{t} on {ms[0][1]} = {", ".join(sorted({m for m, _ in ms}))[:90]}' + (" (matches)" if ok else "") for t, (ok, ms) in per.items())
            findings.append({"severity": "HIGH", "check": "Arch vs Plumbing disagree (dual tag)", "tag": r["tag"],
                "detail": f"{r['comments']} '{r['make']} {r['model']}' tagged {r['raw_tag']}: {det}. " +
                          ("Submittal matches NEITHER design document, and they also differ from each other." if neither else "Design documents conflict - confirm which governs."),
                "refs": [ref(pg[x["page"]]) for x in rows if x["raw_tag"] == r["raw_tag"] and norm_model(x["model"]) == norm_model(r["model"])]})
    grp = defaultdict(list)
    for c in cross:
        if c["status"] in ("MISMATCH", "SPELLING", "MISSING IN SUBMITTAL", "TBD IN SUBMITTAL", "CHECK") and not c["master_source"].startswith("CUT SHEET"):
            k = norm_model(c["submittal_value"]) if c["field"] == "model" else c["submittal_value"]
            grp[(c["tag"], c["item"], c["field"], c["status"], k, c["master_value"], c["master_source"], c["note"])].append((c["_g"], c["submittal_value"]))
    for (tag, item, f, st, _k, mv, src, note), lst in grp.items():
        pgs = [g for g, _ in lst]; sv = " / ".join(sorted({v for _, v in lst}))
        sev = {"SPELLING": "LOW", "MISSING IN SUBMITTAL": "MEDIUM", "CHECK": "LOW", "TBD IN SUBMITTAL": "HIGH"}.get(st, "HIGH" if f in ("make", "model") else "MEDIUM")
        findings.append({"severity": sev, "check": f"{f.capitalize()} {st.lower()}", "tag": tag,
                         "detail": f"{item}: submittal '{sv}' vs {src} '{mv}'" + (f" [{note}]" if note else ""), "refs": [ref(pg[x]) for x in pgs]})

    # model scheduled under a different tag in the masters
    am = all_models(masters); seen = set()
    for r in rows:
        if r["model"].upper() in TBD_VALUES or len(norm_model(r["model"])) < 5: continue
        tags_r = set(tags_in(r["raw_tag"]))
        own = any(model_match(r["model"], m) for t in tags_r for m, _ in am.get(t, []))
        if own: continue
        other = sorted({f"{t} ({src})" for t, ms in am.items() if t not in tags_r for m, src in ms if model_match(r["model"], m) and len(norm_model(m)) >= 5})
        if other and (r["raw_tag"], r["model"]) not in seen:
            seen.add((r["raw_tag"], r["model"]))
            findings.append({"severity": "HIGH", "check": "Model scheduled under another tag", "tag": r["tag"],
                "detail": f"{r['comments']} '{r['make']} {r['model']}' is tagged {r['raw_tag']} in the submittal, but this model is scheduled as {', '.join(other)}.",
                "refs": [ref(pg[x["page"]]) for x in rows if x["raw_tag"] == r["raw_tag"] and x["model"] == r["model"]]})
    print("[5] Extra checks")
    extra_checks(sub, rows, [o for o in occ if o["source"] == "SUBMITTAL" and "SUPERSEDED" not in o["role"]], masters, findings)
    coordination_checks(masters, findings)
    merged = {}
    for f in findings:
        k = (f["severity"], f["check"], f["tag"], f["detail"])
        if k in merged: merged[k]["refs"] += f["refs"]
        else: merged[k] = dict(f)
    findings = sorted(merged.values(), key=lambda f: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f["severity"]], f["tag"]))
    for i, f in enumerate(findings, 1):
        f["id"] = f"F{i:03d}"; f["where"] = where(f["refs"]); f["mods"] = ", ".join(sorted({r["mod"] for r in f["refs"]} - {""}))
    for c in cross: c.pop("_g", None)

    matrix = []
    for tag in sorted(sub_tags):
        o = [x for x in occ if x["tag"] == tag]
        def pl(srcs, roles):
            return ", ".join(sorted({x["sheet"] for x in o if x["source"] in srcs and any(x["role"].startswith(r) for r in roles)}))
        defs = masters.get(tag, []); refs = references_to(tag, masters); cc = [c for c in cross if c["tag"] == tag]
        high = any(f["tag"] == tag and f["severity"] == "HIGH" for f in findings)
        live_rows = [r for r in rows if r["tag"] == tag]
        cs_cc = [c for c in cc if c["master_source"].startswith("CUT SHEET")]
        cs_bad = any(c["status"] == "MISMATCH" for c in cs_cc) or any(f["tag"] == tag and f["check"].startswith("Cut") and f["severity"] in ("HIGH", "MEDIUM") for f in findings)
        status = (("NO DESIGN SOURCE" + ((" - CUT SHEET MISMATCH" if cs_bad else " - CUT SHEET OK") if cs_cc else ""))
                  if not mdocs else
                  "NOT DEFINED" if not defs and live_rows else "CALLOUT - NOT DEFINED" if not defs
                  else "MISMATCH" if (high or any(c["status"] == "MISMATCH" for c in cc))
                  else "MINOR" if any(c["status"] in ("SPELLING", "MISSING IN SUBMITTAL", "CHECK") for c in cc)
                  else "MATCH" if cc else "CALLOUT ONLY")
        aliases = sorted({a for d in defs for a in d.get("aliases", [])})
        matrix.append({"tag": tag, "aliases": ", ".join(aliases),
            "description": next((r["comments"] for r in live_rows), next((pick(d["record"], F_DESC) for d in defs if d["kind"] == "flat"), "")),
            "status": status,
            "defined_in_plumbing": ", ".join(sorted({d["sheet"] + (" (OCR)" if d.get("ocr") else "") for d in defs if d["source"] == "PLUMBING"})),
            "defined_in_arch": ", ".join(sorted({d["sheet"] for d in defs if d["source"] == "ARCH"})),
            "defined_in_other": ", ".join(sorted({f'{d["source"]} {d["sheet"]}' for d in defs if d["source"] not in ("PLUMBING", "ARCH")})),
            "referenced_by": ", ".join(sorted({f'{d["source"]} {d["sheet"]} {next(iter(d["record"].values()))}' for d in refs})),
            "verified_against": ", ".join(sorted({c["master_source"].split(" (")[0] for c in cc})) or "-",
            "linked_items": "; ".join(linked_items(tag, masters)),
            "submittal_schedule_sheets": pl({"SUBMITTAL"}, ["SUBMITTAL SCHEDULE ROW"]),
            "submittal_callout_sheets": pl({"SUBMITTAL"}, ["DRAWING CALLOUT", "REFERENCE"]),
            "submittal_mods": ", ".join(sorted({x["mod"] for x in o if x["source"] == "SUBMITTAL" and x["mod"] and "SUPERSEDED" not in x["role"]})),
            "submittal_files": ", ".join(sorted({x["file"][:30] for x in o if x["source"] == "SUBMITTAL"})),
            "plumbing_drawing_sheets": pl({"PLUMBING"}, ["DRAWING CALLOUT", "REFERENCE"]),
            "arch_drawing_sheets": pl({"ARCH"}, ["DRAWING CALLOUT", "REFERENCE"]),
            "open_findings": sum(1 for f in findings if f["tag"] == tag)})

    report = {"inputs": {"submittal": submittals, "plumbing": plumbing_pdfs, "arch": arch_pdfs, "set": set_pdfs, "cutsheet": list(cutsheet_pdfs),
                         "classification": {k: {"role": v["role"], "why": v["why"]} for k, v in CLASSIFICATION.items()}},
              "supersede_notes": supersede_notes, "schedules_used": used,
              "summary": {"submittal_schedule_rows": len(rows), "superseded_rows": len(all_rows) - len(rows), "submittal_tags": len(matrix),
                          "by_status": {s: sum(1 for m in matrix if m["status"] == s) for s in sorted({m["status"] for m in matrix})},
                          "findings": {s: sum(1 for f in findings if f["severity"] == s) for s in ("HIGH", "MEDIUM", "LOW")},
                          "verifier": "Qwen (OpenRouter)" if os.environ.get("OPENROUTER_API_KEY") else "local rule-based"},
              "tag_source_matrix": matrix, "findings": findings, "cross_check": cross,
              "submittal_extract": all_rows, "tag_index": sorted(occ, key=lambda x: (x["tag"], x["source"], x["file"], x["page"])),
              "masters": {t: [{k: v for k, v in d.items() if k != "ref"} for d in ds] for t, ds in masters.items() if t in universe}}
    json.dump(report, open(os.path.join(out, "QC_Report.json"), "w"), indent=2, default=list)
    write_xlsx(report, os.path.join(out, "QC_Report.xlsx"))
    print("[6] Done:", json.dumps(report["summary"], indent=2))
    return report

def write_xlsx(rep, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook(); HDR = PatternFill("solid", fgColor="1F3864"); WHITE = Font(color="FFFFFF", bold=True)
    FILL = {"HIGH": "F8CBAD", "MEDIUM": "FFE699", "LOW": "E2EFDA", "MISMATCH": "F8CBAD", "MATCH": "E2EFDA", "SPELLING": "FFE699",
            "MINOR": "FFE699", "NOT DEFINED": "F8CBAD", "NO DESIGN SOURCE": "DDEBF7", "NO DESIGN SOURCE - CUT SHEET OK": "E2EFDA", "NO DESIGN SOURCE - CUT SHEET MISMATCH": "F8CBAD", "CALLOUT - NOT DEFINED": "F8CBAD", "CALLOUT ONLY": "DDEBF7",
            "MISSING IN SUBMITTAL": "FFE699", "TBD IN SUBMITTAL": "F8CBAD", "DEFERRED": "DDEBF7", "CHECK": "FFE699"}
    def sheet(name, rows, cols, widths, color_col=None, first=False):
        ws = wb.active if first else wb.create_sheet(name); ws.title = name
        ws.append([c[1] for c in cols])
        for c in ws[1]: c.fill = HDR; c.font = WHITE; c.alignment = Alignment(wrap_text=True, vertical="center")
        keys = [k for k, _ in cols]
        for r in rows:
            ws.append([", ".join(map(str, r.get(k))) if isinstance(r.get(k), (list, tuple, set)) else r.get(k, "") for k in keys])
            if color_col and str(r.get(color_col, "")) in FILL:
                ws.cell(ws.max_row, keys.index(color_col) + 1).fill = PatternFill("solid", fgColor=FILL[str(r[color_col])])
        for i, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    s = rep["summary"]; I = rep["inputs"]
    summ = [{"k": "Submittal file(s)", "v": "\n".join(map(os.path.basename, I["submittal"]))},
            {"k": "Plumbing / Arch / Combined set(s)", "v": "\n".join(map(os.path.basename, I["plumbing"] + I["arch"] + I["set"])) or "(none provided)"},
            {"k": "Manufacturer cut sheets", "v": "\n".join(map(os.path.basename, I.get("cutsheet", []))) or "(none)"},
            {"k": "Input classification (--auto)", "v": "\n".join(f'{v["role"]}: {k} - {v["why"]}' for k, v in I.get("classification", {}).items()) or "(explicit roles)"},
            {"k": "Submittal schedule rows (live / superseded)", "v": f'{s["submittal_schedule_rows"]} / {s["superseded_rows"]}'},
            {"k": "Submittal tags", "v": s["submittal_tags"]}]
    summ += [{"k": f"Tags - {k}", "v": v} for k, v in s["by_status"].items()]
    summ += [{"k": f"Findings - {k}", "v": v} for k, v in s["findings"].items()]
    summ += [{"k": "Verifier", "v": s["verifier"]}] + [{"k": "Superseded", "v": n} for n in rep["supersede_notes"]]
    summ += [{"k": f'Master schedule: {u["source"]} {u["sheet"]} (p{u["page"]}, {u["kind"]}, {u["rows"]} rows)', "v": u["title"]} for u in rep["schedules_used"]]
    sheet("Summary", summ, [("k", "Item"), ("v", "Value")], [62, 80], first=True)
    sheet("Tag_Source_Matrix", rep["tag_source_matrix"], [("tag", "Tag"), ("aliases", "Alias tags"), ("description", "Item"), ("status", "QC Status"),
        ("defined_in_plumbing", "Defined in Plumbing (sheet)"), ("defined_in_arch", "Defined in Arch (sheet)"), ("defined_in_other", "Defined elsewhere"),
        ("referenced_by", "Referenced by"), ("linked_items", "Linked items (TAG ON .. DWGS)"), ("verified_against", "Verified against"), ("submittal_schedule_sheets", "Submittal schedule sheets"),
        ("submittal_callout_sheets", "Submittal callout sheets"), ("submittal_mods", "Submittal MODs"), ("submittal_files", "Submittal file(s)"),
        ("plumbing_drawing_sheets", "Plumbing drawing sheets"), ("arch_drawing_sheets", "Arch drawing sheets"), ("open_findings", "# Findings")],
        [8, 10, 26, 14, 16, 14, 12, 26, 34, 26, 18, 22, 16, 26, 24, 30, 9], "status")
    sheet("Findings", rep["findings"], [("id", "ID"), ("severity", "Severity"), ("check", "Check"), ("tag", "Tag"), ("detail", "Detail"),
        ("where", "Where (sheet [file page])"), ("mods", "MODs")], [7, 10, 26, 8, 90, 40, 16], "severity")
    sheet("Cross_Check", rep["cross_check"], [("tag", "Tag"), ("item", "Item"), ("mod", "MOD"), ("submittal_sheet", "Sub. sheet"),
        ("file", "Sub. file"), ("submittal_page", "Sub. page"), ("field", "Field"), ("status", "Status"), ("submittal_value", "Submittal value"),
        ("master_value", "Master value"), ("master_source", "Master source"), ("master_schedule", "Master schedule"), ("note", "Note")],
        [8, 22, 9, 9, 22, 7, 10, 18, 24, 34, 30, 30, 40], "status")
    sheet("Tag_Index", rep["tag_index"], [("tag", "Tag"), ("source", "Source"), ("sheet", "Sheet"), ("file", "File"), ("page", "PDF page"),
        ("mod", "MOD"), ("role", "Role"), ("context", "Context (line text)")], [8, 12, 10, 26, 8, 16, 26, 80])
    sheet("Submittal_Extract", rep["submittal_extract"], [("tag", "Tag"), ("raw_tag", "Raw tag cell"), ("type", "Table"), ("mod", "MOD"),
        ("sheet", "Sheet"), ("file", "File"), ("lp", "Page"), ("superseded", "Superseded"), ("make", "Make"), ("model", "Model"),
        ("finish", "Finish"), ("comments", "Comments")], [8, 14, 10, 9, 8, 26, 6, 10, 22, 24, 18, 26])
    mrows = []
    for t, ds in rep["masters"].items():
        for d in ds:
            r = d["record"]; src = f'{d["source"]} {d["sheet"]}'
            if d["kind"] == "nested":
                for c in r.get("COMPONENTS", []):
                    mrows.append({"tag": t, "src": src, "sched": d["schedule"], "item": f'{r["FIXTURE"]} / {c["role"]}', "make": c["manufacturer"],
                                  "model": c["model"], "finish": master_finish(c), "desc": c["description"][:200], "alias": ""})
            else:
                mrows.append({"tag": t, "src": src, "sched": f'{d["schedule"]} / {d["section"]}' + (" [OCR]" if d.get("ocr") else ""),
                              "item": pick(r, F_DESC), "make": pick(r, F_MAKE), "model": pick(r, F_MODEL), "finish": pick(r, F_FINISH),
                              "desc": " | ".join(f"{k}: {v}" for k, v in r.items() if v)[:240], "alias": ", ".join(d.get("aliases", []))})
    sheet("Masters", sorted(mrows, key=lambda x: x["tag"]), [("tag", "Tag"), ("alias", "Alias"), ("src", "Source"), ("sched", "Schedule"),
        ("item", "Item"), ("make", "Manufacturer"), ("model", "Model"), ("finish", "Finish"), ("desc", "All fields")],
        [8, 8, 14, 34, 26, 24, 22, 16, 90])
    wb.save(path)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Generalized plumbing & equipment submittal QC")
    ap.add_argument("--auto", nargs="*", default=[], help="any mix of files: each is classified (submittal / plumbing / arch / set / cut sheet)")
    ap.add_argument("--submittal", nargs="*", default=[], help="one or more submittal PDFs or .txt extracts (revisions allowed)")
    ap.add_argument("--plumbing", nargs="*", default=[]); ap.add_argument("--arch", nargs="*", default=[])
    ap.add_argument("--set", nargs="*", default=[], help="combined permit / IFC set(s); discipline taken from sheet numbers")
    ap.add_argument("--cutsheet", nargs="*", default=[], help="manufacturer spec pages / cut sheets / cut-out templates")
    ap.add_argument("--out", default="qc_out")
    a = ap.parse_args()
    if a.auto:
        import classify_inputs as CI
        cls = CI.classify_all(a.auto, sheet_id, discipline)
        for pth, c in cls.items(): print(f"  [classify] {c['role']:9s} {os.path.basename(pth)[:60]}  - {c['why'][:90]}")
        by = lambda r: [p for p, c in cls.items() if c["role"] == r]
        a.submittal += by("SUBMITTAL"); a.plumbing += by("PLUMBING"); a.arch += by("ARCH"); a.set += by("SET"); a.cutsheet += by("CUTSHEET")
        CLASSIFICATION.update({os.path.basename(p): c for p, c in cls.items()})
    if not a.submittal: ap.error("no submittal given (use --submittal or --auto)")
    run(a.submittal, a.plumbing, a.arch, a.set, a.out, a.cutsheet)

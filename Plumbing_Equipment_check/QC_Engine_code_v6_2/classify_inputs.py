"""
classify_inputs.py - decide what each input file is, so a project can be run with --auto <all files>.

Roles
  SUBMITTAL  millwork / casework submittal (title block with 'MOD #', job #, revision; or a .txt extract of one)
  PLUMBING   design drawings whose sheets are (mostly) plumbing      -> master schedules
  ARCH       design drawings whose sheets are (mostly) architectural -> master schedules
  SET        combined permit / IFC set (discipline taken per sheet)  -> master schedules
  CUTSHEET   manufacturer spec page, cut sheet, template, install guide
  DUPLICATE  a small drawing extract whose sheets are all inside a bigger set already given (ignored, reported)

Rules are content based (file names are only a tie-breaker), so new projects need no configuration.
"""
import os, re
from collections import Counter
import pymupdf as fitz

def _sample(doc, k=8):
    n = doc.page_count
    return sorted({int(i * (n - 1) / max(1, k - 1)) for i in range(min(k, n))})

def classify(path, sheet_id=None, discipline=None):
    name = os.path.basename(path); low = name.lower()
    if low.endswith(".txt"):
        t = open(path, encoding="utf-8", errors="ignore").read(400000).upper()
        if "MOD #" in t or "SUBMITTAL" in t: return {"role": "SUBMITTAL", "why": "text extract with submittal title block", "pages": t.count(".DWG")}
        return {"role": "UNKNOWN", "why": "text file without submittal markers", "pages": 0}
    doc = fitz.open(path); n = doc.page_count
    idx = _sample(doc); texts = [doc[i].get_text().upper() for i in idx]
    mod_hits = sum(1 for t in texts if "MOD #" in t or re.search(r'\bMOD(?:ULE)?\s*#', t))
    sub_word = "SUBMITTAL" in (doc[0].get_text().upper() if n else "")
    if mod_hits >= max(1, len(idx) // 2) and (sub_word or mod_hits == len(idx)):
        return {"role": "SUBMITTAL", "why": f"'MOD #' title block on {mod_hits}/{len(idx)} sampled pages", "pages": n}
    sheets = []
    if sheet_id:
        for i in idx:
            pg = doc[i]
            try: s = sheet_id(pg, pg.rotation_matrix)
            except Exception: s = None
            if s: sheets.append(s)
    manuf = sum(1 for t in texts if re.search(r'WARRANT|SPECIFICATION|INSTALLATION|MODEL NO|FEATURES|ROUGH-IN|TEMPLATE|CUT ?OUT|ITEM NUMBER|SUBMITTED AS', t))
    if sheets and len(sheets) >= max(1, len(idx) * 0.5) and not (n <= 6 and manuf == len(idx) and len(sheets) < len(idx)):
        disc = Counter(discipline(s, "SET") for s in sheets) if discipline else Counter()
        top, cnt = disc.most_common(1)[0] if disc else ("SET", 0)
        role = top if top in ("PLUMBING", "ARCH") and cnt >= 0.8 * len(sheets) else "SET"
        return {"role": role, "why": f"drawing sheets {', '.join(sheets[:4])}{'...' if len(sheets) > 4 else ''} ({dict(disc)})", "pages": n, "sheets": sheets}
    if n <= 12:
        return {"role": "CUTSHEET", "why": f"{n}-page manufacturer document ({manuf}/{len(idx)} pages with spec/installation wording)", "pages": n}
    return {"role": "SET", "why": "large document without recognised title blocks - treated as a combined set", "pages": n}

def classify_all(paths, sheet_id, discipline):
    res = {p: classify(p, sheet_id, discipline) for p in paths}
    # small drawing extracts already contained in a bigger set -> DUPLICATE
    design = {p: r for p, r in res.items() if r["role"] in ("PLUMBING", "ARCH", "SET")}
    for p, r in design.items():
        if r["pages"] > 3: continue
        for q, s in design.items():
            if q == p or s["pages"] <= r["pages"]: continue
            full = _all_sheets(q, sheet_id)
            mine = _all_sheets(p, sheet_id)
            if mine and mine <= full:
                res[p] = {"role": "DUPLICATE", "why": f"sheets {', '.join(sorted(mine))} are already in {os.path.basename(q)}", "pages": r["pages"]}
                break
    return res

_cache = {}
def _all_sheets(path, sheet_id):
    if path not in _cache:
        doc = fitz.open(path); out = set()
        for pg in doc:
            try: s = sheet_id(pg, pg.rotation_matrix)
            except Exception: s = None
            if s: out.add(s)
        _cache[path] = out
    return _cache[path]

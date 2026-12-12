"""
cutsheet_check.py - verify submittal schedule rows against manufacturer cut sheets / spec pages / templates.

Generalized (no project constants):
  * a cut sheet is matched to submittal rows by the tag in its file name (Lav-1_..., LV-1_...) and/or by the
    base model number appearing in its text;
  * model option codes are compared segment by segment (SF-2350-BAT-CP-... vs SF-2350-BAT-BDM-CP-...);
  * make, finish (synonym aware: '#01 Cotton' = 'COTTON WHITE', 'Polished Chrome (CP)') and item type
    (undercounter = undermount) are checked;
  * installation facts read from the sheet (minimum counter thickness, ADA counter height, ADA set-back from
    the front edge, faucet hole diameter, cut-out template size) are compared with the dimensions / materials
    drawn on the submittal sheets that carry the tag.
Findings use the same dict shape as qc_engine.py.
"""
import os, re
from fractions import Fraction
import pymupdf as fitz

TAG_IN_NAME = re.compile(r'(?:^|[_\-\s])([A-Za-z]{1,4}-?\d{1,3}[A-Za-z]?)_', re.I)
MODELISH = re.compile(r'\b[A-Z]{1,5}-?\d{2,6}[A-Z0-9]*(?:-[A-Z0-9.]+)*\b')
SYN = [{"STAINLESS", "STAINLESS STEEL", "SS"}, {"UNDERMOUNT", "UNDERCOUNTER", "UNDER-COUNTER", "UNDER COUNTER"}, {"LAVATORY", "SINK", "LAV", "BASIN"},
       {"COTTON", "COTTON WHITE", "WHITE", "#01"}, {"POLISHED CHROME", "CHROME", "CP", "CHROME PLATED"}]

def frac(s):
    s = s.replace("”", "").replace('"', "").strip()
    m = re.fullmatch(r'(\d+)(?:[-\s](\d+)/(\d+))?', s) or re.fullmatch(r'(\d+)/(\d+)', s)
    if not m: return None
    g = m.groups()
    if len(g) == 2: return float(Fraction(int(g[0]), int(g[1])))
    return int(g[0]) + (float(Fraction(int(g[1]), int(g[2]))) if g[1] else 0)

def fmt(v):
    w, f = int(v), Fraction(v - int(v)).limit_denominator(16)
    return (f'{w}-' if w else "") + f'{f.numerator}/{f.denominator}"' if f else f'{w}"'

# ── cut-sheet parsing ──────────────────────────────────────────────────
def parse_cutsheet(path):
    doc = fitz.open(path); text = "\n".join(p.get_text() for p in doc)
    T = re.sub(r'[ \t]+', ' ', text); U = T.upper()
    name = os.path.basename(path)
    m = TAG_IN_NAME.search(re.sub(r'^[0-9a-f]{8}-', '', name))
    facts = {}
    def grab(key, rx):
        mm = re.search(rx, T, re.I | re.S)
        if mm: facts[key] = frac(mm.group(1))
    grab("min_counter_thk", r'minimum counter thickness of\s*([\d\-/ ]+)[”"]')
    grab("ada_height", r'\(([\d\-/]+)[”"]\)\s*from finished floor')
    grab("ada_front_setback", r'\(([\d\-/]+)[”"]\)\s*minimum from front edge')
    grab("faucet_hole", r'([\d\-/]+)[”"]\s*\[\s*Ø')
    tdims = [frac(x) for x in re.findall(r'([\d]+-[\d]+/[\d]+)[”"]\s*\[\s*\d+\s*mm', T)]
    if tdims and ("TEMPLATE" in U or "template" in name.lower()):
        facts["template_dims"] = sorted({d for d in tdims if d and d > 8}, reverse=True)[:2]
    finishes = re.findall(r'Finish\s*\n?\s*:?\s*([A-Z][A-Za-z ]+\([A-Z]{2,3}\))', T) + \
               [m.group(0).title() for m in re.finditer(r'\b(?:chrome plated|polished chrome|stainless steel|satin finish|brushed nickel)\b', T, re.I)][:1] + \
               re.findall(r'#\d{2}\s+[A-Z][a-z]+', T)
    stem = re.sub(r'^[0-9a-f]{8}-', '', os.path.splitext(name)[0]).upper()
    name_models = [t for t in re.findall(r'[A-Z]{1,3}-\d{4,6}[A-Z0-9]*|[A-Z0-9.]+', stem)
                   if re.fullmatch(r'[A-Z]{1,3}-\d{4,6}[A-Z0-9]*|[A-Z]{1,6}\d{3,6}[A-Z0-9]*|\d{3}\.\d{3}\.[A-Z0-9.]+', t)]
    text_models = set(MODELISH.findall(U)) | set(re.findall(r'\b\d{3}\.\d{3}\.[A-Z0-9.]+[A-Z0-9]', U)) \
                  | set(re.findall(r'\b\d{2,5}-[A-Z0-9]{3,}(?:-[A-Z0-9]+)*', U))
    text_models = sorted({t.rstrip(".,") for t in text_models if not re.fullmatch(r'\d{3}\.\d{3}\.\d{4}|A11[0-9]|B\d{2,3}|CSA|\d{3}-\d{3}-\d{4}|\d{3}-\d{4}', t.rstrip(".,"))
                          and not re.match(r'(?:ASME|ANSI|NSF|CSA|ICC|A112|A117|B45|B125|B651|SS-0)', t)
                          and not re.fullmatch(r'[\d-]+', t.rstrip(".,")) and not re.match(r'(?:\d{3}-)?(?:800|888|877|866)-', t)}, key=len, reverse=True)
    makes = [mk for mk in ("ELKAY", "KOHLER", "CHICAGO", "TOTO", "SLOAN", "AMERICAN STANDARD", "MOEN", "DELTA", "ZURN", "JUST", "BOBRICK",
                           "BRADLEY", "T&S BRASS", "SYMMONS", "GROHE", "HAWS", "OASIS", "JUST MANUFACTURING") if re.search(rf'\b{re.escape(mk)}\b', U[:20000]) or mk in stem]
    return {"path": path, "file": name, "tag_hint": m.group(1).upper() if m else "", "text": U, "makes": makes,
            "name_models": name_models, "models": sorted(set(text_models) | set(name_models), key=len, reverse=True), "finishes": sorted(set(f.strip() for f in finishes)),
            "type": "TEMPLATE" if "TEMPLATE" in name.upper() else "SPEC", "facts": facts}

def norm_tag(t): return re.sub(r'[^A-Z0-9]', '', t.upper())

def base_model(m):
    toks = MODELISH.findall(m.upper())
    return max(toks, key=len) if toks else ""

def model_core(m):
    b = base_model(m); return b.split("-")[0] + ("-" + b.split("-")[1] if "-" in b and b.split("-")[0].isalpha() else "") if b else ""

def nm(x): return re.sub(r'[^A-Z0-9]', '', x.upper())

import functools
@functools.lru_cache(maxsize=None)
def relation(sub_model, sheet_model):
    """EXACT | VARIANT (submittal adds a short suffix) | OPTION (letters inserted/removed, e.g. LR3319 vs LRQ3319) | None"""
    sa, sb = [x for x in re.split(r'[-\s]+', sub_model.upper()) if x], [x for x in sheet_model.upper().split("-") if x]
    if len(sa) >= 3 and len(sb) > len(sa):                     # hyphenated option strings: SF-2350-BAT-CP-.. vs SF-2350-BAT-BDM-CP-..
        it = iter(sb)
        if all(x in it for x in sa):
            return ("OPTION", ", ".join("+" + x for x in sb if x not in sa))
    bm_ = base_model(sub_model)
    if bm_ and nm(bm_) != nm(sub_model):                       # 'ATHERTON LT1535G' -> LT1535G
        r = relation(bm_, sheet_model)
        if r: return r
    a, b = nm(sub_model), nm(sheet_model)
    if len(a) < 4 or len(b) < 4: return None
    if a == b: return ("EXACT", "")
    if a.startswith(b) and len(a) - len(b) <= 3 and len(b) >= 5: return ("VARIANT", a[len(b):])
    import difflib
    ops = [o for o in difflib.SequenceMatcher(None, a, b).get_opcodes() if o[0] != "equal"]
    if ops and all(o[0] in ("insert", "delete") for o in ops) and sum(max(o[2]-o[1], o[4]-o[3]) for o in ops) <= 2 \
            and all(re.fullmatch(r'[A-Z]+', (b[o[3]:o[4]] or a[o[1]:o[2]])) for o in ops) and re.match(r'[A-Z]+', a).group() [:1] == b[:1]:
        diff = ", ".join(("+" + b[o[3]:o[4]]) if o[0] == "insert" else ("-" + a[o[1]:o[2]]) for o in ops)
        return ("OPTION", diff)
    # family table row: variant + option (LRAD221955 vs LRADQ2219)
    for i in range(1, 4):
        r = _option_only(a[:-i], b) if len(a) - i >= 5 else None
        if r: return ("OPTION+VARIANT", r + f"; suffix {a[-i:]}")
    return None

def _option_only(a, b):
    """letters inserted/removed only (non-recursive)"""
    import difflib
    if a == b or not re.match(r'[A-Z]', a) or a[:1] != b[:1]: return None
    ops = [o for o in difflib.SequenceMatcher(None, a, b).get_opcodes() if o[0] != "equal"]
    if ops and all(o[0] in ("insert", "delete") for o in ops) and sum(max(o[2]-o[1], o[4]-o[3]) for o in ops) <= 2 \
            and all(re.fullmatch(r'[A-Z]+', (b[o[3]:o[4]] or a[o[1]:o[2]])) for o in ops):
        return ", ".join(("+" + b[o[3]:o[4]]) if o[0] == "insert" else ("-" + a[o[1]:o[2]]) for o in ops)
    return None

def best_match(row, c):
    rank = {"EXACT": 0, "VARIANT": 1, "OPTION": 2, "OPTION+VARIANT": 3}
    cands = [(relation(row["model"], m), m) for m in c["models"]]
    cands = [(r, m) for r, m in cands if r]
    return min(cands, key=lambda x: (rank[x[0][0]], -len(x[1]))) if cands else None

def sheets_for(row, cutsheets):
    out = []
    mk = (row["make"].split("-")[0].split() or [""])[0].upper()
    for c in cutsheets:
        if row["model"].upper() in ("", "TBD"): continue
        if best_match(row, c) and (not mk or mk in c["text"] or mk in " ".join(c["makes"])): out.append(c)
    if out: return out
    return _sheets_for_old(row, cutsheets)

def _sheets_for_old(row, cutsheets):
    core = model_core(row["model"]); tg = {norm_tag(t) for t in re.split(r'[/&]', row["raw_tag"])}
    out = []
    for c in cutsheets:
        by_tag = c["tag_hint"] and norm_tag(c["tag_hint"]) in tg
        by_model = bool(core) and len(core) >= 4 and (core in c["text"] or (len(core) >= 6 and core[:-1] in c["text"]))
        mk = (row["make"].split("-")[0].split() or [""])[0].upper()
        if by_model or (by_tag and (not core or (mk and mk in c["text"]))): out.append(c)
    return out

def syn_eq(a, b):
    A, B = a.upper(), b.upper()
    if A in B or B in A: return True
    return any(any(x in A for x in g) and any(x in B for x in g) for g in SYN)

# ── stacked-fraction dimensions drawn on submittal sheets ──────────────
def page_dims(page):
    spans = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip(): spans.append((s, l["dir"]))
    big = [(s, d) for s, d in spans if s["size"] >= 8]; small = [(s, d) for s, d in spans if s["size"] < 8]
    dims = []
    for s, d in big:
        t = s["text"].strip(); mm = re.match(r'^(Ø)?(\d{1,3})\b', t)
        if not mm: continue
        x0, y0, x1, y1 = s["bbox"]; val = float(mm.group(2)); dia = bool(mm.group(1))
        near = [q for q, dd in small if dd == d and q["text"].strip().isdigit()
                and (abs(q["bbox"][0] - x1) < 3 and abs(q["bbox"][1] - y0) < 8 if d[0] == 1 else abs(q["bbox"][3] - y0) < 3 and abs(q["bbox"][0] - x0) < 10)]
        if len(near) >= 2 and mm.end() == len(t):
            near.sort(key=lambda q: (q["bbox"][1], q["bbox"][0]) if d[0] == 1 else (q["bbox"][0],))
            n, dn = int(near[0]["text"].strip()), int(near[1]["text"].strip())
            if 0 < n < dn: val += n / dn
        dims.append({"v": val, "dia": dia, "x": x0, "y": (y0 + y1) / 2, "dir": d, "text": t, "after": t[mm.end():].strip()})
    return dims

_CTX, _DOCS = {}, {}
def _doc(path):
    if path not in _DOCS: _DOCS[path] = fitz.open(path)
    return _DOCS[path]

def submittal_context(sub, tag, rows):
    """dimensions + countertop thickness text on submittal pages that carry the tag."""
    pages = sorted({r["page"] for r in rows if r["tag"] == tag})
    nt = norm_tag(tag)
    called = {p["page"] for p in sub["pages"] if nt in norm_tag(" ".join(w[4] for w in p["words"]))}   # 'LAV -1' split words
    out = []
    for p in sub["pages"]:
        if p["page"] not in set(pages) | called or p.get("superseded"): continue
        if p.get("textmode"):
            out.append({"page": p, "text": p["text"].upper(),
                        "dims": [{"v": v, "dia": dia, "x": 0, "y": ln, "dir": None, "text": "", "after": ""} for ln, v, dia in p["dims"]]})
            continue
        key = (p["path"], p["lp"])
        if key not in _CTX:
            pg = _doc(p["path"])[p["lp"] - 1]
            _CTX[key] = (page_dims(pg), pg.get_text().upper())
        out.append({"page": p, "dims": _CTX[key][0], "text": _CTX[key][1]})
    return out

# ── checks ─────────────────────────────────────────────────────────────
def check(sub, rows, cutsheets, ref):
    findings, cross = [], []
    seen = set()
    for r in rows:
        if r["model"].upper() in ("", "TBD"): continue
        css = sheets_for(r, cutsheets)
        key = (r["raw_tag"], r["model"])
        for c in css:
            def X(field, st, mv, note=""):
                cross.append({"tag": r["tag"], "item": r["comments"], "file": r["file"], "submittal_page": r["lp"], "submittal_sheet": r["sheet"],
                              "mod": r["mod"], "field": field, "status": st, "submittal_value": r.get(field, ""), "master_value": mv,
                              "master_source": f'CUT SHEET {c["file"][:40]}', "master_schedule": c["type"], "note": note, "_g": r["page"]})
            first = (key, c["file"]) not in seen; seen.add((key, c["file"]))
            refs = [ref(x) for x in sub["pages"] if x["page"] in {y["page"] for y in rows if (y["raw_tag"], y["model"]) == key}]
            # make
            if r["make"] and r["make"].split("-")[0].split()[0].upper() not in c["text"]:
                X("make", "MISMATCH", "(not on sheet)")
                if first: findings.append({"severity": "HIGH", "check": "Cut sheet: make mismatch", "tag": r["tag"],
                        "detail": f'{r["comments"]}: submittal make "{r["make"]}" does not appear on cut sheet {c["file"]}.', "refs": refs})
            # model - relation to the closest model on the sheet (text, family table or file name)
            bm = best_match(r, c)
            if bm:
                (rel, diff), full = bm
                if rel == "EXACT":
                    X("model", "MATCH", full)
                elif rel == "VARIANT":
                    X("model", "CHECK", full, f"submittal adds suffix '{diff}'")
                    if first: findings.append({"severity": "LOW", "check": "Cut sheet: model variant", "tag": r["tag"],
                        "detail": f'{r["comments"]}: submittal "{r["model"]}" = {full} on {c["file"]} plus suffix "{diff}" (size/depth variant). Confirm the variant is the one intended.', "refs": refs})
                else:
                    X("model", "MISMATCH", full, f"option code {diff}")
                    if first: findings.append({"severity": "HIGH" if c["type"] == "SPEC" else "MEDIUM", "check": "Cut sheet: model option code mismatch", "tag": r["tag"],
                        "detail": f'{r["comments"]}: submittal "{r["model"]}" vs cut sheet model "{full}" ({c["file"]}) - option code difference {diff}.'
                                  + (" The sheet is for a different mounting/option version; confirm which model is supplied." ), "refs": refs})
                nmods = [x for x in c.get("name_models", []) if x != full and not relation(r["model"], x) and not nm(full).startswith(nm(x))]
                if nmods and first:
                    findings.append({"severity": "MEDIUM", "check": "Cut sheet file names a different model", "tag": r["tag"],
                        "detail": f'{r["comments"]}: cut sheet file {c["file"]} is named for {", ".join(nmods)}, but the submittal model "{r["model"]}" '
                                  f'matches the sheet\'s row "{full}". Confirm which size/model is intended.', "refs": refs})
                extra_words = [w for w in re.findall(r'\b[A-Z]{4,}\b', r["model"].upper()) if w not in c["text"] and w not in nm(full)]
                if extra_words and first and c["type"] == "SPEC":
                    findings.append({"severity": "LOW", "check": "Cut sheet: series name not on sheet", "tag": r["tag"],
                        "detail": f'{r["comments"]}: model text "{r["model"]}" includes {", ".join(extra_words)}, which is not on the cut sheet ({c["file"]}). Confirm the series name.', "refs": refs})
            elif c["type"] == "SPEC":
                X("model", "CHECK", "(model not found on sheet)")
            # finish
            if c["type"] == "SPEC" and r["finish"] and r["finish"].upper() not in ("TBD",):
                fins = c["finishes"]
                if fins:
                    ok = any(syn_eq(r["finish"], f) for f in fins)
                    X("finish", "MATCH" if ok else "MISMATCH", "; ".join(fins))
                    if not ok and first: findings.append({"severity": "MEDIUM", "check": "Cut sheet: finish not offered", "tag": r["tag"],
                        "detail": f'{r["comments"]}: submittal finish "{r["finish"]}" vs cut sheet finishes {fins} ({c["file"]}).', "refs": refs})
            # item type (undermount / undercounter etc.)
            if c["type"] == "SPEC" and r["comments"]:
                for w in re.findall(r'[A-Z\-]{6,}', r["comments"].upper()):
                    g = next((g for g in SYN if w in g), None)
                    if g and not any(x in c["text"] for x in g):
                        findings.append({"severity": "MEDIUM", "check": "Cut sheet: item type differs", "tag": r["tag"],
                            "detail": f'{r["comments"]}: "{w}" not supported by cut sheet {c["file"]}.', "refs": refs})
    # installation facts vs submittal drawings (once per tag + sheet)
    done = set()
    for r in rows:
        for c in sheets_for(r, cutsheets):
            if (r["tag"], c["file"]) in done or not c["facts"]: continue
            done.add((r["tag"], c["file"])); f = c["facts"]
            if c["type"] == "SPEC" and "FAUCET" in r["comments"].upper(): continue
            if c["type"] == "SPEC" and not re.search(r'SINK|LAV|BASIN', r["comments"].upper()): continue
            ctx = submittal_context(sub, r["tag"], rows)
            allx = [(d, x["page"]) for x in ctx for d in x["dims"]]
            rf = lambda pgs: [ref(p) for p in {id(p): p for p in pgs}.values()]
            def XI(field, st, sv, mv, p):
                cross.append({"tag": r["tag"], "item": r["comments"], "file": p["file"], "submittal_page": p["lp"], "submittal_sheet": p["sheet"],
                              "mod": p["mod"], "field": field, "status": st, "submittal_value": sv, "master_value": mv,
                              "master_source": f'CUT SHEET {c["file"][:40]}', "master_schedule": c["type"], "note": "installation", "_g": p["page"]})
            if "template_dims" in f:
                for tv in f["template_dims"]:
                    hit = [p for d, p in allx if abs(d["v"] - tv) < 0.07]
                    for p in {id(p): p for p in hit}.values(): XI("cut-out size", "MATCH", fmt(tv), fmt(tv), p)
                    findings.append({"severity": "LOW" if hit else "HIGH", "check": "Cut-out vs manufacturer template" + (" (OK)" if hit else ""),
                        "tag": r["tag"], "detail": f'Template {c["file"]} cut-out dimension {fmt(tv)} ' +
                        ("is shown on the submittal." if hit else "is NOT shown on the submittal cut-out - verify cut-out size."),
                        "refs": rf(hit or [x["page"] for x in ctx])}) if not hit else None
            if "faucet_hole" in f:
                hs = [(d, p) for d, p in allx if d["dia"]]
                bad = [(d, p) for d, p in hs if abs(d["v"] - f["faucet_hole"]) > 0.07]
                for d, p in hs: XI("faucet hole", "MISMATCH" if (d, p) in bad else "MATCH", "Ø" + fmt(d["v"]), "Ø" + fmt(f["faucet_hole"]), p)
                if bad:
                    findings.append({"severity": "MEDIUM", "check": "Faucet hole vs template", "tag": r["tag"],
                        "detail": f'Submittal faucet hole {", ".join(sorted({fmt(d["v"]) for d, _ in bad}))} vs template {fmt(f["faucet_hole"])} ({c["file"]}).', "refs": rf([p for _, p in bad])})
            if "min_counter_thk" in f:
                thk = []
                for x in ctx:
                    for mm in re.finditer(r'([\d\-/ ]+)"\s*THICK', x["text"]):
                        v = frac(mm.group(1).strip())
                        if v and v < 3: thk.append((v, x["page"]))
                thin = [(v, p) for v, p in thk if v < f["min_counter_thk"]]
                for v, p in {(v, p["page"]): (v, p) for v, p in thk}.values(): XI("counter thickness", "CHECK" if v < f["min_counter_thk"] else "MATCH", fmt(v), fmt(f["min_counter_thk"]) + " min", p)
                if thin:
                    findings.append({"severity": "MEDIUM", "check": "Counter thickness vs sink mounting hardware", "tag": r["tag"],
                        "detail": f'{c["file"]} requires a minimum counter thickness of {fmt(f["min_counter_thk"])} for the supplied mounting hardware; '
                                  f'submittal countertop material is {fmt(min(v for v, _ in thin))} thick on these sheets. Confirm total build-up (sub-top) or alternate brackets.',
                        "refs": rf([p for _, p in thin])})
            if "ada_height" in f:
                hs = [(d, p) for d, p in allx if re.search(r'A\.?F\.?F|MAX', d["after"] + " " + d["text"]) and 25 < d["v"] < 40]
                for x in ctx:
                    for mm in re.finditer(r'(\d{2})"?\s*(?:A\.F\.F|MAX)', x["text"]):
                        hs.append(({"v": float(mm.group(1))}, x["page"]))
                over = [(d, p) for d, p in hs if d["v"] > f["ada_height"] + 0.01]
                if over:
                    findings.append({"severity": "HIGH", "check": "ADA counter height vs cut sheet", "tag": r["tag"],
                        "detail": f'{c["file"]}: ADA compliance requires the counter at {fmt(f["ada_height"])} A.F.F.; submittal shows {fmt(max(d["v"] for d, _ in over))}.',
                        "refs": rf([p for _, p in over])})
            if "ada_front_setback" in f:
                # set-back = dimension drawn on the same baseline right after the cut-out depth (section through the counter)
                depth = (sheets_template(cutsheets, r) or {}).get("depth")
                sb = []
                for x in ctx:
                    ds = [d for d in x["dims"] if d["dir"] == (1.0, 0.0)]
                    for d in ds:
                        if depth and abs(d["v"] - depth) < 0.07:
                            nb = [e for e in ds if e is not d and abs(e["y"] - d["y"]) < 4 and 0 < e["x"] - d["x"] < 120 and e["v"] < 12]
                            sb += [(e["v"], x["page"]) for e in nb]
                low = [(v, p) for v, p in sb if v < f["ada_front_setback"]]
                for v, p in sb: XI("ADA front set-back", "MISMATCH" if v < f["ada_front_setback"] else "MATCH", fmt(v), fmt(f["ada_front_setback"]) + " min", p)
                if low:
                    findings.append({"severity": "HIGH", "check": "ADA lavatory set-back vs cut sheet", "tag": r["tag"],
                        "detail": f'{c["file"]}: meets ADA only when the lavatory is {fmt(f["ada_front_setback"])} min. from the counter front edge; '
                                  f'submittal section shows the cut-out {fmt(min(v for v, _ in low))} from the front edge. Confirm ADA compliance with the architect.',
                        "refs": rf([p for _, p in low])})
    # family / dimension table row on the sheet (e.g. Elkay LRAD2219 row): its fractional sizes are cut-out / overall sizes
    done2 = set()
    for r in rows:
        if not re.search(r'SINK|LAV|BASIN', r["comments"].upper()): continue
        for c in sheets_for(r, cutsheets):
            bm = best_match(r, c)
            if not bm or (r["tag"], c["file"]) in done2: continue
            full = bm[1]; i = c["text"].find(full)
            if i < 0 or full in c.get("name_models", []) and c["text"].count(full) == 0: continue
            seg = c["text"][i:i + 160]
            nxt = re.search(r'\b[A-Z]{2,6}\d{3,6}[A-Z]?\b', seg[len(full):])
            row_txt = seg[:len(full) + (nxt.start() if nxt else 160)]
            nxt2 = [m for m in re.finditer(r'\b[A-Z]{2,6}\d{3,6}[A-Z]?\b', seg[len(full) + 1:])]
            if nxt2 and nxt2[0].start() < 3: row_txt = seg[:len(full) + 1 + (nxt2[1].start() if len(nxt2) > 1 else 160)]
            fr = [int(m.group(1)) + int(m.group(2)) / int(m.group(3)) for m in re.finditer(r'\b(\d{1,2})(\d)/(\d{1,2})\b', row_txt)
                  if 0 < int(m.group(2)) < int(m.group(3))]
            fr = [v for v in fr if v > 8]
            if not fr: continue
            done2.add((r["tag"], c["file"]))
            ctx = submittal_context(sub, r["tag"], rows); allx = [(d, x["page"]) for x in ctx for d in x["dims"]]
            hit = {v: [p for d, p in allx if abs(d["v"] - v) < 0.07] for v in fr}
            got = [v for v in fr if hit[v]]
            for v in got:
                for p in {id(p): p for p in hit[v]}.values():
                    cross.append({"tag": r["tag"], "item": r["comments"], "file": p["file"], "submittal_page": p["lp"], "submittal_sheet": p["sheet"],
                                  "mod": p["mod"], "field": "size (table row)", "status": "MATCH", "submittal_value": fmt(v), "master_value": f"{full}: {fmt(v)}",
                                  "master_source": f'CUT SHEET {c["file"][:40]}', "master_schedule": "TABLE ROW", "note": "installation", "_g": p["page"]})
            if not got:
                findings.append({"severity": "MEDIUM", "check": "Cut-out vs cut-sheet table", "tag": r["tag"],
                    "detail": f'{c["file"]} row {full} gives {", ".join(fmt(v) for v in fr)}; none of these sizes is drawn on the submittal sheets for {r["tag"]}.',
                    "refs": [ref(x["page"]) for x in ctx]})
    return [x for x in findings if x], cross

def unused_sheets(rows, cutsheets):
    used = {c["file"] for r in rows for c in sheets_for(r, cutsheets)}
    out = []
    for c in cutsheets:
        if c["file"] in used: continue
        mods = c["name_models"] or c["models"][:2]
        sib = [x for x in cutsheets if x is not c and set(x["makes"]) & set(c["makes"]) and (x["name_models"] or x["models"])]
        note = ""
        if not mods and sib: note = f' Installation guide with no model number; probably for {", ".join((x["name_models"] or x["models"][:1])[0] for x in sib)} (same make).'
        # an install guide with no model of its own belongs to the same make's spec sheet
        out.append({"severity": "MEDIUM", "check": "Cut sheet product not in submittal", "tag": "-",
                    "detail": f'{c["file"]} ({"/".join(c["makes"]) or "make?"} {", ".join(mods) or "no model on sheet"}, {c["type"].lower()}) matches no '
                              f'plumbing/equipment schedule row in the submittal. Missing item, wrong tag, or sheet for another package?' + note, "refs": []})
    return out

def sheets_template(cutsheets, row):
    for c in sheets_for(row, cutsheets):
        if c["type"] == "TEMPLATE" and c["facts"].get("template_dims"):
            return {"depth": min(c["facts"]["template_dims"]), "width": max(c["facts"]["template_dims"])}
    return None

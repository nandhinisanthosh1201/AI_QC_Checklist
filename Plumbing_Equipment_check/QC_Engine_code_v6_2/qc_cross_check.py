"""Port of project qc_cross_check.py.
Original flow kept: master_tags from extracted_schedules.json, drawing_tags from ALL_PAGES_summary.json,
best-component deterministic match -> semantic verification -> grouped mismatches per page.

CHANGES (marked FIX/NEW):
  FIX 1  verify_with_qwen() is used only if OPENROUTER_API_KEY is set; otherwise a local rule-based verifier
         applies the same rules your Qwen prompt states (spelling tolerance, model prefix/suffix, summary-vs-detail).
  FIX 2  Model compare is normalised (strip spaces/hyphens/#/'MODEL') so 'EQ - A11C - 11ABCP' == 'EQ-A11C-11ABCP'.
  FIX 3  Combined tags like 'KS-1 & KS-2' are expanded to each tag.
  NEW 1  Page -> MOD mapping (from the sheet's DWG filename) on every finding.
  NEW 2  Cross-page consistency: same tag+component with different make/model/finish on different submittal pages.
  NEW 3  Finish check vs master description (e.g. 'BLACK FINISH' vs 'POLISHED CHROME').
  NEW 4  Free-text drawing callouts (e.g. 'KITCHEN SINK VERSE K-5276-3') checked against master models.
  NEW 5  Mounting-type check (DROP IN vs UNDERCOUNTER) from submittal architect notes vs master description.
"""
import json, argparse, os, re, difflib
from collections import defaultdict

API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

def norm_model(s):
    s = (s or "").upper().replace("MODEL", "").replace("FIGURE", "")
    return re.sub(r'[^A-Z0-9.]', '', s).strip('.')

def norm_text(s): return re.sub(r'[^A-Z0-9 ]', ' ', (s or "").upper()).split()

def fuzzy_make(a, b):
    a, b = " ".join(norm_text(a)), " ".join(norm_text(b))
    if not a or not b: return True
    if a in b or b in a: return True
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.85: return True
    return any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.85 for x in a.split() for y in b.split() if len(x) > 3)

def model_match(a, b):
    a, b = norm_model(a), norm_model(b)
    if not a or not b: return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    i = long_.find(short)
    if i >= 0:
        # FIX: containment only counts at a clean boundary ('EAF200' vs 'EAF2000' is NOT a match;
        # '9482' vs '9482.000' and 'D11515' vs 'DD11515' are)
        after = long_[i + len(short):i + len(short) + 1]; before = long_[i - 1:i] if i else ""
        if not (after.isdigit() and short[-1:].isdigit()) and not (before.isdigit() and short[:1].isdigit()):
            return True
    # tolerate trailing finish/variant suffix (e.g. 9482 vs 9482.000)
    return a.split('.')[0] == b.split('.')[0] and len(a.split('.')[0]) >= 4

def verify_local(tag, inst, comp):
    mk_ok = fuzzy_make(inst.get('make'), comp.get('manufacturer', comp.get('make', '')))
    md_ok = model_match(inst.get('model'), comp.get('model', ''))
    if not md_ok:
        # model may live in the manufacturer text (e.g. 'AMERICAN STANDARD 8344.112')
        md_ok = model_match(inst.get('model'), comp.get('manufacturer', ''))
    if mk_ok and md_ok:
        return {"is_discrepancy": False, "reasoning": "Make/model equivalent after normalisation (spelling, punctuation, prefix/suffix)."}
    why = []
    if not mk_ok: why.append("different manufacturer")
    if not md_ok: why.append("different model number")
    return {"is_discrepancy": True, "reasoning": " and ".join(why).capitalize() + "."}

def verify(tag, inst, comp):
    if API_KEY:
        try:
            import requests
            prompt = (f"Plumbing QC for '{tag}'. DRAWING make={inst.get('make')} model={inst.get('model')} comments={inst.get('comments')}. "
                      f"MASTER role={comp.get('role')} make={comp.get('manufacturer')} model={comp.get('model')} desc={comp.get('description')}. "
                      'Spelling/prefix differences and summary-vs-detail are MATCHES. Return JSON {"is_discrepancy":bool,"reasoning":str}')
            r = requests.post("https://openrouter.ai/api/v1/chat/completions", timeout=30,
                              headers={"Authorization": f"Bearer {API_KEY}"},
                              json={"model": "qwen/qwen2.5-vl-72b-instruct", "messages": [{"role": "user", "content": prompt}], "max_tokens": 128})
            c = r.json()["choices"][0]["message"]["content"]
            c = c.split("```json")[-1].split("```")[0] if "```" in c else c
            return json.loads(c.strip())
        except Exception:
            pass
    return verify_local(tag, inst, comp)

COMMENT_TO_ROLE = {"SINK": "FIXTURE", "FAUCET": "FAUCET", "LAVATORY": "FIXTURE", "WATER CLOSET": "FIXTURE",
                   "FLUSH VALVE": "FLUSH VALVE", "SEAT": "SEAT", "DISPOSER": "DISPOSER"}

FINISH_WORDS = ["POLISHED CHROME", "SATIN CHROME", "BLACK", "WHITE", "STAINLESS", "BRUSHED NICKEL", "CHROME"]

def master_finish(comp):
    d = (comp.get('description', '') or '').upper()
    m = re.search(r'(POLISHED CHROME|SATIN CHROME|BRUSHED NICKEL|BLACK|WHITE|CHROME)\s+FINISH', d)
    if m: return m.group(1)
    if 'STAINLESS STEEL' in d: return 'STAINLESS STEEL'
    if 'VITREOUS CHINA' in d: return 'WHITE (VITREOUS CHINA, colour not stated)'
    return ''

def load_arch(path):
    """Flat master from task3_extractor output: tag -> item (+ schedule/section)."""
    arch, pf_by_p501 = {}, defaultdict(list)
    if not path: return arch, pf_by_p501
    for sched, secs in json.load(open(path)).items():
        for sec, items in secs.items():
            for it in items:
                t = it.get("TAG", "")
                if not t or "NOT USED" in it.get("ITEM", "").upper(): continue
                arch[t] = {**it, "schedule": sched, "section": sec}
                rem = " ".join(str(v) for k, v in it.items() if "REMARK" in k.upper())
                for ref in re.findall(r'\b([A-Z]{1,3}-\d)\b', rem.split("PLUMBING SHEET")[0] if "PLUMBING SHEET" in rem else ""):
                    pf_by_p501[ref].append({**it, "schedule": sched})
    return arch, pf_by_p501

def finish_eq(a, b):
    a, b = set(norm_text(a)) - {"FINISH"}, set(norm_text(b)) - {"FINISH"}
    if not a or not b: return True
    syn = [{"STAINLESS", "SS"}, {"BRUSHED", "SATIN"}]
    for g in syn:
        if a & g: a |= g
        if b & g: b |= g
    return a <= b or b <= a

def dims(t):
    """Inch dimensions incl. fractions: 19-1/4" -> 19.25, 6-5/16" -> 6.31, 33"x22" -> 33, 22."""
    out = []
    for m in re.finditer(r'(\d+(?:\.\d+)?)(?:[- ](\d+)/(\d+))?\s*(?:"|IN\b)', (t or "").upper()):
        v = float(m.group(1)) + (int(m.group(2)) / int(m.group(3)) if m.group(2) else 0)
        out.append(round(v, 2))
    return sorted(out[:3])

MATERIAL_WORDS = {"VITREOUS", "CHINA", "CAST", "IRON", "PORCELAIN", "TERRAZZO"}

def check(all_pages_path, extracted_paths, submittal_pdf=None, arch_path=None):
    allp = json.load(open(all_pages_path))
    arch, pf_by_p501 = load_arch(arch_path)
    master = {}
    for p in extracted_paths:
        for sched, secs in json.load(open(p)).items():
            for sec, items in secs.items():
                for it in items:
                    base = re.match(r'[A-Z]+-\d+', it["TAG"]).group(0)
                    master[base] = {**it, "schedule": sched}

    # page -> MOD
    page_mod, page_text = {}, {}
    if submittal_pdf:
        import pymupdf as fitz
        doc = fitz.open(submittal_pdf)
        for i, pg in enumerate(doc):
            t = pg.get_text(); page_text[i + 1] = t
            m = re.search(r'Mod_(\d+)_', t)
            page_mod[i + 1] = f"MOD {m.group(1)}" if m else ("SECTIONS/DETAILS" if re.search(r'(Sections|Details) Room', t) else "GENERAL")

    drawing = defaultdict(list)
    for pg, scheds in allp["tables_by_page"].items():
        for stype, sd in scheds.items():
            for row in sd["rows"]:
                raw = row.get("ARCH. TAG", "")
                if not raw or "ARCH. TAG" in raw or "TYPICAL" in raw: continue
                for tag in re.findall(r'[A-Z]+-\d+', raw):            # FIX 3
                    drawing[tag].append({"page": int(pg), "mod": page_mod.get(int(pg), ""), "schedule": stype,
                                         "make": row.get("MAKE", ""), "model": row.get("MODEL", ""),
                                         "finish": row.get("FINISH", ""), "comments": row.get("COMMENTS", "")})

    rep = {"summary": {}, "successfully_matched": [], "information_mismatches": [], "missing_from_master": [],
           "finish_findings": [], "cross_page_inconsistencies": [], "drawing_callout_findings": [],
           "mounting_findings": [], "master_tags_not_in_submittal": [],
           "arch_schedule_checks": [], "arch_vs_p501_coordination": []}

    for tag, insts in sorted(drawing.items()):
        if tag not in master and tag in arch:                      # NEW 6: arch schedule as master (flat schema)
            a = arch[tag]; issues = defaultdict(list)
            for inst in insts:
                if not fuzzy_make(inst['make'], a.get('MANUFACTURER', '')):
                    issues[f"Make: submittal '{inst['make']}' vs arch '{a.get('MANUFACTURER')}'"].append(inst['page'])
                elif norm_text(inst['make']) != norm_text(a.get('MANUFACTURER', '')) and inst['make'].split()[0] not in a.get('MANUFACTURER', ''):
                    issues[f"Spelling: submittal '{inst['make']}' vs arch '{a.get('MANUFACTURER')}'"].append(inst['page'])
                am = a.get('MODEL NO.', '')
                am_core = re.sub(r'\(.*?\)|OR SIMILAR', '', am)
                am_core = re.sub(r'^' + re.escape(inst['make'].split()[0]) + r'\s*', '', am_core.strip(), flags=re.I) if inst['make'] else am_core
                if not model_match(inst['model'], am_core):
                    issues[f"Model: submittal '{inst['model']}' vs arch '{am}'"].append(inst['page'])
                if not finish_eq(inst['finish'], a.get('FINISH', '')):
                    issues[f"Finish: submittal '{inst['finish']}' vs arch '{a.get('FINISH')}'"].append(inst['page'])
            rep["arch_schedule_checks"].append({"tag": tag, "arch_schedule": a["schedule"], "arch_section": a["section"],
                "status": "MISMATCH" if issues else "MATCH", "issues": {k: sorted(set(v)) for k, v in issues.items()},
                "mods": sorted({i['mod'] for i in insts}), "arch_remarks": next((v for k, v in a.items() if "REMARK" in k.upper()), "")})
            continue
        if tag not in master:
            rep["missing_from_master"].append({"tag": tag, "pages": sorted({i['page'] for i in insts}),
                "mods": sorted({i['mod'] for i in insts}), "make": insts[0]['make'], "model": insts[0]['model'],
                "comments": insts[0]['comments'],
                "note": "Not in Plumbing Fixture Schedule P501 - verify against Architectural/Equipment schedule or PMWB spec."})
            continue
        m = master[tag]; comps = m.get("COMPONENTS", [])
        groups, matched_detail = defaultdict(list), []
        for inst in insts:
            # pick component by comment role first, then best make/model score (original best-comp idea)
            want = next((r for k, r in COMMENT_TO_ROLE.items() if k in inst['comments'].upper()), None)
            cands = [c for c in comps if c['role'] == want] or comps
            best = min(cands, key=lambda c: (not fuzzy_make(inst['make'], c['manufacturer'])) + (not model_match(inst['model'], c['model'] or c['manufacturer'])))
            res = verify(tag, inst, best)
            key = (best['role'], inst['make'], inst['model'])
            if res["is_discrepancy"]:
                groups[f"[{best['role']}] Submittal '{inst['make']} {inst['model']}' vs P501 '{best['manufacturer']} {best['model']}' - {res['reasoning']}"].append(inst['page'])
            else:
                matched_detail.append(key)
            # NEW 3 finish
            mf = master_finish(best); sf = inst['finish'].upper()
            if mf and sf and not mf.startswith('WHITE (') and mf not in sf and sf not in mf:
                rep["finish_findings"].append({"tag": tag, "component": best['role'], "page": inst['page'], "mod": inst['mod'],
                    "submittal_finish": inst['finish'], "p501_finish": mf,
                    "note": f"Model suffix '{norm_model(best['model'])[-2:]}' typically denotes polished chrome (CP)." if norm_model(best['model']).endswith('CP') else ""})
        if groups:
            rep["information_mismatches"].append({"tag": tag, "issues": {k: sorted(set(v)) for k, v in groups.items()}})
        else:
            rep["successfully_matched"].append({"tag": tag, "fixture": m["FIXTURE"],
                "components_checked": sorted({f"{r}: {mk} {md}" for r, mk, md in matched_detail}),
                "pages": sorted({i['page'] for i in insts}), "mods": sorted({i['mod'] for i in insts})})

    # NEW 7: submittal finish vs architectural PF finish for P501 tags
    for tag, insts in drawing.items():
        for pf in pf_by_p501.get(tag, []):
            item = pf.get("ITEM", "").upper()
            kind = "FAUCET" if "FAUCET" in item else "SINK"
            for inst in insts:
                if kind not in inst['comments'].upper(): continue
                if set(norm_text(pf.get('FINISH', ''))) & MATERIAL_WORDS: continue   # material, not a finish colour
                if not finish_eq(inst['finish'], pf.get('FINISH', '')):
                    rep["finish_findings"].append({"tag": tag, "component": kind, "page": inst['page'], "mod": inst['mod'],
                        "submittal_finish": inst['finish'], "arch_finish": f"{pf['TAG']} {pf.get('FINISH')}", "source": "Arch AE620"})
    # NEW 8: architectural PF -> P501 cross-reference coordination (independent of submittal)
    for p501tag, pfs in pf_by_p501.items():
        if p501tag not in master:
            for pf in pfs:
                rep["arch_vs_p501_coordination"].append({"arch_tag": pf['TAG'], "refers_to": p501tag, "issue": f"{p501tag} does not exist on P501"})
            continue
        fx = next((c for c in master[p501tag]['COMPONENTS'] if c['role'] == 'FIXTURE'), {})
        fdesc = (fx.get('description', '') + " " + master[p501tag]['FIXTURE']).upper()
        for pf in pfs:
            item, pdesc = pf.get("ITEM", "").upper(), pf.get("DESCRIPTION", "").upper()
            if "FAUCET" in item: continue
            probs = []
            pm = "UNDER" if "UNDER" in pdesc else ("DROP" if "DROP" in pdesc else "")
            mm_ = "UNDER" if "UNDER" in fdesc else ("DROP" if "DROP IN" in fdesc else "")
            if pm and mm_ and pm != mm_: probs.append(f"mounting: arch '{pm}MOUNT' vs P501 '{mm_}'")
            pd, md = dims(pdesc), dims(fdesc)
            if len(pd) == 3 and len(md) == 3 and any(abs(x - y) > 1.5 for x, y in zip(pd, md)):
                probs.append(f"size: arch ~{pd} in vs P501 {md} in")
            if "ACCESSIBLE" in item and "ACCESSIBLE" not in master[p501tag]['FIXTURE'].upper():
                probs.append(f"arch item is ACCESSIBLE but {p501tag} on P501 is '{master[p501tag]['FIXTURE']}'")
            if probs:
                rep["arch_vs_p501_coordination"].append({"arch_tag": pf['TAG'], "arch_item": pf.get('ITEM'), "refers_to": p501tag,
                    "p501_fixture": master[p501tag]['FIXTURE'], "issues": probs})

    g = {}
    for f in rep["finish_findings"]:
        src = f.get("arch_finish") and "Arch AE620 " + f["arch_finish"] or "P501 " + f.get("p501_finish", "")
        k = (f["tag"], f["component"], f["submittal_finish"], src)
        g.setdefault(k, {"tag": f["tag"], "component": f["component"], "submittal_finish": f["submittal_finish"],
                         "reference": src, "note": f.get("note", ""), "pages": [], "mods": set()})
        g[k]["pages"].append(f["page"]); g[k]["mods"].add(f["mod"])
    rep["finish_findings"] = [{**v, "mods": sorted(v["mods"])} for v in g.values()]

    # NEW 2 cross-page consistency
    for tag, insts in drawing.items():
        byc = defaultdict(set)
        for i in insts: byc[i['comments'].upper()].add((i['make'], norm_model(i['model']), i['finish'], i['model']))
        for comment, vals in byc.items():
            if len({(a, b, c) for a, b, c, _ in vals}) > 1:
                det = defaultdict(list)
                for i in insts:
                    if i['comments'].upper() == comment: det[f"{i['make']} | {i['model']} | {i['finish']}"].append(i['page'])
                rep["cross_page_inconsistencies"].append({"tag": tag, "item": comment, "variants": {k: sorted(set(v)) for k, v in det.items()}})

    # NEW 4 free-text callouts on submittal drawings (outside schedules). Text is whitespace-collapsed
    # because CAD labels wrap mid-token (e.g. 'K-527\n6-3').
    all_master_models = {norm_model(c['model']): (t, c) for t, it in master.items() for c in it['COMPONENTS'] if c['model']}
    for pg, t in page_text.items():
        compact = re.sub(r'\s+', '', t.upper())
        for mm in re.finditer(r'K-\d{4}-\d', compact):
            ctx = compact[max(0, mm.start() - 30):mm.start()]
            if ctx.endswith("KOHLER"): continue                      # schedule row, already checked
            series = next((w for w in ("VERSE", "VAULT") if ctx.endswith(w)), "")
            callout = (("KITCHEN SINK " if "KITCHENSINK" in ctx else "") + (series + " " if series else "") + mm.group(0)).strip()
            nm = norm_model(mm.group(0))
            if nm not in all_master_models:
                close = difflib.get_close_matches(nm, list(all_master_models), n=1, cutoff=0.6)
                ct = all_master_models[close[0]] if close else None
                rep["drawing_callout_findings"].append({"page": pg, "mod": page_mod.get(pg), "callout": callout,
                    "issue": "Model number on drawing label does not exist in P501",
                    "closest_p501": f"{ct[0]} = {ct[1]['manufacturer']} {ct[1]['model']}" if ct else None})
            elif series:
                t2, c2 = all_master_models[nm]
                if series not in c2['manufacturer'].upper():
                    rep["drawing_callout_findings"].append({"page": pg, "mod": page_mod.get(pg), "callout": callout,
                        "issue": f"Series name on label differs from P501 for {t2} ('{c2['manufacturer']} {c2['model']}')"})
    rep["drawing_callout_findings"] = list({(d['page'], d['callout']): d for d in rep["drawing_callout_findings"]}.values())

    # NEW 5 mounting type: submittal notes 'DROP-IN SINK' near a tag vs master description
    for pg, t in page_text.items():
        if re.search(r'DROP-IN\s+SINK', t):
            for tag in sorted(set(re.findall(r'\b(KS-\d|HS-\d|L-\d)\b', t))):
                if tag in master:
                    d = " ".join(c['description'] for c in master[tag]['COMPONENTS'] if c['role'] == 'FIXTURE').upper()
                    mt = "UNDERCOUNTER" if "UNDERCOUNTER" in d else ("DROP IN" if "DROP IN" in d else "")
                    if mt == "UNDERCOUNTER":
                        rep["mounting_findings"].append({"tag": tag, "page": pg, "mod": page_mod.get(pg),
                            "submittal": "Architect note treats sink as DROP-IN (countertop lowered to 33-5/8\")",
                            "p501": f"{tag} specified UNDERCOUNTER MOUNT", "impact": "Countertop height / ADA knee clearance assumption may be wrong."})
    mf = {}
    for d in rep["mounting_findings"]:
        mf.setdefault(d['tag'], {**d, "pages": []})["pages"].append(d['page'])
    rep["mounting_findings"] = [{k: v for k, v in d.items() if k != 'page'} for d in mf.values()]

    rep["master_tags_not_in_submittal"] = sorted(set(master) - set(drawing))
    rep["summary"] = {"submittal_tags": len(drawing), "matched": len(rep["successfully_matched"]),
        "mismatched": len(rep["information_mismatches"]), "missing_from_master": len(rep["missing_from_master"]),
        "finish_findings": len(rep["finish_findings"]), "cross_page_inconsistencies": len(rep["cross_page_inconsistencies"]),
        "drawing_callout_findings": len(rep["drawing_callout_findings"]), "mounting_findings": len(rep["mounting_findings"]),
        "arch_schedule_checks": len(rep["arch_schedule_checks"]), "arch_vs_p501_coordination": len(rep["arch_vs_p501_coordination"]),
        "verifier": "Qwen (OpenRouter)" if API_KEY else "local rule-based (no API key)"}
    out = os.path.join(os.path.dirname(extracted_paths[0]), "Deterministic_QC_Report.json")
    json.dump(rep, open(out, "w"), indent=2)
    print(json.dumps(rep["summary"], indent=2)); print("Report ->", out)
    return rep

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--drawing_json", required=True); ap.add_argument("--table_json", required=True, nargs="+")
    ap.add_argument("--submittal_pdf"); ap.add_argument("--arch_json", help="task3_extractor output for the Arch set")
    a = ap.parse_args()
    check(a.drawing_json, a.table_json, a.submittal_pdf, a.arch_json)

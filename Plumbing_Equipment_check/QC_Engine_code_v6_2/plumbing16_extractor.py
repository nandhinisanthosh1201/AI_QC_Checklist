"""Port of project plumbing16_extractor.py (P501-style nested fixture schedule).
CHANGES vs project version (marked FIX):
  1. Row-boundary threshold is adaptive: >= 90% of the table's own top-border width
     (was hard-coded > 2500px, which only fit one specific page export).
  2. Words outside the table's x-extent are ignored (other tables on the same sheet).
  3. 'MODEL' detection also catches 'BASIN MODEL K-…' / 'FAUCETS MODEL' / '"MODEL D D11515"' lines.
Usage: python plumbing16_extractor.py --pdf P501.pdf --out out/extracted_schedules.json
"""
import pdfplumber, json, os, re, argparse
from collections import defaultdict

ROLE_MARKERS = ["FIXTURE:", "SUPPORT CARRIER:", "FLUSH VALVE:", "SEAT:", "FAUCET:",
                "TEMPERING VALVE:", "DISPOSER:", "VALVE:", "MIXING VALVE:"]
SPEC_COLUMN_KEYWORDS = ["TRAP", "WASTE", "VENT", "HW", "CW", "PRESS", "GPF", "GPM", "FLOW", "MOUNTING"]
DESIGN_COLUMN_KEYWORDS = ["MANUFACTURER", "MAKE", "MODEL", "DESCRIPTION", "REMARKS", "BASIS"]

def column_type(h):
    h = h.upper()
    if "TAG" in h and len(h) < 10: return "TAG"
    if "FIXTURE" in h: return "FIXTURE"
    if any(k in h for k in SPEC_COLUMN_KEYWORDS): return "SPEC"
    if any(k in h for k in DESIGN_COLUMN_KEYWORDS): return "DESIGN"
    return "OTHER"

def get_lines(ws):
    lines = defaultdict(list)
    for w in ws: lines[round(w['top'] / 3) * 3].append(w)
    return [(y, " ".join(w['text'] for w in sorted(lines[y], key=lambda w: w['x0']))) for y in sorted(lines)]

def join_lines(l): return re.sub(r'\s+', ' ', " ".join(t for _, t in l)).strip()

MODEL_RE = re.compile(r'(^|\s|")(MODEL|FIGURE)\b', re.I)

def extract_table(pdf_path, out_path, title="PLUMBING FIXTURES", page_index=0):
    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[page_index]
        words = page.extract_words(keep_blank_chars=False, x_tolerance=2, y_tolerance=3)
        tag_word = next(w for w in words if w['text'].upper() == "TAG")
        header_y = tag_word['top']
        header_words = sorted([w for w in words if abs(w['top'] - header_y) < 25], key=lambda w: w['x0'])
        header_bottom_y = max(w['bottom'] for w in header_words)

        # FIX 1/2: table extent from horizontal borders just above the header
        h_by_y = {}
        for e in page.edges:
            if e.get('height', 0) < 2:
                y = round(e['top']); k = next((ey for ey in h_by_y if abs(ey - y) <= 2), y)
                h_by_y.setdefault(k, []).append((e['x0'], e['x1']))
        tot = {y: sum(b - a for a, b in segs) for y, segs in h_by_y.items()}
        top_ys = [y for y in tot if header_y - 120 < y < header_y]
        table_w = max(tot[y] for y in top_ys)
        ty = max(top_ys, key=lambda y: tot[y])
        TX0 = min(a for a, b in h_by_y[ty]); TX1 = max(b for a, b in h_by_y[ty])
        words = [w for w in words if TX0 - 2 <= (w['x0'] + w['x1']) / 2 <= TX1 + 2]
        header_words = [w for w in header_words if TX0 - 2 <= w['x0'] <= TX1 + 2]

        v = sorted(set(round(e['x0']) for e in page.edges if e.get('width', 0) < 2 and e.get('height', 0) > 10
                       and e['top'] <= header_y + 10 and e['bottom'] >= header_y - 10 and TX0 - 2 <= e['x0'] <= TX1 + 2))
        spans = [(v[i], v[i + 1]) for i in range(len(v) - 1)]
        if v[-1] < TX1 - 5: spans.append((v[-1], TX1))
        col_defs = []
        for xs, xe in spans:
            cw = [w for w in header_words if xs <= (w['x0'] + w['x1']) / 2 < xe]
            if not cw: continue
            txt = re.sub(r'\s+', ' ', " ".join(w['text'] for w in sorted(cw, key=lambda w: (w['top'], w['x0'])))).strip()
            col_defs.append({"header": txt, "ctype": column_type(txt), "x_start": xs, "x_end": xe})
        for c in col_defs: print(f"  Col [{c['ctype']:7s}] '{c['header']}' x={c['x_start']}->{c['x_end']}")

        tag_col = next(c for c in col_defs if c['ctype'] == "TAG")
        # FIX 5: header bottom = first physical border under the TAG header (not the ±25px word band)
        tcx = (tag_col['x_start'] + tag_col['x_end']) / 2
        under = [y for y, segs in h_by_y.items() if y > tag_word['bottom'] and any(a - 2 <= tcx <= b + 2 for a, b in segs)]
        if under: header_bottom_y = min(header_bottom_y, min(under))
        TAGP = re.compile(r'[A-Z]+-\d+')
        tag_lines = [(y, t) for y, t in get_lines([w for w in words if w['top'] > header_bottom_y and tag_col['x_start'] <= w['x0'] < tag_col['x_end']]) if TAGP.search(t)]

        # FIX 1: a true row border spans BOTH the TAG column and the last column
        lastc = col_defs[-1]
        def covers(segs, x): return any(a - 2 <= x <= b + 2 for a, b in segs)
        major = sorted(y for y, segs in h_by_y.items() if y > header_bottom_y - 10
                       and covers(segs, (tag_col['x_start'] + tag_col['x_end']) / 2)
                       and covers(segs, (lastc['x_start'] + lastc['x_end']) / 2))
        rows = []
        for yy, tt in tag_lines:
            ys = [h for h in major if h <= yy]; ye = [h for h in major if h > yy + 10]
            rows.append({"tag": tt.strip(), "y_start": ys[-1] if ys else header_bottom_y,
                         "y_end": ye[0] if ye else yy + 250, "cells": {c['header']: [] for c in col_defs}})
        for w in words:
            if w['top'] < header_bottom_y: continue
            r = next((r for r in rows if r['y_start'] <= w['top'] < r['y_end']), None)
            if not r: continue
            xc = (w['x0'] + w['x1']) / 2
            c = next((c for c in col_defs if c['x_start'] <= xc < c['x_end']), None)
            if c: r['cells'][c['header']].append(w)

        fixture_col = next((c for c in col_defs if c['ctype'] == "FIXTURE"), None)
        spec_cols = [c for c in col_defs if c['ctype'] == "SPEC"]
        design_cols = [c for c in col_defs if c['ctype'] == "DESIGN"]
        mfg_col = next((c for c in design_cols if "MANUFACTURER" in c['header'].upper() or "BASIS" in c['header'].upper()), None)
        desc_col = next((c for c in design_cols if "DESCRIPTION" in c['header'].upper() or "REMARKS" in c['header'].upper()), None)

        def clean(t):
            for m in ROLE_MARKERS: t = t.replace(m, "").replace(m.title(), "")
            return re.sub(r'\s+', ' ', t.replace('', '')).strip()

        items = []
        for r in rows:
            m = re.search(r'([A-Z]+-\d+(?:\s*\(.*?\))?)', r['tag']); tag = m.group(1).strip() if m else r['tag']
            fixture = join_lines(get_lines(r['cells'][fixture_col['header']])) if fixture_col else ""
            specs = {sc['header'].lower().replace(" ", "_").replace("&", "and"): join_lines(get_lines(r['cells'][sc['header']])) for sc in spec_cols}
            ml = get_lines(r['cells'][mfg_col['header']]) if mfg_col else []
            dl = get_lines(r['cells'][desc_col['header']]) if desc_col else []
            # FIX 4: slice sub-components by the physical sub-row divider lines drawn inside the
            # design columns (geometry first); fall back to the original role-marker logic.
            mx = (mfg_col['x_start'] + mfg_col['x_end']) / 2 if mfg_col else None
            dividers = sorted(y for y, segs in h_by_y.items() if mfg_col and r['y_start'] + 3 < y < r['y_end'] - 3
                              and covers(segs, mx))
            edges_ = [r['y_start']] + dividers + [r['y_end']]
            bands = [(edges_[i], edges_[i + 1]) for i in range(len(edges_) - 1)]
            comps = []
            for ys, ye in bands:
                bl = [t for y, t in ml if ys <= y < ye]
                if not bl and not [t for y, t in dl if ys <= y < ye]: continue
                joined = " ".join(bl).upper()
                role = next((mk.rstrip(':') for mk in ROLE_MARKERS if mk in joined), "FIXTURE" if not comps else "COMPONENT")
                mfg = model = ""; want_model = False
                for t in bl:
                    t = clean(t)
                    if not t: continue
                    mm = MODEL_RE.search(t)
                    if mm:
                        pre = t[:mm.start()].strip(' "'); rest = t[mm.end():].strip(' "')
                        if pre: mfg += pre + " "
                        if rest: model += rest + " "
                        else: want_model = True
                    elif (want_model or role != "FIXTURE") and not model and re.match(r'^[#A-Z0-9][A-Z0-9\-\.#]*\d[A-Z0-9\-\.#]*$', t):
                        model += t + " "; want_model = False
                    else:
                        mfg += t + " "
                desc = " ".join(clean(t) for y, t in dl if ys <= y < ye)
                comps.append({"role": role, "manufacturer": clean(mfg), "model": clean(model).replace(" ", "") if model else "",
                              "description": clean(desc)})
            print(f"  [ROW {tag}] {[c['role'] for c in comps]}")
            items.append({"TAG": tag, "FIXTURE": fixture, "SPECS": {k: v.replace('', '').strip() for k, v in specs.items()}, "COMPONENTS": comps})

        for i in range(1, len(items)):
            cur, prev = items[i], items[i - 1]; var = False
            if not cur["FIXTURE"]: cur["FIXTURE"] = prev["FIXTURE"]; var = True
            elif cur["FIXTURE"].startswith("("): cur["FIXTURE"] = prev["FIXTURE"].split("(")[0].strip() + " " + cur["FIXTURE"]; var = True
            if var and not "".join(cur["SPECS"].values()).strip(): cur["SPECS"] = prev["SPECS"].copy()

        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        json.dump({title: {"GENERAL": items}}, open(out_path, "w"), indent=2)
        print(f"[SUCCESS] {len(items)} tags -> {out_path}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="PLUMBING FIXTURES"); ap.add_argument("--page", type=int, default=1)
    a = ap.parse_args()
    extract_table(a.pdf, a.out, a.title, a.page - 1)

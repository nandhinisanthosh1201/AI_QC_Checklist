"""
text_submittal.py - text-mode submittal reader (for submittals delivered as plain text, e.g. 'X.pdf.txt').

No geometry is available, so:
  * pages are reconstructed from the title-block footer that every sheet carries (CAD file path line with
    '.dwg', 'JOB #:' / 'MOD #:' block); the sheet number is the token printed in front of the company street
    address, and the MOD number comes from the MOD # value line or 'Mod NN' in the CAD file name;
  * schedule rows are parsed from the line after '<X> SCHEDULE' + header line, splitting
    TAG | MAKE | MODEL | FINISH | COMMENTS by token rules (model = first token with a digit, or TBD);
  * stacked fractions flattened by text extraction ('213' / '8') are rebuilt as 21-3/8".
Pages are returned in the same dict shape as qc_engine.scan_pdf, with synthetic word boxes
(y = line number, x = token order) so the tag index and context logic keep working.
"""
import os, re

FOOTER_RE = re.compile(r'\.dwg\b.*©|©.*\.dwg', re.I)
ADDR_RE = re.compile(r'^(\S*?)(\d{3,5} [A-Z0-9 .]+ (?:ROAD|RD|STREET|ST|AVE|AVENUE|BLVD|DRIVE|DR|WAY|LANE|LN)\b.*)$')
SHEET_TOKEN = re.compile(r'^(?:[A-Z]{1,4}\.?\d{0,3}(?:\.\d{1,3})?|\d{1,3}\.\d{1,3})$')
TITLE_RE = re.compile(r'^(?P<t>[A-Z &/]*(?:PLUMBING|FIXTURE|EQUIPMENT|APPLIANCE|ACCESSOR\w*|SPECIALT\w*)[A-Z &/]*SCHEDULE.*)$')
HDR_RE = re.compile(r'\b(TAG|MARK)\b.*\bMAKE|MANUFACTURER\b', re.I)
TAG_CELL = re.compile(r'^(?:[A-Z]{1,4}-?\d{1,3}[A-Z]?(?:\.\d{1,2})?|\d{1,3}[A-Z]{1,2}|[A-Z]{2,4})(?:\s*[/&]\s*[A-Z]{1,4}-?\d{1,3}[A-Z]?)*$')
FINISH_WORDS = {"STAINLESS", "STEEL", "CHROME", "POLISHED", "SATIN", "BRUSHED", "WHITE", "BLACK", "NICKEL", "MATTE", "BRONZE",
                "TBD", "BISCUIT", "BONE", "GOLD", "BRASS", "PVD", "VIBRANT", "CP", "SS", "N/A", "NA", "-", "ALMOND", "GRAY", "GREY",
                "COTTON", "OIL", "RUBBED", "GLOSS", "SPECIAL", "ALUMINUM", "ENAMEL", "PORCELAIN", "VITREOUS", "CHINA"}
NOT_TAG = {"TAG", "MARK", "NOTE", "NOTES", "ARCH", "SIM", "TYP", "TBD", "QTY", "MM-A", "SS-A", "PL-A", "PL-B", "PL-C"}

def _frac_lines(lines):
    """rebuild stacked fractions: '213','8' -> 21-3/8 ; returns list of (line_no, value)"""
    out = []
    for i in range(len(lines) - 1):
        a, b = lines[i].strip(), lines[i + 1].strip()
        ma = re.fullmatch(r'(?:Ø|R)?(\d{2,4})', a.split()[-1]) if a else None
        mb = re.match(r'^(2|4|8|16)\b', b)
        if ma and mb:
            n, den = ma.group(1), int(mb.group(1))
            for k in (1, 2):                                    # numerator = last 1 (or 2) digits
                if len(n) > k and 0 < int(n[-k:]) < den and int(n[-k:]) % 2 == 1:
                    out.append((i, int(n[:-k]) + int(n[-k:]) / den, a.split()[-1].startswith("Ø"))); break
        m = re.search(r'(\d+)-(\d+)/(\d+)', a)
        if m: out.append((i, int(m.group(1)) + int(m.group(2)) / int(m.group(3)), "Ø" in a))
    return out

def scan_txt(path, label="SUBMITTAL"):
    L = open(path, encoding="utf-8", errors="ignore").read().split("\n")
    fshort = os.path.basename(path)[:40]
    head = "\n".join(L[:400])
    dm = re.search(r'Submittal Date:.*?(\d{2}/\d{2}/\d{4})', head, re.S)
    sub_date = f"{dm.group(1)[6:]}{dm.group(1)[:2]}{dm.group(1)[3:5]}" if dm else ""
    anchors = [i for i, l in enumerate(L) if FOOTER_RE.search(l)]
    # company address printed right after the sheet number ('14.155640 WEST END ROAD ...'): find the tail common
    # to most footers, the sheet number is whatever precedes it
    addr = [L[j].strip() for a in anchors for j in range(max(a - 8, 0), a) if ADDR_RE.match(L[j].strip())]
    from collections import Counter
    tails = Counter(t for l in set(addr) for t in {l[i:] for i in range(len(l)) if l[i].isdigit() and (i == 0 or not l[i-1].isdigit() or True)})
    tails = [t for t, c in tails.items() if c >= max(2, len(set(addr)) * 0.5) and len(t) >= 10]
    TAIL = max(tails, key=len) if tails else None
    pages = []
    for k, a in enumerate(anchors):
        sheet = ""
        for j in range(a - 1, max(a - 8, -1), -1):
            ln = L[j].strip()
            core = " ".join(TAIL.split()[:3]) if TAIL else None
            if core and core in ln and ln.index(core) > 0:
                sheet = ln[:ln.index(core)].strip(); break
            m = ADDR_RE.match(ln)
            if m and SHEET_TOKEN.match(m.group(1) or "-"): sheet = m.group(1); break
            if m: break
        mod = ""
        mm = re.search(r'\bMod[ _](\d+)\b', L[a])
        if mm: mod = f"MOD {mm.group(1)}"
        else:
            for j in range(a, min(a + 20, len(L))):
                v = re.match(r'^(\d{1,3}) \d{1,2}$', L[j].strip())
                if v and "MOD #:" in "\n".join(L[a:j]): mod = f"MOD {v.group(1)}"; break
        start = 0 if k == 0 else anchors[k - 1] + 1
        # text printed before this footer that follows the previous page's tables belongs here; keep it simple:
        # page k = lines (previous footer, next footer) - schedules (which follow the footer) are attributed to it
        end = anchors[k + 1] if k + 1 < len(anchors) else len(L)
        seg_lo = (anchors[k - 1] + (a - anchors[k - 1]) // 2) if k else 0
        seg_hi = (a + (end - a) // 2) if k + 1 < len(anchors) else len(L)
        seg_hi = max(seg_hi, _table_end(L, a, end))
        words = []
        for ln in range(seg_lo, seg_hi):
            for t, tok in enumerate(L[ln].split()):
                words.append((t * 20.0, ln * 10.0, t * 20.0 + 15, ln * 10.0 + 8, tok))
        pages.append({"page": len(pages) + 1, "lp": len(pages) + 1, "file": fshort, "path": path, "sheet": sheet or f"p{k+1}",
                      "words": words, "text": "\n".join(L[seg_lo:seg_hi]), "mod": mod if label == "SUBMITTAL" else "",
                      "disc": label, "w": 0, "h": 0, "rot": 0, "sub_date": sub_date, "superseded": False,
                      "text_after": "\n".join(L[a:end]), "lines": (seg_lo, seg_hi), "anchor": a, "dims": _frac_lines(L[seg_lo:seg_hi]), "textmode": True})
    print(f"  [scan] {label:9s} {fshort}: {len(pages)} pages (text mode)" + (f" (submittal date {sub_date})" if sub_date else ""))
    return {"label": label, "paths": [path], "pages": pages, "lines_all": L}

def _table_end(L, a, end):
    """last line of any schedule that starts after footer a (before the next footer)"""
    last = a
    for i in range(a, end):
        if TITLE_RE.match(L[i].strip()): last = max(last, i + 12)
    return min(last, end)

def split_row(line):
    toks = line.split()
    if len(toks) < 3: return None
    # tag cell may be 'LV-1/P5' or 'KS-1 & KS-2'
    n = 1
    while n + 1 < len(toks) and toks[n] in ("&", "/"): n += 2
    tag = " ".join(toks[:n])
    if not TAG_CELL.match(tag.replace(" ", "")) and not TAG_CELL.match(tag): return None
    if tag in NOT_TAG: return None
    rest = toks[n:]
    if rest and rest[0] == "TBD":
        make, i = "TBD", 1
    else:
        i = next((j for j, t in enumerate(rest) if re.search(r'\d', t) or t == "TBD"), None)
        if i is None or i == 0: return None
        make = " ".join(rest[:i])
    if i >= len(rest): return None
    model = rest[i]; i += 1
    while i < len(rest) and re.fullmatch(r'[A-Z0-9][A-Z0-9.\-/]*\d[A-Z0-9.\-/]*', rest[i]) and rest[i] not in FINISH_WORDS:
        model += " " + rest[i]; i += 1
    fin = []
    while i < len(rest) and (rest[i] in FINISH_WORDS or (fin and rest[i] in ("&", "/"))):
        fin.append(rest[i]); i += 1
    return {"tag_cell": tag, "make": make, "model": model, "finish": " ".join(fin), "comments": " ".join(rest[i:])}

def extract_rows(sub):
    L = sub["lines_all"]; rows = []
    anchors = [p["anchor"] for p in sub["pages"]]
    def page_for(i):
        seg = [p for p in sub["pages"] if p["lines"][0] <= i < p["lines"][1]]
        if seg: return seg[0]
        prev = [p for p in sub["pages"] if p["anchor"] <= i]
        return prev[-1] if prev else sub["pages"][0]
    for i, l in enumerate(L):
        m = TITLE_RE.match(l.strip())
        if not m or i + 1 >= len(L) or not HDR_RE.search(L[i + 1]): continue
        title = m.group("t").strip(); stype = "equipment" if re.search(r'EQUIPMENT|APPLIANCE', title) else "plumbing"
        p = page_for(i); j = i + 2; cur = None
        while j < len(L):
            s = L[j].strip()
            r = split_row(s) if s else None
            if r:
                cur = dict(r); cur.update({"page": p["page"], "lp": p["lp"], "file": p["file"], "sheet": p["sheet"], "mod": p["mod"],
                                           "superseded": p["superseded"], "schedule": title, "type": stype, "line": j})
                rows.append(cur)
            elif cur and s and re.fullmatch(r"[A-Z][A-Z /&()\-'.]{2,40}", s) and not TITLE_RE.match(s) and len(s.split()) <= 5 \
                    and not re.search(r'SCALE|ARCH REF|NOTE|MATERIALS|HARDWARE', s):
                cur["comments"] = (cur["comments"] + " " + s).strip()      # wrapped comment line
            else:
                break
            j += 1
    return rows

ARF_PLUMB = re.compile(r'\b(?:SINKS?|FAUCETS?|LAV(?:ATORY|ATORIES)?|PLUMBING|FIXTURES?|DRAIN|DISPENSERS?|EYEWASH|BOTTLE FILLER|DRINKING FOUNTAIN|P-TRAP|TRAP|WATER HEATER|ICE MAKER|DISHWASHER|APPLIANCES?|EQUIPMENT)\b', re.I)

def arf_items(pages, tags=()):
    """Architect Response Form bullets that concern plumbing / fixtures (or mention a scheduled tag)."""
    items = []
    for p in pages:
        t = p["text"] + "\n" + p.get("text_after", "")
        if not re.search(r'ARCHITECT RESPONSE', t, re.I) or p["sheet"] not in ("ARF",) and not re.search(r'^ARF', p["sheet"]) and "textmode" in p and False: continue
        if not re.search(r'ARCHITECT RESPONSE|RESPONSE FORM', p["text"], re.I) and p["sheet"] != "ARF": continue
        cur_mod, buf = "GLOBAL", None
        for raw in t.split("\n"):
            s = raw.strip()
            mh = re.match(r'^((?:MOD \d+|SECTIONS?|DETAILS?|ELEVATIONS?|FP\.?\d*)\b)\s*(\(.*\))?$', s)
            if mh:
                if buf: items.append(buf)
                buf = None; cur_mod = mh.group(1) + (" " + mh.group(2) if mh.group(2) else ""); continue
            if s.startswith("•"):
                if buf: items.append(buf)
                buf = {"mod": cur_mod, "text": s.lstrip("• ").strip(), "page": p}
            elif buf and s and buf.get("n", 0) < 6 and not re.search(r'WEST END ROAD|\.dwg|JOB #|MOD #|REV:|REL:|SITE ADDRESS|NAAWS|^STREET|^CITY', s):
                if re.fullmatch(r'[A-Z0-9 ,.&/\'"()\-:;#%]+', s): buf["text"] += " " + s; buf["n"] = buf.get("n", 0) + 1
                else: items.append(buf); buf = None
            elif buf:
                items.append(buf); buf = None
        if buf: items.append(buf)
        if p["sheet"] == "ARF": break
    out, seen = [], set()
    for it in items:
        txt = re.sub(r'\s+', ' ', it["text"])
        if (ARF_PLUMB.search(txt) or any(re.search(rf'\b{re.escape(t)}\b', txt) for t in tags)) and (it["mod"], txt) not in seen \
                and ("GLOBAL", txt) not in seen:
            seen.add((it["mod"], txt)); out.append({"mod": it["mod"], "text": txt, "page": it["page"]})
    # drop bullets cut short by a page break when the full text is also present
    return [o for o in out if not any(x is not o and x["mod"] == o["mod"] and x["text"].startswith(o["text"]) and len(x["text"]) > len(o["text"]) for x in out)]

"""
run_regression.py - run every project in projects.json through qc_engine.py --auto and check it.

  python run_regression.py                      # run all, compare with baseline, write Regression_Report.xlsx
  python run_regression.py --only CPH_Health_Education_Hub
  python run_regression.py --update-baseline    # accept the current results as the new baseline
  python run_regression.py --reuse              # skip the engine runs, re-check existing outputs

Checks per project
  1. engine exit code and run time
  2. input classification (and expected roles, e.g. DUPLICATE extracts)
  3. extraction volume: submittal rows / tags >= min_rows / min_tags
  4. must_find ground truth (known real issues), must_not_find (known false positives that must stay fixed)
  5. Tag_Source_Matrix field checks
  6. diff against the saved baseline: findings added / removed, severity counts
"""
import argparse, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))

def run_project(name, cfg, indir, out_root, reuse):
    out = os.path.join(out_root, name); os.makedirs(out, exist_ok=True)
    files = [os.path.join(indir, f) for f in cfg["files"]]
    missing = [f for f in files if not os.path.exists(f)]
    if missing: return {"name": name, "ok": False, "error": f"missing inputs: {missing}", "secs": 0}
    t = time.time(); rc = 0; log = ""
    if not reuse or not os.path.exists(os.path.join(out, "QC_Report.json")):
        p = subprocess.run([sys.executable, os.path.join(HERE, "qc_engine.py"), "--auto", *files, "--out", out],
                           capture_output=True, text=True)
        rc, log = p.returncode, p.stdout[-4000:] + p.stderr[-4000:]
        open(os.path.join(out, "engine.log"), "w").write(p.stdout + p.stderr)
    secs = time.time() - t
    if rc != 0: return {"name": name, "ok": False, "error": f"engine exit {rc}: {log[-800:]}", "secs": secs}
    return {"name": name, "ok": True, "secs": secs, "report": json.load(open(os.path.join(out, "QC_Report.json"))), "out": out}

def fkey(f): return f'{f["severity"]} | {f["check"]} | {f["tag"]} | {re.sub(r"\s+", " ", f["detail"])[:220]}'

def match(f, c):
    return (re.search(c["check"], f["check"], re.I) and re.fullmatch(c["tag"], f["tag"]) if c["tag"] in (".*",) or "|" in c["tag"]
            else re.search(c["check"], f["check"], re.I) and (c["tag"] == f["tag"] or c["tag"] in [t.strip() for t in f["tag"].split(",")])) \
           and re.search(c["detail"], f["detail"], re.I)

def evaluate(res, cfg, base):
    checks = []
    def add(kind, desc, ok, info=""): checks.append({"kind": kind, "check": desc, "result": "PASS" if ok else "FAIL", "info": info})
    if not res["ok"]:
        add("run", "engine run", False, res["error"]); return checks, {}
    rep = res["report"]; S = rep["summary"]; F = rep["findings"]
    add("run", "engine run", True, f'{res["secs"]:.0f}s')
    cls = rep["inputs"].get("classification", {})
    for fn, role in cfg.get("expect_role", {}).items():
        add("classify", f"{fn[:50]} -> {role}", cls.get(fn, {}).get("role") == role, cls.get(fn, {}).get("role", "?"))
    add("classify", "every input classified", all(v["role"] != "UNKNOWN" for v in cls.values()) and len(cls) == len(cfg["files"]),
        "; ".join(f'{v["role"]}:{k[:28]}' for k, v in cls.items()))
    add("extract", f'submittal rows >= {cfg["min_rows"]}', S["submittal_schedule_rows"] >= cfg["min_rows"], str(S["submittal_schedule_rows"]))
    add("extract", f'submittal tags >= {cfg["min_tags"]}', S["submittal_tags"] >= cfg["min_tags"], str(S["submittal_tags"]))
    if cfg.get("supersede"):
        add("extract", f'superseded revision detected ({cfg["supersede"]})', any(cfg["supersede"] in n for n in rep["supersede_notes"]), "; ".join(rep["supersede_notes"]))
    for c in cfg["must_find"]:
        hit = [f for f in F if match(f, c)]
        add("must_find", f'{c["check"]} / {c["tag"]} / {c["detail"]}', bool(hit), hit[0]["id"] + " " + hit[0]["detail"][:120] if hit else "not found")
    for c in cfg.get("must_not_find", []):
        hit = [f for f in F if match(f, c)]
        add("must_not_find", f'{c["check"]} / {c["tag"]} / {c["detail"]}', not hit, "; ".join(f["id"] + " " + f["detail"][:80] for f in hit[:3]))
    M = {m["tag"]: m for m in rep["tag_source_matrix"]}
    for c in cfg.get("matrix", []):
        v = str(M.get(c["tag"], {}).get(c["field"], ""))
        add("matrix", f'{c["tag"]}.{c["field"]} ~ /{c["regex"]}/', bool(re.search(c["regex"], v)), v[:100])
    diff = {}
    if base:
        now, old = {fkey(f) for f in F}, set(base["findings"])
        diff = {"added": sorted(now - old), "removed": sorted(old - now)}
        add("baseline", "findings identical to baseline", not diff["added"] and not diff["removed"],
            f'+{len(diff["added"])} / -{len(diff["removed"])}')
        add("baseline", "extraction volume unchanged", base["rows"] == S["submittal_schedule_rows"] and base["tags"] == S["submittal_tags"],
            f'rows {base["rows"]}->{S["submittal_schedule_rows"]}, tags {base["tags"]}->{S["submittal_tags"]}')
    return checks, diff

def write_xlsx(results, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook(); H = PatternFill("solid", fgColor="1F3864"); W = Font(color="FFFFFF", bold=True)
    C = {"PASS": "E2EFDA", "FAIL": "F8CBAD", "HIGH": "F8CBAD", "MEDIUM": "FFE699", "LOW": "E2EFDA"}
    def sheet(ws, header, rows, widths, color_cols=()):
        ws.append(header)
        for c in ws[1]: c.fill = H; c.font = W; c.alignment = Alignment(wrap_text=True)
        for r in rows:
            ws.append(r)
            for ci in color_cols:
                v = str(r[ci]);
                if v in C: ws.cell(ws.max_row, ci + 1).fill = PatternFill("solid", fgColor=C[v])
        for i, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
    ws = wb.active; ws.title = "Overview"
    rows = []
    for r in results:
        rep = r.get("report", {}); S = rep.get("summary", {}); ch = r["checks"]
        nf = sum(1 for c in ch if c["result"] == "FAIL")
        rows.append([r["name"], "PASS" if nf == 0 else "FAIL", f'{sum(1 for c in ch if c["result"] == "PASS")}/{len(ch)}', round(r.get("secs", 0)),
                     S.get("submittal_schedule_rows", ""), S.get("submittal_tags", ""),
                     ", ".join(f"{k} {v}" for k, v in S.get("by_status", {}).items()),
                     S.get("findings", {}).get("HIGH", ""), S.get("findings", {}).get("MEDIUM", ""), S.get("findings", {}).get("LOW", ""),
                     len(r.get("diff", {}).get("added", [])), len(r.get("diff", {}).get("removed", []))])
    sheet(ws, ["Project", "Result", "Checks passed", "Run (s)", "Sub. rows", "Tags", "Tag status", "HIGH", "MEDIUM", "LOW", "+ vs baseline", "- vs baseline"],
          rows, [30, 9, 12, 8, 9, 7, 60, 7, 9, 7, 12, 12], (1,))
    sheet(wb.create_sheet("Checks"), ["Project", "Kind", "Check", "Result", "Info"],
          [[r["name"], c["kind"], c["check"], c["result"], c["info"]] for r in results for c in r["checks"]], [28, 14, 60, 8, 90], (3,))
    sheet(wb.create_sheet("Baseline_Diff"), ["Project", "Change", "Finding"],
          [[r["name"], k, f] for r in results for k in ("added", "removed") for f in r.get("diff", {}).get(k, [])], [28, 10, 150])
    sheet(wb.create_sheet("All_Findings"), ["Project", "ID", "Severity", "Check", "Tag", "Detail", "Where", "MODs"],
          [[r["name"], f["id"], f["severity"], f["check"], f["tag"], f["detail"], f["where"], f["mods"]] for r in results
           for f in r.get("report", {}).get("findings", [])], [26, 7, 9, 32, 12, 100, 40, 14], (2,))
    sheet(wb.create_sheet("All_Tags"), ["Project", "Tag", "Item", "Status", "Defined in Plumbing", "Defined in Arch", "Other", "Verified against", "Submittal sheets", "MODs", "# Findings"],
          [[r["name"], m["tag"], m["description"], m["status"], m["defined_in_plumbing"], m["defined_in_arch"], m["defined_in_other"],
            m["verified_against"], m["submittal_schedule_sheets"], m["submittal_mods"], m["open_findings"]]
           for r in results for m in r.get("report", {}).get("tag_source_matrix", [])], [26, 8, 30, 26, 16, 14, 14, 30, 30, 18, 9])
    sheet(wb.create_sheet("Inputs"), ["Project", "File", "Detected role", "Why"],
          [[r["name"], k, v["role"], v["why"]] for r in results for k, v in r.get("report", {}).get("inputs", {}).get("classification", {}).items()],
          [26, 70, 12, 100])
    wb.save(path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(HERE, "projects.json"))
    ap.add_argument("--out", default="regression_out"); ap.add_argument("--only", nargs="*")
    ap.add_argument("--update-baseline", action="store_true"); ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    cfg = json.load(open(a.config)); P = cfg["projects"]
    names = [n for n in P if not a.only or n in a.only]
    bdir = os.path.join(HERE, "baseline"); os.makedirs(bdir, exist_ok=True); os.makedirs(a.out, exist_ok=True)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda n: run_project(n, P[n], cfg["input_dir"], a.out, a.reuse), names))
    for r in results:
        bp = os.path.join(bdir, r["name"] + ".json")
        base = json.load(open(bp)) if os.path.exists(bp) and not a.update_baseline else None
        r["checks"], r["diff"] = evaluate(r, P[r["name"]], base)
        if a.update_baseline and r["ok"]:
            S = r["report"]["summary"]
            json.dump({"findings": sorted(fkey(f) for f in r["report"]["findings"]), "rows": S["submittal_schedule_rows"], "tags": S["submittal_tags"],
                       "severity": S["findings"]}, open(bp, "w"), indent=1)
        nf = [c for c in r["checks"] if c["result"] == "FAIL"]
        print(f'{"PASS" if not nf else "FAIL"}  {r["name"]:28s} {len(r["checks"]) - len(nf)}/{len(r["checks"])} checks  {r.get("secs", 0):.0f}s')
        for c in nf: print(f'      FAIL {c["kind"]}: {c["check"]} -> {c["info"][:150]}')
    write_xlsx(results, os.path.join(a.out, "Regression_Report.xlsx"))
    json.dump([{k: v for k, v in r.items() if k != "report"} for r in results], open(os.path.join(a.out, "regression_summary.json"), "w"), indent=1)
    print("report:", os.path.join(a.out, "Regression_Report.xlsx"))
    sys.exit(1 if any(c["result"] == "FAIL" for r in results for c in r["checks"]) else 0)

if __name__ == "__main__":
    main()

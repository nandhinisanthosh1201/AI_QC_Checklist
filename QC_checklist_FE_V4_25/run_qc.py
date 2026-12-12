"""CLI: py run_qc.py <drawing.png|.jpg|.pdf> [--out output]"""
import argparse
import json
import os
import sys

from fe_qc.pipeline import run


def main():
    ap = argparse.ArgumentParser(description="Finished End (FE) QC for cabinet shop drawings")
    ap.add_argument("drawing")
    ap.add_argument("--out", default="output")
    ap.add_argument("--no-ocr-dump", action="store_true", help="omit raw OCR text from the JSON")
    ap.add_argument("--all-sides", action="store_true", help="also print concealed sides that passed")
    ap.add_argument("--legacy", action="store_true", help="use original raster classifier")
    ap.add_argument("--no-ocr", action="store_true", help="disable OCR; native PDF text remains enabled")
    ap.add_argument("--dpi", type=int, default=200, help="PDF render resolution")
    a = ap.parse_args()

    rep = run(a.drawing, a.out, legacy=a.legacy, no_ocr=a.no_ocr, dpi=a.dpi)
    if a.no_ocr_dump:
        for p in rep["pages"]:
            p.pop("ocr_text", None)
    path = os.path.join(a.out, os.path.splitext(os.path.basename(a.drawing))[0] + "_fe_qc.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)

    print(f"Overall: {rep['overall_status']}  ->  {path}")
    s = rep["summary"]
    print("  " + ", ".join(f"{k}={v}" for k, v in s.items()))
    for p in rep["pages"]:
        if len(rep["pages"]) > 1:
            print(f"  --- Page {p['page']} ---  markup: {p.get('markup_image')}")
        for e in p["elevations"]:
            print(f"  [{e['view_id']}] {e['title']}  scale={e['detail']['scale_px_per_in']} px/in "
                  f"({e['detail']['scale_source']})")
            for cab in e["cabinets"]:
                print(f"    {cab['cabinet_id']} {cab['zone']:<5} {cab['width_in']:>5}\" wide @ {cab['from_left_in']:>6}\"  "
                      f"{cab['status']}")
                for side in ("left", "right", "bottom"):
                    d = cab[side]
                    if not d:
                        continue
                    if not a.all_sides and d["status"] in ("PASS",) and d["expected_fe"] == "NOT_REQUIRED":
                        continue
                    print(f"        {side:<6}: {d['neighbor']:<19} expected={d['expected_fe']:<12} "
                          f"FE={'Y' if d['actual_fe'] else '-'}  {d['status']}")
            for u in e["unassigned_fe"]:
                print(f"    unmatched FE tag at {u['bbox']}")
        for i in p["issues"]:
            print("  ISSUE:", i)
    return 0 if rep["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

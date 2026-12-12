import argparse,json
from pathlib import Path
from phase2_drawing_extractor import run,dump
from phase3_validation import validate
from qc_markup import annotate
from callout_geometry import mark_geometry
from bubble_qc import check_bubbles
from bubble_terminal import report_bubbles
from generalization import output_root

def main():
    p=argparse.ArgumentParser(description='Drawing vs Scheduling V3.34');p.add_argument('input',type=Path);p.add_argument('--out-dir',type=Path,default=Path('Output/phase3'));p.add_argument('--audit',type=Path,help='Per-document verified evidence JSON (single PDF only)');p.add_argument('--no-markup',action='store_true');p.add_argument('--annotation-style',choices=['minimal','side','leader','numbered'],default='leader');a=p.parse_args()
    if a.input.is_dir() and a.audit:p.error('Audit must be specific to a single PDF')
    paths=sorted(x for x in a.input.iterdir() if x.suffix.lower()=='.pdf') if a.input.is_dir() else [a.input]
    audit=json.loads(a.audit.read_text(encoding='utf-8')) if a.audit else {}
    if audit.get("section_evidence"):
        from batch_runner import fingerprint
        if audit.get("pdf_sha256")!=fingerprint(a.input): raise ValueError("Section audit PDF hash mismatch")
    for source in paths:
        root=output_root(a.out_dir,source); data=run(source,a.out_dir,False); result=validate(data,audit);dump(root/'result.json',data);dump(root/'qc_validation.json',result)
        if not a.no_markup:annotate(source,root/'qc_annotated.pdf',result,a.annotation_style);dump(root/'qc_validation.json',result)
        print('METHOD:',result['method'],'SUMMARY:',result['summary'])
        for f in result['findings']:
            if f['status']!='PASS':print(f"{f['status']} | {f['sheet']} | {f['category']} | {f['code']} | {f['reason']}")
        bubbles=check_bubbles(mark_geometry(data,source),audit)
        dump(root/'batch_bubbles.json',bubbles)
        report_bubbles(bubbles, source.name)
if __name__=='__main__':main()

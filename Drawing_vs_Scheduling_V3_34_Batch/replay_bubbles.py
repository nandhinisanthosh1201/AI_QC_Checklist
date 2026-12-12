import argparse,json
from pathlib import Path
from callout_geometry import mark_geometry
from bubble_qc import check_bubbles
from bubble_terminal import report_bubbles
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Console-only bubble reference replay');p.add_argument('result',type=Path);p.add_argument('--pdf',type=Path,required=True);p.add_argument('--audit',type=Path);p.add_argument('--output',type=Path);a=p.parse_args()
    d=json.loads(a.result.read_text(encoding='utf-8'));audit=json.loads(a.audit.read_text(encoding='utf-8')) if a.audit else {}
    if audit.get("section_evidence"):
        from batch_runner import fingerprint
        if audit.get("pdf_sha256")!=fingerprint(a.pdf): raise ValueError("Section audit PDF hash mismatch")
    result=check_bubbles(mark_geometry(d,a.pdf),audit)
    if a.output: a.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    report_bubbles(result,a.result.name)

"""V3.13 replay: matching original/annotated PDF required for native bubble evidence."""
import argparse,json
from pathlib import Path
import pymupdf as pdf
from phase3_validation import validate
from phase2_drawing_extractor import dump
from supplemental_v312 import supplement
from generalization_v313 import supplement_graphics
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);p.add_argument('--pdf',type=Path,required=True);p.add_argument('--out-dir',type=Path,required=True);a=p.parse_args()
    d=json.loads(a.result.read_text(encoding='utf-8'))
    with pdf.open(a.pdf) as doc:
        if 'v312_supplemental_references' not in d:supplement(d,doc)
        supplement_graphics(d,doc)
    q=validate(d);dump(a.out_dir/'result.json',d);dump(a.out_dir/'qc_validation.json',q);print(q['physical_summary'])

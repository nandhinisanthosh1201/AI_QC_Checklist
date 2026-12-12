"""Replay validation on saved extraction; optional matching PDF supplies new native evidence."""
import argparse,json
from pathlib import Path
import pymupdf as pdf
from phase3_validation_v312 import validate
from phase2_drawing_extractor import dump
from supplemental_v312 import supplement
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);p.add_argument('--pdf',type=Path);p.add_argument('--out-dir',type=Path,required=True);a=p.parse_args()
    d=json.loads(a.result.read_text(encoding='utf-8'))
    if a.pdf:
        with pdf.open(a.pdf) as doc:supplement(d,doc)
    q=validate(d);dump(a.out_dir/'result.json',d);dump(a.out_dir/'qc_validation.json',q);print(q['physical_summary'])

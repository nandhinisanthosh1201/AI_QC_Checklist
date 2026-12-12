"""Replay classification on saved extraction evidence; not a PDF extraction test."""
import argparse,json
from pathlib import Path
from phase3_validation import validate
from phase2_drawing_extractor import dump
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('result',type=Path);p.add_argument('--out-dir',type=Path,required=True)
    a=p.parse_args();data=json.loads(a.result.read_text(encoding='utf-8'));q=validate(data)
    dump(a.out_dir/'result.json',data);dump(a.out_dir/'qc_validation.json',q)
    print('Context summary:',q['summary'],'Physical summary:',q['physical_summary'])

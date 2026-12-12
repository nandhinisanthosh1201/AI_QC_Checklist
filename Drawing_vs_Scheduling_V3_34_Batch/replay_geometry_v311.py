import argparse,json
from pathlib import Path
import pymupdf as pdf
from native_enclosures import refine_page
from generalization_v311 import sanitize,drawing_learning
from phase3_validation import validate
from phase2_drawing_extractor import dump
from qc_markup import annotate

def main():
    a=argparse.ArgumentParser();a.add_argument('result',type=Path);a.add_argument('pdf',type=Path);a.add_argument('--out-dir',type=Path,required=True);args=a.parse_args()
    data=json.loads(args.result.read_text());sanitize(data)
    with pdf.open(args.pdf) as doc:
        if len(doc)!=len(data['pages']):raise ValueError('Page count mismatch')
        for p in data['pages']:
            n=refine_page(doc[p['page']-1],p);print(p['page'],n,flush=True)
    drawing_learning(data);q=validate(data);dump(args.out_dir/'result.json',data);annotate(args.pdf,args.out_dir/'qc_annotated.pdf',q);dump(args.out_dir/'qc_validation.json',q);print(q['summary'],q['physical_summary'],flush=True)
if __name__=='__main__':main()

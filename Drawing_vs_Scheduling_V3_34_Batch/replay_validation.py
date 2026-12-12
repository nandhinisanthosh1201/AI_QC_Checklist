"""Recheck saved extraction with revised view geometry, without rerunning shape extraction."""
import argparse,json
from pathlib import Path
import pymupdf as pdf
from phase2_drawing_extractor import kind,dump
from phase3_validation import validate
from view_geometry import refresh_relationships

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf',type=Path);p.add_argument('result',type=Path);p.add_argument('--out-dir',type=Path,required=True);a=p.parse_args()
    data=json.loads(a.result.read_text(encoding='utf-8'))
    with pdf.open(a.pdf) as doc:
        if len(doc)!=len(data['pages']):p.error('PDF and extraction page counts differ')
        refresh_relationships(data,doc,kind)
    a.out_dir.mkdir(parents=True,exist_ok=True);dump(a.out_dir/'result.json',data);q=validate(data);dump(a.out_dir/'qc_validation.json',q);print(q['summary'])
if __name__=='__main__':main()

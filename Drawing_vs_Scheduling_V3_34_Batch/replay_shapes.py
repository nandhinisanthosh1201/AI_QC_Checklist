"""Reclassify saved polygons or re-extract drawing tags/references using saved schedules."""
import argparse,json,collections
from pathlib import Path
from phase2_drawing_extractor import norm,dump,extract
from phase3_validation import validate,category
from shape_tags import classify
import pymupdf as pdf

def replay(r,source=None):
    cats=collections.defaultdict(set);targets=collections.defaultdict(list)
    for p in r['pages']:
        for t in p['tables']:
            cat=category(t['category'])
            if cat:
                for row in t['rows']:
                    if row.get('label'):cats[norm(row['label'])].add(cat)
        for v in p['views']:
            if v.get('view_id'):targets[p['sheet_id'].upper(),str(v['view_id']).upper()].append(v['id'])
    doc=pdf.open(source) if source else None
    try:
        if doc is not None and len(doc)!=len(r['pages']):raise ValueError('PDF page count differs from extraction')
        for p in r['pages']:
            if p['page_role']!='DRAWING':p['candidates']=[];p['references']=[]
            elif doc is not None:
                p['candidates'],p['references']=extract(doc[p['page']-1],p,set(r['known_schedule_labels']),set(),r['schedule_shape_library'],cats)
                for ref in p['references']:
                    ts=targets[ref['target_sheet'].upper(),ref['target_view'].upper()];ref['target_candidates']=ts;ref['status']='RESOLVED_CANDIDATE' if len(ts)==1 and ref['source_view'] else 'REVIEW_REQUIRED'
                print('Extract',p['page'],len(p['candidates']),flush=True)
            else:
                for t in p['candidates']:
                    if t.get('polygon'):
                        c,st,sc=classify(t['polygon'],t['tag'],r['schedule_shape_library'],cats,t['shape']);t['shape_match']=st;t['shape_score']=sc
                        if c:t['category']=c
            for c in ('MATERIALS','HARDWARE'):p[c]=[t for t in p['candidates'] if t['category']==c]
    finally:
        if doc is not None:doc.close()
    r['summary']['candidates']=dict(collections.Counter(t['status'] for p in r['pages'] for t in p['candidates']))
    r['replay_mode']='FRESH_DRAWING_EXTRACTION_SAVED_SCHEDULES' if source else 'SAVED_POLYGON_RECLASSIFICATION'
    return r

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('result',type=Path);a.add_argument('--pdf',type=Path);a.add_argument('--out-dir',type=Path,required=True);args=a.parse_args()
    r=replay(json.loads(args.result.read_text(encoding='utf-8')),args.pdf);q=validate(r);args.out_dir.mkdir(parents=True,exist_ok=True);dump(args.out_dir/'result.json',r);dump(args.out_dir/'qc_validation.json',q)
    print(q['summary'],collections.Counter(t['shape_match'] for p in r['pages'] for t in p['candidates']),len(q['unresolved_references']),flush=True)
if __name__=='__main__':main()

"""Phase 1B.2: optional PP-StructureV3 adapter, native and hybrid modes.
Requires phase1b_schedule_extractor.py alongside this file.
AI results are experimental; never silently assert completeness.
"""
import argparse, json, re, tempfile, time
from pathlib import Path
from collections import Counter
import pymupdf as pdf
import phase1b_schedule_extractor as native


def area(r): return max(0,r.width)*max(0,r.height)
def overlap(a,b):
    a,b=pdf.Rect(a),pdf.Rect(b)
    return area(a & b)/max(1e-9,min(area(a),area(b)))

def convert_box(raw,sx,sy):
    # PaddleOCR cell coordinates are page-image pixels. Reject other formats.
    if len(raw)==4 and all(isinstance(x,(int,float)) for x in raw):
        x0,y0,x1,y1=raw
    elif len(raw)==8 and all(isinstance(x,(int,float)) for x in raw):
        x0,x1=min(raw[::2]),max(raw[::2]);y0,y1=min(raw[1::2]),max(raw[1::2])
    elif len(raw)>=3 and all(isinstance(x,list) and len(x)==2 for x in raw):
        x0,x1=min(x[0] for x in raw),max(x[0] for x in raw);y0,y1=min(x[1] for x in raw),max(x[1] for x in raw)
    else: raise ValueError('Unsupported cell coordinates')
    r=pdf.Rect(x0*sx,y0*sy,x1*sx,y1*sy)
    if r.is_empty or r.is_infinite: raise ValueError('Invalid cell box')
    return r

def compact(s): return re.sub(r'\s+','',s).casefold()

def parse_ai_page(p, raw, width, height):
    from bs4 import BeautifulSoup
    sx,sy=p.rect.width/width,p.rect.height/height
    blocks,words=native.page_data(p)
    heads=[(pdf.Rect(l['bbox'])*p.rotation_matrix,t) for b in p.get_text('dict',flags=pdf.TEXTFLAGS_TEXT)['blocks'] if 'lines' in b for l in b['lines'] for t in [''.join(s['text'] for s in l['spans']).strip()] if native.GRID_HEADING.fullmatch(native.norm(t))]
    layout=[];warnings=[];tables=[];unclassified=[]
    for b in raw.get('layout_det_res',{}).get('boxes',[]):
        if str(b.get('label','')).lower()!='table':continue
        try: layout.append(dict(bbox=native.box(convert_box(b['coordinate'],sx,sy)),score=b.get('score')))
        except (ValueError,KeyError,TypeError) as e: warnings.append('AI layout box: '+str(e))
    for i,t in enumerate(raw.get('table_res_list',[])):
        try:
            rects=[convert_box(b,sx,sy) for b in t.get('cell_box_list',[])]
            if not rects: raise ValueError('No cell boxes')
            bound=native.union(rects)
            matches=[b for b in layout if overlap(b['bbox'],bound)>.8 and area(bound & pdf.Rect(b['bbox']))/area(bound)>.9]
            if len(matches)!=1: raise ValueError('Cell boxes cannot be uniquely associated with a layout region')
            region=pdf.Rect(matches[0]['bbox'])
            if not p.rect.contains(bound): raise ValueError('Cell coordinates outside page')
            # The heading can be within the region or directly above it.
            hs=[(h,title) for h,title in heads if region.x0-h.height<=h.x0 and h.x1<=region.x1+h.height and region.y0-max(2*h.height,4)<=h.y0<=region.y0+max(3*h.height,10)]
            title=hs[0][1] if len(hs)==1 else None
            soup=BeautifulSoup(t.get('pred_html',''),'html.parser')
            htmlrows=[tr.find_all(['td','th'],recursive=False) for tr in soup.find_all('tr')]
            flat=[c for row in htmlrows for c in row]
            if len(flat)!=len(rects): raise ValueError('HTML/cell-box count mismatch')
            if any(c.get('rowspan','1')!='1' or (c.get('colspan','1')!='1' and not (htmlrows and len(htmlrows[0])==1 and c is htmlrows[0][0])) for c in flat): raise ValueError('Merged cells require hierarchy verification')
            rows=[];k=0;issues=[]
            for row in htmlrows:
                cells=[]
                for c in row:
                    r=rects[k];k+=1
                    ocr=' '.join(c.stripped_strings)
                    value,bb=native.text_in(words,r)
                    if not value or compact(value)!=compact(ocr): issues.append('Native/OCR disagreement or missing native text')
                    cells.append(dict(text=value or ocr,ocr_text=ocr,native_text=value,bbox=native.box(r),text_bbox=bb))
                if cells: rows.append(cells)
            if not title:
                if rows and len(rows[0])==1 and native.GRID_HEADING.fullmatch(native.norm(rows[0][0]['text'])):title=rows[0][0]['text']
                else: raise ValueError('Schedule category not uniquely identified')
            if rows and len(rows[0])==1 and native.norm(rows[0][0]['text'])==native.norm(title):rows.pop(0)
            if not rows:raise ValueError('Empty table')
            first=[native.norm(c['text']) for c in rows[0]]
            if first[0] in native.LABELS and len(set(first))==len(first):cols=first;rows=rows[1:]
            elif len(first)==2 and re.fullmatch(r'[A-Z0-9]+(?:[-. ][A-Z0-9]+)+',first[0]):cols=['TAG','DESCRIPTION']
            else:raise ValueError('Column roles unresolved')
            if not rows or any(len(r)!=len(cols) for r in rows):raise ValueError('Inconsistent row width')
            category=title.split()[0].upper().rstrip('S') if title.split()[0].upper()=='MATERIALS' else title.split()[0].upper()
            result=[]
            for rr in rows:
                cells=dict(zip(cols,[c['text'] for c in rr]));desc=cells.get('DESCRIPTION','');typ=cells.get('TYPE','')
                if not rr[0]['text']:issues.append('Empty label')
                result.append(dict(label=rr[0]['text'],category=category,type=typ,description=desc,cells=cells,cell_bboxes=dict(zip(cols,[c['text_bbox'] for c in rr])),label_bbox=rr[0]['text_bbox'],ai_cells=rr,scope='BY_OTHERS' if 'BY OTHERS' in native.norm(title) else 'PARTIAL_OR_UNCERTAIN' if 'BY OTHERS' in native.norm(typ+' '+desc) else 'UNSPECIFIED',status='REVIEW'))
            tables.append(dict(title=title,category=category,bbox=native.box(region),columns=cols,rows=result,method='pp_structure_v3_native_cells',status='REVIEW',issues=sorted(set(issues+['AI table completeness requires verification']))))
        except (ValueError,KeyError,TypeError,IndexError) as e:
            warnings.append(f'AI table {i+1}: {e}');unclassified.append(dict(index=i,reason=str(e),raw=t))
    # Recover independent native regions from oversized/invalid AI regions.
    # Do not pair mismatched HTML cells with boxes by array index.
    ocr=raw.get('overall_ocr_res',{}); texts=ocr.get('rec_texts',[]); polys=ocr.get('rec_polys',[])
    evidence=[]
    if len(texts)==len(polys):
        for text, poly in zip(texts,polys):
            try: evidence.append((text,convert_box(poly,sx,sy)))
            except (ValueError,TypeError): continue
    else: warnings.append('OCR text/polygon count mismatch; spatial recovery unavailable')
    if evidence:
        nt,_,_,_=native.extract_page(p)
        for n in nt:
            region=pdf.Rect(n['bbox'])
            if any(a['category']==n['category'] and overlap(a['bbox'],region)>.8 for a in tables):continue
            if not any(area(region & pdf.Rect(a['bbox']))/max(area(region),1e-9)>.85 for a in layout):continue
            headings=[(h,title) for h,title in heads if native.norm(title)==native.norm(n['title']) and native.inside(region,h)]
            if len(headings)!=1:continue
            h,title=headings[0]
            if not any(compact(t)==compact(title) and overlap(q,h)>.5 for t,q in evidence):continue
            recovered=[]; used=set(); issues=[]
            for row in n['rows']:
                row=dict(row); bb=row.get('label_bbox')
                matches=[i for i,(t,q) in enumerate(evidence) if bb and compact(t)==compact(row['label']) and overlap(q,bb)>.5]
                if len(matches)!=1 or matches[0] in used:
                    issues.append('Unconfirmed label: '+row['label']); row['ai_label_match']=False
                else:
                    i=matches[0];used.add(i);row['ai_label_match']=True;row['ai_label_bbox']=native.box(evidence[i][1])
                row['status']='REVIEW';recovered.append(row)
            if not used:continue
            tables.append(dict(n,rows=recovered,method='ai_spatial_native_region_recovery',status='REVIEW',issues=issues+['AI region/HTML structure not independently verified; native cell geometry used'],ai_labels_confirmed=len(used)))
            warnings.append(f"Recovered {n['title']}: {len(recovered)} native rows, {len(used)} spatial AI label matches")
    if not tables:warnings.append('No classified AI schedule tables; inspect raw AI result')
    return tables,layout,warnings,unclassified

def signature(t):
    return Counter((native.norm(r['label']),compact(r.get('type','')),compact(r.get('description','')),tuple(sorted((native.norm(k),compact(v)) for k,v in r.get('cells',{}).items()))) for r in t['rows'])

def merge(native_tables,ai_tables):
    result=[]; used=set();warnings=[]
    for n in native_tables:
        candidates=[(i,a) for i,a in enumerate(ai_tables) if i not in used and a['category']==n['category'] and overlap(n['bbox'],a['bbox'])>.8]
        n=dict(n)
        if len(candidates)==1:
            i,a=candidates[0];used.add(i)
            agree=signature(n)==signature(a)
            n['cross_check']='SPATIAL_LABEL_CORROBORATION' if a['method']=='ai_spatial_native_region_recovery' else ('AGREEMENT' if agree else 'DISAGREEMENT')
            # Agreement is not independent proof of completeness.
            n['status']='REVIEW'
            n['ai_alternative']=a
            if not agree: n['status']='REVIEW';warnings.append('Native/AI disagreement: '+n['title'])
        else:
            n['cross_check']='NOT_CONFIRMED';n['status']='REVIEW';warnings.append('No unique AI corroboration: '+n['title'])
        result.append(n)
    for i,a in enumerate(ai_tables):
        if i not in used:
            if any(overlap(a['bbox'],n['bbox'])>.8 for n in native_tables):
                warnings.append('Overlapping unmerged AI table: '+a['title']);continue
            result.append(dict(a,cross_check='AI_ONLY'))
    return result,warnings

def build_pipeline(device):
    from paddleocr import PPStructureV3
    return PPStructureV3(device=device,use_doc_orientation_classify=False,use_doc_unwarping=False,use_textline_orientation=False,use_seal_recognition=False,use_formula_recognition=False,use_table_recognition=True,use_chart_recognition=False,use_region_detection=False,text_recognition_batch_size=1)

def run(path,out,mode,pipeline,dpi,annotate,raw_dir=None):
    started=time.monotonic(); result=dict(source=str(path),mode=mode,coordinate_system='display PDF points, top-left',pages=[])
    out.mkdir(parents=True,exist_ok=True)
    with pdf.open(path) as doc:
        for p in doc:
            print(f'[{mode}] {path.name} page {p.number+1}/{len(doc)}',flush=True)
            nt,idx,regions,nw=native.extract_page(p) if mode!='ai' else ([],[],[],[])
            at=[];layout=[];aw=[];unclassified=[];rawfile=None;ai_completed=False
            if mode!='native':
                try:
                    if raw_dir is not None:
                        rawfile=raw_dir/f'{path.stem}_page{p.number+1}_ai_raw.json'
                        raw=json.loads(rawfile.read_text(encoding='utf-8'));raw=raw.get('res',raw)
                        width,height=raw['width'],raw['height']
                    else:
                        pix=p.get_pixmap(dpi=dpi,alpha=False);width,height=pix.width,pix.height
                        with tempfile.TemporaryDirectory() as tmp:
                            image=Path(tmp)/'page.png';pix.save(image)
                            prediction=list(pipeline.predict(str(image),use_doc_orientation_classify=False,use_doc_unwarping=False,use_textline_orientation=False,use_chart_recognition=False,use_region_detection=False))
                            if len(prediction)!=1:raise ValueError('Expected one image result')
                            raw=prediction[0].json;raw=raw.get('res',raw)
                            rawfile=out/f'{path.stem}_page{p.number+1}_ai_raw.json'
                            rawfile.write_text(json.dumps(raw,ensure_ascii=False,indent=2),encoding='utf-8')
                    if abs((width/height)/(p.rect.width/p.rect.height)-1)>.01:raise ValueError('AI image aspect ratio differs from PDF page')
                    at,layout,aw,unclassified=parse_ai_page(p,raw,width,height);ai_completed=True
                except Exception as e:aw.append(f'AI execution failed: {type(e).__name__}: {e}')
            if mode=='hybrid': tables,mw=merge(nt,at)
            elif mode=='ai':tables,mw=at,[]
            else:tables,mw=nt,[]
            warnings=nw+aw+mw
            entry=dict(page=p.number+1,tables=tables,index=idx,warnings=warnings,ai_completed=ai_completed,ai_layout=layout,ai_tables=at,ai_unclassified=unclassified,ai_raw_file=str(rawfile) if rawfile else None)
            result['pages'].append(entry)
            for t in tables:
                print(f"  {t['title']} | {len(t['rows'])} rows | {t['method']} | {t['status']}")
                for r in t['rows']:print('    '+' | '.join(f'{k}: {v}' for k,v in r['cells'].items()))
            for w in warnings:print('  REVIEW: '+w)
            if annotate:
                for r in regions:
                    if r['kind']=='drawing_index':p.draw_rect(pdf.Rect(r['bbox'])*p.derotation_matrix,color=(0,.45,.85),width=2)
                for a in layout:p.draw_rect(pdf.Rect(a['bbox'])*p.derotation_matrix,color=(.55,.2,.8),width=1)
                for t in tables:p.draw_rect(pdf.Rect(t['bbox'])*p.derotation_matrix,color=(.9,.55,0) if t['status']=='REVIEW' else (0,.65,.2),width=2)
        result['summary']=dict(pages=len(doc),tables=sum(len(p['tables']) for p in result['pages']),rows=sum(len(t['rows']) for p in result['pages'] for t in p['tables']),warnings=sum(len(p['warnings']) for p in result['pages']),ai_pages_completed=sum(p['ai_completed'] for p in result['pages']),seconds=round(time.monotonic()-started,3))
        (out/(path.stem+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        if annotate:
            target=out/(path.stem+'_layout.pdf')
            if target.resolve()==path.resolve():raise ValueError('Cannot overwrite input')
            doc.save(target,garbage=3,deflate=True)
    print(json.dumps(result['summary']));return result

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input',nargs='+',type=Path);ap.add_argument('--mode',choices=['native','ai','hybrid'],default='hybrid');ap.add_argument('--out-dir',type=Path,default=Path('Output'));ap.add_argument('--device',default='gpu:0');ap.add_argument('--dpi',type=int,default=100);ap.add_argument('--annotate',action='store_true');ap.add_argument('--raw-dir',type=Path,help='Replay saved AI JSON; no Paddle initialization');a=ap.parse_args()
    if not 72<=a.dpi<=400:ap.error('DPI must be 72-400')
    files=[q for p in a.input for q in (sorted(p.rglob('*.pdf')) if p.is_dir() else [p])]
    if not files or any(not p.is_file() for p in files):ap.error('Input PDFs missing')
    if len({p.stem.lower() for p in files})!=len(files):ap.error('Duplicate input basenames')
    pipeline=None
    if a.mode!='native' and a.raw_dir is None:
        try:pipeline=build_pipeline(a.device)
        except Exception as e:ap.exit(2,f'AI initialization failed: {type(e).__name__}: {e}\nInstall PaddleOCR/PaddlePaddle in a supported environment; native mode remains available.\n')
    failed=False
    for path in files:
        r=run(path,a.out_dir,a.mode,pipeline,a.dpi,a.annotate,a.raw_dir)
        if a.mode!='native' and r['summary']['ai_pages_completed']!=r['summary']['pages']:failed=True
    if failed:raise SystemExit(2)
if __name__=='__main__':main()

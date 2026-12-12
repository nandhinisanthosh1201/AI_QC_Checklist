"""Phase 1B.3: native-first extraction, coarse layout, targeted crop verification.
Native rows are retained. AI evidence never silently adds or replaces schedule rows.
"""
import argparse, json, os, time, sys, math, tempfile
from pathlib import Path
from collections import Counter
import pymupdf as pdf
from PIL import Image
from bs4 import BeautifulSoup
import phase1b_schedule_extractor as native
from phase1b_hybrid import build_pipeline, convert_box, compact, overlap


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)


def raw_result(model, image, pipeline=False):
    kw=dict(use_doc_orientation_classify=False,use_doc_unwarping=False,
            use_textline_orientation=False,use_chart_recognition=False,use_region_detection=False) if pipeline else dict(batch_size=1,layout_nms=True)
    results=list(model.predict(str(image),**kw))
    if len(results)!=1: raise RuntimeError('Expected exactly one prediction')
    raw=results[0].json
    return raw.get('res',raw)


def predict_image(model, image, pipeline=False):
    # File-based model API: temporary input is removed even on prediction failure.
    with tempfile.TemporaryDirectory(prefix='qc_image_') as tmp:
        path = Path(tmp)/'input.png'
        image.save(path)
        return raw_result(model, path, pipeline)


def map_box(box, frame, width, height):
    r=convert_box(box,frame.width/width,frame.height/height)
    return r+ (frame.x0,frame.y0,frame.x0,frame.y0)


def evidence(raw,frame,w,h):
    o=raw.get('overall_ocr_res',{})
    texts=o.get('rec_texts',[]); polys=o.get('rec_polys',[])
    if len(texts)!=len(polys): raise ValueError('OCR text/polygon count mismatch')
    return [(map_box(b,frame,w,h),str(t)) for t,b in zip(texts,polys) if str(t).strip()]


def verify(table, ev, raw=None, independent_crop=False):
    # Match OCR by geometry first, never by global tag occurrence or array index.
    used=set(); rows=[]; cell_total=cell_matches=labels=0
    for row in table['rows']:
        checks={}
        for key,value in row['cells'].items():
            if not value.strip(): continue
            cell_total+=1; bb=row.get('cell_bboxes',{}).get(key)
            candidates=[]
            if bb:
                r=pdf.Rect(bb)
                for i,(q,t) in enumerate(ev):
                    if native.inside(r,q) and overlap(q,r)>.5:
                        candidates.append((i,q,t))
            txt,_=native.text_in([(q,t) for i,q,t in candidates],native.union([q for i,q,t in candidates])) if candidates else ('',None)
            match=bool(candidates) and compact(txt)==compact(value) and not any(i in used for i,q,t in candidates)
            if match: used.update(i for i,q,t in candidates); cell_matches+=1
            if key==table['columns'][0] and match: labels+=1
            checks[key]={'native':value,'ai':txt,'match':match,'ai_bboxes':[native.box(q) for i,q,t in candidates]}
        rows.append({'label':row['label'],'cells':checks,'all_nonempty_cells_match':bool(checks) and all(c['match'] for c in checks.values())})
    # Strict independent HTML comparison: contiguous data rows, no arbitrary zipping
    # or skipping columns. Merged data cells remain unverified.
    structure=False
    if independent_crop and raw:
        expected=[[compact(r['cells'].get(c,'')) for c in table['columns']] for r in table['rows']]
        candidates=raw.get('table_res_list',[])
        if len(candidates)==1:
            t=candidates[0]; soup=BeautifulSoup(t.get('pred_html',''),'html.parser')
            html=[tr.find_all(['td','th'],recursive=False) for tr in soup.find_all('tr')]
            # Only permit leading header rows; no trailing or interleaved extra data rows.
            tail=html[-len(expected):] if expected else []
            prefix=html[:-len(expected)] if expected else html
            # Prefix must be a recognizable title or column header (not arbitrary data).
            allowed={compact(table['title']),*(compact(c) for c in table['columns'])}
            prefix_ok=all(all(not compact(' '.join(c.stripped_strings)) or compact(' '.join(c.stripped_strings)) in allowed for c in row) for row in prefix)
            structure=bool(expected) and prefix_ok and len(tail)==len(expected) and all(c.get('rowspan','1')=='1' and c.get('colspan','1')=='1' for row in tail for c in row) and [[compact(' '.join(c.stripped_strings)) for c in row] for row in tail]==expected
    status='REVIEW_REQUIRED'
    if structure and cell_total and cell_matches==cell_total and labels==len(rows):status='CROP_CONTENT_CORROBORATED'
    elif labels==len(rows) and rows:status='AI_LABEL_VERIFIED'
    return dict(status=status,source='crop' if independent_crop else 'full_page_replay',labels_matched=labels,labels_expected=len(rows),cells_matched=cell_matches,cells_expected=cell_total,html_data_rows_match=structure,rows=rows)


def render(p,dpi,cap=24_000_000):
    scale=min(dpi/72,math.sqrt(cap/(p.rect.width*p.rect.height)))
    pix=p.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False)
    return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)


def crop_image(im,p,rect,pad=2):
    r=pdf.Rect(rect); r=pdf.Rect(r.x0-pad,r.y0-pad,r.x1+pad,r.y1+pad)&p.rect
    sx,sy=p.rect.width/im.width,p.rect.height/im.height
    x0,y0=max(0,math.floor(r.x0/sx)),max(0,math.floor(r.y0/sy))
    x1,y1=min(im.width,math.ceil(r.x1/sx)),min(im.height,math.ceil(r.y1/sy))
    if x1<=x0 or y1<=y0: raise ValueError('Empty crop')
    return im.crop((x0,y0,x1,y1)),pdf.Rect(x0*sx,y0*sy,x1*sx,y1*sy)


def run(path,a,models):
    start=time.monotonic(); root=a.out_dir/path.stem;root.mkdir(parents=True,exist_ok=True)
    result={'source':str(path),'mode':a.mode,'coordinate_system':'display PDF points, top-left','pages':[]}
    with pdf.open(path) as doc:
        for p in doc:
            folder=root/f'page_{p.number+1:03d}';folder.mkdir(exist_ok=True)
            tables,index,regions,warnings=native.extract_page(p)
            diagnostics=[{'severity':'REVIEW','message':w} for w in warnings]
            entry={'page':p.number+1,'tables':tables,'index':index,'diagnostics':diagnostics,'coarse_regions':[],'ai_crop_attempts':0,'ai_crop_completed':0}
            result['pages'].append(entry)
            # Auto skips AI only on clean native results; this is not proof of completeness.
            trigger=a.mode in ('verify','replay') or (a.mode=='auto' and (not tables or warnings or any(t['status']!='EXTRACTED' for t in tables)))
            for t in tables:t['extraction_status']=t['status'];t['verification_status']='NOT_RUN'
            dump(root/'result.json',result) # native checkpoint before any AI call
            image=render(p,a.dpi)
            crop_source=render(p,a.crop_dpi) if a.crop_dpi!=a.dpi else image
            coarse=[]; replay_ev=[]
            if trigger:
                try:
                    if a.mode=='replay':
                        raw=json.loads((a.raw_dir/f'{path.stem}_page{p.number+1}_ai_raw.json').read_text(encoding='utf-8'));raw=raw.get('res',raw)
                        w,h=raw['width'],raw['height']
                        if abs((w/h)/(p.rect.width/p.rect.height)-1)>.01:raise ValueError('Replay aspect ratio mismatch')
                        replay_ev=evidence(raw,p.rect,w,h); boxes=raw.get('layout_det_res',{}).get('boxes',[])
                    else:
                        if 'layout' not in models:
                            from paddleocr import LayoutDetection
                            models['layout']=LayoutDetection(model_name=a.layout_model,device=a.device)
                        raw=predict_image(models['layout'],image);w,h=image.size;boxes=raw['boxes']
                    dump(folder/'coarse_raw.json',raw)
                    for b in boxes:
                        if str(b['label']).lower() not in ('table','region'):continue
                        r=map_box(b['coordinate'],p.rect,w,h)&p.rect
                        if r.is_empty:continue
                        covered=[i+1 for i,t in enumerate(tables) if (pdf.Rect(t['bbox'])&r).get_area()/max(pdf.Rect(t['bbox']).get_area(),1e-9)>.8]
                        coarse.append({'bbox':native.box(r),'score':b['score'],'label':b['label'],'native_table_ids':covered,'status':'MERGED_CANDIDATE' if len(covered)>1 else 'MATCHED_CANDIDATE' if covered else 'UNRESOLVED_REGION'})
                        if not covered: diagnostics.append({'severity':'REVIEW','message':'AI region without native table; inspect candidate bounding box'})
                    entry['coarse_regions']=coarse
                except Exception as e:diagnostics.append({'severity':'REVIEW','message':f'Coarse AI failed: {type(e).__name__}: {e}'})
            if not tables:diagnostics.append({'severity':'REVIEW','message':'No native schedule recovered; AI proposals require manual review'})
            for i,t in enumerate(tables,1):
                crop,frame=crop_image(crop_source,p,t['bbox']); dest=folder/f'table_{i:03d}';dest.mkdir(exist_ok=True)
                dump(dest/'mapping.json',{'bbox_pdf_display':native.box(frame),'pixel_width':crop.width,'pixel_height':crop.height,'title':t['title']})
                if trigger:
                    try:
                        if a.mode=='replay':check=verify(t,replay_ev)
                        else:
                            entry['ai_crop_attempts']+=1
                            if 'crop' not in models: models['crop']=build_pipeline(a.device)
                            raw=predict_image(models['crop'],crop,True);dump(dest/'ai_raw.json',raw)
                            w,h=crop.size
                            if (raw.get('width',w),raw.get('height',h))!=(w,h):raise ValueError('Crop image dimensions changed; coordinate mapping uncertain')
                            check=verify(t,evidence(raw,frame,w,h),raw,True);entry['ai_crop_completed']+=1
                        t['verification']=check;t['verification_status']=check['status']
                        diagnostics.append({'severity':'INFO' if check['status']=='CROP_CONTENT_CORROBORATED' else 'REVIEW','message':f"{t['title']}: {check['labels_matched']}/{check['labels_expected']} labels, {check['cells_matched']}/{check['cells_expected']} nonempty cells matched; HTML rows match={check['html_data_rows_match']}"})
                    except Exception as e:t['verification_status']='REVIEW_REQUIRED';diagnostics.append({'severity':'REVIEW','message':f"{t['title']}: AI verification failed: {type(e).__name__}: {e}"})
                print(f"  {t['title']} | {len(t['rows'])} rows | {t['verification_status']}",flush=True)
                for row in t['rows']:print('    '+' | '.join(f'{k}: {v}' for k,v in row['cells'].items()),flush=True)
                dump(root/'result.json',result)
            for d in diagnostics:print(f"  {d['severity']}: {d['message']}",flush=True)
            dump(root/'result.json',result)
    result['summary']={'pages':len(result['pages']),'tables':sum(len(p['tables']) for p in result['pages']),'rows':sum(len(t['rows']) for p in result['pages'] for t in p['tables']),'ai_crop_attempts':sum(p['ai_crop_attempts'] for p in result['pages']),'ai_crop_completed':sum(p['ai_crop_completed'] for p in result['pages']),'seconds':round(time.monotonic()-start,3)}
    dump(root/'result.json',result);print(path.name,json.dumps(result['summary']),flush=True);return result['summary']


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input',type=Path);ap.add_argument('--mode',choices=['native','auto','verify','replay'],default='auto');ap.add_argument('--device',default='gpu:0');ap.add_argument('--layout-model',default='PP-DocLayout_plus-L');ap.add_argument('--dpi',type=int,default=100);ap.add_argument('--crop-dpi',type=int,default=150);ap.add_argument('--raw-dir',type=Path);ap.add_argument('--out-dir',type=Path,default=Path('Output/phase1b3'));a=ap.parse_args()
    if a.mode=='replay' and not a.raw_dir:ap.error('--raw-dir required in replay mode')
    if not 72<=a.dpi<=300 or not 72<=a.crop_dpi<=300:ap.error('DPI must be 72-300')
    files=sorted(p for p in a.input.iterdir() if p.is_file() and p.suffix.lower()=='.pdf') if a.input.is_dir() else [a.input] if a.input.is_file() and a.input.suffix.lower()=='.pdf' else []
    if not files:ap.error('No PDF inputs found')
    if len({p.stem.casefold() for p in files})!=len(files):ap.error('Duplicate PDF basenames')
    os.environ.setdefault('DISABLE_MODEL_SOURCE_CHECK','True'); models={}; summary=[]; failures=[]
    for path in files:
        try:summary.append(dict(pdf=path.name,**run(path,a,models)))
        except Exception as e:failures.append(dict(pdf=path.name,error=str(e)));print(f'ERROR: {path.name}: {e}',flush=True)
        dump(a.out_dir/'summary.json',{'files':summary,'failures':failures})
    if failures:sys.exit(1)
if __name__=='__main__':main()

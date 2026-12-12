"""Non-destructive, conservative white-space placement in display coordinates."""
import pymupdf as fitz
import numpy as np
import cv2

STYLES=('minimal','side','leader','numbered')
REASONS={'NO_PARENT_ELEVATION':'PARENT NOT IDENTIFIED','PARENT_SCHEDULE_NOT_EXTRACTED':'VERIFY PARENT SCHEDULE','MISSING_FROM_THIS_PARENT':'VERIFY PARENT SCHEDULE','ALTERNATE_SCHEDULE_MATCH':'VERIFY APPLICABILITY','SHAPE_UNCERTAIN':'VERIFY TAG SHAPE','RELEVANT_EXTRACTION_WARNING':'CHECK EXTRACTION','NEW_ABSENCE_REQUIRES_VERIFICATION':'VERIFY TAG ABSENCE','UNRESOLVED_CALLOUT':'VERIFY REFERENCE'}

def annotate(source,dest,result,style='leader'):
    if style not in STYLES: raise ValueError('Unknown annotation style')
    if source.resolve()==dest.resolve(): raise ValueError('Cannot overwrite source')
    active=result.get('physical_findings',result.get('findings',[])); pages={}
    for i,f in enumerate(active,1):
        if f['status']!='PASS':
            f['annotation_id']=f'QC-{i:04d}'; pages.setdefault(f['page'],[]).append(f)
    fallback=[]
    with fitz.open(source) as doc:
        for n,findings in pages.items():
            p=doc[n-1]; dm=p.derotation_matrix; scale=min(3,6000/max(p.rect.width,p.rect.height)); pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csRGB,alpha=False)
            sx=pix.width/p.rect.width; sy=pix.height/p.rect.height
            rgb=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,3)
            occupied=(rgb.min(axis=2)<250).astype(np.uint8)
            occupied=cv2.dilate(occupied,np.ones((5,5),np.uint8))
            def bounds(r):
                return (max(0,int(r.x0*sx)),max(0,int(r.y0*sy)),min(pix.width,int(np.ceil(r.x1*sx))),min(pix.height,int(np.ceil(r.y1*sy))))
            def blank(r):
                if not p.rect.contains(r) or r.is_empty:return False
                x,y,X,Y=bounds(r);return X>x and Y>y and not occupied[y:Y,x:X].any()
            def reserve(r):
                x,y,X,Y=bounds(r);occupied[y:Y,x:X]=1
            def segments(r):return [fitz.Rect(r.x0-1,r.y0-1,r.x1+1,r.y0+1),fitz.Rect(r.x0-1,r.y1-1,r.x1+1,r.y1+1),fitz.Rect(r.x0-1,r.y0,r.x0+1,r.y1),fitz.Rect(r.x1-1,r.y0,r.x1+1,r.y1)]
            for f in findings:
                f.pop('leader_crossing_fallback',None); f.pop('outline_collision_fallback',None); f.pop('register_page',None); f.pop('label_bbox',None); f.pop('outline_bbox',None); f['markup']='REGISTER_ONLY';f['annotation_style']=style
                if not f.get('bbox'):f['placement_reason']='NO_BBOX';fallback.append(f);continue
                r0=fitz.Rect(f['bbox']);r=None
                for pad in (2,3,4,5,6,8,10,12,16,20,24):
                    candidate=r0+(-pad,-pad,pad,pad)
                    if all(blank(s) for s in segments(candidate)):r=candidate;break
                if r is None:
                    f['placement_reason']='NO_SAFE_OUTLINE'
                    # Keep searching for a nearby label even without a safe outline.
                    r=(r0+(-1,-1,1,1)) & p.rect
                    if r.is_empty:
                        f['placement_reason']='INVALID_BBOX';fallback.append(f);continue
                    f['outline_bbox']=list(r)
                    f['outline_collision_fallback']=True
                else:
                    f['outline_bbox']=list(r)
                color=(.72,.52,0) if f['status']=='REVIEW_REQUIRED' else (1,.35,0) if f['kind']=='UNSCHEDULED_TAG' else (.85,0,0)
                label=next((REASONS[c] for c in f.get('review_reason_codes',[]) if c in REASONS),'VERIFY APPLICABILITY') if f['status']=='REVIEW_REQUIRED' else f['kind'].replace('_',' ')
                f['annotation_label']=label
                if style=='leader':label=('REVIEW - ' if f['status']=='REVIEW_REQUIRED' else 'FAIL - ')+label
                if style=='numbered':label=f['annotation_id']
                if 'outline_bbox' in f:
                    p.draw_rect(r*dm,color=color,width=.8,overlay=True)
                    for s in segments(r):reserve(s)
                    f['markup']='DRAWN'
                f['placement_reason']='NO_SAFE_LABEL'
                found=None
                best_crossing=None
                # Search the entire sheet on a grid, ranked by distance to the tag.
                integral=cv2.integral(occupied)
                def clear(q):
                    if not p.rect.contains(q): return False
                    x,y,X,Y=bounds(q)
                    return X>x and Y>y and integral[Y,X]-integral[y,X]-integral[Y,x]+integral[y,x]==0
                for fs in (8,7,6):
                    w=fitz.get_text_length(label,fontname='hebo',fontsize=fs)+8; h=fs+7
                    # Same grid and rectangle tests, evaluated in NumPy batches.
                    xx,yy=np.meshgrid(np.arange(4,p.rect.width-w-4,8),np.arange(4,p.rect.height-h-4,8))
                    x0=np.maximum(0,((xx-1)*sx).astype(int)); y0=np.maximum(0,((yy-1)*sy).astype(int))
                    x1=np.minimum(pix.width,np.ceil((xx+w+1)*sx).astype(int)); y1=np.minimum(pix.height,np.ceil((yy+h+1)*sy).astype(int))
                    valid=(x1>x0)&(y1>y0)&(integral[y1,x1]-integral[y0,x1]-integral[y1,x0]+integral[y0,x0]==0)
                    xs,ys=xx[valid],yy[valid]
                    dist=np.hypot(xs+w/2-(r.x0+r.x1)/2,ys+h/2-(r.y0+r.y1)/2)
                    order=np.argsort(dist,kind='stable')
                    candidates=((dist[i],fitz.Rect(gx[i],gy[i],gx[i]+w,gy[i]+h)) for gx,gy in [(xs,ys)] for i in order)
                    for _,q in candidates:
                        line=None
                        if style=='leader':
                            right=q.x0>=r.x1; left=q.x1<=r.x0
                            if not (right or left):continue
                            b=fitz.Point(q.x0 if right else q.x1,q.y1-2)
                            for ay in ((r.y0+r.y1)/2,r.y0,r.y1):
                                a=fitz.Point(r.x1 if right else r.x0,ay)
                                length=abs(b-a)
                                if length<3:continue
                                # Vectorized pixel sampling avoids repeated Python rectangle scans.
                                ts=np.linspace(min(1,2/length),1,max(2,int(length*max(sx,sy)*2)))
                                xs=np.clip(np.rint((a.x+(b.x-a.x)*ts)*sx).astype(int),0,pix.width-1)
                                ys=np.clip(np.rint((a.y+(b.y-a.y)*ts)*sy).astype(int),0,pix.height-1)
                                hits=int(occupied[ys,xs].sum())
                                if hits==0:line=(a,b);break
                                score=hits+length*.05
                                if best_crossing is None or score<best_crossing[0]:
                                    best_crossing=(score,q,fs,(a,b))
                            if line is None:continue
                        found=(q,fs,line);break
                    if found:break
                if not found and best_crossing is not None:
                    _,q,fs,line=best_crossing
                    found=(q,fs,line); f['leader_crossing_fallback']=True
                if not found:fallback.append(f);continue
                q,fs,line=found
                if line:
                    p.draw_line(line[0]*dm,line[1]*dm,color=color,width=.6,overlay=True)
                    p.draw_line(fitz.Point(q.x0,q.y1-2)*dm,fitz.Point(q.x1,q.y1-2)*dm,color=color,width=.6,overlay=True)
                    for t in np.linspace(0,1,max(2,int(abs(line[1]-line[0])*max(sx,sy)))):
                        z=line[0]+(line[1]-line[0])*float(t);reserve(fitz.Rect(z.x-1,z.y-1,z.x+1,z.y+1))
                if style=='side':p.draw_rect(q*dm,color=color,fill=color,width=.5,overlay=True)
                p.insert_text(fitz.Point(q.x0+4,q.y0+fs+2)*dm,label,fontsize=fs,fontname='hebo',color=(1,1,1) if style=='side' else color,rotate=p.rotation,overlay=True)
                reserve(q+(-1,-1,1,1));f['label_bbox']=list(q);f['markup']='DRAWN';f['placement_reason']='PLACED_WITH_LEADER_CROSSING' if f.get('leader_crossing_fallback') else 'PLACED';
                if 'outline_bbox' not in f:fallback.append(f)
        # Visible PDF appendix: never silently lose a finding when the sheet is congested.
        for start in range(0,len(fallback),32):
            page=doc.new_page(width=842,height=595)
            page.insert_text((30,35),'QC ANNOTATION REGISTER - NO SAFE FULL MARKUP',fontsize=15,fontname='hebo')
            page.insert_text((30,54),'Original sheets unchanged. Page and coordinates locate each finding.',fontsize=10)
            for j,f in enumerate(fallback[start:start+32]):
                y=75+j*15
                text=f"{f['annotation_id']} | p{f['page']} | {f.get('sheet','')} | {f.get('code','')} | {f['status']} | {f.get('kind','')}"
                page.insert_text((30,y),text,fontsize=9)
                page.insert_text((540,y),str([round(v,1) for v in (f.get('bbox') or [])]),fontsize=8)
                f['register_page']=page.number+1
                if f['markup']!='DRAWN':f['markup']='PDF_REGISTER'
        doc.save(dest,garbage=0,deflate=False)
    with fitz.open(dest) as check:
        missing=[f['annotation_id'] for fs in pages.values() for f in fs if not (f.get('label_bbox') or f.get('register_page'))]
        expected=sum(map(len,pages.values()))
        result['annotation_coverage']={'expected':expected,'on_sheet_outlines':sum(bool(f.get('outline_bbox')) for fs in pages.values() for f in fs),'full_markup':sum(bool(f.get('label_bbox') and f.get('outline_bbox')) for fs in pages.values() for f in fs),'leader_crossing_fallback':sum(bool(f.get('leader_crossing_fallback')) for fs in pages.values() for f in fs),'register_fallback':len(fallback),'missing':missing,'output_pages':len(check)}
        print('ANNOTATION COVERAGE:',result['annotation_coverage'],flush=True)


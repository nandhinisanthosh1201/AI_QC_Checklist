"""Title-anchored view isolation for native CAD sheets. No project-specific coordinates."""
import re
import cv2
import numpy as np

# V4.0: tolerate common drafting misspellings of ELEVATION (e.g. "ELEVTION", "ELEVATON")
TITLE = re.compile(r'^\s*(?:\d+\s+)?(ELEV[A-Z]{0,3}ION|ELEVATON|PLAN|SECTION|DETAIL|KEY PLAN)\b',re.I)

def isolate(img,texts):
    H,W=img.shape[:2]; s=1000/W
    small=cv2.resize(img,(1000,round(H*s)),interpolation=cv2.INTER_AREA)
    mask=(small.min(axis=2)<210).astype('uint8')
    mask=cv2.dilate(mask,np.ones((5,5),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(mask)
    titles=[(t,TITLE.match(t.text)) for t in texts if TITLE.match(t.text) and t.x1-t.x0>t.y1-t.y0]
    if not titles: return []
    views=[]
    for t,m in titles:
        typ=m.group(1).upper(); typ='ELEVATION' if typ.startswith('ELEV') else typ; tx=t.x0*s; ty=t.y0*s; cx=t.cx*s
        options=[]
        for x,y,w,h,a in stats[1:]:
            bottom=y+h; gap=ty-bottom
            if w*h<500 or w>920 or h>.88*small.shape[0] or h<35: continue
            if not -35<=gap<=100: continue
            if not x-20<=tx<=x+w+10: continue
            # title must be below geometry, not a title inside the neighboring view
            if y>=ty-25: continue
            score=abs(gap)+.10*abs(cx-(x+w/2)) - (min(100, h*.45) if typ=="ELEVATION" else 0)
            options.append((score,(x,y,x+w,bottom)))
        region=None
        if options:
            _,(x,y,x1,y1)=min(options)
            if typ=='ELEVATION':
                # Include nearby dimension bands, not another separately titled view.
                for _,(a,b,c,d) in options:
                    overlap=max(0,min(x1,c)-max(x,a))/max(1,min(x1-x,c-a))
                    if overlap>=.7 and d<=ty+10 and b>=y-12 and b<=y1+22 and d>=y1 and d-b<70:
                        x,y,x1,y1=min(x,a),min(y,b),max(x1,c),max(y1,d)
            # include dimensions, adjacent wall edges, and continuation notes
            pad=16
            region=[max(0,int((x-pad)/s)),max(0,int((y-pad)/s)),min(W,int((x1+pad)/s)),min(H,int((min(ty+5,y1+pad))/s))]
        scale_notes=[q for q in texts if re.match(r'^SCALE\s*1\s*:\s*\d+',q.text,re.I) and abs(q.x0-t.x0)<30/s and 0<q.cy-t.cy<30/s]
        ratio=int(re.search(r'1\s*:\s*(\d+)',min(scale_notes,key=lambda q:abs(q.cy-t.cy)).text).group(1)) if scale_notes else None
        views.append(dict(nominal_scale_ratio=ratio,view_id=f'V{len(views)+1}',title=t.text,type=typ,region=region,title_bbox=t.as_dict()['bbox']))
    return views

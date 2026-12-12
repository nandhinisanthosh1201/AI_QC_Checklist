"""Corroborate measured scale with independent native vertical dimension axes."""
import re

def vertical_support(texts, segments, ppi):
    hits=[]
    for t in texts:
        m=re.fullmatch(r'\s*(\d+(?:\.\d+)?)"\s*(?:RCP|AFF|A\.F\.F\.)?\s*',t.text,re.I)
        if not m or t.y1-t.y0 < 1.4*(t.x1-t.x0): continue
        n=float(m[1]);
        if n<18: continue
        axes=[]
        for a,b,d,g,w in segments:
            if d or g>.65 or abs(a[0]-b[0])>.6 or abs(a[0]-t.cx)>.4*ppi: continue
            lo,hi=sorted((a[1],b[1]));
            if hi-lo<4*ppi:continue
            axes.append((lo,hi))
        above=[(lo,hi) for lo,hi in axes if hi<=t.cy and abs(hi-t.y0)<1.5*ppi]
        below=[(lo,hi) for lo,hi in axes if lo>=t.cy and abs(lo-t.y1)<1.5*ppi]
        if any(abs((d-a)/n-ppi)<=.08*ppi and abs((a+d)/2-t.cy)<1.5*ppi for a,b in above for c,d in below): hits.append((round(t.cx),round(t.cy)))
    return len(set(hits))

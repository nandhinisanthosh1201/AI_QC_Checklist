"""Conservative evidence gate; uncertain candidates are not silently passed."""
import re

def validate(cells, vector=False):
    uncertain=[]
    for c in cells.values():
        if c['kind']!='CABINET': continue
        text=c.get('text','')
        if re.search(r'\b(?:DOOR|WINDOW|MIRROR|GLAZING)\s+(?:BY\s+OTHERS|B/O)\b',text):
            c['kind']='UNKNOWN'; c['reason']='non-cabinet annotation; association requires review'; uncertain.append(c['id']); continue
        w,h=c['w_in'],c['h_in']; fill=c['area_px']/max(1,(c['x1']-c['x0']+1)*(c['y1']-c['y0']+1))
        shelf=bool(re.search(r'\b(?:ADJ(?:USTABLE)?|FIXED)\s*(?:SHELF|SHELVES)\b',text))
        swing=c.get('vector_swing',False) if vector else (c.get('diag_pos',0)>0 and c.get('diag_neg',0)>0 and c.get('diag_len',0)>=.5*min(c['x1']-c['x0'],c['y1']-c['y0']))
        if fill>=.65 and min(w,h)>=4 and (swing or shelf):
            c['reason']='validated enclosure + '+('paired diagonal evidence' if swing else 'shelf note'); c['validated_seed']=True
        else:
            c['kind']='UNKNOWN'; c['reason']='insufficient independent cabinet evidence'; uncertain.append(c['id'])
    return uncertain

"""Local equipment and open-below evidence, without FE labels as input."""
import re

def labelled_ice(cells,ppi,floor):
    hits=[]
    for c in cells.values():
        if c['kind']=='UNKNOWN' and re.fullmatch(r'ICE[- ]?\d+\s+BY OTHERS',re.sub(r'\bFE\b','',c.get('text',''),flags=re.I).strip(),re.I) and 12<=c['w_in']<=36 and 18<=c['h_in']<=40 and abs(c['y1']-floor)<=2*ppi:
            c.update(kind='EQUIPMENT_REMOVABLE',reason='V2.8 explicit ice maker in bounded floor opening');hits.append(c['id'])
    return hits

def depth_conflicts(runs):
    """Do not assert separate partial end exposure where depth evidence conflicts."""
    for r in runs:
        kinds={k for _,_,k,_ in r['rows']}
        if not r.get('enclosure') and 'DEPTH' in kinds and 'EQUIPMENT_REMOVABLE' in kinds:
            r['depth_conflict']=True

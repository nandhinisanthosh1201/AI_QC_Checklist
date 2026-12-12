"""V3.4 geometric and decision regression tests (no external data)."""
import numpy as np
import pymupdf as pdf
from shape_tags import signature, classify, learn_shapes, extract_shapes
from phase2_drawing_extractor import norm
from phase3_validation import validate

def enclosure(page,points):
    s=page.new_shape();s.draw_polyline([pdf.Point(*p) for p in points]+[pdf.Point(*points[0])]);s.finish(color=(0,0,0),closePath=True);s.commit()

def row(page,code,at):
    page.insert_text(at,code,fontsize=8)
    q=page.search_for(code)[0];return {'label':code,'label_bbox':list(q)}

with pdf.open() as doc:
    p=doc.new_page(width=500,height=400)
    pent=np.array([[10,0],[40,0],[50,14],[25,27],[0,14]],dtype=np.float32)
    enclosure(p,(pent+[25,25]).tolist()); r=row(p,'QZ-B',(38,40))
    p.draw_rect(pdf.Rect(100,25,150,52)); h=row(p,'H-1.0',(111,40))
    # Adjacent rectangular table cells must not become a template.
    p.draw_rect(pdf.Rect(25,70,75,95));p.draw_rect(pdf.Rect(75,70,125,95)); g=row(p,'PL-G',(38,84));p.insert_text((82,84),'DESC',fontsize=8)
    info={'page':1,'tables':[{'category':'MATERIAL','bbox':[10,10,200,110],'rows':[r,g]},{'category':'HARDWARE','bbox':[90,10,200,110],'rows':[h]}]}
    refs=learn_shapes(p,info,norm);assert {x['code'] for x in refs}=={'QZ-B','H-1.0'},refs
    # Same learned shape, scaled and translated; different number of vertices is rejected.
    enclosure(p,(pent*1.1+[25,140]).tolist());p.insert_text((40,157),'QZ-B',fontsize=8)
    enclosure(p,(pent+[120,140]).tolist());p.insert_text((133,155),'QZ-X',fontsize=8)
    p.draw_rect(pdf.Rect(220,140,270,167));p.insert_text((232,156),'QZ-B',fontsize=8)
    p.insert_text((320,160),'QZ-B',fontsize=8)
    cats={'QZ-B':{'MATERIALS'},'H-1.0':{'HARDWARE'},'PL-G':{'MATERIALS'}}
    # Vary rotation and scale mathematically, independent of page text orientation.
    theta=.7;rot=np.array([[np.cos(theta),-np.sin(theta)],[np.sin(theta),np.cos(theta)]])
    assert classify(pent@rot*3+12,'QZ-B',refs,cats,'polygon_5')[1]=='LEARNED_MATCH'
    tags=extract_shapes(p,p.get_text('words'),[pdf.Rect(10,10,200,110)],set(cats),norm,lambda info,q:'1:1',info,refs,cats)
    states={(t['tag'],t['shape_match']) for t in tags}
    assert ('QZ-B','LEARNED_MATCH') in states and ('QZ-X','LEARNED_MATCH') in states and ('QZ-B','SHAPE_MISMATCH') in states and ('QZ-B','SHAPE_UNVERIFIED') in states,states
    assert all(t['bbox'][1]>110 for t in tags),tags
    assert classify(np.array([[0,0],[30,0],[30,12],[0,12]],dtype=np.float32),'H-2',[],{},'rectangle')[1]=='LEGACY_FALLBACK'
    # A shape-mismatched occurrence is never sufficient for PASS or definite unused FAIL.
    t=next(t for t in tags if t['shape_match']=='SHAPE_MISMATCH');page={'page':1,'sheet_id':'S1','page_role':'DRAWING','views':[{'id':'1:1','type':'ELEVATION'}],'tables':[{'category':'MATERIAL','rows':[r]}],'candidates':[t],'references':[],'warnings':[]}
    result=validate({'pages':[page],'routing':{'method':'GROUP_BASED','suggested_method':'GROUP_BASED','common_candidate_pages':[],'local_pages':[1]}})
    assert result['summary']=={'REVIEW_REQUIRED':2},result
    assert any(f.get('possible_usage') for f in result['findings'])
print('PASS: learned arbitrary pentagon, rotation/scale, unknown tag, mismatch, no enclosure, adjacent table cell rejection, schedule exclusion, legacy fallback, conservative validation')

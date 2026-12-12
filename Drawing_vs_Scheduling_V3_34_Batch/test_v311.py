"""Independent synthetic tests for V3.11 additions."""
import pymupdf as pdf
from native_enclosures import NativeEnclosures
from generalization_v311 import sanitize, drawing_learning
from generalization import activity_only

def sample(style):
    with pdf.open() as doc:
        p=doc.new_page(width=400,height=300)
        p.insert_text((110,112),'AB-21',fontsize=10)
        q=pdf.Rect(p.get_text('words')[0][:4]); r=q+(-4,-3,4,3)
        if style=='segments' or style=='open':
            points=[r.tl,r.tr,r.br,r.bl,r.tl]
            for i,(a,b) in enumerate(zip(points,points[1:])):
                if style=='open' and i==3:continue
                p.draw_line(a,b,width=.5)
        elif style=='rectangle':p.draw_rect(r,width=.5)
        elif style=='curve':p.draw_oval(r+(-4,-3,4,3),width=.5)
        elif style=='extra_text':
            p.insert_text((q.x1+2,112),'X',fontsize=10)
            p.draw_rect(r+(-1,0,12,0),width=.5)
        return NativeEnclosures(p).recover(list(q))

assert sample('segments') is not None
assert sample('rectangle') is not None
assert sample('curve') is not None
assert sample('open') is None
assert sample('extra_text') is None
assert activity_only('PINE, DELIVERED PRIME (PREPPING, PAINTING, FILLING OF ATTACHMENT HOLES BY OTHERS)','PARTIAL_OR_UNCERTAIN')
# Invalid legacy rows are quarantined; valid codes elsewhere are preserved.
d={'known_schedule_labels':['AB-21','AB-22','BAD-TEXT','XX-3'],'schedule_shape_library':[], 'pages':[{'page':1,'tables':[{'source':'LEGACY_COMPACT','category':'HARDWARE','rows':[{'label':'BAD-TEXT','description':''},{'label':'XX-3','description':'BUILT-IN MICROWAVE'},{'label':'AB-21','description':'MICROWAVE SUPPORT BRACKET'},{'label':'AB-22','description':''}]},{'source':'GRID','category':'HARDWARE','rows':[{'label':'AB-22','description':'CABINET HINGE'}]}],'candidates':[]} ]}
sanitize(d); assert set(d['known_schedule_labels'])=={'AB-21','AB-22'}; assert len(d['pages'][0]['quarantined_schedule_rows'])==3
sanitize(d); assert len(d['pages'][0]['quarantined_schedule_rows'])==3
# Independent code and page evidence, with negative singleton case.
poly=[[0,0],[20,0],[20,8],[0,8]]
def make_page(n,code):
 return {'page':n,'tables':[{'category':'HARDWARE','rows':[{'label':code}]}],'candidates':[{'tag':code,'category':'HARDWARE','status':'KNOWN_TAG_CANDIDATE','polygon':poly,'shape_bbox':[0,0,20,8],'shape':'rectangle','shape_match':'SHAPE_UNVERIFIED'}]}
a={'pages':[make_page(1,'AB-21'),make_page(2,'AB-22')],'schedule_shape_library':[]};drawing_learning(a);assert all(p['candidates'][0]['shape_match']=='LEARNED_MATCH' for p in a['pages'])
b={'pages':[make_page(1,'AB-21')],'schedule_shape_library':[]};drawing_learning(b);assert b['pages'][0]['candidates'][0]['shape_match']=='SHAPE_UNVERIFIED'
print('PASS: closed vector rectangle, disconnected edges, curved enclosure, open boundary rejection, extra text rejection, scope variant, legacy quarantine, independent drawing learning and singleton protection')

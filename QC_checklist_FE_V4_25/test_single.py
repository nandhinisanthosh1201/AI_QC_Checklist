import sys,glob,os,json,cv2,fitz, numpy as np, traceback
from collections import Counter
from fe_qc.vector import extract
from fe_qc import pipeline as P
from fe_qc.ocr import Text
from fe_qc.report import annotate,markup
root=sys.argv[2] if len(sys.argv)>2 else 'ymca_v2'; os.makedirs(root+'/results',exist_ok=True); os.makedirs(root+'/elevations',exist_ok=True)
doc=fitz.open(sys.argv[1]); scale=200/72
spec=[]
rects={9:[(.06,.17,.54,.88)],12:[(.035,.43,.88,.98)],17:[(.02,.10,.54,.49),(.02,.53,.73,.96)],18:[(.02,.10,.54,.47),(.02,.50,.77,.99)],19:[(.025,.02,.55,.36),(.025,.36,.72,.68),(.025,.68,.57,.98)],32:[(.015,.25,.9,.91)],34:[(.015,.25,.57,.96),(.59,.25,.88,.96)],35:[(.015,.31,.90,.98)],36:[(.015,.37,.58,.98)],40:[(.51,.30,.89,.94)],42:[(.025,.28,.54,.96)],45:[(.16,.29,.74,.96)],48:[(.40,.29,.89,.98)],49:[(.02,.30,.58,.96)],53:[(.13,.39,.89,.98)],54:[(.04,.42,.80,.94)],55:[(.16,.40,.68,.98)],56:[(.025,.40,.55,.98)],58:[(.015,.28,.89,.94)],64:[(.015,.15,.90,.99)],65:[(.015,.17,.89,.99)],69:[(.015,.36,.63,.98),(.65,.36,.89,.98)],71:[(.13,.20,.75,.93)],73:[(.12,.22,.80,.91)]}
rects={1:[(.015,.25,.57,.96),(.59,.25,.88,.96)]}
if len(sys.argv)>3:
 rects={1:[tuple(map(float,r.split(","))) for r in sys.argv[3:]]}
for pn,rs in rects.items():
 for j,r in enumerate(rs): spec.append((pn,f'p{pn:02d}_v{j+1}',r))
manifest=[]
if os.path.exists(root+'/summary.json'):
 manifest=json.load(open(root+'/summary.json'))
 done={x['sheet'] for x in manifest if 'error' not in x}
 spec=[s for s in spec if s[1] not in done]

for pn,sheet,frac in spec:
 p=doc[pn-1]; r=fitz.Rect(frac[0]*p.rect.width,frac[1]*p.rect.height,frac[2]*p.rect.width,frac[3]*p.rect.height); pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=r,alpha=False); name='sheet_'+sheet; path=root+'/elevations/'+name+'.png'; pix.save(path); img=cv2.imread(path); texts=[]
 for b in p.get_text('dict',clip=r)['blocks']:
  for l in b.get('lines',[]):
   t=' '.join(s['text'] for s in l['spans']).strip(); x0,y0,x1,y1=l['bbox'];
   if t: texts.append(Text(t,1.0,x0*scale-pix.x,y0*scale-pix.y,x1*scale-pix.x,y1*scale-pix.y))
 title=next((t.text for t in texts if t.text.startswith('ELEVATION')),'ELEVATION'); view={'view_id':'V1','title':title,'type':'ELEVATION','region':[0,0,img.shape[1],img.shape[0]],'title_bbox':None}; row={'page':pn,'sheet':sheet,'title':title,'crop_pdf_points':list(r),'pixels':[pix.width,pix.height]};
 try:
  # Native text adapter and known crop; all downstream engine functions unchanged.
  texts, segments = extract(p,pix,scale)
  row['native_fe']=[t.as_dict() for t in texts if t.text.strip().upper()=='FE']
  texts+=P.find_missed_fe(img,texts)
  res,issues=P.analyse_elevation(img,view,texts,segments,strict=True); row['issues']=issues
  if res:
   viz=res.pop('_viz'); row.update({'geometry':res['detail'].get('geometry_source'),'scale':res['detail']['scale_px_per_in'],'scale_source':res['detail']['scale_source'],'units':dict(Counter(c['kind'] for c in res['cabinets'])),'cells':dict(Counter(c['kind'] for c in viz['cells'].values())),'checks':dict(Counter(s['status'] for s in res['side_checks'])),'status':P._worst([s['status'] for s in res['side_checks']]+(['REVIEW'] if issues or not res['side_checks'] else []))});
   page={'page':1,'views':[view],'view_check':{'status':'PASS'},'issues':issues,'elevations':[{'view_id':'V1','title':title,**res}]}; annotate(img,page,[viz],root+'/results/'+name+'_qc.png'); markup(img,[viz],root+'/results/'+name+'_markup.png',title=name); json.dump({'input':row,'result':res},open(root+'/results/'+name+'.json','w'),indent=2,default=lambda v:v.item() if hasattr(v,'item') else str(v))
  else: row['status']='REVIEW'
 except Exception as e: row['error']=str(e); traceback.print_exc()
 manifest.append(row); json.dump(manifest,open(root+'/summary.json','w'),indent=2); print(json.dumps(row),flush=True)
json.dump(manifest,open(root+'/summary.json','w'),indent=2)

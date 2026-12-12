from pathlib import Path
import json
from collections import Counter
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from docx import Document
from docx.shared import Inches, Pt

STATUS=('PASS','FAIL','REVIEW_REQUIRED')
def counts(d): return [d.get(k,0) for k in STATUS]
def generate(out,rows):
    w=Workbook(); w.remove(w.active)
    def sheet(name,headers,records):
        s=w.create_sheet(name); s.append(headers)
        for record in records:
            s.append([(' '+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for v in record])
        for c in s[1]: c.fill=PatternFill('solid',fgColor='17365D'); c.font=Font(color='FFFFFF',bold=True); c.alignment=Alignment(wrap_text=True)
        s.row_dimensions[1].height=32; s.freeze_panes='B2'; s.auto_filter.ref=s.dimensions
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width=min(65,max(14,max(len(str(c.value or '')) for c in col)+2))
        return s
    completed=[r for r in rows if r['status']=='COMPLETED']; summary=[]; schedule=[]; callout=[]; section=[]; detail=[]; excluded=[]
    for r in rows:
        n=r['project']; b=r.get('bubble',{}); sc=r.get('schedule',{}); c=b.get('CALLOUT_BUBBLE',{}); t=b.get('SECTION_BUBBLE',{})
        vals=counts(sc)+counts(c)+counts(t)+counts(b.get('DETAIL_BUBBLE',{})) if r['status']=='COMPLETED' else [None]*12
        summary.append([n,r['status'],r.get('pages'),*vals,r.get('coverage'),r.get('seconds'),r.get('error')])
        if r['status']!='COMPLETED': continue
        root=Path(r['folder']); s=json.loads((root/'qc_validation.json').read_text(encoding='utf-8')); b=json.loads((root/'batch_bubbles.json').read_text(encoding='utf-8'))
        for f in s['physical_findings']:
            if f['status']!='PASS': schedule.append([n,*[f.get(k) for k in ('page','sheet','code','category','kind','status','reason','annotation_id','annotation_style','markup','placement_reason')]])
        for f in b['findings']:
            if f['status']!='PASS' or f['kind'] in ('SECTION_BUBBLE','DETAIL_BUBBLE'):
                dest=callout if f['kind']=='CALLOUT_BUBBLE' else section if f['kind']=='SECTION_BUBBLE' else detail
                record=[n,*[f.get(k) for k in ('page','sheet','source_title','code','target_sheet','target_view','target_title','status','reason')]]
                if f['kind']=='SECTION_BUBBLE': record.extend(f.get(k) for k in ('reference_validation','component_validation','direction_validation','section_case_id','component_evidence','direction_evidence'))
                dest.append(record)
        for f in b['excluded_references']:
            if f.get('reason')=='SYMBOL_UNCLASSIFIED': continue
            excluded.append([n,f.get('page'),f.get('sheet'),f.get('reference',f.get('code')),f.get('reason'),json.dumps(f,default=str)])
    headers=['Project','Execution','Pages','Tag pass','Tag fail','Tag review','Callout pass','Callout fail','Callout review','Section pass','Section fail','Section review','Detail pass','Detail fail','Detail review','Coverage','Seconds','Error']
    sheet('Project summary',headers,summary)
    totals=[sum(r[i] or 0 for r in summary) for i in range(2,15)]
    sheet('Totals',['Metric','Value'],[['Completed',len(completed)],['Failed',len(rows)-len(completed)]]+list(zip(headers[2:15],totals)))
    sheet('Schedule findings',['Project','Page','Sheet','Tag','Category','Kind','Status','Reason','QC ID','Style','Markup','Placement'],schedule)
    bh=['Project','Page','Sheet','Source title','Bubble','Target sheet','Target view','Target title','Status','Reason']
    sheet('Callout findings',bh,callout); sheet('Section findings',bh+['Reference validation','Component validation','Direction validation','Case ID','Component evidence','Direction evidence'],section)
    sheet('Detail findings',bh,detail)
    sheet('Excluded references',['Project','Page','Sheet','Reference','Reason','Raw evidence'],excluded)
    sheet('Read me',['Note'],[['Physical tag counts only. Section review means component title or reference evidence is uncertain.'],['Zero detections are not proof of success.'],['Counts are engine outcomes, not measured accuracy. Failed runs excluded from totals.']])
    w.save(out/'Consolidated_Results.xlsx')
    d=Document(); sec=d.sections[0]; sec.top_margin=sec.bottom_margin=Inches(.7); sec.left_margin=sec.right_margin=Inches(.65)
    d.styles['Normal'].font.size=Pt(10); d.add_heading('Drawing vs Scheduling | Batch results',0)
    d.add_paragraph(f'{len(completed)} of {len(rows)} processed projects completed. Failed runs are excluded from totals.')
    for title,indices,labels in [('Material and hardware',[3,4,5],['PASS','FAIL','Review']),('Callout bubbles',[6,7,8],['PASS','FAIL','Review']),('Section bubbles',[9,10,11],['PASS','FAIL','Review']),('Detail bubbles',[12,13,14],['PASS','FAIL','Review'])]:
        d.add_heading(title,1); table=d.add_table(rows=1,cols=4); table.style='Light Shading Accent 1'
        for cell,val in zip(table.rows[0].cells,['Project',*labels]): cell.text=val
        for r in summary:
            for cell,val in zip(table.add_row().cells,[Path(r[0]).stem,*[r[i] for i in indices]]): cell.text=str(val) if val is not None else 'Not tested'
        for cell,val in zip(table.add_row().cells,['TOTAL',*[sum(r[i] or 0 for r in summary) for i in indices]]): cell.text=str(val)
    d.add_heading('Coverage and limitations',1); d.add_paragraph('Section checks use target captions; detail checks use sheet title evidence. PASS rates are not measured accuracy.')
    for r in rows:
        if r['status']!='COMPLETED' or r.get('coverage','').startswith('ZERO'): d.add_paragraph(r['project']+': '+r.get('error',r.get('coverage','')))
    d.add_paragraph('See the Excel register for individual findings and excluded references.'); d.save(out/'Consolidated_Report.docx')

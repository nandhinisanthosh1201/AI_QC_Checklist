"""Sequential, resumable batch execution of the unchanged V3.21 rules."""
import argparse, hashlib, json, subprocess, sys, time, os
from pathlib import Path
from collections import Counter

HERE=Path(__file__).resolve().parent

def save(path, data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2,default=str),encoding='utf-8'); tmp.replace(path)

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def fingerprint(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def worker(source, out, no_markup, style, audit_path=None):
    from phase2_drawing_extractor import run,dump
    from phase3_validation import validate
    from qc_markup import annotate
    from callout_geometry import mark_geometry
    from bubble_qc import check_bubbles
    from bubble_terminal import report_bubbles
    from generalization import output_root
    root=output_root(out,source); root.mkdir(parents=True,exist_ok=True)
    timings={}; t=time.monotonic()
    data=run(source,out,False); timings['extraction']=time.monotonic()-t; t=time.monotonic()
    print('STAGE schedule validation',flush=True)
    result=validate(data,{}); timings['validation']=time.monotonic()-t; t=time.monotonic()
    dump(root/'result.json',data)
    if not no_markup:
        print('STAGE PDF annotation',flush=True)
        annotate(source,root/'qc_annotated.pdf',result,style)
    dump(root/'qc_validation.json',result)
    timings['annotation_and_json']=time.monotonic()-t; t=time.monotonic()
    audit=load(audit_path) if audit_path else {}
    if audit_path and audit.get("pdf_sha256")!=fingerprint(source): raise ValueError("Section audit PDF hash mismatch")
    print('STAGE bubble validation',flush=True)
    bubbles=check_bubbles(mark_geometry(data,source),audit)
    timings['bubble_validation']=time.monotonic()-t
    timings['native_pdf_profiles']=data.get('performance_profiles',{})
    timings['extraction_stage_seconds']=data.get('extraction_stage_seconds',{})
    timings['page_timings']=data.get('page_timings',[])
    timings['engine_version']='V3_34'
    save(root/'performance.json',timings)
    save(root/'batch_bubbles.json',bubbles); report_bubbles(bubbles,source.name)
    print('Schedule physical summary:',result['physical_summary'],flush=True)

def collect(root, row):
    s=load(root/'qc_validation.json'); b=load(root/'batch_bubbles.json'); d=load(root/'result.json')
    row['pages']=len(d['pages']); row['schedule']=s['physical_summary']; row['bubble']=b['by_check']; row['excluded']=dict(Counter(x['reason'] for x in b['excluded_references']))
    row['coverage']='NOT VERIFIED' if b['findings'] else 'ZERO DETECTIONS - CHECK EXTRACTION'
    return row

def reports(out, rows):
    from batch_reports import generate
    save(out/'Batch_Results.json',rows); generate(out,rows)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--timeout',type=int,default=1800); p.add_argument('--force',action='store_true'); p.add_argument('--no-markup',action='store_true'); p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS); p.add_argument('--annotation-style',choices=['minimal','side','leader','numbered'],default='leader');p.add_argument("--section-audit-dir",type=Path); p.add_argument("--section-audit",type=Path,help=argparse.SUPPRESS);a=p.parse_args()
    inp=a.input.resolve(); out=a.output.resolve()
    if a.worker: worker(inp,out,a.no_markup,a.annotation_style,a.section_audit); return
    if not inp.is_dir(): p.error('Input must be a folder')
    if inp==out or inp.is_relative_to(out): p.error('Output must not contain the input folder')
    paths=sorted(x for x in inp.rglob('*') if x.is_file() and x.suffix.lower()=='.pdf' and not x.resolve().is_relative_to(out))
    if not paths: p.error('No PDFs found')
    out.mkdir(parents=True,exist_ok=True); rows=[]
    version=hashlib.sha256(''.join(fingerprint(x) for x in sorted(HERE.glob('*.py'))).encode()).hexdigest()
    for i,source in enumerate(paths,1):
        rel=source.relative_to(inp).as_posix(); key=hashlib.sha256(rel.encode()).hexdigest()[:16]; job=out/'Projects'/key; job.mkdir(parents=True,exist_ok=True)
        root=job/source.stem.strip().rstrip('. '); state=job/'state.json'; audit_path=(a.section_audit_dir.resolve()/(fingerprint(source)+".json")) if a.section_audit_dir else None
        if audit_path and not audit_path.is_file(): audit_path=None
        signature=[fingerprint(source),version,a.no_markup,a.annotation_style,fingerprint(audit_path) if audit_path else None,os.getenv('QC_CACHE_PAGES','2'),os.getenv('QC_DERIVED_CACHE','1')]
        row={'project':rel,'folder':str(root),'signature':signature,'status':'RUNNING','engine_version':'V3_34'}; start=time.monotonic()
        print(f'[{i}/{len(paths)}] {rel}',flush=True)
        try:
            old=load(state) if state.exists() else {}
            if not a.force and old.get('signature')==signature and old.get('status')=='COMPLETED' and (a.no_markup or (root/'qc_annotated.pdf').is_file()):
                row=collect(root,old); print('Resumed completed project',flush=True)
            else:
                save(state,row)
                cmd=[sys.executable,'-u',str(HERE/'batch_runner.py'),'--worker','--input',str(source),'--output',str(job),'--annotation-style',a.annotation_style]
                if audit_path: cmd.extend(["--section-audit",str(audit_path)])
                if a.no_markup: cmd.append('--no-markup')
                with (job/'terminal_log.txt').open('w',encoding='utf-8') as log:
                    with subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,cwd=HERE) as proc:
                        try:
                            with (job/'terminal_log.txt').open('r',encoding='utf-8',errors='replace') as reader:
                                last=time.monotonic()
                                while proc.poll() is None:
                                    for line in reader: print(line.rstrip(),flush=True)
                                    if a.timeout and time.monotonic()-start>=a.timeout:raise subprocess.TimeoutExpired(cmd,a.timeout)
                                    if time.monotonic()-last>=15:
                                        print(f'Worker running: {time.monotonic()-start:.0f}s elapsed',flush=True);last=time.monotonic()
                                    time.sleep(.25)
                                for line in reader: print(line.rstrip(),flush=True)
                            if proc.returncode:raise subprocess.CalledProcessError(proc.returncode,cmd)
                        finally:
                            if proc.poll() is None:proc.kill();proc.wait()
                collect(root,row); row['status']='COMPLETED'; row['seconds']=round(time.monotonic()-start,2)
        except Exception as e:
            row={'project':rel,'folder':str(root),'signature':signature,'status':'FAILED','error':str(e),'seconds':round(time.monotonic()-start,2)}
        save(state,row); rows.append(row); save(out/'Batch_Results.json',rows); print(row['status'],flush=True)
    reports(out,rows)
    print('Reports:',out,flush=True)
if __name__=='__main__': main()

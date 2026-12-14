"""Local web UI for exactly one ARCH-vs-submittal v1 check at a time."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

from import_pdfs import import_pdf, safe_name
from src.main import resolve_active_rule, clean_sheet_name
from src.models.data_models import RuleDefinition, SubmittalMetadataItem
from src.pipeline.stage2_arch_preprocessing import convert_schedule_excel_to_json, extract_visible_tags
from src.pipeline.stage3_rule_engine import execute_arch_rule
from src.pipeline.stage4_markup import apply_markup
from src.pipeline.stage5_output_handler import save_result

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / 'projects'
app = FastAPI(title='QUADE V1 QC', version='1.0')


def project_dir(project_id: str) -> Path:
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', project_id):
        raise HTTPException(400, 'Project ID must use letters, digits, underscore or hyphen.')
    return PROJECTS / project_id


def get_project(project_id: str) -> tuple[Path, dict]:
    root = project_dir(project_id)
    manifest = root / 'ui_manifest.json'
    if not manifest.is_file():
        raise HTTPException(404, 'Project not found')
    return root, json.loads(manifest.read_text(encoding='utf-8'))


def write_project(root: Path, record: dict):
    root.mkdir(parents=True, exist_ok=True)
    dest = root / 'ui_manifest.json'
    temp = dest.with_suffix('.tmp')
    temp.write_text(json.dumps(record, indent=2), encoding='utf-8')
    temp.replace(dest)


def within(root: Path, rel: str) -> Path:
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()):
        raise HTTPException(400, 'Invalid project file path')
    return path


def file_url(project_id: str, path: Path, root: Path) -> str:
    from urllib.parse import quote
    return f'/api/projects/{project_id}/files/{quote(path.relative_to(root).as_posix())}'


async def save_upload(upload: UploadFile, directory: Path, suffixes: tuple[str, ...]) -> tuple[Path, str]:
    filename = Path(upload.filename or '').name
    if Path(filename).suffix.lower() not in suffixes:
        raise HTTPException(400, f'Expected {", ".join(suffixes)} file')
    directory.mkdir(parents=True, exist_ok=True)
    temp = directory / (uuid.uuid4().hex + '.upload')
    digest = hashlib.sha256()
    size = 0
    try:
        with temp.open('wb') as out:
            while data := await upload.read(1024 * 1024):
                size += len(data)
                if size > 250 * 1024 * 1024:
                    raise HTTPException(413, 'File exceeds 250 MB limit')
                digest.update(data)
                out.write(data)
        if size == 0:
            raise HTTPException(400, 'Uploaded file is empty')
        safe_file = re.sub(r'[^A-Za-z0-9_.-]+', '_', Path(filename).stem).strip('._')[:75] or 'drawing'
        dest = directory / f'{safe_file}_{digest.hexdigest()[:10]}{Path(filename).suffix.lower()}'
        if dest.exists():
            temp.unlink()
        else:
            temp.replace(dest)
        return dest, digest.hexdigest()
    finally:
        temp.unlink(missing_ok=True)


def all_arch_crops(root: Path, project: dict):
    active = project.get('arch') or {}
    folder = active.get('crop_folder')
    if not folder:
        return []
    base = within(root, f'crop/arch_crop/{folder}')
    if not base.exists():
        return []
    return [p for p in sorted(base.rglob('*.pdf')) if p.is_file()]


def arch_candidates(root: Path, project: dict, arch_ref: str):
    files = all_arch_crops(root, project)
    if not arch_ref or arch_ref.upper() in ('NA', 'N/A'):
        return []
    if '/' in arch_ref:
        number, sheet = arch_ref.split('/', 1)
        sheet = clean_sheet_name(sheet)
        nums = {number.strip(), number.strip().lstrip('0') or '0', number.strip().zfill(2)}
        return [p for p in files if p.parent.name.casefold() == sheet.casefold()
                and p.stem.rsplit('_', 1)[-1] in nums]
    sheet = clean_sheet_name(arch_ref)
    return [p for p in files if p.parent.name.casefold() == sheet.casefold()]


def indexed_views(root: Path, mod: dict):
    pdf_folder = mod['crop_folder']
    meta = within(root, f'meta_data_json/{pdf_folder}')
    views = []
    if not meta.exists():
        return views
    for f in sorted(meta.rglob('*.json')):
        data = json.loads(f.read_text(encoding='utf-8'))
        for i, row in enumerate(data):
            rel = row.get('source_file', '')
            crop = within(root, rel)
            if not crop.is_file():
                continue
            views.append({'view_id': f'{f.parent.name}:{i}', 'sheet': f.parent.name,
                          'view_name': row['view_name'], 'view_type': row['view_type'],
                          'arch_ref': row['arch_ref'], 'source_file': rel})
    return views


def v1_rules(root: Path):
    schedule = root / 'schedule' / 'schedule.json'
    data = json.loads(schedule.read_text(encoding='utf-8')) if schedule.exists() else {}
    output = []
    for path in sorted((ROOT / 'rules').glob('*.json')):
        rule = json.loads(path.read_text(encoding='utf-8'))
        if rule.get('validation_flow') != 'arch_vs_submittal_v1':
            continue
        schedule_name = (rule.get('scope_identification') or {}).get('schedule_name', 'Schedule')
        items = data.get(schedule_name, next(iter(data.values()), []))
        rows = []
        for i, item in enumerate(items):
            lower = {k.lower(): v for k, v in item.items()}
            group = lower.get('schedule_category') or lower.get('common_rule_group')
            if str(group or '').casefold() != str(rule.get('common_rule_group') or '').casefold():
                continue
            rows.append({'row_index': i, 'tag': lower.get('tag') or lower.get('code / tag'),
                         'description': lower.get('description'), 'views_to_check': lower.get('views_to_check')})
        output.append({'rule_file': path.name, 'rule_id': rule['rule_id'],
                       'rule_name': rule['rule_name'], 'items': rows,
                       'schedule_name': schedule_name})
    return output


@app.get('/', response_class=HTMLResponse)
def home():
    return (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')


@app.get('/api/projects')
def projects():
    if not PROJECTS.exists():
        return []
    output = []
    for f in sorted(PROJECTS.glob('*/ui_manifest.json')):
        try:
            p = json.loads(f.read_text(encoding='utf-8'))
            output.append({'project_id': p['project_id'], 'name': p['name'],
                           'arch': p.get('arch'), 'schedule': p.get('schedule'),
                           'mods': p.get('mods', [])})
        except (KeyError, ValueError):
            continue
    return output


@app.post('/api/projects')
def create_project(project_id: Annotated[str, Form()], name: Annotated[str, Form()]):
    root = project_dir(project_id)
    if (root / 'ui_manifest.json').exists():
        raise HTTPException(409, 'Project ID already exists')
    if not name.strip():
        raise HTTPException(400, 'Project name is required')
    record = {'project_id': project_id, 'name': name.strip(), 'arch': None,
              'schedule': None, 'mods': [], 'runs': []}
    existing_excel = sorted((root / 'schedule').glob('*.xlsx'))
    if existing_excel:
        excel = existing_excel[-1]
        schedule_json = root / 'schedule' / 'schedule.json'
        convert_schedule_excel_to_json(str(excel), str(schedule_json))
        record['schedule'] = {'excel': excel.relative_to(root).as_posix(),
                              'json': schedule_json.relative_to(root).as_posix(),
                              'sha256': hashlib.sha256(excel.read_bytes()).hexdigest()}
    write_project(root, record)
    return record


@app.post('/api/projects/{project_id}/arch')
async def upload_arch(project_id: str, file: Annotated[UploadFile, File()]):
    root, record = get_project(project_id)
    path, digest = await save_upload(file, root / 'sources' / 'arch', ('.pdf',))
    old = record.get('arch')
    if old and old['sha256'] == digest and all_arch_crops(root, record):
        return {'reused': True, 'arch': old, 'views': len(all_arch_crops(root, record))}
    try:
        summary = import_pdf(path, 'arch', root=root)
    except Exception as exc:
        raise HTTPException(422, f'ARCH import failed: {exc}') from exc
    record['arch'] = {'source': path.relative_to(root).as_posix(), 'sha256': digest,
                      'crop_folder': safe_name(path.stem)}
    write_project(root, record)
    return {'reused': False, 'arch': record['arch'], 'import': summary}


@app.post('/api/projects/{project_id}/schedule')
async def upload_schedule(project_id: str, file: Annotated[UploadFile, File()]):
    root, record = get_project(project_id)
    path, digest = await save_upload(file, root / 'schedule', ('.xlsx',))
    dest = root / 'schedule' / 'schedule.json'
    try:
        convert_schedule_excel_to_json(str(path), str(dest))
        rules = v1_rules(root)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, f'Schedule conversion failed: {exc}') from exc
    record['schedule'] = {'excel': path.relative_to(root).as_posix(), 'json': dest.relative_to(root).as_posix(),
                          'sha256': digest}
    write_project(root, record)
    return {'schedule': record['schedule'], 'rules': rules}


@app.post('/api/projects/{project_id}/mods')
async def upload_mod(project_id: str, file: Annotated[UploadFile, File()], label: Annotated[str, Form()]):
    root, record = get_project(project_id)
    if not label.strip():
        raise HTTPException(400, 'Mod label is required')
    path, digest = await save_upload(file, root / 'sources' / 'submittal', ('.pdf',))
    old = next((m for m in record['mods'] if m['sha256'] == digest), None)
    if old:
        return {'reused': True, 'mod': old, 'views': indexed_views(root, old)}
    try:
        summary = import_pdf(path, 'submittal', root=root)
    except Exception as exc:
        raise HTTPException(422, f'Submittal import failed: {exc}') from exc
    mod = {'mod_id': uuid.uuid4().hex[:12], 'label': label.strip(),
           'source': path.relative_to(root).as_posix(), 'sha256': digest,
           'crop_folder': safe_name(path.stem)}
    record['mods'].append(mod)
    write_project(root, record)
    return {'reused': False, 'mod': mod, 'import': summary, 'views': indexed_views(root, mod)}


@app.get('/api/projects/{project_id}/mods/{mod_id}/views')
def list_views(project_id: str, mod_id: str):
    root, record = get_project(project_id)
    mod = next((m for m in record['mods'] if m['mod_id'] == mod_id), None)
    if not mod:
        raise HTTPException(404, 'Mod not found')
    views = indexed_views(root, mod)
    for v in views:
        v['crop_url'] = file_url(project_id, within(root, v['source_file']), root)
        candidates = arch_candidates(root, record, v['arch_ref'])
        v['arch_candidates'] = [{'path': p.relative_to(root).as_posix(), 'url': file_url(project_id, p, root)} for p in candidates]
    return views


@app.get('/api/projects/{project_id}/arch-crops')
def list_arch_crops(project_id: str):
    root, record = get_project(project_id)
    return [{'path': p.relative_to(root).as_posix(), 'url': file_url(project_id, p, root)} for p in all_arch_crops(root, record)]


@app.get('/api/projects/{project_id}/rules')
def rules(project_id: str):
    root, _ = get_project(project_id)
    return v1_rules(root)


class CheckRequest(BaseModel):
    mod_id: str
    view_id: str
    rule_file: str
    row_index: int


@app.post('/api/projects/{project_id}/checks')
def check(project_id: str, request: CheckRequest):
    root, project = get_project(project_id)
    mod = next((m for m in project['mods'] if m['mod_id'] == request.mod_id), None)
    if not mod:
        raise HTTPException(404, 'Mod not found')
    view_data = next((v for v in indexed_views(root, mod) if v['view_id'] == request.view_id), None)
    if not view_data:
        raise HTTPException(404, 'View not found in selected mod')
    available = next((r for r in v1_rules(root) if r['rule_file'] == request.rule_file), None)
    if not available:
        raise HTTPException(400, 'Rule not available for the project schedule')
    row = next((r for r in available['items'] if r['row_index'] == request.row_index), None)
    if not row:
        raise HTTPException(400, 'Selected schedule row does not belong to this rule')
    matches = arch_candidates(root, project, view_data['arch_ref'])
    arch = matches[0] if len(matches) == 1 else None
    schedule_path = root / 'schedule' / 'schedule.json'
    if not schedule_path.exists():
        raise HTTPException(409, 'Project schedule is missing')
    schedule = json.loads(schedule_path.read_text(encoding='utf-8'))
    items = schedule.get(available['schedule_name'], next(iter(schedule.values()), []))
    if request.row_index >= len(items):
        raise HTTPException(409, 'Schedule row changed. Reload rule options.')
    raw = json.loads((ROOT / 'rules' / request.rule_file).read_text(encoding='utf-8'))
    rule = RuleDefinition(**raw)
    rule = resolve_active_rule(rule, items[request.row_index], rule.scope_identification.match_field if rule.scope_identification else 'code / tag')
    source = within(root, view_data['source_file'])
    view = SubmittalMetadataItem(view_name=view_data['view_name'], arch_ref=view_data['arch_ref'],
                                view_type=view_data['view_type'], source_file=str(source))
    tags = arch.with_name(arch.stem + '_tags.json') if arch else None
    if arch and (not tags.exists() or tags.stat().st_mtime < arch.stat().st_mtime):
        try:
            extract_visible_tags(str(arch), str(tags))
        except Exception as exc:
            raise HTTPException(422, f'ARCH text extraction failed: {exc}') from exc
    result = execute_arch_rule(view, rule, str(tags) if tags else '', str(schedule_path))
    if arch is None and view.arch_ref.upper() not in ('NA', 'N/A') and result.status == 'REVIEW_REQUIRED':
        result.reasoning = ('No ARCH crop matches this view reference automatically.' if not matches
                            else 'Multiple ARCH crops match this view reference automatically.')
    run_id = uuid.uuid4().hex[:16]
    base = root / 'runs' / run_id
    output = base / 'artifacts'
    sub_id = mod['mod_id']
    crop_id = source.stem
    label = rule.rule_id + (f'_{rule.active_code_tag}' if rule.active_code_tag else '')
    markup_dir = output / sub_id / crop_id / label
    markup = apply_markup(view, result, rule, str(markup_dir)) if result.needs_markup else ''
    save_result(sub_id, crop_id, rule, result, markup, view, 'Resolved ARCH view' if arch else 'Unresolved', str(output))
    result_path = markup_dir / 'result.json'
    run = {'run_id': run_id, 'mod_id': request.mod_id, 'mod_label': mod['label'],
           'view_id': request.view_id, 'sheet': view_data['sheet'], 'view_name': view.view_name,
           'view_type': view.view_type, 'submittal_crop': view_data['source_file'],
           'arch_ref': view.arch_ref, 'arch_crop': arch.relative_to(root).as_posix() if arch else None,
           'rule_file': request.rule_file, 'rule_id': rule.rule_id,
           'tag': rule.active_code_tag, 'description': rule.active_description,
           'schedule_sha256': project['schedule']['sha256'], 'status': result.status,
           'reasoning': result.reasoning, 'result_file': result_path.relative_to(root).as_posix(),
           'markup_file': Path(markup).relative_to(root).as_posix() if markup else None}
    project['runs'].append(run)
    write_project(root, project)
    return {**run, 'result': json.loads(result_path.read_text(encoding='utf-8')),
            'submittal_url': file_url(project_id, source, root),
            'markup_url': file_url(project_id, Path(markup), root) if markup else None}


@app.get('/api/projects/{project_id}/runs')
def runs(project_id: str):
    _, record = get_project(project_id)
    return record['runs']


class ReviewRequest(BaseModel):
    reviewer: str
    corrected_status: str
    reason: str


@app.post('/api/projects/{project_id}/runs/{run_id}/reviews')
def review(project_id: str, run_id: str, payload: ReviewRequest):
    root, record = get_project(project_id)
    run = next((x for x in record['runs'] if x['run_id'] == run_id), None)
    if not run:
        raise HTTPException(404, 'Run not found')
    if not payload.reviewer.strip() or not payload.reason.strip():
        raise HTTPException(400, 'Reviewer and reason are required')
    if payload.corrected_status not in ('PASS','FAIL','REVIEW_REQUIRED','OMITTED'):
        raise HTTPException(400, 'Invalid corrected status')
    from datetime import datetime, timezone
    item = {'review_id': uuid.uuid4().hex[:12], 'run_id': run_id, 'project_id': project_id,
            'actual_status': run['status'], 'corrected_status': payload.corrected_status,
            'reason': payload.reason.strip(), 'reviewer': payload.reviewer.strip(),
            'reviewed_at': datetime.now(timezone.utc).isoformat()}
    path = root / 'reviews' / (item['review_id'] + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(item, indent=2), encoding='utf-8')
    return item


@app.get('/api/projects/{project_id}/report.csv')
def report(project_id: str):
    _, record = get_project(project_id)
    buf = io.StringIO()
    fields = ['run_id','mod_label','sheet','view_name','arch_ref','rule_id','tag','description','status','reasoning','result_file','markup_file']
    out = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore')
    out.writeheader()
    out.writerows(record['runs'])
    return StreamingResponse(iter([buf.getvalue()]), media_type='text/csv',
                             headers={'Content-Disposition': f'attachment; filename="{project_id}_v1_report.csv"'})


@app.get('/api/projects/{project_id}/files/{file_path:path}')
def project_file(project_id: str, file_path: str):
    root, _ = get_project(project_id)
    path = within(root, file_path)
    if not path.is_file() or path.suffix.lower() not in ('.pdf','.png','.json'):
        raise HTTPException(404, 'File not found')
    return FileResponse(path)

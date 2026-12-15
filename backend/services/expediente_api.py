"""Permission-scoped access to audit snapshots. Re-check access on every request."""

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from services import expediente_audit as audit, pendientes
from services.authorization import require_module_access

router = APIRouter(prefix='/expedientes-auditoria',tags=['pendientes'])


def group_owners(records, admins):
    # Only merge a legacy first name with a unique, already visible admin.
    visible = {r['owner'] for r in records}
    aliases = {}
    for email in admins:
        aliases.setdefault(email.split('@')[0].split('.')[0],set()).add(email)
    for r in records:
        options = aliases.get(r['owner'],set())
        if len(options)==1 and options <= visible:
            r['owner'] = next(iter(options))
    return sorted(records,key=lambda x:(x['owner'],x['client']))


def view(rows, report, *, historical=False, central=False, source=audit.SOURCE):
    by_key = {audit.identity(r):r for r in rows if audit.eligible(r)}
    records = []
    for record in report.get('records',[]):
        if record.get('source',audit.SOURCE)!=source:
            continue
        current = by_key.get(record['key'])
        if not historical and (audit.ROOT/'changed'/record['key']).exists():
            continue
        if not current and not (historical and central):
            continue
        if historical and record['result']['state']=='complete':
            continue
        records.append({**{k:record[k] for k in ('client','policy','owner','result')},
                        'reference':record.get('reference',''),
                        'row':current['source_row'] if current else None,
                        'folder':current.get('folder_id') if current else None})
    if not historical:
        known = {item['row'] for item in records}
        for r in by_key.values():
            if r['source_row'] not in known:
                s = r['summary']
                records.append(dict(row=r['source_row'],folder=r.get('folder_id'),
                    owner=s.get('Responsable','').strip().lower() or 'Sin asignar',
                    reference=s.get('Folio DCN') or s.get('Folio Titán',''),
                    client=pendientes._client_name_from_row(r),policy=s.get('Póliza',''),
                    result=dict(state='unknown',count=None,present=[],missing=[],methods=[],detected=[],
                                issues=['Pendiente de análisis o cambios posteriores al corte'])))
    return sorted(records,key=lambda x:(x['owner'],x['client']))


@router.get('')
def overview(response:Response, week:str='', source:Literal['emision-servicios','siniestros']='emision-servicios', profile=Depends(require_module_access('pendientes'))):
    response.headers['Cache-Control']='private, no-store'
    weeks = sorted((audit.ROOT/'weekly').glob('*.json'),reverse=True) if profile.is_admin else []
    available = {f.stem:f for f in weeks}
    if source==audit.claims.SOURCE:
        available = {key:file for key,file in available.items()
                     if any(r.get('source')==source for r in audit.load(file)['records'])}
    if week and week not in available:
        raise HTTPException(404,'Corte no disponible')
    data = pendientes.load_pending_source(pendientes.SOURCES[source])
    rows = pendientes.scope_pending_rows(data['rows'],profile)
    report = audit.load(available[week] if week else audit.ROOT/'latest.json',{})
    status = audit.load(audit.ROOT/'status.json',{})
    records = view(rows,report,historical=bool(week),central=profile.is_central_admin,source=source)
    for record in records:
        record['filter_owner'] = audit.owner_key(record['owner'])
    if profile.is_admin:
        records = group_owners(records,[p.username for p in pendientes.list_access_profiles() if p.is_admin])
    at = report.get('claims_at',report.get('at')) if source==audit.claims.SOURCE else report.get('at')
    return dict(source=source,at=at,weeks=list(available),running=bool(status.get('running')),
                queued=(audit.ROOT/'requested.json').exists(),failed=bool(status.get('failed')),
                records=records)


@router.post('/revisar')
def request(profile=Depends(require_module_access('pendientes',operation=True))):
    if not profile.is_central_admin:
        raise HTTPException(403,'Se requiere administración central para revisar todos los expedientes.')
    audit.request_review()
    return {'queued':True}

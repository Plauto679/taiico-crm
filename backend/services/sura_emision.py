"""Upload, review and apply one consolidated record per SURA policy."""
from datetime import date, datetime, timedelta
import hashlib
import io
from pathlib import Path
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import defer
from starlette.concurrency import run_in_threadpool

from database import SessionLocal, SuraEmissionLoad, SuraPortfolioHistory
from parsers.sura_emision import digest, parse_workbook, statistics, consolidate_policies
from services.authorization import current_access_profile, require_module_access
from services.agent_scope import require_insurer_access, resolve_agent_scope

router = APIRouter(prefix='/sura-emision', tags=['sura-emision'])
MAX_BYTES = 25 * 1024 * 1024


def applied_loads(db):
    return db.query(SuraEmissionLoad).options(defer(SuraEmissionLoad.original)).filter(
        SuraEmissionLoad.applied_at.isnot(None)).order_by(SuraEmissionLoad.applied_at, SuraEmissionLoad.id).all()


def revision(loads):
    return digest([load.id for load in loads])


def policies_from(loads):
    policies = {}
    for load in loads:
        for policy in consolidate_policies(load.parsed):
            policies[policy['id']] = {**policy, 'source': {'filename': load.filename, 'sha256': load.sha256,
                'loaded_at': load.applied_at.isoformat() + 'Z', 'load_id': load.id}}
    return policies


def allowed(profile, summary):
    scope = resolve_agent_scope(profile)
    # Do not reveal another agent's lines in a multi-agent policy.
    return scope is None or (bool(summary['agent_codes']) and all(scope.allows_key(k) for k in summary['agent_codes']))


def require_view(profile, view):
    require_insurer_access(profile, 'SURA')
    module = {'cartera': 'cartera', 'renovaciones': 'renovaciones'}.get(view)
    if not module or not profile.can_read(module):
        raise HTTPException(403, 'No tienes permiso para consultar esta vista')


def prepare_load(db, content, filename, username):
    parsed = parse_workbook(io.BytesIO(content))
    loads = applied_loads(db)
    current = policies_from(loads)
    stats = statistics(parsed)
    incoming = {p['id'] for p in parsed['policies']}
    stats.update(replaced_policies=len(incoming & current.keys()),
                 preserved_policies=len(current.keys() - incoming))
    load = SuraEmissionLoad(filename=Path(filename).name[:255], sha256=hashlib.sha256(content).hexdigest(),
                            created_by=username, original=content, parsed=parsed, base_revision=revision(loads))
    db.add(load)
    db.commit()
    return {'token': load.id, 'filename': load.filename, 'sha256': load.sha256, 'stats': stats}


@router.post('/preview')
async def preview(file: UploadFile = File(...), profile=Depends(require_module_access('carga_bases', operation=True))):
    require_insurer_access(profile, 'SURA')
    try:
        if not (file.filename or '').lower().endswith('.xlsx'):
            raise HTTPException(422, 'Selecciona un reporte .xlsx')
        content = await file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, 'El reporte supera 25 MB')
        def prepare():
            with SessionLocal() as db:
                return prepare_load(db, content, file.filename, profile.username)
        return await run_in_threadpool(prepare)
    except (ValueError, KeyError, BadZipFile) as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()


class ApplyRequest(BaseModel):
    complete_policies: bool = False


def apply_load(db, token, username, complete_policies, profile=None):
    from services.sura_clients import sync_policy_clients
    load = db.query(SuraEmissionLoad).filter_by(id=token, created_by=username).with_for_update().first()
    if load is None:
        raise HTTPException(404, 'Vista previa no encontrada')
    if load.applied_at is not None:
        sync = sync_policy_clients(db, policies_from(applied_loads(db)).values(), profile=profile)
        db.commit()
        return {'applied': True, 'filename': load.filename, 'stats': statistics(load.parsed), 'client_sync': sync}
    if not complete_policies:
        raise HTTPException(422, 'Confirma que el reporte incluye la información completa de las pólizas incluidas')
    if datetime.utcnow() - load.created_at > timedelta(hours=24):
        raise HTTPException(409, 'La vista previa venció. Vuelve a analizar el archivo')
    loads = applied_loads(db)
    if revision(loads) != load.base_revision:
        raise HTTPException(409, 'La base cambió después de la vista previa. Vuelve a analizar el archivo')
    # Identical files are a successful no-op, not a new version of the portfolio.
    if not any(old.sha256 == load.sha256 for old in loads):
        load.applied_at = datetime.utcnow()
        loads.append(load)
    sync = sync_policy_clients(db, policies_from(loads).values(), profile=profile)
    db.commit()
    return {'applied': True, 'filename': load.filename, 'stats': statistics(load.parsed), 'client_sync': sync}


@router.post('/apply/{token}')
def apply(token: str, request: ApplyRequest, profile=Depends(require_module_access('carga_bases', operation=True))):
    require_insurer_access(profile, 'SURA')
    # Serialize applications across workers, not just within one Python process.
    import fcntl
    from services.base_loads import staging_root
    with (staging_root() / 'sura-emision-apply.lock').open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            with SessionLocal() as db:
                return apply_load(db, token, profile.username, request.complete_policies, profile)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


@router.get('/latest')
def latest_load(profile=Depends(require_module_access('carga_bases'))):
    require_insurer_access(profile, 'SURA')
    with SessionLocal() as db:
        load = db.query(SuraEmissionLoad.filename, SuraEmissionLoad.applied_at).filter(
            SuraEmissionLoad.applied_at.isnot(None)).order_by(
                SuraEmissionLoad.applied_at.desc(), SuraEmissionLoad.id.desc()).first()
        return {'latest': {'filename': load.filename, 'applied_at': load.applied_at.isoformat() + 'Z'} if load else None}


def agent_names(policy):
    values = policy.get('varying', {}).get('AGENTE', [policy.get('common', {}).get('AGENTE')])
    return list(dict.fromkeys(str(value).strip() for value in values if value and str(value).strip()))


def agent_directory(policies, profile):
    # Only infer a document's agent when visible emission rows agree on a single name.
    names = {}
    for policy in policies:
        codes = policy.get('agent_codes', [])
        if len(codes) == 1 and codes[0] and allowed(profile, policy):
            names.setdefault(codes[0], set()).update(agent_names(policy))
    return {code: next(iter(values)) for code, values in names.items() if len(values) == 1}


def portfolio_view(db, emissions, profile, policy_id=None):
    """Historical rows fill gaps only. Never feed assignments into collection or delivery."""
    from services.sura_document_registry import with_documents, apply_statuses
    current = with_documents(db, emissions)
    history = db.query(SuraPortfolioHistory)
    if policy_id is not None:
        history = history.filter_by(policy_id=policy_id)
    fallback = {}
    for record in history:
        past = record.summary
        existing = current.get(record.policy_id)
        if existing is None:
            fallback[record.policy_id] = dict(past)
        elif allowed(profile, past) and set(past['agent_codes']) != set(existing['agent_codes']):
            existing['previous_agents'] = ' · '.join([*past['agent_codes'], *agent_names(past)])
    if fallback:
        current.update(apply_statuses(db, fallback))
    return current


@router.get('/periods', include_in_schema=False)
@router.get('/policies')
def list_policies(view: str = 'cartera', start_date: date | None = None, end_date: date | None = None,
                 risk_type: str | None = None, profile=Depends(current_access_profile)):
    require_view(profile, view)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, 'El rango de fechas está invertido')
    with SessionLocal() as db:
        loads = applied_loads(db)
        rows = []
        excluded_dates = 0
        available_risks = set()
        emissions = policies_from(loads)
        directory = agent_directory(emissions.values(), profile) if view == 'renovaciones' else {}
        for policy in portfolio_view(db, emissions, profile).values():
            row = dict(policy)
            if not allowed(profile, row):
                continue
            available_risks.update(row['risk_types'])
            if view == 'renovaciones' and not row['valid_dates']:
                excluded_dates += 1
                continue
            deadline = date.fromisoformat(row['end_date'])
            if (start_date and deadline < start_date) or (end_date and deadline > end_date):
                continue
            if risk_type and risk_type not in row['risk_types']:
                continue
            if view == 'renovaciones':
                row['agent_names'] = agent_names(row) or list(dict.fromkeys(
                    directory[code] for code in row.get('agent_codes', []) if code in directory
                ))
            # Detailed common/variant values are fetched only when a row is opened.
            for field in ('common', 'varying', 'risk_details', 'references', 'reported_periods'):
                row.pop(field, None)
            rows.append(row)
        from services.sura_clients import decorate_policy_clients
        decorate_policy_clients(db, rows)
        return {'rows': sorted(rows, key=lambda r: (r['end_date'], r['policy_key'])),
                'excluded_date_policies': excluded_dates, 'available_risks': sorted(available_risks),
                'latest': {'filename': loads[-1].filename, 'applied_at': loads[-1].applied_at.isoformat() + 'Z'} if loads else None}


@router.get('/periods/{policy_id}', include_in_schema=False)
@router.get('/policies/{policy_id}')
def policy_detail(policy_id: str, view: str = 'cartera', profile=Depends(current_access_profile)):
    require_view(profile, view)
    with SessionLocal() as db:
        policy = portfolio_view(db, policies_from(applied_loads(db)), profile, policy_id).get(policy_id)
        if policy is None or not allowed(profile, policy):
            raise HTTPException(404, 'Póliza no encontrada')
        from services.sura_clients import decorate_policy_clients
        return decorate_policy_clients(db, [policy])[0]


class RenewalStatusRequest(BaseModel):
    status: str | None = None
    email: str | None = None
    client_id: str | None = None
    start_date: date
    end_date: date


@router.post('/policies/{policy_id}/renewal-status')
def update_renewal_status(policy_id: str, request: RenewalStatusRequest,
                          profile=Depends(require_module_access('renovaciones', operation=True))):
    from database import SuraRenewalStatus
    from services.renovaciones import RENEWAL_STATUS_OPTIONS
    require_insurer_access(profile, 'SURA')
    status = request.status.strip() if request.status is not None else None
    if status is not None and status not in RENEWAL_STATUS_OPTIONS:
        raise HTTPException(422, 'Selecciona un estatus de renovación válido')
    with SessionLocal() as db:
        policy = portfolio_view(db, policies_from(applied_loads(db)), profile, policy_id).get(policy_id)
        if policy is None or not allowed(profile, policy):
            raise HTTPException(404, 'Póliza no encontrada')
        start, end = request.start_date.isoformat(), request.end_date.isoformat()
        if (start, end) != (policy['start_date'], policy['end_date']):
            raise HTTPException(409, 'La vigencia cambió; recarga la póliza antes de guardar')
        if request.email is not None:
            import re
            from database import SuraPolicyClient
            link = db.get(SuraPolicyClient, policy_id)
            client = link.client if link and not link.issue else None
            if not client or client.status == 'inactive' or client.id != request.client_id:
                raise HTTPException(409, 'Confirma la vinculación del cliente antes de actualizar su correo')
            email = request.email.strip()
            if email and not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+', email):
                raise HTTPException(422, 'Introduce un correo válido')
            client.email = email or None
        if status is not None:
            override = db.get(SuraRenewalStatus, (policy_id, start, end))
            if override is None:
                override = SuraRenewalStatus(policy_id=policy_id, start_date=start, end_date=end)
                db.add(override)
            override.status = status
            override.updated_by = profile.username
        db.commit()
        return {'status': status}


class ManualPolicyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    office: str = Field(min_length=1, max_length=50, pattern=r'^[A-Za-z0-9]+$')
    branch: str = Field(min_length=1, max_length=50, pattern=r'^[A-Za-z0-9]+$')
    policy_number: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9-]+$')
    contractor: str = Field(min_length=1, max_length=200)
    start_date: date
    end_date: date
    risk_types: list[str] = Field(min_length=1, max_length=30)
    agent_code: str = Field(min_length=1, max_length=50, pattern=r'^[A-Za-z0-9]+$')

    @model_validator(mode='after')
    def validate_values(self):
        if self.start_date > self.end_date:
            raise ValueError('Fin vigencia debe ser igual o posterior a Inicio vigencia')
        self.risk_types = list(dict.fromkeys(r.strip() for r in self.risk_types))
        if any(not r or len(r) > 200 for r in self.risk_types):
            raise ValueError('Indica tipos de riesgo válidos')
        return self


@router.post('/records', status_code=201)
def create_manual_policy(payload: ManualPolicyRequest,
                         profile=Depends(require_module_access('cartera', operation=True))):
    """Create a new SURA policy using the same parser and archive as imports."""
    import fcntl
    from openpyxl import Workbook
    from services.base_loads import staging_root
    from services.sura_clients import sync_policy_clients
    require_insurer_access(profile, 'SURA')
    from services.sura_document_registry import with_documents
    # Explicit check also protects direct invocations of this service.
    if not profile.can_operate('cartera'):
        raise HTTPException(403, 'No tienes permiso para registrar pólizas')
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Registro manual'
    sheet.append(['OFICINA', 'RAMO', 'POLIZA', 'INICIO VIGENCIA', 'FIN VIGENCIA',
                  'CONTRATANTE', 'TIPO DE RAMO', 'EMISION NETA', 'PRIMA ANUALIZADA', 'CVE. AGENTE', 'ESTATUS'])
    for risk in payload.risk_types:
        sheet.append([payload.office, payload.branch, payload.policy_number, payload.start_date, payload.end_date,
                      payload.contractor, risk, None, None, payload.agent_code, 'Registro manual'])
    # User-entered text is data, including names beginning with an equals sign.
    for row in sheet:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    content = output.getvalue()
    parsed = parse_workbook(io.BytesIO(content))
    policy = parsed['policies'][0]
    if not allowed(profile, policy):
        raise HTTPException(403, 'La clave de agente no pertenece a tu alcance')
    with (staging_root() / 'sura-emision-apply.lock').open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            with SessionLocal() as db:
                loads = applied_loads(db)
                if policy['id'] in with_documents(db, policies_from(loads)):
                    raise HTTPException(409, 'La póliza ya existe en SURA; no se creó un duplicado')
                load = SuraEmissionLoad(filename='Registro manual SURA.xlsx',
                    sha256=hashlib.sha256(content).hexdigest(), created_by=profile.username,
                    original=content, parsed=parsed, base_revision=revision(loads), applied_at=datetime.utcnow())
                db.add(load)
                sync_policy_clients(db, [policy], profile=profile)
                db.commit()
                return {'id': policy['id'], 'policy_key': policy['policy_key']}
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

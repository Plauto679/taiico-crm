"""Read-only weekly review of Pendientes. No raw files, names or OCR text in snapshots."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
from zoneinfo import ZoneInfo

from services import pendientes as pending, expediente_claims as claims
from services.expediente_reader import LIMIT, digits, fingerprint, inspect_file, norm

ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'expediente-audit'
ZONE = ZoneInfo('America/Mexico_City')
SOURCE = 'emision-servicios'
LOCAL = threading.local()
OWNER_ALIASES = {'jp': 'juan.ibarraran@taiico.com', 'dayana': 'dayana.noriega@taiico.com'}


def owner_key(owner):
    value = (owner or '').strip().casefold()
    return OWNER_ALIASES.get(value,value) or 'sin asignar'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as out:
        json.dump(value, out, ensure_ascii=False)
    os.replace(out.name, path)


def load(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def eligible(row):
    if claims.is_claim(row):
        return True
    s = row['summary']
    return (norm(s.get('Tipo de Trámite')) == 'emision'
            and norm(s.get('Solicitud de','')).startswith('emision')
            and 'cotizacion rc' not in norm(s.get('Producto')))


def identity(row):
    s = row['summary']
    fields = ['Contratante','RFC','Fólio Titan','Folio MetLife','Fecha Inicio','Solicitud de',
              'Casificacion','Producto','Póliza','Estatus actual','Responsable','Promotoria','RFC Agente']
    parts = [row.get('folder_id'), row.get('mesa_case_id'), *[norm(s.get(k)) for k in fields]]
    if claims.is_claim(row):
        parts.extend([claims.SOURCE, *[norm(s.get(k)) for k in (
            'Asegurado','Folio Titán','Folio DCN','Fecha de registro de siniestro','Tipo de Trámite','Trámite','Estatus')]])
        if not row.get('folder_id'):
            parts.append(row['source_row'])
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def rows_for_run():
    return source_rows(SOURCE) + source_rows(claims.SOURCE)


def source_rows(source_key):
    source = pending.SOURCES[source_key]
    service = pending.build_pending_drive_service()
    raw = pending.parse_pending_workbook(pending._download_workbook(pending._source_file_id(source), service),source)
    rfcs = {pending._rfc_from_row(r) for r in raw['rows'] if eligible(r)}
    # Keep ordering of all operations for each RFC for legacy folder resolution.
    subset = [r for r in raw['rows'] if pending._rfc_from_row(r) in rfcs]
    pending._decorate_rows_with_folders({'rows':subset},service)
    return [r for r in subset if eligible(r)]


def inventory(folder):
    service = pending.build_pending_drive_service()
    todo = [folder]
    files = []
    for current in todo:
        token = None
        while True:
            response = service.files().list(q=f"'{current}' in parents and trashed=false",
                fields='nextPageToken,incompleteSearch,files(id,name,size,mimeType,md5Checksum,modifiedTime)',
                supportsAllDrives=True, includeItemsFromAllDrives=True, pageToken=token, pageSize=200).execute(num_retries=2)
            if response.get('incompleteSearch'):
                raise ValueError('Inventario parcial')
            for f in response.get('files', []):
                if f['mimeType'] == pending.FOLDER_MIME_TYPE:
                    todo.append(f['id'])
                else:
                    files.append(f)
            if len(todo)>20 or len(files)>150:
                raise ValueError('Revisión manual')
            token = response.get('nextPageToken')
            if not token:
                break
    return files


def read_file(task):
    row, f, declared = task
    claim = claims.is_claim(row)
    cache = ROOT / ('claim-facts-v1' if claim else 'facts') / fingerprint(row,f,declared)
    try:
        if cache.exists():
            return load(cache)
        extensions = ('.pdf','.png','.jpg','.jpeg','.zip') + (('.xml',) if claim else ())
        limit = 20 * 1024 * 1024 if claim and f.get('mimeType')=='application/pdf' else LIMIT
        name = f['name']
        if not name.lower().endswith(extensions):
            ext = {'application/pdf':'.pdf','image/jpeg':'.jpeg','image/png':'.png',
                   'application/xml':'.xml','text/xml':'.xml','application/zip':'.zip'}.get(f.get('mimeType'),'')
            name += ext
        if int(f.get('size',0)) > limit or not name.lower().endswith(extensions):
            return [{'skip':True}]
        if not hasattr(LOCAL,'session'):
            from google.auth import default
            from google.auth.transport.requests import AuthorizedSession
            creds,_ = default(scopes=['https://www.googleapis.com/auth/drive.readonly'])
            LOCAL.session = AuthorizedSession(creds)
        with LOCAL.session.get('https://www.googleapis.com/drive/v3/files/'+f['id'],
                params={'alt':'media','supportsAllDrives':'true'},stream=True,timeout=90) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data)>limit:
                    raise ValueError('Tamaño')
        result = (claims.inspect(bytes(data),name,declared) if claim
                  else inspect_file(bytes(data),f['name'],row,declared))
        if not any(f.get('error') for f in result):
            write(cache,result)
        return result
    except Exception:
        return [{'error':True}]


def collect(rows):
    result = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        for row in reversed(rows):
            folder = row.get('folder_id')
            if not folder:
                result[identity(row)] = None
                continue
            try:
                kinds = (pending._mesa_document_context(row) or {}).get('kinds',{})
                files = inventory(folder)
                jobs = [(row,f,kinds.get(f['id'],'')) for f in files]
                observations = list(pool.map(read_file,jobs))
                result[identity(row)] = observations
                print('Fila',row['source_row'],len(files),'archivos',flush=True)
            except Exception:
                result[identity(row)] = 'error'
    return result


LABELS = {'sud':'Solicitud', 'carta':'Carta de firma', 'id':'Identificación oficial',
          'dom':'Comprobante de domicilio', 'cot':'Cotización', 'poliza':'Póliza o carátula',
          'fiscal':'Cédula fiscal', '492':'Artículo 492', 'antiguedad':'Antigüedad o carátula anterior',
          'continuidad':'Carta de continuidad'}
BASE = ['sud','carta','id','dom','cot']


def emission_checklist(row, facts):
    s = row['summary']
    present = {f['kind'] for f in facts if f.get('kind')}
    required = BASE.copy()
    issues = {f['warning'] for f in facts if f.get('warning')}
    if 'moral' in norm(s.get('Solicitud de')):
        required += ['fiscal','492']
    if row.get('mesa_case_id'):
        mesa = pending._mesa_document_context(row)
        if not mesa or not mesa['requirements']:
            issues.add('Validar requisitos de Mesa')
        else:
            published = norm(' '.join(mesa['requirements']))
            if 'comprobante de domicilio' not in published:
                required.remove('dom')
            if 'antiguedad' in published:
                required += ['antiguedad','continuidad']
    number = digits(s.get('Póliza',''))
    if number or norm(s.get('Estatus actual'))=='concluido' or 'poliza' in present:
        required.append('poliza')
    found = sorted({f['number'] for f in facts if f.get('number')})
    if found and not number:
        issues.add('Falta capturar la póliza')
    if len(found)>1 or (found and number and number not in {digits(n) for n in found}):
        issues.add('Número de póliza distinto al registro')
    if 'poliza' in present and not found:
        issues.add('Comprobar número de póliza')
    if 'poliza' in present and not norm(s.get('Estatus actual')):
        issues.add('Falta estatus del trámite')
    missing = [LABELS[k] for k in required if k not in present]
    if missing and 'dom' not in present and 'dom' in required:
        if any(f.get('hint')=='dom' and f.get('kind')=='fiscal' for f in facts):
            issues.add('El archivo de domicilio parece una constancia fiscal. Validar si se acepta')
        elif 'id' in present:
            issues.add('Comprobar si aplica la excepción de domicilio con la identificación')
    return [LABELS[k] for k in LABELS if k in present],missing,issues,found


def assess(row, observations):
    facts = [item for group in observations for item in group] if isinstance(observations,list) else []
    evaluate = claims.checklist if claims.is_claim(row) else emission_checklist
    present,missing,issues,found = evaluate(row,facts)
    skipped = sum(bool(f.get('skip') or f.get('error')) for f in facts)
    if observations == 'error':
        state = 'unknown'
        issues.add('No fue posible consultar Drive')
        missing = []
    elif observations is None:
        state = 'unknown'
        issues.add('Sin carpeta vinculada' if pending._rfc_from_row(row) else 'Sin RFC para localizar la carpeta')
        missing = []
    elif not observations:
        state = 'empty'
    elif not any(f.get('method') for f in facts):
        state = 'unknown'
        issues.add('No se pudo leer el contenido')
        missing = []
    else:
        state = 'review' if missing or issues or any(f.get('error') for f in facts) else 'complete'
    if skipped:
        issues.add(f'Archivos sin lectura automática: {skipped}')
    return dict(state=state, count=len(observations) if isinstance(observations,list) else None,
                missing=missing, issues=sorted(issues), detected=found,
                present=present,
                methods=sorted({f['method'] for f in facts if f.get('method')}))


def week_key(now):
    start = now.date() - timedelta(days=now.weekday())
    if now.weekday()==0 and now.hour < 8:
        start -= timedelta(days=7)
    return start.isoformat()


def publish(rows, observed, started, now):
    records = []
    for row in rows:
        key = identity(row)
        summary = row['summary']
        result = assess(row,observed.get(key,'error'))
        records.append(dict(key=key, source=claims.SOURCE if claims.is_claim(row) else SOURCE,
                            row=row['source_row'], reference=summary.get('Folio DCN') or summary.get('Folio Titán',''), owner=summary.get('Responsable','').strip().lower()
                            or 'Sin asignar', client=pending._client_name_from_row(row) or 'Sin contratante',
                            policy=summary.get('Póliza',''), result=result))
    if not records or all(r['result']['count'] is None for r in records):
        raise RuntimeError('Sin inventario verificable')
    report = dict(started=started.isoformat(), at=now.isoformat(), records=records)
    target = ROOT / 'weekly' / (week_key(started)+'.json')
    if not target.exists():
        write(target, report)
    else:
        # Add the first Siniestros cut to a pre-upgrade week without replacing emissions.
        previous = load(target)
        additions = [r for r in records if r['source']==claims.SOURCE]
        if additions and not any(r.get('source')==claims.SOURCE for r in previous['records']):
            write(target,dict(previous, records=previous['records']+additions,claims_at=report['at']))
    write(ROOT/'latest.json',report)
    for expired in sorted(target.parent.glob('*.json'))[:-12]:
        expired.unlink()


def request_review(row=None):
    if row is not None:
        write(ROOT/'changed'/identity(row),datetime.now(ZONE).isoformat())
    write(ROOT/'requested.json',datetime.now(ZONE).isoformat())


def run(*, force=False):
    import fcntl
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (ROOT/'lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        now = datetime.now(ZONE)
        request = ROOT/'requested.json'
        status = load(ROOT/'status.json',{})
        if not (force or request.exists() or status.get('running') or status.get('failed')) and (ROOT/'weekly'/(week_key(now)+'.json')).exists():
            return
        request.unlink(missing_ok=True)
        write(ROOT/'status.json',dict(running=True, at=now.isoformat()))
        try:
            rows = rows_for_run()
            observed = collect(rows)
            publish(rows, observed, now, datetime.now(ZONE))
        except Exception:
            write(ROOT/'status.json',dict(running=False,failed=True,at=now.isoformat()))
            raise
        write(ROOT/'status.json',dict(running=False,at=now.isoformat()))
        for path in (ROOT/'changed').glob('*'):
            if path.stat().st_mtime < now.timestamp():
                path.unlink(missing_ok=True)
        for path in ROOT.glob('*facts*/*'):
            if path.stat().st_mtime < (now-timedelta(days=90)).timestamp():
                path.unlink(missing_ok=True)

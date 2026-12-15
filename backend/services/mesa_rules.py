"""Versioned, declarative document readers for Mesa. No executable user expressions."""
import calendar
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Response, APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator
from services import mesa_documents, mesa_gmm_reader as gmm
from services.authorization import current_access_profile
from services.mesa_access import mesa_available

router = APIRouter(prefix='/rules')
DOCS = {'sud':'Solicitud Única Digital', 'letter':gmm.LETTER, 'id':gmm.ID, 'proof':gmm.PROOF,
        'quote':gmm.QUOTE, 'other':'Documentos adicionales'}
CODES = {v:k for k,v in DOCS.items()} | {gmm.OLD_LETTER:'letter'}
ZONE = ZoneInfo('America/Mexico_City')
Product = Literal['GMM','Vida']
Document = Literal['sud','letter','proof','id','quote','other']


def normalized(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', value.casefold())
                            if not unicodedata.combining(c)).split())


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Mapping(Strict):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,49}$')
    label: str = Field(min_length=1,max_length=100)
    page: int = Field(default=0,ge=0,le=120)
    position: Literal['auto','same','next','above','second','sat_address'] = 'auto'
    occurrence: int = Field(default=0,ge=0,le=50)
    end: str = Field(default='',max_length=80)


class Variant(Strict):
    product: Product
    doc: Document
    name: str = Field(min_length=1,max_length=90)
    examples: list[str] = Field(default_factory=list,max_length=50)
    markers: str = Field(min_length=2,max_length=400)
    exclude: str = Field(default='',max_length=400)
    fields: list[Mapping] = Field(min_length=1,max_length=40)
    enabled: bool = True


class Rule(Strict):
    name: str = Field(min_length=1,max_length=120)
    product: Product
    doc: Document
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,49}$')
    op: Literal['max_age','equals','required']
    months: int = Field(default=3,ge=1,le=120)
    other: Document = 'quote'
    other_key: str = Field(default='',max_length=50)
    mode: Literal['text','amount','date'] = 'text'
    severity: Literal['error','warning'] = 'error'
    relation: Literal['all','same','different'] = 'all'
    enabled: bool = True


def terms(value):
    return {normalized(s) for s in value.splitlines() if normalized(s)}


class Catalog(Strict):
    variants: list[Variant] = Field(max_length=100)
    rules: list[Rule] = Field(max_length=100)
    source: str = Field(default='',max_length=500)

    @model_validator(mode='after')
    def check(self):
        seen, fields, signatures = set(), set(), set()
        for v in self.variants:
            if any(not re.fullmatch('[0-9a-f]{64}',d) for d in v.examples):
                raise ValueError('Referencia de ejemplo inválida.')
            ident = (v.product,v.doc,normalized(v.name))
            if ident in seen:
                raise ValueError('Usa un nombre de versión distinto por documento y ramo.')
            seen.add(ident)
            if not terms(v.markers) or terms(v.markers) & terms(v.exclude):
                raise ValueError('Revisa los textos de reconocimiento y exclusión.')
            if not v.enabled:
                continue
            signature = (v.product,v.doc,frozenset(terms(v.markers)),frozenset(terms(v.exclude)))
            if signature in signatures:
                raise ValueError('Dos versiones activas tienen los mismos textos de reconocimiento.')
            signatures.add(signature)
            if len({f.key for f in v.fields}) != len(v.fields):
                raise ValueError('Usa una clave distinta por campo dentro de la versión.')
            fields.update((v.product,v.doc,f.key) for f in v.fields)
        for r in self.rules:
            if not r.enabled:
                continue
            needed = [(r.product,r.doc,r.key)]
            if r.op == 'equals':
                needed.append((r.product,r.other,r.other_key))
                if needed[0]==needed[1]:
                    raise ValueError('Elige dos campos distintos para comparar.')
            if r.relation!='all':
                needed.extend((r.product,r.doc,k) for k in ('contratante','asegurado'))
            if not set(needed)<=fields:
                raise ValueError('Faltan campos en las versiones activas para la regla «'+r.name+'».')
        return self


def example():
    fields = [{'key':'contratante','label':'Contratante'}, {'key':'asegurado','label':'Asegurado'}]
    def variant(doc,name,markers,values,product='GMM'):
        return dict(product=product,doc=doc,name=name,markers=markers,fields=values)
    amount = {'key':'suma_asegurada','label':'Suma asegurada'}
    issued = {'key':'fecha_emision','label':'Fecha de emisión'}
    return Catalog.model_validate(dict(source='Ejemplos editables. Verificar etiquetas y versión del manual antes de publicar.',
        variants=[variant('sud','SUD GMM','Gastos médicos mayores',fields+[amount]),
                  variant('sud','SUD Vida','Seguro de vida',fields,'Vida'),
                  variant('letter','Carta digital','Sign Now',fields),
                  dict(**variant('letter','Carta en papel','Constancia de entrevista',fields),exclude='Sign Now'),
                  variant('proof','Recibo CFE','CFE',[issued]),
                  variant('proof','Recibo de telefonía','Telmex',[dict(issued,label='Fecha de expedición')]),
                  variant('quote','Cotización GMM','Cotización',[amount])],
        rules=[dict(name='Antigüedad del comprobante',product='GMM',doc='proof',key='fecha_emision',op='max_age'),
               dict(name='Suma asegurada de la SUD y la cotización',product='GMM',doc='sud',key='suma_asegurada',
                    op='equals',other='quote',other_key='suma_asegurada',mode='amount')]))


def db_path():
    return Path(os.getenv('MESA_RULES_DB',Path(__file__).resolve().parents[2]/'.runtime/mesa-rules/catalog.sqlite'))


def connect():
    path=db_path()
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=5)
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY, action TEXT, author TEXT, stamp TEXT, body TEXT)')
    return db


def last(db, action):
    return db.execute('SELECT * FROM changes WHERE action=? ORDER BY id DESC LIMIT 1',(action,)).fetchone()


def owner(profile):
    return profile.username.casefold()==os.getenv('MESA_OWNER_USERNAME','').strip().casefold()


def operators():
    return sorted({u.strip().casefold() for u in os.getenv('MESA_OPERATOR_USERNAMES','').split(',') if u.strip()})


def access_state(db):
    row = last(db, 'access')
    raw = json.loads(row['body']) if row else []
    # Prior versions stored only granted operators and enabled the owner implicitly.
    if isinstance(raw, list):
        raw = {'owner_enabled': True, 'operators': raw}
    return {'revision': row['id'] if row else 0, 'owner_enabled': raw['owner_enabled'],
            'operators': sorted(set(raw['operators']) & set(operators()))}


def grants(db):
    return access_state(db)['operators']


def manages_access(profile):
    # This capability remains available when the owner disables the reader.
    return (owner(profile) and profile.is_admin and mesa_available(profile)
            and profile.can_operate('pendientes') and profile.can_operate('accesos'))


def permission_panel(profile, db):
    if not manages_access(profile):
        raise HTTPException(403, 'Solo el titular de Mesa puede asignar el lector.')
    state = access_state(db)
    users = {user: user in state['operators'] for user in operators()}
    users[profile.username.casefold()] = state['owner_enabled']
    return {'revision': state['revision'], 'users': users}


def set_permission(profile, username, enabled, revision):
    if not manages_access(profile):
        raise HTTPException(403, 'Solo el titular de Mesa puede asignar el lector.')
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        panel = permission_panel(profile, db)
        user = username.strip().casefold()
        if user not in panel['users']:
            raise HTTPException(403, 'La cuenta no pertenece al piloto de Mesa.')
        if revision != panel['revision']:
            raise HTTPException(409, 'Los permisos de Mesa cambiaron. Recarga Accesos antes de guardar.')
        if panel['users'][user] != enabled:
            panel['users'][user] = enabled
            key = profile.username.casefold()
            body = {'owner_enabled': panel['users'][key],
                    'operators': sorted(u for u,v in panel['users'].items() if v and u != key)}
            db.execute('INSERT INTO changes(action,author,stamp,body) VALUES(?,?,?,?)',
                       ('access', profile.username, datetime.now(timezone.utc).isoformat(), json.dumps(body)))
        return permission_panel(profile, db)


def allowed(profile, db=None):
    if not (profile.is_admin and profile.can_operate('pendientes') and mesa_available(profile)):
        return False
    if db is None:
        if not db_path().exists():
            return owner(profile)
        with closing(connect()) as existing:
            return allowed(profile, existing)
    state = access_state(db)
    return state['owner_enabled'] if owner(profile) else profile.username.casefold() in state['operators']


def authorized(profile=Depends(current_access_profile)):
    if not allowed(profile):
        raise HTTPException(403,'Se requiere acceso administrativo al lector.')
    return profile


def active():
    if not db_path().exists():
        return 0,None
    with closing(connect()) as db:
        row=last(db,'publish')
        return (row['id'],Catalog.model_validate_json(row['body'])) if row else (0,None)


def view(db,profile):
    history=[dict(r) for r in db.execute('SELECT id,action,author,stamp FROM changes ORDER BY id DESC LIMIT 50')]
    published=last(db,'publish')
    draft=db.execute("SELECT * FROM changes WHERE action!='access' ORDER BY id DESC LIMIT 1").fetchone()
    return dict(revision=history[0]['id'] if history else 0, published=published['id'] if published else 0,
                catalog=json.loads(draft['body']) if draft else example().model_dump(),history=history,
                docs=DOCS, owner=owner(profile),operators=operators() if owner(profile) else [],
                grants=grants(db) if owner(profile) else [])


@router.get('')
def load(profile=Depends(authorized)):
    with closing(connect()) as db:
        return view(db,profile)


@router.get('/versions/{revision}')
def version(revision:int,profile=Depends(authorized)):
    with closing(connect()) as db:
        row=db.execute("SELECT body FROM changes WHERE id=? AND action!='access'",(revision,)).fetchone()
        if not row:
            raise HTTPException(404,'Versión no disponible.')
        return json.loads(row['body'])


class Change(Strict):
    revision: int
    action: Literal['draft','publish','access']
    catalog: Catalog | None = None
    grants: list[str] = Field(default_factory=list,max_length=100)


@router.post('')
def change(data:Change,profile=Depends(authorized)):
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not allowed(profile,db):
            raise HTTPException(403,'Acceso revocado.')
        if data.revision != db.execute('SELECT COALESCE(MAX(id),0) FROM changes').fetchone()[0]:
            raise HTTPException(409,'Otra persona hizo cambios. Recarga el módulo antes de continuar.')
        if data.action=='access':
            if not owner(profile) or not set(data.grants)<=set(operators()):
                raise HTTPException(403,'Solo el titular puede asignar el acceso a operadores de Mesa.')
            body=json.dumps(sorted(set(data.grants)))
        else:
            if not data.catalog:
                raise HTTPException(422,'Falta la configuración.')
            body=data.catalog.model_dump_json()
        db.execute('INSERT INTO changes(action,author,stamp,body) VALUES(?,?,?,?)',
                   (data.action,profile.username,datetime.now(timezone.utc).isoformat(),body))
        return view(db,profile)


def line_key(text):
    return ' '.join(text.casefold().translate(str.maketrans('áéíóúü','aeiouu')).split())


def sat_address(page):
    """Only combine labeled values on the same SAT page. Never infer missing numbers."""
    labels = {
        'nombre de vialidad': 'street', 'numero exterior': 'outside',
        'numero interior': 'inside', 'nombre de la colonia': 'district',
        'nombre del municipio o demarcacion territorial': 'city',
        'nombre de la entidad federativa': 'state', 'codigo postal': 'zip',
    }
    fields = {}
    parts = []
    for line in page['text'].splitlines():
        name, sep, value = line.partition(':')
        key = labels.get(line_key(name))
        value = value.strip()
        if not key or not sep or not value:
            continue
        if ':' in value or len(value)>100 or (key in fields and fields[key]!=value):
            return []
        fields[key] = value
        parts.append(line.strip())
    if not all(fields.get(k) for k in ('street','outside','district','city','state','zip')):
        return []
    if not re.fullmatch(r'[0-9]{5}',fields['zip']):
        return []
    street = fields['street']+' '+fields['outside']
    if fields.get('inside'):
        street += ' Int. '+fields['inside']
    value = ', '.join([street,'Col. '+fields['district'],fields['city'],fields['state'],'C.P. '+fields['zip']])
    return [dict(value=value, page=page['page'], label='Datos del domicilio registrado', parts=parts)]


def values(mapping, pages):
    if mapping.position=='sat_address':
        return [item for page in pages if not mapping.page or mapping.page==page['page']
                for item in sat_address(page)]
    label=line_key(mapping.label)
    found=[]
    for page in pages:
        if mapping.page and mapping.page!=page['page']:
            continue
        lines=[' '.join(l.split()) for l in page['text'].splitlines() if l.strip()]
        for i,line in enumerate(lines):
            lower=line_key(line)
            pos=lower.find(label)
            if pos<0 or (pos and lower[pos-1].isalnum()):
                continue
            index=pos+len(label)
            if index<len(lower) and lower[index].isalpha():
                continue
            tail=line[index:].lstrip(' :_–-\t')
            offset={'same':0,'auto':0 if tail else 1,'above':-1,'next':1,'second':2}[mapping.position]
            if not 0<=i+offset<len(lines):
                continue
            value=lines[i+offset] if offset else tail
            if mapping.end:
                stop=line_key(value).find(line_key(mapping.end))
                if stop<0:
                    continue
                value=value[:stop].strip()
            if not value or len(value)>200:
                continue
            found.append(dict(value=value,page=page['page'],label=line[:140]))
            if mapping.occurrence and len(found)==mapping.occurrence:
                return [found[-1]]
            if len(found)>=50:
                break
        if len(found)>=50:
            break
    return [] if mapping.occurrence else list({(v['page'],v['value']):v for v in found}.values())[:10]


def match(catalog, product, code, pages):
    text=normalized('\n'.join(p['text'] for p in pages))
    options=[v for v in catalog.variants if v.enabled and v.product==product and v.doc==code]
    def present(term):
        return re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',text) is not None
    hits=[v for v in options if all(present(t) for t in terms(v.markers)) and not any(present(t) for t in terms(v.exclude))]
    hits=[v for v in hits if not any(terms(v.markers)<terms(other.markers) for other in hits)]
    variant=hits[0] if len(hits)==1 else None
    return dict(doc=code,status='matched' if variant else 'ambiguous' if hits else 'unknown' if options else 'unconfigured',
                names=[v.name for v in hits],fields={m.key:values(m,pages) for m in variant.fields} if variant else {})


def as_date(value):
    for fmt in ('%d/%m/%Y','%Y-%m-%d','%d-%m-%Y','%d.%m.%Y'):
        try:
            return datetime.strptime(value.strip(),fmt).date()
        except ValueError:
            continue
    raise ValueError


def comparable(value,mode):
    if mode=='text':
        return normalized(value)
    if mode=='date':
        return as_date(value)
    # Do not treat pesos, dollars, UMAs and a second amount as interchangeable.
    m=re.fullmatch(r'(?i)(MXN|USD|UMAM?|\$)?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(MXN|USD|UMAM?|pesos)?',value.strip())
    if not m:
        raise ValueError
    units={u.upper().replace('PESOS','MXN') for u in (m[1],m[3]) if u and u!='$'}
    if len(units)>1:
        raise ValueError
    return Decimal(m[2].replace(',','')),next(iter(units),'MXN')


def evaluate(catalog,product,records,reference,*,defer=False):
    results=[]
    for r in catalog.rules:
        if r.product!=product or not r.enabled:
            continue
        sources=[v for v in records if v['doc']==r.doc]
        targets=[v for v in records if v['doc']==r.other]
        for record in sources or [None]:
            row=dict(name=r.name,severity=r.severity,status='review',detail='Falta una lectura única. Verifica el original.',
                     source=record.get('id') if record else None, evidence=[])
            results.append(row)
            if not record:
                row.update(status='skip',detail='Documento ausente. Se conserva la lista de requisitos del trámite.')
                continue
            if defer and (r.op=='equals' or r.relation!='all'):
                row.update(status='pending',detail='El cruce se hará cuando se hayan revisado todos los datos del expediente.')
                continue
            def get(rec,key,mode):
                candidates=rec['fields'].get(key,[])
                if len(candidates)!=1:
                    raise ValueError
                v=candidates[0]
                row['evidence'].append(dict(doc=rec['doc'],key=key,page=v['page'],value=v['value'],id=rec.get('id')))
                return comparable(v['value'],mode)
            try:
                if r.relation!='all':
                    same=get(record,'contratante','text')==get(record,'asegurado','text')
                    if same!=(r.relation=='same'):
                        row.update(status='skip',detail='No aplica a esta relación de personas.')
                        continue
                if r.op=='max_age':
                    row['detail']='Fecha de emisión ausente o ambigua. Revisa el original antes de continuar.'
                    issued=get(record,r.key,'date')
                    year,month=divmod(reference.year*12+reference.month-1-r.months,12)
                    first=date(year,month+1,min(reference.day,calendar.monthrange(year,month+1)[1]))
                    if r.doc=='proof' and issued<first:
                        note=(f'El comprobante de domicilio del {issued:%d/%m/%Y} está vencido. '
                              f'Por favor, envía uno con fecha de emisión a partir del {first:%d/%m/%Y}.')
                        row.update(status='warning',severity='warning',detail=note,note=note)
                        continue
                    ok=first<=issued<=reference
                    detail=f'Periodo permitido del {first:%d/%m/%Y} al {reference:%d/%m/%Y}.'
                elif r.op=='equals':
                    left=get(record,r.key,r.mode)
                    if r.doc!=r.other and len(targets)!=1:
                        raise ValueError
                    right=get(record if r.doc==r.other else targets[0],r.other_key,r.mode)
                    ok=left==right
                    detail='Los valores coinciden.' if ok else 'Los valores son distintos.'
                else:
                    ok=bool(record['fields'].get(r.key))
                    if record['status']!='matched':
                        raise ValueError
                    detail='Campo localizado.' if ok else 'Falta el campo requerido.'
                row.update(status='pass' if ok else r.severity,detail=detail)
            except ValueError:
                continue
    return results


def apply(catalog, revision, doc, reading):
    code=CODES.get(doc['kind'])
    base=[c for c in reading['candidates'] if not c.get('rule_field')]
    record=match(catalog,'GMM',code,reading['pages'])
    for key,items in record['fields'].items():
        for v in items:
            token=json.dumps([revision,doc['sha256'],key,v['page'],v['value']])
            cid=hashlib.sha256(token.encode()).hexdigest()
            v['id']=cid
            base.append(dict(id=cid,field=key,rule_field=True,value=v['value'],page=v['page'],
                             parts=v.get('parts'),method='template',role='unassigned',excerpt=v['label'],can_apply_to_case=False,
                             warnings=['Lectura de formato configurable. Confirma la persona y el valor.']))
    return {**reading,'candidates':base,'variant':record,'catalog_revision':revision}


def basic_reading(doc, reading):
    """Explicit GMM defaults for movements without a published template."""
    code = CODES.get(doc['kind'])
    if code not in ('sud','quote','proof'):
        return reading
    candidates = list(reading['candidates'])
    if code == 'proof':
        pattern = r'(?im)^\s*fecha de (?:emisi[oó]n|expedici[oó]n)\s*[:：]?\s*(\d{1,4}[-./]\d{1,2}[-./]\d{2,4})\b'
        key = 'fecha_emision'
    else:
        key = 'insured_sum'
        pattern = (r'(?im)^\s*(?:actualizaci[oó]n mensual \(UMAM\)|suma\s*asegurada(?: en UMAM)?)'
                   r'\s*[:：]?\s*((?:MXN|USD|\$)?[ \t]*[\d,.]+(?:[ \t]*(?:UMAM?|MXN|USD|pesos))?)[ \t]*$')
    if any(c['field']==key for c in candidates):
        return reading
    for page in reading['pages']:
        for match in re.finditer(pattern,page['text']):
            value = match[1].strip()
            if 'UMAM' in match[0].upper() and 'UMAM' not in value.upper():
                value += ' UMAM'
            token = f"{doc['sha256']}|{key}|{page['page']}|{value}"
            cid = hashlib.sha256(token.encode()).hexdigest()
            if any(c['id']==cid for c in candidates):
                continue
            candidates.append(dict(id=cid,field=key,value=value,page=page['page'],excerpt=match[0].strip(),
                                   method=page['method'],role='unassigned',warnings=[],can_apply_to_case=False))
    return {**reading,'candidates':candidates}


def report(item):
    if item.status not in ('reviewing','validated','submitted'):
        return None
    claim=next((e for e in reversed(item.history) if e['action'] in ('claim','submit')),{})
    revision=claim.get('catalog_revision')
    if not revision:
        if not (item.history and item.history[0].get('intake') and item.data.get('workflow')=='emision_gmm'):
            return None
        submitted=next((e for e in reversed(item.history) if e['action']=='submit'),None)
        if not submitted or item.status=='validated':
            return None
        reference=datetime.fromisoformat(submitted['at'].replace('Z','+00:00')).astimezone(ZONE).date()
        from types import SimpleNamespace
        catalog=SimpleNamespace(rules=[
            Rule(name='Antigüedad del comprobante',product='GMM',doc='proof',key='fecha_emision',op='max_age',months=3),
            Rule(name='Suma asegurada de la SUD y la cotización',product='GMM',doc='sud',key='insured_sum',
                 op='equals',other='quote',other_key='insured_sum',mode='amount')])
    else:
        reference=date.fromisoformat(claim['rule_date'])
        catalog=Catalog.model_validate(claim['rule_catalog'])
    records=[]
    remaining=0
    unresolved=[]
    for doc in item.documents:
        if doc.get('identity_check',{}).get('replacement') or doc['kind']=='Facturas XML':
            continue
        snap=doc.get('extraction_snapshot') or {}
        code=CODES.get(doc['kind'])
        if not revision and snap:
            snap=basic_reading(doc,snap)
        decisions={v['candidate_id']:v for v in doc.get('extraction_reviews',[])}
        remaining+=len({c['id'] for c in snap.get('candidates',[])}-decisions.keys())
        if not snap or snap.get('partial'):
            unresolved.append(doc['id'])
        if revision:
            if snap.get('catalog_revision')!=revision:
                if doc['id'] in claim.get('unread_documents',[]):
                    records.append(dict(doc=code,id=doc['id'],status='unread',names=[],fields={}))
                continue
            record=snap['variant']
            if record['status']=='unconfigured':
                continue
        else:
            if code not in ('sud','quote','proof'):
                continue
            if code!='proof' and doc['id']!=next(d['id'] for d in reversed(item.documents) if CODES.get(d['kind'])==code):
                continue
            key='fecha_emision' if code=='proof' else 'insured_sum'
            record=dict(doc=code,status='matched',names=[DOCS[code]],fields={
                key:[c for c in snap.get('candidates',[]) if c['field']==key]})
        fields={}
        for key,items in record['fields'].items():
            fields[key]=[dict(page=v['page'],value=decisions.get(v['id'],{}).get('value',v['value'])) for v in items
                         if decisions.get(v['id'],{}).get('decision')!='rejected']
        records.append({**record,'id':doc['id'],'fields':fields})
    result=dict(revision=revision,records=records,reference=reference.isoformat(),remaining=remaining,
                unresolved=unresolved,results=evaluate(catalog,'GMM',records,reference,defer=bool(remaining or unresolved)))
    result['manual']=needs_review(result) or bool(unresolved)
    return result


def needs_review(result):
    return (any(r['status']!='matched' for r in result['records']) or
            any(r['status']=='review' for r in result['results']))


class Trial(Strict):
    catalog: Catalog
    product: Product
    reference: date
    samples: dict[Document,str]

    @model_validator(mode='after')
    def bounded(self):
        if sum(len(v) for v in self.samples.values())>1200000 or self.reference.year<1900:
            raise ValueError('Revisa la fecha o reduce el tamaño de los ejemplos.')
        return self


@router.post('/trial')
def trial(data:Trial,profile=Depends(authorized)):
    records=[match(data.catalog,data.product,k,[dict(page=i+1,text=v) for i,v in enumerate(text.split('\f')[:120])])
             for k,text in data.samples.items() if text.strip()]
    return dict(records=records,results=evaluate(data.catalog,data.product,records,data.reference))


@router.post('/sample')
def sample(response:Response, document:UploadFile=File(...),profile=Depends(authorized), visual:bool=False):
    content=document.file.read(25*1024*1024+1)
    response.headers['Cache-Control']='private, no-store'
    reading=mesa_documents.extract_candidates(content,visual=visual)
    return dict(geometry=reading.get('geometry',[]), methods=[p['method'] for p in reading['pages']],text='\f'.join(p['text'].replace('\f','\n') for p in reading['pages']),
                partial=bool(reading.get('partial')),digest=hashlib.sha256(content).hexdigest())


@router.post('/reference/{digest}')
def reference(digest:str, profile=Depends(authorized)):
    """Only resolve pre-indexed Pendientes samples still referenced in the studio."""
    from services import pendientes
    path = db_path().parent / 'pendientes.json'
    refs = json.loads(path.read_text()) if path.exists() else {}
    with closing(connect()) as db:
        catalog = view(db, profile)['catalog']
    if digest not in refs or not any(digest in v['examples'] for v in catalog['variants']):
        raise HTTPException(404, 'Vuelve a cargar el archivo para consultar esta muestra.')
    entry = refs[digest]
    try:
        drive = pendientes.build_pending_drive_service()
        content = drive.files().get_media(fileId=entry['id'], supportsAllDrives=True).execute(num_retries=1)
    except Exception:
        raise HTTPException(502, 'No se pudo consultar el original en Pendientes.') from None
    if hashlib.sha256(content).hexdigest() != digest:
        raise HTTPException(409, 'El original cambió. Carga y revisa la nueva versión.')
    return Response(content, media_type='application/pdf', headers={
        'Cache-Control':'private, no-store', 'X-Expediente':str(entry['folio']),
        'Content-Disposition':'attachment', 'X-Content-Type-Options':'nosniff'})


class Inspection(BaseModel):
    text: str = Field(max_length=400120)
    fields: list[dict] = Field(max_length=40)
    markers: str = Field(max_length=400)
    exclude: str = Field(max_length=400)


@router.post('/inspect')
def inspect_sample(data:Inspection, response:Response, profile=Depends(authorized)):
    from pydantic import ValidationError
    response.headers['Cache-Control']='private, no-store'
    pages=[dict(page=i+1,text=t) for i,t in enumerate(data.text.split('\f'))]
    if len(pages)>120:
        raise HTTPException(422,'Máximo de 120 páginas.')
    fields=[]
    for field in data.fields:
        try:
            mapping=Mapping.model_validate(field)
        except ValidationError:
            fields.append(None)
        else:
            fields.append(values(mapping,pages))
    texts=[normalized(p['text']) for p in pages]
    signals=[]
    for exclude, raw in [(False,data.markers),(True,data.exclude)]:
        for term in raw.splitlines():
            if not term.strip():
                continue
            pattern=re.compile(r'(?<!\w)'+re.escape(normalized(term))+r'(?!\w)')
            page=next((i+1 for i,text in enumerate(texts) if pattern.search(text)),None)
            signals.append(dict(value=term.strip(),exclude=exclude,page=page,
                                present=bool(page or pattern.search(' '.join(texts)))))
    return dict(fields=fields,signals=signals)


@router.post('/visual/{page}')
def visual_page(page:int, response:Response, document:UploadFile=File(...), profile=Depends(authorized)):
    from services.mesa_preview import studio_page
    response.headers['Cache-Control']='private, no-store'
    content=document.file.read(25*1024*1024+1)
    if len(content)>25*1024*1024:
        raise HTTPException(413,'Máximo de 25 MB.')
    return studio_page(content,page)

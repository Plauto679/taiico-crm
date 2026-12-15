"""Per-account Gmail synchronization. IMAP EXAMINE and PEEK, never mutate the mailbox."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from hashlib import sha256
from html.parser import HTMLParser
import imaplib
import json
import os
from pathlib import Path
import re
from threading import Event, RLock, Thread
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from database import Client, ClientContact, ContactEvent, Policy, SessionLocal, SuraPolicyClient
from services import mail_configuration as mail
from services.auth import get_access_profile, list_access_profiles
from sqlalchemy import func
from services.authorization import current_access_profile
from services.contact_scope import authorize, eligible

OWNER = 'alberto.alfaro@taiico.com'
ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'contact-gmail'
KEY = 'gmail:'
MAX_BYTES = 25 * 1024 * 1024
INTERVAL = 300
router = APIRouter(prefix='/contact-gmail', tags=['Gmail de Contacto'])
running = set()
control = RLock()
wake = Event()


def folder(account):
    if account == OWNER:
        return ROOT
    return ROOT / sha256(account.encode()).hexdigest()


def prefix(account):
    return KEY if account == OWNER else KEY + folder(account).name[:32] + '-'


def manages(profile):
    return profile.is_admin and profile.username.casefold() == OWNER and profile.can_operate('accesos')


def granted(account, state):
    # Preserve the original pilot consent until explicitly revoked.
    return state.get('granted', account == OWNER)


def access(profile=Depends(current_access_profile)):
    account = profile.username.casefold()
    if not profile.can_read('configuracion_mail') or not granted(account, read_state(account)):
        raise HTTPException(403, 'La cuenta no tiene permiso para sincronizar.')
    authorize(profile,write=True)
    return profile


def read_state(account=OWNER):
    try:
        return json.loads((folder(account)/'state.json').read_text())
    except FileNotFoundError:
        return {'enabled':False}


def save(account=OWNER, **values):
    root=folder(account)
    with control:
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        temp=root/(uuid4().hex+'.tmp')
        temp.write_text(json.dumps({**read_state(account),**values}))
        temp.chmod(0o600)
        temp.replace(root/'state.json')


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.hidden=0

    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','head'):
            self.hidden+=1
        if tag in ('p','br','li','div','tr'):
            self.parts.append('\n')

    def handle_endtag(self,tag):
        if tag in ('script','style','head'):
            self.hidden=max(0,self.hidden-1)

    def handle_data(self,data):
        if not self.hidden:
            self.parts.append(data)


def body(msg):
    part=msg.get_body(preferencelist=('plain','html'))
    if not part:
        return ''
    try:
        text=part.get_content()
    except (LookupError,UnicodeError):
        text=(part.get_payload(decode=True) or b'').decode('utf8','replace')
    if part.get_content_type()=='text/html':
        parser=Text()
        parser.feed(text)
        text=''.join(parser.parts)
    return re.sub(r'\n{3,}','\n\n',text.replace('\r','')).strip()


def directory(db,allowed):
    owners=defaultdict(set)
    for cid,value in db.query(Client.id,Client.email):
        for address in re.split(r'[;,\s]+',value or ''):
            if '@' in address:
                owners[address.casefold()].add(cid)
    # Registered secondary contacts disqualify shared addresses but do not
    # independently authorize importing a third party's correspondence.
    primary=set(owners)
    for cid,value in db.query(ClientContact.client_id,ClientContact.email):
        if value:
            owners[value.strip().casefold()].add(cid)
    numbers=defaultdict(set)
    for number,item in allowed.items():
        numbers[item['client_id']].add(number)
    mixed={cid for cid,n in db.query(Policy.client_id,Policy.policy_number) if n not in numbers.get(cid,())}
    mixed.update(cid for cid, in db.query(SuraPolicyClient.client_id) if cid)
    return ({addr:next(iter(ids)) for addr,ids in owners.items() if addr in primary and len(ids)==1
             and next(iter(ids)) in numbers and not addr.endswith('@taiico.com')},numbers,mixed)


def match(msg,index,account=OWNER):
    owners,numbers,mixed=index
    if msg.get('List-ID') or msg.get('Auto-Submitted','no').lower()!='no':
        return None
    def addresses(keys):
        return [a.strip().casefold() for _,a in getaddresses(
            [str(v) for k in keys for v in msg.get_all(k,[])]) if a]
    senders=addresses(('From',))
    targets=set(addresses(('To','Cc','Bcc')))
    if len(senders)!=1 or not targets:
        return None
    sender=senders[0]
    if sender!=account and account not in targets:
        return None
    outside={a for a in targets|{sender} if not a.endswith('@taiico.com')}
    if len(outside)!=1 or (sender!=account and sender not in outside):
        return None
    other=next(iter(outside))
    cid=owners.get(other)
    if not cid:
        return None
    subject=str(msg.get('Subject',''))
    # Avoid silently choosing one of several policies using the customer's name.
    matches=numbers[cid].intersection(re.findall(r'(?<!\w)\d{5,}(?!\w)',subject))
    if len(matches)>1 or (cid in mixed and len(matches)!=1):
        return None
    number=next(iter(matches),'')
    if not number and len(numbers[cid])==1:
        number=next(iter(numbers[cid]))
    return cid,number,sender,other


@contextmanager
def mailbox(account=OWNER):
    s=mail.smtp_settings_for(account)
    if not s or s['user'].casefold()!=account or s['host']!='smtp.gmail.com':
        raise RuntimeError('mail_configuration')
    with imaplib.IMAP4_SSL('imap.gmail.com',ssl_context=mail.smtp_ssl_context(),timeout=40) as m:
        m.login(account,s['password'])
        if b'X-GM-EXT-1' not in m.capability()[1][0]:
            raise RuntimeError('gmail_extensions')
        folder=next((v.rsplit(b'"',2)[1].decode() for v in m.list()[1]
                     if v and b'\\All ' in v and v.endswith(b'"')),None)
        if not folder or m.select('"'+folder+'"',readonly=True)[0]!='OK':
            raise RuntimeError('all_mail')
        yield m


def literals(m,ids,query):
    status,parts=m.uid('fetch',b','.join(ids),query)
    if status!='OK':
        raise RuntimeError('fetch')
    found=[v for v in parts if isinstance(v,tuple)]
    if len(found)!=len(ids):
        raise RuntimeError('partial_fetch')
    return found


def headers(m,state,now):
    validity=m.response('UIDVALIDITY')[1][0].decode()
    start=state.get('start') or (now-timedelta(days=7)).isoformat()
    last=state.get('uid',0) if validity==state.get('validity') else 0
    if last:
        criteria=['UID',str(last+1)+':*']
    else:
        since=datetime.fromisoformat(start)-timedelta(days=1)
        criteria=['SINCE',since.strftime('%d-%b-%Y')]
    status,values=m.uid('search',None,'UNDELETED','UNDRAFT',*criteria)
    if status!='OK':
        raise RuntimeError('search')
    ids=[u for u in values[0].split() if int(u)>last]
    for pos in range(0,len(ids),80):
        group=ids[pos:pos+80]
        records=[]
        for meta,raw in literals(m,group,'(UID X-GM-MSGID X-GM-THRID INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO CC BCC SUBJECT MESSAGE-ID AUTO-SUBMITTED LIST-ID)])'):
            def field(name):
                return re.search(rb'\b'+name+rb' (\d+)',meta)[1].decode()
            stamp=datetime.strptime(re.search(rb'INTERNALDATE "([^"]+)"',meta)[1].decode().strip(),
                                    '%d-%b-%Y %H:%M:%S %z').astimezone(timezone.utc)
            if stamp<datetime.fromisoformat(start):
                continue
            records.append((field(b'UID'),field(b'X-GM-MSGID'),field(b'X-GM-THRID'),
                            int(field(b'RFC822.SIZE')),stamp,BytesParser(policy=policy.default).parsebytes(raw,headersonly=True)))
        yield records,dict(validity=validity,uid=max(map(int,group)),start=start)


def scan(account=OWNER, *,preview=False):
    profile=access(get_access_profile(account))
    with SessionLocal() as db:
        allowed=eligible(db,profile)
        index=directory(db,allowed)
        existing={e for e, in db.query(ContactEvent.id).filter_by(source='Gmail',username=account)}
    state=read_state(account)
    counts=Counter()
    now=datetime.now(timezone.utc)
    with mailbox(account) as m:
        for records,checkpoint in headers(m,state,now):
            if not preview and not read_state(account).get('enabled'):
                return counts
            for uid,mid,thread,size,stamp,msg in records:
                counts['checked']+=1
                key=prefix(account)+mid
                if key in existing:
                    counts['duplicate']+=1
                    continue
                link=match(msg,index,account)
                if not link:
                    counts['excluded']+=1
                    continue
                if size>MAX_BYTES:
                    counts['oversize']+=1
                    continue
                cid,number,sender,other=link
                counts['outbound' if sender==account else 'inbound']+=1
                if not number:
                    counts['client_only']+=1
                if preview:
                    continue
                if not read_state(account).get('enabled'):
                    return counts
                raw=literals(m,[uid.encode()],'(BODY.PEEK[])')[0][1]
                original=BytesParser(policy=policy.default).parsebytes(raw)
                if link!=match(original,index,account):
                    counts['excluded']+=1
                    continue
                with SessionLocal() as db:
                    with control:
                        if not read_state(account).get('enabled'):
                            return counts
                        persist(db,original,raw,link,allowed,key,thread,stamp,counts,account)
            if not preview:
                save(account,**checkpoint)
    return counts


def persist(db,msg,raw,link,allowed,key,thread,stamp,counts,account=OWNER):
    """Retain only validated customer messages. The MIME original includes attachments."""
    cid,number,sender,other=link
    outgoing=sender==account
    subject=str(msg.get('Subject') or '(Sin asunto)')
    text=body(msg)
    identity=str(msg.get('Message-ID') or '').strip()
    digest=sha256((identity.encode() if identity else raw)).hexdigest()
    if db.get(ContactEvent,key) or db.query(ContactEvent.id).filter_by(
            source='Gmail',username=account,fingerprint=digest).first():
        counts['duplicate']+=1
        return
    if outgoing:
        from services.contact_history import timeline
        local={n:v for n,v in allowed.items() if v['client_id']==cid}
        for row in timeline(db,local):
            if row.get('direction')!='Saliente' or row.get('channel')!='Correo electrónico':
                continue
            if (row.get('sender') or '').casefold()!=account or (row.get('recipient') or '').casefold()!=other:
                continue
            if row['reason']!=subject or abs((datetime.fromisoformat(row['occurred_at'])-stamp).total_seconds())>600:
                continue
            if text and ' '.join(row['notes'].split()).endswith(' '.join(text.split())):
                counts['duplicate']+=1
                return
    details=dict(channel='Correo electrónico',area='Atención',direction='Saliente' if outgoing else 'Entrante',
                 outcome='Enviado' if outgoing else 'Recibido',reason=subject,notes=text,
                 recipient=other if outgoing else account,sender=sender,next_step='',thread_id=thread,
                 attachments=[str(p.get_filename()) for p in msg.walk() if p.get_filename()])
    root=folder(account)
    encrypted=mail._fernet()
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    blob=root/(key[len(KEY):]+'.eml.enc')
    temp=root/(uuid4().hex+'.tmp')
    temp.write_bytes(encrypted.encrypt(raw))
    temp.chmod(0o600)
    temp.replace(blob)
    db.add(ContactEvent(id=key,username=account,client_id=cid,policy_number=number,
                        branch=allowed[number]['branch'] if number else '',
                        source='Gmail',occurred_at=stamp.replace(tzinfo=None),fingerprint=digest,
                        details={'encrypted':encrypted.encrypt(json.dumps(details).encode()).decode()}))
    try:
        db.commit()
    except Exception:
        db.rollback()
        if not db.get(ContactEvent,key):
            blob.unlink(missing_ok=True)
        raise
    counts['saved']+=1


def events(db,allowed,profile,include_general):
    if not profile:
        return
    try:
        access(profile)
    except HTTPException:
        return
    account=profile.username.casefold()
    from services.contact_history import view
    by_client={v['client_id']:v for v in allowed.values()}
    for event in db.query(ContactEvent).filter_by(source='Gmail',username=account).filter(
            ContactEvent.client_id.in_(list(by_client))).yield_per(100):
        item=allowed.get(event.policy_number)
        if not event.policy_number and include_general:
            item=dict(by_client[event.client_id],policy='',branch='')
        if not item or event.client_id!=item['client_id'] or event.branch!=item['branch']:
            continue
        details=json.loads(mail._fernet().decrypt(event.details['encrypted'].encode()))
        yield view(item,event.id,event.occurred_at,event.username,'Gmail',
                   {**details,'recorded_at':event.recorded_at.replace(tzinfo=timezone.utc).isoformat()})


def synchronize(account=OWNER):
    with control:
        if account in running or not read_state(account).get('enabled'):
            return
        running.add(account)
    try:
        counts=scan(account)
        if read_state(account).get('enabled'):
            save(account,last_success=datetime.now(timezone.utc).isoformat(),last_error=None,counts=counts)
    except Exception as exc:
        save(account,last_error=type(exc).__name__)
    finally:
        with control:
            running.discard(account)


def start_worker():
    stop=Event()
    def loop():
        import logging
        import time
        due={}
        while not stop.is_set():
            wake.clear()
            try:
                for profile in list_access_profiles():
                    account=profile.username.casefold()
                    if not profile.is_admin or not read_state(account).get('enabled'):
                        continue
                    with control:
                        requested=account in pending
                        pending.discard(account)
                    if requested or time.monotonic()>=due.get(account,0):
                        synchronize(account)
                        due[account]=time.monotonic()+INTERVAL
            except Exception as exc:
                logging.getLogger(__name__).error("Gmail worker: %s",type(exc).__name__)
            wake.wait(30)
    Thread(target=loop,name='gmail-sync',daemon=True).start()
    return stop


pending=set()


@router.get('')
def status(profile=Depends(access)):
    account=profile.username.casefold()
    state=read_state(account)
    with SessionLocal() as db:
        total=db.query(ContactEvent).filter_by(source='Gmail',username=account).count()
    return dict(account=account,enabled=bool(state.get('enabled')),busy=account in running,
                last_success=state.get('last_success'),error=bool(state.get('last_error')),
                start=state.get('start'),total=total,counts=state.get('counts',{}))


@router.post('/{command}')
def configure(command:str,profile=Depends(access)):
    if command not in ('pause','resume','sync'):
        raise HTTPException(404)
    with control:
        account=access(profile).username.casefold()
        if command!='sync':
            save(account,enabled=command=='resume')
        if command!='pause':
            pending.add(account)
            wake.set()
    return status(profile)


@router.get('/original/{mid}')
def download(mid:str,profile=Depends(access)):
    from fastapi.responses import Response
    account=profile.username.casefold()
    if not re.fullmatch(re.escape(prefix(account)[len(KEY):])+r'[0-9]{1,22}',mid):
        raise HTTPException(404)
    with SessionLocal() as db:
        event=db.get(ContactEvent,KEY+mid)
        if not event or event.source!='Gmail' or event.username!=account or not eligible(
                db,profile,event.client_id,event.policy_number):
            raise HTTPException(404)
        raw=mail._fernet().decrypt((folder(account)/(mid+'.eml.enc')).read_bytes())
        return Response(raw,media_type='application/octet-stream',headers={
            'Content-Disposition':f'attachment; filename="correo-{mid}.eml"',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.get('/availability')
def availability(profile=Depends(current_access_profile)):
    if not profile.is_admin or not profile.can_read('configuracion_mail'):
        raise HTTPException(403,'Sin acceso a Configuración de Mail.')
    try:
        access(profile)
    except HTTPException:
        return {'eligible':False,'account':profile.username}
    return {'eligible':True,'account':profile.username}


def accounts():
    return {p.username.casefold():p for p in list_access_profiles()
            if p.is_admin and re.fullmatch(r'[^@\s]+@taiico\.com',p.username.casefold())}


def permissions(profile):
    if not manages(profile):
        raise HTTPException(403)
    result={}
    for account in accounts():
        state=read_state(account)
        result[account]=dict(enabled=granted(account,state),revision=state.get('revision',0))
    return result


def set_permission(profile,username,enabled,revision):
    account=username.strip().casefold()
    with control:
        entry=permissions(profile).get(account)
        if entry is None:
            raise HTTPException(400,'Selecciona un administrativo con cuenta corporativa.')
        if revision!=entry['revision']:
            raise HTTPException(409,'Cambió el permiso de Gmail. Recarga Accesos.')
        if enabled!=entry['enabled']:
            save(account,granted=enabled,enabled=False,revision=revision+1,last_error=None,
                 changed_by=profile.username,changed_at=datetime.now(timezone.utc).isoformat())
            pending.discard(account)
        return permissions(profile)


def supervision(profile):
    if not manages(profile) or not profile.can_read('dashboards'):
        raise HTTPException(403)
    with SessionLocal() as db:
        totals=dict(db.query(ContactEvent.username,func.count(ContactEvent.id))
                    .filter_by(source='Gmail').group_by(ContactEvent.username).all())
    rows=[]
    for user in list_access_profiles():
        if not user.is_admin:
            continue
        account=user.username.casefold()
        if not account.endswith('@taiico.com'):
            rows.append(dict(account=account,status='Fuera de alcance',issue='',last_success=None,total=0))
            continue
        state=read_state(account)
        stamp=state.get('last_success')
        issue=''
        label='Sin permiso'
        if granted(account,state):
            try:
                access(user)
            except HTTPException:
                label='Bloqueada'
                issue='Revisar permisos de Mail, Clientes, cartera y Contacto.'
            else:
                if not state.get('enabled'):
                    label='En pausa' if stamp else 'Por activar'
                elif state.get('last_error'):
                    label='Error'
                    issue='Revisar acceso IMAP y credenciales.' if state['last_error'] in ('error','RuntimeError') else 'Falló la sincronización. Revisar conexión y servicio.'
                elif account in running:
                    label='Sincronizando'
                elif not stamp:
                    label='Iniciando'
                elif datetime.now(timezone.utc)-datetime.fromisoformat(stamp)>timedelta(seconds=3*INTERVAL):
                    label='Sin actualizar'
                    issue='Más de 15 minutos sin sincronización correcta.'
                else:
                    label='Activa'
                if label=='Activa' and state.get('counts',{}).get('oversize'):
                    issue='Se omitieron mensajes de más de 25 MB.'
        rows.append(dict(account=account,status=label,issue=issue,last_success=stamp,total=totals.get(account,0)))
    return sorted(rows,key=lambda r:(not r['issue'],r['status']=='Sin permiso',r['account']))

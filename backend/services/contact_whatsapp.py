"""General TAIICO Cloud API line. No imports from personal WhatsApp accounts."""
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, StrictBool

from database import Client, ClientContact, ContactEvent, Policy, SessionLocal, SuraPolicyClient
from services import mail_configuration, whatsapp_channel as channel, renewal_whatsapp
from services.auth import get_access_profile
from services.authorization import current_access_profile
from services.contact_scope import authorize, eligible, referenced_policy, branch_conflict
from services.collection_follow_ups import events_query

router = APIRouter(tags=['WhatsApp de Contacto'])
ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'contact-whatsapp'
LOCK = RLock()
CALLBACK = '/external/whatsapp'
STATES = {'sent': 'Enviado', 'failed': 'Fallido', 'delivered': 'Entregado', 'read': 'Leído'}
MEDIA = {'audio': 'Audio', 'document': 'Documento', 'image': 'Imagen', 'video': 'Video', 'sticker': 'Sticker'}
MAX_MEDIA = 25 * 1024 * 1024


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def config():
    c = channel.settings('cancellation')
    for key in ('business_account_id', 'app_secret', 'verify_token', 'scope_user'):
        c[key] = os.getenv('WHATSAPP_' + key.upper(), '').strip()
    # A dedicated business line must never inherit sandbox credentials.
    if os.getenv('WHATSAPP_CONTACT_PHONE_ID'):
        c.update(phone_id=os.environ['WHATSAPP_CONTACT_PHONE_ID'].strip(),
                 business_account_id=os.getenv('WHATSAPP_CONTACT_WABA_ID','').strip(),
                 token=os.getenv('WHATSAPP_CONTACT_ACCESS_TOKEN','').strip())
    return c


def missing(c):
    checks = [
        (channel.enabled('WHATSAPP_CONTACT_ENABLED'), 'Habilitar la línea general'),
        (c['phone_id'].isdigit() and c['business_account_id'].isdigit(), 'Vincular la línea y cuenta de Meta'),
        (c['token'] and re.fullmatch(r'v\d+\.\d+', c['version']), 'Validar el acceso a Cloud API'),
        (c['app_secret'], 'Configurar la firma de mensajes de Meta'),
        (c['verify_token'], 'Configurar la verificación del webhook'),
        (c['scope_user'], 'Definir el alcance de cartera'),
        (re.fullmatch(r'\+[1-9]\d{7,14}', c['sender']), 'Registrar el número general'),
        (not c['test_mode'] or os.getenv('WHATSAPP_TEST_ALLOWLIST','').strip(), 'Autorizar números de prueba'),
    ]
    return [label for ok,label in checks if not ok]


def identity(value):
    """Compare Mexican CRM and WhatsApp formats without altering provider IDs."""
    from services.contact_history import phone
    number = phone(value)
    if re.fullmatch(r'521[0-9]{10}', number):
        return '52' + number[3:]
    return number


def allowed_test(c, number):
    return not c['test_mode'] or bool(identity(number)) and identity(number) in {
        identity(v) for v in os.getenv('WHATSAPP_TEST_ALLOWLIST','').split(',') if v.strip()
    }


@router.get('/communications/whatsapp/status')
def status(profile=Depends(current_access_profile)):
    authorize(profile, True)
    c = config()
    return dict(pending=missing(c), test=c['test_mode'], sending=c['enabled'], sender=c['sender'])


@router.get(CALLBACK)
def verify(request: Request):
    params = request.query_params
    token = config()['verify_token']
    if not token or params.get('hub.mode') != 'subscribe' or not hmac.compare_digest(
            params.get('hub.verify_token','').encode(), token.encode()):
        raise HTTPException(403)
    return PlainTextResponse(params.get('hub.challenge',''),headers={'Cache-Control':'no-store'})


@router.post(CALLBACK)
async def receive(request: Request, background: BackgroundTasks):
    c = config()
    if missing(c):
        raise HTTPException(503, 'Canal pendiente de configuración.')
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>2_000_000:
            raise HTTPException(413)
        raw.extend(chunk)
    signature = 'sha256='+hmac.new(c['app_secret'].encode(),raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(),request.headers.get('x-hub-signature-256','').encode()):
        raise HTTPException(403)
    try:
        payload = json.loads(raw)
        if not isinstance(payload,dict) or payload.get('object')!='whatsapp_business_account':
            raise HTTPException(400)
        for key in await run_in_threadpool(process, payload, c):
            background.add_task(transcribe_local,key)
    except (json.JSONDecodeError, UnicodeError):
        raise HTTPException(400)
    return {'ok':True}


def phone_scope(db, profile, number):
    """Return only the authorized portfolio for a unique registered primary phone."""
    if not re.fullmatch(r'[1-9][0-9]{7,14}',number):
        return 'excluded',{}
    if number.startswith('52') and not re.fullmatch(r'521?[0-9]{10}',number):
        return 'excluded',{}
    number = identity(number)
    if not number:
        return 'excluded',{}
    ids = {cid for cid,value in db.query(Client.id, Client.phone) if identity(value)==number}
    if len(ids)>1:
        return 'ambiguous',{}
    if not ids:
        return 'excluded',{}
    cid = next(iter(ids))
    for other, tel, wa in db.query(ClientContact.client_id,ClientContact.phone,ClientContact.whatsapp):
        if other!=cid and number in (identity(tel),identity(wa)):
            return 'ambiguous',{}
    scoped = eligible(db,profile,cid)
    if not scoped:
        return 'excluded',{}
    mixed=bool(db.query(SuraPolicyClient).filter_by(client_id=cid).first()) or any(
        n not in scoped for n, in db.query(Policy.policy_number).filter_by(client_id=cid))
    return ('policy_required' if mixed else 'eligible'),scoped


def resolve(db, profile, number, text=''):
    status,scoped=phone_scope(db,profile,number)
    if not scoped:
        return None
    mixed=status=='policy_required'
    number=referenced_policy(text,scoped,mixed)
    if number is None:
        return None
    if number:
        return None if branch_conflict(text,scoped[number]) else scoped[number]
    return dict(next(iter(scoped.values())),policy='',branch='')


def encrypt(data):
    return {'encrypted':mail_configuration._fernet().encrypt(json.dumps(data).encode()).decode()}


def decode(event):
    return json.loads(mail_configuration._fernet().decrypt(event.details['encrypted'].encode()))


def media_bytes(c, media):
    mid = media.get('id','')
    if not re.fullmatch(r'\d+',mid):
        return None
    headers = {'Authorization':'Bearer '+c['token']}
    info = httpx.get(f"https://graph.facebook.com/{c['version']}/{mid}",headers=headers,
                     params={'phone_number_id':c['phone_id']},timeout=8)
    info.raise_for_status()
    url = httpx.URL(info.json()['url'])
    if url.scheme!='https' or url.host!='lookaside.fbsbx.com' or url.port not in (None,443):
        raise HTTPException(502)
    data = bytearray()
    with httpx.stream('GET',url,headers=headers,timeout=12) as stream:
        stream.raise_for_status()
        for chunk in stream.iter_bytes():
            if len(data)+len(chunk)>MAX_MEDIA:
                return None
            data.extend(chunk)
    if media.get('sha256') and media['sha256']!=hashlib.sha256(data).hexdigest():
        raise HTTPException(502)
    return bytes(data)


def reception_probe(c, msg):
    """A short-lived test after signature, account, line and allowlist checks."""
    if not c['test_mode'] or msg.get('type') != 'text':
        return False
    path = ROOT / 'probe.json'
    if not path.is_file():
        return False
    probe = json.loads(path.read_text())
    stamp = int(msg.get('timestamp', 0))
    if not probe['start'] <= stamp <= probe['end']:
        return False
    text = str(msg.get('text', {}).get('body', '')).strip().casefold()
    key = digest(c['phone_id'] + '|' + identity(msg['from']) + '|' + text)
    if not hmac.compare_digest(key, probe['digest']):
        return False
    if 'received' not in probe:
        channel.write_json(path, {'start':probe['start'], 'end':probe['end'], 'digest':key,
                                  'received':datetime.now(timezone.utc).isoformat()})
    return True


def ingest(db, c, profile, msg):
    mid, number = msg.get('id'), msg.get('from','')
    if not mid or not allowed_test(c,number) or reception_probe(c,msg):
        return
    key = 'wa:'+digest(c['phone_id']+'|'+mid)
    if db.get(ContactEvent,key):
        return
    when = datetime.fromtimestamp(int(msg['timestamp']),timezone.utc).replace(tzinfo=None)
    kind = msg.get('type','')
    data = msg.get(kind,{})
    text = data.get('body') or data.get('text') or data.get('caption') or ''
    if kind=='interactive':
        text = (data.get('button_reply') or data.get('list_reply') or {}).get('title','')
    if kind not in MEDIA and not text:
        return
    item=resolve(db,profile,number,text)
    if not item:
        return
    owner=''
    if kind=='text' and item['policy']:
        from services.ai_observation import latest, permitted
        cfg=latest(db)
        if (cfg and cfg.settings['mode']=='acciones' and cfg.settings.get('assign_whatsapp')
                and cfg.username==profile.username and permitted(profile) and profile.can_operate('pendientes')
                and when>=cfg.created_at.replace(microsecond=0)):
            owner=profile.username
    details = dict(channel='WhatsApp',area='Atención',direction='Entrante',outcome='Recibido',
                   reason=MEDIA.get(kind,'Mensaje de WhatsApp'),notes=text,sender='+'+number,
                   recipient=c['sender'],thread_id=digest(c['phone_id']+':'+identity(number)),
                   line=c['phone_id'],kind=kind)
    if kind in MEDIA:
        blob = media_bytes(c,data)
        if blob:
            ROOT.mkdir(parents=True,exist_ok=True,mode=0o700)
            (ROOT/key[3:]).write_bytes(mail_configuration._fernet().encrypt(blob))
            details.update(media=True,attachments=[data.get('filename') or MEDIA[kind]])
        else:
            details['outcome']='Adjunto no disponible o mayor a 25 MB'
    db.add(ContactEvent(id=key,username=owner,source='WhatsApp',client_id=item['client_id'],
                        policy_number=item['policy'],branch=item['branch'],occurred_at=when,
                        fingerprint=digest(mid),details=encrypt(details)))
    db.commit()
    if kind=='audio' and details.get('media'):
        return key


def transcribe_local(key):
    # Optional local weights only. Never send customer audio to a third party.
    model_dir = os.getenv('WHATSAPP_LOCAL_WHISPER_DIR','').strip()
    if not model_dir or not Path(model_dir).is_dir():
        return
    try:
        from io import BytesIO
        from faster_whisper import WhisperModel
        audio=mail_configuration._fernet().decrypt((ROOT/key[3:]).read_bytes())
        model=WhisperModel(model_dir,device='cpu',compute_type='int8',local_files_only=True)
        segments,_=model.transcribe(BytesIO(audio),language='es',beam_size=1)
        text=' '.join(s.text.strip() for s in segments).strip()
        with LOCK, SessionLocal() as db:
            event=db.get(ContactEvent,key)
            d=decode(event)
            if text and not d.get('notes'):
                d.update(notes=text,reason='Audio · Transcripción automática')
                event.details=encrypt(d)
                db.commit()
    except Exception:
        import logging
        logging.getLogger(__name__).warning('No se completó la transcripción local de WhatsApp.')


def delivery(wa):
    path=ROOT/('receipt-'+digest(wa.get('message_id') or ''))
    return STATES.get(path.read_text() if path.exists() else wa.get('status'))


def receipt(db,c,info):
    mid, state = info.get('id'), info.get('status')
    recipient = info.get('recipient_id','')
    if not mid or state not in STATES or not recipient or not allowed_test(c,recipient):
        return
    event = db.get(ContactEvent,'wa:'+digest(c['phone_id']+'|'+mid))
    if event:
        details = decode(event)
        if details['direction']!='Saliente' or identity(details['recipient'])!=identity(recipient):
            return
        previous = details.get('delivery')
        if not previous or list(STATES).index(state)>list(STATES).index(previous):
            details.update(delivery=state,outcome=STATES[state])
            if details.get('service_task'):
                from services.policy_self_service import receipt as policy_receipt
                policy_receipt(db,event,details,state)
            event.details=encrypt(details)
            db.commit()
        return
    for log in events_query(db).filter_by(http_method='POST').yield_per(100):
        data = log.changes_json or {}
        wa = data.get('whatsapp') or {}
        if wa.get('message_id')==mid and identity(wa.get('recipient'))==identity(recipient) and identity(wa.get('sender'))==identity(c['sender']):
            ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
            path=ROOT/('receipt-'+digest(mid))
            previous=path.read_text() if path.exists() else None
            if previous not in STATES or list(STATES).index(state)>list(STATES).index(previous):
                tmp=path.with_suffix('.tmp')
                tmp.write_text(state)
                tmp.replace(path)
            return


def process(payload,c):
    audio=[]
    for entry in payload.get('entry',[]):
        if entry.get('id')!=c['business_account_id']:
            continue
        for change in entry.get('changes',[]):
            value = change.get('value',{})
            if change.get('field')!='messages' or value.get('metadata',{}).get('phone_number_id')!=c['phone_id']:
                continue
            profile=get_access_profile(c['scope_user'])
            authorize(profile,True)
            with LOCK, SessionLocal() as db:
                for msg in value.get('messages',[]):
                    if renewal_whatsapp.active():
                        renewal_whatsapp.opt_out(db, msg)
                    key=ingest(db,c,profile,msg)
                    if key:
                        audio.append(key)
                for info in value.get('statuses',[]):
                    if not renewal_whatsapp.receipt(db, info):
                        receipt(db,c,info)
    return audio


def events(db,allowed,profile,include_general):
    if not profile:
        return
    c=config()
    by_client={item['client_id']:item for item in allowed.values()}
    from services.contact_history import view
    for event in db.query(ContactEvent).filter_by(source='WhatsApp').filter(
            ContactEvent.client_id.in_(list(by_client))).yield_per(100):
        item=allowed.get(event.policy_number)
        if not event.policy_number and include_general:
            item=dict(by_client[event.client_id],policy='',branch='')
        if item and item['client_id']==event.client_id and item['branch']==event.branch:
            d=decode(event)
            line=d.pop('line',None)
            d['can_reply']=bool(c['enabled'] and not missing(c) and line==c['phone_id'])
            yield view(item,event.id,event.occurred_at,event.username,'WhatsApp',
                       dict(d,recorded_at=event.recorded_at.replace(tzinfo=timezone.utc).isoformat(),
                            mine=event.username==profile.username))


def authorized_event(db,key,profile):
    authorize(profile,True)
    event=db.get(ContactEvent,key)
    if not event or event.source!='WhatsApp' or not eligible(db,profile,event.client_id,event.policy_number):
        raise HTTPException(404)
    return event


@router.get('/communications/whatsapp/{key}/media')
def download(key:str, profile=Depends(current_access_profile)):
    with SessionLocal() as db:
        event=authorized_event(db,key,profile)
        d=decode(event)
        if not d.get('media'):
            raise HTTPException(404)
        ext={'audio':'ogg','image':'jpg','video':'mp4','sticker':'webp'}.get(d['kind'],'bin')
        name=re.sub('[^a-zA-Z0-9._-]','_',d['attachments'][0])[:100]
        if '.' not in name:
            name+='.'+ext
        return Response(mail_configuration._fernet().decrypt((ROOT/key[3:]).read_bytes()),
                        media_type='application/octet-stream',headers={'Cache-Control':'no-store',
                        'Content-Disposition':f'attachment; filename="{name}"','X-Content-Type-Options':'nosniff'})


@router.post('/communications/whatsapp/{key}/claim')
def claim(key:str, profile=Depends(current_access_profile)):
    with LOCK, SessionLocal() as db:
        event=authorized_event(db,key,profile)
        if event.username and event.username!=profile.username:
            raise HTTPException(409,'Otro administrativo ya tomó el mensaje.')
        event.username=profile.username
        db.commit()
        return {'ok':True}


class Transcript(BaseModel):
    text: str = Field(min_length=1,max_length=30000)


@router.post('/communications/whatsapp/{key}/transcript')
def transcript(key:str,payload:Transcript,profile=Depends(current_access_profile)):
    with LOCK, SessionLocal() as db:
        event=authorized_event(db,key,profile)
        d=decode(event)
        if event.username!=profile.username or d['kind']!='audio':
            raise HTTPException(403)
        if not payload.text.strip():
            raise HTTPException(422)
        d.update(notes=payload.text.strip(),reason='Audio · Transcripción manual')
        event.details=encrypt(d)
        db.commit()
        return {'ok':True}


class Reply(BaseModel):
    request_id: UUID
    consent: StrictBool
    text: str = Field(min_length=1,max_length=4096)


@router.post('/communications/whatsapp/{key}/reply')
def reply(key:str,payload:Reply,profile=Depends(current_access_profile)):
    c=config()
    with LOCK, SessionLocal() as db:
        event=authorized_event(db,key,profile)
        incoming=decode(event)
        if event.username!=profile.username or incoming['direction']!='Entrante':
            raise HTTPException(403)
        if not payload.consent or not payload.text.strip():
            raise HTTPException(422,'Confirma la autorización del cliente y escribe tu respuesta.')
        if missing(c) or not c['enabled'] or incoming['line']!=c['phone_id']:
            raise HTTPException(409,'La línea no está habilitada para responder.')
        number=incoming['sender'][1:]
        item=resolve(db,profile,number,incoming.get('notes',''))
        if item and item['policy']!=event.policy_number:
            raise HTTPException(403,'Revisa la póliza vinculada.')
        if not allowed_test(c,number) or not item or item['client_id']!=event.client_id:
            raise HTTPException(403,'Revisa el número registrado y el alcance de la cartera.')
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        if not timedelta(0)<=now-event.occurred_at<timedelta(hours=24):
            raise HTTPException(409,'Responde desde un mensaje de las últimas 24 horas o utiliza una plantilla aprobada.')
        ROOT.mkdir(parents=True,mode=0o700,exist_ok=True)
        lock=ROOT/digest(profile.username+':'+str(payload.request_id))
        try:
            lock.touch(mode=0o600,exist_ok=False)
        except FileExistsError:
            raise HTTPException(409,'Solicitud ya procesada. Revisa el historial antes de volver a enviar.')
        try:
            response=httpx.post(f"https://graph.facebook.com/{c['version']}/{c['phone_id']}/messages",
                headers={'Authorization':'Bearer '+c['token']},timeout=15,
                json={'messaging_product':'whatsapp','to':number,'type':'text','text':{'body':payload.text}})
            if 400<=response.status_code<500:
                lock.unlink(missing_ok=True)
                raise HTTPException(422,'Meta rechazó la respuesta. Revisa la conexión y el destinatario.')
            response.raise_for_status()
            mid=response.json()['messages'][0]['id']
            details=dict(channel='WhatsApp',area='Atención',direction='Saliente',reason='Respuesta de WhatsApp',
                         outcome='Aceptado por proveedor',notes=payload.text,sender=c['sender'],recipient='+'+number,
                         thread_id=incoming['thread_id'],line=c['phone_id'],consent=True,reply_to=key)
            db.add(ContactEvent(id='wa:'+digest(c['phone_id']+'|'+mid),source='WhatsApp',
                username=profile.username,client_id=event.client_id,policy_number=event.policy_number,branch=event.branch,
                occurred_at=now,fingerprint=digest(mid),details=encrypt(details)))
            db.commit()
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503,'Envío sin confirmar. Verifica en Meta antes de volver a enviar.')
        return {'ok':True}

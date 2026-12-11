"""Deliver only registered, corroborated SURA renewals. Durable claims prevent retries."""
import sys,json,hashlib,fcntl,os
from pathlib import Path
from datetime import date,datetime,timezone
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))
from dotenv import load_dotenv
load_dotenv(BACKEND/'.env',override=True)
from database import SessionLocal,SuraDocumentRecord,SuraPolicyClient,Prospector
from jobs.register_sura_documents import inspect_document
from jobs.run_sura_renewal_agent import sura_cc,save,ROOT
from services.sura_renewals import delivery_target,INTERNAL_PROSPECTORS,shift_months
from services.renewal_portfolio_report import normalized
from services.renewal_mail_drafts import prospector_contacts
from services.renovaciones import send_email_smtp,renewal_smtp_settings
from services.sura_renewal_review import name_tokens
from services.sura_delivery_eligibility import delivery_eligibility, READY


def prepare(db,record):
    s=record.summary;e=record.evidence
    c,target,recipients=delivery_eligibility(db,record)
    path=Path(e['source_file']);content=path.read_bytes()
    if hashlib.sha256(content).hexdigest()!=e['sha256']:raise ValueError('Cambió el PDF validado')
    key=s['policy_key'].replace(' / ','-')
    row={'poliza_sura':key,'contratante_sura':s['contractors'][0],'inicio_sura':s['start_date'],'fin_sura':s['end_date']}
    category,rfc=inspect_document(path,row)
    if category!=READY or rfc!=c.rfc:raise ValueError('El PDF no confirma una renovación del cliente')
    return {'key':key+'|'+s['start_date'],'policy':key,'target':target,'recipients':recipients,'cc':sura_cc(recipients),
        'subject':f'Renovación SURA · póliza {key}',
        'body':f"Hola,\n\nAdjuntamos la documentación de renovación SURA de {c.full_name}, póliza {key}, con vigencia del {date.fromisoformat(s['start_date']):%d/%m/%Y} al {date.fromisoformat(s['end_date']):%d/%m/%Y}.\n\nQuedamos atentos a cualquier duda.\nEquipo Taiico",
        'attachment':{'name':path.name,'content':content,'mime_type':'application/pdf'}}


def run(send=False):
    ROOT.mkdir(exist_ok=True);results=[]
    with (ROOT/'run.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        path=ROOT/'deliveries.json';journal=json.loads(path.read_text()) if path.exists() else {}
        with SessionLocal() as db:
            settings=renewal_smtp_settings() if send else None
            for r in db.query(SuraDocumentRecord).all():
                if r.summary['statuses']!=[READY]:continue
                item={'policy':r.summary['policy_key']};results.append(item)
                try:
                    draft=prepare(db,r);key=draft['key'];item.update(recipients=draft['recipients'],cc=draft['cc'],target=draft['target'])
                    previous=journal.get(key,{})
                    if previous.get('status') in {'sent','sending','delivery_uncertain'}:
                        item['status']='Omitida: envío anterior o pendiente de conciliación'
                        if previous['status']=='sent' and send:
                            r.summary={**r.summary,'statuses':['Enviado al prospectador' if previous.get('target')=='prospector' else 'Enviado al cliente']}
                            r.evidence={**r.evidence,'delivery':previous};db.commit()
                        continue
                    item['status']='Lista para enviar'
                    if not send:continue
                    journal[key]={'status':'sending','recipients':draft['recipients'],'cc_recipients':draft['cc'],'target':draft['target'],'started_at':datetime.now(timezone.utc).isoformat(),'source':'registered_documents','sha256':r.evidence['sha256']};save(path,journal)
                    try:send_email_smtp(subject=draft['subject'],body=draft['body'],recipients=draft['recipients'],cc_recipients=draft['cc'],settings=settings,attachments=[draft['attachment']])
                    except Exception:
                        journal[key]['status']='delivery_uncertain';save(path,journal);raise
                    journal[key]['status']='sent';journal[key]['sent_at']=datetime.now(timezone.utc).isoformat();save(path,journal)
                    r.summary={**r.summary,'statuses':['Enviado al prospectador' if draft['target']=='prospector' else 'Enviado al cliente']}
                    r.evidence={**r.evidence,'delivery':journal[key]};db.commit();item['status']='Enviada'
                except Exception as exc:
                    db.rollback();item['status']='Pendiente: '+str(exc)
            save(ROOT/('registered-delivery-result.json' if send else 'registered-delivery-preview.json'),results)
    print(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=='__main__':run('--send' in sys.argv)

"""Durable jobs created in the same transaction as an agent submission."""
import logging
import os
import threading
from datetime import datetime, timedelta
from sqlalchemy import Column, DateTime, Integer, String

from database import Base, SessionLocal, engine, MesaCase
from services import mesa_claims, pendientes
from services.mail_configuration import smtp_settings_for
from services.renovaciones import send_email_smtp

log = logging.getLogger(__name__)


class ReviewJob(Base):
    __tablename__ = 'mesa_review_jobs'
    case_id = Column(String(36), primary_key=True)
    revision = Column(Integer, primary_key=True)
    task = Column(String(12), primary_key=True)
    due = Column(DateTime, nullable=True, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default='pending')


def enqueue(db, item):
    for task in ('notice', 'prepare'):
        db.add(ReviewJob(case_id=item.id, revision=item.revision, task=task, due=datetime.utcnow()))


def notify(item):
    claims = mesa_claims.is_claim(item.data)
    area = 'Siniestros' if claims else 'Emisión y Servicios'
    recipient = pendientes.CLAIM_OWNERS['metlife'] if claims else 'yolanda.leonides@taiico.com'
    account = os.getenv('PENDING_REPORT_AUTOMATION_SENDER_USERNAME','alberto.alfaro@taiico.com')
    settings = smtp_settings_for(account)
    if not settings:
        raise RuntimeError('Cuenta de correo sin configurar')
    send_email_smtp(
        subject=f'Mesa de Control · {area} · Expediente {item.id[:8]}',
        body=(f'Se recibió el expediente {item.id[:8]} en Mesa de Control para {area}.\n'
              'Consulta los documentos y las observaciones del agente en el CRM para revisar el expediente.\n\n'
              f'https://taiico-crm.com/mesa-control?expediente={item.id}'),
        recipients=[recipient], cc_recipients=[], settings=settings, respect_agent_preferences=False)


def process(task, factory=SessionLocal):
    now = datetime.utcnow()
    with factory() as db:
        job = db.query(ReviewJob).filter(ReviewJob.task==task, ReviewJob.due<=now).order_by(ReviewJob.due).first()
        if not job:
            return False
        key = (job.case_id, job.revision, job.task)
        where = (ReviewJob.case_id==job.case_id, ReviewJob.revision==job.revision, ReviewJob.task==task)
        attempt = job.attempts + 1
        if not db.query(ReviewJob).filter(*where, ReviewJob.due<=now, ReviewJob.attempts==job.attempts).update(
                dict(status='running', attempts=attempt, due=now+timedelta(minutes=30)), synchronize_session=False):
            return True
        db.commit()
    status, due = 'done', None
    try:
        with factory() as db:
            item = db.get(MesaCase,key[0])
            if item:
                db.expunge(item)
        last = next((e for e in reversed(item.history) if e['action']=='submit'),{}) if item else {}
        if last.get('revision')!=key[1] or item.status not in ('submitted','reviewing'):
            status = 'obsolete'
        elif task=='notice':
            notify(item)
        elif item.status=='submitted' and item.revision==key[1]:
            from services.mesa_control import prepare_review
            suggestions, meta = prepare_review(item)
            history = [*item.history[:-1],{**item.history[-1],**meta,'suggestions':suggestions,'prepared':True}]
            with factory() as db:
                # A human may already have opened the case while OCR ran.
                changed = db.query(MesaCase).filter(MesaCase.id==key[0],MesaCase.revision==key[1],
                    MesaCase.status=='submitted').update({'documents':item.documents,'history':history},synchronize_session=False)
                db.commit()
                if not changed:
                    status = 'obsolete'
    except Exception as exc:
        log.error('Mesa %s %s attempt %s: %s',task,key[0][:8],attempt,type(exc).__name__)
        status = 'failed' if attempt>=5 else 'retry'
        if attempt<5:
            due = datetime.utcnow()+timedelta(minutes=2**(attempt-1))
    with factory() as db:
        db.query(ReviewJob).filter(*where,ReviewJob.attempts==attempt).update(dict(status=status,due=due))
        db.commit()
    return True


def start_worker():
    ReviewJob.__table__.create(engine,checkfirst=True)
    stop = threading.Event()
    def loop(task):
        while not stop.is_set():
            try:
                if process(task):
                    continue
            except Exception as exc:
                log.error('Mesa worker %s: %s',task,type(exc).__name__)
            stop.wait(5)
    for task in ('notice','prepare'):
        threading.Thread(target=loop,args=(task,),daemon=True,name='mesa-'+task).start()
    return stop

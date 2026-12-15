"""Personal dashboard: read-only summaries, scoped sources, per-user layout."""
from __future__ import annotations
import json
import logging
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from database import (SessionLocal, AgentAction, Campaign, CampaignDelivery,
                      CampaignSurveyResponse, Policy, Renewal, PolicyDocumentRetrievalRun, IngestionRun)
from services.auth import AccessProfile
from services import contact_gmail
from services.authorization import require_module_access

router = APIRouter(prefix='/dashboards', tags=['dashboards'])
access = require_module_access('dashboards')
ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)
CATALOG = [
    dict(id='gmail', title='Supervisión de Gmail', module='dashboards', href='/accesos', description='Estado de los buzones, última sincronización e incidencias de Contacto con Clientes.'),
    dict(id='renewals', title='Renovaciones de cartera', module='renovaciones', href='/renovaciones', description='Semáforo de pendientes de envío de la cartera con atención directa.'),
    dict(id='pending', title='Pendientes', module='pendientes', href='/pendientes', description='Emisión, servicios y siniestros según el semáforo operativo.'),
    dict(id='audit_claims', title='Expedientes de siniestros', module='pendientes', href='/pendientes?source=siniestros', description='Integración documental de siniestros, incluidos los históricos.'),
    dict(id='audit_emissions', title='Expedientes de emisiones', module='pendientes', href='/pendientes?source=emision-servicios', description='Integración documental de Vida y GMM, incluidos los casos concluidos.'),
    dict(id='campaigns', title='Resultados de campañas', module='campanas', href='/campanas', description='Envíos registrados, incidencias y respuestas a encuestas.'),
    dict(id='renewal_agent', title='Agente renovador', module='renovaciones', href='/renovaciones', central=True, description='Avance y resultado de la última corrida registrada.'),
    dict(id='automations', title='Mails automáticos', module='mails_automaticos', href='/mails-automaticos', central=True, description='Programaciones habilitadas y pausadas.'),
    dict(id='finance', title='Finanzas', module='finanzas', href='/finanzas', description='Último periodo registrado por empresa y banco.'),
    dict(id='loads', title='Cargas de bases', module='carga_bases', href='/carga-bases', central=True, description='Procesamiento reciente e incidencias de importación.'),
]


def allowed(profile):
    return [dict(w) for w in CATALOG if (w['id']!='gmail' or contact_gmail.manages(profile)) and profile.can_read(w['module']) and (not w.get('central') or profile.is_central_admin) and (w['id']!='loads' or profile.can_operate('carga_bases'))]


def preferences(profile):
    catalog=allowed(profile); keys={w['id'] for w in catalog}
    with SessionLocal() as db:
        row=db.query(AgentAction).filter(AgentAction.action_type=='dashboard_layout', AgentAction.input_payload['actor'].as_string()==profile.username).order_by(AgentAction.created_at.desc(),AgentAction.id.desc()).first()
        selected=[k for k in (row.output_payload or {}).get('widgets',[]) if k in keys] if row else [w['id'] for w in catalog]
    return {'catalog':catalog, 'selected':selected, 'customized':row is not None}


class Layout(BaseModel):
    widgets: list[str] = Field(max_length=len(CATALOG))


@router.get('')
def get_dashboard(profile:AccessProfile=Depends(access)):
    return preferences(profile)


@router.put('/layout')
def save_layout(payload:Layout,profile:AccessProfile=Depends(access)):
    keys={w['id'] for w in allowed(profile)}
    if len(set(payload.widgets))!=len(payload.widgets): raise HTTPException(422,'No repitas indicadores')
    if any(k not in keys for k in payload.widgets): raise HTTPException(403,'Indicador fuera de tus permisos')
    # Personal preferences require dashboard read access, never module operation access.
    with SessionLocal() as db:
        db.add(AgentAction(agent_name='dashboard',action_type='dashboard_layout',status='completed',description='Personalización del tablero',input_payload={'actor':profile.username},output_payload={'widgets':payload.widgets}))
        db.commit()
    return preferences(profile)


def renewal_summary(profile):
    from services.polizas import scoped
    from services.renovaciones import metlife_gmm_agents
    from services.renewal_portfolio_report import build_report, window_start
    today=datetime.now(ZoneInfo('America/Mexico_City')).date()
    agents=metlife_gmm_agents()
    with SessionLocal() as db:
        ids=scoped(db,profile).with_entities(Policy.id)
        rows=db.query(Renewal).join(Policy,Renewal.original_policy_id==Policy.id).filter(Policy.id.in_(ids),Policy.insurer_id=='metlife',Policy.product_id=='prod_met_gmm',Renewal.renewal_deadline>=window_start(today),Renewal.renewal_deadline<=today+timedelta(days=45)).order_by(Renewal.updated_at).all()
        records=[]
        for row in rows:
            number=row.original_policy.policy_number; deadline=row.renewal_deadline.isoformat()
            agent=agents.get((number,deadline),agents.get((number,''),{}))
            records.append(dict(policy_number=number,deadline=deadline,agent_code=agent.get('AGENTE',''),status=row.status,renewal_status=row.insurer_response or ''))
    report=build_report(records,today)
    return dict(metrics=[dict(label='Pendientes de envío',value=report['count']),dict(label='Vencidas',value=report['overdue_count'])],semaphores=[dict(label='Días hasta fin de vigencia',counts=report['counts'])],note='MetLife GMM · cartera de envío directo al cliente dentro de tu alcance. Rojo: vencidas de los últimos 3 meses y 0–10 días; amarillo: 11–30; verde: 31–45. Excluye enviadas, renovadas y canceladas.',href=f"/renovaciones?startDate={report['window_start']}&endDate={report['window_end']}")


def pending_summary(profile):
    from services.pendientes import SOURCES, load_pending_source, _filter_source_for_profile, build_pending_report
    sources=[_filter_source_for_profile(load_pending_source(SOURCES[key]),profile) for key in ('emision-servicios','siniestros')]
    report=build_pending_report(*sources)
    semaphores=[]
    for section in report['sections']:
        for metric in section['metrics']:
            semaphores.append(dict(label=section['title']+' · '+metric['label'],counts=metric['counts']))
    return dict(semaphores=semaphores,note='Mismas reglas del informe: verde ≤5 días, amarillo 6–10 y rojo >10. Se excluyen casos cerrados según el tipo de trámite. Los casos sin días válidos no participan en el semáforo.')


def campaign_summary(profile):
    with SessionLocal() as db:
        campaigns=db.query(Campaign).order_by(Campaign.updated_at.desc()).all()
        grouped=db.query(CampaignDelivery.campaign_id,CampaignDelivery.status,func.count()).group_by(CampaignDelivery.campaign_id,CampaignDelivery.status).all()
        counts={}
        for campaign,status,count in grouped: counts.setdefault(campaign,Counter())[status]=count
        answers=dict(db.query(CampaignSurveyResponse.campaign_id,func.count()).filter(CampaignSurveyResponse.is_test.is_(False),CampaignSurveyResponse.submitted_at.isnot(None)).group_by(CampaignSurveyResponse.campaign_id).all())
        total=Counter()
        for counter in counts.values(): total.update(counter)
        def detail(c):
            count=counts.get(c.id,Counter())
            return dict(label=c.name,status=c.status,detail=f"{count['enviado']} envíos · {answers.get(c.id,0)} respuestas · {count['rebotado']} rebotes")
        return dict(metrics=[dict(label='Campañas',value=len(campaigns)),dict(label='Envíos registrados',value=total['enviado']),dict(label='Respuestas reales',value=sum(answers.values())),dict(label='Rebotes',value=total['rebotado']),dict(label='Pendientes de envío',value=total['pendiente']+total['enviando']),dict(label='Errores / entrega incierta',value=total['error']+total['entrega_incierta'])],items=[detail(c) for c in campaigns[:5]],note='Acumulado de todas las campañas; lista de las 5 actualizadas más recientemente. Envío registrado no confirma lectura. No se incluyen respuestas de prueba. Aperturas y conversiones aún no se registran.')


def renewal_agent_summary(profile):
    with SessionLocal() as db:
        r=db.query(PolicyDocumentRetrievalRun).filter(PolicyDocumentRetrievalRun.insurer_id=='metlife',PolicyDocumentRetrievalRun.product_branch=='GMM').order_by(PolicyDocumentRetrievalRun.started_at.desc()).first()
        if not r:return dict(metrics=[],note='No hay corridas registradas.')
        return dict(metrics=[dict(label='Planeadas',value=r.selected_count),dict(label='Procesadas',value=r.processed_count),dict(label='Completadas',value=r.succeeded_count),dict(label='Con incidencias',value=r.failed_count)],items=[dict(label='Última corrida',status=r.status,detail='Inicio: '+iso(r.started_at))],progress=dict(value=r.processed_count,total=r.selected_count),note='Estado registrado por el agente; no es una comprobación de que el proceso esté vivo. Una gestión completada puede ser envío o conciliación. Último cierre: '+(iso(r.completed_at) if r.completed_at else 'aún sin registrar')+'.')


def iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value and value.tzinfo is None else value.isoformat() if value else ''


def automation_summary(profile):
    from services.automatic_mails import all_automation_configs
    rows=all_automation_configs()
    days=['lunes','martes','miércoles','jueves','viernes','sábado','domingo']
    def schedule(r):
        cadence=r['cadence']; prefix= 'Cada día' if cadence=='daily' else ('Cada '+', '.join(days[n] for n in (r.get('days_of_week') or [r['day_of_week']])) if cadence=='weekly' else 'Día '+str(r['day_of_month'])+' de cada mes')
        return f"{prefix} · {r['hour']:02d}:{r['minute']:02d} · {r['timezone']}"
    return dict(metrics=[dict(label='Habilitadas',value=sum(bool(r['enabled']) for r in rows)),dict(label='Pausadas',value=sum(not r['enabled'] for r in rows))],items=[dict(label=r['name'],status='enabled' if r['enabled'] else 'paused',detail=schedule(r)) for r in rows],note='Estado de configuración de mails automáticos; habilitada no significa ejecutada ni entregada. El agente renovador muestra su ejecución en su propia tarjeta.')


def read_json(path):
    data=json.loads(path.read_text())
    if not isinstance(data,dict):raise ValueError('Formato de estado inválido')
    return data


def load_summary(profile):
    items=[]; failed=0; processing=0
    root=Path(os.getenv('BASE_LOAD_STAGING_DIR','') or ROOT/'.runtime/base-loads')
    if root.exists():
        for folder in sorted((p for p in root.iterdir() if p.is_dir()),key=lambda p:p.stat().st_mtime,reverse=True)[:20]:
            # Read persisted evidence only; no status endpoint that repairs/mutates jobs.
            if not (folder/'manifest.json').exists() and not (folder/'status.json').exists():continue
            manifest=read_json(folder/'manifest.json') if (folder/'manifest.json').exists() else {}
            state_path=next((folder/n for n in ('apply-state.json','apply-result.json','status.json') if (folder/n).exists()),None)
            state=read_json(state_path) if state_path else {}
            applied=(folder/'apply-result.json').exists()
            phase='Aplicación' if (folder/'apply-state.json').exists() or applied else 'Preparación'
            status='completed' if applied else state.get('status','preview')
            if status=='processing':
                pid=state.get('worker_pid')
                if not pid:status='unverified'
                else:
                    try:os.kill(int(pid),0)
                    except (ProcessLookupError,ValueError):status='interrupted'
                    except PermissionError:status='unverified'
            failed+=status in {'failed','interrupted'};processing+=status=='processing'
            items.append(dict(label={'renovaciones.metlife_gmm':'Cartera MetLife GMM','renovaciones.metlife_vida':'Cartera MetLife Vida'}.get(manifest.get('source_key'),'Carga de base'),status=status,detail=phase+' · '+datetime.fromtimestamp((state_path or folder/'manifest.json').stat().st_mtime,timezone.utc).isoformat()))
    with SessionLocal() as db:
        runs=db.query(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(5).all()
        ingestion=[dict(label=r.parser_name,status=r.status,detail=f'{r.rows_read} leídas · {r.rows_imported} nuevas · {r.rows_updated} actualizadas · {r.rows_failed} fallidas') for r in runs]
    return dict(metrics=[dict(label='Cargas recientes',value=len(items)),dict(label='En procesamiento',value=processing),dict(label='Con incidencias',value=failed)],items=items[:5]+ingestion,note='Hasta 20 cargas conservadas en el servidor (se muestran 5) y las 5 últimas ingestiones del CRM, como etapas separadas. Los estados son la última evidencia registrada; una vista previa no equivale a una base aplicada.')


def finance_summary(profile):
    from services.finanzas import statement_sources

    with SessionLocal() as db:
        sources = statement_sources(db)
    for source in sources:
        source.pop("error", None)
    return {"statements": sources}


def audit_summary(profile, source):
    from services import expediente_api, expediente_audit as audit, pendientes
    snapshot = audit.load(audit.ROOT / 'latest.json')
    if not snapshot:
        raise ValueError('Sin corte de auditoría')
    rows = pendientes.scope_pending_rows(pendientes.load_pending_source(pendientes.SOURCES[source])['rows'],profile)
    records = expediente_api.view(rows,snapshot,source=source)
    counts = Counter(record['result']['state'] for record in records)
    at = snapshot.get('claims_at',snapshot['at']) if source == 'siniestros' else snapshot['at']
    return dict(audit=dict(counts=dict(counts),total=len(records),at=at),
                note='Sin verificar indica que falta confirmar la carpeta o su lectura.')


BUILDERS={'gmail':lambda profile:dict(accounts=contact_gmail.supervision(profile)),'audit_claims':lambda profile:audit_summary(profile,'siniestros'),
          'audit_emissions':lambda profile:audit_summary(profile,'emision-servicios'),
          'finance':finance_summary,'renewals':renewal_summary,'pending':pending_summary,'campaigns':campaign_summary,'renewal_agent':renewal_agent_summary,'automations':automation_summary,'loads':load_summary}


@router.get('/widgets/{widget_id}')
def get_widget(widget_id:str,profile:AccessProfile=Depends(access)):
    if widget_id not in {w['id'] for w in allowed(profile)}: raise HTTPException(403,'Indicador no disponible para tu usuario')
    try:
        result=BUILDERS[widget_id](profile)
        return {**result,'updated_at':datetime.now(timezone.utc).isoformat(),'state':'ready'}
    except Exception:
        log.exception('Dashboard widget failed: %s',widget_id)
        # Never present a source failure as a zero or expose internal exceptions.
        return {'state':'error','message':'No se pudo consultar esta fuente. Reintenta o abre el módulo.','updated_at':datetime.now(timezone.utc).isoformat()}

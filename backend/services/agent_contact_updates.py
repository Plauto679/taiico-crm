"""Explicit, idempotent application of reviewed contact-survey responses."""
import hashlib
from fastapi import HTTPException
from database import AgentAction, Campaign, CampaignDelivery, CampaignSurveyResponse, SessionLocal
from services import agentes
from services.agent_communications import agent_key
from services.campaign_surveys import validate_answers

ACTION='agent_contact_survey_applied'

def recipient_key(agent):
    identity=str(agent.get('rfc') or agent.get('clave_definitiva') or agent.get('clave_arranque') or f"row:{agent['row_number']}").strip().upper()
    return 'agent:'+hashlib.sha256(identity.encode()).hexdigest()


def resolve_agent(response,delivery,directory):
    matches=[a for a in directory['agents'] if recipient_key(a)==response.recipient_key]
    if len(matches)!=1:raise ValueError('La respuesta no corresponde a un único agente actual')
    agent=matches[0]
    if agent['promotoria'].strip().upper()!='TAIICO':raise ValueError('Agente fuera de la campaña TAIICO')
    if not delivery or not delivery.rfc or agent['rfc']!=delivery.rfc:raise ValueError('El RFC no coincide con la invitación original')
    return agent


def apply_response(response_id,profile):
    if not profile.can_operate('agentes') or not profile.can_operate('campanas'):
        raise HTTPException(403,'Se requiere operación de Agentes y Campañas')
    with SessionLocal() as db:
        response=db.get(CampaignSurveyResponse,response_id)
        if not response or response.is_test or not response.submitted_at:raise ValueError('Respuesta real no disponible')
        campaign=db.get(Campaign,response.campaign_id)
        if not campaign or response.questionnaire.get('version')!='agent-contact-v1':raise ValueError('No es la encuesta de datos de contacto')
        answers=validate_answers(response.questionnaire,response.answers)
        key=hashlib.sha256(response.id.encode()).hexdigest()
        prior=db.query(AgentAction).filter(AgentAction.action_type==ACTION,AgentAction.input_payload['response_hash'].as_string()==key).first()
        if prior:return {'status':'already_applied','name':response.recipient_name}
        delivery=db.query(CampaignDelivery).filter_by(campaign_id=response.campaign_id,recipient_key=response.recipient_key).one_or_none()
        directory=agentes.load_agents_directory(can_operate=True)
        agent=resolve_agent(response,delivery,directory)
        latest=db.query(AgentAction).filter(AgentAction.action_type==ACTION,AgentAction.input_payload['agent_key'].as_string()==agent_key(agent)).order_by(AgentAction.created_at.desc()).first()
        submitted=response.submitted_at.isoformat()
        if latest and (latest.output_payload or {}).get('submitted_at','')>submitted:
            return {'status':'newer_response_already_applied','name':agent['nombre']}
        before=agent['telefono_particular']
        phone=answers['phone']
        if before!=phone:
            fields={field:agent.get(field) for field in agentes.AgentFields.model_fields}
            for field in ('inicio_vigencia_cedula','fin_vigencia_cedula'):
                fields[field]=fields[field] or None
            fields['telefono_particular']=phone
            payload=agentes.UpdateAgentPayload(**fields,version=directory['version'],fingerprint=agent['fingerprint'])
            updated=agentes.update_agent(agent['row_number'],payload,profile)
            confirmed=next(a for a in updated['agents'] if a['row_number']==agent['row_number'])
            if confirmed['telefono_particular']!=phone:raise RuntimeError('No se pudo verificar el teléfono actualizado')
        # Never touch AgentCommunicationPreference.enabled. Opt-in here is WhatsApp only.
        db.add(AgentAction(agent_name='contact_survey',action_type=ACTION,status='completed',description='Datos de contacto aplicados desde respuesta del agente',input_payload={'actor':profile.username,'campaign_id':campaign.id,'response_hash':key,'agent_key':agent_key(agent),'before_phone':before},output_payload={'phone':phone,'has_whatsapp':answers['has_whatsapp']=='Sí','whatsapp_consent':answers['whatsapp_consent']=='Sí','submitted_at':submitted}))
        db.commit()
        return {'status':'applied','name':agent['nombre'],'phone_changed':before!=phone}

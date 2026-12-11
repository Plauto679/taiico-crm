from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database import Base, Campaign, CampaignDelivery, AgentCommunicationPreference
from services import agent_communications as c
from services import campanas
from services.renovaciones import send_email_smtp

@pytest.fixture
def store(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'prefs.db'));Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine);monkeypatch.setattr(c,'SessionLocal',factory)
    yield factory
    engine.dispose()

AGENT={'rfc':'RFC1','nombre':'Agente Uno','correo_personal':'agent@example.com'}

def test_preference_survives_directory_reload_and_reactivation(store):
    c.set_preference(AGENT,False,'admin')
    assert c.apply_preferences({'agents':[dict(AGENT,row_number=500)]})['agents'][0]['recibir_comunicaciones'] is False
    assert c.filter_recipients(['Agente <AGENT@example.com>','other@example.com'])==['other@example.com']
    c.set_preference(AGENT,True,'admin')
    assert c.filter_recipients(['agent@example.com'])==['agent@example.com']
    with store() as db:assert len(db.get(AgentCommunicationPreference,c.agent_key(AGENT)).history)==2

def test_changed_email_retains_opt_out(store):
    c.set_preference(AGENT,False,'admin');c.sync_identity(AGENT,{**AGENT,'correo_personal':'new@example.com'})
    assert c.filter_recipients(['agent@example.com','new@example.com'])==[]

def test_opt_out_cancels_queued_not_historical_deliveries(store):
    with store() as db:
        db.add(Campaign(id='c',name='Test',subject='Test',body='Test',created_by='admin'))
        for i,status in enumerate(['pendiente','enviando','enviado']):
            db.add(CampaignDelivery(id=str(i),campaign_id='c',recipient_key=str(i),client_name='Test',email='agent@example.com',status=status))
        db.commit()
    c.set_preference(AGENT,False,'admin')
    with store() as db:
        assert db.get(CampaignDelivery,'0').status=='excluido_comunicaciones'
        assert db.get(CampaignDelivery,'1').status=='excluido_comunicaciones'
        assert db.get(CampaignDelivery,'2').status=='enviado'

def test_mail_is_blocked_before_smtp_and_security_mail_can_be_requested(store):
    c.set_preference(AGENT,False,'admin')
    with patch('services.renovaciones.smtplib.SMTP') as smtp:
        settings={'host':'smtp.test','user':'test','password':'test','sender':'test@example.com'}
        with pytest.raises(c.CommunicationOptOutError):send_email_smtp('Reminder','Body',['agent@example.com'],settings=settings)
        smtp.assert_not_called()
        send_email_smtp('Reset','Body',['agent@example.com'],settings=settings,respect_agent_preferences=False)
        assert smtp.called

def test_prepared_campaign_rechecks_before_delivery(store,monkeypatch):
    monkeypatch.setattr(campanas,'SessionLocal',store)
    monkeypatch.setattr(campanas,'smtp_settings_for',lambda _: {'host':'smtp.test','user':'test','password':'test','sender':'test@example.com'})
    c.set_preference(AGENT,False,'admin')
    with store() as db:
        db.add(Campaign(id='c',name='Test',subject='Test',body='Test',created_by='admin'))
        db.add(CampaignDelivery(id='d',campaign_id='c',recipient_key='x',client_name='Test',email='agent@example.com',status='enviando'))
        db.commit()
    with patch('services.renovaciones.smtplib.SMTP') as smtp:
        campanas.process_campaign_batch('c',['d'],'admin');smtp.assert_not_called()
    with store() as db:assert db.get(CampaignDelivery,'d').status=='excluido_comunicaciones'


def test_whatsapp_optin_never_reenables_global_communications(store):
    from database import AgentAction
    agent={**AGENT,'telefono_particular':'+525512345678'}
    c.set_preference(agent,False,'admin')
    with store() as db:
        db.add(AgentAction(agent_name='test',action_type='agent_contact_survey_applied',status='completed',input_payload={'agent_key':c.agent_key(agent)},output_payload={'phone':'+525512345678','has_whatsapp':True,'whatsapp_consent':True,'submitted_at':'2026-11-08T12:00:00'}));db.commit()
    result=c.apply_preferences({'agents':[dict(agent)]})['agents'][0]
    assert result['consentimiento_whatsapp'] is True
    assert result['recibir_comunicaciones'] is False
    assert result['whatsapp_habilitado'] is False
    changed=c.apply_preferences({'agents':[{**agent,'telefono_particular':'+525500000000'}]})['agents'][0]
    assert changed['consentimiento_whatsapp'] is None
    assert changed['whatsapp_habilitado'] is False


def test_contact_survey_matching_never_uses_names(store):
    from services.agent_contact_updates import resolve_agent,recipient_key
    from types import SimpleNamespace
    agent={**AGENT,'promotoria':'TAIICO','row_number':3}
    response=SimpleNamespace(recipient_key=recipient_key(agent))
    delivery=SimpleNamespace(rfc=agent['rfc'])
    assert resolve_agent(response,delivery,{'agents':[agent]}) is agent
    with pytest.raises(ValueError):resolve_agent(response,delivery,{'agents':[agent,dict(agent)]})
    with pytest.raises(ValueError):resolve_agent(response,SimpleNamespace(rfc='OTHER'),{'agents':[agent]})


def test_contact_application_is_idempotent_and_excludes_internal_tests(store,monkeypatch):
    from services import agent_contact_updates as updates
    from services.campaign_surveys import CONTACT_SURVEY
    from services.auth import AccessProfile,PROMOTORIAS
    from database import CampaignSurveyResponse,AgentAction
    from datetime import datetime
    monkeypatch.setattr(updates,'SessionLocal',store)
    agent={**AGENT,'row_number':3,'fingerprint':'f'*64,'promotoria':'TAIICO','nombres':'Test','apellido_paterno':'One','apellido_materno':'','clave_arranque':'','clave_definitiva':'','telefono_particular':'','inicio_vigencia_cedula':'','fin_vigencia_cedula':'','clasificacion_comercial':'','estatus_met':''}
    key=updates.recipient_key(agent)
    with store() as db:
        db.add(Campaign(id='c',name='Contact',subject='Test',body='Test',created_by='admin'));db.flush()
        db.add(CampaignDelivery(campaign_id='c',recipient_key=key,client_name='Test',rfc=agent['rfc'],status='enviado'))
        for token,test in [('real',False),('test',True)]:
            db.add(CampaignSurveyResponse(id=token,campaign_id='c',recipient_key=token if test else key,recipient_name='Test',is_test=test,questionnaire=CONTACT_SURVEY,answers={'phone':'+525512345678','has_whatsapp':'Sí','whatsapp_consent':'Sí'},expires_at=datetime(2027,1,1),submitted_at=datetime(2026,11,8)))
        db.commit()
    monkeypatch.setattr(updates.agentes,'load_agents_directory',lambda **kw:{'agents':[agent],'version':'v'*64})
    profile=AccessProfile('admin','admin',tuple(PROMOTORIAS),'',(),{'agentes':'operacion','campanas':'operacion'})
    with patch.object(updates.agentes,'update_agent',return_value={'agents':[{**agent,'telefono_particular':'+525512345678'}]}) as save:
        assert updates.apply_response('real',profile)['status']=='applied'
        assert updates.apply_response('real',profile)['status']=='already_applied'
        save.assert_called_once()
        with pytest.raises(ValueError):updates.apply_response('test',profile)
    with store() as db:assert db.query(AgentAction).filter_by(action_type=updates.ACTION).count()==1

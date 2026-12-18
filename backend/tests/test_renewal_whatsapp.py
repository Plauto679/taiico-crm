import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import AgentAction
from services import renewal_whatsapp as wa

TASK = SimpleNamespace(id="p",policy_number="11223344",renewal_deadline=date(2027,1,10))
MAIL = ["sample@example.org"]
DEST = "525500001234"


@pytest.fixture
def channel(monkeypatch):
    engine = create_engine("sqlite://")
    AgentAction.__table__.create(engine)
    monkeypatch.setattr(wa,"SessionLocal",sessionmaker(bind=engine))
    for key,val in dict(CONTACT_ENABLED="true",RENEWALS_ENABLED="true",CONTACT_WABA_ID="123",
                        CONTACT_PHONE_ID="456",CONTACT_ACCESS_TOKEN="dummy",API_VERSION="v22.0").items():
        monkeypatch.setenv("WHATSAPP_"+key,val)
    monkeypatch.setattr(wa,"resolve_number",lambda *a:DEST)
    monkeypatch.setattr(wa,"template_status",lambda:"APPROVED")
    post=MagicMock()
    post.return_value.status_code=200
    post.return_value.json.return_value={"messages":[{"id":"wamid.demo"}]}
    monkeypatch.setattr(wa.httpx,"post",post)
    return post


def test_template_payload_minimizes_data_and_deduplicates(channel):
    assert wa.notify(TASK,"agent","44",MAIL)["status"]=="accepted"
    assert wa.notify(TASK,"agent","44",MAIL)["reason"]=="already_attempted"
    assert channel.call_count==1
    body=channel.call_args.kwargs["json"]
    assert body["to"]==DEST
    assert body["template"]["components"][0]["parameters"]==[{"type":"text","text":"3344"}]
    assert "11223344" not in str(body) and MAIL[0] not in str(body)
    with wa.SessionLocal() as db:
        assert wa.receipt(db,dict(id="wamid.demo",status="delivered",recipient_id=DEST))
        assert db.get(AgentAction,wa.action_id("receipt","wamid.demo")).status=="delivered"


def test_timeout_does_not_cause_second_attempt(channel):
    channel.side_effect=TimeoutError()
    assert wa.notify(TASK,"client","16200",MAIL)["status"]=="uncertain"
    assert wa.notify(TASK,"client","16200",MAIL)["status"]=="skipped"
    assert channel.call_count==1


def test_unapproved_consent_and_internal_routes(channel,monkeypatch):
    assert wa.notify(TASK,"internal_missing_client_email","16200",MAIL)["status"]=="skipped"
    monkeypatch.setattr(wa,"template_status",lambda:"PENDING")
    assert wa.notify(TASK,"agent","44",MAIL)["reason"]=="template_pending"
    monkeypatch.setattr(wa,"resolve_number",lambda *a:"")
    assert wa.notify(TASK,"client","16200",MAIL)["reason"]=="no_verified_consent"
    channel.assert_not_called()


def test_stop_blocks_future_notice(channel):
    with wa.SessionLocal() as db:
        wa.opt_out(db,{"from":DEST,"type":"text","text":{"body":"BAJA"}})
    assert wa.notify(TASK,"client","16200",MAIL)["reason"]=="opt_out"
    channel.assert_not_called()


def test_consent_bound_to_client_and_number():
    client=SimpleNamespace(id="client1",phone="+525500001234",metadata_json={})
    assert not wa.client_consent(client)
    wa.set_consent(client,True,"operator")
    assert wa.client_consent(client)
    client.phone="+525500001235"
    assert not wa.client_consent(client)
    client.phone="5500001234"
    client.id="other"
    assert not wa.client_consent(client)


def test_agent_matching_has_no_client_fallback(monkeypatch):
    from services import agentes,agent_communications
    monkeypatch.setattr(agent_communications,"blocked_emails",set)
    row=dict(clave_definitiva="44",clave_arranque="",promotoria="TAIICO",
             correo_personal=MAIL[0],telefono_particular=DEST,whatsapp_habilitado=True)
    monkeypatch.setattr(agentes,"load_agents_directory",lambda:{"agents":[row]})
    assert wa.resolve_number(TASK,"agent","44",MAIL[0])==DEST
    assert not wa.resolve_number(TASK,"agent","44","wrong@example.org")
    row["whatsapp_habilitado"]=False
    assert not wa.resolve_number(TASK,"agent","44",MAIL[0])

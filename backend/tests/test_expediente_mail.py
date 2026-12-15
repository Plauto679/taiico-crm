from datetime import datetime
import smtplib
from unittest.mock import Mock

import pytest
from services import expediente_mail as mail
from services.auth import AccessProfile, PROMOTORIAS

A = mail.CONSOLIDATED
J = mail.audit.OWNER_ALIASES['jp']
D = mail.audit.OWNER_ALIASES['dayana']


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(mail.audit,'ROOT',tmp_path)
    monkeypatch.setattr(mail.audit,'run',lambda **kw:pytest.fail('No live audit in tests'))
    monkeypatch.setenv('AUTOMATIC_MAILS_CONFIG_FILE',str(tmp_path/'test-automatic.json'))
    monkeypatch.setattr(mail,'smtp_settings_for',lambda _:dict(sender=A))
    def forbidden(*args,**kwargs):
        pytest.fail('External call in mail test')
    for key in ('send_email_smtp','build_plan','directory'):
        monkeypatch.setattr(mail,key,forbidden)
    monkeypatch.setattr(smtplib,'SMTP',forbidden)
    monkeypatch.setattr(smtplib,'SMTP_SSL',forbidden)


def sample():
    rows=[]
    records=[]
    for index,owner in enumerate(['jp',J,'Dayana',D,'sin asignar','x@unknown.test',A,D]):
        row=dict(source_row=index,folder_id=str(index),summary={'Contratante':f'<Cliente {index}>',
            'Tipo de Trámite':'Emisión','Solicitud de':'EMISION PERSONA FISICA',
            'Promotoria':'TAIICO','Responsable':owner})
        rows.append(row)
        records.append(dict(owner=owner,client=row['summary']['Contratante'],policy='',key=mail.audit.identity(row),
            result=dict(state='complete' if index==7 else 'review',missing=['Cotización'],issues=[],detected=[])))
    profiles={email:AccessProfile(email,'admin',tuple(PROMOTORIAS),'',(),{'pendientes':'lectura'}) for email in (A,J,D)}
    stamp='2026-12-21T08:01:00-06:00'
    return dict(at=stamp,started=stamp,records=records),rows,profiles


def test_alias_and_privacy():
    report,rows,profiles=sample()
    batches=mail.plan(report,rows,profiles,set())
    assert {k:len(v) for k,v in batches.items()}=={A:7,J:2,D:2}
    message=mail.render(batches[J],report['at'],False)
    assert '<Cliente 0>' in message['body'] and '<Cliente 2>' not in message['body']
    assert '&lt;Cliente 0&gt;' in message['html_body']
    assert '<Cliente 0>' not in message['html_body']
    assert D not in message['html_body']
    assert len([r for r in batches[A] if r['reason']])==2


def test_access_changes_and_blocked_accounts():
    report,rows,profiles=sample()
    profiles[J]=AccessProfile(J,'admin',('OTHER',),'',(),{'pendientes':'lectura'})
    assert list(mail.plan(report,rows,profiles,{D}))==[A]
    assert list(mail.plan(report,[],profiles,set()))==[A]
    del profiles[A]
    with pytest.raises(PermissionError):
        mail.plan(report,rows,profiles,set())


def test_schedule_is_not_retroactive_and_is_idempotent(tmp_path,monkeypatch):
    report,rows,profiles=sample()
    monkeypatch.setattr(mail,'build_plan',lambda r:mail.plan(r,rows,profiles,set()))
    transport=Mock()
    monkeypatch.setattr(mail,'send_email_smtp',transport)
    for day in [14,21,22]:
        data={**report,'started':f'2026-12-{day}T08:01:00-06:00'}
        mail.audit.write(tmp_path/'weekly'/f'2026-12-{day}.json',data)
    def tick(day,hour):
        mail.dispatch('2026-12-21',datetime(2026,12,day,hour,tzinfo=mail.audit.ZONE))
    tick(14,16)
    tick(21,7)
    tick(22,9)
    transport.assert_not_called()
    tick(21,8)
    tick(21,9)
    assert [c.kwargs['recipients'] for c in transport.call_args_list]==[[J],[D],[A]]
    assert all(c.kwargs['cc_recipients']==[] for c in transport.call_args_list)


def test_uncertain_delivery_not_repeated_and_rejected_retried(tmp_path,monkeypatch):
    report,rows,profiles=sample()
    monkeypatch.setattr(mail,'build_plan',lambda r:mail.plan(r,rows,profiles,set()))
    transport=Mock(side_effect=[TimeoutError(),smtplib.SMTPConnectError(421,'try later'),None,None])
    for _ in range(3):
        mail.send_week(report,tmp_path/'state.json',transport)
    assert [c.kwargs['recipients'] for c in transport.call_args_list]==[[J],[D],[A],[D]]
    assert 'Verificar entrega individual' in transport.call_args_list[2].kwargs['body']


def test_separate_automations_and_protected_recipients(tmp_path,monkeypatch):
    from services import automatic_mails as config
    report,rows,profiles=sample()
    monkeypatch.setattr(mail,'build_plan',lambda r:mail.plan(r,rows,profiles,set()))
    transport=Mock()
    monkeypatch.setattr(mail,'send_email_smtp',transport)
    mail.audit.write(tmp_path/'weekly/2026-12-21.json',report)
    key='audit_consolidated'
    update=config.AutomaticMailUpdate(**config.automation_config(key))
    update.enabled=False
    config.save_automation_config(key,update)
    now=datetime(2026,12,21,8,15,tzinfo=mail.audit.ZONE)
    mail.dispatch('2026-12-21',now)
    assert [c.kwargs['recipients'] for c in transport.call_args_list]==[[J],[D]]
    update.enabled=True
    update.hour=10
    config.save_automation_config(key,update)
    mail.dispatch('2026-12-21',now)
    assert transport.call_count==2
    mail.audit.write(tmp_path/'latest.json',{**report,'started':now.replace(hour=10).isoformat()})
    mail.dispatch('2026-12-21',now.replace(hour=10))
    mail.dispatch('2026-12-21',now.replace(hour=11))
    assert [c.kwargs['recipients'] for c in transport.call_args_list]==[[J],[D],[A]]
    update.cc_recipients=['other@example.org']
    with pytest.raises(ValueError):
        config.save_automation_config(key,update)


def test_owner_status_links_and_totals():
    from html import unescape
    from urllib.parse import urlparse,parse_qs
    import re
    report,rows,profiles=sample()
    report['records'][-1]['source']='siniestros'
    batches=mail.plan(report,rows,profiles,set(),include_complete=True)
    assert len(batches[D])==3
    for address,items in batches.items():
        msg=mail.render(items,report['at'],address==A)
        links=[parse_qs(urlparse(unescape(u)).query) for u in re.findall(r'href="([^"]+)"',msg['html_body']) if 'audit=' in u]
        assert {q['audit'][0] for q in links}==set(mail.LABELS)
        assert {q['responsable'][0] for q in links}=={i['owner'] for i in items}
        assert all(q['source'][0] in ('siniestros','emision-servicios') for q in links)
        assert all(str(r['client']) not in msg['body'] for r in items if r['result']['state']=='complete')
    assert '2 por atender' in mail.render(batches[D],report['at'],False)['subject']


@pytest.mark.parametrize('cadence,days,month,expected',[
    ('weekly',[0,2,4],None,[21,23,25]),
    ('monthly',None,23,[23]),
    ('daily',None,None,list(range(21,28))),
])
def test_real_scheduler_per_date(tmp_path,monkeypatch,cadence,days,month,expected):
    from services import automatic_mails as config
    report,rows,profiles=sample()
    monkeypatch.setattr(mail,'build_plan',lambda r:mail.plan(r,rows,profiles,set()))
    transport=Mock()
    monkeypatch.setattr(mail,'send_email_smtp',transport)
    for key in mail.AUDIT_MODES:
        values=dict(config.automation_config(key),cadence=cadence,days_of_week=days,
                    day_of_week=None,day_of_month=month,hour=6,minute=45)
        config.save_automation_config(key,config.AutomaticMailUpdate(**values))
    refresh=[]
    for day in range(21,28):
        now=datetime(2026,12,day,6,45,tzinfo=mail.audit.ZONE)
        def update(force=False):
            assert force
            refresh.append(day)
            mail.audit.write(tmp_path/'latest.json',dict(report,at=now.isoformat(),started=now.isoformat()))
        monkeypatch.setattr(mail.audit,'run',update)
        for minute in [44,45,55]:
            mail.dispatch('2026-12-21',now.replace(minute=minute))
    assert refresh==expected
    assert transport.call_count==3*len(expected)


@pytest.mark.parametrize('days',[[],[7],[-1]])
def test_reject_invalid_days(days):
    from services import automatic_mails as config
    args=dict(config.automation_config('audit_individual'),days_of_week=days)
    with pytest.raises(ValueError):
        config.save_automation_config('audit_individual',config.AutomaticMailUpdate(**args))

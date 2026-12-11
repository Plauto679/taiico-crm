from datetime import date
from services.sura_renewal_report import build_report, report_html, report_csv


def policy(id, start='2026-11-30', end='2027-11-30', **kw):
    return dict(id=id,policy_key=id,start_date=start,end_date=end,contractors=['Cliente <prueba>'],
                statuses=['Pendiente de envío'],pending_reason='Falta correo del cliente',agent_codes=['007531'],valid_dates=True,**kw)


def test_new_term_uses_start_and_sent_and_cancelled_are_not_pending():
    pending=policy('pending')
    sent=policy('sent',start='2026-06-02',end='2027-06-02',sent_at='2026-11-27T09:25:00+00:00',sent_to=['test@example.com'])
    cancelled=policy('cancel');cancelled['statuses']=['Cancelada']
    base=policy('base',start='2025-12-10',end='2026-12-10')
    other=policy('other');other['agent_codes']=['999']
    report=build_report([pending,sent,cancelled,base,other],{'pending','sent','cancel','other'},date(2026,11,29))
    assert report['count']==2
    assert [r['deadline'] for r in report['policies']]==['2026-11-30','2026-12-10']
    assert report['counts']=={'rojo':1,'amarillo':1,'verde':0}
    assert len(report['sent'])==1
    assert report['cancelled_count']==1
    assert '&lt;prueba&gt;' in report_html(report)
    assert 'Falta correo del cliente' in report_csv(report).decode('utf-8-sig')


def test_report_deduplicates_scheduled_delivery(monkeypatch,tmp_path):
    from jobs import send_renewal_portfolio_report as job
    from services import sura_renewal_report as svc
    from services.automatic_mails import default_automations
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from unittest.mock import Mock
    monkeypatch.setattr(job,'REPOSITORY_ROOT',tmp_path)
    monkeypatch.setattr(job,'automation_config',lambda _:default_automations()['renewal_sura_weekly'])
    monkeypatch.setattr(job,'local_now_for',lambda _:datetime(2026,11,30,12,tzinfo=ZoneInfo('America/Mexico_City')))
    monkeypatch.setattr(svc,'load_report',lambda today:build_report([],set(),today))
    sender=Mock();monkeypatch.setattr(svc,'deliver_report',sender)
    job.run(sura=True,dry_run=True);sender.assert_not_called()
    job.run(sura=True);job.run(sura=True)
    assert sender.call_count==1
    assert (tmp_path/'.runtime/renewal-sura-reports/state.json').exists()

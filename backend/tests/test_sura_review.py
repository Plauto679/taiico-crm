from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import patch, MagicMock
from services.sura_renewal_review import compare, csv_bytes


def test_comparison_preserves_discrepant_dates():
    entry = dict(key='19-420-598', contractor='CARMEN RUIZ', start=date(2027, 1, 22), end=date(2028, 1, 22))
    policy = NS(policy_number='598', metadata_json={}, client=NS(rfc='ABC010101ABC', full_name='RUIZ CARMEN'),
                effective_start_date=date(2025, 11, 22), effective_end_date=date(2026, 11, 22))
    with patch('services.sura_renewal_review.PdfReader', return_value=NS(pages=[object()])), patch('services.sura_renewal_review.verify_pdf'):
        rows = compare(entry,b'%PDF-sample',[policy],'sample.pdf')
    assert rows[0]['resultado'] == 'Vigencia discrepante'
    assert rows[0]['dias_diferencia'] == 61
    assert policy.effective_end_date == date(2026, 11, 22)


def test_identity_failure_never_marks_correspondence():
    entry = dict(key='19-420-598', contractor='Cliente', start=date(2027, 1, 22), end=date(2028, 1, 22))
    policy = NS(policy_number='598', metadata_json={}, client=NS(rfc='ABC010101ABC', full_name='Cliente'),
                effective_start_date=date(2026, 1, 22), effective_end_date=entry['start'])
    with patch('services.sura_renewal_review.PdfReader', return_value=NS(pages=[object()])), patch('services.sura_renewal_review.verify_pdf', side_effect=ValueError('RFC diferente')):
        assert compare(entry,b'%PDF-sample',[policy],'x.pdf')[0]['resultado'] == 'Identidad pendiente'
    assert b"'=formula" in csv_bytes([{'contratante_sura':'=formula'}])


def test_gilberto_cc_is_added_once():
    from jobs.run_sura_renewal_agent import sura_cc
    with patch('jobs.run_sura_renewal_agent.renewal_email_cc_recipients', return_value=['gilberto.gonzalez@taiico.com','alberto.alfaro@taiico.com']):
        assert sura_cc(['cliente@example.com']).count('gilberto.gonzalez@taiico.com') == 1
        assert 'gilberto.gonzalez@taiico.com' not in sura_cc(['gilberto.gonzalez@taiico.com'])


def test_review_runner_only_uses_internal_recipients(tmp_path):
    from jobs import run_sura_review as job
    from jobs.run_sura_renewal_agent import save
    now = __import__('datetime').datetime(2026,11,26,7)
    entry = dict(key='19-420-598', contractor='Cliente', start=date(2027,1,22), end=date(2028,1,22),agent='007531')
    db=MagicMock();portal=MagicMock();adapter=MagicMock()
    adapter.entries.return_value=iter([entry]);adapter.download.return_value=b'%PDF-test'
    with patch.object(job,'SessionLocal',return_value=db), patch.object(job,'portal',return_value=portal), \
         patch.object(job,'SuraPortal',return_value=adapter), patch.object(job,'load_selectors',return_value={}), \
         patch.object(job,'automation_config',return_value={'recipients':['alberto.alfaro@taiico.com']}), \
         patch.object(job,'renewal_smtp_settings',return_value={}), \
         patch.object(job,'compare',return_value=[{'resultado':'Vigencia discrepante','poliza_sura':entry['key']}]), \
         patch.object(job,'send_email_smtp') as smtp:
        assert job.run_review(now=now,root=tmp_path,save=save)==0
        assert smtp.call_count == 2
        for call in smtp.call_args_list:
            assert call.kwargs['recipients']==['alberto.alfaro@taiico.com']
            assert call.kwargs['cc_recipients']==['gilberto.gonzalez@taiico.com']
        db.__enter__.return_value.commit.assert_not_called()
        assert not (tmp_path/'deliveries.json').exists()
        assert job.run_review(now=now,root=tmp_path,save=save)==0
        assert smtp.call_count==2

from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from services.sura_renewals import shift_months, full_key, taiico_agent, delivery_target, match_policy, verify_pdf


def test_calendar_window_clamps_and_crosses_year():
    assert shift_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert shift_months(date(2026, 1, 31), -6) == date(2025, 7, 31)
    assert shift_months(date(2023, 8, 31), 6) == date(2024, 2, 29)


def test_identity_requires_all_three_parts():
    assert full_key('019-420-600000598') == '19-420-600000598'
    with pytest.raises(ValueError): full_key('600000598')
    assert taiico_agent('007531')
    assert not taiico_agent('007532')


@pytest.mark.parametrize('name', ['PAMELA ASMARA ALFARO MENDOZA', 'VERÓNICA YUNUEN ALFARO MENDOZA', 'ALBERTO ALFARO MENDOZA'])
def test_internal_prospectors_send_only_to_client(name):
    assert delivery_target('cliente@example.com', [{'name': name, 'email': 'internal@example.com'}]) == ('client', ['cliente@example.com'])


def test_no_prospector_and_external_routing():
    assert delivery_target('c@example.com', []) == ('client', ['c@example.com'])
    assert delivery_target('c@example.com', [{'name': 'Otro', 'email': 'p@example.com'}]) == ('prospector', ['p@example.com'])
    with pytest.raises(ValueError): delivery_target('c@example.com', [], legacy_prospector='Otro')
    with pytest.raises(ValueError): delivery_target('', [])
    with pytest.raises(ValueError): delivery_target('c@example.com', [{'name': 'Otro', 'email': ''}])
    with pytest.raises(ValueError): delivery_target('c@example.com', [{'name': 'Pamela Alfaro', 'email': 'a@b.co'}, {'name': 'Otro', 'email': 'b@b.co'}])


def policy(**kwargs):
    values = dict(policy_number='598', metadata_json={}, effective_end_date=date(2027, 1, 22), status='in_force', client=NS(status='active'))
    values.update(kwargs)
    return NS(**values)


def test_match_requires_unique_number_and_renewal_date():
    entry = {'key': '19-420-598', 'start': date(2027, 1, 22)}
    p = policy()
    assert match_policy([p], entry) == p
    with pytest.raises(ValueError): match_policy([p, policy()], entry)
    with pytest.raises(ValueError): match_policy([policy(effective_end_date=date(2026, 1, 22))], entry)
    with pytest.raises(ValueError): match_policy([policy(metadata_json={'sura_full_policy_number': '20-420-598'})], entry)


def test_pdf_checks_rfc_full_key_and_period():
    text = 'Oficina 19 Ramo 420 Póliza No. 598 RFC ABC010101ABC Vigencia 22/01/2027 al 22/01/2028'
    with patch('pypdf.PdfReader', return_value=NS(pages=[NS(extract_text=lambda **kwargs: text)])):
        assert verify_pdf(b'%PDF-test', '19-420-598', 'ABC010101ABC', date(2027, 1, 22), date(2028, 1, 22))
        for key, rfc, end in [('20-420-598', 'ABC010101ABC', date(2028, 1, 22)), ('19-420-598', 'ZZZ010101ABC', date(2028, 1, 22)), ('19-420-598', 'ABC010101ABC', date(2028, 1, 23))]:
            with pytest.raises(ValueError): verify_pdf(b'%PDF-test', key, rfc, date(2027, 1, 22), end)


def test_sent_and_uncertain_claims_never_send_again(tmp_path):
    from jobs.run_sura_renewal_agent import process
    entry = {'key': '19-420-598', 'start': date(2027, 1, 22)}
    for status in ['sent', 'sending', 'delivery_uncertain']:
        journal = {'19-420-598|2027-01-22': {'status': status}}
        assert process(None, None, entry, None, journal, tmp_path / 'state.json', dry_run=False).startswith('omitida')


def test_smtp_failure_claim_is_durable_and_blocks_retry(tmp_path):
    from jobs import run_sura_renewal_agent as job
    from unittest.mock import MagicMock
    from contextlib import nullcontext
    p = policy(id='p', client_id='c', client=NS(status='active', email='c@example.com', rfc='ABC010101ABC', full_name='Cliente'),
               renewals=[NS(renewal_deadline=date(2027, 1, 22), status='not_started', insurer_response='')])
    entry = {'key': '19-420-598', 'start': date(2027, 1, 22), 'end': date(2028, 1, 22), 'agent': '007531'}
    adapter, db, state = MagicMock(), MagicMock(), {}
    adapter.download.return_value = b'%PDF-test'
    state_file = tmp_path / 'state.json'
    with patch.object(job, 'prospector_contacts', return_value=[]), patch.object(job, 'verify_pdf'), \
         patch.object(job, 'client_folder_creation_lock', return_value=nullcontext()), \
         patch.object(job, 'build_client_folder_drive_service'), patch.object(job, 'ensure_client_expediente'), \
         patch.object(job, 'ensure_folder', return_value={'id': 'folder'}), \
         patch.object(job, 'upload_files', return_value=[{'ok': True}]), \
         patch.object(job, 'renewal_email_cc_recipients', return_value=[]), patch.object(job, 'renewal_smtp_settings', return_value={}), \
         patch.object(job, 'send_email_smtp', side_effect=TimeoutError('uncertain')) as smtp:
        with pytest.raises(TimeoutError): job.process(db, adapter, entry, p, state, state_file, dry_run=False)
        import json
        persisted = json.loads(state_file.read_text())
        assert persisted['19-420-598|2027-01-22']['status'] == 'delivery_uncertain'
        assert job.process(db, adapter, entry, p, persisted, state_file, dry_run=False).startswith('omitida')
        assert smtp.call_count == 1


def test_portal_dry_run_does_not_upload_or_send(tmp_path):
    from jobs import run_sura_renewal_agent as job
    from unittest.mock import MagicMock
    p = policy(id='p', client=NS(email='c@example.com', rfc='ABC010101ABC'), renewals=[])
    entry = {'key': '19-420-598', 'start': date(2027, 1, 22), 'end': date(2028, 1, 22)}
    db, adapter = MagicMock(), MagicMock()
    with patch.object(job, 'prospector_contacts', return_value=[]), patch.object(job, 'verify_pdf'), \
         patch.object(job, 'upload_files') as upload, patch.object(job, 'send_email_smtp') as smtp:
        assert job.process(db, adapter, entry, p, {}, tmp_path / 'state.json', dry_run=True).startswith('verificada')
        upload.assert_not_called()
        smtp.assert_not_called()
        db.commit.assert_not_called()


def test_pdf_layout_header_uses_office_branch_and_number_columns():
    text = 'Oficina Ramo Póliza No. RFC ABC010101ABC 22/01/2027 22/01/2028 19 420 598'
    layout = 'Dirección     Oficina   Ramo   Póliza No.\nOtra línea    19        420    598'
    page = NS(extract_text=lambda **kwargs: layout if kwargs else text)
    with patch('pypdf.PdfReader', return_value=NS(pages=[page])):
        assert verify_pdf(b'%PDF-test', '19-420-598', 'ABC010101ABC', date(2027, 1, 22), date(2028, 1, 22))
        with pytest.raises(ValueError): verify_pdf(b'%PDF-test', '20-420-598', 'ABC010101ABC', date(2027, 1, 22), date(2028, 1, 22))

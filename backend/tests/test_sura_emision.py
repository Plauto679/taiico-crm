import io
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, User, SuraEmissionLoad
from parsers.sura_emision import parse_workbook, statistics, consolidate_policies
from services import sura_emision as svc
from services.authorization import current_access_profile

HEADERS = ['OFICINA', 'RAMO', 'PÓLIZA', 'INICIO VIGENCIA', 'FIN VIGENCIA',
           'CONTRATANTE', 'TIPO DE RAMO', 'EMISIÓN NETA', 'PRIMA ANUALIZADA',
           'CVE. AGENTE', 'SUCURSAL', 'SUCURSAL', 'ESTATUS', 'TIPO SUPLEMENTO']


def line(risk='Home', policy='000123', office='019', start=date(2025, 1, 1), end=date(2026, 1, 1), **kw):
    return [office, '430', policy, start, end, kw.get('name', 'Cliente ficticio'), risk,
            kw.get('net', 10), kw.get('annual', 120), kw.get('agent', '002015'),
            'Sucursal principal', 'Sucursal operativa', kw.get('status', 'VIGENTE'), 'EMISION DE POLIZA']


def workbook(*rows, headers=None, title=False):
    w = Workbook(); s = w.active
    if title: s.append(['Reporte acumulado'])
    s.append(headers or HEADERS)
    for row in rows: s.append(row)
    out = io.BytesIO(); w.save(out)
    return out.getvalue()


def parse(*rows):
    return parse_workbook(io.BytesIO(workbook(*rows)))


@pytest.fixture
def sessions():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(User(id='usr_pamela', name='Test', email='test@example.com', role='management'))
        db.commit()
    yield factory
    engine.dispose()


def test_all_risks_values_duplicate_columns_and_provenance_survive():
    parsed = parse(line('Home'), line('Casualty', annual=50, net=-5))
    assert statistics(parsed)['policies'] == 1
    summary = parsed['policies'][0]
    assert 'periods' not in parsed and 'lines' not in summary
    assert summary['risk_types'] == ['Casualty', 'Home']
    assert summary['common']['CONTRATANTE'] == 'Cliente ficticio'
    assert summary['varying']['PRIMA ANUALIZADA'] == [120, 50]
    assert summary['risk_details']['Casualty']['common']['EMISION NETA'] == -5
    assert summary['common']['SUCURSAL #2'] == 'Sucursal operativa'
    assert list(summary['references'].values()) == [[2, 3]]
    assert summary['policy_number'] == '000123'


def test_identity_uses_components_but_never_period_or_risk():
    parsed = parse(line(office='1', policy='23'), line(office='12', policy='3'),
                   line(office='1', policy='23', end=date(2027, 1, 1)))
    assert statistics(parsed)['policies'] == 2
    assert len(parsed['policies']) == 2
    policy = next(p for p in parsed['policies'] if p['office'] == '1')
    assert policy['end_date'] == '2027-01-01'
    assert len(policy['reported_periods']) == 2


def test_exact_duplicates_do_not_create_normalized_rows():
    parsed = parse(line(), line())
    assert statistics(parsed)['source_rows'] == 2
    assert statistics(parsed)['duplicate_lines'] == 1
    assert len(parsed['policies']) == 1
    assert parsed['policies'][0]['common']['PRIMA ANUALIZADA'] == 120
    assert statistics(parsed)['consolidated_rows'] == 1


def test_missing_risk_and_inverted_dates_remain_visible():
    parsed = parse(line(None), line(end=date(2024, 1, 1)))
    stats = statistics(parsed)
    assert stats['unclassified_lines'] == 1
    assert stats['invalid_date_lines'] == 1
    assert parsed['policies'][0]['warnings']
    assert parsed['policies'][0]['valid_dates']


def test_missing_values_are_not_zero_or_common():
    parsed = parse(line(annual=None), line(annual=0, name=None))
    p = parsed['policies'][0]
    assert p['varying']['PRIMA ANUALIZADA'] == [None, 0]
    assert 'CONTRATANTE' not in p['common']


def test_reordered_columns_title_and_duplicate_required_rejected():
    content = workbook(list(reversed(line())), headers=list(reversed(HEADERS)), title=True)
    assert statistics(parse_workbook(io.BytesIO(content)))['source_rows'] == 1
    with pytest.raises(ValueError, match='obligatorio duplicado'):
        parse_workbook(io.BytesIO(workbook(line() + ['x'], headers=HEADERS + ['POLIZA'])))
    bad = line(); bad[0] = None
    with pytest.raises(ValueError, match='falta oficina'):
        parse(bad)


def test_preview_does_not_apply_and_requires_owner_and_complete_policies(sessions):
    with sessions() as db:
        original = workbook(line())
        result = svc.prepare_load(db, original, 'example.xlsx', 'operator')
        assert svc.applied_loads(db) == []
        assert db.get(SuraEmissionLoad, result['token']).original == original
        with pytest.raises(HTTPException) as exc:
            svc.apply_load(db, result['token'], 'another', True)
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException) as exc:
            svc.apply_load(db, result['token'], 'operator', False)
        assert exc.value.status_code == 422
        assert svc.apply_load(db, result['token'], 'operator', True)['applied']


def test_replacement_updates_one_policy_and_preserves_other_policies(sessions):
    with sessions() as db:
        old = svc.prepare_load(db, workbook(line('Home'), line('Casualty'), line(policy='other')), 'old.xlsx', 'u')
        svc.apply_load(db, old['token'], 'u', True)
        new = svc.prepare_load(db, workbook(line('Home', annual=300), line('Health')), 'new.xlsx', 'u')
        assert new['stats']['replaced_policies'] == 1
        assert new['stats']['preserved_policies'] == 1
        svc.apply_load(db, new['token'], 'u', True)
        current = svc.policies_from(svc.applied_loads(db))
        assert len(current) == 2
        assert sorted(len(p['risk_types']) for p in current.values()) == [1, 2]
        assert 'Casualty' in db.get(SuraEmissionLoad, old['token']).parsed['policies'][0]['risk_types']


def test_apply_idempotent_and_stale_previews_rejected(sessions):
    with sessions() as db:
        content = workbook(line())
        first = svc.prepare_load(db, content, 'first.xlsx', 'u')
        stale = svc.prepare_load(db, workbook(line(policy='other')), 'stale.xlsx', 'u')
        svc.apply_load(db, first['token'], 'u', True)
        svc.apply_load(db, first['token'], 'u', True)
        duplicate = svc.prepare_load(db, content, 'same.xlsx', 'u')
        svc.apply_load(db, duplicate['token'], 'u', True)
        assert len(svc.applied_loads(db)) == 1
        with pytest.raises(HTTPException) as exc:
            svc.apply_load(db, stale['token'], 'u', True)
        assert exc.value.status_code == 409


def test_expired_preview_rejected(sessions):
    with sessions() as db:
        preview = svc.prepare_load(db, workbook(line()), 'old.xlsx', 'u')
        db.get(SuraEmissionLoad, preview['token']).created_at = datetime.utcnow() - timedelta(days=2)
        db.commit()
        with pytest.raises(HTTPException) as exc:
            svc.apply_load(db, preview['token'], 'u', True)
        assert exc.value.status_code == 409


def test_views_filter_exact_risks_dates_and_keep_full_detail(sessions):
    with sessions() as db:
        preview = svc.prepare_load(db, workbook(line('Home'), line('Casualty'), line(end=date(2024, 1, 1)), line(policy='invalid', end=date(2023, 1, 1))), 'source.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        response = svc.list_policies('renovaciones', date(2026, 1, 1), date(2026, 1, 1), 'Home', object())
        assert len(response['rows']) == 1
        assert response['excluded_date_policies'] == 1
        detail = svc.policy_detail(response['rows'][0]['id'], 'renovaciones', object())
        assert detail['risk_types'] == ['Casualty', 'Home']
        assert 'lines' not in detail
        assert len(detail['reported_periods']) == 2
        assert not svc.list_policies('cartera', risk_type='Hom', profile=object())['rows']


def test_agent_scope_denies_mixed_and_unknown_keys():
    scope = SimpleNamespace(allows_key=lambda key: key == '002015')
    with patch.object(svc, 'resolve_agent_scope', return_value=scope):
        assert svc.allowed(object(), {'agent_codes': ['002015']})
        assert not svc.allowed(object(), {'agent_codes': ['002015', '999999']})
        assert not svc.allowed(object(), {'agent_codes': ['002015', '']})
        assert not svc.allowed(object(), {'agent_codes': []})


def test_endpoint_requires_session_module_and_insurer():
    app = FastAPI(); app.include_router(svc.router)
    profile = SimpleNamespace(can_read=lambda _: False)
    app.dependency_overrides[current_access_profile] = lambda: profile
    with patch.object(svc, 'require_insurer_access'):
        assert TestClient(app).get('/sura-emision/policies').status_code == 403
    profile.can_read = lambda _: True
    with patch.object(svc, 'require_insurer_access', side_effect=HTTPException(403, 'insurer denied')):
        assert TestClient(app).get('/sura-emision/policies').status_code == 403


def test_one_policy_across_risks_periods_and_reloads(sessions):
    with sessions() as db:
        first = svc.prepare_load(db, workbook(line('Home'), line('Casualty'), line('Home', end=date(2027, 1, 1))), 'first.xlsx', 'u')
        svc.apply_load(db, first['token'], 'u', True)
        assert len(svc.policies_from(svc.applied_loads(db))) == 1
        next_load = svc.prepare_load(db, workbook(line('Home', end=date(2028, 1, 1)), line('Health', end=date(2028, 1, 1))), 'next.xlsx', 'u')
        svc.apply_load(db, next_load['token'], 'u', True)
        policies = svc.policies_from(svc.applied_loads(db))
        assert len(policies) == 1
        assert next(iter(policies.values()))['end_date'] == '2028-01-01'
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        assert not svc.list_policies('renovaciones', date(2026, 1, 1), date(2026, 12, 31), profile=object())['rows']
        assert len(svc.list_policies('cartera', risk_type='Home', profile=object())['rows']) == 1
        assert len(svc.list_policies('cartera', risk_type='Health', profile=object())['rows']) == 1


def test_legacy_archive_is_consolidated_without_mutating_evidence():
    def legacy_line(risk, end):
        return {'office': '19', 'branch': '430', 'policy_number': '123',
                'start_date': '2025-01-01', 'end_date': end, 'risk_type': risk,
                'warnings': [], 'fingerprint': risk + end, 'sheet': 'Source', 'row': 2,
                'values': {'CONTRATANTE': 'Cliente', 'CVE. AGENTE': '002015'}}
    legacy = {'periods': [{'id': 'old', 'lines': [legacy_line('Home', '2026-01-01')]},
                          {'id': 'new', 'lines': [legacy_line('Casualty', '2027-01-01')]}]}
    policies = consolidate_policies(legacy)
    assert len(policies) == 1
    assert policies[0]['risk_types'] == ['Casualty', 'Home']
    assert policies[0]['end_date'] == '2027-01-01'
    assert len(legacy['periods']) == 2


def test_same_number_in_different_offices_or_branches_stays_separate():
    other_branch = line('Health')
    other_branch[1] = '606'
    parsed = parse(line('Home'), line('Casualty'),
                   line('Home', end=date(2027, 1, 1)),
                   line('Home', office='020'), other_branch)
    policies = parsed['policies']
    assert len(policies) == 3
    assert len({p['id'] for p in policies}) == 3
    assert {p['policy_number'] for p in policies} == {'000123'}
    consolidated = next(p for p in policies if p['office'] == '019' and p['branch'] == '430')
    assert consolidated['risk_types'] == ['Casualty', 'Home']
    assert len(consolidated['reported_periods']) == 2
    assert consolidated['end_date'] == '2027-01-01'


def test_risk_options_survive_empty_date_range(sessions):
    with sessions() as db:
        preview = svc.prepare_load(db, workbook(line('Home'), line('Health')), 'source.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        response = svc.list_policies('renovaciones', date(2030, 1, 1), date(2030, 12, 31), profile=object())
        assert response['rows'] == []
        assert response['available_risks'] == ['Health', 'Home']
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'allowed', return_value=False):
        assert svc.list_policies('renovaciones', profile=object())['available_risks'] == []


def test_renewal_window_filters_only_end_date(sessions):
    with sessions() as db:
        preview = svc.prepare_load(db, workbook(
            line(policy='pending', start=date(2025, 11, 15), end=date(2026, 11, 15)),
            line(policy='renewed', start=date(2026, 10, 27), end=date(2027, 10, 27)),
            line(policy='cancelled', start=date(2026, 12, 27), end=date(2027, 12, 27), status='CANCELADA'),
            line(policy='both', start=date(2026, 11, 1), end=date(2026, 12, 1)),
            line(policy='outside', start=date(2026, 12, 28), end=date(2027, 12, 28)),
            line(policy='spanning', start=date(2026, 1, 1), end=date(2027, 1, 1)),
        ), 'renewals.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        args = (date(2026, 10, 27), date(2026, 12, 27))
        rows = svc.list_policies('renovaciones', *args, profile=object())['rows']
        assert {r['policy_number'] for r in rows} == {'pending', 'both'}
        assert len(rows) == 2
        portfolio = svc.list_policies('cartera', *args, profile=object())['rows']
        assert {r['policy_number'] for r in portfolio} == {'pending', 'both'}


def test_recent_delivery_does_not_bypass_end_date_filter(sessions):
    from database import SuraDocumentRecord
    with sessions() as db:
        preview = svc.prepare_load(db, workbook(line(policy='historical', start=date(2026,6,2), end=date(2027,6,2))), 'source.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
        row=next(iter(svc.policies_from(svc.applied_loads(db)).values()))
        db.add(SuraDocumentRecord(id=row['id'],summary=row,evidence={'delivery':{'status':'sent','sent_at':'2026-11-27T09:25:00+00:00','target':'client','recipients':['test@example.com']}}))
        db.commit()
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        rows=svc.list_policies('renovaciones', date(2026,10,27), date(2026,12,27), profile=object())['rows']
        assert rows == []
        matching = svc.list_policies('renovaciones', date(2027,6,2), date(2027,6,2), profile=object())['rows']
        assert len(matching) == 1
        assert matching[0]['statuses'] == ['Enviada automáticamente al cliente']
        assert not svc.list_policies('cartera', date(2026,10,27), date(2026,12,27), profile=object())['rows']


def test_latest_upload_ignores_previews_and_requires_upload_access(sessions):
    app = FastAPI(); app.include_router(svc.router)
    profile = SimpleNamespace(can_read=lambda module: module == 'carga_bases')
    app.dependency_overrides[current_access_profile] = lambda: profile
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_insurer_access'):
        client = TestClient(app)
        assert client.get('/sura-emision/latest').json() == {'latest': None}
        with sessions() as db:
            first = svc.prepare_load(db, workbook(line()), 'applied.xlsx', 'u')
            load = db.get(SuraEmissionLoad, first['token'])
            load.applied_at = datetime(2026, 12, 9, 12, 0)
            db.commit()
            svc.prepare_load(db, workbook(line()), 'preview-only.xlsx', 'u')
        assert client.get('/sura-emision/latest').json() == {
            'latest': {'filename': 'applied.xlsx', 'applied_at': '2026-12-09T12:00:00Z'}}
        profile.can_read = lambda _: False
        assert client.get('/sura-emision/latest').status_code == 403
    profile.can_read = lambda _: True
    with patch.object(svc, 'require_insurer_access', side_effect=HTTPException(403, 'insurer denied')):
        assert TestClient(app).get('/sura-emision/latest').status_code == 403


def test_manual_policy_persists_in_same_table_and_rejects_duplicates(sessions, tmp_path):
    from services.auth import AccessProfile
    profile = AccessProfile('test@example.com', 'admin', ('TAIICO',), '', ('SURA',), {'cartera': 'operacion'})
    payload = svc.ManualPolicyRequest(office='019', branch='430', policy_number='000123',
        contractor='Cliente manual', start_date=date(2026, 1, 1), end_date=date(2027, 1, 1),
        risk_types=['Home', 'Casualty'], agent_code='002015')
    with patch.object(svc, 'SessionLocal', sessions), patch('services.base_loads.staging_root', return_value=tmp_path):
        result = svc.create_manual_policy(payload, profile)
        rows = svc.list_policies(profile=profile)['rows']
        assert len(rows) == 1 and rows[0]['id'] == result['id']
        assert rows[0]['risk_types'] == ['Casualty', 'Home']
        assert rows[0]['contractors'] == ['Cliente manual']
        assert rows[0]['client_id']
        detail = svc.policy_detail(result['id'], profile=profile)
        assert detail['source']['filename'] == 'Registro manual SURA.xlsx'
        assert detail['statuses'] == ['Registro manual']
        with pytest.raises(HTTPException) as duplicate:
            svc.create_manual_policy(payload, profile)
        assert duplicate.value.status_code == 409
        assert len(svc.list_policies(profile=profile)['rows']) == 1
        with patch.object(svc, 'allowed', return_value=False):
            with pytest.raises(HTTPException) as denied:
                svc.create_manual_policy(payload.model_copy(update={'policy_number': '000456'}), profile)
            assert denied.value.status_code == 403
        from dataclasses import replace
        with pytest.raises(HTTPException) as readonly:
            svc.create_manual_policy(payload, replace(profile, module_permissions={'cartera': 'lectura'}))
        assert readonly.value.status_code == 403


def test_manual_policy_rejects_invalid_dates_and_blank_risks():
    from pydantic import ValidationError
    values = dict(office='019', branch='430', policy_number='000123', contractor='Cliente',
        start_date=date(2027, 1, 1), end_date=date(2026, 1, 1), risk_types=['Home'], agent_code='002015')
    with pytest.raises(ValidationError):
        svc.ManualPolicyRequest(**values)
    with pytest.raises(ValidationError):
        svc.ManualPolicyRequest(**{**values, 'end_date': date(2028, 1, 1), 'risk_types': [' ']})


def test_renewal_agent_name_and_code_from_emission(sessions):
    with sessions() as db:
        data = workbook(line() + ['Agente A'], headers=HEADERS + ['AGENTE'])
        preview = svc.prepare_load(db, data, 'agents.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None):
        row = svc.list_policies('renovaciones', profile=object())['rows'][0]
        assert row['agent_names'] == ['Agente A']
        assert row['agent_codes'] == ['002015']
        assert 'common' not in row


def test_agent_directory_does_not_guess_ambiguous_names():
    first = {'agent_codes': ['007531'], 'common': {'AGENTE': 'Agente A'}}
    second = {'agent_codes': ['007531'], 'common': {'AGENTE': 'Agente B'}}
    multiple = {'agent_codes': ['001', '002'], 'varying': {'AGENTE': ['Uno', 'Dos']}}
    with patch.object(svc, 'resolve_agent_scope', return_value=None):
        assert svc.agent_directory([first], object()) == {'007531': 'Agente A'}
        assert svc.agent_directory([first, second, multiple], object()) == {}
        assert svc.agent_names(multiple) == ['Uno', 'Dos']


def test_portfolio_history_fills_gaps_without_changing_operational_records(sessions):
    from database import SuraPortfolioHistory, SuraPolicyClient
    from types import SimpleNamespace
    older = parse(line(agent='009915'), line(policy='456', agent='002233'))['policies']
    with sessions() as db:
        for row in older:
            db.add(SuraPortfolioHistory(policy_id=row['id'], summary={**row, 'historical': True}))
        db.commit()
        preview = svc.prepare_load(db, workbook(line(agent='007531')), 'current.xlsx', 'u')
        svc.apply_load(db, preview['token'], 'u', True)
        assert db.query(SuraPolicyClient).count() == 1
        assert len(svc.policies_from(svc.applied_loads(db))) == 1
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_view'), patch.object(svc, 'resolve_agent_scope', return_value=None) as scope:
        rows = svc.list_policies('renovaciones', profile=object())['rows']
        assert len(rows) == 2
        assert rows[0]['agent_codes'] == ['007531']
        assert rows[0]['previous_agents'] == '009915'
        assert rows[1]['historical'] and rows[1]['agent_codes'] == ['002233']
        scope.return_value = SimpleNamespace(allows_key=lambda key: key == '007531')
        rows = svc.list_policies('renovaciones', profile=object())['rows']
        assert len(rows) == 1 and 'previous_agents' not in rows[0]

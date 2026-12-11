"""An administrator's module permissions must not bypass insurer assignments."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataclasses import replace
from unittest.mock import patch
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from services.auth import AccessProfile, PROMOTORIAS
from services.authorization import current_access_profile
from services.agent_scope import profile_allows_insurer
from services import cobranza, renovaciones, base_loads, ingestion, drive_sources, renewal_ingestion
from services.metlife_collection_base import collection_base

PROFILE = AccessProfile('atencion.aseguradoras@taiico.com', 'admin', ('TAIICO',), '', ('AARCO',),
                        {'cobranza': 'operacion', 'renovaciones': 'operacion', 'carga_bases': 'operacion'})

@pytest.mark.parametrize('insurer', ['AARCO', 'axa', 'AARCO_AXA', 'AARCO & AXA'])
def test_aarco_aliases_remain_accessible(insurer):
    assert profile_allows_insurer(PROFILE, insurer)

@pytest.mark.parametrize('insurer', ['metlife', 'SURA', 'Promotoria SURA', '', 'unknown'])
def test_admin_cannot_access_unassigned_insurers(insurer):
    assert not profile_allows_insurer(PROFILE, insurer)


def test_central_role_does_not_override_explicit_insurers():
    assert not profile_allows_insurer(replace(PROFILE, promotorias=PROMOTORIAS), 'metlife')
    assert profile_allows_insurer(replace(PROFILE, promotorias=PROMOTORIAS, aseguradoras=()), 'metlife')
    assert not profile_allows_insurer(replace(PROFILE, aseguradoras=(), promotorias=()), 'metlife')


def test_renewal_scope_keeps_aarco_and_excludes_metlife():
    assert renovaciones.scope_renewal_rows([{'PROMOTORIA': 'TAIICO'}], PROFILE) == []
    rows = [{'PROMOTORIA': 'AARCO', 'POLIZA': 'allowed'}]
    assert renovaciones.scope_renewal_rows(rows, PROFILE, 'AARCO_AXA') == rows


def test_metlife_collection_denied_before_reading_workbook():
    with patch('services.metlife_collection_base._read_base') as read:
        assert collection_base('VIDA', None, None, PROFILE) == []
        read.assert_not_called()


def test_policy_operations_check_actual_insurer():
    from types import SimpleNamespace
    with pytest.raises(HTTPException) as error:
        renovaciones.require_renewal_policy_access(PROFILE, SimpleNamespace(insurer_id='metlife'), 'GMM')
    assert error.value.status_code == 403
    renovaciones.require_renewal_policy_access(PROFILE, SimpleNamespace(insurer_id='aarco'), 'ALL')


@pytest.fixture
def client():
    app = FastAPI()
    app.dependency_overrides[current_access_profile] = lambda: PROFILE
    for router in (cobranza.router, renovaciones.router, base_loads.router, ingestion.router, drive_sources.router, renewal_ingestion.router):
        app.include_router(router)
    return TestClient(app)


@pytest.mark.parametrize('path', ['/cobranza/vida?insurer=Metlife', '/cobranza/gmm?insurer=SURA',
    '/cobranza/metlife/base?branch=VIDA', '/renovaciones/upcoming?insurer=Metlife'])
def test_direct_api_reads_do_not_leak_other_insurers(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.json() == []


@pytest.mark.parametrize('method,path', [('post', '/base-loads/metlife-gmm/preview'),
    ('post', '/base-loads/metlife-vida/apply/fake'), ('get', '/base-loads/metlife-gmm/preview/fake'),
    ('get', '/renovaciones/retrieval-queue'), ('post', '/renovaciones/metlife/gmm/source-dry-run')])
def test_other_insurer_tools_denied_before_work(client, method, path):
    assert getattr(client, method)(path).status_code == 403


@pytest.mark.parametrize('path', ['/ingestion/metlife/cobranza/run', '/ingestion/sura/cobranza/run'])
def test_legacy_imports_cannot_bypass_insurer_scope(client, path):
    assert client.post(path, json={}).status_code == 403


def test_drive_scan_cannot_select_other_insurer(client):
    assert client.post('/drive-sources/scan', json={'source_key': 'renovaciones.metlife_gmm'}).status_code == 403


def test_canonical_import_cannot_bypass_scope(client):
    assert client.post('/renewal-ingestion/canonical/run', json={'source_key': 'renovaciones.metlife_gmm'}).status_code == 403


def test_other_insurer_token_cannot_be_read_through_aarco_route(client, tmp_path):
    import json
    token='a'*32
    directory=tmp_path/token;directory.mkdir()
    (directory/'manifest.json').write_text(json.dumps({'source_key':'renovaciones.metlife_gmm'}))
    with patch('services.base_loads.staging_root',return_value=tmp_path):
        assert client.get('/base-loads/aarco/apply/'+token).status_code==403
        assert client.post('/base-loads/aarco/apply/'+token).status_code==403


@pytest.mark.parametrize('promotoria', PROMOTORIAS)
def test_legacy_promotoria_admin_keeps_only_assigned_metlife_rows(promotoria):
    legacy=replace(PROFILE,promotorias=(promotoria,),aseguradoras=())
    assert profile_allows_insurer(legacy,'Metlife')
    for insurer in ('SURA','AARCO_AXA',''):
        assert not profile_allows_insurer(legacy,insurer)
    rows=[{'PROMOTORIA':p,'POLIZA':p} for p in PROMOTORIAS]+[{'PROMOTORIA':'','POLIZA':'unknown'}]
    assert renovaciones.scope_renewal_rows(rows,legacy)==[{'PROMOTORIA':promotoria,'POLIZA':promotoria}]


def test_legacy_fallback_never_overrides_explicit_assignment_or_agent_scope():
    assert not profile_allows_insurer(PROFILE,'Metlife')
    assert not profile_allows_insurer(replace(PROFILE,role='agente',aseguradoras=()),'Metlife')
    assert not profile_allows_insurer(replace(PROFILE,aseguradoras=(),promotorias=('UNKNOWN',)),'Metlife')

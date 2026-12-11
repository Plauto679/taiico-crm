from unittest.mock import patch
from database import AuditLog
from scripts import import_collection_follow_ups as importer
from services import collection_observations as notes
from test_collection_follow_ups import api
import pytest


def row(**changes):
    return {'sheet':'Seguimiento','row':4,'source_policy':'123','policy_key':'123','client_name':'ANA / PEREZ',
        'status':'Pendiente por contactar al cliente','detail':'Pagará en enero','observations':'Estrategia',**changes}


def plan(rows=None):
    return importer.build_plan(rows or [row()], [{'# de Póliza':'000123','Contratante':'Ana Pérez'}])


def test_normalized_policy_identity_and_source_fields_only():
    result=plan()
    assert not result['errors']
    entry=result['rows'][0]['follow_up']
    assert entry == {'insurer':'Metlife','branch':'VIDA','policy_number':'000123','channel':'Otro',
        'outcome':'Pendiente por contactar al cliente','comment':'Pagará en enero'}
    assert result['rows'][0]['observations']=='Estrategia'


@pytest.mark.parametrize('change,reason', [({'policy_key':'999'},'missing_or_ambiguous_policy'),
    ({'client_name':'Otra persona'},'client_name_mismatch'), ({'status':'Unknown'},'unknown_status'),
    ({'status':''},'detail_without_status')])
def test_conflicts_block_plan(change,reason):
    assert plan([row(**change)])['errors'][0]['reason']==reason


def test_duplicate_source_and_target_policies_block():
    assert plan([row(),row(row=5)])['errors']
    result=importer.build_plan([row()],[{'# de Póliza':'123','Contratante':'ANA PEREZ'},{'# de Póliza':'000123','Contratante':'ANA PEREZ'}])
    assert result['errors'][0]['reason']=='missing_or_ambiguous_policy'


def test_atomic_idempotent_import_and_blank_rows_preserve_values(api):
    _, profile, factory, _ = api
    with factory.begin() as db:
        result=importer.apply_plan(db,plan(),source_hash='hash',source_name='source.xlsx',profile=profile)
        assert result['followups']==1 and not result['already_applied']
    with factory.begin() as db:
        assert importer.apply_plan(db,plan(),source_hash='hash',source_name='source.xlsx',profile=profile)['already_applied']
        assert db.query(AuditLog).count()==3
        old=notes.current(db,'Metlife','VIDA','000123')
        notes.save_in_session(db,insurer='Metlife',branch='VIDA',policy_number='000123',text='Cambio posterior',revision=old.id,username=profile.username)
    with factory.begin() as db:
        importer.apply_plan(db,plan(),source_hash='hash',source_name='source.xlsx',profile=profile)
        assert notes.current(db,'Metlife','VIDA','000123').changes_json['text']=='Cambio posterior'
        blank=plan([row(status='',detail='',observations='')])
        importer.apply_plan(db,blank,source_hash='new',source_name='source.xlsx',profile=profile)
        assert notes.current(db,'Metlife','VIDA','000123').changes_json['text']=='Cambio posterior'
        assert db.query(AuditLog).filter(AuditLog.action=='collection_follow_up').count()==1


def test_existing_observation_conflict_rolls_back_whole_import(api):
    _, profile, factory, _ = api
    with factory.begin() as db:
        notes.save_in_session(db,insurer='Metlife',branch='VIDA',policy_number='000123',text='Existente',revision=None,username=profile.username)
    with pytest.raises(ValueError), factory.begin() as db:
        importer.apply_plan(db,plan(),source_hash='hash',source_name='source.xlsx',profile=profile)
    with factory() as db:
        assert db.query(AuditLog).count()==1


def test_observations_only_row_creates_no_followup(api):
    _,profile,factory,_=api
    with factory.begin() as db:
        importer.apply_plan(db,plan([row(status='',detail='')]),source_hash='hash',source_name='source.xlsx',profile=profile)
        assert db.query(AuditLog).filter(AuditLog.action=='collection_follow_up').count()==0
        assert notes.current(db,'Metlife','VIDA','000123').changes_json['text']=='Estrategia'

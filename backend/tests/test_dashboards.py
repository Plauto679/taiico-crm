import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from database import Base, Campaign, CampaignDelivery, CampaignSurveyResponse
from services.auth import AccessProfile, PROMOTORIAS
from services import dashboards as service

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(self.engine)
        self.Session=sessionmaker(bind=self.engine)
        self.patcher=patch.object(service,'SessionLocal',self.Session);self.patcher.start()
        self.profile=AccessProfile('owner@example.com','admin',tuple(PROMOTORIAS),'',(),{m:('operacion' if m=='carga_bases' else 'lectura') for m in ['dashboards','renovaciones','pendientes','campanas','mails_automaticos','carga_bases','cobranza']})
    def tearDown(self):self.patcher.stop();self.engine.dispose()

    def test_statement_widget_requires_finance_and_separates_bbva_sources(self):
        with self.assertRaises(HTTPException):
            service.get_widget('finance', self.profile)
        profile = replace(self.profile, module_permissions={'dashboards': 'lectura', 'finanzas': 'lectura'})
        self.assertEqual(service.preferences(profile)['selected'], ['finance'])
        self.assertEqual(service.preferences(profile)['catalog'][0]['title'], 'Finanzas')
        sources = service.get_widget('finance', profile)['statements']
        self.assertEqual({s['key'] for s in sources}, {'tla_amex', 'tla_bbva', 'tla_banorte', 'ts_bbva'})
        self.assertTrue(all(s['statement_period'] is None and 'error' not in s for s in sources))

    def test_personal_order_persists_without_changing_other_user(self):
        service.save_layout(service.Layout(widgets=['campaigns','renewals']),self.profile)
        self.assertEqual(service.preferences(self.profile)['selected'],['campaigns','renewals'])
        other=replace(self.profile,username='someone@example.com')
        self.assertEqual(len(service.preferences(other)['selected']),8)
        service.save_layout(service.Layout(widgets=[]),self.profile)
        self.assertEqual(service.preferences(self.profile)['selected'],[])

    def test_removed_permissions_hide_saved_widgets_and_reject_fetch(self):
        service.save_layout(service.Layout(widgets=['campaigns']),self.profile)
        restricted=replace(self.profile,module_permissions={'dashboards':'lectura'})
        self.assertEqual(service.preferences(restricted)['selected'],[])
        with patch.dict(service.BUILDERS,{'campaigns':lambda p:self.fail('Source must not be read')}):
            with self.assertRaises(HTTPException):service.get_widget('campaigns',restricted)
        with self.assertRaises(HTTPException):service.save_layout(service.Layout(widgets=['campaigns']),restricted)

    def test_global_operational_widgets_require_central_scope(self):
        restricted=replace(self.profile,promotorias=('OTHER',))
        self.assertEqual({w['id'] for w in service.allowed(restricted)},{'renewals','pending','campaigns','audit_claims','audit_emissions'})
        with self.assertRaises(HTTPException):service.save_layout(service.Layout(widgets=['renewals','renewals']),self.profile)

    def test_errors_do_not_look_like_zero_and_other_widgets_still_work(self):
        def fail(profile):raise RuntimeError('secret connection detail')
        with patch.dict(service.BUILDERS,{'campaigns':fail,'renewals':lambda p:{'metrics':[{'value':4,'label':'Pending'}]}}):
            result=service.get_widget('campaigns',self.profile)
            self.assertEqual(result['state'],'error');self.assertNotIn('metrics',result);self.assertNotIn('secret',result['message'])
            self.assertEqual(service.get_widget('renewals',self.profile)['metrics'][0]['value'],4)

    def test_campaigns_exclude_test_and_unanswered_surveys(self):
        with self.Session() as db:
            db.add(Campaign(id='c',name='Campaign',subject='Test',body='Test',created_by='test'));db.flush()
            db.add(CampaignDelivery(campaign_id='c',recipient_key='one',client_name='One',status='enviado'))
            for key,test,submitted in [('real',False,True),('test',True,True),('empty',False,False)]:
                db.add(CampaignSurveyResponse(id=key,campaign_id='c',recipient_key=key,recipient_name=key,is_test=test,questionnaire={},expires_at=datetime(2027,1,1),submitted_at=datetime(2026,11,1) if submitted else None))
            db.commit()
        metrics={m['label']:m['value'] for m in service.campaign_summary(self.profile)['metrics']}
        self.assertEqual(metrics['Respuestas reales'],1);self.assertEqual(metrics['Envíos registrados'],1)

    def test_renewals_use_scoped_policy_ids(self):
        from datetime import date
        from decimal import Decimal
        from database import User,Client,Insurer,Product,Policy,Renewal
        with self.Session() as db:
            db.add_all([User(id='u',name='Test',email='u@test.com',role='admin'),Insurer(id='metlife',name='MetLife')]);db.flush()
            db.add_all([Client(id='c',full_name='Client',rfc='AAAA800101AA1',responsible_user_id='u'),Product(id='prod_met_gmm',name='GMM',branch='GMM',insurer_id='metlife')]);db.flush()
            for n in ['visible','hidden']:
                db.add(Policy(id=n,policy_number=n,client_id='c',insurer_id='metlife',product_id='prod_met_gmm',effective_start_date=date(2026,1,1),effective_end_date=date.today(),premium_amount=Decimal('100'),payment_frequency='annual',responsible_user_id='u'))
                db.flush();db.add(Renewal(id='r'+n,original_policy_id=n,client_id='c',renewal_deadline=date.today(),status='pending'))
            db.commit()
        def scope(db,profile):return db.query(Policy).filter(Policy.id=='visible')
        agents={('visible',''):{'AGENTE':'16200'},('hidden',''):{'AGENTE':'16200'}}
        with patch('services.polizas.scoped',side_effect=scope),patch('services.renovaciones.metlife_gmm_agents',return_value=agents):
            result=service.renewal_summary(self.profile)
        self.assertEqual(result['metrics'][0]['value'],1)


def test_gmail_catalog_and_home_permission():
    from services import home_widgets,contact_gmail
    profile=AccessProfile(contact_gmail.OWNER,'admin',tuple(PROMOTORIAS),'',(),{'dashboards':'lectura','accesos':'operacion'})
    assert [w['id'] for w in home_widgets.dashboard_catalog(profile)]==['gmail']
    assert service.allowed(replace(profile,username='admin@example.org'))==[]
    with patch.object(contact_gmail,'supervision',return_value=[{'total':3}]):
        assert service.get_widget('gmail',profile)['accounts']==[{'total':3}]

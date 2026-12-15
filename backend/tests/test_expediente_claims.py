from datetime import datetime
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import expediente_audit as audit, expediente_api as api, expediente_claims as claims
from services import expediente_mail as mail
from services.authorization import current_access_profile
from services.auth import AccessProfile,PROMOTORIAS


def case(row=8, status='Pagado', owner='test@taiico.com'):
    return dict(id=f'siniestros:{row}',source_row=row,folder_id='test-folder',
        summary={'Tipo de Trámite':'Reembolso','Trámite':'Complemento','Estatus':status,
                 'Póliza':'1234567','Asegurado':'PERSONA DE PRUEBA','Responsable':owner,
                 'Folio DCN':'F001','Promotoria':'TAIICO'})


def documents(*kinds):
    return [[dict(kind=k,method='PDF')] for k in kinds]


def test_paid_and_active_claims():
    evidence=documents('id','dom','request','medical','pdf')
    assert audit.assess(case(),evidence)['missing']==['Finiquito']
    assert audit.assess(case(status='En Proceso'),evidence)['state']=='complete'
    assert audit.assess(case(),evidence+documents('settlement'))['state']=='complete'
    assert audit.assess(case(),[])['state']=='empty'
    for unavailable in ('error',None,[[{'error':True}]]):
        assert audit.assess(case(),unavailable)['state']=='unknown'
    r=case(status='En Proceso')
    r['summary']['Tipo de Trámite']='Programación de Medicamentos'
    assert audit.assess(r,evidence[:-1])['missing']==['Receta médica desglosada']
    r['summary']['Tipo de Trámite']='Cirugía Progamada'
    assert audit.assess(r,evidence[:-1])['missing']==['Consentimiento informado firmado']


def test_conditional_mesa(monkeypatch):
    r=case()
    r['mesa_case_id']='example'
    monkeypatch.setattr(claims.pendientes,'_mesa_document_context',
                        lambda _:dict(requirements=['Facturas XML','Facturas PDF','Acta de nacimiento del paciente']))
    evidence=[[dict(kind='pdf',method='PDF',declared='Facturas PDF',uuid_hash='a')],
              [dict(kind='xml',method='XML',declared='Facturas XML',uuid_hash='b')]]
    result=audit.assess(r,evidence)
    assert result['missing']==['Acta de nacimiento del paciente']
    assert any('correspondencia' in item for item in result['issues'])


def test_zip_and_xml_do_not_store_raw_data():
    data=b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4"><cfdi:Emisor Rfc="PRIVATE"/><cfdi:Receptor Rfc="PRIVATE"/></cfdi:Comprobante>'
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        z.writestr('CFDI.xml',data)
        z.writestr('bad.xml',b'<!DOCTYPE bad>')
    result=claims.inspect(buf.getvalue(),'package.zip','')
    assert result[0]['kind']=='xml' and result[1]['error']
    assert 'PRIVATE' not in repr(result)


def test_observation_does_not_reproduce_notes(monkeypatch):
    monkeypatch.setattr(claims,'read',lambda _:('informe medico de asegurado. poliza no. 8888888 datos privados','OCR'))
    facts=claims.inspect(b'file','generico.pdf','')
    assert facts[0]['kind']=='medical' and 'privados' not in repr(facts)
    assert 'Número de póliza distinto al registro' in audit.assess(case(),[facts])['issues']


def test_split_sources_and_preserve_week(tmp_path,monkeypatch):
    monkeypatch.setattr(audit,'ROOT',tmp_path)
    r=case()
    other=case()
    other['id']='emision-servicios:8'
    other['summary'].update({'Tipo de Trámite':'Emisión','Solicitud de':'Emisión persona física'})
    assert audit.identity(r)!=audit.identity(other)
    now=datetime(2026,12,14,10,tzinfo=audit.ZONE)
    audit.publish([other],{audit.identity(other):[]},now,now)
    audit.publish([other,r],{audit.identity(other):None,audit.identity(r):[]},now,now)
    snap=audit.load(tmp_path/'weekly/2026-12-14.json')
    assert len(snap['records'])==2 and snap['records'][0]['result']['state']=='empty'
    app=FastAPI()
    app.include_router(api.router)
    profile=AccessProfile('test','admin',tuple(PROMOTORIAS),'',(),{'pendientes':'lectura'})
    app.dependency_overrides[current_access_profile]=lambda:profile
    monkeypatch.setattr(api.pendientes,'list_access_profiles',lambda:[])
    monkeypatch.setattr(api.pendientes,'load_pending_source',lambda s:dict(rows=[r if s.key=='siniestros' else other]))
    with TestClient(app) as client:
        url='/expedientes-auditoria?week=2026-12-14'
        for source in ['emision-servicios','siniestros']:
            d=client.get(url+'&source='+source).json()
            assert d['source']==source and len(d['records'])==1
            assert d['records'][0]['row']==8
        assert client.get(url+'&source=invalid').status_code==422


def test_personal_and_consolidated_mail_isolation(tmp_path,monkeypatch):
    monkeypatch.setattr(audit,'ROOT',tmp_path)
    admin=mail.CONSOLIDATED
    owner='test@taiico.com'
    rows=[case(),case(9,owner=''),case(10,owner='unknown')]
    profiles={email:AccessProfile(email,'admin',tuple(PROMOTORIAS),'',(),{'pendientes':'lectura'})
              for email in (admin,owner)}
    now=datetime(2026,12,14,10,tzinfo=audit.ZONE)
    audit.publish(rows,{audit.identity(r):[] for r in rows},now,now)
    report=audit.load(tmp_path/'latest.json')
    plan=mail.plan(report,rows,profiles,set())
    assert len(plan[admin])==3 and len(plan[owner])==1
    message=mail.render(plan[owner],report['at'],False)
    assert 'PERSONA DE PRUEBA' not in repr(message)
    assert 'Siniestro · Fila 8' in message['body'] and 'Fila 9' not in message['body']
    assert mail.CLAIM_URL in message['html_body']


def test_drive_pdf_without_extension(tmp_path,monkeypatch):
    from types import SimpleNamespace
    class Response:
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def raise_for_status(self):
            pass
        def iter_content(self,size):
            yield b'%PDF-mock'
    monkeypatch.setattr(audit,'ROOT',tmp_path)
    monkeypatch.setattr(audit,'LOCAL',SimpleNamespace(session=SimpleNamespace(get=lambda *a,**k:Response())))
    monkeypatch.setattr(claims,'read',lambda _:('folio fiscal de una factura de prueba','PDF'))
    file=dict(id='abc',name='Factura 42.00',mimeType='application/pdf',size=15073340,modifiedTime='now')
    assert audit.read_file((case(),file,''))[0]['kind']=='pdf'


def test_policy_owner_mapping(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from services import pendientes as p
    from fastapi import HTTPException
    engine=create_engine('sqlite://')
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE policies (policy_number TEXT, insurer_id TEXT)')
        conn.exec_driver_sql("INSERT INTO policies VALUES ('001234','metlife'),('5678','sura')")
    monkeypatch.setattr(p,'SessionLocal',sessionmaker(bind=engine))
    monkeypatch.setattr(p,'_assigned_responsible',lambda value:value)
    assert p._claim_responsible('1234',p.CLAIM_OWNERS['sura'])==p.CLAIM_OWNERS['metlife']
    assert p._claim_responsible('0005678','')==p.CLAIM_OWNERS['sura']
    assert p._claim_responsible('',p.CLAIM_OWNERS['sura'])==p.CLAIM_OWNERS['sura']
    with pytest.raises(HTTPException):
        p._claim_responsible('','other@example.org')
    engine.dispose()

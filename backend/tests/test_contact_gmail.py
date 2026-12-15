from collections import Counter
from datetime import datetime, timezone
from dataclasses import replace
from email.message import EmailMessage
from contextlib import contextmanager
from cryptography.fernet import Fernet
from database import Client, ContactEvent
from services import contact_gmail as gmail, contact_history, contact_scope
from services.authorization import current_access_profile
from test_contact_history import pilot, ADMIN

owner=replace(ADMIN,username=gmail.OWNER,module_permissions={**ADMIN.module_permissions,'configuracion_mail':'operacion','pendientes':'operacion'})


def email(sender='cliente@example.org',recipient=gmail.OWNER,subject='Consulta'):
    msg=EmailMessage()
    msg['From']=sender
    msg['To']=recipient
    msg['Subject']=subject
    msg['Message-ID']='<id1@example.org>'
    msg.set_content('Necesito una copia de la póliza.')
    msg.add_attachment(b'contenido',maintype='application',subtype='pdf',filename='documento.pdf')
    return msg


def test_direct_in_out_shared_mixed_and_internal():
    index=({'cliente@example.org':'c1'},{'c1':{'123456','654321'}},set())
    assert gmail.match(email(),index)[1]==''
    assert gmail.match(email(gmail.OWNER,'cliente@example.org','Póliza 654321'),index)[1]=='654321'
    for msg in [email('otro@example.org'),email('admin@taiico.com','cliente@example.org, '+gmail.OWNER),
                email('admin@taiico.com'),email(subject='Pólizas 123456 y 654321'),
                email(recipient=gmail.OWNER+', tercero@example.org')]:
        assert gmail.match(msg,index) is None
    index[2].add('c1')
    assert gmail.match(email(),index) is None
    assert gmail.match(email(subject='Póliza 123456'),index)[1]=='123456'


def isolated(pilot,monkeypatch,tmp_path):
    api,factory,app=pilot
    monkeypatch.setattr(gmail,'ROOT',tmp_path/'mail')
    monkeypatch.setattr(gmail,'SessionLocal',factory)
    monkeypatch.setattr(gmail,'get_access_profile',lambda user:owner)
    monkeypatch.setenv('MAIL_CREDENTIALS_ENCRYPTION_KEY',Fernet.generate_key().decode())
    app.include_router(gmail.router)
    app.dependency_overrides[current_access_profile]=lambda:owner
    with factory() as db:
        db.get(Client,'c1').email='cliente@example.org'
        db.commit()
    return api,factory,app


def test_access_encryption_original_and_dedup(pilot,monkeypatch,tmp_path):
    api,factory,app=isolated(pilot,monkeypatch,tmp_path)
    counts=Counter()
    msg=email()
    with factory() as db:
        allowed=contact_scope.eligible(db,owner)
        for k in ('gmail:100','gmail:101'):
            gmail.persist(db,msg,msg.as_bytes(),('c1','001','cliente@example.org','cliente@example.org'),
                          allowed,k,'22',datetime.now(timezone.utc),counts)
        assert db.query(ContactEvent).count()==1
        assert 'Necesito' not in str(db.get(ContactEvent,'gmail:100').details)
        assert b'Necesito' not in (gmail.ROOT/'100.eml.enc').read_bytes()
        assert not list(contact_history.timeline(db,allowed))
    assert counts['duplicate']==1
    result=api.get('/communications?source=Gmail').json()
    assert result['items'][0]['attachments']==['documento.pdf']
    assert api.get('/contact-gmail/original/100').content==msg.as_bytes()
    app.dependency_overrides[current_access_profile]=lambda:replace(owner,username='otro@taiico.com')
    assert not api.get('/contact-gmail/availability').json()['eligible']
    assert api.get('/contact-gmail').status_code==403
    assert api.get('/contact-gmail/original/100').status_code==403
    assert api.post('/contact-gmail/resume').status_code==403
    assert not api.get('/communications?source=Gmail').json()['items']


def test_header_filter_checkpoint_and_resume(pilot,monkeypatch,tmp_path):
    api,factory,app=isolated(pilot,monkeypatch,tmp_path)
    allowed={'001':dict(client_id='c1',branch='GMM',policy='001',name='Prueba')}
    monkeypatch.setattr(gmail,'eligible',lambda *a:allowed)
    monkeypatch.setattr(gmail,'directory',lambda *a:({'cliente@example.org':'c1'},{'c1':{'001'}},set()))
    calls=[]
    class IMAP:
        def response(self,key):return key,[b'1']
        def uid(self,kind,*args):
            if kind=='search':
                return 'OK',[b'10 11' if 'SINCE' in args else b'11']
            assert kind=='fetch' and 'BODY.PEEK' in args[1]
            if 'HEADER.FIELDS' in args[1]:
                return 'OK',[(f'1 (UID {uid} X-GM-MSGID {uid} X-GM-THRID 1 RFC822.SIZE 222 INTERNALDATE "14-Dec-2026 18:06:06 +0000"'.encode(),
                              email(sender).as_bytes()) for uid,sender in [(10,'cliente@example.org'),(11,'desconocido@example.org')]]
            calls.append(args[0])
            return 'OK',[(b'1',email().as_bytes())]
    @contextmanager
    def box(account):
        yield IMAP()
    monkeypatch.setattr(gmail,'mailbox',box)
    gmail.save(enabled=True,start='2026-12-07T00:00:00+00:00')
    gmail.synchronize()
    assert gmail.read_state()['uid']==11
    gmail.synchronize()
    assert calls==[b'10']
    assert api.post('/contact-gmail/pause').is_success
    assert not gmail.read_state()['enabled']


def test_unique_registered_only(pilot,monkeypatch,tmp_path):
    api,factory,app=isolated(pilot,monkeypatch,tmp_path)
    with factory() as db:
        allowed=contact_scope.eligible(db,owner)
        db.get(Client,'c2').email='cliente@example.org'
        db.commit()
        assert not gmail.match(email(),gmail.directory(db,allowed))


def test_dashboard_grant_is_independent_and_private(pilot,monkeypatch,tmp_path):
    import pytest
    from fastapi import HTTPException
    api,factory,app=isolated(pilot,monkeypatch,tmp_path)
    manager=replace(owner,module_permissions={**owner.module_permissions,'accesos':'operacion','dashboards':'lectura'})
    other=replace(manager,username='otro@taiico.com')
    external=replace(manager,username='admin@example.org')
    monkeypatch.setattr(gmail,'list_access_profiles',lambda:(manager,other,external))
    with pytest.raises(HTTPException):
        gmail.supervision(other)
    with pytest.raises(HTTPException):
        gmail.set_permission(other,other.username,True,0)
    with pytest.raises(HTTPException):
        gmail.set_permission(manager,external.username,True,0)
    gmail.set_permission(manager,other.username,True,0)
    with pytest.raises(HTTPException):
        gmail.set_permission(manager,other.username,False,0)
    app.dependency_overrides[current_access_profile]=lambda:other
    assert api.get('/contact-gmail').json()['enabled'] is False
    assert api.post('/contact-gmail/resume').json()['enabled']
    gmail.save(other.username,last_error='private',uid=88)
    assert 'uid' not in gmail.read_state()
    rows=gmail.supervision(manager)
    assert len(rows)==3 and rows[0]['status']=='Error' and 'private' not in str(rows)
    assert set(rows[0])=={'account','status','last_success','total','issue'}
    msg=email(recipient=other.username)
    with factory() as db:
        allowed=contact_scope.eligible(db,other)
        gmail.persist(db,msg,msg.as_bytes(),('c1','001','cliente@example.org','cliente@example.org'),
                      allowed,gmail.prefix(other.username)+'42','1',datetime.now(timezone.utc),Counter(),other.username)
    url='/contact-gmail/original/'+gmail.prefix(other.username)[6:]+'42'
    assert api.get(url).content==msg.as_bytes()
    app.dependency_overrides[current_access_profile]=lambda:manager
    assert api.get(url).status_code==404
    assert not api.get('/communications?source=Gmail').json()['items']
    gmail.set_permission(manager,other.username,False,1)
    assert gmail.read_state(other.username)['enabled'] is False
    app.dependency_overrides[current_access_profile]=lambda:other
    assert api.post('/contact-gmail/resume').status_code==403
    assert api.get(url).status_code==403

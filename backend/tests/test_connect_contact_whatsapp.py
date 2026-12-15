import json
import httpx
import pytest
from jobs.connect_contact_whatsapp import connect, store

ENV = {'WHATSAPP_CONTACT_PHONE_ID':'11','WHATSAPP_CONTACT_WABA_ID':'22','WHATSAPP_CONTACT_APP_ID':'33',
       'WHATSAPP_API_VERSION':'v25.0','WHATSAPP_SENDER_NUMBER':'+525500000000'}


@pytest.mark.parametrize('scenario', ['ok','wrong_phone','wrong_app','cancel','already','unverified'])
def test_scoped_registration(scenario):
    writes=[]
    def respond(req):
        path=req.url.path.rsplit('/',1)[-1]
        assert req.url.host=='graph.facebook.com'
        assert 'appsecret_proof' in req.url.params
        if req.method=='POST':
            writes.append(path)
            if path=='register':
                assert json.loads(req.content)['messaging_product']=='whatsapp'
            return httpx.Response(200,json={'success':True})
        if path=='phone_numbers':
            return httpx.Response(200,json={'data':[dict(id='11', display_phone_number='+52 1 55 0000 0000' if scenario!='wrong_phone' else '+52 1 55 0000 0001',
                code_verification_status='VERIFIED' if scenario!='unverified' else 'NOT_VERIFIED',
                status='CONNECTED' if scenario=='already' else 'PENDING')]})
        if path=='app':
            return httpx.Response(200,json={'id':'44' if scenario=='wrong_app' else '33'})
        assert path=='subscribed_apps'
        linked=scenario=='already' or 'subscribed_apps' in writes
        return httpx.Response(200,json={'data':[{'whatsapp_business_api_data':{'id':'33'}}] if linked else []})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        def run():
            return connect(client,ENV,'mock','mock',lambda:'000001',lambda *args:scenario!='cancel')
        if scenario in ('wrong_phone','wrong_app','unverified'):
            with pytest.raises(ValueError):
                run()
        else:
            assert run() == (scenario!='cancel')
    assert writes==(['register','subscribed_apps'] if scenario=='ok' else [])


def test_preserve_other_settings_and_abort_on_change(tmp_path):
    path=tmp_path/'.env'
    before=b'WHATSAPP_SEND_ENABLED=false\n'
    path.write_bytes(before)
    store(path,before,{'WHATSAPP_CONTACT_ACCESS_TOKEN':'test'})
    assert path.read_bytes().startswith(before)
    assert path.stat().st_mode&0o077==0
    with pytest.raises(ValueError):
        store(path,before,{'WHATSAPP_CONTACT_ACCESS_TOKEN':'other'})

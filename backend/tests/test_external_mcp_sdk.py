"""Optional interoperability test: install the official MCP Python SDK to run."""
import asyncio
import pytest
import httpx

pytest.importorskip('mcp')
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from test_external_mcp import client, tokens, RESOURCE


def test_official_sdk_initialize_list_and_call(client):
    access = tokens(client)['access_token']
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app),
                                     headers={'Authorization':'Bearer '+access}) as http:
            async with streamable_http_client(RESOURCE,http_client=http) as (read,write,_):
                async with ClientSession(read,write) as session:
                    initialized = await session.initialize()
                    assert initialized.serverInfo.name == 'taiico-crm'
                    result = await session.list_tools()
                    assert {t.name for t in result.tools} == {'get_my_access','list_policies'}
                    result = await session.call_tool('get_my_access',{})
                    assert not result.isError
                    assert result.structuredContent['username'] == 'user@test'
    asyncio.run(exercise())


def test_official_sdk_oauth_discovery_pkce_and_consent(client):
    from urllib.parse import urlsplit,parse_qs
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata,OAuthClientInformationFull
    from test_external_mcp import REDIRECT,HEADERS,csrf,BASE

    class Storage:
        token = None
        info = OAuthClientInformationFull(client_id='assistant',redirect_uris=[REDIRECT],
                    token_endpoint_auth_method='none',issuer=BASE)
        async def get_tokens(self): return self.token
        async def set_tokens(self,value): self.token = value
        async def get_client_info(self): return self.info
        async def set_client_info(self,value): self.info = value

    storage = Storage()
    returned = {}
    async def redirect(url):
        response = client.get(url)
        assert response.status_code == 200,response.text
        result = client.post('/external/authorize',data={
            'tx':csrf(response),'username':'user@test','password':'pass-test','decision':'allow',
            'approved_scope':['profile:read']},headers=HEADERS,follow_redirects=False)
        assert result.status_code == 303,result.text
        returned.update(parse_qs(urlsplit(result.headers['location']).query))
    async def callback():
        return returned['code'][0],returned['state'][0]
    async def exercise():
        provider = OAuthClientProvider(RESOURCE,
            OAuthClientMetadata(redirect_uris=[REDIRECT],token_endpoint_auth_method='none',scope='profile:read'),
            storage,redirect,callback)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app),auth=provider) as http:
            async with streamable_http_client(RESOURCE,http_client=http) as (read,write,_):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    result = await session.call_tool('get_my_access',{})
                    assert not result.isError
                    assert storage.token.refresh_token
    asyncio.run(exercise())

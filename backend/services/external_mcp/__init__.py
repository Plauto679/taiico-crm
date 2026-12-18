"""Routes for external authorization, user revocation and scoped MCP."""
import json
from urllib.parse import parse_qsl, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData

from services.login_security import client_address
from .config import settings, SCOPES
from . import store, oauth, protocol, muse


async def guard(request: Request):
    cfg = settings()
    origin = request.headers.get('origin')
    if origin and origin not in ({cfg.origin} | set(cfg.origins)):
        raise HTTPException(403,'Origen no autorizado.')
    # Browser form submissions additionally require our own origin.
    if request.method == 'POST' and request.url.path.endswith(('/authorize','/connections','/connections/revoke')) and origin != cfg.origin:
        raise HTTPException(403,'Origen del formulario inválido.')
    await run_in_threadpool(store.rate,'ip:'+client_address(request),120,60)


router = APIRouter(prefix='/external',dependencies=[Depends(guard)])
metadata_router = APIRouter()


async def bounded_body(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>32768:
            raise HTTPException(413,'Solicitud demasiado grande.')
    return bytes(body)


async def form(request):
    if request.headers.get('content-type','').split(';')[0] != 'application/x-www-form-urlencoded':
        raise HTTPException(415,'Se requiere un formulario URL encoded.')
    try:
        pairs = parse_qsl((await bounded_body(request)).decode(),keep_blank_values=True,max_num_fields=30)
    except (ValueError,UnicodeDecodeError):
        raise HTTPException(400,'Formulario inválido.') from None
    names = [k for k,v in pairs if k != 'approved_scope']
    if len(names) != len(set(names)) or any(len(v)>4096 for k,v in pairs):
        raise HTTPException(400,'Formulario inválido.')
    result = FormData(pairs)
    if len(result.get('username',''))>320 or len(result.get('password',''))>256:
        raise HTTPException(400,'Credenciales inválidas.')
    return result


async def login_limits(request, data):
    await run_in_threadpool(store.rate,'login-ip:'+client_address(request),20,900)
    await run_in_threadpool(store.rate,'login-user:'+data.get('username','').strip().casefold(),10,900)


@router.get('/about')
def public_about():
    return oauth.page('TAIICO CRM en ChatGPT',
        '<p>Consulta tu información de TAIICO CRM desde ChatGPT con tu cuenta del CRM.</p>'
        '<p>Permite consultar tu acceso, pólizas, renovaciones, cobranza MetLife y pendientes. '
        'Cada operación respeta tus permisos y el alcance autorizado. La versión del directorio es de solo lectura. En la integración privada, los seguimientos de cobranza y la asignación de pendientes requieren permisos independientes. La conexión no permite editar pólizas, registrar pagos ni enviar mensajes.</p>'
        '<p>La conexión requiere una cuenta de TAIICO y acceso a esta integración en ChatGPT. '
        'La disponibilidad en el directorio público está en preparación.</p>'
        '<p>No hay compras ni pagos dentro del plugin. Disponibilidad inicial prevista: México.</p>'
        '<p>Publicador: Alberto Alfaro Mendoza.</p>'
        '<p><a href="support">Contactar soporte</a> · <a href="connections">Administrar conexiones</a></p>')


@router.get('/support')
def public_support():
    return oauth.page('Soporte de TAIICO CRM',
        '<p>Contacto: Alberto Alfaro Mendoza.</p>'
        '<p>Correo: <!--email_off--><a href="mailto:alberto.alfaro@taiico.com">alberto.alfaro@taiico.com</a><!--/email_off--><br>'
        'Teléfono: <a href="tel:+525530741488">+52 55 3074 1488</a></p>'
        '<p>Para reportar un problema, indica el paso donde ocurre y el mensaje de error. '
        'No envíes contraseñas, tokens ni datos personales de clientes.</p>'
        '<p>Para retirar el acceso, abre <a href="connections">Mis conexiones</a>, '
        'inicia sesión y revoca la aplicación. Esto no borra las respuestas anteriores en ChatGPT.</p>'
        '<p><a href="about">Acerca de la integración</a></p>')


@router.get('/authorize')
def authorize_get(request: Request):
    if len(request.url.query)>8192 or len(request.query_params) != len(request.query_params.multi_items()):
        raise HTTPException(400,'Solicitud inválida.')
    return oauth.begin_authorization(dict(request.query_params))


@router.post('/authorize')
async def authorize_post(request: Request):
    data = await form(request)
    await login_limits(request,data)
    return await run_in_threadpool(oauth.authorize,data,request.cookies.get(oauth.flow_cookie_name(data.get('tx', ''))) or request.cookies.get(oauth.FLOW_COOKIE))


@router.post('/token')
async def token(request: Request):
    data = await form(request)
    return await run_in_threadpool(oauth.exchange,data)


@router.post('/revoke')
async def revoke(request: Request):
    return await run_in_threadpool(oauth.revoke,await form(request))


@router.get('/connections')
def connections_get(request: Request):
    return oauth.connections(request.cookies.get(oauth.MANAGE_COOKIE))


@router.post('/connections')
async def connections_post(request: Request):
    data = await form(request)
    await login_limits(request,data)
    return await run_in_threadpool(oauth.management_login,data,request.cookies.get(oauth.flow_cookie_name(data.get('tx', ''))) or request.cookies.get(oauth.FLOW_COOKIE))


@router.post('/connections/revoke')
async def connections_revoke(request: Request):
    return await run_in_threadpool(oauth.management_revoke,await form(request),request.cookies.get(oauth.MANAGE_COOKIE))


@router.post('/mcp')
async def mcp_post(request: Request):
    if request.headers.get('content-type','').split(';')[0] != 'application/json':
        raise HTTPException(415,'Se requiere application/json.')
    accept = request.headers.get('accept','')
    if 'application/json' not in accept or 'text/event-stream' not in accept:
        raise HTTPException(406,'Accept debe incluir application/json y text/event-stream.')
    try:
        payload = json.loads(await bounded_body(request))
    except (ValueError,UnicodeDecodeError):
        return protocol.rpc_error(None,-32700,'JSON inválido.',400)
    return await run_in_threadpool(protocol.handle,payload,request.headers.get('authorization'),request.headers.get('mcp-protocol-version'))


@router.api_route('/mcp',methods=['GET','DELETE'])
def mcp_other(request: Request):
    protocol.authenticate(request.headers.get('authorization'))
    return Response(status_code=405,headers={'Allow':'POST'})


def metadata(kind, path):
    cfg = settings()
    scopes=list(SCOPES)+sorted({scope for c in cfg.clients.values() for scope in muse.client_scopes(c)})
    expected = urlsplit(cfg.resource if kind=='resource' else cfg.base).path.strip('/')
    if path != expected:
        raise HTTPException(404,'Metadatos no encontrados.')
    if kind == 'resource':
        return JSONResponse({'resource':cfg.resource,'authorization_servers':[cfg.base],
                             'scopes_supported':scopes,'bearer_methods_supported':['header']})
    return JSONResponse({'issuer':cfg.base,'authorization_response_iss_parameter_supported':True,'authorization_endpoint':cfg.base+'/authorize',
                         'token_endpoint':cfg.base+'/token','revocation_endpoint':cfg.base+'/revoke',
                         'response_types_supported':['code'],'grant_types_supported':['authorization_code','refresh_token'],
                         'code_challenge_methods_supported':['S256'],'token_endpoint_auth_methods_supported':['none'],
                         'revocation_endpoint_auth_methods_supported':['none'],'scopes_supported':scopes})


@metadata_router.get('/.well-known/oauth-protected-resource/{path:path}')
def resource_metadata(path: str):
    return metadata('resource',path)


@metadata_router.get('/.well-known/oauth-authorization-server/{path:path}')
def authorization_metadata(path: str):
    return metadata('authorization',path)

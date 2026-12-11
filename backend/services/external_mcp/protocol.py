"""Stateless Streamable HTTP JSON responses; explicitly scoped MCP tools."""
import json
import time
import threading
import hashlib
import hmac

from fastapi import HTTPException
from fastapi.responses import JSONResponse, Response
from urllib.parse import urlsplit

from services import crm_capabilities as caps
from .config import settings, TOOLS
from . import store, oauth

VERSIONS = ('2025-11-25', '2025-06-18')
_slots = threading.BoundedSemaphore(4)


def challenge():
    cfg = settings()
    metadata = cfg.origin + '/.well-known/oauth-protected-resource' + urlsplit(cfg.resource).path
    return {'WWW-Authenticate':'Bearer resource_metadata="'+metadata+'"'}


def authenticate(authorization):
    if not authorization or not authorization.lower().startswith('bearer ') or len(authorization) > 256:
        raise HTTPException(401,'Se requiere un token de acceso.',headers=challenge())
    raw = authorization[7:]
    with store.transaction() as db:
        token = store.read_secret(db,raw,'access')
        grant = db.execute('SELECT * FROM grants WHERE id=?',(token['grant_id'],)).fetchone() if token else None
    try:
        profile = oauth.live_grant(grant)
    except HTTPException as exc:
        if exc.status_code == 503:
            raise
        raise HTTPException(401,'Token inválido, revocado o vencido.',headers=challenge()) from None
    cursor_key = hmac.new(settings().secret,b'taiico-mcp-pagination-v1',hashlib.sha256).digest()
    return grant, caps.CapabilityContext(profile,'mcp',frozenset(grant['scopes'].split()),cursor_key=cursor_key)


def rpc_error(id, code, message, status=200):
    return JSONResponse({'jsonrpc':'2.0','id':id,'error':{'code':code,'message':message}},status_code=status)


def reply(id, result):
    return JSONResponse({'jsonrpc':'2.0','id':id,'result':result})


def handle(payload, authorization, version):
    grant, context = authenticate(authorization)
    store.rate('mcp:'+grant['id'],60,60)
    if version is not None and version not in VERSIONS:
        raise HTTPException(400,'Versión MCP no admitida.')
    if not isinstance(payload,dict) or payload.get('jsonrpc') != '2.0' or not isinstance(payload.get('method'),str):
        return rpc_error(None,-32600,'Solicitud JSON-RPC inválida.',400)
    id = payload.get('id')
    if 'id' in payload and (type(id) not in (str,int) or (isinstance(id,str) and len(id)>200)):
        return rpc_error(None,-32600,'Identificador inválido.',400)
    method, params = payload['method'], payload.get('params',{})
    if not isinstance(params,dict):
        return rpc_error(id,-32602,'Parámetros inválidos.')
    if 'id' not in payload:
        if method in {'notifications/initialized','notifications/cancelled'}:
            return Response(status_code=202)
        return rpc_error(None,-32600,'Notificación no admitida.',400)
    if method == 'initialize':
        if not isinstance(params.get('protocolVersion'),str) or not isinstance(params.get('clientInfo'),dict) or not isinstance(params.get('capabilities'),dict):
            return rpc_error(id,-32602,'Inicialización inválida.')
        chosen = params['protocolVersion'] if params['protocolVersion'] in VERSIONS else VERSIONS[0]
        return reply(id,{'protocolVersion':chosen,'capabilities':{'tools':{'listChanged':False}},
                         'serverInfo':{'name':'taiico-crm','version':'0.2.0'},
                         'instructions':'Consultas y seguimientos de cobranza con alcance autorizado. Solo añade seguimientos solicitados por el usuario; no envía mensajes ni registra pagos. Reutiliza request_id al reintentar. Respeta meta.warnings y la paginación; primas no equivalen a deuda.'})
    if method == 'ping':
        return reply(id,{})
    if method == 'tools/list':
        if params.get('cursor'):
            return rpc_error(id,-32602,'El catálogo no utiliza cursor.')
        tools = [{'name':c.name,'description':c.description,'inputSchema':c.input_model.model_json_schema(),
                  'annotations':{'readOnlyHint':not c.operation,'destructiveHint':False,'idempotentHint':True,'openWorldHint':False}}
                 for c in caps.available(context) if c.name in TOOLS]
        return reply(id,{'tools':tools})
    if method != 'tools/call':
        return rpc_error(id,-32601,'Método no disponible.')
    name = params.get('name')
    if not isinstance(name,str) or name not in TOOLS:
        with store.transaction() as db:
            store.event(db,'tool_denied','denied',grant)
        return rpc_error(id,-32602,'Herramienta no disponible.')
    if not _slots.acquire(blocking=False):
        raise HTTPException(429,'El servidor está atendiendo otras consultas.',headers={'Retry-After':'5'})
    try:
        result = caps.execute(name,params.get('arguments',{}),context)
        outcome = 'success'
        if name == 'get_my_access':
            result['tools'] = [n for n in result['tools'] if n in TOOLS]
        response = {'content':[{'type':'text','text':json.dumps(result,ensure_ascii=False)}],
                    'structuredContent':result,'isError':False}
    except HTTPException as exc:
        outcome = 'denied' if exc.status_code == 403 else 'error'
        # Do not expose exception details from third-party sources or local paths.
        message = {403:'No tienes el permiso necesario para esta operación.',
                   422:'Argumentos inválidos. Revisa el contrato de la herramienta.',
                   409:('El request_id ya se utilizó con otro contenido. Conserva el original para reintentar; usa uno nuevo solo para un seguimiento distinto.' if name == 'add_receivable_follow_up' else 'La página cambió o expiró. Reinicia la consulta sin cursor.')}.get(exc.status_code,
                   ('No se pudo confirmar el seguimiento. Reintenta con el mismo request_id y contenido.' if name == 'add_receivable_follow_up' else 'No se pudo consultar la fuente. Esto no significa que no existan registros.'))
        response = {'content':[{'type':'text','text':message}],'isError':True}
    except Exception:
        outcome = 'error'
        response = {'content':[{'type':'text','text':('No se pudo confirmar el seguimiento. Reintenta con el mismo request_id y contenido.' if name == 'add_receivable_follow_up' else 'Fuente no disponible. No asumas ausencia de registros.')}],'isError':True}
    finally:
        _slots.release()
    with store.transaction() as db:
        current = db.execute('SELECT * FROM grants WHERE id=?',(grant['id'],)).fetchone()
        if not current or current['revoked'] or current['expires'] <= time.time() or current['scopes'] != grant['scopes']:
            raise HTTPException(401,'Acceso revocado.',headers=challenge())
        store.event(db,'tool:'+name,outcome,grant)
    return reply(id,response)

"""Authorization Code + S256 PKCE for explicitly registered public clients."""
import base64
import hashlib
import hmac
import html
import json
import logging
import re
import time
from urllib.parse import urlencode, urlsplit, parse_qsl

from fastapi import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .config import settings, SCOPES, DIRECTORY_CLIENT, DIRECTORY_SCOPES
from . import store, identity, muse

FLOW_COOKIE = 'taiico_mcp_flow'
MANAGE_COOKIE = 'taiico_mcp_manage'


def oauth_error(name, status=400):
    return JSONResponse({'error': name}, status_code=status)


def headers(response, *, form_redirect=None):
    # Native HTML form POSTs get Origin: null under no-referrer. Keep the
    # real origin for same-origin forms; never leak referrers on OAuth redirects.
    # Chromium checks the OAuth 303 destination against the source form's CSP.
    # Permit only this registered client's callback, never a user-provided URL.
    if form_redirect is not None:
        registered = {uri for client in settings().clients.values() for uri in client['redirect_uris']}
        if form_redirect not in registered:
            raise HTTPException(400, 'Retorno no registrado.')
        target = urlsplit(form_redirect)
        source = target.scheme + '://' + target.netloc + (target.path or '/')
        # Encode characters with CSP syntax meaning, preserving URL separators.
        from urllib.parse import quote
        source = quote(source, safe=':/%[]@-._~')
        form_action = "'self' " + source
    else:
        form_action = "'self'"
    policy = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action " + form_action + "; frame-ancestors 'none'; base-uri 'none'"
    if form_redirect is not None:
        response.headers['Content-Security-Policy'] = policy
    else:
        # Middleware reapplies headers to the response. Keep the callback policy
        # produced by form_page instead of replacing it with self-only.
        response.headers.setdefault('Content-Security-Policy', policy)
    response.headers.update({'Cache-Control':'no-store', 'Pragma':'no-cache',
        'Referrer-Policy':('same-origin' if response.headers.get('content-type','').startswith('text/html') else 'no-referrer'), 'X-Frame-Options':'DENY', 'X-Content-Type-Options':'nosniff',
        })
    return response


def cookie(response, name, value, age=600):
    cfg = settings()
    response.set_cookie(name, value, max_age=age, secure=cfg.secure, httponly=True,
                        samesite='lax', path=urlsplit(cfg.base).path or '/')


def page(title, body, status=200):
    return headers(HTMLResponse('''<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TAIICO · Conexiones</title>
<style>*{box-sizing:border-box}body{font:17px system-ui;background:#f3f6fa;color:#17273a;max-width:620px;margin:6vh auto;padding:24px}main{min-width:0;background:white;padding:28px;border-radius:16px}h1{font-size:clamp(26px,6vw,34px);line-height:1.15;overflow-wrap:anywhere}.brand{display:flex;align-items:center;gap:12px}.brand img{width:64px;height:64px}fieldset{min-width:0;margin-top:24px;border:1px solid #cbd5e1;border-radius:10px}label{display:block;margin:16px 0}input:not([type=checkbox]){display:block;box-sizing:border-box;width:100%;padding:12px;margin-top:6px;font:inherit;border:1px solid #8090a0;border-radius:6px}button{font:inherit;min-height:44px;padding:12px 18px;margin:8px 8px 8px 0;cursor:pointer}small{overflow-wrap:anywhere}li{margin:12px 0;overflow-wrap:anywhere}@media(max-width:480px){body{margin:16px auto;padding:12px}main{padding:20px}button{width:100%;margin:8px 0}fieldset{padding:12px}}</style>
<main><div class="brand"><img src="/logo.png" alt="TAIICO Life Advisors" width="64" height="64"><p>TAIICO CRM</p></div><h1>''' + html.escape(title) + '</h1>' + body + '</main></html>', status_code=status))


def credentials_fields():
    return '<label>Usuario del CRM<input name="username" required maxlength="320" autocomplete="username"></label><label>Contraseña del CRM<input name="password" type="password" required maxlength="256" autocomplete="current-password"></label>'


def flow_cookie_name(tx):
    # Bind each tab's transaction independently; another flow must not replace it.
    return FLOW_COOKIE + '_' + store.digest(tx)[:24]


def form_page(mode, data):
    cfg = settings()
    browser = store.random_token()
    with store.transaction() as db:
        tx = store.put_secret(db, 'form', {'mode':mode, 'browser':store.digest(browser), **data}, 600)
    body = ''
    if mode == 'authorize':
        client = cfg.clients[data['client_id']]
        body += '<p>Conectar <strong>' + html.escape(client['name']) + '</strong> para usar los permisos seleccionados de tu CRM.</p>'
        if data['client_id'] == DIRECTORY_CLIENT:
            body += '<p>Esta conexión solo permite consultas. Tu contraseña permanece en TAIICO. Puedes revocar el acceso en Mis conexiones y la autorización vence en 30 días.</p>'
        elif muse.client_scopes(client):
            body += '<p>Solo se autoriza la función indicada. Muse no podrá consultar expedientes ni enviar WhatsApp desde el CRM. Revoca la conexión en Mis conexiones.</p>'
        else:
            body += '<p>La aplicación podrá consultar los datos autorizados y añadir seguimientos de cobranza o crear y asignar pendientes solo con los permisos correspondientes. No recibirá tu contraseña. La autorización dura hasta 30 días y puedes revocarla en Mis conexiones.</p><small>Retorno: ' + html.escape(data['redirect_uri']) + '</small>'
    body += '<form method="post"><input type="hidden" name="tx" value="' + tx + '">' + credentials_fields()
    if mode == 'authorize':
        if muse.client_scopes(client):
            body += '<p>Autorización individual de 30 días. Si autorizas registros, el texto quedará en el historial de los clientes de cartera directa para los usuarios con acceso al expediente. Revisa cada operación antes de confirmarla.</p><small>Retorno: '+html.escape(data['redirect_uri'])+'</small>'
        else:
            body += '<p>Puedes seleccionar todos los permisos aunque algunos no estén habilitados en tu perfil. El CRM limitará cada consulta y operación a tus permisos vigentes y a tu cartera. Si tu administrador habilita o retira un permiso, el cambio se aplicará también a esta conexión. Las funciones nuevas que no hayas autorizado requerirán una nueva autorización.</p>'
        body += '<fieldset><legend>Permisos que autorizas</legend>'
        for scope in data['scopes']:
            body += '<label><input type="checkbox" name="approved_scope" value="'+html.escape(scope)+'" checked> '+html.escape(muse.LABELS[scope] if scope in muse.LABELS else SCOPES[scope][0])+'</label>'
        body += '</fieldset><button name="decision" value="allow">Autorizar conexión</button><button name="decision" value="deny" formnovalidate>Cancelar</button>'
    else:
        body += '<button>Ver mis conexiones</button>'
    response = page('Autorizar aplicación' if mode == 'authorize' else 'Mis conexiones', body+'</form><p><a href="https://taiico.com/aviso-de-privacidad-de-taiico-crm-y-chatgpt/">Aviso de privacidad del CRM y ChatGPT</a></p>')
    cookie(response, flow_cookie_name(tx), browser)
    if mode == 'authorize':
        headers(response, form_redirect=data['redirect_uri'])
    return response


def _target(data, client_id, cfg):
    # OpenAI's submission portal can omit RFC 8707 resource. The directory
    # client has exactly one audience. Reject any different explicit value.
    return data.get('resource', cfg.resource if client_id == DIRECTORY_CLIENT else None)


def begin_authorization(params):
    cfg = settings()
    client_id, redirect = params.get('client_id'), params.get('redirect_uri')
    client = cfg.clients.get(client_id)
    if not client or redirect not in client['redirect_uris']:
        raise HTTPException(400, 'Aplicación o URL de retorno no registrada.')
    if params.get('response_type') != 'code' or _target(params, client_id, cfg) != cfg.resource:
        raise HTTPException(400, 'Tipo de respuesta o recurso inválido.')
    challenge = params.get('code_challenge', '')
    if params.get('code_challenge_method') != 'S256' or not re.fullmatch(r'[A-Za-z0-9_-]{43}', challenge):
        raise HTTPException(400, 'Se requiere PKCE S256.')
    dedicated=muse.client_scopes(client)
    scopes=sorted(set(params.get('scope',next(iter(dedicated),'profile:read')).split()))
    allowed = DIRECTORY_SCOPES if client_id == DIRECTORY_CLIENT else (dedicated or SCOPES.keys())
    if not scopes or not set(scopes) <= allowed:
        raise HTTPException(400, 'Permisos no admitidos.')
    state = params.get('state', '')
    if len(state) > 2048:
        raise HTTPException(400, 'Estado inválido.')
    return form_page('authorize', {'client_id':client_id, 'redirect_uri':redirect, 'challenge':challenge,
                                  'resource':cfg.resource, 'scopes':scopes, 'state':state})


def form_data(tx, browser, mode):
    with store.transaction() as db:
        row = store.read_secret(db, tx, 'form')
        data = json.loads(row['data']) if row else {}
        if data.get('mode') != mode or not browser or not hmac.compare_digest(data.get('browser',''),store.digest(browser)):
            # Diagnose browser failures without logging cookies, tokens or credentials.
            reason = 'missing_or_expired_transaction' if not row else ('missing_browser_cookie' if not browser else 'browser_binding_mismatch')
            logging.getLogger(__name__).warning('OAuth form rejected: %s', reason)
            raise HTTPException(403, 'Formulario inválido o vencido. Abre nuevamente la conexión.')
    return data


def consume_form(db, tx):
    changed = db.execute('UPDATE secrets SET consumed=1 WHERE hash=? AND consumed=0 AND expires>?',
                         (store.digest(tx), int(time.time()))).rowcount
    if changed != 1:
        raise HTTPException(409, 'El formulario ya fue utilizado.')


def redirect_to(data, **params):
    # Registered redirects are exact-match, never taken from the submitted form.
    values = list(parse_qsl(urlsplit(data['redirect_uri']).query, keep_blank_values=True))
    values.extend(params.items())
    values.append(('iss', settings().base))
    if data['state']:
        values.append(('state',data['state']))
    parsed = urlsplit(data['redirect_uri'])
    destination = parsed._replace(query=urlencode(values)).geturl()
    if data['client_id'] == DIRECTORY_CLIENT:
        # End the credential POST at TAIICO. The portal callback can redirect
        # again to Platform, outside the exact form-action allowlist.
        target = html.escape(destination, quote=True)
        response = headers(HTMLResponse(
            '<!doctype html><html lang="es"><meta charset="utf-8">'
            '<meta name="referrer" content="no-referrer">'
            '<meta http-equiv="refresh" content="0;url=' + target + '">'
            '<title>TAIICO CRM</title><a rel="noreferrer" href="' + target +
            '">Continuar a ChatGPT</a></html>'))
        return response
    return headers(RedirectResponse(destination, status_code=303))


def authorize(form, browser):
    tx = form.get('tx', '')
    data = form_data(tx, browser, 'authorize')
    cfg = settings()
    client = cfg.clients.get(data['client_id'])
    if not client or data['redirect_uri'] not in client['redirect_uris'] or data['resource'] != cfg.resource:
        raise HTTPException(403, 'Esta aplicación ya no está autorizada.')
    if form.get('decision') == 'deny':
        with store.transaction() as db:
            consume_form(db, tx)
        return redirect_to(data, error='access_denied')
    if form.get('decision') != 'allow':
        raise HTTPException(400, 'Decisión inválida.')
    profile, tag = identity.identity(form.get('username',''), form.get('password',''))
    approved = set(form.getlist('approved_scope'))
    # Consent is an upper bound; current CRM permissions are enforced on every tool call.
    if not approved or not approved <= set(data['scopes']):
        raise HTTPException(403, 'Selecciona al menos un permiso solicitado por la aplicación.')
    tag=muse.verify(client,profile,approved,tag)
    grant_id = store.random_token()
    with store.transaction() as db:
        consume_form(db, tx)
        now = int(time.time())
        db.execute('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,0)',
                   (grant_id, profile.username, data['client_id'],cfg.resource,' '.join(sorted(approved)),tag,now,now+86400*30))
        code = store.put_secret(db,'code', {'redirect_uri':data['redirect_uri'], 'challenge':data['challenge']},120,grant_id)
        grant = db.execute('SELECT * FROM grants WHERE id=?',(grant_id,)).fetchone()
        store.event(db, 'authorize', 'allowed', grant)
    return redirect_to(data, code=code)


def live_grant(grant):
    if not grant or grant['revoked'] or grant['expires'] <= time.time():
        raise HTTPException(401, 'Acceso revocado o vencido.')
    cfg = settings()
    if grant['client_id'] not in cfg.clients or grant['resource'] != cfg.resource:
        raise HTTPException(401, 'Aplicación o recurso no autorizado.')
    if grant['client_id'] == DIRECTORY_CLIENT and not set(grant['scopes'].split()) <= DIRECTORY_SCOPES:
        raise HTTPException(401, 'Permisos no disponibles en el directorio.')
    profile, tag = identity.identity(grant['username'])
    tag=muse.verify(cfg.clients[grant['client_id']],profile,grant['scopes'].split(),tag)
    if not hmac.compare_digest(tag, grant['credential_tag']):
        raise HTTPException(401, 'Las credenciales cambiaron; vuelve a conectar la aplicación.')
    return profile


def tokens(db, grant):
    ttl = min(600,grant['expires']-int(time.time()))
    access = store.put_secret(db,'access',{},ttl,grant['id'])
    refresh = store.put_secret(db,'refresh',{},grant['expires']-int(time.time()),grant['id'])
    return headers(JSONResponse({'access_token':access, 'token_type':'Bearer','expires_in':ttl,
                                 'refresh_token':refresh,'scope':grant['scopes']}))


def exchange(form):
    cfg = settings()
    client_id = form.get('client_id','')
    if client_id not in cfg.clients:
        return oauth_error('invalid_client',401)
    if _target(form, client_id, cfg) != cfg.resource:
        return oauth_error('invalid_target')
    kind = {'authorization_code':'code', 'refresh_token':'refresh'}.get(form.get('grant_type'))
    if not kind:
        return oauth_error('unsupported_grant_type')
    raw = form.get('code' if kind=='code' else 'refresh_token','')
    # Directory I/O happens outside the serialized token transaction.
    with store.transaction() as db:
        row = db.execute('SELECT * FROM secrets WHERE hash=? AND kind=?',(store.digest(raw),kind)).fetchone()
        grant = db.execute('SELECT * FROM grants WHERE id=?',(row['grant_id'],)).fetchone() if row else None
    if not row or not grant or grant['client_id'] != client_id:
        return oauth_error('invalid_grant')
    try:
        profile = live_grant(grant)
    except HTTPException as exc:
        return oauth_error('temporarily_unavailable',503) if exc.status_code == 503 else oauth_error('invalid_grant')
    if kind == 'code':
        data = json.loads(row['data'])
        verifier = form.get('code_verifier','')
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        if not re.fullmatch(r'[A-Za-z0-9._~-]{43,128}',verifier) or not hmac.compare_digest(challenge,data['challenge']) or form.get('redirect_uri') != data['redirect_uri']:
            return oauth_error('invalid_grant')
    granted = set(grant['scopes'].split())
    requested = set(form.get('scope',grant['scopes']).split())
    if not requested or not requested <= granted:
        return oauth_error('invalid_scope')
    with store.transaction() as db:
        # Recheck after I/O. A revocation always wins over minting new tokens.
        current = db.execute('SELECT * FROM secrets WHERE hash=?',(store.digest(raw),)).fetchone()
        grant = db.execute('SELECT * FROM grants WHERE id=?',(grant['id'],)).fetchone()
        if grant['revoked'] or grant['expires'] <= time.time() or current['expires'] <= time.time():
            return oauth_error('invalid_grant')
        if current['consumed']:
            db.execute('UPDATE grants SET revoked=1 WHERE id=?',(grant['id'],))
            store.event(db,'token_replay','revoked',grant)
            return oauth_error('invalid_grant')
        db.execute('UPDATE secrets SET consumed=1 WHERE hash=?',(store.digest(raw),))
        db.execute('UPDATE grants SET scopes=? WHERE id=?',(' '.join(sorted(requested)),grant['id']))
        grant = db.execute('SELECT * FROM grants WHERE id=?',(grant['id'],)).fetchone()
        store.event(db,'token_issue','success',grant)
        return tokens(db, grant)


def revoke(form):
    cfg = settings()
    client_id = form.get('client_id','')
    if client_id not in cfg.clients:
        return oauth_error('invalid_client',401)
    with store.transaction() as db:
        row = db.execute('SELECT grant_id FROM secrets WHERE hash=? AND kind IN (\'access\',\'refresh\')', (store.digest(form.get('token','')),)).fetchone()
        grant = db.execute('SELECT * FROM grants WHERE id=? AND client_id=?',(row['grant_id'],client_id)).fetchone() if row else None
        if grant:
            db.execute('UPDATE grants SET revoked=1 WHERE id=?',(grant['id'],))
            store.event(db,'revoke','success',grant)
    return headers(JSONResponse({}))


def management_login(form, browser):
    form_data(form.get('tx',''),browser,'manage')
    profile, tag = identity.identity(form.get('username',''),form.get('password',''))
    with store.transaction() as db:
        consume_form(db,form['tx'])
        token = store.put_secret(db,'manage',{'username':profile.username,'tag':tag,'csrf':store.random_token()},600)
    response = headers(RedirectResponse(settings().base+'/connections',status_code=303))
    cookie(response,MANAGE_COOKIE,token)
    return response


def management_identity(token):
    with store.transaction() as db:
        row = store.read_secret(db,token or '', 'manage')
    if not row:
        raise HTTPException(401,'Vuelve a iniciar sesión para gestionar tus conexiones.')
    data = json.loads(row['data'])
    profile, tag = identity.identity(data['username'])
    if not hmac.compare_digest(tag,data['tag']):
        raise HTTPException(401,'Vuelve a iniciar sesión.')
    return data


def connections(token):
    if not token:
        return form_page('manage',{})
    try:
        data = management_identity(token)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        return form_page('manage',{})
    with store.transaction() as db:
        grants = db.execute('SELECT * FROM grants WHERE username=? AND revoked=0 AND expires>? ORDER BY created DESC',
                            (data['username'],int(time.time()))).fetchall()
    body = '<p>'+html.escape(data['username'])+'</p><p>Revocar bloquea nuevas solicitudes de esta conexión. No elimina datos que la aplicación ya recibió.</p><ul>'
    for g in grants:
        client = settings().clients.get(g['client_id'],{})
        body += '<li><strong>'+html.escape(client.get('name',g['client_id']))+'</strong><br><small>'+html.escape(g['scopes'])+'</small><form method="post" action="'+html.escape(settings().base+'/connections/revoke')+'"><input type="hidden" name="csrf" value="'+data['csrf']+'"><input type="hidden" name="grant_id" value="'+g['id']+'"><button>Revocar acceso</button></form></li>'
    return page('Mis conexiones',body+'</ul>'+('' if grants else '<p>No tienes conexiones activas.</p>'))


def management_revoke(form, token):
    data = management_identity(token)
    if not hmac.compare_digest(data['csrf'],form.get('csrf','')):
        raise HTTPException(403,'Confirmación inválida.')
    with store.transaction() as db:
        grant = db.execute('SELECT * FROM grants WHERE id=? AND username=?',(form.get('grant_id',''),data['username'])).fetchone()
        if not grant:
            raise HTTPException(404,'Conexión no encontrada.')
        db.execute('UPDATE grants SET revoked=1 WHERE id=?',(grant['id'],))
        store.event(db,'user_revoke','success',grant)
    return headers(RedirectResponse(settings().base+'/connections',status_code=303))

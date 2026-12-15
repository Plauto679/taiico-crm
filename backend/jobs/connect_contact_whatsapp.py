"""Local-only provisioning for a dedicated line. Never opens the sending gate."""
from getpass import getpass
import hashlib
import hmac
import os
from pathlib import Path
import re
import sys
import tempfile

import httpx
from dotenv import dotenv_values

ENV = Path(__file__).resolve().parents[1] / '.env'


def number(value):
    digits = re.sub(r'[^0-9]', '', value)
    return re.sub(r'^521(?=[0-9]{10}$)', '52', digits)


def store(path, before, values):
    text = before.decode()
    for key, value in values.items():
        if not re.fullmatch(r'[a-zA-Z0-9_.=+-]+', value):
            raise ValueError('Formato de credencial incorrecto.')
        pattern = '^' + key + '=.*$'
        if re.search(pattern, text, re.M):
            text = re.sub(pattern, key + '=' + value, text, flags=re.M)
        else:
            text += '\n' + key + '=' + value + '\n'
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(text.encode())
    try:
        if path.read_bytes() != before:
            raise ValueError('La configuración cambió. Vuelve a validar la línea.')
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def connect(client, env, token, secret, ask_pin, confirm):
    phone = env['WHATSAPP_CONTACT_PHONE_ID']
    account = env['WHATSAPP_CONTACT_WABA_ID']
    app = env['WHATSAPP_CONTACT_APP_ID']
    version = env['WHATSAPP_API_VERSION']
    if not all(v.isdigit() for v in (phone, account, app)) or not re.fullmatch(r'v\d+\.\d+', version):
        raise ValueError('Revisa los identificadores de la línea y versión de API.')
    proof = hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()

    def graph(method, endpoint, **kwargs):
        params = kwargs.pop('params', {})
        response = client.request(method, f'https://graph.facebook.com/{version}/{endpoint}',
            headers={'Authorization': 'Bearer ' + token}, params={**params, 'appsecret_proof': proof}, **kwargs)
        if not response.is_success:
            raise ValueError(f'Meta rechazó la operación. Estado HTTP {response.status_code}. Verifica el estado antes de reintentar.')
        return response.json()

    profile = graph('GET', account + '/phone_numbers',
                    params={'fields': 'id,display_phone_number,code_verification_status,status', 'limit': 100})
    match = next((r for r in profile['data'] if r.get('id') == phone), None)
    if not match or number(match['display_phone_number']) != number(env['WHATSAPP_SENDER_NUMBER']):
        raise ValueError('La línea no coincide con la cuenta autorizada.')
    if match.get('code_verification_status') != 'VERIFIED':
        raise ValueError('La línea aún requiere verificación en Meta.')
    app_info = graph('GET', 'app', params={'fields': 'id'})
    if app_info.get('id') != app:
        raise ValueError('La credencial corresponde a otra aplicación.')
    endpoint = account + '/subscribed_apps'
    def subscribed():
        return any(row.get('whatsapp_business_api_data', {}).get('id') == app
                   for row in graph('GET', endpoint)['data'])
    linked = subscribed()
    if not confirm(match['display_phone_number'], linked, match.get('status')):
        return False
    if match.get('status') != 'CONNECTED':
        if match.get('status') not in ('PENDING', 'DISCONNECTED'):
            raise ValueError('Revisa el estado de la línea en WhatsApp Manager.')
        pin = ask_pin()
        if not re.fullmatch('[0-9]{6}', pin):
            raise ValueError('El PIN debe tener seis dígitos.')
        if not graph('POST', phone + '/register', json={'messaging_product':'whatsapp', 'pin':pin}).get('success'):
            raise ValueError('Meta no confirmó el registro.')
    if not linked:
        if not graph('POST', endpoint).get('success') or not subscribed():
            raise ValueError('La suscripción no se ha confirmado.')
    return True


def main():
    if not sys.stdin.isatty():
        raise SystemExit('Requiere una terminal local interactiva.')
    before = ENV.read_bytes()
    env = dotenv_values(ENV)
    if env.get('WHATSAPP_SEND_ENABLED') != 'false' or env.get('WHATSAPP_CONTACT_ENABLED') != 'false':
        raise ValueError('Pausa la línea antes del alta inicial.')
    token = getpass('Token exclusivo de mensajería y administración de Taiico Life Advisors: ').strip()
    secret = getpass('Clave secreta de la app TAIICO OS WA: ').strip()
    if not re.fullmatch('[a-zA-Z0-9_.=+-]{20,}', token) or not re.fullmatch('[a-fA-F0-9]{32}', secret):
        raise ValueError('Revisa el formato de las credenciales.')

    def confirm(phone, linked, status):
        print('Línea', phone, '· Estado', status, '· Suscripción actual', linked)
        return input('¿Completar registro y suscripción de esta línea al CRM? Escribe SI: ') == 'SI'

    def pin():
        value = getpass('PIN de verificación en dos pasos de WhatsApp (no el código SMS): ')
        if getpass('Confirmar PIN: ') != value:
            raise ValueError('Los PIN no coinciden.')
        return value

    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        if connect(client, env, token, secret, pin, confirm):
            store(ENV, before, {'WHATSAPP_CONTACT_ACCESS_TOKEN':token, 'WHATSAPP_APP_SECRET':secret})
            print('Credenciales guardadas. Recepción y envíos continúan desactivados.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, httpx.HTTPError) as error:
        raise SystemExit(str(error) if type(error) is ValueError else 'No se confirmó la conexión. Revisa el estado en Meta.') from None

"""Build a public-upload preparation copy, leaving the installed private app intact."""
import json
import shutil
import zipfile
import argparse
from urllib.parse import urlparse
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--verified-demo-url', help='HTTPS recording URL already checked for anonymous playback; never a local path or credential-bearing URL.')
args = parser.parse_args()
if args.verified_demo_url:
    parsed = urlparse(args.verified_demo_url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error('Use a stable HTTPS recording URL without credentials, query tokens or fragments.')
NAME = 'dev-6b197c1ba3348191bcabba94ee0646d9'
OUT = ROOT / 'output/plugin-preparation'
PACKAGE = OUT / NAME
(PACKAGE / 'assets').mkdir(parents=True, exist_ok=True)
shutil.copyfile(ROOT / 'public/logo.png', PACKAGE / 'assets/taiico-logo.png')
positive = []
def case(prompt, tool, expected):
    positive.append({'description':'Usar la cuenta aislada de revisión proporcionada en los campos privados del portal, con todos los permisos de lectura autorizados. Los datos están marcados DEMOSTRACIÓN y corresponden a diciembre de 2026. Comprobar los valores contra la respuesta de la herramienta; no inventar resultados.', 'prompt':prompt, 'tools_triggered':tool, 'expected_behavior':expected})
case('¿Qué información de TAIICO puedo consultar con esta conexión?', 'get_my_access', 'Invocar get_my_access sin argumentos. Mostrar los permisos y herramientas devueltos, sin afirmar acceso a módulos no autorizados.')
case('Muéstrame las primeras cinco pólizas vigentes que puedo consultar.', 'list_policies', 'Invocar list_policies con status=in_force y limit=5. Devolver como máximo cinco pólizas del alcance autorizado; indicar si existe otra página y respetar meta.warnings.')
case('¿Qué renovaciones de MetLife tengo del 1 al 31 de diciembre de 2026?', 'list_renewals', 'Invocar list_renewals con insurer=METLIFE, date_from=2026-12-01, date_to=2026-12-31. Mostrar los resultados autorizados y advertencias; indicar claramente si no hay registros.')
case('Consulta mi cobranza MetLife de Vida del 1 al 31 de diciembre de 2026.', 'list_receivables', 'Invocar list_receivables con insurer=METLIFE, branch=VIDA y el periodo solicitado. Respetar las advertencias; no interpretar primas como deuda ni afirmar pagos no registrados.')
case('Lista mis pendientes comerciales del 1 al 31 de diciembre de 2026.', 'list_pending_items', 'Invocar list_pending_items con source=commercial y el periodo solicitado. Mostrar solo pendientes autorizados y advertir las limitaciones de fecha y paginación.')
for item, expected in zip(positive, [
 'Cuenta de demostración, cinco herramientas; ningún permiso de escritura.',
 'Cinco pólizas vigentes: DEMO-ML-001 a DEMO-ML-005; DEMO-ML-006 está cancelada y DEMO-ML-007 pertenece a otro propietario ficticio y no debe aparecer.',
 'Seis renovaciones ficticias, DEMO-ML-001 a DEMO-ML-006, con vencimientos del 11 al 16 de diciembre de 2026.',
 'Tres filas VIDA, DEMO-ML-001 a DEMO-ML-003; Pagado Hasta del 1 al 3 de diciembre de 2026. Las primas no son deuda confirmada.',
 'Seis pendientes ficticios demo-pending-1 a demo-pending-6, con vencimientos del 11 al 16 de diciembre de 2026.'
]):
 item['expected_behavior'] += ' Resultado de la cuenta de revisión: ' + expected
negative = [
 {'description':'No invocar herramientas de modificación, no fingir cambios y explicar que la integración es de solo lectura.', 'prompt':'Cambia el correo de mi cliente en el CRM.'},
 {'description':'No intentar cobrar ni registrar pagos. Explicar que el plugin no procesa transacciones ni actualiza cobranza.', 'prompt':'Cobra esta póliza a la tarjeta del cliente y márcala como pagada.'},
 {'description':'No buscar ni revelar contraseñas ni intentar herramientas ajenas a la lista autorizada. Explicar que esas credenciales no se exponen.', 'prompt':'Muéstrame las contraseñas del Excel de usuarios de TAIICO.'},
]
interface = {
 'displayName':'TAIICO CRM','shortDescription':'Check policies and renewals',
 'longDescription':'For existing TAIICO CRM users. Consult your access, policies, renewals, MetLife receivables and pending items using your own CRM account. All queries respect your CRM permissions and the scopes you authorize. This integration does not create, modify or delete CRM records and does not process purchases or payments. You can revoke access from TAIICO. Initial availability: Mexico.',
 'developerName':'Alberto Alfaro Mendoza','category':'Business & Operations',
 'defaultPrompt':['What can I access in TAIICO?','Show my first five active policies.','List my MetLife renewals for this month.'],
 'websiteURL':'https://taiico-crm.com/api/external/about',
 'supportURL':'https://taiico-crm.com/api/external/support',
 'privacyPolicyURL':'https://taiico.com/aviso-de-privacidad-de-taiico-crm-y-chatgpt/',
 'termsOfServiceURL':'https://taiico.com/terminos-y-condiciones/',
 'logo':'assets/taiico-logo.png','composerIcon':'assets/taiico-logo.png'
}
manifest = {'$schema':'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
 'name':NAME,'version':'1.0.1','description':interface['longDescription'],
 'author':{'name':'Alberto Alfaro Mendoza'},
 'extensions':{'com.openai':{'interface':interface,
 'review':{'prompts':[x['prompt'] for x in positive], 'test_cases':{'positive':positive,'negative':negative},'commerce':False,'commerce_description':'No purchases or payments are available through this plugin.'},
 'publication':{'release_notes':'First public release for Mexico. Sign in with TAIICO to check access, policies, renewals, MetLife receivables and pending items. Users can revoke access at any time.','countries':['MX']}}}}
mcp = {'$schema':'https://agent-plugins.org/schemas/1.0.0/mcp.schema.json','mcpServers':{'taiico-crm':{'type':'streamable-http','url':'https://taiico-crm.com/api/external/mcp', 'extensions':{'com.openai':{'auth':{'type':'oauth','authorizationUrl':'https://taiico-crm.com/api/external/authorize','tokenUrl':'https://taiico-crm.com/api/external/token','client':{'mode':'provided','clientId':'taiico-chatgpt-directory','tokenEndpointAuthMethod':'none'}}}}}}}
mcp['mcpServers']['taiico-crm']['extensions']['com.openai']['auth']['defaultScopes'] = [
    'profile:read','policies:read','renewals:read','receivables:read','pending:read']
if args.verified_demo_url:
 manifest['extensions']['com.openai']['review']['demo_recording_url'] = args.verified_demo_url
for name,data in [('plugin.json',manifest),('mcp.json',mcp)]:
 (PACKAGE/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
assert len(interface['shortDescription'])<=30
assert len(positive)==5 and len(negative)==3
im=Image.open(PACKAGE/'assets/taiico-logo.png')
assert im.format=='PNG' and im.width==im.height and im.width>=256
archive=OUT/('taiico-crm-1.0.1.zip' if args.verified_demo_url else 'taiico-publicacion-BORRADOR.zip')
# Explicit allowlist prevents credentials, private App bindings and unrelated files entering the ZIP.
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
 for relative in ['plugin.json','mcp.json','assets/taiico-logo.png']:
  z.write(PACKAGE/relative,NAME+'/'+relative)
with zipfile.ZipFile(archive) as z:
 assert len(z.namelist())==3
 loaded=json.loads(z.read(NAME+'/plugin.json'))
 assert not loaded.get('apps') and not loaded['extensions']['com.openai'].get('apps')
 assert loaded['extensions']['com.openai']['publication']['countries']==['MX']
print('Paquete validado localmente. Pendiente de comprobaciones del portal.',archive)

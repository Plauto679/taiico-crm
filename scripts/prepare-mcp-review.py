"""Create an isolated reviewer workbook once; never changes real CRM users."""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from openpyxl import Workbook
from services import auth, mcp_demo

os.umask(0o077)
folder = ROOT / '.runtime/mcp/review'
folder.mkdir(parents=True, exist_ok=True)
path = folder / 'users.xlsx'
credentials_path = folder / 'reviewer-credentials.txt'
if path.exists() or credentials_path.exists():
    raise SystemExit('Already provisioned; refusing to overwrite credentials.')
password = secrets.token_urlsafe(32)
row = {'Usuario': mcp_demo.USERNAME, 'Password': password, 'Rol': 'agente',
       'RFC': 'DEMO-ONLY', 'Promotoria': '', 'Aseguradoras': 'METLIFE',
       **{column: 'Lectura' if module in mcp_demo.MODULES else 'Ninguno'
          for module, column in auth.MODULE_COLUMNS.items()}}
book = Workbook()
book.active.title = 'Usuarios'
book.active.append(list(row))
book.active.append(list(row.values()))
book.save(path)
path.chmod(0o600)
credentials_path.write_text('TAIICO — cuenta exclusiva de revisión con datos ficticios\n'
                            f'Usuario: {mcp_demo.USERNAME}\nContraseña: {password}\n'
                            'Conectar desde ChatGPT; escribir solo en taiico-crm.com.\n'
                            'No adjuntar este archivo al ZIP ni a conversaciones.\n')
credentials_path.chmod(0o600)
os.environ['MCP_REVIEW_USERS_PATH'] = str(path)
mcp_demo.directory()
print('Reviewer workbook created and validated; password kept in private local file.')
print('Workbook:', path)
print('Private credential file:', credentials_path)

"""Prompt locally for portal credentials; never put secrets in shell history."""
import argparse
import os
import tempfile
from getpass import getpass
from pathlib import Path
from dotenv import dotenv_values, set_key


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('portal', choices=['sura', 'metlife-new'])
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / 'backend' / '.env'
    if not path.is_file():
        raise SystemExit('No existe backend/.env.')
    prefix = 'SURA_PORTAL' if args.portal == 'sura' else 'METLIFE_AGENT_PORTAL'
    before = dotenv_values(path)
    username = input('Usuario (Enter conserva el actual): ').strip() or before.get(prefix + '_USERNAME', '')
    password = getpass('Nueva contraseña: ')
    confirmation = getpass('Confirma la contraseña: ')
    if not username or not password or password != confirmation or any(c in username + password for c in '\r\n\x00'):
        raise SystemExit('Datos vacíos, inválidos o contraseñas distintas. No se modificó nada.')
    fd, temporary = tempfile.mkstemp(prefix='.portal-', dir=path.parent)
    temp = Path(temporary)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(path.read_text())
        set_key(temp, prefix + '_USERNAME', username)
        set_key(temp, prefix + '_PASSWORD', password)
        after = dotenv_values(temp)
        assert all(after.get(k) == v for k, v in before.items() if k not in {prefix + '_USERNAME', prefix + '_PASSWORD'})
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    print('Credenciales guardadas. Se usarán en la próxima corrida del proceso.')


if __name__ == '__main__':
    main()

"""Server-only credential resolution. Never pass the result to model context."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from database import PortalAccount, SessionLocal

KEY_PATH = Path(__file__).resolve().parents[2] / "local-secrets" / "portales.key"
CATALOG = {
    "metlife": ("MetLife · Agentes", ("Renovaciones", "Cobranza")),
    "metlife-old": ("MetLife · Portal anterior", ("Renovaciones",)),
    "metlife-quote": ("MetLife · Cotizaciones", ()),
    "sura": ("SURA · Fuerza de ventas", ("Renovaciones",)),
}


class PortalError(ValueError):
    pass


def cipher(*, initialize=False):
    key = os.getenv("PORTAL_ENCRYPTION_KEY", "").encode()
    try:
        if not key:
            if initialize and not KEY_PATH.exists():
                KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with open(KEY_PATH, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                        f.write(Fernet.generate_key())
                except FileExistsError:
                    pass
            key = KEY_PATH.read_bytes().strip()
        return Fernet(key)
    except (OSError, ValueError):
        raise PortalError("Revisa la llave de cifrado de Portales.") from None


def unpack(row):
    try:
        data = json.loads(cipher().decrypt(row.encrypted))
        if data["id"] != row.id:
            raise InvalidToken
        return data
    except InvalidToken:
        raise PortalError("No se pudo descifrar la cuenta. Revisa la llave de Portales.") from None


def save(db, key, name, username, password, code, agents, version, *, url=None):
    row = db.get(PortalAccount, key)
    if (row.version if row else 0) != version:
        raise PortalError("La cuenta cambió. Actualiza la lista e inténtalo de nuevo.")
    if row:
        previous = unpack(row)
        password = password or previous["password"]
        if url is None:
            url = previous.get("url")
    if not password:
        raise PortalError("Ingresa la contraseña.")
    data = dict(id=key, username=username, password=password, code=code, agents=agents)
    if url is not None:
        data["url"] = url
    encrypted = cipher(initialize=db.query(PortalAccount.id).first() is None).encrypt(json.dumps(data).encode())
    if not row:
        row = PortalAccount(id=key)
        db.add(row)
    row.name = name
    row.encrypted = encrypted
    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.flush()


def credentials(key, agent):
    with SessionLocal() as db:
        row = db.get(PortalAccount, key)
        if not row:
            raise PortalError("Configura la cuenta en Portales.")
        data = unpack(row)
        if agent not in CATALOG[key][1] or agent not in data["agents"]:
            raise PortalError("El agente no tiene acceso a esta cuenta en Portales.")
        return data["username"], data["password"]


def enabled(key, agent):
    try:
        credentials(key, agent)
        return True
    except PortalError:
        return False

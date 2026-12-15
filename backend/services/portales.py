from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, HttpUrl, SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from database import PortalAccount, SessionLocal
from services.authorization import require_module_access
from services.portal_urls import DEFAULT_URLS
from services.portal_store import CATALOG, PortalError, save, unpack


def reader(profile=Depends(require_module_access("portales"))):
    if not profile.is_admin:
        raise HTTPException(403, "Solo para administrativos.")
    return profile


def operator(profile=Depends(reader)):
    if not profile.can_operate("portales"):
        raise HTTPException(403, "Necesitas permiso de operación.")


def private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/portales", tags=["portales"], dependencies=[Depends(private)])


class Account(BaseModel):
    name: str = Field(max_length=100)
    url: str | None = None
    username: str = Field(max_length=320)
    password: SecretStr = SecretStr("")
    code: str = Field(default="", max_length=128)
    agents: list[str] = Field(default_factory=list)
    version: int = Field(ge=0)


@router.get("")
def accounts(profile=Depends(reader)):
    with SessionLocal() as db:
        rows = {r.id: r for r in db.query(PortalAccount).order_by(PortalAccount.name)}
        items = []
        for key in dict.fromkeys([*CATALOG, *rows]):
            row = rows.get(key)
            name, options = CATALOG.get(key, (row.name if row else "", ()))
            try:
                data = unpack(row) if row else {}
            except PortalError as exc:
                raise HTTPException(503, str(exc)) from None
            items.append(dict(id=key, name=name, options=options, fixed=key in CATALOG,
                              url=data.get("url", DEFAULT_URLS.get(key, "")),
                              username=data.get("username", ""), code=data.get("code", ""),
                              agents=data.get("agents", []), version=row.version if row else 0,
                              updated=row.updated_at.isoformat() + "Z" if row else None))
        return {"items": items, "edit": profile.can_operate("portales")}


@router.post("/{key}/reveal")
def reveal(key: str, profile=Depends(reader)):
    with SessionLocal() as db:
        row = db.get(PortalAccount, key)
        if not row:
            raise HTTPException(404, "Cuenta no encontrada.")
        try:
            return {"password": unpack(row)["password"]}
        except PortalError as exc:
            raise HTTPException(503, str(exc)) from None


@router.put("/{key}", dependencies=[Depends(operator)])
def update(key: str, body: Account):
    if key == "new" and not body.version:
        key = uuid4().hex
    elif key not in CATALOG and not body.version:
        raise HTTPException(404, "Cuenta no encontrada.")
    name, options = CATALOG.get(key, (body.name.strip(), ()))
    url = body.url.strip() if body.url is not None else None
    if url:
        try:
            if not url.lower().startswith("https://") or any(c.isspace() or c == "\\" for c in url):
                raise ValueError
            parsed = HttpUrl(url)
            if parsed.username or parsed.password or not parsed.host:
                raise ValueError
            url = str(parsed)
        except ValueError:
            raise HTTPException(422, "Usa una dirección HTTPS válida sin usuario ni contraseña.") from None
    secret = body.password.get_secret_value()
    if not name or not body.username.strip() or len(secret) > 4096 or set(body.agents) - set(options):
        raise HTTPException(422, "Revisa el nombre, usuario, contraseña y agentes seleccionados.")
    try:
        with SessionLocal.begin() as db:
            save(db, key, name, body.username.strip(), secret, body.code.strip(),
                 sorted(set(body.agents)), body.version, url=url)
    except PortalError as exc:
        raise HTTPException(409, str(exc)) from None
    except (IntegrityError, StaleDataError):
        raise HTTPException(409, "La cuenta cambió. Actualiza la lista.") from None
    return {"id": key}


@router.delete("/{key}/{version}", dependencies=[Depends(operator)])
def remove(key: str, version: int):
    with SessionLocal.begin() as db:
        if not db.query(PortalAccount).filter_by(id=key, version=version).delete():
            raise HTTPException(409, "La cuenta cambió. Actualiza la lista.")
    return {"removed": True}

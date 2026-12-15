from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from database import CompanyAsset, SessionLocal
from services.authorization import require_module_access

router = APIRouter(prefix="/activos", tags=["activos"])
read = require_module_access("activos")
operate = require_module_access("activos", operation=True)
conflict = "El activo cambió. Actualiza la página antes de continuar."


class Details(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=150)
    category: str = Field(min_length=1, max_length=50)
    serial: str = Field(default="", max_length=100)


class Edit(Details):
    version: int = Field(gt=0)


class Movement(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int = Field(gt=0)
    holder: str | None = Field(min_length=1, max_length=150)
    note: str = Field(default="", max_length=500)


def serialize(asset):
    return dict(id=asset.id, code=asset.code, name=asset.name, category=asset.category,
                serial=asset.serial or "", history=asset.history, version=asset.version)


def find(db, key, version):
    asset = db.get(CompanyAsset, key)
    if not asset:
        raise HTTPException(404, "Activo no encontrado.")
    if asset.version != version:
        raise HTTPException(409, conflict)
    return asset


def save(db, asset, details=None):
    if details:
        asset.name = details.name
        asset.code = details.code.upper()
        asset.category = details.category
        asset.serial = details.serial.upper() or None
    db.add(asset)
    try:
        db.flush()
        result = serialize(asset)
        db.commit()
        return result
    except IntegrityError:
        raise HTTPException(409, "Ya existe un activo con esa clave o identificador.") from None
    except StaleDataError:
        raise HTTPException(409, conflict) from None


@router.get("")
def inventory(profile=Depends(read)):
    with SessionLocal() as db:
        return dict(items=[serialize(a) for a in db.query(CompanyAsset).order_by(CompanyAsset.code)],
                    edit=profile.can_operate("activos"), hr=profile.can_read("rrhh"))


@router.post("", status_code=201)
def create(body: Details, profile=Depends(operate)):
    with SessionLocal() as db:
        return save(db, CompanyAsset(), body)


@router.put("/{key}")
def edit(key: str, body: Edit, profile=Depends(operate)):
    with SessionLocal() as db:
        return save(db, find(db, key, body.version), body)


@router.post("/{key}/movimientos")
def move(key: str, body: Movement, profile=Depends(operate)):
    with SessionLocal() as db:
        asset = find(db, key, body.version)
        previous = asset.history[-1]["holder"] if asset.history else None
        holder = " ".join(body.holder.split()) if body.holder else None
        if (previous or "").casefold() == (holder or "").casefold():
            raise HTTPException(409, "El activo ya está disponible." if not holder
                                else "Elige un responsable diferente al actual.")
        event = dict(holder=holder, note=body.note, by=profile.username,
                     at=datetime.now(timezone.utc).isoformat())
        asset.history = [*asset.history, event]
        return save(db, asset)

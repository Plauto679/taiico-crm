from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy.orm.exc import StaleDataError

from database import CorporateMeeting, SessionLocal
from services.authorization import current_access_profile

router = APIRouter(prefix="/seguimiento-corporativo", tags=["corporativo"])
MEMBERS = frozenset({"alberto.alfaro@taiico.com", "veronica.alfaro@taiico.com",
                     "pamela.alfaro@taiico.com"})


def allowed(profile):
    return profile.username in MEMBERS


def member(request: Request, profile=Depends(current_access_profile)):
    if getattr(request.state, "preview", None) or not allowed(profile):
        raise HTTPException(403, "Acceso restringido.")
    return profile


class Agreement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task: str = Field(min_length=1, max_length=600)
    owner: str = Field(min_length=1, max_length=120)
    due: date
    done: bool = False


class Meeting(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    year: int = Field(ge=1900, le=2200)
    kind: Literal["Asamblea de accionistas", "Consejo familiar", "Consejo de administración"]
    title: str = Field(min_length=1, max_length=180)
    day: date | None = None
    status: Literal["Por programar", "Programada", "Celebrada", "Cancelada"]
    agenda: str = Field(max_length=8000)
    minutes: str = Field(max_length=16000)
    link: HttpUrl | None = None
    agreements: list[Agreement] = Field(max_length=100)

    @field_validator("link")
    @classmethod
    def secure_link(cls, value):
        if value and (value.scheme != "https" or value.username or value.password):
            raise ValueError("Usa un enlace HTTPS sin credenciales")
        return value


class Edit(Meeting):
    version: int = Field(gt=0)


def serialize(row):
    return dict(**row.data, id=row.id, version=row.version)


def save(db, row, payload):
    if payload.status in ("Programada", "Celebrada") and not payload.day:
        raise HTTPException(422, "Indica la fecha de la reunión.")
    row.data = payload.model_dump(mode="json", exclude={"version"})
    db.add(row)
    try:
        db.flush()
        result = serialize(row)
        db.commit()
        return result
    except StaleDataError:
        raise HTTPException(409, "La reunión cambió. Recarga la página.")


@router.get("")
def meetings(profile=Depends(member)):
    with SessionLocal() as db:
        return [serialize(row) for row in db.query(CorporateMeeting).all()]


@router.post("", status_code=201)
def create(payload: Meeting, profile=Depends(member)):
    with SessionLocal() as db:
        return save(db, CorporateMeeting(), payload)


@router.put("/{key}")
def update(key: str, payload: Edit, profile=Depends(member)):
    with SessionLocal() as db:
        row = db.get(CorporateMeeting, key)
        if not row:
            raise HTTPException(404, "Reunión no encontrada.")
        if row.version != payload.version:
            raise HTTPException(409, "La reunión cambió. Recarga la página.")
        return save(db, row, payload)

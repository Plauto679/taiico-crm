from __future__ import annotations

from contextlib import closing
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool
from services import mesa_rules, contact_gmail
from services.authorization import current_access_profile

from services import auth


router = APIRouter(prefix="/accesos", tags=["accesos"])


@router.get("/config")
def get_access_config(profile=Depends(current_access_profile)):
    config = auth.access_modules_configuration()
    if mesa_rules.manages_access(profile):
        with closing(mesa_rules.connect()) as db:
            config['reader'] = mesa_rules.permission_panel(profile, db)
    if contact_gmail.manages(profile):
        config["gmail"]=contact_gmail.permissions(profile)
    return config


class ReaderPermission(BaseModel):
    username: str = Field(min_length=3, max_length=320)
    enabled: StrictBool
    revision: int = Field(ge=0)


@router.put("/lector")
def update_reader_permission(payload: ReaderPermission, profile=Depends(current_access_profile)):
    return mesa_rules.set_permission(profile, payload.username, payload.enabled, payload.revision)


@router.get("/agents")
def get_access_agents():
    try:
        return {"agents": auth.access_agent_options()}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo leer la base de agentes: {exc}") from exc


@router.get("/users")
def get_access_users():
    try:
        return {"users": auth.list_access_users()}
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo leer el archivo de accesos: {exc}",
        ) from exc


@router.post("/users", status_code=201)
def create_access_user(payload: auth.AccessUserPayload):
    try:
        return {"user": auth.save_access_user(payload, create=True)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo crear el usuario: {exc}",
        ) from exc


@router.put("/users/{username}")
def update_access_user(username: str, payload: auth.AccessUserPayload):
    if username.strip().casefold() != payload.username.strip().casefold():
        raise HTTPException(
            status_code=400,
            detail="El usuario de la ruta no coincide con el usuario del formulario",
        )
    try:
        return {"user": auth.save_access_user(payload, create=False)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo actualizar el usuario: {exc}",
        ) from exc


@router.delete("/users/{username}")
def remove_access_user(username: str):
    try:
        auth.delete_access_user(username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo eliminar el usuario: {exc}",
        ) from exc
    return {"success": True}


@router.put("/gmail")
def update_gmail_permission(payload: ReaderPermission, profile=Depends(current_access_profile)):
    return contact_gmail.set_permission(profile, payload.username, payload.enabled, payload.revision)

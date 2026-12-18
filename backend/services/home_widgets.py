from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from database import AgentAction, HomeWidgetPreference, SessionLocal
from services.auth import AccessProfile, MODULES
from services.authorization import current_access_profile
from services.mesa_access import mesa_visible
from services import mesa_rules, impersonation, corporativo


router = APIRouter(prefix="/home-widgets", tags=["home-widgets"])
WIDGET_MODULES = tuple(module for module in MODULES if module != "inicio") + ("mesa_control", "mesa_lector", "suplantacion", "corporativo")


def allowed_widgets(profile: AccessProfile) -> list[str]:
    return [module for module in WIDGET_MODULES
            if (corporativo.allowed(profile) if module == "corporativo" else
                impersonation.allowed(profile) if module == "suplantacion" else
                mesa_rules.allowed(profile) if module == "mesa_lector" else
                mesa_visible(profile) if module == "mesa_control" else profile.can_read(module))]


def selected_widgets(profile: AccessProfile, preference: HomeWidgetPreference | None) -> list[str]:
    allowed = set(allowed_widgets(profile))
    if preference is None:
        return [module for module in WIDGET_MODULES if module in allowed]
    return [module for module in preference.module_keys if module in allowed]


class HomeWidgetPayload(BaseModel):
    module_keys: list[str] = Field(max_length=len(WIDGET_MODULES))


@router.get("")
def get_home_widgets(profile: AccessProfile = Depends(current_access_profile)):
    db = SessionLocal()
    try:
        preference = db.get(HomeWidgetPreference, profile.username)
        return {
            "allowed": allowed_widgets(profile),
            "selected": selected_widgets(profile, preference),
            "customized": preference is not None,
        }
    finally:
        db.close()


@router.put("")
def set_home_widgets(
    payload: HomeWidgetPayload,
    profile: AccessProfile = Depends(current_access_profile),
):
    allowed = set(allowed_widgets(profile))
    if len(payload.module_keys) != len(set(payload.module_keys)):
        raise HTTPException(status_code=422, detail="No repitas tarjetas en Inicio")
    if any(module not in allowed for module in payload.module_keys):
        raise HTTPException(status_code=403, detail="Solo puedes agregar módulos a los que tienes acceso")
    db = SessionLocal()
    try:
        preference = db.get(HomeWidgetPreference, profile.username)
        if preference is None:
            preference = HomeWidgetPreference(username=profile.username, module_keys=payload.module_keys)
            db.add(preference)
        else:
            preference.module_keys = payload.module_keys
        db.commit()
        return {"allowed": allowed_widgets(profile), "selected": payload.module_keys, "customized": True}
    finally:
        db.close()


# Keep the existing module selection as the migration source; a version marker
# distinguishes an explicitly empty unified board from the old preferences.
LAYOUT_VERSION = '__home_layout_v2__'


def dashboard_catalog(profile):
    from services.dashboards import allowed
    return allowed(profile) if profile.can_read('dashboards') else []


def size_preference(db, username):
    return db.query(AgentAction).filter(
        AgentAction.action_type == 'home_layout_sizes',
        AgentAction.input_payload['actor'].as_string() == username,
    ).order_by(AgentAction.created_at.desc(), AgentAction.id.desc()).first()


def home_layout(profile, preference, db):
    catalog = dashboard_catalog(profile)
    allowed = allowed_widgets(profile) + ['indicator:' + widget['id'] for widget in catalog]
    if preference is not None and LAYOUT_VERSION in preference.module_keys:
        selected = [key for key in preference.module_keys if key in allowed]
    else:
        from services.dashboards import preferences
        indicators = preferences(profile)['selected'] if catalog else []
        selected = ['indicator:' + key for key in indicators] + selected_widgets(profile, preference)
    row = size_preference(db, profile.username)
    stored_sizes = (row.output_payload or {}).get('sizes', {}) if row else {}
    sizes = {key: stored_sizes.get(key, 'medium' if key.startswith('indicator:') else 'compact') for key in selected}
    dimensions = (row.output_payload or {}).get('dimensions', {}) if row else {}
    dimensions = {key: value for key, value in dimensions.items() if key in selected}
    return {'allowed': allowed, 'selected': selected, 'indicators': catalog, 'sizes': sizes, 'dimensions': dimensions,
            'customized': preference is not None}


class TileDimensions(BaseModel):
    columns: int = Field(ge=1, le=4, strict=True)
    height: int = Field(ge=208, le=1200, strict=True)


class HomeLayoutPayload(BaseModel):
    items: list[str] = Field(max_length=100)
    sizes: dict[str, Literal['compact', 'medium', 'wide']] | None = Field(default=None, max_length=100)
    dimensions: dict[str, TileDimensions] | None = Field(default=None, max_length=100)


@router.get('/layout')
def get_home_layout(profile: AccessProfile = Depends(current_access_profile)):
    with SessionLocal() as db:
        return home_layout(profile, db.get(HomeWidgetPreference, profile.username), db)


@router.put('/layout')
def set_home_layout(payload: HomeLayoutPayload, profile: AccessProfile = Depends(current_access_profile)):
    allowed = set(allowed_widgets(profile)) | {'indicator:' + w['id'] for w in dashboard_catalog(profile)}
    if len(set(payload.items)) != len(payload.items):
        raise HTTPException(422, 'No repitas elementos en Inicio')
    if any(key not in allowed for key in payload.items):
        raise HTTPException(403, 'Solo puedes agregar elementos a los que tienes acceso')
    if any(key not in payload.items for values in (payload.sizes, payload.dimensions) if values is not None for key in values):
        raise HTTPException(422, 'Solo puedes cambiar el tamaño de elementos incluidos en el tablero')
    with SessionLocal() as db:
        preference = db.get(HomeWidgetPreference, profile.username)
        if preference is None:
            preference = HomeWidgetPreference(username=profile.username)
            db.add(preference)
        preference.module_keys = [LAYOUT_VERSION, *payload.items]
        if payload.sizes is not None or payload.dimensions is not None:
            size_row = size_preference(db, profile.username)
            if size_row is None:
                size_row = AgentAction(agent_name='home', action_type='home_layout_sizes', status='completed',
                    description='Tamaños del tablero de Inicio', input_payload={'actor': profile.username})
                db.add(size_row)
            values = dict(size_row.output_payload or {})
            if payload.sizes is not None:
                values['sizes'] = payload.sizes
            if payload.dimensions is not None:
                values['dimensions'] = {key: value.model_dump() for key, value in payload.dimensions.items()}
            size_row.output_payload = values
        db.commit()
        return home_layout(profile, preference, db)

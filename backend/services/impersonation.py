"""Owner-only, time-limited, read-only view of another CRM profile."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from services import auth
from services.authorization import current_access_profile
from services.login_security import login_rate_limiter, secure_cookie_for
from services.session_auth import COOKIE_NAME, create_session_token, session_idle_seconds, session_claims

OWNER = "alberto.alfaro@taiico.com"
router = APIRouter(prefix="/suplantacion", tags=["suplantacion"])


def allowed(profile):
    return (profile.username == OWNER and profile.is_central_admin
            and profile.can_operate("accesos"))


def valid_owner():
    try:
        return auth.registered_user(OWNER) and allowed(auth.get_access_profile(OWNER))
    except KeyError:
        return False


async def restrict_preview(request: Request, call_next):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        try:
            claims = session_claims(token)
        except HTTPException:
            # Public routes and normal authentication handle absent/expired sessions.
            claims = {}
        target = claims.get("preview")
        if target:
            request.state.preview = target
            path = request.url.path
            if path not in {"/logout", "/login"}:
                if claims["sub"] != OWNER or not valid_owner():
                    return JSONResponse({"detail": "Acceso revocado"}, status_code=401)
                if path != "/suplantacion/salir":
                    if not auth.registered_user(target):
                        return JSONResponse({"detail": "Usuario no disponible"}, status_code=401)
                    if request.method not in {"GET", "HEAD", "OPTIONS"} and path != "/session/refresh":
                        return JSONResponse({"detail": "Suplantación es de solo lectura. Vuelve a tu cuenta para hacer cambios."}, status_code=403)
    return await call_next(request)


def switch(request, response, target=None):
    if request.headers.get("x-requested-with") != "TAIICO" or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403, "Solicitud no autorizada")
    response.set_cookie(COOKIE_NAME, create_session_token(OWNER, preview=target),
                        max_age=min(900, session_idle_seconds()) if target else session_idle_seconds(),
                        httponly=True, samesite="lax", secure=secure_cookie_for(request), path="/")
    return {"success": True}


@router.get("")
def directory(profile=Depends(current_access_profile)):
    if not allowed(profile):
        raise HTTPException(403, "Acceso exclusivo de administración central")
    return [{"username": p.username, "role": p.role, "promotorias": p.promotorias}
            for p in sorted(auth.list_access_profiles(), key=lambda p: p.username)
            if p.username != OWNER and auth.registered_user(p.username)]


class Selection(BaseModel):
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)


@router.post("/iniciar")
def start(payload: Selection, request: Request, response: Response, profile=Depends(current_access_profile)):
    if not allowed(profile) or getattr(request.state, "preview", None):
        raise HTTPException(403, "Acceso no autorizado")
    key = login_rate_limiter.key(request, OWNER)
    login_rate_limiter.check(key)
    if not auth.verify_credentials(OWNER, payload.password):
        login_rate_limiter.record_failure(key)
        raise HTTPException(403, "Comprueba tu contraseña de administrador")
    login_rate_limiter.clear(key)
    target = payload.username.strip().casefold()
    if target == OWNER or not auth.registered_user(target):
        raise HTTPException(400, "Selecciona otra cuenta registrada")
    try:
        auth.get_access_profile(target)
    except KeyError:
        raise HTTPException(400, "Cuenta sin perfil de acceso")
    return switch(request, response, target)


@router.post("/salir")
def stop(request: Request, response: Response):
    claims = session_claims(request.cookies.get(COOKIE_NAME, ""))
    if not claims.get("preview") or claims["sub"] != OWNER or not valid_owner():
        raise HTTPException(403, "No hay una suplantación activa")
    return switch(request, response)

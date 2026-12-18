from contextlib import asynccontextmanager
import os
import time

from fastapi import BackgroundTasks, FastAPI, HTTPException, Depends, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from services import corporativo, activos, portales, impersonation
from services import expediente_api
from services import dashboards, polizas, cobranza, renovaciones, cumpleanos, cumpleanos_agentes, agentes, cartera, auth, clientes, ingestion, drive_sources, renewal_ingestion, renewal_agent_api, client_email_directory, whatsapp, pendientes, mail_configuration, automatic_mails, recluta, password_management, base_loads, accesos, cotizaciones, audit_logs, rrhh, campanas, finanzas, gestion_comercial, time_machine, prospectadores, cobranza_prospectadores, home_widgets
from services.agent_scope import profile_allows_insurer
from services import agent_statements, renewal_mail_drafts
from services import sura_emision, contact_history, ai_observation, contact_gmail
from services.mesa_access import mesa_visible
from services import mesa_rules
from services.login_security import login_rate_limiter, secure_cookie_for
from services.authorization import current_access_profile, require_module_access
from services.session_auth import (
    COOKIE_NAME,
    create_session_token,
    current_username,
    session_idle_seconds,
)
from pydantic import BaseModel, Field
from database import engine
from services.performance import begin_request, end_request, install_sqlalchemy_timing, log_request, server_timing

is_production = os.getenv("TAIICO_ENV", "development").strip().casefold() == "production"


@asynccontextmanager
async def lifespan(app):
    from services import mesa_dispatch
    stop_mesa = mesa_dispatch.start_worker()
    stop = ai_observation.start_worker()
    stop_gmail = contact_gmail.start_worker()
    stop_policy = policy_self_service.start_worker()
    try:
        yield
    finally:
        stop.set()
        stop_policy.set()
        stop_gmail.set()
        stop_mesa.set()


app = FastAPI(
    lifespan=lifespan,
    title="TAIICO CRM API",
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type", "X-Requested-With", "MCP-Protocol-Version"],
    expose_headers=["WWW-Authenticate"],
)

install_sqlalchemy_timing(engine)


@app.middleware("http")
async def measure_request_performance(request: Request, call_next):
    token, metrics = begin_request()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        total_ms = (time.perf_counter() - metrics.started_at) * 1000
        measured_ms = sum(metrics.timings_ms.values())
        metrics.timings_ms["processing"] = max(0.0, total_ms - measured_ms)
        response.headers["Server-Timing"] = server_timing(metrics, total_ms)
        response.headers["X-Request-ID"] = metrics.request_id
        return response
    finally:
        total_ms = (time.perf_counter() - metrics.started_at) * 1000
        log_request(metrics=metrics, method=request.method, path=request.url.path, status=status_code, total_ms=total_ms)
        end_request(token)


@app.middleware("http")
async def audit_mutations(request: Request, call_next):
    if not audit_logs.should_audit(request):
        return await call_next(request)
    username, payload = await audit_logs.capture_request(request)
    if request.url.path == "/suplantacion/salir":
        payload = {"username": getattr(request.state, "preview", None)}
    try:
        response = await call_next(request)
    except Exception:
        if username:
            audit_logs.record_event(request, username, payload, 500)
        raise
    if username:
        audit_logs.record_event(request, username, payload, response.status_code)
    return response


@app.middleware("http")
async def prevent_sensitive_response_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path != "/":
        response.headers["Cache-Control"] = "no-store"
    return response

class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=8, max_length=256)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


@app.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response):
    username = payload.username.strip().casefold()
    rate_limit_key = login_rate_limiter.key(request, username)
    login_rate_limiter.check(rate_limit_key)
    if auth.verify_credentials(username, payload.password):
        login_rate_limiter.clear(rate_limit_key)
        response.set_cookie(
            COOKIE_NAME,
            create_session_token(username),
            max_age=session_idle_seconds(),
            httponly=True,
            samesite="lax",
            secure=secure_cookie_for(request),
            path="/",
        )
        return {"success": True, "username": username, "message": "Login successful"}
    login_rate_limiter.record_failure(rate_limit_key)
    raise HTTPException(status_code=401, detail="Invalid credentials")


def deliver_password_reset_email(email: str) -> None:
    try:
        password_management.request_password_reset(email)
    except Exception as exc:
        # Never reveal whether an address is registered or whether SMTP failed.
        print(f"Password reset email unavailable: {type(exc).__name__}: {exc}")


@app.post("/password/forgot")
async def forgot_password(
    payload: PasswordResetRequest,
    request: Request,
    background_tasks: BackgroundTasks,
):
    email = payload.email.strip().casefold()
    rate_limit_key = login_rate_limiter.key(request, f"password-reset:{email}")
    login_rate_limiter.check(rate_limit_key)
    login_rate_limiter.record_failure(rate_limit_key)
    # SMTP can take longer than the reverse proxy timeout. Send after returning
    # the response so a successfully accepted request is never shown as HTTP 500.
    background_tasks.add_task(deliver_password_reset_email, email)
    return {
        "success": True,
        "message": "Email de restablecimiento enviado con éxito.",
    }


@app.post("/password/reset")
async def reset_password(payload: PasswordResetConfirmRequest):
    try:
        password_management.consume_reset_token(payload.token, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"success": True, "message": "Contraseña actualizada"}


@app.post("/password/change")
async def change_password(
    payload: PasswordChangeRequest,
    username: str = Depends(current_username),
):
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=400,
            detail="La contraseña nueva debe ser diferente a la actual",
        )
    try:
        password_management.change_password(
            username,
            payload.current_password,
            payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"success": True, "message": "Contraseña actualizada"}


@app.get("/session")
async def session(request: Request, profile=Depends(current_access_profile)):
    return {
        "authenticated": True,
        "preview": getattr(request.state, "preview", None),
        "username": profile.username,
        "role": profile.role,
        "promotorias": profile.promotorias,
        "rfc": profile.rfc,
        "aseguradoras": profile.aseguradoras,
        "allowed_insurers": [value for value in ("Metlife", "SURA", "AARCO_AXA", "Promotoria SURA") if profile_allows_insurer(profile, value)],
        "module_permissions": {**profile.module_permissions,
                               "corporativo": "operacion" if corporativo.allowed(profile) and not getattr(request.state, "preview", None) else "ninguno",
                               "suplantacion": "lectura" if impersonation.allowed(profile) else "ninguno",
                               "mesa_lector": "operacion" if mesa_rules.allowed(profile) else "ninguno",
                               "inteligencia": "operacion" if ai_observation.permitted(profile) else "ninguno"},
        "mesa_access": mesa_visible(profile),
        "central_admin": profile.is_central_admin,
    }


@app.post("/session/refresh")
async def refresh_session(
    request: Request,
    response: Response,
    username: str = Depends(current_username),
):
    if getattr(request.state, "preview", None):
        return {"authenticated": True, "username": username, "preview": username, "expires": impersonation.session_claims(request.cookies[COOKIE_NAME])["exp"]}
    response.set_cookie(
        COOKIE_NAME,
        create_session_token(username),
        max_age=session_idle_seconds(),
        httponly=True,
        samesite="lax",
        secure=secure_cookie_for(request),
        path="/",
    )
    return {"authenticated": True, "username": username}


@app.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _username: str = Depends(current_username),
):
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie_for(request),
    )
    return {"success": True}

@app.get("/")
def read_root():
    return {"status": "ok", "message": "TAIICO CRM Backend is running"}

app.include_router(cobranza.router, dependencies=[Depends(require_module_access("cobranza"))])
app.include_router(home_widgets.router)
from services import contact_cases
app.include_router(contact_cases.router)
app.include_router(contact_history.router)
app.include_router(contact_gmail.router)
from services import contact_whatsapp
app.include_router(contact_whatsapp.router)
from services import policy_self_service
app.include_router(policy_self_service.router)
app.include_router(ai_observation.router)
app.include_router(renovaciones.router, dependencies=[Depends(require_module_access("renovaciones"))])
app.include_router(cumpleanos.router, dependencies=[Depends(require_module_access("cumpleanos"))])
app.include_router(cumpleanos_agentes.router, dependencies=[Depends(require_module_access("cumpleanos_agentes"))])
app.include_router(agentes.router, dependencies=[Depends(require_module_access("agentes"))])
app.include_router(cartera.router, dependencies=[Depends(require_module_access("cartera"))])
app.include_router(sura_emision.router)
app.include_router(agent_statements.router, dependencies=[Depends(require_module_access("estados_agentes"))])
app.include_router(prospectadores.router, dependencies=[Depends(require_module_access("prospectadores"))])
app.include_router(cobranza_prospectadores.router, dependencies=[Depends(require_module_access("cobranza_prospectadores"))])
app.include_router(clientes.router, dependencies=[Depends(require_module_access("clientes"))])
app.include_router(ingestion.router, dependencies=[Depends(require_module_access("cobranza", operation=True))])
app.include_router(drive_sources.router, dependencies=[Depends(require_module_access("cobranza", operation=True))])
app.include_router(renewal_ingestion.router, dependencies=[Depends(require_module_access("renovaciones", operation=True))])
app.include_router(renewal_agent_api.router)
app.include_router(client_email_directory.router, dependencies=[Depends(require_module_access("clientes"))])
app.include_router(whatsapp.router, dependencies=[Depends(require_module_access("renovaciones", operation=True))])
app.include_router(expediente_api.router)
app.include_router(pendientes.router, dependencies=[Depends(require_module_access("pendientes"))])
app.include_router(portales.router)
app.include_router(corporativo.router)
app.include_router(activos.router)
app.include_router(mail_configuration.router, dependencies=[Depends(require_module_access("configuracion_mail"))])
app.include_router(automatic_mails.router, dependencies=[Depends(require_module_access("mails_automaticos"))])
app.include_router(recluta.router, dependencies=[Depends(require_module_access("recluta"))])
app.include_router(base_loads.router, dependencies=[Depends(require_module_access("carga_bases", operation=True))])
app.include_router(accesos.router, dependencies=[Depends(require_module_access("accesos", operation=True))])
app.include_router(cotizaciones.public_router)
app.include_router(cotizaciones.router, dependencies=[Depends(require_module_access("cotizaciones"))])
app.include_router(impersonation.router)
app.middleware("http")(impersonation.restrict_preview)
app.include_router(audit_logs.router, dependencies=[Depends(require_module_access("logs"))])
app.include_router(rrhh.router, dependencies=[Depends(require_module_access("rrhh"))])
app.include_router(campanas.router, dependencies=[Depends(require_module_access("campanas"))])
app.include_router(finanzas.router, dependencies=[Depends(require_module_access("finanzas"))])
app.include_router(gestion_comercial.router, dependencies=[Depends(require_module_access("gestion_comercial"))])
app.include_router(time_machine.router)


# Plauto uses the same session and authorization layer as the CRM modules.
from services import plauto
app.include_router(plauto.router)
from services import mesa_control
app.include_router(mesa_control.router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=7777)

from services.campaign_surveys import router as survey_router
app.include_router(survey_router)

# Website intake authenticates the WordPress webhook; inbox routes enforce CRM scope.
from services import lead_capture
app.include_router(lead_capture.router)

# Private organic social editorial workspace.
from services import social_media
social_media.init_schema()
from services import social_results
social_results.init_schema()
app.include_router(social_media.router)

app.include_router(polizas.router)

app.include_router(dashboards.router)

app.include_router(renewal_mail_drafts.router)

# Evidence-backed reimbursement comparison, scoped by pending permissions.
from services import pending_payments
app.include_router(pending_payments.router)

from services import renewal_expediente
app.include_router(renewal_expediente.router)

# External MCP has its own token authorization; CRM cookies do not authorize tools.
from services.external_mcp import router as external_mcp_router, metadata_router as external_mcp_metadata
app.include_router(external_mcp_router)
app.include_router(external_mcp_metadata)

@app.middleware("http")
async def external_mcp_security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/external/", "/.well-known/oauth-")):
        from services.external_mcp.oauth import headers
        headers(response)
        if request.url.path == '/external/mcp' and response.status_code >= 400:
            import logging
            logging.getLogger('taiico.mcp').warning('MCP HTTP rejected: status=%s', response.status_code)
    return response

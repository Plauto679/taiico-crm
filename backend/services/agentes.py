from __future__ import annotations

import copy
import datetime as dt
import hashlib
import io
import json
import os
import threading
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from pydantic import BaseModel, Field

from services.agent_communications import apply_preferences, set_preference, sync_identity
from services.auth import AccessProfile
from services.authorization import (
    profile_allows_promotoria,
    require_module_access,
    require_promotoria_access,
)
from services.data_cache import data_cache
from services.metlife_agent_directory import (
    AGENTS_FILE_ID_ENV,
    DEFAULT_AGENTS_FILE_ID,
    clear_agent_directory_cache,
    normalize_agent_key,
    normalize_agent_match_key,
)
from services.pendientes import _download_workbook
from services.agent_scope import normalize_rfc, profile_allows_insurer, resolve_agent_scope


router = APIRouter(prefix="/agentes", tags=["agentes"])
_write_lock = threading.RLock()

SHEET_NAME = "Datos"
SOURCE_COLUMNS = {
    "nombres": "Nombres",
    "apellido_paterno": "Apellido_Paterno",
    "apellido_materno": "Apellido_Materno",
    "clave_arranque": "CLAVE_ARRANQUE",
    "clave_definitiva": "CLAVE_DEFINITIVA",
    "promotoria": "Promotoria",
    "rfc": "RFC",
    "telefono_particular": "Telefono_Particular",
    "correo_personal": "Correo_Personal",
    "inicio_vigencia_cedula": "Inicio_Vigencia_Cedula",
    "fin_vigencia_cedula": "Fin_Vigencia_Cedula",
    "clasificacion_comercial": "Clasificación Comercial",
    "estatus_met": "Estatus_Met",
}
REQUIRED_COLUMNS = set(SOURCE_COLUMNS.values()) | {"Nombre"}


class AgentFields(BaseModel):
    nombres: str = Field(min_length=1, max_length=160)
    apellido_paterno: str = Field(default="", max_length=100)
    apellido_materno: str = Field(default="", max_length=100)
    clave_arranque: str = Field(default="", max_length=50)
    clave_definitiva: str = Field(default="", max_length=50)
    promotoria: str = Field(min_length=1, max_length=100)
    rfc: str = Field(default="", max_length=20)
    telefono_particular: str = Field(default="", max_length=40)
    correo_personal: str = Field(default="", max_length=320)
    inicio_vigencia_cedula: dt.date | None = None
    fin_vigencia_cedula: dt.date | None = None
    clasificacion_comercial: str = Field(default="", max_length=120)
    estatus_met: str = Field(default="", max_length=100)


class CreateAgentPayload(AgentFields):
    version: str = Field(min_length=64, max_length=64)


class UpdateAgentPayload(AgentFields):
    version: str = Field(min_length=64, max_length=64)
    fingerprint: str = Field(min_length=64, max_length=64)


@dataclass(frozen=True)
class WorkbookContext:
    workbook: object
    sheet: object
    columns: dict[str, int]


def _file_id() -> str:
    return os.getenv(AGENTS_FILE_ID_ENV, "").strip() or DEFAULT_AGENTS_FILE_ID


def _source_url() -> str:
    return f"https://drive.google.com/file/d/{_file_id()}/view"


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _date_to_iso(value: object, *, epoch: dt.datetime | None = None) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (int, float)) and epoch is not None:
        try:
            parsed = from_excel(value, epoch=epoch)
            return (parsed.date() if isinstance(parsed, dt.datetime) else parsed).isoformat()
        except (TypeError, ValueError, OverflowError):
            return ""
    text = _clean_text(value).split(" ", 1)[0]
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return ""


def _workbook_context(workbook_bytes: bytes) -> WorkbookContext:
    workbook = load_workbook(io.BytesIO(workbook_bytes))
    sheet = workbook[SHEET_NAME] if SHEET_NAME in workbook.sheetnames else workbook.active
    columns = {
        _clean_text(cell.value): cell.column
        for cell in sheet[1]
        if _clean_text(cell.value)
    }
    missing = sorted(REQUIRED_COLUMNS.difference(columns))
    if missing:
        raise ValueError("La base de agentes no contiene: " + ", ".join(missing))
    return WorkbookContext(workbook=workbook, sheet=sheet, columns=columns)


def _serialized_row(sheet, row_number: int) -> list[str]:
    serialized: list[str] = []
    for cell in sheet[row_number]:
        value = cell.value
        if isinstance(value, (dt.datetime, dt.date)):
            serialized.append(value.isoformat())
        else:
            serialized.append(_clean_text(value))
    return serialized


def _row_fingerprint(sheet, row_number: int) -> str:
    payload = json.dumps(
        _serialized_row(sheet, row_number),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _agent_from_row(context: WorkbookContext, row_number: int) -> dict:
    sheet = context.sheet
    columns = context.columns
    get = lambda source: sheet.cell(row_number, columns[source]).value
    names = [_clean_text(get(SOURCE_COLUMNS[field])) for field in (
        "nombres", "apellido_paterno", "apellido_materno"
    )]
    full_name = " ".join(value for value in names if value) or _clean_text(get("Nombre"))
    return {
        "row_number": row_number,
        "fingerprint": _row_fingerprint(sheet, row_number),
        "nombre": full_name,
        "nombres": names[0],
        "apellido_paterno": names[1],
        "apellido_materno": names[2],
        "clave_arranque": normalize_agent_key(get(SOURCE_COLUMNS["clave_arranque"])),
        "clave_definitiva": normalize_agent_key(get(SOURCE_COLUMNS["clave_definitiva"])),
        "promotoria": _clean_text(get(SOURCE_COLUMNS["promotoria"])),
        "rfc": _clean_text(get(SOURCE_COLUMNS["rfc"])).upper().replace(" ", ""),
        "telefono_particular": _clean_text(get(SOURCE_COLUMNS["telefono_particular"])),
        "correo_personal": _clean_text(get(SOURCE_COLUMNS["correo_personal"])).lower(),
        "inicio_vigencia_cedula": _date_to_iso(
            get(SOURCE_COLUMNS["inicio_vigencia_cedula"]), epoch=context.workbook.epoch
        ),
        "fin_vigencia_cedula": _date_to_iso(
            get(SOURCE_COLUMNS["fin_vigencia_cedula"]), epoch=context.workbook.epoch
        ),
        "clasificacion_comercial": _clean_text(
            get(SOURCE_COLUMNS["clasificacion_comercial"])
        ),
        "estatus_met": _clean_text(get(SOURCE_COLUMNS["estatus_met"])),
    }


def build_agent_directory(workbook_bytes: bytes, *, can_operate: bool = False) -> dict:
    context = _workbook_context(workbook_bytes)
    agents = []
    for row_number in range(2, context.sheet.max_row + 1):
        if not any(_clean_text(cell.value) for cell in context.sheet[row_number]):
            continue
        agents.append(_agent_from_row(context, row_number))
    agents.sort(key=lambda row: (row["nombre"].casefold(), row["row_number"]))
    return {
        "version": hashlib.sha256(workbook_bytes).hexdigest(),
        "can_operate": can_operate,
        "source_url": _source_url(),
        "agents": agents,
        "catalogs": {
            "promotorias": sorted({row["promotoria"] for row in agents if row["promotoria"]}),
            "clasificaciones": sorted({row["clasificacion_comercial"] for row in agents if row["clasificacion_comercial"]}),
            "estatus_met": sorted({row["estatus_met"] for row in agents if row["estatus_met"]}),
        },
    }


def scope_agent_directory(result: dict, profile: AccessProfile) -> dict:
    scoped = apply_preferences(copy.deepcopy(result))
    if profile.is_agent:
        scope = resolve_agent_scope(profile)
        scoped["agents"] = [
            row for row in scoped["agents"]
            if scope
            and scope.rfc
            and scope.keys
            and profile_allows_insurer(profile, "METLIFE")
            and normalize_rfc(row.get("rfc")) == scope.rfc
        ]
    else:
        scoped["agents"] = [
            row
            for row in scoped["agents"]
            if profile_allows_promotoria(profile, row.get("promotoria"))
        ]
    scoped["catalogs"] = {
        "promotorias": sorted({row["promotoria"] for row in scoped["agents"] if row["promotoria"]}),
        "clasificaciones": sorted({row["clasificacion_comercial"] for row in scoped["agents"] if row["clasificacion_comercial"]}),
        "estatus_met": sorted({row["estatus_met"] for row in scoped["agents"] if row["estatus_met"]}),
    }
    return scoped


def load_agents_directory(*, can_operate: bool = False) -> dict:
    """Load the canonical shared Agents workbook without using the web cache."""
    return apply_preferences(build_agent_directory(
        _download_workbook(_file_id()),
        can_operate=can_operate,
    ))


def _normalized_payload(payload: AgentFields) -> dict[str, object]:
    values = payload.model_dump()
    for field in ("nombres", "apellido_paterno", "apellido_materno", "promotoria", "telefono_particular", "correo_personal", "clasificacion_comercial", "estatus_met"):
        values[field] = _clean_text(values[field])
    values["clave_arranque"] = normalize_agent_key(values["clave_arranque"])
    values["clave_definitiva"] = normalize_agent_key(values["clave_definitiva"])
    values["rfc"] = _clean_text(values["rfc"]).upper().replace(" ", "")
    values["correo_personal"] = str(values["correo_personal"]).lower()
    return values


def _validate_unique(context: WorkbookContext, values: dict[str, object], *, skip_row: int | None = None) -> None:
    checks = (
        ("clave_arranque", "clave de arranque"),
        ("clave_definitiva", "clave definitiva"),
        ("rfc", "RFC"),
    )
    for field, label in checks:
        wanted = _clean_text(values[field]).casefold()
        if not wanted:
            continue
        column = context.columns[SOURCE_COLUMNS[field]]
        for row_number in range(2, context.sheet.max_row + 1):
            if row_number == skip_row:
                continue
            existing = _clean_text(context.sheet.cell(row_number, column).value).casefold()
            if existing == wanted:
                raise ValueError(f"Ya existe otro agente con {label} {values[field]}")


def _write_agent(context: WorkbookContext, row_number: int, values: dict[str, object]) -> None:
    for field, source_column in SOURCE_COLUMNS.items():
        cell = context.sheet.cell(row_number, context.columns[source_column])
        cell.value = values[field] or None
        if field == "correo_personal" and cell.value:
            cell.data_type = "s"
        if field in {"inicio_vigencia_cedula", "fin_vigencia_cedula"} and values[field]:
            cell.number_format = "dd/mm/yyyy"
    full_name = " ".join(
        str(values[field]) for field in ("nombres", "apellido_paterno", "apellido_materno")
        if values[field]
    )
    context.sheet.cell(row_number, context.columns["Nombre"]).value = full_name


def mutate_agent_workbook(
    workbook_bytes: bytes,
    payload: AgentFields,
    *,
    row_number: int | None = None,
    fingerprint: str | None = None,
) -> bytes:
    context = _workbook_context(workbook_bytes)
    values = _normalized_payload(payload)
    if row_number is None:
        row_number = context.sheet.max_row + 1
        template_row = max(2, row_number - 1)
        for column in range(1, context.sheet.max_column + 1):
            source = context.sheet.cell(template_row, column)
            target = context.sheet.cell(row_number, column)
            if source.has_style:
                target._style = copy.copy(source._style)
            target.number_format = source.number_format
        if context.sheet.row_dimensions[template_row].height:
            context.sheet.row_dimensions[row_number].height = context.sheet.row_dimensions[template_row].height
    elif row_number < 2 or row_number > context.sheet.max_row:
        raise ValueError("El agente ya no existe en la base")
    elif fingerprint and _row_fingerprint(context.sheet, row_number) != fingerprint:
        raise RuntimeError("El agente cambió desde que abriste el registro; actualiza la página")

    _validate_unique(context, values, skip_row=row_number)
    _write_agent(context, row_number, values)
    output = io.BytesIO()
    context.workbook.save(output)
    return output.getvalue()


def _upload_workbook(file_id: str, workbook_bytes: bytes) -> None:
    try:
        from google.auth import default
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaIoBaseUpload
    except ImportError as exc:
        raise RuntimeError("No están instaladas las dependencias de Google Drive") from exc
    credentials, _ = default(scopes=["https://www.googleapis.com/auth/drive"])
    drive = build("drive", "v3", credentials=credentials, cache_discovery=False)
    media = MediaIoBaseUpload(
        io.BytesIO(workbook_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        resumable=False,
    )
    drive.files().update(
        fileId=file_id,
        media_body=media,
        supportsAllDrives=True,
    ).execute()


AARCO_GROUP = "AARCO & AXA"


def _directory_matches(rows, carrier, key):
    from services.auth import PROMOTORIAS

    def matches(row):
        group = row["promotoria"].strip().upper()
        if carrier == "AARCO_AXA":
            return (group in {"AARCO", "AXA", "AARCO_AXA", AARCO_GROUP}
                    and " ".join(row["nombre"].upper().split()) == " ".join(key.upper().split()))
        if carrier == "SURA":
            fields = ("clave_definitiva",)
            if group != "SURA":
                return False
        elif carrier == "METLIFE" and group in PROMOTORIAS:
            fields = ("clave_definitiva", "clave_arranque")
        else:
            return False
        return any(normalize_agent_match_key(row.get(field)) == normalize_agent_match_key(key)
                   for field in fields)
    return [row for row in rows if matches(row)]


def renewal_agent_contact(carrier: str, key: str, profile: AccessProfile) -> dict:
    key = " ".join(key.split())
    if not key or key[0] in "=+-@" or key.upper() in {"N/A", "SIN AGENTE", "SIN DATO"}:
        raise HTTPException(422, "La póliza no tiene un agente identificado para esta vigencia.")
    try:
        rows = load_agents_directory()["agents"]
    except Exception as exc:
        raise HTTPException(502, "No se pudo consultar el directorio de Agentes.") from exc
    matches = _directory_matches(rows, carrier, key)
    if not matches and carrier == "AARCO_AXA":
        return {"carrier": carrier, "promotoria": AARCO_GROUP, "name": key,
                "email": "", "code": "", "new": True}
    if len(matches) != 1:
        raise HTTPException(422, "Se necesita una coincidencia única en Agentes. Revisa la asignación de la póliza.")
    agent = matches[0]
    require_promotoria_access(profile, agent["promotoria"])
    if not agent["recibir_comunicaciones"]:
        raise HTTPException(422, "El agente tiene desactivadas las comunicaciones.")
    return {"carrier": carrier, "promotoria": agent["promotoria"], "name": agent["nombre"],
            "email": agent["correo_personal"], "code": key if carrier == "METLIFE" else ""}


def can_save_agent_email(profile: AccessProfile, contact: dict) -> bool:
    return (profile.can_operate("agentes") and profile_allows_promotoria(profile, contact.get("promotoria", "SURA"))
            and profile_allows_insurer(profile, contact.get("carrier", "SURA")))


def _replace_unchanged_directory(file_id: str, original: bytes, updated: bytes) -> None:
    # Drive v2 exposes the ETag required for an atomic conditional media replacement.
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
    with AuthorizedSession(credentials) as session:
        metadata = session.get(
            f"https://www.googleapis.com/drive/v2/files/{file_id}",
            params={"fields": "etag,md5Checksum", "supportsAllDrives": "true"}, timeout=15,
        )
        metadata.raise_for_status()
        revision = metadata.json()
        if revision["md5Checksum"] != hashlib.md5(original).hexdigest() or not revision["etag"]:
            raise RuntimeError("La base de agentes cambió durante el envío")
        response = session.put(
            f"https://www.googleapis.com/upload/drive/v2/files/{file_id}", data=updated,
            params={"uploadType": "media", "supportsAllDrives": "true", "fields": "md5Checksum"},
            headers={"If-Match": revision["etag"],
                     "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
            timeout=30,
        )
        response.raise_for_status()
        if response.json()["md5Checksum"] != hashlib.md5(updated).hexdigest():
            raise RuntimeError("No se pudo verificar el directorio actualizado")


def save_missing_agent_email(profile: AccessProfile, contact: dict, email: str) -> bool:
    if not can_save_agent_email(profile, contact) or contact.get("email") or not email:
        return False
    carrier = contact.get("carrier", "SURA")
    key = contact["name"] if carrier == "AARCO_AXA" else contact["code"]
    if not key:
        return False
    with _write_lock:
        file_id = _file_id()
        raw = _download_workbook(file_id)
        context = _workbook_context(raw)
        sheet = context.sheet
        rows = (_agent_from_row(context, i) for i in range(2, sheet.max_row + 1))
        matches = _directory_matches(rows, carrier, key)
        agent = None
        if not matches and carrier == "AARCO_AXA" and contact.get("new"):
            updated = mutate_agent_workbook(raw, AgentFields(
                nombres=key, promotoria=AARCO_GROUP, correo_personal=email))
        elif len(matches) == 1:
            agent = matches[0]
            if (agent["nombre"] != contact["name"] or
                    agent["promotoria"].strip().upper() != contact.get("promotoria", "SURA").strip().upper()):
                return False
            if agent["correo_personal"]:
                return agent["correo_personal"].casefold() == email.casefold()
            row = agent["row_number"]
            cell = sheet.cell(row, context.columns["Correo_Personal"])
            cell.value = email.strip()
            cell.data_type = "s"
            output = io.BytesIO()
            context.workbook.save(output)
            updated = output.getvalue()
        else:
            return False
        _replace_unchanged_directory(file_id, raw, updated)
        clear_agent_directory_cache()
        data_cache.invalidate("cumpleanos:agentes")
        if agent:
            sync_identity(agent, _agent_from_row(context, row))
        return True


def _save_mutation(
    payload: AgentFields,
    version: str,
    *,
    profile: AccessProfile,
    row_number: int | None = None,
    fingerprint: str | None = None,
) -> dict:
    if profile.is_agent and row_number is None:
        raise HTTPException(status_code=403, detail="Un agente no puede crear otros agentes")
    require_promotoria_access(profile, payload.promotoria)
    with _write_lock:
        current = _download_workbook(_file_id())
        if hashlib.sha256(current).hexdigest() != version:
            raise HTTPException(
                status_code=409,
                detail="La base de agentes cambió desde que abriste la pantalla; actualiza antes de guardar",
            )
        try:
            if row_number is not None:
                context = _workbook_context(current)
                if row_number < 2 or row_number > context.sheet.max_row:
                    raise ValueError("El agente seleccionado ya no existe")
                require_promotoria_access(
                    profile,
                    _agent_from_row(context, row_number).get("promotoria"),
                )
                if profile.is_agent:
                    current_agent = _agent_from_row(context, row_number)
                    scope = resolve_agent_scope(profile)
                    if not scope or normalize_rfc(current_agent.get("rfc")) != scope.rfc:
                        raise HTTPException(status_code=403, detail="Solo puedes actualizar tu propio registro de agente")
                    if normalize_rfc(payload.rfc) != scope.rfc:
                        raise HTTPException(status_code=403, detail="No puedes cambiar el RFC vinculado a tu usuario")
                    identity_changed = (
                        normalize_agent_key(payload.clave_arranque)
                        != normalize_agent_key(current_agent.get("clave_arranque"))
                        or normalize_agent_key(payload.clave_definitiva)
                        != normalize_agent_key(current_agent.get("clave_definitiva"))
                        or payload.promotoria.strip().upper()
                        != str(current_agent.get("promotoria") or "").strip().upper()
                    )
                    if identity_changed:
                        raise HTTPException(
                            status_code=403,
                            detail="Las claves y la promotoría del agente sólo pueden modificarlas los administradores",
                        )
            updated = mutate_agent_workbook(
                current,
                payload,
                row_number=row_number,
                fingerprint=fingerprint,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            _upload_workbook(_file_id(), updated)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"No se pudo actualizar la base en Drive: {exc}") from exc
        data_cache.invalidate("cumpleanos:agentes")
        clear_agent_directory_cache()
        if row_number is not None:
            sync_identity(_agent_from_row(_workbook_context(current), row_number), _agent_from_row(_workbook_context(updated), row_number))
        return updated


@router.get("")
def get_agents(
    profile: AccessProfile = Depends(require_module_access("agentes")),
):
    try:
        workbook = _download_workbook(_file_id())
        return scope_agent_directory(
            build_agent_directory(workbook, can_operate=profile.can_operate("agentes")),
            profile,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo leer la base de agentes: {exc}") from exc


@router.post("")
def create_agent(
    payload: CreateAgentPayload,
    profile: AccessProfile = Depends(require_module_access("agentes", operation=True)),
):
    updated = _save_mutation(payload, payload.version, profile=profile)
    return scope_agent_directory(
        build_agent_directory(updated, can_operate=profile.can_operate("agentes")),
        profile,
    )


@router.patch("/{row_number}")
def update_agent(
    row_number: int,
    payload: UpdateAgentPayload,
    profile: AccessProfile = Depends(require_module_access("agentes", operation=True)),
):
    updated = _save_mutation(
        payload,
        payload.version,
        profile=profile,
        row_number=row_number,
        fingerprint=payload.fingerprint,
    )
    return scope_agent_directory(
        build_agent_directory(updated, can_operate=profile.can_operate("agentes")),
        profile,
    )


class CommunicationPreferenceInput(BaseModel):
    enabled: bool
    fingerprint: str = Field(min_length=64, max_length=64)


@router.patch("/{row_number}/communications")
def update_communication_preference(row_number: int, payload: CommunicationPreferenceInput,
    profile: AccessProfile = Depends(require_module_access("agentes", operation=True))):
    directory = load_agents_directory(can_operate=True)
    scoped = scope_agent_directory(directory, profile)
    agent = next((a for a in scoped['agents'] if a['row_number'] == row_number), None)
    if not agent:
        raise HTTPException(404, 'Agente no encontrado en tu alcance')
    if agent['fingerprint'] != payload.fingerprint:
        raise HTTPException(409, 'El registro cambió; actualiza antes de guardar la preferencia.')
    set_preference(agent, payload.enabled, profile.username)
    return scope_agent_directory(directory, profile)

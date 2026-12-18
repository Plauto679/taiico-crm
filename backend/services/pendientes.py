from __future__ import annotations

import io
import os
import posixpath
import re
import threading
import time
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

import pandas as pd
from services.performance import timed
from services.data_cache import data_cache
from dotenv import load_dotenv
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from google.auth import default
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func

from database import Client, MesaCase, Policy, Product, SessionLocal
from services.auth import AccessProfile, PROMOTORIAS, list_access_profiles
from services.authorization import current_access_profile, require_module_access
from services.clientes import _assert_unique_rfc, _ensure_default_owner
from services.client_folders import (
    client_folder_creation_lock,
    client_folders_parent_id,
    normalize_client_name,
    normalize_rfc,
    valid_client_rfc,
)
from services.client_promotorias import scope_client_query
from services.agent_scope import profile_allows_insurer, resolve_agent_scope
from services.pending_document_requirements import (
    SINIESTROS_DOCUMENT_REQUIREMENTS,
    requirements_for,
    split_request_types,
)
from services.mail_configuration import smtp_settings_for
from services.renovaciones import send_email_smtp
from services.xlsx_integrity import repair_workbook_integrity
from services.gestion_comercial import (
    CommercialTaskUpdate,
    list_commercial_pending,
    update_commercial_task,
)


load_dotenv(Path(__file__).resolve().parents[1] / ".env")
router = APIRouter(prefix="/pendientes", tags=["pendientes"])

DEFAULT_EMISION_SERVICIOS_FILE_ID = "1JMr-EwtniwHvPm6zefhGJroTw2vxivmC"
DEFAULT_SINIESTROS_FILE_ID = "1UvXo2LboTKWl5323mEuP6bmmyIhLYveL"
DEFAULT_AGENTS_METLIFE_FILE_ID = "1IoeLDCQe4T3DofStiBSaI09xjX2-RSby"
DEFAULT_CACHE_SECONDS = 300
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024

GMM_REQUEST_OPTIONS = {
    "EMISION PERSONA FISICA",
    "EMISION PERSONA MORAL",
    "Modificación de nombre y apellidos GMM",
    "Corrección de nombre de asegurado GMM",
    "Cambio de contratante GMM",
    "Cambio de domicilio GMM",
    "Corrección RFC GMM",
    "Cambio de beneficiario GMM",
    "Duplicado de póliza GMM",
    "Duplicado de endoso GMM",
    "Cambio clave de agente",
    "Reconocimiento de antigüedad",
    "Rehabilitación GMM",
    "Cambio de conducto de cobro (Débito o crédito)",
    "Cambio de conducto de cobro (Conducto Agente)",
    "Cambio de forma de pago GMM",
    "Inclusión/Exclusión De Coberturas GMM",
    "Inclusión/Exclusión De Dependientes GMM",
    "Cancelación de pólizas GMM",
    "Aclaración de pagos GMM",
    "Aplicación de pagos GMM",
    "Reembolso GMM",
}

VIDA_REQUEST_OPTIONS = {
    "EMISION PERSONA FISICA",
    "EMISION PERSONA MORAL",
    "Modificación de nombre y apellidos VIDA",
    "Corrección de nombre de asegurado VIDA",
    "Cambio de contratante VIDA",
    "Cambio de domicilio VIDA",
    "Corrección RFC VIDA",
    "Cambio de beneficiario VIDA",
    "Duplicado de póliza GMM",
    "Cambio clave de agente VIDA",
    "Rehabilitación VIDA",
    "Cambio de conducto de cobro (Débito o crédito)",
    "Cambio de conducto de cobro (Conducto Agente)",
    "Duplicado de recibo VIDA",
    "Cambio de forma de pago VIDA",
    "Corrección de edad / Corrección fecha de nacimiento VIDA",
    "Inclusión/Exclusión De Coberturas VIDA",
    "Rescate total / parcial VIDA",
    "Devolución de primas VIDA",
    "Aclaración de pagos VIDA",
    "Aplicación de pagos VIDA",
    "Aportaciones adicionales fijas VIDA",
    "Aportaciones adicionales variables VIDA",
    "Cancelación de pólizas VIDA",
}

EMISION_SERVICIOS_STATUS_OPTIONS = (
    "En cotización",
    "En negociación",
    "Recabando información",
    "Pendiente Taiico",
    "Pendiente Asegurado",
    "Pendiente MetLife",
    "Reingresado MetLife",
    "Concluido",
)

EMISION_SERVICIOS_PROCEDURE_OPTIONS = (
    "Emisión",
    "Servicios",
)

SINIESTROS_STATUS_OPTIONS = (
    "En Proceso",
    "Pagado",
    "Rechazado",
    "Suspendido",
)

AUTOMATIC_START_DATE_HEADERS = {
    "emision-servicios": "Fecha Inicio",
    "siniestros": "Fecha de registro de siniestro",
}


class EmisionServiciosCreateRequest(BaseModel):
    request_id: str = ""
    client_id: str = ""
    asegurado: str
    insured_name: str = ""
    rfc: str = ""
    poliza: str = ""
    casificacion: Literal["Vida", "GMM"]
    tipo_tramite: Literal["Servicios", "Emisión"]
    solicitud_de: str
    promotoria: str = Field(min_length=1)
    rfc_agente: str = Field(min_length=1)
    responsable: str = ""
    recordatorio_futuro: str = ""
    monto: str = ""

    @field_validator("monto")
    @classmethod
    def validate_monto(cls, value: str) -> str:
        return normalize_pending_amount(value)


class SiniestrosCreateRequest(BaseModel):
    request_id: str = ""
    client_id: str = ""
    asegurado: str
    insured_name: str = ""
    rfc: str = ""
    poliza: str = Field(min_length=1)
    tipo_tramite: Literal[
        "Cirugía Progamada",
        "Cirugía Programada",
        "Pago Directo",
        "Reembolso",
        "Programación de Medicamentos",
        "Programación de estudios/terapias",
    ]
    tramite: Literal["Inicial", "Complemento", "Reconsideración", "Garantías"]
    estatus: Literal["En Proceso", "Pagado", "Rechazado", "Suspendido"] = "En Proceso"
    promotoria: str = Field(min_length=1)
    rfc_agente: str = Field(min_length=1)
    responsable: str = ""
    recordatorio_futuro: str = ""


class PendingFollowUpRequest(BaseModel):
    comment: str = Field(min_length=1, max_length=5000)


class PendingUpdateRequest(BaseModel):
    values: dict[str, str]


class PendingReportRequest(BaseModel):
    emails: list[str] = Field(default_factory=list, max_length=50)
    # Kept temporarily for backwards compatibility with older CRM clients.
    email: str | None = Field(default=None, min_length=3, max_length=320)


@dataclass(frozen=True)
class PendingSource:
    key: str
    title: str
    file_id_env: str
    default_file_id: str
    sheet_name: str
    core_column_count: int
    extra_core_headers: tuple[str, ...] = ()


MESA_HEADERS = {"ID Mesa": "mesa_case_id", "Carpeta Mesa": "mesa_folder_id", "Revisión Mesa": "mesa_revision"}


SOURCES = {
    "emision-servicios": PendingSource(
        key="emision-servicios",
        title="Emisión y Servicios",
        file_id_env="GOOGLE_DRIVE_PENDING_EMISION_SERVICIOS_FILE_ID",
        default_file_id=DEFAULT_EMISION_SERVICIOS_FILE_ID,
        sheet_name="Base1",
        core_column_count=21,
        extra_core_headers=("Monto",),
    ),
    "siniestros": PendingSource(
        key="siniestros",
        title="Siniestros",
        file_id_env="GOOGLE_DRIVE_PENDING_SINIESTROS_FILE_ID",
        default_file_id=DEFAULT_SINIESTROS_FILE_ID,
        sheet_name="Base",
        core_column_count=19,
    ),
}

_cache_lock = threading.Lock()
_agent_cache_lock = threading.Lock()
_write_lock = threading.Lock()
_creation_requests: dict[str, dict] = {}
_MAX_CREATION_REQUESTS = 500
_cache: dict[str, tuple[float, dict]] = {}
_agent_cache: tuple[float, list[dict[str, str]]] | None = None

REPORT_COLORS = ("verde", "amarillo", "rojo")
REPORT_COLOR_LABELS = {
    "verde": "Verde",
    "amarillo": "Amarillo",
    "rojo": "Rojo",
}

INCONSISTENCY_RECIPIENTS = (
    "alberto.alfaro@taiico.com",
    "pamela.alfaro@taiico.com",
    "veronica.alfaro@taiico.com",
)


def clean_cell(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return " ".join(str(value).replace("\xa0", " ").strip().split())


def normalize_pending_amount(value: object) -> str:
    text = clean_cell(value)
    if not text:
        return ""
    negative = text.startswith("(") and text.endswith(")")
    normalized = text.strip("()").replace("$", "").replace(",", "").replace(" ", "")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError("Monto debe ser una cantidad válida en pesos mexicanos") from exc
    if not amount.is_finite():
        raise ValueError("Monto debe ser una cantidad válida en pesos mexicanos")
    if negative:
        amount = -amount
    return format(amount.quantize(Decimal("0.01")), "f")


def _normalized_header(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKD", clean_cell(value))
        .encode("ascii", "ignore")
        .decode("ascii")
        .casefold()
        .split()
    )


def _looks_like_history_header(value: str) -> bool:
    normalized = _normalized_header(value)
    return normalized == "fecha hoy" or bool(
        re.match(
            r"^(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-](?:\d{1,2}|[a-z]{3})(?:[/-]\d{2,4})?)",
            normalized,
        )
    )


def _core_count_for_headers(source: PendingSource, headers: list[str]) -> int:
    return next(
        (
            index
            for index, header in enumerate(headers)
            if index >= source.core_column_count and _looks_like_history_header(header)
        ),
        source.core_column_count,
    )


def _core_header_layout(source: PendingSource, headers: list[str]) -> list[tuple[int, str]]:
    core_column_count = _core_count_for_headers(source, headers)
    layout = list(enumerate(headers[:core_column_count]))
    included_indexes = {index for index, _ in layout}
    for configured_header in (*source.extra_core_headers, *MESA_HEADERS):
        normalized = _normalized_header(configured_header)
        match = next(
            (
                (index, header)
                for index, header in enumerate(headers)
                if index not in included_indexes and _normalized_header(header) == normalized
            ),
            None,
        )
        if match:
            layout.append(match)
            included_indexes.add(match[0])
    return layout


DATE_COUNTER_PAIRS = (
    ("Fecha Inicio", "Días Transcurridos"),
    ("Fecha ingreso en la aseguradora", "Dias en la aseguradora"),
    ("Fecha de registro de siniestro", "Dias desde registro del siniestro"),
    ("Fecha de envío a la aseguradora", "DIAS CUMPLIDOS EN LA ASEGURADORA"),
    # Compatibility while the renamed Siniestros headers propagate through Drive.
    ("Fecha de envío", "DIAS CUMPLIDOS"),
)


def _parse_pending_date(value: str) -> date | None:
    text = clean_cell(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.0+)?", text):
        try:
            return (datetime(1899, 12, 30) + pd.to_timedelta(float(text), unit="D")).date()
        except (OverflowError, ValueError):
            return None
    try:
        if re.match(r"^\d{4}-\d{1,2}-\d{1,2}", text):
            return datetime.fromisoformat(text[:10]).date()
        parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
        return None if pd.isna(parsed) else parsed.date()
    except (TypeError, ValueError):
        return None


def _derived_day_values(summary: dict[str, str], today: date | None = None) -> dict[str, str]:
    current_date = today or datetime.now(ZoneInfo("America/Mexico_City")).date()
    headers = {_normalized_header(header): header for header in summary}
    derived: dict[str, str] = {}
    for date_label, days_label in DATE_COUNTER_PAIRS:
        actual_date_header = headers.get(_normalized_header(date_label))
        actual_days_header = headers.get(_normalized_header(days_label))
        if not actual_date_header or not actual_days_header:
            continue
        start_date = _parse_pending_date(summary.get(actual_date_header, ""))
        # A missing date cannot produce a trustworthy recalculation. In that
        # case, leave the existing counter untouched instead of erasing it.
        if start_date:
            derived[actual_days_header] = str(max(0, (current_date - start_date).days))
    return derived


def _automatic_creation_values(
    source: PendingSource,
    created_at: date | datetime | None = None,
) -> dict[str, str]:
    header = AUTOMATIC_START_DATE_HEADERS.get(source.key)
    if not header:
        return {}
    current = created_at or datetime.now(ZoneInfo("America/Mexico_City"))
    if isinstance(current, datetime):
        timestamp = current.strftime("%Y-%m-%d %H:%M")
    else:
        timestamp = f"{current.isoformat()} 00:00"
    return {header: timestamp}


def _summary_value(summary: dict[str, str], label: str) -> str:
    normalized_label = _normalized_header(label)
    return next(
        (
            clean_cell(value)
            for header, value in summary.items()
            if _normalized_header(header) == normalized_label
        ),
        "",
    )


def _day_number(value: object) -> int | None:
    text = clean_cell(value)
    if not text:
        return None
    try:
        return max(0, int(float(text.replace(",", ""))))
    except ValueError:
        return None


def _traffic_color(days: int) -> str:
    if days <= 5:
        return "verde"
    if days <= 10:
        return "amarillo"
    return "rojo"


def _report_metric(
    rows: list[dict],
    *,
    key: str,
    label: str,
    days_header: str,
    only_when_blank_header: str | None = None,
) -> dict:
    details = {color: [] for color in REPORT_COLORS}
    for row in rows:
        summary = row.get("summary", {})
        if only_when_blank_header and _summary_value(summary, only_when_blank_header):
            continue
        days = _day_number(_summary_value(summary, days_header))
        if days is None:
            continue
        color = _traffic_color(days)
        details[color].append({
            "source_row": row.get("source_row"),
            "days": days,
            "summary": summary,
            "latest_update": row.get("latest_update", {}),
        })
    return {
        "key": key,
        "label": label,
        "days_header": days_header,
        "counts": {color: len(details[color]) for color in REPORT_COLORS},
        "details": details,
    }


def _reportable_rows(rows: list[dict], *, excluded_statuses: tuple[str, ...]) -> list[dict]:
    excluded = {_normalized_header(status) for status in excluded_statuses}
    reportable = []
    for row in rows:
        summary = row.get("summary", {})
        status = _summary_value(summary, "Estatus actual") or _summary_value(summary, "Estatus")
        if _normalized_header(status) in excluded:
            continue
        reportable.append(row)
    return reportable


def _suspended_claim_details(rows: list[dict]) -> list[dict]:
    details = []
    suspended_status = _normalized_header("Suspendido")
    for row in rows:
        summary = row.get("summary", {})
        if _normalized_header(_summary_value(summary, "Estatus")) != suspended_status:
            continue
        days = _day_number(
            _summary_value(summary, "DIAS CUMPLIDOS EN LA ASEGURADORA")
        )
        if days is None:
            days = _day_number(
                _summary_value(summary, "Dias desde registro del siniestro")
            )
        details.append({**row, "days": days})
    return details


def build_pending_report(
    emision_servicios: dict,
    siniestros: dict,
    generated_on: date | None = None,
) -> dict:
    report_date = generated_on or datetime.now(ZoneInfo("America/Mexico_City")).date()
    suspended_claims = _suspended_claim_details(siniestros["rows"])
    report_emision = {
        **emision_servicios,
        "rows": _reportable_rows(emision_servicios["rows"], excluded_statuses=("Concluido",)),
    }
    report_siniestros = {
        **siniestros,
        "rows": _reportable_rows(
            siniestros["rows"],
            excluded_statuses=("Concluido", "Pagado", "Rechazado", "Suspendido"),
        ),
    }
    return {
        "generated_on": report_date.isoformat(),
        "sections": [
            {
                "key": "emision-servicios",
                "title": "Emisión y Servicios",
                "metrics": [
                    _report_metric(
                        report_emision["rows"],
                        key="dias-transcurridos",
                        label="Días transcurridos (registro de la emisión/servicio)",
                        days_header="Días Transcurridos",
                        only_when_blank_header="Dias en la aseguradora",
                    ),
                    _report_metric(
                        report_emision["rows"],
                        key="dias-en-aseguradora",
                        label="Días en la aseguradora",
                        days_header="Dias en la aseguradora",
                    ),
                ],
            },
            {
                "key": "siniestros",
                "title": "Siniestros",
                "metrics": [
                    _report_metric(
                        report_siniestros["rows"],
                        key="dias-desde-registro",
                        label="Días desde el registro del siniestro",
                        days_header="Dias desde registro del siniestro",
                        only_when_blank_header="DIAS CUMPLIDOS EN LA ASEGURADORA",
                    ),
                    _report_metric(
                        report_siniestros["rows"],
                        key="dias-en-aseguradora",
                        label="Días cumplidos en la aseguradora",
                        days_header="DIAS CUMPLIDOS EN LA ASEGURADORA",
                    ),
                ],
            },
        ],
        "suspended_claims": suspended_claims,
        "inconsistencies": [
            *_inconsistency_rows(report_emision, "Emisión y Servicios"),
            *_inconsistency_rows(report_siniestros, "Siniestros"),
        ],
    }


def _report_identity(detail: dict, section_key: str) -> tuple[str, str, str]:
    summary = detail["summary"]
    insured = (
        _summary_value(summary, "Contratante")
        or _summary_value(summary, "Asegurado")
        or _summary_value(summary, "ASEGURADO")
    )
    status = (
        _summary_value(summary, "Estatus actual")
        if section_key == "emision-servicios"
        else _summary_value(summary, "Estatus")
    )
    request = (
        _summary_value(summary, "Solicitud de")
        if section_key == "emision-servicios"
        else _summary_value(summary, "Trámite")
    )
    return insured or "—", status or "—", request or "—"


def pending_report_text(report: dict) -> str:
    lines = [
        "Informe de pendientes TAIICO",
        f"Fecha: {report['generated_on']}",
        "",
        "Rangos: Verde 0-5 días; Amarillo 6-10 días; Rojo más de 10 días.",
    ]
    for section in report["sections"]:
        lines.extend(["", section["title"], "=" * len(section["title"])])
        for metric in section["metrics"]:
            counts = metric["counts"]
            lines.append(
                f"{metric['label']}: Verde {counts['verde']} | "
                f"Amarillo {counts['amarillo']} | Rojo {counts['rojo']}"
            )
            for color in REPORT_COLORS:
                for detail in metric["details"][color]:
                    insured, status, request = _report_identity(detail, section["key"])
                    lines.append(
                        f"- {REPORT_COLOR_LABELS[color]} | {detail['days']} días | "
                        f"{insured} | {status} | {request}"
                    )
    lines.extend(["", "Siniestros Suspendidos", "======================="])
    suspended_claims = report.get("suspended_claims", [])
    if not suspended_claims:
        lines.append("Sin siniestros suspendidos.")
    for detail in suspended_claims:
        insured, status, request = _report_identity(detail, "siniestros")
        days = detail.get("days")
        latest = detail.get("latest_update", {})
        latest_text = (
            f"({clean_cell(latest.get('date'))}) {clean_cell(latest.get('update'))}"
            if clean_cell(latest.get("update"))
            else "—"
        )
        lines.append(
            f"- {insured} | {status} | {request} | "
            f"{days if days is not None else '—'} días | {latest_text}"
        )
    return "\n".join(lines)


def pending_report_html(report: dict) -> str:
    color_styles = {
        "verde": ("#166534", "#dcfce7"),
        "amarillo": ("#854d0e", "#fef9c3"),
        "rojo": ("#991b1b", "#fee2e2"),
    }
    sections = []
    for section in report["sections"]:
        metrics = []
        for metric in section["metrics"]:
            count_cells = "".join(
                (
                    f'<td style="padding:10px;border:1px solid #cbd5e1;'
                    f'color:{color_styles[color][0]};background:{color_styles[color][1]};'
                    f'font-weight:700;text-align:center">'
                    f'{metric["counts"][color]}</td>'
                )
                for color in REPORT_COLORS
            )
            detail_groups = []
            for color in REPORT_COLORS:
                rows = []
                for detail in metric["details"][color]:
                    insured, status, request = _report_identity(detail, section["key"])
                    latest = detail.get("latest_update", {})
                    latest_text = (
                        f"({clean_cell(latest.get('date'))}) {clean_cell(latest.get('update'))}"
                        if clean_cell(latest.get("update"))
                        else "—"
                    )
                    rows.append(
                        "<tr>"
                        f"<td>{escape(insured)}</td><td>{escape(status)}</td>"
                        f"<td>{escape(request)}</td><td>{detail['days']}</td>"
                        f"<td>{escape(latest_text)}</td>"
                        "</tr>"
                    )
                if rows:
                    foreground, background = color_styles[color]
                    status_label = (
                        "Estatus Actual"
                        if section["key"] == "emision-servicios"
                        else "Estatus"
                    )
                    detail_groups.append(
                        f'<h4 style="margin:18px 0 8px;color:{foreground}">'
                        f'{REPORT_COLOR_LABELS[color]} ({len(rows)})</h4>'
                        '<table style="width:100%;border-collapse:collapse;font-size:13px">'
                        f"<thead><tr><th>Contratante</th><th>{status_label}</th><th>Solicitud/Trámite</th>"
                        "<th>Días</th><th>Última actualización</th></tr></thead>"
                        f"<tbody>{''.join(rows)}</tbody></table>"
                    )
            metrics.append(
                f"<h3>{escape(metric['label'])}</h3>"
                '<table style="width:100%;border-collapse:collapse">'
                "<thead><tr><th>Verde (0-5)</th><th>Amarillo (6-10)</th>"
                f"<th>Rojo (&gt;10)</th></tr></thead><tbody><tr>{count_cells}</tr></tbody></table>"
                + "".join(detail_groups)
            )
        sections.append(f"<h2>{escape(section['title'])}</h2>{''.join(metrics)}")
    suspended_rows = []
    for detail in report.get("suspended_claims", []):
        insured, status, request = _report_identity(detail, "siniestros")
        latest = detail.get("latest_update", {})
        latest_text = (
            f"({clean_cell(latest.get('date'))}) {clean_cell(latest.get('update'))}"
            if clean_cell(latest.get("update"))
            else "—"
        )
        days = detail.get("days")
        suspended_rows.append(
            "<tr>"
            f"<td>{escape(insured)}</td><td>{escape(status)}</td>"
            f"<td>{escape(request)}</td><td>{days if days is not None else '—'}</td>"
            f"<td>{escape(latest_text)}</td>"
            "</tr>"
        )
    suspended_section = (
        "<h2>Siniestros Suspendidos</h2>"
        '<table style="width:100%;border-collapse:collapse;font-size:13px">'
        "<thead><tr><th>Contratante</th><th>Estatus</th><th>Solicitud/Trámite</th>"
        "<th>Días</th><th>Última actualización</th></tr></thead>"
        f"<tbody>{''.join(suspended_rows)}</tbody></table>"
        if suspended_rows
        else "<h2>Siniestros Suspendidos</h2><p>Sin siniestros suspendidos.</p>"
    )
    return (
        "<!doctype html><html><body style=\"font-family:Arial,sans-serif;color:#0f172a\">"
        "<style>th,td{padding:8px;border:1px solid #cbd5e1;text-align:left;vertical-align:top}"
        "th{background:#e2e8f0}</style>"
        "<h1>Informe de pendientes TAIICO</h1>"
        f"<p>Fecha: {escape(report['generated_on'])}</p>"
        "<p>El detalle incluye únicamente registros clasificables en cada indicador.</p>"
        f"{''.join(sections)}{suspended_section}</body></html>"
    )


def parse_pending_workbook(
    workbook: bytes,
    source: PendingSource,
    today: date | None = None,
) -> dict:
    table = pd.read_excel(
        io.BytesIO(_workbook_for_tabular_read(workbook, source.sheet_name)),
        sheet_name=source.sheet_name,
        dtype=str,
        keep_default_na=False,
    )
    headers = [clean_cell(column) for column in table.columns]
    core_layout = _core_header_layout(source, headers)
    core_indexes = {index for index, _ in core_layout}
    if len(headers) <= len(core_layout):
        raise ValueError(
            f"{source.title} sheet {source.sheet_name} must contain more than "
            f"{len(core_layout)} columns"
        )

    core_headers = [header for _, header in core_layout]
    history_layout = [
        (index, header)
        for index, header in enumerate(headers)
        if index not in core_indexes
    ]
    history_headers = [header for _, header in history_layout]
    latest_header = history_headers[-1]
    rows = []

    for index, (_, series) in enumerate(table.iterrows(), start=2):
        values = [clean_cell(value) for value in series.tolist()]
        core_values = [values[index] for index, _ in core_layout]
        if not any(core_values):
            continue

        history_values = [values[index] for index, _ in history_layout]
        history = [
            {"date": header, "update": value}
            for header, value in zip(history_headers, history_values)
            if value
        ]
        latest_update = history[-1] if history else {"date": "", "update": ""}
        summary = dict(zip(core_headers, core_values))
        mesa_metadata = {}
        for header in tuple(summary):
            canonical = next((key for key in MESA_HEADERS if _normalized_header(key) == _normalized_header(header)), None)
            if canonical:
                mesa_metadata[MESA_HEADERS[canonical]] = summary.pop(header)
        # A stored count may be from the last edit. Never present it as today's
        # elapsed time when a legacy record lacks its registration date.
        start_header = AUTOMATIC_START_DATE_HEADERS.get(source.key)
        for label, counter in DATE_COUNTER_PAIRS:
            if label == start_header and label in summary and not _parse_pending_date(summary[label]):
                if counter in summary:
                    summary[counter] = ""
        summary.update(_derived_day_values(summary, today))
        rows.append({
            **mesa_metadata,
            "id": f"{source.key}:{index}",
            "source_row": index,
            "summary": summary,
            "latest_update": latest_update,
            "history": history,
        })

    return {
        "source": source.key,
        "title": source.title,
        "sheet_name": source.sheet_name,
        "core_headers": [header for header in core_headers if _normalized_header(header) not in {_normalized_header(h) for h in MESA_HEADERS}],
        "_core_header_columns": {
            header: index + 1 for index, header in core_layout
        },
        "latest_update_header": latest_header,
        "rows": rows,
    }


def _workbook_for_tabular_read(workbook: bytes, sheet_name: str) -> bytes:
    """Ignore Excel's formatting-only sentinel rows when pandas reads a sheet.

    Some canonical workbooks contain empty formatted rows near Excel's row limit,
    followed by normal rows.  openpyxl's streaming reader then renumbers those
    trailing rows, so API ``source_row`` values no longer match the physical XLSX
    rows.  This creates a read-only, in-memory view with content rows ordered by
    their real row number and a truthful dimension.  The uploaded workbook is not
    rewritten by this helper.
    """
    with zipfile.ZipFile(io.BytesIO(workbook), "r") as archive:
        sheet_path = _worksheet_path(archive, sheet_name)
        sheet_xml = _normalize_spreadsheetml_namespace(archive.read(sheet_path).decode("utf-8"))
        sheet_data = re.search(r"(<sheetData>)(.*?)(</sheetData>)", sheet_xml, re.DOTALL)
        if not sheet_data:
            return workbook

        row_pattern = re.compile(
            r'<row\b(?=[^>]*\br="(\d+)")(?:[^>]*/>|[^>]*>.*?</row>)',
            re.DOTALL,
        )
        content_rows = sorted(
            (
                (int(match.group(1)), match.group(0))
                for match in row_pattern.finditer(sheet_data.group(2))
                if _row_xml_has_content(match.group(0))
            ),
            key=lambda item: item[0],
        )
        if not content_rows:
            return workbook

        ordered_rows = "".join(row_xml for _, row_xml in content_rows)
        normalized_xml = (
            sheet_xml[:sheet_data.start(2)]
            + ordered_rows
            + sheet_xml[sheet_data.end(2):]
        )
        max_row = content_rows[-1][0]
        normalized_xml = re.sub(
            r'<dimension\b[^>]*\bref="[^"]+"',
            f'<dimension ref="A1:XFD{max_row}"',
            normalized_xml,
            count=1,
        )

        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as destination:
            for item in archive.infolist():
                content = (
                    normalized_xml.encode("utf-8")
                    if item.filename == sheet_path
                    else archive.read(item.filename)
                )
                destination.writestr(item, content)
        return output.getvalue()


def _assignment_issues(row: dict) -> list[str]:
    summary = row.get("summary", {})
    promotoria = clean_cell(summary.get("Promotoria", "")).upper()
    rfc_agente = clean_cell(summary.get("RFC Agente", "")).upper()
    issues = []
    if not promotoria:
        issues.append("Falta asignar promotoría")
    elif promotoria not in PROMOTORIAS:
        issues.append(f"Promotoría no reconocida: {promotoria}")
    if not rfc_agente:
        issues.append("Falta asignar RFC Agente")
    return issues


def _inconsistency_rows(result: dict, source_label: str = "") -> list[dict]:
    inconsistencies = []
    for row in result["rows"]:
        issues = _assignment_issues(row)
        if not issues:
            continue
        summary = row["summary"]
        inconsistencies.append({
            "source": clean_cell(
                result.get("title")
                or result.get("source")
                or source_label
                or "Pendientes"
            ),
            "source_row": row["source_row"],
            "asegurado": clean_cell(
                summary.get("Contratante")
                or summary.get("Asegurado")
                or summary.get("ASEGURADO")
            ),
            "poliza": clean_cell(summary.get("Póliza") or summary.get("POLIZA")),
            "promotoria": clean_cell(summary.get("Promotoria")),
            "rfc_agente": clean_cell(summary.get("RFC Agente")),
            "problems": issues,
            "action": "Editar el pendiente y completar su asignación",
        })
    return inconsistencies


def scope_pending_rows(rows: list[dict], profile: AccessProfile) -> list[dict]:
    allowed_promotorias = set(profile.promotorias)
    if profile.is_central_admin:
        return rows
    elif profile.is_agent:
        scope = resolve_agent_scope(profile)
        agent_rfc = (
            scope.rfc
            if scope and scope.keys and profile_allows_insurer(profile, "METLIFE")
            else ""
        )
        rows = [
            row for row in rows
            if agent_rfc
            and clean_cell(row["summary"].get("RFC Agente", "")).upper() == agent_rfc
        ]
    else:
        rows = [
            row for row in rows
            if clean_cell(row["summary"].get("Promotoria", "")).upper()
            in allowed_promotorias
        ]
    return rows


def _emission_branch(summary: dict, policy_branch: str = "") -> str:
    raw = _normalized_header(summary.get("Casificacion", "")).strip(" -")
    product = _normalized_header(summary.get("Producto", ""))
    request = _normalized_header(summary.get("Solicitud de", ""))
    if policy_branch.upper() in {"GMM", "VIDA"}:
        return "GMM" if policy_branch.upper() == "GMM" else "Vida"
    if raw in {"vida", "vda"}:
        return "Vida"
    if raw in {"gmm", "medicalife", "gastos medicos mayores"}:
        return "GMM"
    if re.search(r"\bgmm\b|gastos medicos mayores", request):
        return "GMM"
    if re.search(r"\bvida\b", request):
        return "Vida"
    if re.search(r"\bgmm\b|medica ?life|gastos medicos mayores", product):
        return "GMM"
    if re.match(r"^(vida|vda|met4u|metalife|totalife|educalife|perfectlife|tempolife|flexilife|"
                r"hombre clave|temporal grandes sumas|temporal 16 educalife|horizonte|retiro)\b", product):
        return "Vida"
    return ""


def _classified_rows(rows: list[dict]) -> list[dict]:
    # Apply only to CRM responses. The audit fingerprint depends on the original workbook.
    numbers = {r["summary"].get("Póliza", "") for r in rows}
    numbers = {number for number in numbers if len(number) >= 5}
    policies = {}
    if numbers:
        with SessionLocal() as db:
            policies = {number: (branch, rfc) for number, branch, rfc in (
                db.query(Policy.policy_number, Product.branch, Client.rfc).select_from(Policy)
                .join(Product).join(Client).filter(Policy.policy_number.in_(numbers))
            )}
    result = []
    for row in rows:
        summary = row["summary"]
        if "Casificacion" not in summary:
            result.append(row)
            continue
        branch, rfc = policies.get(summary.get("Póliza"), ("", ""))
        if rfc and summary.get("RFC") and normalize_rfc(rfc) != normalize_rfc(summary["RFC"]):
            branch = ""
        value = _emission_branch(summary, branch)
        result.append({**row, "summary": {**summary, "Casificacion": value}})
    return result


def _display_row(source_key: str, row: dict) -> dict:
    return _classified_rows([row])[0] if source_key == "emision-servicios" else row


def _filter_source_for_profile(result: dict, profile: AccessProfile) -> dict:
    rows = scope_pending_rows(result["rows"], profile)
    filtered = {**result, "rows": rows}
    filtered["access"] = {
        "role": profile.role,
        "can_operate": profile.can_operate("pendientes"),
        "promotorias": list(profile.promotorias),
        "rfc": profile.rfc,
        "central_admin": profile.is_central_admin,
        "agents": [],
        "admins": _admin_responsible_options(),
    }
    filtered["inconsistencies"] = (
        _inconsistency_rows(result) if profile.is_central_admin else []
    )
    return filtered


def _filter_source_by_promotoria(result: dict, promotoria: str) -> dict:
    expected = clean_cell(promotoria).upper()
    rows = [
        row
        for row in result["rows"]
        if clean_cell(row.get("summary", {}).get("Promotoria", "")).upper()
        == expected
    ]
    return {**result, "rows": rows}


def _assigned_promotoria(requested: str, profile: AccessProfile) -> str:
    if not profile.can_operate("pendientes"):
        raise HTTPException(status_code=403, detail="Tu usuario sólo tiene acceso de consulta")
    if profile.is_agent:
        scope = resolve_agent_scope(profile)
        if not scope or not scope.keys or not profile_allows_insurer(profile, "METLIFE"):
            raise HTTPException(
                status_code=403,
                detail="Tu usuario no tiene un agente MetLife activo y vinculado",
            )
    allowed = tuple(profile.promotorias)
    if not allowed:
        raise HTTPException(status_code=403, detail="Tu usuario no tiene promotorías asignadas")
    if len(allowed) == 1:
        return allowed[0]
    selected = clean_cell(requested).upper()
    if selected not in allowed:
        raise HTTPException(
            status_code=422,
            detail="Selecciona una promotoría autorizada para tu usuario",
        )
    return selected


def _admin_responsible_options() -> list[dict[str, str]]:
    return [
        {"email": profile.username, "label": profile.username}
        for profile in sorted(list_access_profiles(), key=lambda item: item.username)
        if profile.is_admin
    ]


CLAIM_OWNERS = {
    'metlife': 'dayana.noriega@taiico.com',
    'sura': 'gilberto.gonzalez@taiico.com',
}


def _claim_responsible(policy_number: str, requested: str) -> str:
    number = clean_cell(policy_number).upper()
    insurers = set()
    if number:
        with SessionLocal() as db:
            column = func.upper(func.trim(Policy.policy_number))
            match = (func.ltrim(column, '0') == number.lstrip('0')
                     if number.isdigit() and number.lstrip('0') else column == number)
            insurers = {insurer for insurer, in db.query(Policy.insurer_id).filter(match).distinct()}
    selected = clean_cell(requested).casefold()
    if len(insurers) == 1:
        selected = CLAIM_OWNERS.get(next(iter(insurers)), selected)
    if selected not in CLAIM_OWNERS.values():
        raise HTTPException(422, 'Confirma la aseguradora. MetLife corresponde a Dayana y SURA a Gilberto.')
    return _assigned_responsible(selected)


def _assigned_responsible(requested: str) -> str:
    selected = clean_cell(requested).casefold()
    admin_emails = {
        option["email"].casefold()
        for option in _admin_responsible_options()
    }
    if not selected:
        raise HTTPException(status_code=422, detail="Selecciona al responsable del pendiente")
    if selected not in admin_emails:
        raise HTTPException(
            status_code=422,
            detail="El responsable debe ser un usuario con perfil Admin",
        )
    return selected


def parse_agents_workbook(workbook: bytes) -> list[dict[str, str]]:
    table = pd.read_excel(
        io.BytesIO(workbook),
        sheet_name="Datos",
        dtype=str,
        keep_default_na=False,
    )
    required = {"RFC", "Promotoria"}
    missing = sorted(required.difference(table.columns))
    if missing:
        raise ValueError(
            "La base de Agentes MetLife no contiene las columnas: " + ", ".join(missing)
        )

    agents: list[dict[str, str]] = []
    seen: set[str] = set()
    for _, row in table.iterrows():
        rfc = clean_cell(row.get("RFC")).upper()
        promotoria = clean_cell(row.get("Promotoria")).upper()
        if not rfc or not promotoria or rfc in seen:
            continue
        name_parts = [
            clean_cell(row.get("Nombres")),
            clean_cell(row.get("Apellido_Paterno")),
            clean_cell(row.get("Apellido_Materno")),
        ]
        name = " ".join(part for part in name_parts if part).title()
        if not name:
            name = clean_cell(row.get("Nombre")).title()
        agents.append({
            "rfc": rfc,
            "name": name or "Nombre no registrado",
            "promotoria": promotoria,
            "label": f"{rfc} - {name or 'Nombre no registrado'}",
        })
        seen.add(rfc)
    return sorted(agents, key=lambda agent: (agent["promotoria"], agent["name"], agent["rfc"]))


def load_agent_directory(service=None) -> list[dict[str, str]]:
    global _agent_cache
    cache_seconds = max(
        0,
        int(os.getenv("PENDING_AGENTS_CACHE_SECONDS", str(DEFAULT_CACHE_SECONDS))),
    )
    now = time.monotonic()
    with _agent_cache_lock:
        if _agent_cache and now < _agent_cache[0]:
            return _agent_cache[1]
        file_id = os.getenv(
            "GOOGLE_DRIVE_AGENTS_METLIFE_FILE_ID",
            DEFAULT_AGENTS_METLIFE_FILE_ID,
        ).strip()
        agents = parse_agents_workbook(_download_workbook(file_id, service))
        _agent_cache = (now + cache_seconds, agents)
        return agents


def _agent_options_for_profile(
    profile: AccessProfile,
    service=None,
) -> list[dict[str, str]]:
    allowed_promotorias = set(profile.promotorias)
    options = [
        agent
        for agent in load_agent_directory(service)
        if agent["promotoria"] in allowed_promotorias
    ]
    if profile.is_agent:
        options = [agent for agent in options if agent["rfc"] == profile.rfc]
    return options


def _assigned_agent_rfc(
    requested: str,
    promotoria: str,
    profile: AccessProfile,
    *,
    service=None,
    allow_empty: bool = False,
) -> str:
    selected = clean_cell(requested).upper()
    if not selected and allow_empty:
        return ""
    if not selected:
        raise HTTPException(status_code=422, detail="Selecciona un agente")
    matching = next(
        (
            agent for agent in _agent_options_for_profile(profile, service)
            if agent["rfc"] == selected and agent["promotoria"] == promotoria
        ),
        None,
    )
    if not matching:
        raise HTTPException(
            status_code=422,
            detail="Selecciona un agente perteneciente a la promotoría asignada",
        )
    return matching["rfc"]


def _ensure_row_access(row: dict, profile: AccessProfile, *, operation: bool = False) -> None:
    allowed = _filter_source_for_profile(
        {"rows": [row], "source": "", "title": "", "sheet_name": ""},
        profile,
    )["rows"]
    if not allowed:
        raise HTTPException(status_code=404, detail="Pendiente no encontrado")
    if operation and not profile.can_operate("pendientes"):
        raise HTTPException(status_code=403, detail="Tu usuario sólo tiene acceso de consulta")


def build_pending_drive_service():
    credentials, _ = default(scopes=[DRIVE_SCOPE])
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def _documents_root_id() -> str:
    return client_folders_parent_id()


def _rfc_from_row(row: dict) -> str:
    return normalize_rfc(row.get("summary", {}).get("RFC", ""))


def _client_name_from_row(row: dict) -> str:
    summary = row.get("summary", {})
    return clean_cell(
        summary.get("Contratante")
        or summary.get("Asegurado")
        or summary.get("ASEGURADO")
        or ""
    )


def _master_client_payload(client: Client) -> dict[str, str]:
    return {
        "id": client.id,
        "nombre": client.full_name,
        "rfc": normalize_rfc(client.rfc),
        "estado_identidad": client.identity_status or ("identified" if client.rfc else "prospect"),
        "expediente_url": client.drive_folder_url or "",
    }


def _resolve_pending_master_client(
    *,
    client_id: str = "",
    client_name: str,
    rfc: str = "",
) -> dict[str, str]:
    name = clean_cell(client_name)
    normalized_rfc = normalize_rfc(rfc)
    if not name:
        raise ValueError("El nombre del asegurado es obligatorio")
    if normalized_rfc and not valid_client_rfc(normalized_rfc):
        raise ValueError("Captura un RFC válido de persona física o moral")

    db = SessionLocal()
    try:
        client = None
        if clean_cell(client_id):
            client = db.query(Client).filter(Client.id == clean_cell(client_id)).first()
            if not client:
                raise ValueError("El cliente seleccionado ya no existe en el registro maestro")
        if not client and normalized_rfc:
            client = db.query(Client).filter(
                func.upper(func.trim(Client.rfc)) == normalized_rfc
            ).first()
        if not client:
            client = db.query(Client).filter(
                func.lower(func.trim(Client.full_name)) == name.casefold()
            ).first()

        if client:
            current_rfc = normalize_rfc(client.rfc)
            if normalized_rfc and current_rfc and current_rfc != normalized_rfc:
                raise ValueError(
                    f"{client.full_name} ya está identificado con el RFC {current_rfc}"
                )
            if normalized_rfc and not current_rfc:
                _assert_unique_rfc(db, normalized_rfc, excluding_id=client.id)
                client.rfc = normalized_rfc
                client.identity_status = "identified"
            db.commit()
            db.refresh(client)
            return _master_client_payload(client)

        _assert_unique_rfc(db, normalized_rfc or None)
        client = Client(
            full_name=name,
            rfc=normalized_rfc or None,
            identity_status="identified" if normalized_rfc else "prospect",
            responsible_user_id=_ensure_default_owner(db),
            status="active",
        )
        db.add(client)
        db.commit()
        db.refresh(client)
        return _master_client_payload(client)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _link_master_client_folder(client_id: str, folder: dict) -> None:
    if not client_id or not folder.get("id"):
        return
    db = SessionLocal()
    try:
        client = db.query(Client).filter(Client.id == client_id).first()
        if not client:
            return
        client.drive_folder_id = str(folder["id"])
        client.drive_folder_url = str(
            folder.get("webViewLink")
            or f"https://drive.google.com/drive/folders/{folder['id']}"
        )
        client.drive_folder_name = str(folder.get("name") or "")
        client.drive_verified_at = datetime.utcnow()
        client.identity_status = "identified"
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _folder_name_for_rfc(rfc: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "-", clean_cell(rfc).upper())
    if not cleaned:
        raise ValueError("El RFC es obligatorio para integrar el expediente")
    return cleaned[:180]


def _folder_descriptor_from_row(row: dict) -> str:
    summary = row.get("summary", {})
    return clean_cell(
        summary.get("Solicitud de")
        or summary.get("Trámite")
        or summary.get("Tipo de Trámite")
        or ""
    )


def _folder_timestamp_from_row(row: dict) -> str:
    summary = row.get("summary", {})
    value = next(
        (
            _summary_value(summary, header)
            for header in AUTOMATIC_START_DATE_HEADERS.values()
            if _summary_value(summary, header)
        ),
        "",
    )
    if not value:
        return ""
    text = clean_cell(value)
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        try:
            parsed = datetime(1899, 12, 30) + pd.to_timedelta(float(text), unit="D")
        except (OverflowError, ValueError):
            return ""
    else:
        parsed = pd.to_datetime(text, dayfirst=not bool(re.match(r"^\d{4}-", text)), errors="coerce")
        if pd.isna(parsed):
            return ""
    has_time = bool(re.search(r"(?:T|\s)\d{1,2}:\d{2}", text)) or (
        re.fullmatch(r"\d+(?:\.\d+)?", text) is not None and float(text) % 1 != 0
    )
    return parsed.strftime("%Y-%m-%d %H-%M" if has_time else "%Y-%m-%d")


def _legacy_folder_name_for_row(row: dict) -> str:
    descriptor = re.sub(r"[\\/:*?\"<>|]+", "-", _folder_descriptor_from_row(row))
    return f"Pendiente - {descriptor}"[:180] if descriptor else "Pendiente"


def _folder_name_for_row(row: dict) -> str:
    _folder_name_for_rfc(_rfc_from_row(row))
    legacy_name = _legacy_folder_name_for_row(row)
    timestamp = _folder_timestamp_from_row(row)
    return f"{timestamp} {legacy_name}"[:180] if timestamp else legacy_name


def _document_name_for(value: str, original_filename: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "-", clean_cell(value))
    if not cleaned:
        raise ValueError("El nombre del documento es obligatorio")
    original_suffix = Path(original_filename or "").suffix
    if original_suffix and not Path(cleaned).suffix:
        cleaned = f"{cleaned}{original_suffix.lower()}"
    return cleaned[:220]


def _list_child_folders(service, parent_id: str) -> list[dict]:
    folders: list[dict] = []
    page_token = None
    while True:
        response = service.files().list(
            q=(
                f"'{parent_id}' in parents and "
                f"mimeType = '{FOLDER_MIME_TYPE}' and trashed = false"
            ),
            fields="nextPageToken,files(id,name,webViewLink,createdTime,modifiedTime,appProperties)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=1000,
            pageToken=page_token,
        ).execute()
        folders.extend(response.get("files", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            return folders


def _client_folder_rfc(folder: dict) -> str:
    return normalize_rfc(clean_cell(folder.get("name", "")).split(" - ", 1)[0])


def _client_folder_for_row(service, row: dict, *, create: bool = False) -> dict | None:
    rfc = _folder_name_for_rfc(_rfc_from_row(row))
    if not valid_client_rfc(rfc):
        raise ValueError("Captura un RFC válido antes de integrar el expediente")
    with client_folder_creation_lock(rfc):
        existing = next(
            (folder for folder in _list_child_folders(service, _documents_root_id()) if _client_folder_rfc(folder) == rfc),
            None,
        )
        if existing or not create:
            return existing
        client_name = normalize_client_name(_client_name_from_row(row), rfc)
        if not client_name:
            raise ValueError("El nombre del cliente es obligatorio para crear su carpeta única")
        return service.files().create(
            body={
                "name": f"{rfc} - {client_name}"[:180],
                "parents": [_documents_root_id()],
                "mimeType": FOLDER_MIME_TYPE,
            },
            fields="id,name,webViewLink",
            supportsAllDrives=True,
        ).execute()


def _decorate_rows_with_folders(result: dict, service) -> dict:
    client_folders = {
        _client_folder_rfc(folder): folder
        for folder in _list_child_folders(service, _documents_root_id())
        if valid_client_rfc(_client_folder_rfc(folder))
    }
    pending_folders_by_client: dict[str, dict[str, list[dict]]] = {}
    for row in result["rows"]:
        rfc = _rfc_from_row(row)
        folder_name = _folder_name_for_row(row) if rfc else ""
        client_folder = client_folders.get(rfc)
        if client_folder and rfc not in pending_folders_by_client:
            grouped: dict[str, list[dict]] = {}
            for folder in _list_child_folders(service, client_folder["id"]):
                grouped.setdefault(clean_cell(folder.get("name", "")).casefold(), []).append(folder)
            for folders in grouped.values():
                folders.sort(key=lambda folder: clean_cell(folder.get("createdTime")))
            pending_folders_by_client[rfc] = grouped
        folders = pending_folders_by_client.get(rfc, {})
        if row.get('mesa_case_id'):
            matches = [folder for group in folders.values() for folder in group
                       if folder.get('id') == row.get('mesa_folder_id')
                       and folder.get('appProperties', {}).get('taiico_mesa_id') == row['mesa_case_id']]
            folder = matches[0] if len(matches) == 1 else None
            row['folder_name'] = clean_cell(folder.get('name')) if folder else ''
            row['folder_id'] = folder.get('id') if folder else None
            row['folder_url'] = (folder.get('webViewLink') or f"https://drive.google.com/drive/folders/{folder['id']}") if folder else None
            continue
        matches = folders.get(folder_name.casefold(), []) if folder_name else []
        folder = matches.pop(0) if matches else None
        # Before timestamps were added, identical pending types shared one folder.
        # A legacy folder may belong to only one row; later rows remain unlinked
        # and receive their own folder when requested.
        if not folder and folder_name:
            legacy_matches = folders.get(_legacy_folder_name_for_row(row).casefold(), [])
            folder = legacy_matches.pop(0) if legacy_matches else None
        row["folder_name"] = clean_cell(folder.get("name")) if folder else folder_name
        row["folder_id"] = folder.get("id") if folder else None
        row["folder_url"] = folder.get("webViewLink") if folder else None
    result["documents_folder_id"] = _documents_root_id()
    result["documents_folder_url"] = f"https://drive.google.com/drive/folders/{_documents_root_id()}"
    return result


def _create_folder_for_row(service, row: dict) -> dict:
    if row.get('mesa_case_id'):
        _decorate_rows_with_folders({'rows': [row]}, service)
        if not row.get('folder_id'):
            raise HTTPException(409, 'La carpeta vinculada desde Mesa no está disponible. Revisa el vínculo; no se creará otra carpeta.')
        return row
    folder_name = _folder_name_for_row(row)
    client_folder = _client_folder_for_row(service, row, create=True)
    assert client_folder is not None
    folder = service.files().create(
        body={
            "name": folder_name,
            "parents": [client_folder["id"]],
            "mimeType": FOLDER_MIME_TYPE,
        },
        fields="id,name,webViewLink",
        supportsAllDrives=True,
    ).execute()
    row["folder_name"] = folder_name
    row["folder_id"] = folder.get("id")
    row["folder_url"] = folder.get("webViewLink")
    return row


def _mesa_document_context(row):
    if not row.get('mesa_case_id'):
        return None
    with SessionLocal() as db:
        case = db.get(MesaCase, row['mesa_case_id'])
        if not case or case.folder_id != row.get('mesa_folder_id') or case.data.get('rfc') != _rfc_from_row(row):
            return None
        published = next((event for event in case.history if event['action'] == 'pending_registered'), None)
        return {'requirements': published.get('requirements', []) if published else [],
                'kinds': {document['drive_id']: document['kind'] for document in case.documents}}


def _requirements_for_row(row: dict, source_key: str = "") -> list[str]:
    mesa = _mesa_document_context(row)
    if mesa is not None:
        return mesa['requirements']
    if source_key == "siniestros":
        return list(SINIESTROS_DOCUMENT_REQUIREMENTS)
    summary = row.get("summary", {})
    return requirements_for(
        clean_cell(summary.get("Casificacion", "")),
        clean_cell(summary.get("Solicitud de", "")),
    )


def _download_workbook(file_id: str, service=None) -> bytes:
    service = service or build_pending_drive_service()
    with timed("drive"):
        output = io.BytesIO()
        request = service.files().get_media(
            fileId=file_id,
            supportsAllDrives=True,
        )
        downloader = MediaIoBaseDownload(output, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return output.getvalue()


def _normalize_spreadsheetml_namespace(xml: str) -> str:
    """Convert a prefixed SpreadsheetML root namespace to the default namespace.

    Excel accepts both ``<sheetData>`` and ``<s:sheetData>``.  The lightweight
    XML writer below intentionally works with the former so it can preserve the
    rest of the XLSX package byte-for-byte.  Normalize only the main spreadsheet
    namespace; relationship and extension prefixes remain untouched.
    """
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    match = re.search(rf'xmlns:([A-Za-z_][\w.-]*)="{re.escape(namespace)}"', xml)
    if not match:
        return xml
    prefix = match.group(1)
    xml = re.sub(
        rf'xmlns:{re.escape(prefix)}="{re.escape(namespace)}"',
        f'xmlns="{namespace}"',
        xml,
        count=1,
    )
    return xml.replace(f"<{prefix}:", "<").replace(f"</{prefix}:", "</")


def append_pending_record(workbook: bytes, source: PendingSource, values: dict[str, str]) -> tuple[bytes, int]:
    parsed = parse_pending_workbook(workbook, source)
    candidate_row = max((row["source_row"] for row in parsed["rows"]), default=1) + 1
    next_row = _next_available_sheet_row(workbook, source.sheet_name, candidate_row)
    header_columns = parsed["_core_header_columns"]
    missing = sorted(set(values).difference(header_columns))
    if missing:
        raise ValueError("La base no contiene las columnas: " + ", ".join(missing))
    indexed_values = {
        header_columns[header]: clean_cell(value)
        for header, value in values.items()
    }
    updated = _append_xlsx_row(workbook, source.sheet_name, next_row, indexed_values)
    _verify_registration_date(updated, source, next_row, values)
    return updated, next_row


def _verify_registration_date(workbook: bytes, source: PendingSource, row_number: int, expected: dict) -> None:
    header = AUTOMATIC_START_DATE_HEADERS.get(source.key)
    if not header or not expected.get(header):
        return
    parsed = parse_pending_workbook(workbook, source)
    row = next((r for r in parsed["rows"] if r["source_row"] == row_number), None)
    if not row or row["summary"].get(header) != expected[header]:
        raise ValueError(f"No se guardó el cambio porque se alteró {header} en la fila {row_number}.")


def _next_available_sheet_row(workbook: bytes, sheet_name: str, start_row: int) -> int:
    with zipfile.ZipFile(io.BytesIO(workbook), "r") as archive:
        sheet_xml = _normalize_spreadsheetml_namespace(
            archive.read(_worksheet_path(archive, sheet_name)).decode("utf-8"),
        )
    occupied_rows: set[int] = set()
    row_pattern = re.compile(
        r'<row\b(?=[^>]*\br="(\d+)")(?:[^>]*/>|[^>]*>.*?</row>)',
        re.DOTALL,
    )
    for row_match in row_pattern.finditer(sheet_xml):
        if _row_xml_has_content(row_match.group(0)):
            occupied_rows.add(int(row_match.group(1)))
    candidate = max(2, start_row)
    while candidate in occupied_rows:
        candidate += 1
    return candidate


def _row_xml_has_content(row_xml: str) -> bool:
    if re.search(r'<f\b', row_xml):
        return True
    return any(
        clean_cell(re.sub(r'<[^>]+>', '', value))
        for value in re.findall(r'<(?:v|t)\b[^>]*>(.*?)</(?:v|t)>', row_xml, re.DOTALL)
    )


def update_pending_record(
    workbook: bytes,
    source: PendingSource,
    source_row: int,
    values: dict[str, str],
    *,
    history_values: dict[str, str] | None = None,
    history_date: date | None = None,
) -> bytes:
    if any(_normalized_header(key) in {_normalized_header(h) for h in MESA_HEADERS} for key in values):
        raise ValueError('Los vínculos de Mesa son internos y no se pueden editar.')
    parsed = parse_pending_workbook(workbook, source)
    current_row = next(
        (row for row in parsed["rows"] if row["source_row"] == source_row),
        None,
    )
    if not current_row:
        raise ValueError(f"La fila {source_row} no existe en el archivo canónico")
    header_columns = parsed["_core_header_columns"]
    missing = sorted(set(values).difference(header_columns))
    if missing:
        raise ValueError("La base no contiene las columnas: " + ", ".join(missing))
    if not values:
        raise ValueError("No se recibieron cambios para guardar")
    if source.key == "emision-servicios" and any(
        _normalized_header(header) in {"casificacion", "clasificacion"} and value not in {"Vida", "GMM"}
        for header, value in values.items()
    ):
        raise ValueError("Selecciona Vida o GMM en Clasificación.")
    automatic_date_header = AUTOMATIC_START_DATE_HEADERS.get(source.key)
    if automatic_date_header and any(
        _normalized_header(header) == _normalized_header(automatic_date_header)
        for header in values
    ):
        raise ValueError(
            f"{automatic_date_header} se asigna automáticamente al crear el registro."
        )
    status_header = next(
        (header for header in values if _normalized_header(header) == "estatus actual"),
        None,
    )
    procedure_header = next(
        (header for header in values if _normalized_header(header) == "tipo de tramite"),
        None,
    )
    if (
        source.key == "emision-servicios"
        and status_header
        and clean_cell(values[status_header]) not in EMISION_SERVICIOS_STATUS_OPTIONS
    ):
        raise ValueError(
            "Estatus actual no válido. Selecciona una de las opciones vigentes."
        )
    siniestros_status_header = next(
        (header for header in values if _normalized_header(header) == "estatus"),
        None,
    )
    if (
        source.key == "siniestros"
        and siniestros_status_header
        and clean_cell(values[siniestros_status_header]) not in SINIESTROS_STATUS_OPTIONS
    ):
        raise ValueError(
            "Estatus no válido. Selecciona En Proceso, Pagado, Rechazado o Suspendido."
        )
    if (
        source.key == "emision-servicios"
        and procedure_header
        and clean_cell(values[procedure_header]) not in EMISION_SERVICIOS_PROCEDURE_OPTIONS
    ):
        raise ValueError(
            "Tipo de trámite no válido. Selecciona Emisión o Servicios."
        )
    updates = {
        (source_row, header_columns[header]): clean_cell(value)
        for header, value in values.items()
    }
    updated = _update_xlsx_cells(workbook, source.sheet_name, updates)
    change_comment = _field_change_comment(current_row["summary"], history_values or {})
    if change_comment:
        updated, _ = add_pending_follow_up(
            updated,
            source,
            source_row,
            change_comment,
            follow_up_date=history_date,
        )
    _verify_registration_date(updated, source, source_row, current_row["summary"])
    return updated


def _field_change_comment(original: dict[str, str], values: dict[str, str]) -> str:
    changes = []
    for field, value in values.items():
        new_value = clean_cell(value)
        if _summary_value(original, field) == new_value:
            continue
        changes.append(f"{field}: {new_value or '(vacío)'}")
    return "; ".join(changes)


def delete_pending_record(
    workbook: bytes,
    source: PendingSource,
    source_row: int,
) -> bytes:
    parsed = parse_pending_workbook(workbook, source)
    if source_row < 2 or not any(row["source_row"] == source_row for row in parsed["rows"]):
        raise ValueError(f"La fila {source_row} no existe en el archivo canónico")

    with zipfile.ZipFile(io.BytesIO(workbook), "r") as archive:
        sheet_path = _worksheet_path(archive, source.sheet_name)
        sheet_xml = _normalize_spreadsheetml_namespace(archive.read(sheet_path).decode("utf-8"))
        replacements = {
            sheet_path: _delete_sheet_row(sheet_xml, source_row).encode("utf-8"),
        }
        for table_path in _related_table_paths(archive, sheet_path):
            table_xml = _normalize_spreadsheetml_namespace(archive.read(table_path).decode("utf-8"))
            replacements[table_path] = _shrink_table_after_row_delete(
                table_xml,
                source_row,
            ).encode("utf-8")

        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as destination:
            for item in archive.infolist():
                content = replacements.get(item.filename, archive.read(item.filename))
                destination.writestr(item, content)
    return repair_workbook_integrity(output.getvalue())


def add_pending_follow_up(
    workbook: bytes,
    source: PendingSource,
    source_row: int,
    comment: str,
    follow_up_date: date | None = None,
) -> tuple[bytes, str]:
    comment = clean_cell(comment)
    if not comment:
        raise ValueError("El comentario de seguimiento es obligatorio")

    table = pd.read_excel(
        io.BytesIO(_workbook_for_tabular_read(workbook, source.sheet_name)),
        sheet_name=source.sheet_name,
        dtype=str,
        keep_default_na=False,
    )
    if source_row < 2 or source_row > len(table.index) + 1:
        raise ValueError(f"La fila {source_row} no existe en el archivo canónico")

    target_date = follow_up_date or datetime.now(ZoneInfo("America/Mexico_City")).date()
    headers = [clean_cell(column) for column in table.columns]
    core_column_count = _core_count_for_headers(source, headers)
    target_column = next(
        (
            index + 1 for index, header in enumerate(headers)
            if index >= core_column_count and _history_header_matches_date(header, target_date)
        ),
        None,
    )
    header_value = _format_follow_up_header(source, target_date)
    updates: dict[tuple[int, int], str] = {}
    if target_column is None:
        target_column = len(headers) + 1
        updates[(1, target_column)] = header_value
        existing_comment = ""
    else:
        header_value = headers[target_column - 1]
        existing_comment = clean_cell(table.iloc[source_row - 2, target_column - 1])

    updates[(source_row, target_column)] = (
        f"{existing_comment} | {comment}" if existing_comment else comment
    )
    return _update_xlsx_cells(workbook, source.sheet_name, updates), header_value


def _history_header_matches_date(value: str, target: date) -> bool:
    text = clean_cell(value).casefold()
    if not text:
        return False
    iso_match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if iso_match:
        try:
            return date(*map(int, iso_match.groups())) == target
        except ValueError:
            return False

    numeric_match = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$", text)
    if numeric_match:
        day, month, year = map(int, numeric_match.groups())
        year = year + 2000 if year < 100 else year
        try:
            return date(year, month, day) == target
        except ValueError:
            return False

    month_numbers = {
        "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
        "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
    }
    named_match = re.match(r"^(\d{1,2})\s*-\s*([a-záéíóú]{3})\s*(?:-\s*(\d{2,4}))?$", text)
    if not named_match or named_match.group(2) not in month_numbers:
        return False
    day = int(named_match.group(1))
    month = month_numbers[named_match.group(2)]
    year_text = named_match.group(3)
    year = target.year if not year_text else int(year_text)
    year = year + 2000 if year < 100 else year
    try:
        return date(year, month, day) == target
    except ValueError:
        return False


def _format_follow_up_header(source: PendingSource, value: date) -> str:
    if source.key == "siniestros":
        return value.strftime("%d/%m/%Y")
    month = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")[value.month - 1]
    return f"{value.day:02d}-{month}-{value.year % 100:02d}"


def _update_xlsx_cells(
    workbook: bytes,
    sheet_name: str,
    updates: dict[tuple[int, int], str],
) -> bytes:
    with zipfile.ZipFile(io.BytesIO(workbook), "r") as archive:
        sheet_path = _worksheet_path(archive, sheet_name)
        sheet_xml = _normalize_spreadsheetml_namespace(archive.read(sheet_path).decode("utf-8"))
        updated_xml = _upsert_sheet_cells(sheet_xml, updates)
        replacements = {sheet_path: updated_xml.encode("utf-8")}
        new_header = next(
            ((column, value) for (row, column), value in updates.items() if row == 1),
            None,
        )
        if new_header:
            column_number, header_value = new_header
            for table_path in _related_table_paths(archive, sheet_path):
                table_xml = _normalize_spreadsheetml_namespace(archive.read(table_path).decode("utf-8"))
                updated_table = _extend_table_definition(
                    table_xml,
                    column_number,
                    header_value,
                )
                if updated_table != table_xml:
                    replacements[table_path] = updated_table.encode("utf-8")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as destination:
            for item in archive.infolist():
                content = replacements.get(item.filename, archive.read(item.filename))
                destination.writestr(item, content)
    return repair_workbook_integrity(output.getvalue())


def _related_table_paths(archive: zipfile.ZipFile, sheet_path: str) -> list[str]:
    relationships_path = posixpath.join(
        posixpath.dirname(sheet_path),
        "_rels",
        f"{posixpath.basename(sheet_path)}.rels",
    )
    if relationships_path not in archive.namelist():
        return []
    relationships = ElementTree.fromstring(archive.read(relationships_path))
    namespace = "http://schemas.openxmlformats.org/package/2006/relationships"
    paths = []
    for relationship in relationships.findall(f"{{{namespace}}}Relationship"):
        if not relationship.attrib.get("Type", "").endswith("/table"):
            continue
        target = relationship.attrib.get("Target", "")
        path = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(posixpath.dirname(sheet_path), target))
        )
        if path in archive.namelist():
            paths.append(path)
    return paths


def _extend_table_definition(table_xml: str, column_number: int, header_value: str) -> str:
    table_ref = re.search(r'(<table\b[^>]*\bref=")([A-Z]+\d+):([A-Z]+)(\d+)(")', table_xml)
    if not table_ref:
        return table_xml
    current_end_column = _column_number(table_ref.group(3))
    if column_number <= current_end_column:
        return table_xml
    if column_number != current_end_column + 1:
        raise ValueError("La nueva columna de seguimiento no es contigua a la tabla")

    new_end = _column_letter(column_number)
    replacement = (
        f'{table_ref.group(1)}{table_ref.group(2)}:{new_end}{table_ref.group(4)}{table_ref.group(5)}'
    )
    table_xml = table_xml[:table_ref.start()] + replacement + table_xml[table_ref.end():]
    table_xml = re.sub(
        rf'(<autoFilter\b[^>]*\bref="[A-Z]+\d+:)[A-Z]+(\d+")',
        rf'\g<1>{new_end}\2',
        table_xml,
        count=1,
    )

    columns = re.search(r'(<tableColumns\b[^>]*\bcount=")(\d+)("[^>]*>)(.*?)(</tableColumns>)', table_xml, re.DOTALL)
    if not columns:
        raise ValueError("La tabla no contiene una definición de columnas válida")
    next_id = max(
        [int(value) for value in re.findall(r'<tableColumn\b[^>]*\bid="(\d+)"', columns.group(4))],
        default=0,
    ) + 1
    new_column = f'<tableColumn id="{next_id}" name={quoteattr(header_value)}/>'
    new_columns = (
        f'{columns.group(1)}{int(columns.group(2)) + 1}{columns.group(3)}'
        f'{columns.group(4)}{new_column}{columns.group(5)}'
    )
    return table_xml[:columns.start()] + new_columns + table_xml[columns.end():]


def _upsert_sheet_cells(sheet_xml: str, updates: dict[tuple[int, int], str]) -> str:
    for (row_number, column_number), value in sorted(updates.items()):
        row_pattern = re.compile(
            rf'<row\b(?=[^>]*\br="{row_number}")(?:[^>]*/>|[^>]*>.*?</row>)',
            re.DOTALL,
        )
        row_match = row_pattern.search(sheet_xml)
        if not row_match:
            raise ValueError(f"La fila {row_number} no existe en la pestaña")
        updated_row = _upsert_cell_in_row(row_match.group(0), row_number, column_number, value)
        sheet_xml = sheet_xml[:row_match.start()] + updated_row + sheet_xml[row_match.end():]
        sheet_xml = _extend_dimension_to_cell(sheet_xml, column_number, row_number)
    return sheet_xml


def _upsert_cell_in_row(row_xml: str, row_number: int, column_number: int, value: str) -> str:
    cell_reference = f"{_column_letter(column_number)}{row_number}"
    # Match self-closing cells first. Consuming their slash as an attribute
    # would extend a blank status cell through the next populated date.
    cell_pattern = re.compile(
        rf'<c\b[^>]*\br="{cell_reference}"(?:[^>]*/>|[^>]*>.*?</c>)',
        re.DOTALL,
    )
    existing = cell_pattern.search(row_xml)
    styles = _cell_styles(row_xml, row_number)
    style_value = styles.get(column_number)
    if style_value is None and styles:
        previous_columns = [column for column in styles if column < column_number]
        style_value = styles[max(previous_columns)] if previous_columns else styles[min(styles)]
    style = f' s="{style_value}"' if style_value is not None else ""
    cell = f'<c r="{cell_reference}"{style} t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>'
    if existing:
        return row_xml[:existing.start()] + cell + row_xml[existing.end():]
    if row_xml.endswith("/>"):
        return row_xml[:-2] + f">{cell}</row>"

    insertion_point = row_xml.rfind("</row>")
    for match in re.finditer(r'<c\b[^>]*\br="([A-Z]+)\d+"(?:[^>]*/>|[^>]*>.*?</c>)', row_xml, re.DOTALL):
        if _column_number(match.group(1)) > column_number:
            insertion_point = match.start()
            break
    return row_xml[:insertion_point] + cell + row_xml[insertion_point:]


def _append_xlsx_row(
    workbook: bytes,
    sheet_name: str,
    row_number: int,
    values: dict[int, str],
) -> bytes:
    with zipfile.ZipFile(io.BytesIO(workbook), "r") as archive:
        sheet_path = _worksheet_path(archive, sheet_name)
        sheet_xml = _normalize_spreadsheetml_namespace(archive.read(sheet_path).decode("utf-8"))
        updated_xml = _insert_sheet_row(sheet_xml, row_number, values)
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as destination:
            for item in archive.infolist():
                content = updated_xml.encode("utf-8") if item.filename == sheet_path else archive.read(item.filename)
                destination.writestr(item, content)
    return output.getvalue()


def _worksheet_path(archive: zipfile.ZipFile, sheet_name: str) -> str:
    workbook_root = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    main_namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationship_namespace = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    relationship_id = None
    for sheet in workbook_root.findall(f".//{{{main_namespace}}}sheet"):
        if sheet.attrib.get("name") == sheet_name:
            relationship_id = sheet.attrib.get(f"{{{relationship_namespace}}}id")
            break
    if not relationship_id:
        raise ValueError(f"No se encontró la pestaña {sheet_name}")

    relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    package_namespace = "http://schemas.openxmlformats.org/package/2006/relationships"
    for relationship in relationships.findall(f"{{{package_namespace}}}Relationship"):
        if relationship.attrib.get("Id") == relationship_id:
            target = relationship.attrib["Target"].lstrip("/")
            return target if target.startswith("xl/") else posixpath.normpath(posixpath.join("xl", target))
    raise ValueError(f"No se encontró el archivo interno de la pestaña {sheet_name}")


def _insert_sheet_row(sheet_xml: str, row_number: int, values: dict[int, str]) -> str:
    sheet_data = re.search(r"(<sheetData>)(.*?)(</sheetData>)", sheet_xml, flags=re.DOTALL)
    if not sheet_data:
        raise ValueError("La pestaña no contiene una tabla de datos válida")

    rows_xml = sheet_data.group(2)
    row_pattern = re.compile(
        r'<row\b(?=[^>]*\br="(\d+)")(?:[^>]*/>|[^>]*>.*?</row>)',
        re.DOTALL,
    )
    rows = list(row_pattern.finditer(rows_xml))
    existing_row = next((match for match in rows if int(match.group(1)) == row_number), None)
    if existing_row:
        if _row_xml_has_content(existing_row.group(0)):
            raise ValueError(f"La fila {row_number} ya está ocupada")
        updated_row = existing_row.group(0)
        for column_number, value in values.items():
            updated_row = _upsert_cell_in_row(updated_row, row_number, column_number, value)
        updated_rows = rows_xml[:existing_row.start()] + updated_row + rows_xml[existing_row.end():]
        updated_xml = sheet_xml[:sheet_data.start(2)] + updated_rows + sheet_xml[sheet_data.end(2):]
        return _extend_dimension(updated_xml, row_number)

    previous = next((match for match in reversed(rows) if int(match.group(1)) < row_number), None)
    styles = _cell_styles(previous.group(0), int(previous.group(1))) if previous else {}
    max_column = max([*styles.keys(), *values.keys()], default=max(values, default=1))
    cells = []
    for column in range(1, max_column + 1):
        cell_reference = f"{_column_letter(column)}{row_number}"
        style = f' s="{styles[column]}"' if column in styles else ""
        if column in values:
            cell_value = escape(values[column])
            cells.append(
                f'<c r="{cell_reference}"{style} t="inlineStr"><is><t xml:space="preserve">{cell_value}</t></is></c>'
            )
        elif column in styles:
            cells.append(f'<c r="{cell_reference}"{style}/>')
    new_row = f'<row r="{row_number}">{"".join(cells)}</row>'

    insertion_point = next((match.start() for match in rows if int(match.group(1)) > row_number), len(rows_xml))
    updated_rows = rows_xml[:insertion_point] + new_row + rows_xml[insertion_point:]
    updated_xml = sheet_xml[:sheet_data.start(2)] + updated_rows + sheet_xml[sheet_data.end(2):]
    return _extend_dimension(updated_xml, row_number)


def _delete_sheet_row(sheet_xml: str, row_number: int) -> str:
    sheet_data = re.search(r"(<sheetData>)(.*?)(</sheetData>)", sheet_xml, flags=re.DOTALL)
    if not sheet_data:
        raise ValueError("La pestaña no contiene una tabla de datos válida")

    row_pattern = re.compile(
        r'<row\b(?=[^>]*\br="(\d+)")(?:[^>]*/>|[^>]*>.*?</row>)',
        re.DOTALL,
    )
    found = False
    rebuilt_rows: list[str] = []
    cursor = 0
    for match in row_pattern.finditer(sheet_data.group(2)):
        rebuilt_rows.append(sheet_data.group(2)[cursor:match.start()])
        current_row = int(match.group(1))
        if current_row == row_number:
            found = True
        elif current_row > row_number:
            rebuilt_rows.append(
                _shift_sheet_row_number(match.group(0), current_row, current_row - 1),
            )
        else:
            rebuilt_rows.append(match.group(0))
        cursor = match.end()
    rebuilt_rows.append(sheet_data.group(2)[cursor:])
    if not found:
        raise ValueError(f"La fila {row_number} no existe en la pestaña")

    updated = (
        sheet_xml[:sheet_data.start(2)]
        + "".join(rebuilt_rows)
        + sheet_xml[sheet_data.end(2):]
    )
    return _shrink_dimension_after_row_delete(updated, row_number)


def _shift_sheet_row_number(row_xml: str, old_row: int, new_row: int) -> str:
    shifted = re.sub(
        rf'(<row\b[^>]*\br="){old_row}(")',
        rf'\g<1>{new_row}\2',
        row_xml,
        count=1,
    )
    shifted = re.sub(
        rf'(<c\b[^>]*\br="[A-Z]+){old_row}(")',
        rf'\g<1>{new_row}\2',
        shifted,
    )
    return re.sub(
        rf'(?<![A-Z0-9_])(\$?[A-Z]{{1,3}}\$?){old_row}(?!\d)',
        rf'\g<1>{new_row}',
        shifted,
    )


def _shrink_dimension_after_row_delete(sheet_xml: str, deleted_row: int) -> str:
    dimension = re.search(
        r'(<dimension\b[^>]*\bref="[A-Z]+\d+:)([A-Z]+)(\d+)(")',
        sheet_xml,
    )
    if not dimension or int(dimension.group(3)) < deleted_row:
        return sheet_xml
    replacement = (
        f"{dimension.group(1)}{dimension.group(2)}"
        f"{max(1, int(dimension.group(3)) - 1)}{dimension.group(4)}"
    )
    return sheet_xml[:dimension.start()] + replacement + sheet_xml[dimension.end():]


def _shrink_table_after_row_delete(table_xml: str, deleted_row: int) -> str:
    table_ref = re.search(
        r'(<table\b[^>]*\bref="[A-Z]+)(\d+):([A-Z]+)(\d+)(")',
        table_xml,
    )
    if not table_ref:
        return table_xml
    start_row = int(table_ref.group(2))
    end_row = int(table_ref.group(4))
    if not (start_row < deleted_row <= end_row):
        return table_xml

    new_end_row = max(start_row, end_row - 1)
    replacement = (
        f"{table_ref.group(1)}{start_row}:"
        f"{table_ref.group(3)}{new_end_row}{table_ref.group(5)}"
    )
    updated = table_xml[:table_ref.start()] + replacement + table_xml[table_ref.end():]
    return re.sub(
        r'(<autoFilter\b[^>]*\bref="[A-Z]+\d+:[A-Z]+)\d+(")',
        rf'\g<1>{new_end_row}\2',
        updated,
        count=1,
    )


def _cell_styles(row_xml: str, row_number: int) -> dict[int, str]:
    styles = {}
    for cell in re.finditer(r'<c\b([^>]*)\br="([A-Z]+)' + str(row_number) + r'"([^>]*)>', row_xml):
        attributes = cell.group(1) + cell.group(3)
        style = re.search(r'\bs="(\d+)"', attributes)
        if style:
            styles[_column_number(cell.group(2))] = style.group(1)
    return styles


def _column_letter(number: int) -> str:
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _column_number(letters: str) -> int:
    number = 0
    for character in letters:
        number = number * 26 + ord(character) - 64
    return number


def _extend_dimension(sheet_xml: str, row_number: int) -> str:
    match = re.search(r'<dimension ref="([A-Z]+\d+):([A-Z]+)(\d+)"', sheet_xml)
    if not match or int(match.group(3)) >= row_number:
        return sheet_xml
    replacement = f'<dimension ref="{match.group(1)}:{match.group(2)}{row_number}"'
    return sheet_xml[:match.start()] + replacement + sheet_xml[match.end():]


def _extend_dimension_to_cell(sheet_xml: str, column_number: int, row_number: int) -> str:
    match = re.search(r'<dimension ref="([A-Z]+)(\d+):([A-Z]+)(\d+)"', sheet_xml)
    if not match:
        return sheet_xml
    end_column = max(_column_number(match.group(3)), column_number)
    end_row = max(int(match.group(4)), row_number)
    replacement = (
        f'<dimension ref="{match.group(1)}{match.group(2)}:'
        f'{_column_letter(end_column)}{end_row}"'
    )
    return sheet_xml[:match.start()] + replacement + sheet_xml[match.end():]


def _upload_workbook(file_id: str, workbook: bytes, service) -> None:
    service.files().update(
        fileId=file_id,
        media_body=MediaIoBaseUpload(
            io.BytesIO(workbook),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            resumable=False,
        ),
        supportsAllDrives=True,
    ).execute()


def _source_file_id(source: PendingSource) -> str:
    file_id = os.getenv(source.file_id_env, source.default_file_id).strip()
    if not file_id:
        raise RuntimeError(f"{source.file_id_env} is not configured")
    return file_id


def _clear_source_cache(source_key: str) -> None:
    with _cache_lock:
        _cache.pop(source_key, None)
    data_cache.invalidate(f"pendientes:{source_key}")


def normalize_report_recipients(values: list[str]) -> list[str]:
    recipients: list[str] = []
    seen: set[str] = set()
    for value in values:
        for candidate in re.split(r"[,;\n]+", str(value or "")):
            recipient = candidate.strip().casefold()
            if not recipient:
                continue
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", recipient):
                raise ValueError(f"Dirección de correo inválida: {candidate.strip()}")
            if recipient not in seen:
                recipients.append(recipient)
                seen.add(recipient)
    if not recipients:
        raise ValueError("Ingresa al menos una dirección de correo válida")
    return recipients


def build_pending_reminder_report(
    emision_servicios: dict,
    siniestros: dict,
    generated_on: date | None = None,
    days_ahead: int = 15,
) -> dict:
    report_date = generated_on or datetime.now(ZoneInfo("America/Mexico_City")).date()
    window_end = report_date + timedelta(days=days_ahead)
    items: list[dict] = []
    for source in (emision_servicios, siniestros):
        for row in source.get("rows", []):
            summary = row.get("summary", {})
            reminder_value = _summary_value(summary, "Recordatorio Futuro")
            reminder_date = _parse_pending_date(reminder_value)
            if reminder_date is None or not report_date <= reminder_date <= window_end:
                continue
            items.append({
                "source": source.get("title", "Pendientes"),
                "source_row": row.get("source_row"),
                "reminder_date": reminder_date.isoformat(),
                "contratante": (
                    _summary_value(summary, "Contratante")
                    or _summary_value(summary, "Asegurado")
                    or _summary_value(summary, "ASEGURADO")
                ),
                "asegurado": _summary_value(summary, "Asegurado"),
                "rfc": _summary_value(summary, "RFC"),
                "poliza": _summary_value(summary, "Póliza") or _summary_value(summary, "Poliza"),
                "tramite": _summary_value(summary, "Solicitud de") or _summary_value(summary, "Trámite"),
                "estatus": _summary_value(summary, "Estatus actual") or _summary_value(summary, "Estatus"),
                "responsable": _summary_value(summary, "Responsable"),
            })
    items.sort(key=lambda item: (item["reminder_date"], item["source"], item["contratante"]))
    return {
        "generated_on": report_date.isoformat(),
        "window_end": window_end.isoformat(),
        "count": len(items),
        "items": items,
    }


def pending_reminder_text(report: dict) -> str:
    lines = [
        "Recordatorio de Pendientes",
        f"Periodo: {report['generated_on']} al {report['window_end']}",
        "",
    ]
    if not report["items"]:
        lines.append("No hay pendientes con recordatorio durante los próximos 15 días.")
    for item in report["items"]:
        lines.append(
            f"- {item['reminder_date']} | {item['source']} | "
            f"{item['contratante'] or '—'} | Póliza {item['poliza'] or '—'} | "
            f"{item['tramite'] or '—'} | {item['estatus'] or '—'} | "
            f"Responsable: {item['responsable'] or '—'}"
        )
    return "\n".join(lines)


def pending_reminder_html(report: dict) -> str:
    rows = "".join(
        "<tr>"
        f"<td>{escape(item['reminder_date'])}</td>"
        f"<td>{escape(item['source'])}</td>"
        f"<td>{escape(item['contratante'] or '—')}</td>"
        f"<td>{escape(item['poliza'] or '—')}</td>"
        f"<td>{escape(item['tramite'] or '—')}</td>"
        f"<td>{escape(item['estatus'] or '—')}</td>"
        f"<td>{escape(item['responsable'] or '—')}</td>"
        "</tr>"
        for item in report["items"]
    )
    if not rows:
        rows = '<tr><td colspan="7">No hay pendientes con recordatorio durante los próximos 15 días.</td></tr>'
    return (
        '<div style="font-family:Arial,sans-serif;color:#172033">'
        '<h1 style="color:#0b4a73">Recordatorio de Pendientes</h1>'
        f"<p>Periodo: <strong>{escape(report['generated_on'])}</strong> al "
        f"<strong>{escape(report['window_end'])}</strong></p>"
        '<table style="border-collapse:collapse;width:100%"><thead><tr>'
        '<th>Fecha</th><th>Módulo</th><th>Contratante</th><th>Póliza</th>'
        '<th>Trámite</th><th>Estatus</th><th>Responsable</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )


def deliver_pending_reminder_report(
    recipients: list[str],
    *,
    sender_username: str,
) -> dict:
    normalized_recipients = normalize_report_recipients(recipients)
    service = build_pending_drive_service()
    for source_key in SOURCES:
        _clear_source_cache(source_key)
    report = build_pending_reminder_report(
        load_pending_source(SOURCES["emision-servicios"], service),
        load_pending_source(SOURCES["siniestros"], service),
    )
    send_email_smtp(
        subject="Recordatorio de Pendientes",
        body=pending_reminder_text(report),
        html_body=pending_reminder_html(report),
        recipients=normalized_recipients,
        cc_recipients=[],
        settings=smtp_settings_for(sender_username),
    )
    return {
        "sent": True,
        "recipients": normalized_recipients,
        "generated_on": report["generated_on"],
        "window_end": report["window_end"],
        "count": report["count"],
    }


def deliver_pending_report(
    recipients: list[str],
    *,
    sender_username: str,
    profile: AccessProfile | None = None,
    promotoria: str | None = None,
) -> dict:
    normalized_recipients = normalize_report_recipients(recipients)
    service = build_pending_drive_service()
    for source_key in SOURCES:
        _clear_source_cache(source_key)
    emision = load_pending_source(SOURCES["emision-servicios"], service)
    siniestros = load_pending_source(SOURCES["siniestros"], service)
    if profile is not None:
        emision = _filter_source_for_profile(emision, profile)
        siniestros = _filter_source_for_profile(siniestros, profile)
    if promotoria:
        emision = _filter_source_by_promotoria(emision, promotoria)
        siniestros = _filter_source_by_promotoria(siniestros, promotoria)
    report = build_pending_report(emision, siniestros)
    settings = smtp_settings_for(sender_username)
    subject_scope = f" {clean_cell(promotoria).upper()}" if promotoria else " TAIICO"
    send_email_smtp(
        subject=f"Informe de pendientes{subject_scope} - {report['generated_on']}",
        body=pending_report_text(report),
        html_body=pending_report_html(report),
        recipients=normalized_recipients,
        cc_recipients=[],
        settings=settings,
    )
    return {
        "sent": True,
        "recipient": ", ".join(normalized_recipients),
        "recipients": normalized_recipients,
        "generated_on": report["generated_on"],
        "promotoria": clean_cell(promotoria).upper() if promotoria else None,
        "report": report,
    }


def assignment_inconsistency_text(report: dict) -> str:
    lines = [
        "Inconsistencias de asignación de pendientes",
        f"Fecha: {report['generated_on']}",
        "",
    ]
    for item in report["inconsistencies"]:
        lines.append(
            f"- {item['source']} fila {item['source_row']} | "
            f"{item['asegurado'] or '—'} | {item['poliza'] or '—'} | "
            f"{'; '.join(item['problems'])} | {item['action']}"
        )
    if not report["inconsistencies"]:
        lines.append("No se detectaron inconsistencias.")
    return "\n".join(lines)


def assignment_inconsistency_html(report: dict) -> str:
    rows = "".join(
        "<tr>"
        f"<td>{escape(item['source'])}</td>"
        f"<td>{item['source_row']}</td>"
        f"<td>{escape(item['asegurado'] or '—')}</td>"
        f"<td>{escape(item['poliza'] or '—')}</td>"
        f"<td>{escape('; '.join(item['problems']))}</td>"
        f"<td>{escape(item['action'])}</td>"
        "</tr>"
        for item in report["inconsistencies"]
    )
    if not rows:
        rows = '<tr><td colspan="6">No se detectaron inconsistencias.</td></tr>'
    return (
        "<!doctype html><html><body style=\"font-family:Arial,sans-serif;color:#0f172a\">"
        "<style>th,td{padding:8px;border:1px solid #cbd5e1;text-align:left}"
        "th{background:#fef3c7}</style>"
        "<h1>Inconsistencias de asignación de pendientes</h1>"
        f"<p>Fecha: {escape(report['generated_on'])}</p>"
        "<table style=\"border-collapse:collapse;width:100%\"><thead><tr>"
        "<th>Base</th><th>Fila</th><th>Asegurado</th><th>Póliza</th>"
        "<th>Problema detectado</th><th>Acción requerida</th>"
        f"</tr></thead><tbody>{rows}</tbody></table></body></html>"
    )


def deliver_assignment_inconsistency_report(
    recipients: list[str],
    *,
    sender_username: str,
) -> dict:
    normalized_recipients = normalize_report_recipients(recipients)
    service = build_pending_drive_service()
    report = build_pending_report(
        load_pending_source(SOURCES["emision-servicios"], service),
        load_pending_source(SOURCES["siniestros"], service),
    )
    settings = smtp_settings_for(sender_username)
    send_email_smtp(
        subject=f"Inconsistencias de asignación de pendientes - {report['generated_on']}",
        body=assignment_inconsistency_text(report),
        html_body=assignment_inconsistency_html(report),
        recipients=normalized_recipients,
        cc_recipients=[],
        settings=settings,
    )
    return {
        "sent": True,
        "recipients": normalized_recipients,
        "generated_on": report["generated_on"],
        "count": len(report["inconsistencies"]),
    }


def load_pending_source(source: PendingSource, service=None) -> dict:
    cache_seconds = max(
        0,
        int(os.getenv("PENDING_SOURCES_CACHE_SECONDS", str(DEFAULT_CACHE_SECONDS))),
    )
    def load_fresh() -> dict:
        active_service = build_pending_drive_service()
        file_id = _source_file_id(source)
        workbook = _download_workbook(file_id, active_service)
        with timed("excel"):
            result = parse_pending_workbook(workbook, source)
        result.pop("_core_header_columns", None)
        _decorate_rows_with_folders(result, active_service)
        result["source_file_id"] = file_id
        return result

    return data_cache.get_or_load(
        f"pendientes:{source.key}",
        load_fresh,
        ttl_seconds=cache_seconds,
    ).value


@router.post("/report")
def send_pending_report(
    request: PendingReportRequest,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    requested_recipients = list(request.emails)
    if request.email:
        requested_recipients.append(request.email)
    try:
        return deliver_pending_report(
            requested_recipients,
            sender_username=profile.username,
            profile=profile,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No fue posible enviar el informe de pendientes: {exc}",
        ) from exc


@router.get("/access-options")
def pending_access_options(
    profile: AccessProfile = Depends(current_access_profile),
):
    return {
        "role": profile.role,
        "can_operate": profile.can_operate("pendientes"),
        "promotorias": list(profile.promotorias),
        "rfc": profile.rfc,
        "central_admin": profile.is_central_admin,
        "agents": _agent_options_for_profile(profile),
        "admins": _admin_responsible_options(),
    }


@router.get("/client-directory")
def pending_client_directory(
    profile: AccessProfile = Depends(require_module_access("pendientes")),
):
    db = SessionLocal()
    try:
        return [
            _master_client_payload(client)
            for client in scope_client_query(db.query(Client), profile).order_by(Client.full_name).all()
        ]
    finally:
        db.close()


@router.get("/commercial")
def get_commercial_pending(
    profile: AccessProfile = Depends(current_access_profile),
):
    return list_commercial_pending(profile)


@router.patch("/commercial/{task_id}")
def patch_commercial_pending(
    task_id: str,
    payload: CommercialTaskUpdate,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    return {"updated": True, "task": update_commercial_task(task_id, payload.status, profile)}


@router.get("/{source_key}")
async def get_pending_source(
    source_key: str,
    profile: AccessProfile = Depends(current_access_profile),
):
    source = SOURCES.get(source_key)
    if not source:
        raise HTTPException(status_code=404, detail="Unknown pending source")
    try:
        filtered = _filter_source_for_profile(load_pending_source(source), profile)
        if source_key == "emision-servicios":
            filtered["rows"] = _classified_rows(filtered["rows"])
        filtered["access"]["agents"] = _agent_options_for_profile(profile)
        if source_key == 'siniestros':
            filtered['access']['admins'] = [
                {'email': option['email'], 'label': ('MetLife · Dayana' if option['email']==CLAIM_OWNERS['metlife'] else 'SURA · Gilberto')}
                for option in filtered['access']['admins'] if option['email'] in CLAIM_OWNERS.values()
            ]
        return filtered
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Unable to load canonical {source.title} workbook: {exc}",
        ) from exc


@router.post("/emision-servicios")
def create_emision_servicios_pending(
    request: EmisionServiciosCreateRequest,
    background_tasks: BackgroundTasks,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    return register_service_pending(request, profile, background_tasks)


def register_service_pending(request: EmisionServiciosCreateRequest, profile: AccessProfile,
                             background_tasks: BackgroundTasks | None, *, notify: bool = True):
    allowed_requests = GMM_REQUEST_OPTIONS if request.casificacion == "GMM" else VIDA_REQUEST_OPTIONS
    selected_requests = split_request_types(request.solicitud_de)
    invalid_requests = [
        selected_request
        for selected_request in selected_requests
        if selected_request not in allowed_requests
    ]
    if not selected_requests or invalid_requests:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Solicitud de no válida para {request.casificacion}: "
                + ", ".join(invalid_requests or ["sin selección"])
            ),
        )
    try:
        master_client = _resolve_pending_master_client(
            client_id=request.client_id,
            client_name=request.asegurado,
            rfc=request.rfc,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    promotoria = _assigned_promotoria(request.promotoria, profile)
    values = {
        "Contratante": master_client["nombre"],
        "Asegurado": request.insured_name,
        "RFC": master_client["rfc"],
        "Póliza": request.poliza,
        "Casificacion": request.casificacion,
        "Tipo de Trámite": request.tipo_tramite,
        "Solicitud de": ", ".join(selected_requests),
        "Promotoria": promotoria,
        "RFC Agente": _assigned_agent_rfc(request.rfc_agente, promotoria, profile),
        "Responsable": _assigned_responsible(request.responsable),
        "Recordatorio Futuro": request.recordatorio_futuro,
        "Monto": request.monto,
        **_automatic_creation_values(SOURCES["emision-servicios"]),
    }
    return _create_pending_record(
        SOURCES["emision-servicios"],
        values,
        master_client_id=master_client["id"],
        created_by=profile.username,
        request_id=request.request_id,
        background_tasks=background_tasks,
        notify=notify,
    )


@router.post("/siniestros")
def create_siniestros_pending(
    request: SiniestrosCreateRequest,
    background_tasks: BackgroundTasks,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    try:
        master_client = _resolve_pending_master_client(
            client_id=request.client_id,
            client_name=request.asegurado,
            rfc=request.rfc,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    promotoria = _assigned_promotoria(request.promotoria, profile)
    values = {
        "Contratante": master_client["nombre"],
        "Asegurado": request.insured_name,
        "RFC": master_client["rfc"],
        "Póliza": request.poliza,
        "Tipo de Trámite": request.tipo_tramite,
        "Trámite": request.tramite,
        "Estatus": request.estatus,
        "Promotoria": promotoria,
        "RFC Agente": _assigned_agent_rfc(request.rfc_agente, promotoria, profile),
        "Responsable": _claim_responsible(request.poliza, request.responsable),
        "Recordatorio Futuro": request.recordatorio_futuro,
        **_automatic_creation_values(SOURCES["siniestros"]),
    }
    return _create_pending_record(
        SOURCES["siniestros"],
        values,
        master_client_id=master_client["id"],
        created_by=profile.username,
        request_id=request.request_id,
        background_tasks=background_tasks,
    )


def _notify_assigned_responsible(
    source: PendingSource,
    row: dict,
    *,
    created_by: str,
) -> str | None:
    summary = row.get("summary", {})
    recipient = clean_cell(summary.get("Responsable")).casefold()
    if not recipient:
        return "El pendiente se guardó, pero no se encontró al responsable para notificarlo."
    insured = clean_cell(
        summary.get("Contratante")
        or summary.get("Asegurado")
        or summary.get("ASEGURADO")
    ) or "Sin nombre"
    policy = clean_cell(summary.get("Póliza") or summary.get("POLIZA")) or "Sin póliza"
    request_name = clean_cell(summary.get("Solicitud de") or summary.get("Trámite")) or source.title
    body = (
        f"Hola,\n\n"
        f"Se te asignó un nuevo pendiente en TAIICO CRM.\n\n"
        f"Módulo: {source.title}\n"
        f"Contratante: {insured}\n"
        f"Póliza: {policy}\n"
        f"Trámite: {request_name}\n"
        f"Registrado por: {created_by or 'TAIICO CRM'}\n\n"
        f"Ingresa a https://taiico-crm.com/pendientes para consultar el detalle y dar seguimiento.\n\n"
        f"Saludos,\nTAIICO OS"
    )
    try:
        settings = smtp_settings_for(created_by) if created_by else None
        if not settings:
            settings = smtp_settings_for("alberto.alfaro@taiico.com")
        send_email_smtp(
            subject=f"Nuevo pendiente asignado: {insured}",
            body=body,
            recipients=[recipient],
            attachments=[],
            cc_recipients=[],
            settings=settings,
        )
        return None
    except Exception as exc:
        return f"El pendiente se guardó, pero no fue posible notificar a {recipient}: {exc}"


def _create_pending_record(
    source: PendingSource,
    values: dict[str, str],
    *,
    master_client_id: str = "",
    created_by: str = "",
    request_id: str = "",
    background_tasks: BackgroundTasks | None = None,
    notify: bool = True,
):
    client_name = clean_cell(
        values.get("Contratante")
        or values.get("Asegurado")
        or values.get("ASEGURADO")
    )
    if not client_name:
        raise HTTPException(status_code=422, detail="El nombre del contratante es obligatorio")
    try:
        normalized_request_id = clean_cell(request_id)
        with _write_lock:
            if normalized_request_id and normalized_request_id in _creation_requests:
                return {
                    **_creation_requests[normalized_request_id],
                    "deduplicated": True,
                }
            service = build_pending_drive_service()
            file_id = _source_file_id(source)
            updated, source_row = append_pending_record(
                _download_workbook(file_id, service),
                source,
                values,
            )
            _upload_workbook(file_id, updated, service)
            _clear_source_cache(source.key)
            refreshed = load_pending_source(source, service)
            created = next((row for row in refreshed["rows"] if row["source_row"] == source_row), None)
            if not created:
                raise RuntimeError("El registro se guardó, pero no pudo releerse desde Drive")
            response = {
                "created": True,
                "row": created,
                "folder_warning": None,
                "notification_warning": None,
                "notification_queued": bool(background_tasks),
                "deduplicated": False,
            }
            if normalized_request_id:
                _creation_requests[normalized_request_id] = response
                while len(_creation_requests) > _MAX_CREATION_REQUESTS:
                    _creation_requests.pop(next(iter(_creation_requests)))

        if _rfc_from_row(created) and not created.get("folder_id"):
            try:
                client_folder = _client_folder_for_row(service, created, create=True)
                if client_folder:
                    _link_master_client_folder(master_client_id, client_folder)
                _create_folder_for_row(service, created)
                _clear_source_cache(source.key)
            except Exception as exc:
                response["folder_warning"] = (
                    f"El registro se guardó, pero no fue posible crear su carpeta: {exc}"
                )
        if not notify:
            return response
        if background_tasks:
            background_tasks.add_task(
                _notify_assigned_responsible,
                source,
                created,
                created_by=created_by,
            )
        else:
            response["notification_warning"] = _notify_assigned_responsible(
                source,
                created,
                created_by=created_by,
            )
        return response
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No fue posible registrar el pendiente en {source.title}: {exc}",
        ) from exc


def _get_pending_row(source_key: str, source_row: int, service=None) -> tuple[PendingSource, dict]:
    source = SOURCES.get(source_key)
    if not source:
        raise HTTPException(status_code=404, detail="Fuente de pendientes no encontrada")
    result = load_pending_source(source, service)
    row = next((item for item in result["rows"] if item["source_row"] == source_row), None)
    if not row:
        raise HTTPException(status_code=404, detail="Pendiente no encontrado en el archivo canónico")
    return source, row


@router.patch("/{source_key}/{source_row}")
def update_pending(
    source_key: str,
    source_row: int,
    request: PendingUpdateRequest,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    source = SOURCES.get(source_key)
    if not source:
        raise HTTPException(status_code=404, detail="Fuente de pendientes no encontrada")
    values = {clean_cell(key): clean_cell(value) for key, value in request.values.items()}
    if any(_normalized_header(key) in {_normalized_header(h) for h in MESA_HEADERS} for key in values):
        raise HTTPException(422, 'Los vínculos de Mesa no se pueden editar desde Pendientes.')
    if "RFC" in values:
        values["RFC"] = values["RFC"].upper()
    if source.key == "emision-servicios":
        for header in tuple(values):
            if _normalized_header(header) == "monto":
                values[header] = normalize_pending_amount(values[header])
    try:
        with _write_lock:
            service = build_pending_drive_service()
            _, original_row = _get_pending_row(source_key, source_row, service)
            _ensure_row_access(original_row, profile, operation=True)
            if original_row.get('mesa_case_id') and 'RFC' in values and values['RFC'] != _rfc_from_row(original_row):
                raise HTTPException(409, 'El RFC está vinculado a un movimiento de Mesa. Crea otro movimiento para otra identidad.')
            merged_summary = {**original_row["summary"], **values}
            if "Promotoria" in values or "RFC Agente" in values:
                assigned_promotoria = _assigned_promotoria(
                    clean_cell(merged_summary.get("Promotoria")),
                    profile,
                )
                values["Promotoria"] = assigned_promotoria
                values["RFC Agente"] = _assigned_agent_rfc(
                    clean_cell(merged_summary.get("RFC Agente")),
                    assigned_promotoria,
                    profile,
                    service=service,
                    allow_empty=True,
                )
                merged_summary = {**original_row["summary"], **values}
            responsible_header = next(
                (
                    header
                    for header in merged_summary
                    if _normalized_header(header) == "responsable"
                ),
                "Responsable",
            )
            requested_owner = clean_cell(merged_summary.get(responsible_header))
            assigned_responsible = (
                _claim_responsible(merged_summary.get('Póliza', ''), requested_owner)
                if source_key == 'siniestros' else _assigned_responsible(requested_owner)
            )
            if (source_key == 'siniestros' and assigned_responsible != requested_owner) or any(
                _normalized_header(header) == "responsable" for header in values
            ):
                values[responsible_header] = assigned_responsible
                merged_summary[responsible_header] = assigned_responsible
            history_values = dict(values)
            values.update(_derived_day_values(merged_summary))
            master_client = None
            identity_name_headers = {"Contratante"}
            identity_fields_changed = bool(
                ({"RFC"} | identity_name_headers).intersection(history_values)
            )
            if identity_fields_changed:
                master_client = _resolve_pending_master_client(
                    client_name=clean_cell(
                        merged_summary.get("Contratante")
                        or merged_summary.get("Asegurado")
                        or merged_summary.get("ASEGURADO")
                    ),
                    rfc=clean_cell(merged_summary.get("RFC")),
                )
            file_id = _source_file_id(source)
            updated_workbook = update_pending_record(
                _download_workbook(file_id, service),
                source,
                source_row,
                values,
                history_values=history_values,
            )
            _upload_workbook(file_id, updated_workbook, service)
            _clear_source_cache(source.key)
            refreshed = load_pending_source(source, service)
            updated_row = next(
                (row for row in refreshed["rows"] if row["source_row"] == source_row),
                None,
            )
            if not updated_row:
                raise RuntimeError("Los cambios se guardaron, pero no pudieron releerse desde Drive")

            folder_warning = None
            new_rfc = _rfc_from_row(updated_row)
            old_folder_id = original_row.get("folder_id")
            if new_rfc:
                try:
                    client_folder = _client_folder_for_row(service, updated_row, create=True)
                    if master_client and client_folder:
                        _link_master_client_folder(master_client["id"], client_folder)
                    target_name = _folder_name_for_row(updated_row)
                    if old_folder_id:
                        folder = service.files().update(
                            fileId=old_folder_id,
                            body={"name": target_name},
                            fields="id,name,webViewLink",
                            supportsAllDrives=True,
                        ).execute()
                        updated_row["folder_name"] = target_name
                        updated_row["folder_id"] = folder.get("id")
                        updated_row["folder_url"] = folder.get("webViewLink")
                    elif not updated_row.get("folder_id"):
                        _create_folder_for_row(service, updated_row)
                    elif updated_row.get("folder_name") != target_name:
                        folder = service.files().update(
                            fileId=updated_row["folder_id"],
                            body={"name": target_name},
                            fields="id,name,webViewLink",
                            supportsAllDrives=True,
                        ).execute()
                        updated_row["folder_name"] = target_name
                        updated_row["folder_url"] = folder.get("webViewLink")
                    _clear_source_cache(source.key)
                except Exception as exc:
                    folder_warning = (
                        "Los datos se guardaron, pero no fue posible sincronizar la carpeta: "
                        f"{exc}"
                    )
        return {"updated": True, "row": _display_row(source_key, updated_row), "folder_warning": folder_warning}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No fue posible actualizar el pendiente en {source.title}: {exc}",
        ) from exc


@router.delete("/{source_key}/{source_row}")
def delete_pending(
    source_key: str,
    source_row: int,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    source = SOURCES.get(source_key)
    if not source:
        raise HTTPException(status_code=404, detail="Fuente de pendientes no encontrada")
    try:
        with _write_lock:
            service = build_pending_drive_service()
            _, row = _get_pending_row(source_key, source_row, service)
            _ensure_row_access(row, profile, operation=True)
            file_id = _source_file_id(source)
            updated_workbook = delete_pending_record(
                _download_workbook(file_id, service),
                source,
                source_row,
            )
            _upload_workbook(file_id, updated_workbook, service)
            _clear_source_cache(source.key)
        return {
            "deleted": True,
            "source_row": source_row,
            "folder_preserved": True,
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No fue posible eliminar el pendiente en {source.title}: {exc}",
        ) from exc


@router.post("/{source_key}/{source_row}/follow-up")
def create_pending_follow_up(
    source_key: str,
    source_row: int,
    request: PendingFollowUpRequest,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    source = SOURCES.get(source_key)
    if not source:
        raise HTTPException(status_code=404, detail="Fuente de pendientes no encontrada")
    try:
        with _write_lock:
            service = build_pending_drive_service()
            _, row = _get_pending_row(source_key, source_row, service)
            _ensure_row_access(row, profile, operation=True)
            file_id = _source_file_id(source)
            updated_workbook, date_header = add_pending_follow_up(
                _download_workbook(file_id, service),
                source,
                source_row,
                request.comment,
            )
            _upload_workbook(file_id, updated_workbook, service)
            _clear_source_cache(source.key)
            refreshed = load_pending_source(source, service)
            updated_row = next(
                (row for row in refreshed["rows"] if row["source_row"] == source_row),
                None,
            )
        if not updated_row:
            raise RuntimeError("El seguimiento se guardó, pero no pudo releerse desde Drive")
        return {"updated": True, "date_header": date_header, "row": _display_row(source_key, updated_row)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No fue posible guardar el seguimiento en {source.title}: {exc}",
        ) from exc


@router.get("/{source_key}/{source_row}/documents")
def get_pending_documents(
    source_key: str,
    source_row: int,
    profile: AccessProfile = Depends(current_access_profile),
):
    try:
        service = build_pending_drive_service()
        _, row = _get_pending_row(source_key, source_row, service)
        _ensure_row_access(row, profile)
        if not row.get("folder_id"):
            return {
                "row": _display_row(source_key, row),
                "folder_missing": True,
                "required_documents": _requirements_for_row(row, source_key),
                "documents": [],
            }
        response = service.files().list(
            q=f"'{row['folder_id']}' in parents and trashed = false",
            fields="files(id,name,mimeType,webViewLink,modifiedTime,size)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            orderBy="folder,name",
            pageSize=1000,
        ).execute()
        mesa = _mesa_document_context(row)
        documents = response.get('files', [])
        if mesa:
            for document in documents:
                if document['id'] in mesa['kinds']:
                    document['kind'] = mesa['kinds'][document['id']]
                    document['webViewLink'] = f"/api/pendientes/{source_key}/{source_row}/documents/{document['id']}"
        return {
            "row": _display_row(source_key, row),
            "folder_missing": False,
            "required_documents": _requirements_for_row(row, source_key),
            "documents": documents,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No fue posible consultar el expediente: {exc}") from exc


@router.get('/{source_key}/{source_row}/documents/{document_id}')
def download_pending_document(source_key: str, source_row: int, document_id: str,
                              profile: AccessProfile = Depends(current_access_profile)):
    from urllib.parse import quote
    if not profile.can_read('pendientes'):
        raise HTTPException(403, 'Tu usuario no tiene acceso a Pendientes.')
    service = build_pending_drive_service()
    _, row = _get_pending_row(source_key, source_row, service)
    _ensure_row_access(row, profile)
    if not row.get('folder_id'):
        raise HTTPException(404, 'La carpeta no está disponible.')
    try:
        metadata = service.files().get(fileId=document_id, fields='id,name,parents,trashed,size', supportsAllDrives=True).execute()
        if metadata.get('trashed') or row['folder_id'] not in metadata.get('parents', []):
            raise HTTPException(404, 'El documento no pertenece a este movimiento.')
        if int(metadata.get('size', 0)) > MAX_DOCUMENT_BYTES:
            raise HTTPException(413, 'El documento supera el límite de descarga.')
        content = service.files().get_media(fileId=document_id, supportsAllDrives=True).execute()
        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(413, 'El documento supera el límite de descarga.')
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, 'No fue posible descargar el documento. Intenta nuevamente.') from exc
    return Response(content, media_type='application/octet-stream', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(metadata.get('name', 'documento'), safe=''),
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post("/{source_key}/{source_row}/folder")
def create_pending_folder(
    source_key: str,
    source_row: int,
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    try:
        service = build_pending_drive_service()
        source, row = _get_pending_row(source_key, source_row, service)
        _ensure_row_access(row, profile, operation=True)
        if row.get("folder_id"):
            return {"created": False, "row": _display_row(source_key, row)}
        _create_folder_for_row(service, row)
        _clear_source_cache(source.key)
        return {"created": True, "row": _display_row(source_key, row)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No fue posible crear la carpeta del pendiente: {exc}") from exc


@router.post("/{source_key}/{source_row}/documents")
async def upload_pending_document(
    source_key: str,
    source_row: int,
    document_name: str = Form(...),
    document: UploadFile = File(...),
    profile: AccessProfile = Depends(require_module_access("pendientes", operation=True)),
):
    try:
        service = build_pending_drive_service()
        source, row = _get_pending_row(source_key, source_row, service)
        _ensure_row_access(row, profile, operation=True)
        if not row.get("folder_id"):
            raise HTTPException(status_code=409, detail="Primero debe crearse la carpeta del expediente")

        final_name = _document_name_for(document_name, document.filename or "")
        existing = service.files().list(
            q=f"'{row['folder_id']}' in parents and trashed = false",
            fields="files(id,name)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=1000,
        ).execute().get("files", [])
        existing_document = next(
            (item for item in existing if clean_cell(item.get("name", "")).casefold() == final_name.casefold()),
            None,
        )

        content = await document.read(MAX_DOCUMENT_BYTES + 1)
        if not content:
            raise HTTPException(status_code=400, detail="El archivo está vacío")
        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="El archivo supera el límite de 25 MB")

        media = MediaIoBaseUpload(
            io.BytesIO(content),
            mimetype=document.content_type or "application/octet-stream",
            resumable=False,
        )
        if existing_document:
            saved = service.files().update(
                fileId=existing_document["id"],
                media_body=media,
                fields="id,name,mimeType,webViewLink,modifiedTime,size",
                supportsAllDrives=True,
            ).execute()
        else:
            saved = service.files().create(
                body={"name": final_name, "parents": [row["folder_id"]]},
                media_body=media,
                fields="id,name,mimeType,webViewLink,modifiedTime,size",
                supportsAllDrives=True,
            ).execute()

        if source_key in ("emision-servicios", "siniestros"):
            from services.expediente_audit import eligible, request_review
            if eligible(row):
                try:
                    request_review(row)
                except OSError:
                    pass  # A scheduled review will retry. Do not lose upload history.
        required_names = {
            _normalized_header(requirement)
            for requirement in _requirements_for_row(row, source_key)
        }
        document_kind = (
            "Documento requerido"
            if _normalized_header(document_name) in required_names
            else "Documento adicional"
        )
        action = "actualizado" if existing_document else "cargado"
        history_comment = (
            f"{document_kind} {action}: {clean_cell(saved.get('name'))}. "
            f"Usuario: {profile.username}"
        )
        with _write_lock:
            file_id = _source_file_id(source)
            updated_workbook, date_header = add_pending_follow_up(
                _download_workbook(file_id, service),
                source,
                source_row,
                history_comment,
            )
            _upload_workbook(file_id, updated_workbook, service)
            _clear_source_cache(source.key)
            refreshed = load_pending_source(source, service)
            updated_row = next(
                (item for item in refreshed["rows"] if item["source_row"] == source_row),
                None,
            )
        if not updated_row:
            raise RuntimeError(
                "El documento se cargó, pero el historial no pudo releerse desde Drive"
            )
        return {
            "uploaded": True,
            "replaced": bool(existing_document),
            "document": saved,
            "date_header": date_header,
            "row": _display_row(source_key, updated_row),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No fue posible cargar el documento: {exc}") from exc
    finally:
        await document.close()

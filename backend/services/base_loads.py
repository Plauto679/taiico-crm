from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from openpyxl import load_workbook
from openpyxl.worksheet.table import TableColumn
from starlette.concurrency import run_in_threadpool

from config import GOOGLE_DRIVE_SOURCE_FOLDERS, METLIFE_PATHS, AARCO_PATHS
from drive.client import download_drive_file_bytes
from services.auth import AccessProfile
from services.authorization import current_access_profile
from services.agent_scope import profile_allows_insurer, require_insurer_access


def require_base_insurer(request: Request, profile: AccessProfile = Depends(current_access_profile)):
    source = request.url.path.removeprefix("/base-loads/").split("/")[0]
    if source != "latest":
        require_insurer_access(profile, "AARCO" if source == "aarco" else "METLIFE")
    token = request.path_params.get("token", "")
    if re.fullmatch(r"[a-f0-9]{32}", token):
        manifest_path = staging_root() / token / "manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text())
            source_key = manifest.get("source_key", "")
            insurer = {"renovaciones.aarco_axa": "AARCO", "renovaciones.metlife_gmm": "METLIFE",
                       "renovaciones.metlife_vida": "METLIFE"}.get(source_key, "")
            require_insurer_access(profile, insurer)



router = APIRouter(prefix="/base-loads", tags=["base-loads"], dependencies=[Depends(require_base_insurer)])
logger = logging.getLogger(__name__)

BUSINESS_COLUMN_COUNT = 24  # A:X
POLICY_COLUMN_INDEX = 4  # E / NPOLIZA
END_DATE_COLUMN_INDEX = 7  # H / FFINVIG
START_DATE_COLUMN_INDEX = 6  # G / FINIVIG
AGENT_COLUMN_INDEX = 13  # N / AGENTE
EXPECTED_HEADERS = (
    "CONTRATANTE",
    "RFC",
    "RAMSUBRAMO",
    "PRODUCTO",
    "NPOLIZA",
    "POLORIG",
    "FINIVIG",
    "FFINVIG",
    "NESQFPAGO",
    "NOMBREL",
    "ESTATUS",
    "CONDCOB",
    "PROMOTORIA",
    "AGENTE",
    "NOMBRE",
    "PRIMA",
    "PRIMA",
    "RECARGO",
    "GTOSEXP",
    "IVA",
    "MONEDA",
    "PAGADOHASTA",
    "DEDUCIBLE",
    "COASEGURO",
)
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
PREVIEW_TTL_HOURS = 24
DEFAULT_HISTORY_FOLDER_ID = "1VRzdS1Oqpf1XXnT1hHrzz024ocjhLQzM"
HISTORY_FOLDER_ID_ENV = "BASE_LOAD_HISTORY_FOLDER_ID"
DEFAULT_AGENTS_METLIFE_FILE_ID = "1IoeLDCQe4T3DofStiBSaI09xjX2-RSby"
AGENTS_METLIFE_FILE_ID_ENV = "GOOGLE_DRIVE_AGENTS_METLIFE_FILE_ID"
DEFAULT_METLIFE_GMM_FILE_ID = "1e1fL1qH4jBJLSNdSO-izTg2eDjYV6VNn"
DEFAULT_METLIFE_VIDA_FILE_ID = "1FZKZDgYD84MDbNqJ6NjB-JzW0wAJlVob"
VIDA_BUSINESS_COLUMN_COUNT = 19  # A:S
VIDA_POLICY_COLUMN_INDEX = 2  # C / POLIZA_ORIGEN
VIDA_STATUS_COLUMN_INDEX = 5  # F / ESTATUS_POL
VIDA_AGENT_COLUMN_INDEX = 13  # N / AGENTE
VIDA_EXPECTED_HEADERS = (
    "CONTRATANTE",
    "RAMO",
    "POLIZA_ORIGEN",
    "FPLAN",
    "PDESC",
    "ESTATUS_POL",
    "POLIZA_ACTUAL",
    "RFC_CONTRATANTE",
    "INI_VIG",
    "FIN_VIG",
    "FORMA_PAGO",
    "CONDUCTO_COBRO",
    "PROMOTORIA",
    "AGENTE",
    "NOM_AGENTE",
    "PRIMA_ANUAL",
    "PRIMA_MODAL",
    "MONEDA",
    "PAGADO_HASTA",
)


def staging_root() -> Path:
    configured = os.getenv("BASE_LOAD_STAGING_DIR", "").strip()
    root = (
        Path(configured).expanduser()
        if configured
        else Path(__file__).resolve().parents[2] / ".runtime" / "base-loads"
    )
    root.mkdir(parents=True, exist_ok=True)
    return root


@router.get("/latest")
def latest_base_loads(profile: AccessProfile = Depends(current_access_profile)):
    """Return only successful application receipts, never pending previews."""
    latest = {"gmm": None, "vida": None, "aarco": None}
    timestamps = {}
    for receipt_path in staging_root().glob("*/apply-result.json"):
        try:
            receipt = json.loads(receipt_path.read_text())
            manifest = json.loads((receipt_path.parent / "manifest.json").read_text())
            product = {"renovaciones.metlife_gmm": "gmm", "renovaciones.metlife_vida": "vida", "renovaciones.aarco_axa": "aarco"}.get(manifest.get("source_key"))
            if isinstance(profile, AccessProfile) and not profile_allows_insurer(profile, "AARCO" if product == "aarco" else "METLIFE"):
                continue
            if not product or receipt.get("applied") is not True or not receipt.get("filename"):
                continue
            applied_at = receipt.get("applied_at") or datetime.fromtimestamp(receipt_path.stat().st_mtime, timezone.utc).isoformat()
            timestamp = datetime.fromisoformat(applied_at).timestamp()
            if timestamp > timestamps.get(product, float("-inf")):
                timestamps[product] = timestamp
                summary = {"filename": receipt["filename"], "applied_at": applied_at}
                if product in ("vida", "gmm"):
                    for key in ("promotorias_kc", "unique_incoming_policies", "existing_policies_updated",
                                "new_policies_added", "current_policies_preserved_as_exceptions", "statuses_changed"):
                        if key in receipt:
                            summary[key] = receipt[key]
                    sync = receipt.get("renewal_sync") or {}
                    run = sync.get("run") or {}
                    if "rows_failed" in run:
                        summary["rows_failed"] = run["rows_failed"]
                    if sync.get("status") == "failed":
                        summary["sync_failed"] = True
                latest[product] = summary
        except (OSError, ValueError, TypeError, AttributeError):
            logger.warning("Could not read base load receipt: %s", receipt_path.name)
    return latest


def stage_agents_workbook(destination: Path) -> Path:
    """Download the canonical MetLife agent catalog from Google Drive."""
    file_id = os.getenv(
        AGENTS_METLIFE_FILE_ID_ENV,
        DEFAULT_AGENTS_METLIFE_FILE_ID,
    ).strip()
    if not file_id:
        raise ValueError("No está configurado el archivo de Agentes MetLife en Drive")

    destination.write_bytes(download_drive_file_bytes(file_id))
    return destination


def history_folder_id() -> str:
    return os.getenv(HISTORY_FOLDER_ID_ENV, DEFAULT_HISTORY_FOLDER_ID).strip()


def canonical_drive_file_id(
    source_key: str = "renovaciones.metlife_gmm",
) -> str:
    defaults = {
        "renovaciones.metlife_gmm": DEFAULT_METLIFE_GMM_FILE_ID,
        "renovaciones.metlife_vida": DEFAULT_METLIFE_VIDA_FILE_ID,
        "renovaciones.aarco_axa": "",
    }
    if source_key not in defaults:
        raise ValueError(f"Fuente de carga no soportada: {source_key}")
    configured = (
        GOOGLE_DRIVE_SOURCE_FOLDERS.get(source_key, {}).get("file_id")
        or defaults[source_key]
    )
    file_id = str(configured).strip()
    if not file_id:
        raise ValueError("No está configurado el archivo canónico de MetLife en Drive")
    return file_id


def upload_history_backup(source_path: Path, backup_name: str) -> dict[str, str]:
    """Upload the previous canonical workbook before replacing it locally."""
    folder_id = history_folder_id()
    if not folder_id:
        raise ValueError("No está configurada la carpeta histórica de Carga de bases")
    try:
        from googleapiclient.http import MediaFileUpload
        from services.auth import _build_writable_drive_service
    except ImportError as exc:
        raise RuntimeError(
            "No están instaladas las dependencias de escritura de Google Drive"
        ) from exc

    media = MediaFileUpload(
        str(source_path),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        resumable=False,
    )
    created = (
        _build_writable_drive_service()
        .files()
        .create(
            body={"name": backup_name, "parents": [folder_id]},
            media_body=media,
            fields="id,name,webViewLink",
            supportsAllDrives=True,
        )
        .execute()
    )
    file_id = str(created["id"])
    return {
        "backup_file_id": file_id,
        "backup_name": str(created.get("name") or backup_name),
        "backup_url": str(
            created.get("webViewLink")
            or f"https://drive.google.com/file/d/{file_id}/view"
        ),
        "backup_folder_id": folder_id,
    }


def drive_file_metadata(file_id: str) -> dict:
    from services.auth import _build_writable_drive_service

    return (
        _build_writable_drive_service()
        .files()
        .get(
            fileId=file_id,
            fields="id,name,webViewLink,md5Checksum,size,modifiedTime,version",
            supportsAllDrives=True,
        )
        .execute()
    )


def backup_drive_workbook(file_id: str, backup_name: str) -> dict[str, str]:
    """Copy the exact Drive version that will be replaced into history."""
    folder_id = history_folder_id()
    if not folder_id:
        raise ValueError("No está configurada la carpeta histórica de Carga de bases")
    from services.auth import _build_writable_drive_service

    created = (
        _build_writable_drive_service()
        .files()
        .copy(
            fileId=file_id,
            body={"name": backup_name, "parents": [folder_id]},
            fields="id,name,webViewLink",
            supportsAllDrives=True,
        )
        .execute()
    )
    backup_file_id = str(created["id"])
    return {
        "backup_file_id": backup_file_id,
        "backup_name": str(created.get("name") or backup_name),
        "backup_url": str(
            created.get("webViewLink")
            or f"https://drive.google.com/file/d/{backup_file_id}/view"
        ),
        "backup_folder_id": folder_id,
    }


def update_drive_workbook(file_id: str, source_path: Path) -> dict[str, str]:
    """Replace Drive bytes in place, preserving the canonical ID and sharing URL."""
    try:
        from googleapiclient.http import MediaFileUpload
        from services.auth import _build_writable_drive_service
    except ImportError as exc:
        raise RuntimeError(
            "No están instaladas las dependencias de escritura de Google Drive"
        ) from exc

    media = MediaFileUpload(
        str(source_path),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        resumable=False,
    )
    updated = (
        _build_writable_drive_service()
        .files()
        .update(
            fileId=file_id,
            media_body=media,
            fields="id,name,webViewLink,md5Checksum,size,modifiedTime,version",
            supportsAllDrives=True,
        )
        .execute()
    )
    return {
        "drive_file_id": str(updated["id"]),
        "drive_name": str(updated.get("name") or "Metlife GMM.xlsx"),
        "drive_url": str(
            updated.get("webViewLink")
            or f"https://drive.google.com/file/d/{file_id}/view"
        ),
        "drive_md5": str(updated.get("md5Checksum") or ""),
        "drive_size": str(updated.get("size") or ""),
        "drive_modified_time": str(updated.get("modifiedTime") or ""),
        "drive_version": str(updated.get("version") or ""),
    }


def normalize_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def normalize_numeric_identifier(value: object) -> str:
    normalized = normalize_cell(value)
    if re.fullmatch(r"\d+", normalized):
        return normalized.lstrip("0") or "0"
    return normalized.casefold()


def row_values(row: Iterable[object], width: int) -> tuple[object, ...]:
    values = tuple(row)
    return values[:width] + (None,) * max(0, width - len(values))


def normalized_row(row: Iterable[object], width: int) -> tuple[str, ...]:
    return tuple(normalize_cell(value) for value in row_values(row, width))


def load_allowed_agent_keys(path: Path) -> set[str]:
    if not path.exists():
        raise ValueError(f"No se encontró el catálogo de agentes: {path}")
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook["Datos"] if "Datos" in workbook.sheetnames else workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = [normalize_cell(value) for value in next(rows)]
        try:
            key_index = headers.index("CLAVE_DEFINITIVA")
        except ValueError as exc:
            raise ValueError(
                "El catálogo de agentes no contiene CLAVE_DEFINITIVA"
            ) from exc
        return {
            normalize_numeric_identifier(row[key_index])
            for row in rows
            if key_index < len(row) and normalize_numeric_identifier(row[key_index])
        }
    finally:
        workbook.close()


KC_HEADER = "Promotoria KC"
KC_INDEX = 15  # P in both CELAVIICO exports, before the premium fields.


def _metlife_layout(header, expected, product):
    columns = tuple(normalize_cell(v) for v in header)
    has_kc = len(columns) > KC_INDEX and columns[KC_INDEX].casefold() == KC_HEADER.casefold()
    base = columns[:KC_INDEX] + columns[KC_INDEX + 1:] if has_kc else columns
    if base[:len(expected)] != expected:
        raise ValueError(f"El archivo no tiene las columnas esperadas de MetLife {product}. Revisa los encabezados y la posición de Promotoria KC en P.")
    return has_kc


def _metlife_row(raw, width, has_kc):
    # Keep the two GMM PRIMA columns in their original order. Carry KC after
    # the business tuple, outside the keys used to match historical records.
    if not has_kc:
        return row_values(raw, width)
    raw = row_values(raw, width + 1)
    values = list(raw[:KC_INDEX] + raw[KC_INDEX + 1:])
    # CELAVIICO exports numeric cells for fixed-width identifiers. In
    # particular, Vida's policy number is a text key in the renewal database.
    widths = {2: 10, 6: 10, 12: 5, 13: 9} if width == VIDA_BUSINESS_COLUMN_COUNT else {5: 10}
    for index, digits in widths.items():
        value = normalize_cell(values[index])
        if value.isdigit():
            values[index] = value.zfill(digits)
    kc = normalize_cell(raw[KC_INDEX])
    if kc.startswith("="):
        raise ValueError("Promotoria KC debe contener nombres de promotoría.")
    return (*values, kc)


def _kc_counts(rows, width):
    counts = Counter(row[width] or "Sin promotoría KC" for row in rows if len(row) > width)
    return dict(sorted(counts.items()))


def _has_internal_data(header, row, width):
    return any(normalize_cell(value) for name, value in zip(header[width:], row[width:])
               if normalize_cell(name).casefold() != KC_HEADER.casefold())


def _write_metlife_rows(sheet, merged, incoming, business_width, width):
    # Append KC after the CRM fields so existing formulas, links and column
    # offsets remain valid. Older reports retain any previously imported KC.
    if incoming and len(incoming[0]) > business_width:
        columns = [cell.column for cell in sheet[1] if normalize_cell(cell.value).casefold() == KC_HEADER.casefold()]
        if len(columns) > 1:
            raise ValueError("La base contiene varias columnas Promotoria KC.")
        kc_column = columns[0] if columns else width + 1
        if not columns:
            width += 1
            sheet.cell(1, width, KC_HEADER)
            for table in sheet.tables.values():
                table.tableColumns.append(TableColumn(id=width, name=KC_HEADER))
        for index, row in enumerate(incoming):
            values = list(row_values(merged[index], width))
            if row[business_width]:
                values[kc_column - 1] = row[business_width]
            merged[index] = values
    if sheet.max_row > 1:
        sheet.delete_rows(2, sheet.max_row - 1)
    for row in merged:
        sheet.append(list(row_values(row, width)))
    ref = f"A1:{sheet.cell(1, width).column_letter}{sheet.max_row}"
    for table in sheet.tables.values():
        table.ref = ref
        if table.autoFilter:
            table.autoFilter.ref = ref
    if sheet.auto_filter.ref:
        sheet.auto_filter.ref = ref


def incoming_rows(path: Path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    # Some MetLife exports incorrectly declare their dimension as A1:A1.
    sheet.reset_dimensions()
    rows = sheet.iter_rows(values_only=True)
    try:
        header = next(rows, None)
        if header is None:
            raise ValueError("El archivo cargado está vacío")
        has_kc = _metlife_layout(header, EXPECTED_HEADERS, "GMM")
        yield workbook, header, rows, has_kc
    finally:
        workbook.close()


def business_key(row: Iterable[object]) -> tuple[str, ...]:
    return normalized_row(row, BUSINESS_COLUMN_COUNT)


def period_key(row: Iterable[object]) -> tuple[str, str, str]:
    values = row_values(row, BUSINESS_COLUMN_COUNT)
    return (
        normalize_cell(values[POLICY_COLUMN_INDEX]),
        normalize_cell(values[START_DATE_COLUMN_INDEX]),
        normalize_cell(values[END_DATE_COLUMN_INDEX]),
    )


def select_incoming_rows(path: Path, allowed_keys: set[str]) -> dict:
    total_rows = 0
    filtered_rows = 0
    exact_business_rows: dict[tuple[str, ...], tuple[object, ...]] = {}
    policy_occurrences: Counter[str] = Counter()
    period_occurrences: Counter[tuple[str, str, str]] = Counter()

    for _workbook, header, rows, has_kc in incoming_rows(path):
        for raw_row in rows:
            total_rows += 1
            business = _metlife_row(raw_row, BUSINESS_COLUMN_COUNT, has_kc)
            agent_key = normalize_numeric_identifier(business[AGENT_COLUMN_INDEX])
            if agent_key not in allowed_keys:
                continue
            filtered_rows += 1
            normalized_business = business_key(business)
            previous = exact_business_rows.setdefault(normalized_business, business)
            if has_kc and previous[-1] != business[-1]:
                raise ValueError(f"Promotoria KC contradictoria en la fila {total_rows + 1} de GMM.")
            policy_number = normalized_business[POLICY_COLUMN_INDEX]
            if not policy_number:
                continue
            policy_occurrences[policy_number] += 1
            period_occurrences[period_key(business)] += 1

    return {
        "header": header,
        "rows": list(exact_business_rows.values()),
        "total_rows": total_rows,
        "filtered_rows": filtered_rows,
        "unique_business_rows": len(exact_business_rows),
        "duplicate_business_rows": filtered_rows - len(exact_business_rows),
        "policies_with_multiple_rows": sum(
            1 for count in policy_occurrences.values() if count > 1
        ),
        "unique_policies": len(policy_occurrences),
        "unique_periods": len(period_occurrences),
    }


def load_current_policies(path: Path) -> dict:
    if not path.exists():
        raise ValueError(f"No se encontró la base canónica: {path}")
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if "GMM" not in workbook.sheetnames:
            raise ValueError("La base canónica no contiene la hoja GMM")
        sheet = workbook["GMM"]
        rows = sheet.iter_rows(values_only=True)
        header = tuple(next(rows))
        if len(header) < BUSINESS_COLUMN_COUNT:
            raise ValueError("La hoja GMM no contiene las columnas A:X")
        width = len(header)
        rows_by_business: dict[tuple[str, ...], tuple[object, ...]] = {}
        policies: set[str] = set()
        for raw_row in rows:
            values = row_values(raw_row, width)
            policy_number = normalize_cell(values[POLICY_COLUMN_INDEX])
            if policy_number:
                policies.add(policy_number)
                rows_by_business[business_key(values)] = values
        return {
            "header": header,
            "width": width,
            "rows": list(rows_by_business.values()),
            "policies": policies,
        }
    finally:
        workbook.close()


def preview_from_loaded_data(allowed_keys: set[str], incoming: dict, current: dict) -> dict:
    incoming_policies = {
        normalize_cell(row[POLICY_COLUMN_INDEX]) for row in incoming["rows"]
    }
    current_policies = current["policies"]
    incoming_periods = {period_key(row) for row in incoming["rows"]}
    preserved_comment_rows = sum(
        period_key(row) in incoming_periods
        and _has_internal_data(current["header"], row, BUSINESS_COLUMN_COUNT)
        for row in current["rows"]
    )
    exception_rows = [
        row for row in current["rows"] if period_key(row) not in incoming_periods
    ]
    return {
        "promotorias_kc": _kc_counts(incoming["rows"], BUSINESS_COLUMN_COUNT),
        "allowed_agent_keys": len(allowed_keys),
        "source_rows": incoming["total_rows"],
        "rows_after_agent_filter": incoming["filtered_rows"],
        "unique_a_x_rows": incoming["unique_business_rows"],
        "duplicate_a_x_rows": incoming["duplicate_business_rows"],
        "unique_incoming_policies": incoming["unique_policies"],
        "unique_policy_periods": incoming["unique_periods"],
        "policies_with_multiple_rows": incoming["policies_with_multiple_rows"],
        "existing_policies_updated": len(incoming_policies & current_policies),
        "new_policies_added": len(incoming_policies - current_policies),
        "current_policies_preserved_as_exceptions": len(current_policies - incoming_policies),
        "current_rows_preserved_as_exceptions": len(exception_rows),
        "rows_with_preserved_y_plus_data": preserved_comment_rows,
        "final_policy_count": len(incoming_policies | current_policies),
        "final_row_count": len(incoming["rows"]) + len(exception_rows),
    }


def build_preview(upload_path: Path, canonical_path: Path, agent_path: Path) -> dict:
    allowed_keys = load_allowed_agent_keys(agent_path)
    incoming = select_incoming_rows(upload_path, allowed_keys)
    current = load_current_policies(canonical_path)
    return preview_from_loaded_data(allowed_keys, incoming, current)


def current_policies_from_sheet(sheet) -> dict:
    rows = sheet.iter_rows(values_only=True)
    try:
        header = tuple(next(rows))
    except StopIteration as exc:
        raise ValueError("La hoja GMM está vacía") from exc
    if len(header) < BUSINESS_COLUMN_COUNT:
        raise ValueError("La hoja GMM no contiene las columnas A:X")
    width = len(header)
    rows_by_business: dict[tuple[str, ...], tuple[object, ...]] = {}
    policies: set[str] = set()
    for raw_row in rows:
        values = row_values(raw_row, width)
        policy_number = normalize_cell(values[POLICY_COLUMN_INDEX])
        if policy_number:
            policies.add(policy_number)
            rows_by_business[business_key(values)] = values
    return {
        "header": header,
        "width": width,
        "rows": list(rows_by_business.values()),
        "policies": policies,
    }


def prepare_candidate_workbook(
    upload_path: Path,
    canonical_path: Path,
    agent_path: Path,
    destination: Path,
) -> dict:
    """Build the exact workbook represented by the preview."""
    allowed_keys = load_allowed_agent_keys(agent_path)
    incoming = select_incoming_rows(upload_path, allowed_keys)
    workbook = load_workbook(canonical_path)
    try:
        if "GMM" not in workbook.sheetnames:
            raise ValueError("La base canónica no contiene la hoja GMM")
        sheet = workbook["GMM"]
        current = current_policies_from_sheet(sheet)
        preview = preview_from_loaded_data(allowed_keys, incoming, current)
        width = current["width"]
        incoming_rows = incoming["rows"]
        current_rows = current["rows"]

        exact_indexes = {
            business_key(row): index for index, row in enumerate(incoming_rows)
        }
        period_indexes: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for index, row in enumerate(incoming_rows):
            period_indexes[period_key(row)].append(index)

        preserved_by_index: dict[int, tuple[object, ...]] = {}
        exceptions: list[tuple[object, ...]] = []
        for old_row in current_rows:
            matched_index = exact_indexes.get(business_key(old_row))
            if matched_index is None:
                candidates = period_indexes.get(period_key(old_row), [])
                matched_index = candidates[-1] if candidates else None
            if matched_index is None:
                exceptions.append(old_row)
                continue
            if matched_index not in preserved_by_index:
                preserved_by_index[matched_index] = row_values(
                    old_row[BUSINESS_COLUMN_COUNT:],
                    width - BUSINESS_COLUMN_COUNT,
                )

        merged_rows = [
            row_values(business, BUSINESS_COLUMN_COUNT)
            + preserved_by_index.get(
                index,
                (None,) * (width - BUSINESS_COLUMN_COUNT),
            )
            for index, business in enumerate(incoming_rows)
        ] + exceptions

        _write_metlife_rows(sheet, merged_rows, incoming_rows, BUSINESS_COLUMN_COUNT, width)

        destination.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(destination)
        return preview
    finally:
        workbook.close()


def vida_policy_key(row: Iterable[object]) -> str:
    values = row_values(row, VIDA_BUSINESS_COLUMN_COUNT)
    return normalize_numeric_identifier(values[VIDA_POLICY_COLUMN_INDEX])


def select_incoming_vida_rows(path: Path, allowed_keys: set[str]) -> dict:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        # MetLife Vida exports also declare A1:A1 despite containing all rows.
        sheet.reset_dimensions()
        rows = sheet.iter_rows(values_only=True)
        try:
            header = next(rows)
        except StopIteration as exc:
            raise ValueError("El archivo cargado está vacío") from exc
        has_kc = _metlife_layout(header, VIDA_EXPECTED_HEADERS, "Vida")

        total_rows = 0
        filtered_rows = 0
        duplicate_policy_rows = 0
        rows_by_policy: dict[str, tuple[object, ...]] = {}
        for raw_row in rows:
            if not any(normalize_cell(value) for value in raw_row):
                continue
            total_rows += 1
            business = _metlife_row(raw_row, VIDA_BUSINESS_COLUMN_COUNT, has_kc)
            agent_key = normalize_numeric_identifier(business[VIDA_AGENT_COLUMN_INDEX])
            if agent_key not in allowed_keys:
                continue
            filtered_rows += 1
            policy_key = vida_policy_key(business)
            if not policy_key:
                raise ValueError(
                    f"La fila {total_rows + 1} no contiene POLIZA_ORIGEN"
                )
            previous = rows_by_policy.get(policy_key)
            if previous is not None:
                if normalized_row(previous, len(previous)) != normalized_row(
                    business, len(business)
                ):
                    raise ValueError(
                        "El reporte contiene más de una fila distinta para "
                        f"POLIZA_ORIGEN {normalize_cell(business[VIDA_POLICY_COLUMN_INDEX])}"
                    )
                duplicate_policy_rows += 1
                continue
            rows_by_policy[policy_key] = business
        return {
            "header": header,
            "rows_by_policy": rows_by_policy,
            "total_rows": total_rows,
            "filtered_rows": filtered_rows,
            "duplicate_policy_rows": duplicate_policy_rows,
            "unique_policies": len(rows_by_policy),
        }
    finally:
        workbook.close()


def current_vida_policies_from_sheet(sheet) -> dict:
    rows = sheet.iter_rows(values_only=True)
    try:
        header = tuple(next(rows))
    except StopIteration as exc:
        raise ValueError("La hoja Vida está vacía") from exc
    if len(header) < VIDA_BUSINESS_COLUMN_COUNT:
        raise ValueError("La hoja Vida no contiene las columnas A:S")
    if tuple(normalize_cell(value) for value in header[:VIDA_BUSINESS_COLUMN_COUNT]) != VIDA_EXPECTED_HEADERS:
        raise ValueError("La hoja Vida no contiene las columnas canónicas esperadas")

    width = len(header)
    rows_by_policy: dict[str, tuple[object, ...]] = {}
    for raw_row in rows:
        values = row_values(raw_row, width)
        policy_key = vida_policy_key(values)
        if not policy_key:
            continue
        if policy_key in rows_by_policy:
            raise ValueError(
                "La base canónica contiene más de una fila para POLIZA_ORIGEN "
                f"{normalize_cell(values[VIDA_POLICY_COLUMN_INDEX])}"
            )
        rows_by_policy[policy_key] = values
    return {"header": header, "width": width, "rows_by_policy": rows_by_policy}


def vida_preview_from_loaded_data(
    allowed_keys: set[str], incoming: dict, current: dict
) -> dict:
    incoming_by_policy = incoming["rows_by_policy"]
    current_by_policy = current["rows_by_policy"]
    incoming_keys = set(incoming_by_policy)
    current_keys = set(current_by_policy)
    common_keys = incoming_keys & current_keys
    statuses_changed = sum(
        normalize_cell(incoming_by_policy[key][VIDA_STATUS_COLUMN_INDEX])
        != normalize_cell(current_by_policy[key][VIDA_STATUS_COLUMN_INDEX])
        for key in common_keys
    )
    preserved_internal_rows = sum(
        _has_internal_data(current["header"], current_by_policy[key], VIDA_BUSINESS_COLUMN_COUNT)
        for key in common_keys
    )
    return {
        "promotorias_kc": _kc_counts(incoming_by_policy.values(), VIDA_BUSINESS_COLUMN_COUNT),
        "allowed_agent_keys": len(allowed_keys),
        "source_rows": incoming["total_rows"],
        "rows_after_agent_filter": incoming["filtered_rows"],
        "duplicate_policy_rows": incoming["duplicate_policy_rows"],
        "unique_incoming_policies": incoming["unique_policies"],
        "existing_policies_updated": len(common_keys),
        "new_policies_added": len(incoming_keys - current_keys),
        "current_policies_preserved_as_exceptions": len(current_keys - incoming_keys),
        "statuses_changed": statuses_changed,
        "statuses_unchanged": len(common_keys) - statuses_changed,
        "rows_with_preserved_internal_data": preserved_internal_rows,
        "final_policy_count": len(incoming_keys | current_keys),
        "final_row_count": len(incoming_keys | current_keys),
    }


def prepare_vida_candidate_workbook(
    upload_path: Path,
    canonical_path: Path,
    agent_path: Path,
    destination: Path,
) -> dict:
    """Refresh MetLife Vida A:S by POLIZA_ORIGEN and preserve Taiico columns."""
    allowed_keys = load_allowed_agent_keys(agent_path)
    incoming = select_incoming_vida_rows(upload_path, allowed_keys)
    workbook = load_workbook(canonical_path)
    try:
        if "Vida" not in workbook.sheetnames:
            raise ValueError("La base canónica no contiene la hoja Vida")
        sheet = workbook["Vida"]
        current = current_vida_policies_from_sheet(sheet)
        preview = vida_preview_from_loaded_data(allowed_keys, incoming, current)
        width = current["width"]
        current_by_policy = current["rows_by_policy"]
        incoming_by_policy = incoming["rows_by_policy"]

        merged_rows = []
        for policy_key, business in incoming_by_policy.items():
            old_row = current_by_policy.get(policy_key)
            internal = (
                row_values(
                    old_row[VIDA_BUSINESS_COLUMN_COUNT:],
                    width - VIDA_BUSINESS_COLUMN_COUNT,
                )
                if old_row is not None
                else (None,) * (width - VIDA_BUSINESS_COLUMN_COUNT)
            )
            merged_rows.append(
                row_values(business, VIDA_BUSINESS_COLUMN_COUNT) + internal
            )
        merged_rows.extend(
            row
            for policy_key, row in current_by_policy.items()
            if policy_key not in incoming_by_policy
        )

        _write_metlife_rows(sheet, merged_rows, list(incoming_by_policy.values()), VIDA_BUSINESS_COLUMN_COUNT, width)

        destination.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(destination)
        return preview
    finally:
        workbook.close()


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def file_md5(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as source:
        while chunk := source.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def apply_prepared_workbook(
    candidate_path: Path,
    canonical_path: Path,
    expected_candidate_sha256: str,
    expected_canonical_sha256: str,
    source_key: str = "renovaciones.metlife_gmm",
) -> dict:
    """Back up and atomically install a previously prepared workbook."""
    if file_sha256(candidate_path) != expected_candidate_sha256:
        raise ValueError("El libro preparado cambió después de la vista previa")
    if file_sha256(canonical_path) != expected_canonical_sha256:
        raise RuntimeError(
            "La base canónica cambió después de la vista previa. Genera una nueva vista previa."
        )

    drive_file_id = canonical_drive_file_id(source_key)
    local_md5 = file_md5(canonical_path)
    drive_before = drive_file_metadata(drive_file_id)
    drive_before_md5 = str(drive_before.get("md5Checksum") or "")
    if drive_before_md5 and drive_before_md5 != local_md5:
        raise RuntimeError(
            "El archivo de Drive cambió o no coincide con la copia local. "
            "Sincronízalos antes de aplicar una nueva carga."
        )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_name = f"{canonical_path.stem} antes de carga {timestamp}.xlsx"
    backup = backup_drive_workbook(drive_file_id, backup_name)
    drive = update_drive_workbook(drive_file_id, candidate_path)
    candidate_md5 = file_md5(candidate_path)
    if drive.get("drive_md5") and drive["drive_md5"] != candidate_md5:
        raise RuntimeError(
            "Drive recibió el archivo pero su checksum no coincide con el libro preparado"
        )
    canonical_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix="taiico-base-load-",
        suffix=".xlsx",
        dir=canonical_path.parent,
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        shutil.copyfile(candidate_path, temporary_path)
        temporary_path.replace(canonical_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return {**backup, **drive, "canonical_path": str(canonical_path)}


def replace_canonical_workbook(
    upload_path: Path,
    canonical_path: Path,
    agent_path: Path,
) -> dict:
    """Compatibility helper for prepare-and-apply callers."""
    canonical_sha256 = file_sha256(canonical_path)
    with tempfile.NamedTemporaryFile(
        prefix="taiico-base-load-prepared-",
        suffix=".xlsx",
        delete=False,
    ) as temporary:
        candidate_path = Path(temporary.name)
    try:
        preview = prepare_candidate_workbook(
            upload_path, canonical_path, agent_path, candidate_path
        )
        applied = apply_prepared_workbook(
            candidate_path,
            canonical_path,
            file_sha256(candidate_path),
            canonical_sha256,
        )
        return {**preview, **applied}
    finally:
        candidate_path.unlink(missing_ok=True)


def cleanup_expired_previews() -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=PREVIEW_TTL_HOURS)
    for candidate in staging_root().iterdir():
        try:
            modified = datetime.fromtimestamp(candidate.stat().st_mtime, timezone.utc)
        except FileNotFoundError:
            continue
        # Completed receipts are small and must remain available for retries.
        if (candidate / "apply-result.json").exists() or (candidate / "apply-state.json").exists():
            continue
        if candidate.is_dir() and modified < cutoff:
            shutil.rmtree(candidate, ignore_errors=True)


async def save_upload(upload: UploadFile, destination: Path) -> tuple[int, str]:
    size = 0
    digest = hashlib.sha256()
    with destination.open("wb") as output:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail="El archivo supera el límite de 100 MB",
                )
            digest.update(chunk)
            output.write(chunk)
    return size, digest.hexdigest()


def safe_filename(value: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", value or "carga.xlsx").strip()
    return cleaned or "carga.xlsx"


def write_preview_status(token_dir: Path, payload: dict) -> None:
    temporary = token_dir / "status.tmp"
    temporary.write_text(json.dumps(payload, ensure_ascii=False))
    temporary.replace(token_dir / "status.json")


def prepare_gmm_preview(token_dir: Path, filename: str, size: int, sha256: str) -> dict:
    canonical_path = Path(METLIFE_PATHS["RENOVACIONES_GMM"])
    canonical_sha256 = file_sha256(canonical_path)
    agents_path = token_dir / "agents.xlsx"
    candidate_path = token_dir / "prepared.xlsx"
    stage_agents_workbook(agents_path)
    preview = prepare_candidate_workbook(
        token_dir / "source.xlsx", canonical_path, agents_path, candidate_path,
    )
    manifest = {
        "token": token_dir.name,
        "source_key": "renovaciones.metlife_gmm",
        "filename": filename,
        "size": size,
        "sha256": sha256,
        "canonical_sha256": canonical_sha256,
        "candidate_sha256": file_sha256(candidate_path),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "preview": preview,
    }
    temporary = token_dir / "manifest.tmp"
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(token_dir / "manifest.json")
    return manifest


def run_gmm_preview_job(token_dir: Path, filename: str, size: int, sha256: str) -> None:
    try:
        prepare_gmm_preview(token_dir, filename, size, sha256)
        write_preview_status(token_dir, {"status": "completed"})
    except Exception as exc:
        logger.exception("GMM background preview failed; token=%s", token_dir.name)
        write_preview_status(token_dir, {"status": "failed", "detail": str(exc)})


@router.get("/metlife-gmm/preview/{token}")
async def get_gmm_preview_status(token: str):
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise HTTPException(400, "Token de carga inválido")
    token_dir = staging_root() / token
    manifest_path = token_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("source_key") != "renovaciones.metlife_gmm":
            raise HTTPException(409, "La vista previa no corresponde a MetLife GMM")
        return {"status": "completed", "result": manifest}
    status_path = token_dir / "status.json"
    if not status_path.exists():
        raise HTTPException(404, "La vista previa expiró o no existe")
    progress = json.loads(status_path.read_text())
    if progress.get("status") == "processing" and progress.get("worker_pid") != os.getpid():
        return {"status": "failed", "detail": "El servicio se reinició durante la preparación. Genera la vista previa nuevamente."}
    return {key: value for key, value in progress.items() if key != "worker_pid"}


@router.post("/metlife-gmm/preview")
async def preview_metlife_gmm_base(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    background: bool = False,
):
    cleanup_expired_previews()
    filename = safe_filename(file.filename)
    if not filename.casefold().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Sólo se aceptan archivos .xlsx")
    token = uuid.uuid4().hex
    token_dir = staging_root() / token
    token_dir.mkdir(parents=True)
    try:
        size, sha256 = await save_upload(file, token_dir / "source.xlsx")
        if background:
            write_preview_status(token_dir, {"status": "processing", "worker_pid": os.getpid()})
            background_tasks.add_task(run_gmm_preview_job, token_dir, filename, size, sha256)
            return JSONResponse({"token": token, "status": "processing"}, status_code=202)
        return await run_in_threadpool(prepare_gmm_preview, token_dir, filename, size, sha256)
    except HTTPException:
        shutil.rmtree(token_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(token_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await file.close()


def write_apply_record(token_dir: Path, name: str, payload: dict) -> None:
    temporary = token_dir / f"{name}.tmp"
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    temporary.replace(token_dir / f"{name}.json")


def apply_job_status(token_dir: Path) -> dict:
    result_path = token_dir / "apply-result.json"
    if result_path.exists():
        return {"status": "completed", "result": json.loads(result_path.read_text())}
    state_path = token_dir / "apply-state.json"
    if not state_path.exists():
        raise HTTPException(404, "No existe una aplicación registrada para esta vista previa")
    state = json.loads(state_path.read_text())
    if state.get("status") == "processing" and state.get("worker_pid") != os.getpid():
        return {"status": "failed", "detail": "El servicio se reinició. Revisa el respaldo y la base antes de iniciar otra carga; la operación pudo haberse aplicado."}
    return {key: value for key, value in state.items() if key != "worker_pid"}


def run_gmm_apply_job(token_dir: Path, manifest: dict) -> dict:
    try:
        if file_sha256(token_dir / "source.xlsx") != manifest["sha256"]:
            raise ValueError("El archivo cambió después de la vista previa")
        result = apply_prepared_workbook(
            token_dir / "prepared.xlsx", Path(METLIFE_PATHS["RENOVACIONES_GMM"]),
            manifest["candidate_sha256"], manifest["canonical_sha256"],
            "renovaciones.metlife_gmm",
        )
        # Retain backup details immediately, before the longer SQL synchronization.
        write_apply_record(token_dir, "applied-workbook", result)
        try:
            from services.renewal_ingestion import sync_local_canonical_renewals
            renewal_sync = sync_local_canonical_renewals("renovaciones.metlife_gmm")
        except Exception as exc:
            logger.exception("Canonical workbook applied but renewal synchronization failed")
            renewal_sync = {"status": "failed", "error": str(exc)}
        completed = {
            "applied": True, "filename": manifest["filename"],
            "applied_at": datetime.now(timezone.utc).isoformat(),
            **manifest["preview"], **result, "renewal_sync": renewal_sync,
        }
        write_apply_record(token_dir, "apply-result", completed)
        write_apply_record(token_dir, "apply-state", {"status": "completed"})
        for name in ("source.xlsx", "prepared.xlsx", "agents.xlsx"):
            (token_dir / name).unlink(missing_ok=True)
        return {"status": "completed", "result": completed}
    except Exception as exc:
        logger.exception("GMM apply job failed; token=%s", token_dir.name)
        state = {"status": "failed", "detail": str(exc)}
        write_apply_record(token_dir, "apply-state", state)
        return state


@router.get("/metlife-gmm/apply/{token}")
async def get_gmm_apply_status(token: str):
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise HTTPException(400, "Token de carga inválido")
    return apply_job_status(staging_root() / token)


@router.post("/metlife-gmm/apply/{token}")
async def apply_metlife_gmm_base(token: str, background_tasks: BackgroundTasks, background: bool = False):
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise HTTPException(400, "Token de carga inválido")
    token_dir = staging_root() / token
    if (token_dir / "apply-state.json").exists() or (token_dir / "apply-result.json").exists():
        state = apply_job_status(token_dir)
        if state["status"] == "completed":
            return state["result"]
        return JSONResponse({"token": token, **state}, status_code=202)
    paths = [token_dir / name for name in ("source.xlsx", "prepared.xlsx", "manifest.json")]
    if not all(path.exists() for path in paths):
        raise HTTPException(404, "La vista previa ya no está disponible. Si ya pulsaste Aplicar, verifica el resultado antes de generar otra carga.")
    manifest = json.loads(paths[2].read_text())
    if manifest.get("source_key") != "renovaciones.metlife_gmm":
        raise HTTPException(409, "La vista previa no corresponde a MetLife GMM")
    if manifest.get("preview", {}).get("rows_after_agent_filter") == 0:
        raise HTTPException(status_code=409, detail='No es necesario actualizar la base con el archivo cargado. No hay claves de agente con coincidencias en el módulo de Agentes.')
    # Atomic claim also prevents duplicate submission from another request/worker.
    try:
        (token_dir / "apply-claim").mkdir()
    except FileExistsError:
        return JSONResponse({"token": token, "status": "processing"}, status_code=202)
    write_apply_record(token_dir, "apply-state", {"status": "processing", "worker_pid": os.getpid()})
    if background:
        background_tasks.add_task(run_gmm_apply_job, token_dir, manifest)
        return JSONResponse({"token": token, "status": "processing"}, status_code=202)
    state = await run_in_threadpool(run_gmm_apply_job, token_dir, manifest)
    if state["status"] == "failed":
        raise HTTPException(500, state["detail"])
    return state["result"]


@router.post("/metlife-vida/preview")
async def preview_metlife_vida_base(file: UploadFile = File(...)):
    cleanup_expired_previews()
    filename = safe_filename(file.filename)
    if not filename.casefold().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Sólo se aceptan archivos .xlsx")
    token = uuid.uuid4().hex
    token_dir = staging_root() / token
    token_dir.mkdir(parents=True)
    upload_path = token_dir / "source.xlsx"
    agents_path = token_dir / "agents.xlsx"
    candidate_path = token_dir / "prepared.xlsx"
    try:
        size, sha256 = await save_upload(file, upload_path)
        canonical_path = Path(METLIFE_PATHS["RENOVACIONES_VIDA"])
        canonical_sha256 = await run_in_threadpool(file_sha256, canonical_path)
        await run_in_threadpool(stage_agents_workbook, agents_path)
        preview = await run_in_threadpool(
            prepare_vida_candidate_workbook,
            upload_path,
            canonical_path,
            agents_path,
            candidate_path,
        )
        manifest = {
            "token": token,
            "source_key": "renovaciones.metlife_vida",
            "filename": filename,
            "size": size,
            "sha256": sha256,
            "canonical_sha256": canonical_sha256,
            "candidate_sha256": await run_in_threadpool(file_sha256, candidate_path),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "preview": preview,
        }
        (token_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        )
        return manifest
    except HTTPException:
        shutil.rmtree(token_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(token_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await file.close()


@router.post("/metlife-vida/apply/{token}")
async def apply_metlife_vida_base(token: str):
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise HTTPException(status_code=400, detail="Token de carga inválido")
    token_dir = staging_root() / token
    upload_path = token_dir / "source.xlsx"
    candidate_path = token_dir / "prepared.xlsx"
    manifest_path = token_dir / "manifest.json"
    if not upload_path.exists() or not candidate_path.exists() or not manifest_path.exists():
        raise HTTPException(status_code=404, detail="La vista previa expiró o no existe")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("source_key") != "renovaciones.metlife_vida":
        raise HTTPException(status_code=409, detail="La vista previa no corresponde a MetLife Vida")
    if manifest.get("preview", {}).get("rows_after_agent_filter") == 0:
        raise HTTPException(status_code=409, detail='No es necesario actualizar la base con el archivo cargado. No hay claves de agente con coincidencias en el módulo de Agentes.')
    digest = await run_in_threadpool(file_sha256, upload_path)
    if digest != manifest.get("sha256"):
        raise HTTPException(status_code=409, detail="El archivo cambió después de la vista previa")
    try:
        result = await run_in_threadpool(
            apply_prepared_workbook,
            candidate_path,
            Path(METLIFE_PATHS["RENOVACIONES_VIDA"]),
            manifest["candidate_sha256"],
            manifest["canonical_sha256"],
            "renovaciones.metlife_vida",
        )
        try:
            from services.renewal_ingestion import sync_local_canonical_renewals

            renewal_sync = await run_in_threadpool(
                sync_local_canonical_renewals,
                "renovaciones.metlife_vida",
            )
        except Exception as sync_exc:
            logger.exception("Canonical Vida workbook applied but renewal synchronization failed")
            renewal_sync = {"status": "failed", "error": str(sync_exc)}
        completed = {
            "applied": True,
            "applied_at": datetime.now(timezone.utc).isoformat(),
            "filename": manifest["filename"],
            **manifest["preview"],
            **result,
            "renewal_sync": renewal_sync,
        }
        write_apply_record(token_dir, "apply-result", completed)
        for name in ("source.xlsx", "prepared.xlsx", "agents.xlsx"):
            (token_dir / name).unlink(missing_ok=True)
        return completed
    except Exception as exc:
        logger.exception(
            "MetLife Vida base apply failed; token=%s staging=%s",
            token,
            token_dir,
        )
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/aarco/preview")
async def preview_aarco_base(file: UploadFile = File(...)):
    from services.aarco_base_loads import prepare, SOURCE
    filename = safe_filename(file.filename)
    if not filename.casefold().endswith('.xlsx'):
        raise HTTPException(400, 'Sólo se aceptan archivos .xlsx')
    token_dir = staging_root() / uuid.uuid4().hex
    token_dir.mkdir()
    try:
        size, sha256 = await save_upload(file, token_dir / 'source.xlsx')
        canonical = AARCO_PATHS['RENOVACIONES']
        before = file_sha256(canonical)
        preview = await run_in_threadpool(prepare, token_dir / 'source.xlsx', token_dir / 'prepared.xlsx')
        manifest = dict(token=token_dir.name, source_key=SOURCE, filename=filename, size=size, sha256=sha256,
                        canonical_sha256=before, candidate_sha256=file_sha256(token_dir / 'prepared.xlsx'),
                        created_at=datetime.now(timezone.utc).isoformat(), preview=preview)
        write_apply_record(token_dir, 'manifest', manifest)
        return manifest
    except Exception as exc:
        shutil.rmtree(token_dir, ignore_errors=True)
        if isinstance(exc, HTTPException): raise
        raise HTTPException(400, str(exc)) from exc
    finally: await file.close()


def run_aarco_apply_job(token_dir, manifest):
    import fcntl
    with (staging_root() / 'aarco-apply.lock').open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            return _run_aarco_apply_job(token_dir, manifest)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _run_aarco_apply_job(token_dir, manifest):
    from services.aarco_base_loads import sync_index, SOURCE
    try:
        result = apply_prepared_workbook(token_dir / 'prepared.xlsx', AARCO_PATHS['RENOVACIONES'],
                                        manifest['candidate_sha256'], manifest['canonical_sha256'], SOURCE)
        write_apply_record(token_dir, 'applied-workbook', result)
        sync = sync_index()
        completed = dict(applied=True, filename=manifest['filename'], applied_at=datetime.now(timezone.utc).isoformat(),
                         **manifest['preview'], **result, renewal_sync=sync)
        write_apply_record(token_dir, 'apply-result', completed)
        write_apply_record(token_dir, 'apply-state', {'status':'completed'})
    except Exception as exc:
        logger.exception('AARCO apply failed')
        write_apply_record(token_dir, 'apply-state', {'status':'failed', 'detail': str(exc)})


@router.get('/aarco/apply/{token}')
async def get_aarco_apply_status(token: str):
    if not re.fullmatch(r'[a-f0-9]{32}', token): raise HTTPException(400, 'Token de carga inválido')
    return apply_job_status(staging_root() / token)


@router.post('/aarco/apply/{token}')
async def apply_aarco_base(token: str, background_tasks: BackgroundTasks):
    if not re.fullmatch(r'[a-f0-9]{32}', token): raise HTTPException(400, 'Token de carga inválido')
    directory = staging_root() / token
    if (directory / 'apply-state.json').exists(): return apply_job_status(directory)
    if not (directory / 'manifest.json').exists(): raise HTTPException(404, 'Vista previa no disponible')
    manifest = json.loads((directory / 'manifest.json').read_text())
    if manifest.get('source_key') != 'renovaciones.aarco_axa': raise HTTPException(409, 'La carga no corresponde a AARCO')
    if file_sha256(directory / 'source.xlsx') != manifest['sha256']: raise HTTPException(409, 'El archivo cambió')
    try: (directory / 'apply-claim').mkdir()
    except FileExistsError: return {'status':'processing'}
    write_apply_record(directory, 'apply-state', {'status':'processing','worker_pid':os.getpid()})
    background_tasks.add_task(run_aarco_apply_job, directory, manifest)
    return {'status':'processing'}

from __future__ import annotations

import argparse
from collections import Counter
import fcntl
import json
import mimetypes
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env", override=True)

from services.metlife_session_events import record as session_event
from services.metlife_renewal_outcomes import (
    EMPTY_MESSAGE, ERROR, LABELS, MANUAL, MISSING, PENDING, SENT,
    due_for_retry, save_outcome, search_outcome,
)
from adapters.metlife_gmm_portal import (  # noqa: E402
    MetLifeGmmPortalAdapter,
    chrome_cdp_url, chrome_server_ready, METLIFE_CLIENTES_BETA_URL,
    chrome_operation_lock, stable_chrome_profile_dir,
    MetLifeGmmPortalTask,
    MetLifeGmmPortalResult,
    result_to_dict,
)
from adapters.metlife_gmm_collection import (  # noqa: E402
    COLLECTION_FAILURE_DATE,
    check_metlife_gmm_collection,
    collection_result_to_dict,
)
from adapters.metlife_gmm_old_portal import (  # noqa: E402
    OLD_PORTAL_ADAPTER_NAME,
    MetLifeGmmOldPortalAdapter,
)
from database import (  # noqa: E402
    AgentAction,
    Policy,
    PolicyDocumentRetrievalRun,
    PolicyDocumentRetrievalTask,
    Renewal,
    SessionLocal,
)
from services.client_email_directory import lookup_client_email  # noqa: E402
from services.client_folders import normalize_rfc, valid_client_rfc  # noqa: E402
from services.metlife_agent_directory import (  # noqa: E402
    AgentContactResolutionError,
    resolve_agent_contact,
)
from services.automatic_mails import (  # noqa: E402
    automation_config,
    local_now_for,
    schedule_matches,
)
from services.renewal_agent_api import TAIICO_AGENT_CODES  # noqa: E402
from services.renovaciones import (  # noqa: E402
    SmtpDeliveryUncertainError,
    build_metlife_gmm_retrieval_queue_records,
    build_metlife_gmm_agent_email_body,
    build_metlife_gmm_renewal_email_body,
    persist_adapter_steps,
    renewal_agent_email_cc_recipients,
    renewal_email_cc_recipients,
    renewal_email_recipients,
    renewal_smtp_settings,
    send_email_smtp,
)
from services.renewal_ingestion import (  # noqa: E402
    refresh_and_sync_canonical_renewals,
)


DEFAULT_TIMEZONE = "America/Mexico_City"
DEFAULT_HOUR = 7
DEFAULT_WINDOW_DAYS = 45
DEFAULT_MAX_CONSECUTIVE_PORTAL_FAILURES = 7
DEFAULT_TARGET_DRIVE_FOLDER_ID = "1UthkPpr5_pvX5SszrCuIm546XKZh4Z_R"
DEFAULT_INTERNAL_RECIPIENTS = (
    "alberto.alfaro@taiico.com,"
    "veronica.alfaro@taiico.com"
)
MAX_ATTACHMENT_BYTES = 18 * 1024 * 1024
MAX_ATTACHMENT_COUNT = 100

from services import renewal_whatsapp

WHATSAPP_ENABLED = renewal_whatsapp.active()

AUTOMATION_PROTECTED_RENEWAL_STATUSES = {
    "renovado automatico",
    "renovada automaticamente",
    "renovada manual",
    "enviada manual",
    "enviada al cliente",
    "enviado al cliente",
    "enviado a cliente",
    "enviado automaticamente",
    "enviado al agente",
    "enviado al prospectador",
    "enviado",
    "revision manual necesaria",
    "cancelada",
    "cliente no tomara renovacion",
}
RETRYABLE_RETRIEVAL_TASK_STATUSES = (
    "approved",
    "queued",
    "failed",
    "in_progress",
    "retrieved",
)


def renewal_status_blocks_automation(value: str | None) -> bool:
    normalized = str(value or "").strip().lower()
    normalized = normalized.translate(str.maketrans("áéíóúüñ", "aeiouun"))
    return normalized in AUTOMATION_PROTECTED_RENEWAL_STATUSES


def should_check_collection_after_failure(detail: str | None) -> bool:
    normalized = str(detail or "").strip().lower()
    normalized = normalized.translate(str.maketrans("áéíóúüñ", "aeiouun"))
    return (
        "timeout 90000ms exceeded" in normalized
        or "se espero una poliza original" in normalized
    )


def emit(event: str, **payload) -> None:
    print(json.dumps({"event": event, **payload}, ensure_ascii=False), flush=True)


def local_now() -> datetime:
    return local_now_for("renewal_agent")


def scheduled_hour() -> int:
    return int(automation_config("renewal_agent")["hour"])


def window_days() -> int:
    return int(
        os.getenv(
            "RENEWAL_AGENT_AUTOMATION_WINDOW_DAYS",
            str(DEFAULT_WINDOW_DAYS),
        )
    )


def should_run(now: datetime, last_started_date: str | None) -> bool:
    return schedule_matches(automation_config("renewal_agent"), now) and (
        last_started_date != now.date().isoformat()
    )


def renewal_cutoff(now: datetime) -> date:
    return now.date() + timedelta(days=window_days())


def state_path() -> Path:
    configured = os.getenv("RENEWAL_AGENT_AUTOMATION_STATE_FILE", "").strip()
    return (
        Path(configured).expanduser()
        if configured
        else REPOSITORY_ROOT / ".runtime" / "renewal-agent-state.json"
    )


def read_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with open(temporary, "w", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
        json.dump(state, out, ensure_ascii=False, indent=2)
        out.write("\n")
    temporary.replace(path)


def internal_recipients() -> list[str]:
    return list(automation_config("renewal_agent")["recipients"])


def send_internal_renewal_email(*, subject: str, body: str) -> None:
    """Send batch lifecycle notices from the dedicated renewals mailbox."""
    send_email_smtp(
        subject=subject,
        body=body,
        recipients=internal_recipients(),
        cc_recipients=[],
        settings=renewal_smtp_settings(),
    )


def target_drive_folder_id() -> str:
    return (
        os.getenv("GOOGLE_DRIVE_RENEWALS_METLIFE_GMM_FOLDER_ID", "").strip()
        or DEFAULT_TARGET_DRIVE_FOLDER_ID
    )


def max_consecutive_portal_failures() -> int:
    return int(
        os.getenv(
            "RENEWAL_AGENT_MAX_CONSECUTIVE_PORTAL_FAILURES",
            str(DEFAULT_MAX_CONSECUTIVE_PORTAL_FAILURES),
        )
    )


def attachment_payloads(folder: str | None) -> list[dict]:
    if not folder:
        raise RuntimeError("La descarga no produjo una carpeta de documentos")
    paths = sorted(path for path in Path(folder).rglob("*") if path.is_file())
    if not paths:
        raise RuntimeError("La descarga no produjo documentos para adjuntar")
    if len(paths) > MAX_ATTACHMENT_COUNT:
        raise RuntimeError(
            f"El expediente contiene {len(paths)} archivos; "
            f"máximo {MAX_ATTACHMENT_COUNT}"
        )
    total = sum(path.stat().st_size for path in paths)
    if total > MAX_ATTACHMENT_BYTES:
        raise RuntimeError(
            f"Los adjuntos pesan {total} bytes y exceden el límite seguro"
        )
    from services.renewal_documents import customer_renewal_attachments
    return customer_renewal_attachments([
        {
            "name": path.name,
            "content": path.read_bytes(),
            "mime_type": mimetypes.guess_type(path.name)[0]
            or "application/octet-stream",
        }
        for path in paths
    ], max_bytes=MAX_ATTACHMENT_BYTES, max_count=MAX_ATTACHMENT_COUNT)


def step(
    step_name: str,
    status: str,
    *,
    started_at: datetime,
    error_message: str | None = None,
    metadata: dict | None = None,
) -> dict:
    return {
        "step_name": step_name,
        "status": status,
        "started_at": started_at.isoformat(),
        "completed_at": datetime.utcnow().isoformat(),
        "error_message": error_message,
        "metadata": metadata or {},
    }


def summary_body(
    title: str,
    tasks: list[PolicyDocumentRetrievalTask],
    process_date: date,
) -> str:
    lines = [
        "Equipo,",
        "",
        title,
        "",
        f"Fecha de proceso: {process_date.isoformat()}",
        f"Pólizas en cola: {len(tasks)}",
        "",
        "Póliza | Vencimiento | Cliente | RFC",
    ]
    lines.extend(
        f"{task.policy_number} | {task.renewal_deadline} | "
        f"{task.client_name or '-'} | {task.rfc or '-'}"
        for task in tasks
    )
    lines.extend(
        [
            "",
            "WhatsApp sujeto a plantilla aprobada y autorización del número." if WHATSAPP_ENABLED else "WhatsApp desactivado.",
            "",
            "Saludos,",
            "TAIICO OS",
        ]
    )
    return "\n".join(lines)


def missing_client_email_body(
    *,
    client_name: str,
    policy_number: str,
    renewal_deadline: date,
) -> str:
    client_body = build_metlife_gmm_renewal_email_body(
        client_name,
        "",
        policy_number,
        renewal_deadline.isoformat(),
    )
    return "No tenemos un correo de cliente registrado.\n\n" + client_body


def update_crm_renewal_fields(
    db,
    task: PolicyDocumentRetrievalTask,
    expediente_link: str | None,
    renewal_status: str | None = None,
) -> None:
    policy = db.query(Policy).filter(
        Policy.insurer_id == "metlife",
        Policy.product_id == "prod_met_gmm",
        Policy.policy_number == str(task.policy_number).strip()
    ).first()
    if policy is None:
        return
    if expediente_link:
        policy.document_link = expediente_link
    renewal = db.query(Renewal).filter(
        Renewal.original_policy_id == policy.id,
        Renewal.renewal_deadline == task.renewal_deadline
    ).first()
    if renewal is None:
        renewal = Renewal(
            original_policy_id=policy.id,
            client_id=policy.client_id,
            renewal_deadline=task.renewal_deadline,
            status="in_progress",
        )
        db.add(renewal)
        db.flush()
    if renewal_status:
        renewal.insurer_response = renewal_status
    renewal.updated_at = datetime.utcnow()


def persist_manual_review(task_id: str, reason: str) -> bool:
    """Assign terminal manual review without requiring a downloaded document."""
    db = SessionLocal()
    try:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        if task is None:
            raise RuntimeError(f"No existe la tarea de renovación {task_id}")
        update_crm_renewal_fields(
            db,
            task,
            expediente_link=None,
            renewal_status="Revision Manual Necesaria",
        )
        payload = dict(task.normalized_payload or {})
        payload["manual_review"] = {
            "reason": reason,
            "assigned_at": datetime.utcnow().isoformat(),
        }
        task.normalized_payload = payload
        db.commit()
        return True
    finally:
        db.close()


def persist_recovered_rfc(task_id: str, rfc: str) -> None:
    """Persist an RFC recovered from an exact policy match in the old portal."""
    normalized = normalize_rfc(rfc)
    if not valid_client_rfc(normalized):
        raise ValueError(f"RFC recuperado inválido: {rfc}")
    db = SessionLocal()
    try:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        if task is None:
            raise RuntimeError(f"No existe la tarea de renovación {task_id}")
        task.rfc = normalized
        payload = dict(task.normalized_payload or {})
        payload["rfc"] = normalized
        payload["rfc_recovered_from_old_portal"] = True
        task.normalized_payload = payload
        policy = db.query(Policy).filter(
            Policy.insurer_id == "metlife",
            Policy.policy_number == str(task.policy_number).strip(),
        ).first()
        if policy is not None and policy.client is not None:
            policy.client.rfc = normalized
            client_metadata = dict(policy.client.metadata_json or {})
            client_metadata["rfc_recovered_from_old_portal"] = {
                "task_id": task.id,
                "recovered_at": datetime.utcnow().isoformat(),
            }
            policy.client.metadata_json = client_metadata
        db.commit()
    finally:
        db.close()


def persist_collection_check(
    task_id: str,
    *,
    paid_until: date,
    succeeded: bool,
    error: str | None = None,
) -> bool:
    """Store collection evidence and return whether manual review was assigned."""
    db = SessionLocal()
    try:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        if task is None:
            raise RuntimeError(f"No existe la tarea de renovación {task_id}")
        payload = dict(task.normalized_payload or {})
        if succeeded:
            payload["paid_until_date"] = paid_until.isoformat()
        payload["collection_check"] = {
            "status": "completed" if succeeded else "failed",
            "paid_until": paid_until.isoformat() if succeeded else None,
            "error": error,
            "checked_at": datetime.utcnow().isoformat(),
        }
        task.normalized_payload = payload

        policy = db.query(Policy).filter(
            Policy.insurer_id == "metlife",
            Policy.product_id == "prod_met_gmm",
            Policy.policy_number == str(task.policy_number).strip()
        ).first()
        manual_review_assigned = False
        if policy is not None and succeeded:
            renewal = db.query(Renewal).filter(
                Renewal.original_policy_id == policy.id,
                Renewal.renewal_deadline == task.renewal_deadline
            ).first()
            if renewal is None:
                renewal = Renewal(
                    original_policy_id=policy.id,
                    client_id=policy.client_id,
                    renewal_deadline=task.renewal_deadline,
                    status="in_progress",
                )
                db.add(renewal)
                db.flush()
            renewal.paid_until = paid_until
            if (
                succeeded
                and paid_until > task.renewal_deadline
                and not str(renewal.insurer_response or "").strip()
            ):
                renewal.insurer_response = "Revision Manual Necesaria"
                manual_review_assigned = True
            renewal.updated_at = datetime.utcnow()
        db.commit()
        return manual_review_assigned
    finally:
        db.close()


def record_action(
    *,
    task: PolicyDocumentRetrievalTask,
    status: str,
    output: dict,
    duration_ms: int,
) -> None:
    db = SessionLocal()
    try:
        db.add(
            AgentAction(
                agent_name="renewal_agent",
                action_type="renewal_delivery",
                status=status,
                description=(
                    "MetLife GMM renewal delivery for policy "
                    f"{task.policy_number}"
                ),
                input_payload={
                    "task_id": task.id,
                    "policy_number": task.policy_number,
                },
                output_payload=output,
                duration_ms=duration_ms,
            )
        )
        db.commit()
    finally:
        db.close()


def send_renewal_email_once(*, task, **message):
    """Durable intent before SMTP: crashes and ambiguous deliveries never retry.

    The per-task lock also covers direct/API invocations outside the batch lock.
    A started intent requires reconciliation, even if SMTP raised an exception.
    """
    lock_dir = REPOSITORY_ROOT / ".runtime" / "renewal-delivery-locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    import hashlib
    key = hashlib.sha256(str(task.id).encode()).hexdigest()
    with (lock_dir / key).open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        with SessionLocal() as db:
            prior = db.query(AgentAction).filter(
                AgentAction.action_type == "renewal_delivery",
                AgentAction.status.in_(["completed", "delivery_uncertain", "delivery_started"]),
            ).all()
            if any(str((action.input_payload or {}).get("task_id")) == str(task.id)
                   for action in prior):
                raise SmtpDeliveryUncertainError("Envío previo o iniciado; bloqueado para evitar duplicados")
        with SessionLocal() as db:
            renewals = db.query(Renewal).join(Policy, Renewal.original_policy_id == Policy.id).filter(
                Policy.insurer_id == "metlife", Policy.product_id == "prod_met_gmm",
                Policy.policy_number == str(task.policy_number).strip(),
                Renewal.renewal_deadline == task.renewal_deadline,
            ).all()
            if any(renewal_status_blocks_automation(r.insurer_response)
                   or r.status in {"sent", "delivered", "renewed", "cancelled", "canceled"}
                   for r in renewals):
                raise SmtpDeliveryUncertainError("Renovación protegida en CRM; envío bloqueado")
        record_action(task=task, status="delivery_started", output={
            "recipients": message.get("recipients", []),
            "deadline": task.renewal_deadline.isoformat(),
            "subject": message.get("subject"),
        }, duration_ms=0)
        send_email_smtp(**message)


def task_processing_order(
    task: PolicyDocumentRetrievalTask,
    process_date: date,
) -> tuple:
    """Prioritize the active renewal window and leave overdue tasks last."""
    deadline = task.renewal_deadline or date.max
    is_overdue = deadline < process_date
    return (
        is_overdue,
        deadline,
        task.attempt_count or 0,
        task.policy_number or "",
    )


def task_agent_code(task: PolicyDocumentRetrievalTask) -> str:
    payload = task.normalized_payload or {}
    value = payload.get("agent_code")
    if value is None:
        value = (task.source_payload or {}).get("AGENTE")
    text = str(value or "").strip()
    return text[:-2] if text.endswith(".0") else text


def selected_tasks(
    cutoff: date,
    *,
    process_date: date | None = None,
    start_date: date | None = None,
) -> list[PolicyDocumentRetrievalTask]:
    db = SessionLocal()
    try:
        query = db.query(PolicyDocumentRetrievalTask).filter(
            PolicyDocumentRetrievalTask.insurer_id == "metlife",
            PolicyDocumentRetrievalTask.product_branch == "GMM",
            PolicyDocumentRetrievalTask.status.in_(
                RETRYABLE_RETRIEVAL_TASK_STATUSES
            ),
            PolicyDocumentRetrievalTask.renewal_deadline <= cutoff,
        )
        if start_date is not None:
            query = query.filter(
                PolicyDocumentRetrievalTask.renewal_deadline >= start_date
            )
        tasks = (
            query
            .order_by(
                PolicyDocumentRetrievalTask.renewal_deadline.asc(),
                PolicyDocumentRetrievalTask.attempt_count.asc(),
                PolicyDocumentRetrievalTask.policy_number.asc(),
            )
            .all()
        )
        protected_task_ids = {
            str(action.input_payload.get("task_id"))
            for action in db.query(AgentAction)
            .filter(
                AgentAction.action_type == "renewal_delivery",
                AgentAction.status.in_(["completed", "delivery_uncertain", "delivery_started"]),
            )
            .all()
            if action.input_payload and action.input_payload.get("task_id")
        }
        protected_policy_periods = {
            (str(policy_number).strip(), deadline)
            for policy_number, deadline, renewal_status in (
                db.query(Policy.policy_number, Renewal.renewal_deadline, Renewal.insurer_response)
                .join(Renewal, Renewal.original_policy_id == Policy.id)
                .filter(
                    Renewal.insurer_response.isnot(None),
                    Policy.insurer_id == "metlife",
                    Policy.product_id == "prod_met_gmm",
                )
                .all()
            )
            if renewal_status_blocks_automation(renewal_status)
        }
        for task in tasks:
            db.expunge(task)
        effective_process_date = process_date or local_now().date()
        eligible_tasks = [
            task
            for task in tasks
            if task.id not in protected_task_ids
            and due_for_retry(task, effective_process_date)
            and (str(task.policy_number).strip(), task.renewal_deadline) not in protected_policy_periods
        ]
        return sorted(
            eligible_tasks,
            key=lambda task: task_processing_order(
                task,
                effective_process_date,
            ),
        )
    finally:
        db.close()


def refresh_renewal_queue(
    now: datetime,
    cutoff: date,
    *,
    start_date: date | None = None,
) -> dict:
    """Refresh Excel -> SQL -> queue for the requested execution window."""
    effective_start = start_date or now.date()
    synchronization = refresh_and_sync_canonical_renewals(
        "renovaciones.metlife_gmm",
        auto_create_missing_policies=True,
    )
    result = build_metlife_gmm_retrieval_queue_records(
        start_date=effective_start.isoformat(),
        end_date=cutoff.isoformat(),
        limit=0,
    )
    emit(
        "queue_refreshed",
        created=result["created"],
        updated=result["updated"],
        total_queued=result["total_queued"],
        window_start=result["window_start"],
        window_end=result["window_end"],
        sql_rows_imported=synchronization["run"]["rows_imported"],
        sql_rows_updated=synchronization["run"]["rows_updated"],
    )
    result["renewal_sync"] = synchronization
    return result


def create_run(
    tasks: list[PolicyDocumentRetrievalTask],
    cutoff: date,
) -> str:
    db = SessionLocal()
    try:
        run = PolicyDocumentRetrievalRun(
            adapter_name=OLD_PORTAL_ADAPTER_NAME,
            insurer_id="metlife",
            product_branch="GMM",
            status="started",
            queued_at_start=len(tasks),
            selected_count=len(tasks),
            summary_email_to=",".join(internal_recipients()),
            metadata_json={
                "production_client_email": True,
                "whatsapp_enabled": WHATSAPP_ENABLED,
                "window_days": window_days(),
                "cutoff_date": cutoff.isoformat(),
                "includes_overdue_queued_tasks": True,
            },
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run.id
    finally:
        db.close()


def update_task_attempt(task_id: str) -> PolicyDocumentRetrievalTask:
    db = SessionLocal()
    try:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        if task is None:
            raise RuntimeError(f"No existe la tarea de renovación {task_id}")
        task.status = "in_progress"
        task.attempt_count = (task.attempt_count or 0) + 1
        task.last_attempt_at = datetime.utcnow()
        task.last_error = None
        db.commit()
        db.refresh(task)
        db.expunge(task)
        return task
    finally:
        db.close()


def persist_result(
    run_id: str,
    task_id: str,
    result_data: dict,
    *,
    retrieval_succeeded: bool,
    delivery_succeeded: bool,
    renewal_status: str | None = None,
    error: str | None = None,
    outcome: str | None = None,
    outcome_date: date | None = None,
) -> None:
    db = SessionLocal()
    try:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        run = db.get(PolicyDocumentRetrievalRun, run_id)
        if task is None or run is None:
            raise RuntimeError("No se encontró la corrida o tarea a actualizar")
        persist_adapter_steps(
            db,
            run_id,
            task_id,
            result_data.get("steps") or [],
        )
        run.processed_count += 1
        outcome = outcome or (SENT if delivery_succeeded else ERROR)
        save_outcome(task, outcome, outcome_date or local_now().date())
        if outcome == SENT:
            run.succeeded_count += 1
        elif outcome == ERROR:
            run.failed_count += 1
        elif outcome in (MANUAL, MISSING):
            run.escalated_count += 1

        if retrieval_succeeded:
            expediente_link = result_data.get("drive_folder_link")
            task.status = "retrieved"
            task.document_status = "retrieved"
            task.expediente_link = expediente_link
            task.target_drive_folder_id = result_data.get("drive_folder_id")
            task.target_drive_folder_path = expediente_link
            task.retrieval_adapter = (
                result_data.get("retrieval_adapter") or OLD_PORTAL_ADAPTER_NAME
            )
            task.completed_at = datetime.utcnow()
            task.last_error = error
            update_crm_renewal_fields(db, task, expediente_link, renewal_status)
        else:
            task.status = "queued"
            task.last_error = None if outcome != ERROR else (
                error
                or result_data.get("error_message")
                or "Error desconocido"
            )
        db.commit()
    finally:
        db.close()


def finish_run(
    run_id: str,
    results: list[dict],
    *,
    aborted: bool,
    process_date: date,
) -> dict:
    db = SessionLocal()
    try:
        run = db.get(PolicyDocumentRetrievalRun, run_id)
        if run is None:
            raise RuntimeError(f"No se encontró la corrida {run_id}")
        counts = Counter(item.get("outcome") or ("skipped" if item["status"] == "completed" else ERROR)
                         for item in results)
        wa_counts = Counter(item["whatsapp"]["status"] for item in results if item.get("whatsapp"))
        run.status = (
            "aborted"
            if aborted
            else (
                "completed_with_errors"
                if counts[ERROR]
                else "completed"
            )
        )
        run.completed_at = datetime.utcnow()
        run.metadata_json = {
            **(run.metadata_json or {}),
            "results": results,
            "outcome_counts": {code: counts[code] for code in LABELS},
            "whatsapp_counts": dict(wa_counts),
        }
        db.commit()
        summary = {
            "run_id": run.id,
            "status": run.status,
            "selected": run.selected_count,
            "succeeded": counts[SENT],
            "failed": counts[ERROR],
            "outcome_counts": {code: counts[code] for code in LABELS},
            "whatsapp_counts": dict(wa_counts),
            "aborted": aborted,
        }
    finally:
        db.close()

    lines = [
        "Equipo,",
        "",
        "Finalizó el proceso de renovaciones MetLife GMM.",
        "",
        f"Fecha de proceso: {process_date.isoformat()}",
        f"Pólizas planeadas: {summary['selected']}",
        *(f"{label}: {counts[code]}" for code, label in LABELS.items()),
        f"Omitidas por protección previa: {counts['skipped']}",
        f"Proceso abortado: {'sí' if aborted else 'no'}",
        (f"WhatsApp · {wa_counts['accepted']} aceptados por Meta, {wa_counts['skipped']} omitidos, "
         f"{wa_counts['failed']} fallidos y {wa_counts['uncertain']} sin confirmar."),
        "",
        "Resultado:",
    ]
    for item in results:
        lines.append(
            f"{item['policy']} | {item['client']} | {LABELS.get(item.get('outcome'), 'Omitida' if item['status'] == 'completed' else LABELS[ERROR])} | "
            f"{item.get('detail', '')}"
        )
    lines.extend(["", "Saludos,", "TAIICO OS"])
    subject_prefix = "ALERTA: " if aborted else ""
    send_internal_renewal_email(
        subject=(
            f"{subject_prefix}Cierre renovaciones MetLife GMM - "
            f"{process_date.isoformat()}"
        ),
        body="\n".join(lines),
    )
    emit("batch_finished", **summary)
    return summary


def is_portal_failure(result_data: dict) -> bool:
    # Connection failures can happen before the first adapter step exists.
    detail = str(result_data.get("error_message") or "").casefold()
    if any(marker in detail for marker in (
        "connect_over_cdp", "econnrefused", "debugging endpoint",
        "browser has been closed", "connection closed",
    )):
        return True
    failed_steps = [
        item
        for item in result_data.get("steps") or []
        if item.get("status") not in {"completed", "skipped"}
    ]
    no_match_steps = {
        "search_rfc",
        "search_policy",
        "search_name",
        "collection_select_policy",
    }
    no_match_markers = (
        "found 0 matches",
        "produjo 0 coincidencias exactas de póliza",
        "produjo 0 coincidencias exactas de poliza",
    )
    if failed_steps and all(
        item.get("step_name") in no_match_steps
        and any(
            marker in str(item.get("error_message") or "").casefold()
            for marker in no_match_markers
        )
        for item in failed_steps
    ):
        # A completed search with zero matches is a task-level outcome, not a
        # portal outage. Keep processing the remaining queue.
        return False
    return any(
        item.get("step_name")
        in {
            "collection_open_new_portal",
            "collection_authenticate",
            "collection_open_clientes_beta",
            "collection_read_paid_until",
            "open_browser",
            "authenticate_portal",
            "clientes_beta",
            "search_rfc",
            "search_policy",
            "search_name",
            "confirm_policy_match",
            "download_policy_document",
            "open_old_portal",
            "authenticate_old_portal",
            "open_contractual_search",
            "search_rfc",
            "search_policy",
            "search_name",
            "download_documents",
        }
        for item in failed_steps
    )


def is_browser_interruption(result) -> bool:
    steps = list(getattr(result, "steps", None) or [])
    if any(
        getattr(item, "step_name", "") in {"upload_to_drive", "upload_to_client_folder"}
        and getattr(item, "status", "") == "completed"
        for item in steps
    ):
        # Do not repeat an operation that may already have created Drive files.
        return False
    detail = " | ".join(
        str(value or "")
        for value in [
            getattr(result, "error_message", ""),
            *(getattr(item, "error_message", "") for item in steps),
        ]
    ).casefold()
    return any(
        marker in detail
        for marker in (
            "browser has been closed",
            "browser closed",
            "target closed",
            "target page, context or browser has been closed",
            "connection closed",
            "connect_over_cdp",
            "econnrefused",
            "debugging endpoint",
            "chrome quit",
        )
    )


def run_portal_with_browser_recovery(operation, *, policy: str, portal: str):
    result = operation()
    if not is_browser_interruption(result):
        return result
    emit("browser_recovery_started", policy=policy, portal=portal)
    time.sleep(3)
    recovered = operation()
    emit(
        "browser_recovery_finished",
        policy=policy,
        portal=portal,
        status=recovered.status,
    )
    return recovered


def collection_note(check, deadline):
    """Only a verified date can flag a possible gap. Do not infer unpaid receipts."""
    if not check or check.status != "completed" or not check.paid_until:
        return "Cobranza sin verificar."
    note = f"Pagado hasta {check.paid_until.isoformat()}."
    if check.paid_until < deadline:
        note += " Revisar recibos en Cobranza. Pago hasta el vencimiento sin confirmar."
    return note


def process_one(run_id: str, task_id: str, *, prechecked_collection=None) -> tuple[dict, bool]:
    task = update_task_attempt(task_id)
    started = time.monotonic()
    emit(
        "task_started",
        policy=task.policy_number,
        client=task.client_name,
        deadline=str(task.renewal_deadline),
        attempt=task.attempt_count,
    )
    portal_task = MetLifeGmmPortalTask(
        id=task.id,
        policy_number=task.policy_number,
        rfc=task.rfc or "",
        client_name=task.client_name,
        renewal_deadline=task.renewal_deadline,
        original_policy_number=task.original_policy_number,
    )
    result = run_portal_with_browser_recovery(
        lambda: MetLifeGmmOldPortalAdapter(headless=False).run(
            portal_task,
            stop_after=None,
            upload_to_drive=True,
        ),
        policy=task.policy_number,
        portal="old",
    )
    data = result_to_dict(result)
    data["retrieval_adapter"] = OLD_PORTAL_ADAPTER_NAME
    recovered_rfc = normalize_rfc(result.rfc or "")
    if valid_client_rfc(recovered_rfc) and recovered_rfc != normalize_rfc(task.rfc or ""):
        persist_recovered_rfc(task.id, recovered_rfc)
        task.rfc = recovered_rfc

    if needs_verification(result):
        return verification_result()
    old_portal_detail = result.error_message or result.status
    if result.status != "completed":
        emit(
            "portal_fallback_started",
            policy=task.policy_number,
            from_portal="old",
            to_portal="clientes_beta",
        )
        reuse_check = (
            prechecked_collection is not None
            and normalize_rfc(prechecked_collection.rfc) == normalize_rfc(task.rfc or "")
            and prechecked_collection.status != "completed"
            and not is_portal_failure(collection_result_to_dict(prechecked_collection))
            and "found 0 matches" in str(prechecked_collection.error_message or "")
        )
        if reuse_check:
            new_result = MetLifeGmmPortalResult(
                status="failed", task_id=task.id, policy_number=task.policy_number,
                rfc=task.rfc or "", steps=prechecked_collection.steps,
                error_message=prechecked_collection.error_message,
            )
        else:
            new_result = run_portal_with_browser_recovery(
                lambda: MetLifeGmmPortalAdapter(headless=False, **operator_options()).run(
                    MetLifeGmmPortalTask(
                        id=task.id,
                        policy_number=task.policy_number,
                        rfc=task.rfc or "",
                        client_name=task.client_name,
                        renewal_deadline=task.renewal_deadline,
                        original_policy_number=task.original_policy_number,
                    ),
                    stop_after=None,
                    upload_to_drive=True,
                    target_drive_folder_id=target_drive_folder_id(),
                ),
                policy=task.policy_number,
                portal="clientes_beta",
            )
        if needs_verification(new_result):
            return verification_result()
        new_data = result_to_dict(new_result)
        new_data["steps"] = [
            *(data.get("steps") or []),
            *(new_data.get("steps") or []),
        ]
        new_data["retrieval_adapter"] = "metlife_gmm_portal"
        data = new_data
        result = new_result
        emit(
            "portal_fallback_finished",
            policy=task.policy_number,
            status=result.status,
        )

    if result.status == PENDING:
        today = local_now().date()
        retry = (today + timedelta(days=1)).isoformat()
        persist_result(run_id, task.id, data, retrieval_succeeded=False,
                       delivery_succeeded=False, outcome=PENDING, outcome_date=today)
        emit("documents_pending", policy=task.policy_number, retry_on=retry)
        return {"policy": task.policy_number, "client": task.client_name or "-",
                "status": PENDING, "outcome": PENDING, "retry_on": retry,
                "detail": f"{EMPTY_MESSAGE}. {collection_note(prechecked_collection, task.renewal_deadline)} "
                          f"Reintento programado para {retry}."}, False

    if result.status != "completed":
        detail = (
            f"Portal antiguo: {old_portal_detail} | Clientes Beta: "
            f"{result.error_message or result.status}"
        )
        collection_data = None
        collection_handled_failure = False
        manual_review_assigned = False
        # Cobranza is intentionally the final fallback, after both policy portals.
        if result.status != "completed":
            normalized_task_rfc = normalize_rfc(task.rfc or "")
            if valid_client_rfc(normalized_task_rfc):
                emit(
                    "collection_check_started",
                    policy=task.policy_number,
                    rfc=normalized_task_rfc,
                )
                collection_task = MetLifeGmmPortalTask(
                    id=task.id,
                    policy_number=task.policy_number,
                    original_policy_number=task.original_policy_number,
                    rfc=normalized_task_rfc,
                    client_name=task.client_name,
                    renewal_deadline=task.renewal_deadline,
                )
                if prechecked_collection is not None and normalize_rfc(prechecked_collection.rfc) == normalized_task_rfc:
                    collection_result = prechecked_collection
                else:
                    collection_result = run_portal_with_browser_recovery(
                        lambda: check_metlife_gmm_collection(
                            collection_task,
                            headless=False, **operator_options(),
                        ),
                        policy=task.policy_number,
                        portal="collection",
                    )
                if needs_verification(collection_result):
                    return verification_result()
                collection_data = collection_result_to_dict(collection_result)
                data["steps"] = [
                    *(data.get("steps") or []),
                    *(collection_data.get("steps") or []),
                ]
                paid_until = collection_result.paid_until or COLLECTION_FAILURE_DATE
                collection_handled_failure = collection_result.status == "completed"
                manual_review_assigned = persist_collection_check(
                    task.id,
                    paid_until=paid_until,
                    succeeded=collection_handled_failure,
                    error=collection_result.error_message,
                )
                if collection_handled_failure:
                    detail = (
                        f"{detail} | Cobranza: Pagado Hasta "
                        f"{paid_until.strftime('%d/%m/%Y')}"
                    )
                    if paid_until < task.renewal_deadline:
                        detail += " | Revisar recibos en Cobranza. Pago hasta el vencimiento sin confirmar."
                    if manual_review_assigned:
                        detail += " | CRM: Revision Manual Necesaria"
                else:
                    detail = (
                        f"{detail} | Falló consulta de cobranza: "
                        f"{collection_result.error_message or 'error desconocido'} | "
                        "Pagado Hasta: no verificado"
                    )
                emit(
                    "collection_check_finished",
                    policy=task.policy_number,
                    status=collection_result.status,
                    paid_until=paid_until.isoformat(),
                    manual_review=manual_review_assigned,
                )
            else:
                error = (
                    "No fue posible recuperar un RFC válido mediante la búsqueda "
                    "exacta por póliza; cobranza no consultada"
                )
                persist_collection_check(
                    task.id,
                    paid_until=COLLECTION_FAILURE_DATE,
                    succeeded=False,
                    error=error,
                )
                manual_review_assigned = persist_manual_review(task.id, error)
                detail = (
                    f"{detail} | {error} | Pagado Hasta: no verificado | "
                    "CRM: Revision Manual Necesaria"
                )
        if (
            not collection_handled_failure
            and not is_portal_failure(data)
            and "0 coincidencias exactas" in old_portal_detail
            and "found 0 matches" in str(result.error_message or "")
        ):
            manual_review_assigned = persist_manual_review(task.id, detail)
            detail += " | CRM: Revision Manual Necesaria; no localizada en ambos portales"
        outcome = search_outcome(data)
        if outcome == MANUAL and not manual_review_assigned:
            manual_review_assigned = persist_manual_review(task.id, detail)
        if manual_review_assigned and outcome != MISSING:
            outcome = MANUAL
        persist_result(
            run_id,
            task.id,
            data,
            outcome=outcome,
            retrieval_succeeded=False,
            delivery_succeeded=False,
            error=detail,
        )
        record_action(
            task=task,
            status="failed" if outcome == ERROR else outcome,
            output={
                "outcome": outcome,
                "adapter_result": result.status,
                "error": detail,
                "collection_check": collection_data,
                "manual_review_assigned": manual_review_assigned,
            },
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        emit("task_failed" if outcome == ERROR else outcome, policy=task.policy_number, detail=detail)
        return {
            "policy": task.policy_number,
            "client": task.client_name or "-",
            "status": "failed" if outcome == ERROR else outcome,
            "outcome": outcome,
            "detail": detail,
        }, outcome == ERROR and is_portal_failure(data) and not collection_handled_failure

    delivery_steps: list[dict] = []
    try:
        step_started = datetime.utcnow()
        from services.renewal_documents import metlife_gmm_email_attachments
        attachments = metlife_gmm_email_attachments(attachment_payloads(result.extracted_folder_path))
        delivery_steps.append(
            step(
                "prepare_email_attachments",
                "completed",
                started_at=step_started,
                metadata={"attachment_count": len(attachments)},
            )
        )

        step_started = datetime.utcnow()
        client_email = lookup_client_email(task.client_name)
        agent_code = task_agent_code(task)
        missing_client_email = not client_email
        if agent_code not in TAIICO_AGENT_CODES:
            contact = resolve_agent_contact(agent_code)
            agent_email = contact["email"]
            recipients = renewal_email_recipients(agent_email)
            if recipients != [agent_email]:
                raise RuntimeError(
                    "La configuración de correo no está habilitada para el agente real"
                )
            cc_recipients = renewal_agent_email_cc_recipients(recipients)
            email_body = build_metlife_gmm_agent_email_body(
                contact.get("name", "Agente"),
                task.client_name or "Cliente",
                client_email or "",
                task.policy_number,
                task.renewal_deadline.isoformat(),
            )
            period_start = task.renewal_deadline.year
            subject = (
                f"Renovación MetLife GMM - {task.client_name} - "
                f"{period_start} - {period_start + 1}"
            )
            delivery_mode = "agent"
            renewal_status = "Enviado al agente"
        elif missing_client_email:
            recipients = internal_recipients()
            cc_recipients = []
            email_body = missing_client_email_body(
                client_name=task.client_name or "Cliente",
                policy_number=task.policy_number,
                renewal_deadline=task.renewal_deadline,
            )
            subject = (
                "ACCIÓN REQUERIDA: Sin correo de cliente - "
                f"Renovación MetLife GMM - {task.client_name}"
            )
            delivery_mode = "internal_missing_client_email"
            renewal_status = "Revision Manual Necesaria"
        else:
            recipients = renewal_email_recipients(client_email)
            if recipients != [client_email]:
                raise RuntimeError(
                    "La configuración de correo no está habilitada para el cliente real"
                )
            cc_recipients = renewal_email_cc_recipients(recipients)
            email_body = build_metlife_gmm_renewal_email_body(
                task.client_name or "Cliente",
                client_email,
                task.policy_number,
                task.renewal_deadline.isoformat(),
            )
            period_start = task.renewal_deadline.year
            subject = (
                f"Renovación MetLife GMM - {task.client_name} - "
                f"{period_start} - {period_start + 1}"
            )
            delivery_mode = "client"
            renewal_status = "Enviado Automáticamente"
        delivery_steps.append(
            step(
                "resolve_client_email",
                "completed",
                started_at=step_started,
                metadata={
                    "client_email": client_email,
                    "agent_code": agent_code,
                    "delivery_mode": delivery_mode,
                    "recipients": recipients,
                },
            )
        )

        step_started = datetime.utcnow()
        send_renewal_email_once(
            task=task,
            subject=subject,
            body=email_body,
            recipients=recipients,
            attachments=attachments,
            cc_recipients=cc_recipients,
            settings=renewal_smtp_settings(),
        )
        delivery_steps.append(
            step(
                "send_renewal_email",
                "completed",
                started_at=step_started,
                metadata={
                    "recipient": recipients[0],
                    "cc_recipients": cc_recipients,
                    "delivery_mode": delivery_mode,
                },
            )
        )
        wa_started = datetime.utcnow()
        wa = renewal_whatsapp.notify(task, delivery_mode, agent_code, recipients)
        delivery_steps.append(step("send_whatsapp", wa["status"], started_at=wa_started, metadata=wa))
        data["steps"] = [*(data.get("steps") or []), *delivery_steps]
        persist_result(
            run_id,
            task.id,
            data,
            retrieval_succeeded=True,
            delivery_succeeded=True,
            outcome=MANUAL if delivery_mode == "internal_missing_client_email" else SENT,
            renewal_status=renewal_status,
        )
        output = {
            "drive_folder_id": result.drive_folder_id,
            "drive_folder_link": result.drive_folder_link,
            "client_email": client_email,
            "agent_code": agent_code,
            "delivery_mode": delivery_mode,
            "recipients": recipients,
            "cc": cc_recipients,
            "attachments": len(attachments),
            "adapter_result": result.status,
            "whatsapp": wa,
        }
        record_action(
            task=task,
            status="completed",
            output=output,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        detail = (
            (
                f"Sin correo cliente; expediente a equipo interno; "
                f"{len(attachments)} adjuntos"
            )
            if delivery_mode == "internal_missing_client_email"
            else (
                f"Correo al agente {recipients[0]}; {len(attachments)} adjuntos"
            )
            if delivery_mode == "agent"
            else (
                f"Correo a {client_email}; {len(attachments)} adjuntos"
            )
        )
        wa_status = {"accepted": "aceptado por Meta", "skipped": "omitido",
                     "failed": "fallido", "uncertain": "sin confirmar"}[wa["status"]]
        detail += f" · WhatsApp {wa_status}" + (f" ({wa['reason']})" if wa.get("reason") else "")
        emit("task_completed", policy=task.policy_number, detail=detail)
        return {
            "policy": task.policy_number,
            "client": task.client_name or "-",
            "status": "completed",
            "whatsapp": wa,
            "outcome": MANUAL if delivery_mode == "internal_missing_client_email" else SENT,
            "detail": detail,
        }, False
    except SmtpDeliveryUncertainError as exc:
        detail = f"ENTREGA INCIERTA: {exc}"
        delivery_steps.append(
            step(
                "send_renewal_email",
                "delivery_uncertain",
                started_at=datetime.utcnow(),
                error_message=detail,
            )
        )
        data["steps"] = [*(data.get("steps") or []), *delivery_steps]
        persist_result(
            run_id,
            task.id,
            data,
            retrieval_succeeded=True,
            delivery_succeeded=False,
            outcome=MANUAL,
            error=detail,
        )
        record_action(
            task=task,
            status="delivery_uncertain",
            output={
                "drive_folder_id": result.drive_folder_id,
                "error": detail,
                "whatsapp": {"enabled": False, "status": "skipped"},
            },
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        emit("task_uncertain", policy=task.policy_number, detail=detail)
        return {
            "policy": task.policy_number,
            "client": task.client_name or "-",
            "status": "delivery_uncertain",
            "outcome": MANUAL,
            "detail": detail,
        }, False
    except Exception as exc:
        detail = str(exc)
        delivery_steps.append(
            step(
                "renewal_delivery",
                "failed",
                started_at=datetime.utcnow(),
                error_message=detail,
            )
        )
        data["steps"] = [*(data.get("steps") or []), *delivery_steps]
        persist_result(
            run_id,
            task.id,
            data,
            retrieval_succeeded=True,
            delivery_succeeded=False,
            outcome=MANUAL if isinstance(exc, AgentContactResolutionError) else ERROR,
            renewal_status=(
                "Revision Manual Necesaria"
                if isinstance(exc, AgentContactResolutionError)
                else None
            ),
            error=detail,
        )
        record_action(
            task=task,
            status="failed",
            output={
                "drive_folder_id": result.drive_folder_id,
                "error": detail,
                "whatsapp": {"enabled": False, "status": "skipped"},
            },
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        emit("delivery_failed", policy=task.policy_number, detail=detail)
        return {
            "policy": task.policy_number,
            "client": task.client_name or "-",
            "status": "delivery_failed",
            "outcome": MANUAL if isinstance(exc, AgentContactResolutionError) else ERROR,
            "detail": detail,
        }, False


def process_one_reconciled(run_id: str, task_id: str) -> tuple[dict, bool]:
    """Check current collection evidence before downloading or sending a renewal."""
    with SessionLocal() as db:
        task = db.get(PolicyDocumentRetrievalTask, task_id)
        if task is None:
            raise RuntimeError(f"No existe la tarea {task_id}")
        db.expunge(task)
    eligible = {item.id for item in selected_tasks(task.renewal_deadline, start_date=task.renewal_deadline)}
    if task.id not in eligible:
        return {"policy": task.policy_number, "client": task.client_name or "-",
                "status": "completed", "detail": "Omitida: envío previo o revisión protegida en CRM"}, False
    check = check_metlife_gmm_collection(MetLifeGmmPortalTask(
        id=task.id, policy_number=task.policy_number, rfc=task.rfc or "",
        client_name=task.client_name, renewal_deadline=task.renewal_deadline,
        original_policy_number=task.original_policy_number,
    ), headless=False, **operator_options())
    if needs_verification(check):
        return verification_result()
    evidence = collection_result_to_dict(check)
    succeeded = check.status == "completed" and check.paid_until is not None
    persist_collection_check(task.id, paid_until=check.paid_until or COLLECTION_FAILURE_DATE,
                             succeeded=succeeded, error=check.error_message)
    if succeeded and check.paid_until > task.renewal_deadline:
        with SessionLocal() as db:
            run = db.get(PolicyDocumentRetrievalRun, run_id)
            persist_adapter_steps(db, run_id, task.id, evidence.get("steps") or [])
            run.processed_count += 1
            run.escalated_count += 1
            save_outcome(db.get(PolicyDocumentRetrievalTask, task.id), MANUAL, local_now().date())
            db.add(AgentAction(agent_name="renewal_agent", action_type="renewal_reconciliation",
                status="completed", input_payload={"task_id": task.id, "policy_number": task.policy_number},
                output_payload=evidence))
            db.commit()
        return {"policy": task.policy_number, "client": task.client_name or "-", "status": "completed",
                "outcome": MANUAL, "detail": f"Cobranza verificada hasta {check.paid_until}; sin envío. Revisar vigencia contractual."}, False
    if not succeeded and (is_portal_failure(evidence) or any(
        marker in str(check.error_message or "").lower() for marker in ("mfa_required", "operator_action_required")
    )):
        outcome = search_outcome(evidence)
        if outcome == MANUAL:
            persist_manual_review(task.id, check.error_message)
        persist_result(run_id, task.id, evidence, retrieval_succeeded=False,
                       delivery_succeeded=False, error=check.error_message, outcome=outcome)
        return {"policy": task.policy_number, "client": task.client_name or "-", "status": "failed" if outcome == ERROR else outcome,
                "outcome": outcome, "detail": check.error_message or "Cobranza no disponible"}, outcome == ERROR
    return process_one(run_id, task_id, prechecked_collection=check)


def process_one_subprocess(run_id: str, task_id: str) -> tuple[dict, bool]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--pause-on-mfa",
        "--process-task-run-id",
        run_id,
        "--process-task-id",
        task_id,
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=str(REPOSITORY_ROOT),
            text=True,
            capture_output=True,
            check=False,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        # A durable SMTP intent prevents duplicate mail if the worker died
        # after transmission. Keep the task for explicit reconciliation.
        return {"policy": task_id, "client": "-", "status": "failed",
                "detail": "operator_action_required: tarea excedió 600 segundos; revisar antes de reintentar"}, True
    result_payload = None
    for line in completed.stdout.splitlines():
        print(line, flush=True)
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if payload.get("event") == "process_task_result":
            result_payload = payload
    for line in completed.stderr.splitlines():
        print(line, file=sys.stderr, flush=True)
    if result_payload is None:
        detail = completed.stderr.strip() or completed.stdout.strip() or (
            f"Subproceso terminó con código {completed.returncode}"
        )
        item = {
            "policy": task_id,
            "client": "-",
            "status": "failed",
            "detail": detail,
        }
        portal_failure = True
    else:
        item = result_payload["item"]
        portal_failure = bool(result_payload["portal_failure"])
    return item, portal_failure


PAUSE_ON_MFA = False
MFA_RECIPIENTS = ("pamela.alfaro@taiico.com", "alberto.alfaro@taiico.com")


def notify_verification(recipient, *, legacy=False):
    send_email_smtp(
        subject="Renovaciones MetLife GMM en pausa · Verificación requerida",
        body=(
            "MetLife pidió verificar la sesión. El lote está en pausa.\n\n"
            "En la computadora del agente, abre la ventana de MetLife en Chrome. "
            "Completa la verificación allí con un método autorizado por MetLife. "
            "Si solo aparece el correo de Pamela, se necesita su intervención. "
            "Si el código venció, solicita otro desde el portal. "
            "No respondas a este correo con el código.\n\n"
            "Deja abierta la ventana al terminar. "
            + ("Esta ejecución anterior espera hasta tres minutos. Si se detiene, revisa el lote."
               if legacy else "El agente continuará desde la póliza pendiente sin reiniciar el lote.")
        ),
        recipients=[recipient], cc_recipients=[], settings=renewal_smtp_settings(),
        respect_agent_preferences=False,
    )


def notify_running_worker():
    for recipient in MFA_RECIPIENTS:
        try:
            notify_verification(recipient, legacy=True)
        except Exception as exc:
            emit("mfa_notice_failed", error=type(exc).__name__)


def operator_options():
    # A parent already running an earlier version still enforces a 600 s task timeout.
    return {} if PAUSE_ON_MFA else {"operator_wait_seconds": 180, "on_verification": notify_running_worker}


def needs_verification(result):
    return PAUSE_ON_MFA and "mfa_required" in str(result.error_message or "").lower()


def verification_result():
    return {"status": "waiting_for_operator", "detail": "MFA_REQUIRED"}, False


def verified_session():
    """Check the persistent browser only. Do not initiate another login or request a code."""
    from playwright.sync_api import sync_playwright
    if not chrome_server_ready():
        return False
    with chrome_operation_lock(stable_chrome_profile_dir()), sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(chrome_cdp_url(), timeout=5000)
        for page in browser.contexts[0].pages:
            if not page.url.startswith("https://agentes.metlife.mx/"):
                continue
            if page.locator("#searchName").is_visible():
                return True
            body = page.locator("body").inner_text(timeout=2000)
            if "Mi perfil" in body or "Clientes Beta" in body:
                page.goto(METLIFE_CLIENTES_BETA_URL, wait_until="domcontentloaded", timeout=30000)
                page.locator("#searchName").wait_for(state="visible", timeout=15000)
                return True
    return False


def mark_verification(run_id, paused):
    with SessionLocal() as db:
        batch = db.get(PolicyDocumentRetrievalRun, run_id)
        if not batch or batch.completed_at is not None:
            raise RuntimeError("El lote de renovaciones ya no está activo")
        batch.status = "waiting_for_operator" if paused else "started"
        db.commit()


def wait_for_verification(checkpoint):
    path = state_path()
    def save():
        write_state(path, checkpoint)

    save()
    mark_verification(checkpoint["run_id"], True)
    emit("batch_paused_mfa", run_id=checkpoint["run_id"])
    retry_at = 0
    while True:
        if time.monotonic() >= retry_at:
            for recipient in MFA_RECIPIENTS:
                if recipient in checkpoint["notified"]:
                    continue
                try:
                    notify_verification(recipient)
                except Exception as exc:
                    emit("mfa_notice_failed", error=type(exc).__name__)
                else:
                    checkpoint["notified"].append(recipient)
                    save()
            retry_at = time.monotonic() + 300
        try:
            if verified_session():
                break
        except Exception as exc:
            emit("mfa_session_unavailable", error=type(exc).__name__)
        time.sleep(10)
    mark_verification(checkpoint["run_id"], False)
    write_state(path, {k: checkpoint[k] for k in ("last_started_date", "last_started_at", "run_id")}
                | {"status": "running", "whatsapp_enabled": WHATSAPP_ENABLED})
    session_event("access_confirmed_after_mfa")
    emit("batch_resumed_mfa", run_id=checkpoint["run_id"])


def execute_batch(
    now: datetime,
    *,
    limit: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    effective_start = start_date or now.date()
    cutoff = end_date or renewal_cutoff(now)
    if effective_start > cutoff:
        raise ValueError("La fecha inicial no puede ser posterior a la final")
    refresh_renewal_queue(now, cutoff, start_date=effective_start)
    tasks = selected_tasks(
        cutoff,
        process_date=now.date(),
        start_date=start_date,
    )
    if limit is not None:
        tasks = tasks[:limit]
    run_id = create_run(tasks, cutoff)
    send_internal_renewal_email(
        subject=f"Inicio renovaciones MetLife GMM - {now.date().isoformat()}",
        body=summary_body(
            "Inicia el proceso diario de renovaciones MetLife GMM.",
            tasks,
            now.date(),
        ),
    )
    emit(
        "batch_started",
        run_id=run_id,
        selected=len(tasks),
        cutoff_date=cutoff.isoformat(),
        whatsapp_enabled=WHATSAPP_ENABLED,
    )

    return process_queue(run_id, [task.id for task in tasks], [], now.date())


def process_queue(run_id, remaining, results, process_date, consecutive_portal_failures=0):
    aborted = False
    for index, task_id in enumerate(remaining):
        while True:
            item, portal_failure = process_one_subprocess(run_id, task_id)
            if item.get("status") != "waiting_for_operator":
                break
            state = read_state(state_path())
            checkpoint = {
                "status": "waiting_for_operator", "run_id": run_id,
                "last_started_date": state.get("last_started_date", process_date.isoformat()),
                "last_started_at": state.get("last_started_at", local_now().isoformat()),
                "process_date": process_date.isoformat(), "paused_at": local_now().isoformat(),
                "remaining": remaining[index:], "results": results, "notified": [],
                "consecutive_failures": consecutive_portal_failures,
                "whatsapp_enabled": WHATSAPP_ENABLED,
            }
            wait_for_verification(checkpoint)
        results.append(item)
        consecutive_portal_failures = (
            consecutive_portal_failures + 1 if portal_failure else 0
        )
        detail_lower = item.get("detail", "").lower()
        if item["status"] == "failed" and (
            "mfa_required" in detail_lower
            or "operator_action_required" in detail_lower
        ):
            aborted = True
            emit("batch_aborted", reason=item["detail"])
            break
        if (
            consecutive_portal_failures
            >= max_consecutive_portal_failures()
        ):
            aborted = True
            emit(
                "batch_aborted",
                reason=(
                    "El portal de MetLife falló de forma consecutiva; "
                    "se abortó para evitar intentos innecesarios"
                ),
            )
            break

    return finish_run(
        run_id,
        results,
        aborted=aborted,
        process_date=process_date,
    )


def run(
    *,
    force: bool = False,
    dry_run: bool = False,
    limit: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> int:
    if limit is not None and limit < 1:
        raise ValueError("El límite debe ser mayor a cero")
    if (start_date is None) != (end_date is None):
        raise ValueError(
            "Las fechas inicial y final deben proporcionarse juntas"
        )
    if start_date is not None and start_date > end_date:
        raise ValueError("La fecha inicial no puede ser posterior a la final")
    now = local_now()
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = read_state(path)
        # An explicit range is an extraordinary execution request and does not
        # depend on the daily schedule (equivalent to --force for eligibility).
        paused = state.get("status") == "waiting_for_operator"
        due = (
            paused or force
            or start_date is not None
            or should_run(now, state.get("last_started_date"))
        )
        if dry_run:
            cutoff = end_date or renewal_cutoff(now)
            effective_start = start_date or now.date()
            tasks = selected_tasks(
                cutoff,
                process_date=now.date(),
                start_date=start_date,
            )
            if limit is not None:
                tasks = tasks[:limit]
            print(
                json.dumps(
                    {
                        "due": due,
                        "now": now.isoformat(),
                        "scheduled_hour": scheduled_hour(),
                        "timezone": str(now.tzinfo),
                        "last_started_date": state.get("last_started_date"),
                        "window_start": effective_start.isoformat(),
                        "cutoff_date": cutoff.isoformat(),
                        "selected_count": len(tasks),
                        "recipients": internal_recipients(),
                        "whatsapp_enabled": WHATSAPP_ENABLED,
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if not due:
            return 0

        started_state = {
            "last_started_date": now.date().isoformat(),
            "last_started_at": now.isoformat(),
            "status": "running",
            "whatsapp_enabled": WHATSAPP_ENABLED,
        }
        try:
            if paused:
                started_state.update(last_started_date=state["last_started_date"],
                                     last_started_at=state["last_started_at"])
                wait_for_verification(state)
                result = process_queue(state["run_id"], state["remaining"], state["results"],
                                       date.fromisoformat(state["process_date"]), state["consecutive_failures"])
            else:
                write_state(path, started_state)
                result = execute_batch(now, limit=limit, start_date=start_date, end_date=end_date)
        except Exception as exc:
            if read_state(path).get("status") == "waiting_for_operator":
                raise
            failed_state = {
                **started_state,
                "status": "failed",
                "failed_at": local_now().isoformat(),
                "error": str(exc),
            }
            write_state(path, failed_state)
            try:
                send_email_smtp(
                    subject=(
                        "ALERTA: Falló el proceso diario de renovaciones "
                        f"{now.date().isoformat()}"
                    ),
                    body=(
                        "Equipo,\n\n"
                        "El proceso diario de renovaciones falló y no se "
                        "reintentará automáticamente hoy para evitar duplicados.\n\n"
                        f"Detalle: {exc}\n\n"
                        "Revisar los comprobantes de envío antes de reintentar.\n\n"
                        "Saludos,\nTAIICO OS"
                    ),
                    recipients=internal_recipients(),
                    cc_recipients=[],
                )
            except Exception as alert_error:
                emit(
                    "alert_failed",
                    original_error=str(exc),
                    alert_error=str(alert_error),
                )
            raise

        write_state(
            path,
            {
                **started_state,
                "status": result["status"],
                "completed_at": local_now().isoformat(),
                "run_id": result["run_id"],
                "selected": result["selected"],
                "succeeded": result["succeeded"],
                "failed": result["failed"],
                "outcome_counts": result.get("outcome_counts", {}),
                "whatsapp_counts": result.get("whatsapp_counts", {}),
                "aborted": result["aborted"],
            },
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument("--end-date", type=date.fromisoformat)
    parser.add_argument("--pause-on-mfa", action="store_true")
    parser.add_argument("--process-task-run-id")
    parser.add_argument("--process-task-id")
    arguments = parser.parse_args()
    if arguments.process_task_run_id and arguments.process_task_id:
        global PAUSE_ON_MFA
        PAUSE_ON_MFA = arguments.pause_on_mfa
        item, portal_failure = process_one_reconciled(
            arguments.process_task_run_id,
            arguments.process_task_id,
        )
        emit("process_task_result", item=item, portal_failure=portal_failure)
        return 0 if item.get("status") == "completed" else 1
    return run(
        force=arguments.force,
        dry_run=arguments.dry_run,
        limit=arguments.limit,
        start_date=arguments.start_date,
        end_date=arguments.end_date,
    )


if __name__ == "__main__":
    raise SystemExit(main())

"""Agent outcomes are independent of the insurer's commercial status."""
import re
from datetime import date, timedelta

SENT = "sent"
PENDING = "pending_documents"
MISSING = "policy_not_found"
MANUAL = "manual_review"
ERROR = "technical_error"

LABELS = {
    SENT: "Renovación enviada",
    PENDING: "Documentación pendiente de publicación",
    MISSING: "Póliza no localizada",
    MANUAL: "Revisión manual necesaria",
    ERROR: "Error técnico",
}
EMPTY_MESSAGE = "No hay documentos disponibles para mostrar"


def search_outcome(data):
    """Only classify conclusive searches. Never infer publication from a timeout."""
    failures = [step for step in data.get("steps", []) if step.get("status") == "failed"]
    messages = [str(step.get("error_message") or "").lower() for step in failures]
    if not messages:
        messages = [str(data.get("error_message") or "").lower()]
    counts = [re.findall(r"found (\d+) matches|produjo (\d+) coincidencias exactas", msg) for msg in messages]
    if any(int(a or b) > 1 for group in counts for a, b in group):
        return MANUAL
    if all(counts) and all(int(a or b) == 0 for group in counts for a, b in group):
        return MISSING
    return ERROR


def save_outcome(task, code, today):
    payload = dict(task.normalized_payload or {})
    outcome = {"code": code, "label": LABELS[code], "date": today.isoformat()}
    if code == PENDING:
        outcome["retry_on"] = (today + timedelta(days=1)).isoformat()
    payload["renewal_outcome"] = outcome
    task.normalized_payload = payload


def due_for_retry(task, today: date):
    outcome = (getattr(task, "normalized_payload", None) or {}).get("renewal_outcome") or {}
    return outcome.get("code") != PENDING or (outcome.get("retry_on") or "") <= today.isoformat()

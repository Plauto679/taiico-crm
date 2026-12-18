"""Avisos de renovaciones MetLife GMM por la línea general de TAIICO."""
import hashlib
import os
import re
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy.exc import IntegrityError

from database import AgentAction, Client, ClientContact, Policy, SessionLocal
from services.whatsapp_channel import enabled

TEMPLATE = "taiico_renovacion_metlife_gmm"
LANGUAGE = "es_MX"
BODY = ("TAIICO Life Advisors envió por correo electrónico la renovación de MetLife GMM "
        "de la póliza con terminación {{1}}. Revisa tu bandeja de entrada. "
        "Si no recibiste el correo, responde a este mensaje.")
SUBMISSION = {
    "name": TEMPLATE, "language": LANGUAGE, "category": "UTILITY",
    "components": [{"type": "BODY", "text": BODY, "example": {"body_text": [["1234"]]}}],
}


def meta():
    version = os.getenv("WHATSAPP_API_VERSION", "")
    account = os.getenv("WHATSAPP_CONTACT_WABA_ID", "")
    line = os.getenv("WHATSAPP_CONTACT_PHONE_ID", "")
    token = os.getenv("WHATSAPP_CONTACT_ACCESS_TOKEN", "").strip()
    if not (re.fullmatch(r"v\d+\.\d+", version) and account.isdigit() and line.isdigit() and token):
        raise ValueError("Línea de WhatsApp incompleta")
    return f"https://graph.facebook.com/{version}", account, line, {"Authorization": f"Bearer {token}"}


def template_status():
    base, account, _, headers = meta()
    response = httpx.get(f"{base}/{account}/message_templates", headers=headers,
                         params={"name": TEMPLATE, "fields": "name,language,status,category,components"}, timeout=10)
    response.raise_for_status()
    for row in response.json()["data"]:
        if row["name"] == TEMPLATE and row["language"] == LANGUAGE:
            parts = row["components"]
            if len(parts) != 1 or parts[0].get("type") != "BODY" or parts[0].get("text") != BODY:
                return "MISMATCH"
            if row["category"] != "UTILITY":
                return "CATEGORY_CHANGED"
            return row["status"]
    return "ABSENT"


# Independent of the legacy sandbox and of unrelated CRM outbound channels.
def active():
    return enabled("WHATSAPP_RENEWALS_ENABLED") and enabled("WHATSAPP_CONTACT_ENABLED")


def number(value):
    text = str(value or "").strip()
    if not re.fullmatch(r"\+?[0-9 ()-]+", text):
        return ""
    digits = re.sub(r"\D", "", text)
    if len(digits) == 10:
        return "52" + digits
    if re.fullmatch(r"521\d{10}", digits):
        return "52" + digits[3:]
    if digits.startswith("52") and len(digits) != 12:
        return ""
    return digits if re.fullmatch(r"[1-9]\d{10,14}", digits) else ""


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def client_consent(client):
    data = (client.metadata_json or {}).get("renewal_whatsapp") or {}
    current = number(client.phone)
    return bool(current and data.get("authorized") is True and
                data.get("phone_hash") == fingerprint(current) and data.get("client_id") == client.id)


def set_consent(client, allowed, username):
    current = number(client.phone)
    if allowed and not current:
        raise ValueError("Registra un teléfono válido antes de autorizar WhatsApp.")
    client.metadata_json = {**(client.metadata_json or {}), "renewal_whatsapp": {
        "client_id": client.id, "authorized": allowed, "phone_hash": fingerprint(current),
        "recorded_by": username, "recorded_at": datetime.now(timezone.utc).isoformat(),
    }}


def resolve_number(task, mode, agent_code, mail):
    from services.agentes import load_agents_directory, _directory_matches
    from services.agent_communications import blocked_emails
    from services.renewal_agent_api import TAIICO_AGENT_CODES
    mail = mail.strip().casefold()
    if not mail or mail in blocked_emails() or not agent_code:
        return ""
    if mode == "agent" and agent_code not in TAIICO_AGENT_CODES:
        rows = load_agents_directory()["agents"]
        matches = _directory_matches(rows, "METLIFE", agent_code)
        if len(matches) != 1:
            return ""
        agent = matches[0]
        if not agent.get("whatsapp_habilitado") or (agent.get("correo_personal") or "").strip().casefold() != mail:
            return ""
        dest = number(agent.get("telefono_particular"))
        if dest and sum(number(row.get("telefono_particular")) == dest for row in rows) == 1:
            return dest
    elif mode == "client" and agent_code in TAIICO_AGENT_CODES:
        with SessionLocal() as db:
            client = db.query(Client).join(Policy, Policy.client_id == Client.id).filter(
                Policy.policy_number == task.policy_number, Policy.insurer_id == "metlife",
                Policy.product_id == "prod_met_gmm").one_or_none()
            if (not client or client.status != "active" or not client_consent(client)
                    or (client.email or "").strip().casefold() != mail):
                return ""
            dest = number(client.phone)
            if any(number(tel) == dest for tel, in db.query(Client.phone).filter(Client.id != client.id)):
                return ""
            if any(dest in (number(tel), number(wa)) for tel, wa in db.query(
                    ClientContact.phone, ClientContact.whatsapp).filter(ClientContact.client_id != client.id)):
                return ""
            return dest
    return ""


def action_id(scope, value):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "taiico/renewal-wa/" + scope + "/" + value))


def opt_out(db, msg):
    if msg.get("type") != "text" or str((msg.get("text") or {}).get("body", "")).strip().casefold() not in {
            "baja", "stop", "baja renovaciones", "cancelar renovaciones"}:
        return
    dest = number(msg.get("from"))
    if dest:
        db.merge(AgentAction(id=action_id("stop", dest), agent_name="renewal_agent",
                             action_type="renewal_whatsapp_stop", status="blocked"))
        db.commit()


def receipt(db, info):
    mid = info.get("id")
    state = info.get("status")
    if not mid or state not in {"sent", "delivered", "read", "failed"}:
        return False
    row = db.get(AgentAction, action_id("receipt", mid))
    if not row or row.action_type != "renewal_whatsapp_receipt":
        return False
    if (row.input_payload or {}).get("phone_hash") != fingerprint(number(info.get("recipient_id"))):
        return False
    order = ["accepted", "sent", "failed", "delivered", "read"]
    if row.status in order and order.index(state) > order.index(row.status):
        row.status = state
        db.commit()
    return True


def notify(task, mode, agent_code, recipients):
    """Only after SMTP success. Reserve once per policy period before contacting Meta."""
    if not active() or mode not in ("agent", "client") or len(recipients) != 1:
        return {"status": "skipped", "reason": "disabled_or_internal"}
    digits = re.sub(r"\D", "", str(task.policy_number))
    if len(digits) < 5:
        return {"status": "skipped", "reason": "invalid_policy"}
    key = action_id("send", f"{task.policy_number}/{task.renewal_deadline.isoformat()}")
    reserved = False
    try:
        with SessionLocal() as db:
            if db.get(AgentAction, key):
                return {"status": "skipped", "reason": "already_attempted"}
        dest = resolve_number(task, mode, agent_code, recipients[0])
        if not dest:
            return {"status": "skipped", "reason": "no_verified_consent"}
        approval = template_status()
        if approval != "APPROVED":
            return {"status": "skipped", "reason": "template_" + approval.lower()}
        base, _, line, headers = meta()
        context = {"task_id": task.id, "recipient_type": mode, "phone_hash": fingerprint(dest),
                   "template": TEMPLATE}
        with SessionLocal() as db:
            if db.get(AgentAction, action_id("stop", dest)):
                return {"status": "skipped", "reason": "opt_out"}
            db.add(AgentAction(id=key, agent_name="renewal_agent", action_type="renewal_whatsapp",
                               status="started", input_payload=context))
            try:
                db.commit()
            except IntegrityError:
                return {"status": "skipped", "reason": "already_attempted"}
        reserved = True
        response = httpx.post(f"{base}/{line}/messages", headers=headers, timeout=20, json={
            "messaging_product": "whatsapp", "type": "template", "to": dest,
            "template": {"name": TEMPLATE, "language": {"code": LANGUAGE},
                         "components": [{"type": "body", "parameters": [{"type": "text", "text": digits[-4:]}]}]}})
        if 400 <= response.status_code < 500:
            result = {"status": "failed", "reason": "meta_rejected", "http": response.status_code}
        else:
            response.raise_for_status()
            mid = response.json()["messages"][0]["id"]
            if not isinstance(mid, str) or not mid:
                raise ValueError("Missing message id")
            result = {"status": "accepted", "message_id": mid}
        with SessionLocal() as db:
            claim = db.get(AgentAction, key)
            claim.status = result["status"]
            claim.output_payload = result
            if result["status"] == "accepted":
                db.add(AgentAction(id=action_id("receipt", mid), agent_name="renewal_agent",
                                   action_type="renewal_whatsapp_receipt", status="accepted", input_payload=context))
            db.commit()
        return result
    except Exception as exc:
        # The email has already gone out. Never let a channel failure repeat it.
        return {"status": "uncertain" if reserved else "failed", "reason": type(exc).__name__}

"""Read digital Mexican bank statements. Unknown layouts fail reconciliation."""
import calendar
import hashlib
import re
from datetime import date
from decimal import Decimal

import pypdfium2 as pdfium

from services.pdfium_lock import pdfium_lock

MONTHS = "ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split()
MONEY = r"-?[\d,]+\.\d{2}"
UNSUPPORTED = "Formato PDF no reconocido. Usa el PDF digital de BBVA Maestra Pyme o Banorte Enlace Negocios Básica."


class StatementError(ValueError):
    """A validation message safe to display in the upload form."""


def _amount(value):
    return Decimal(value.replace(",", ""))


def _match(pattern, text):
    found = re.search(pattern, text, re.I)
    if not found:
        raise StatementError(UNSUPPORTED)
    return found


def _extract(content):
    pages = []
    try:
        with pdfium_lock, pdfium.PdfDocument(content) as doc:
            if not 1 <= len(doc) <= 100:
                raise StatementError("El estado debe tener entre 1 y 100 páginas.")
            for page in doc:
                try:
                    text = page.get_textpage()
                    try:
                        raw = text.get_text_range()
                        if len(raw) > 60000 or abs(page.get_width() - 612) > 2:
                            raise StatementError(UNSUPPORTED)
                        lines = []
                        for line in re.finditer(r"[^\r\n]+", raw):
                            # Right edges in PDF points identify each numeric column.
                            amounts = [(m.start(), text.get_charbox(line.start() + m.end() - 1)[2], _amount(m[0]))
                                       for m in re.finditer(MONEY, line[0])]
                            lines.append((line[0], amounts))
                        pages.append(lines)
                    finally:
                        text.close()
                finally:
                    page.close()
    except StatementError:
        raise
    except Exception as exc:
        raise StatementError("No se pudo leer el PDF. Verifica que esté completo y sin contraseña.") from exc
    return pages


def _summary(header, bbva):
    period = _match(r"Periodo DEL 01/(\w+)/(\d{4}) AL (\d{2})/\1/\2", header)
    token, year, day = period.groups()
    month = int(token) if token.isdigit() else MONTHS.index(token.upper()[:3]) + 1
    end = date(int(year), month, int(day))
    if end.day != calendar.monthrange(end.year, month)[1]:
        raise StatementError("Se requiere un estado de cuenta mensual completo.")
    if bbva:
        _match("MAESTRA PYME BBVA", header)
        _match("MONEDA NACIONAL", header)
        account = _match(r"No\. de Cuenta (\d{10})\b", header)[1]
        clabe = _match(r"Cuenta CLABE (\d{18})\b", header)[1]
        opening, closing = [_amount(_match(fr"Saldo de Operación {label} ({MONEY})", header)[1])
                            for label in ("Inicial", "Final")]
        deposits = _match(fr"Depósitos / Abonos \(\+\) (\d+) ({MONEY})", header)
        charges = _match(fr"Retiros / Cargos \(-\) (\d+) ({MONEY})", header)
        return (end, account, clabe, opening, closing, _amount(deposits[2]), _amount(charges[2]),
                (int(deposits[1]), int(charges[1])))
    _match("Moneda PESOS", header)
    info = _match(fr"ENLACE NEGOCIOS BASICA (\d{{10}}) (072 \d{{3}} \d{{11}} \d) \$({MONEY}) \$({MONEY})", header)
    def total(label):
        return _amount(_match(fr"{label} \$\s*({MONEY})", header)[1])
    credits = total("Total de depósitos") + total("Intereses Netos Ganados")
    debits = (total("Total de retiros") + total("Total de comisiones Cobradas / Pagadas")
              + total(r"IVA sobre comisiones \(16%\)") + total("Intereses Cobrados / Pagados"))
    return end, info[1], info[2].replace(" ", ""), _amount(info[3]), _amount(info[4]), credits, debits, None


def _movements(pages, bbva, end):
    columns = (408, 469, 534, 602) if bbva else (487, 417, 559)
    pattern = r"^(\d\d)/(\w{3}) (\d\d)/(\w{3})\s+" if bbva else r"^(\d\d)-(\w{3})-(\d\d)"
    rows = []
    active = False
    for number, lines in enumerate(pages, 1):
        for raw, amounts in lines:
            line = raw.strip()
            if (bbva and line.startswith("OPER LIQ COD.")) or (not bbva and line.startswith("DETALLE DE MOVIMIENTOS (PESOS)")):
                active = True
                continue
            if not active:
                continue
            if line.startswith(("Total de Movimientos", "INVERSION ENLACE NEGOCIOS", "OTROS ▼")):
                return rows
            if line.startswith(("BBVA MEXICO, S.A.", "Información Financiera", "Línea Directa para su empresa")):
                active = False
                continue
            if not bbva and ("SALDO ANTERIOR" in line or line.startswith(("Enlace Negocios", "FECHA DESCRIPCIÓN"))):
                continue
            match = re.match(pattern, line)
            if match:
                if match[2] != MONTHS[end.month - 1] or (not bbva and match[3] != end.strftime("%y")):
                    raise StatementError("Hay movimientos fuera del periodo del estado.")
                operation = end.replace(day=int(match[1]))
                settlement = None
                if bbva:
                    month = MONTHS.index(match[4]) + 1
                    year = end.year + (end.month == 12 and month == 1) - (end.month == 1 and month == 12)
                    settlement = date(year, month, int(match[3]))
                rows.append((number, operation, settlement, [], {}))
            if not rows:
                continue
            parts, values = rows[-1][-2:]
            for offset, x, amount in amounts:
                if x < 380:
                    continue
                col = min(range(len(columns)), key=lambda i: abs(columns[i] - x))
                if abs(columns[col] - x) > 7 or col in values:
                    raise StatementError(f"Columna de importe ambigua en la página {number}.")
                values[col] = amount
                line = line[:len(raw[:offset].lstrip())].rstrip()
            detail = line[match.end():].strip() if match else line
            if detail:
                parts.append(detail)
    return rows


def parse_statement(content, company, bank):
    if bank not in ("BBVA", "BANORTE"):
        raise StatementError("Para AMEX selecciona el CSV de actividad.")
    pages = _extract(content)
    if any(re.search(r"Periodo DEL 01/", line, re.I) for page in pages[1:] for line, _ in page):
        raise StatementError("Selecciona un solo estado de cuenta por archivo.")
    bbva = bank == "BBVA"
    header = " ".join(" ".join(line for line, _ in pages[0]).split())
    end, account, clabe, balance, closing, deposits, charges, counts = _summary(header, bbva)
    period = end.strftime("%Y-%m")
    digest = hashlib.sha256(content).hexdigest()
    movements = _movements(pages, bbva, end)
    rows = []
    for index, (page, operation, settlement, parts, values) in enumerate(movements):
        debit, credit = values.get(0, Decimal(0)), values.get(1, Decimal(0))
        if not parts or (0 in values) == (1 in values) or min(debit, credit) < 0 or not (debit or credit):
            raise StatementError(f"Movimiento incompleto en la página {page}.")
        balance += credit - debit
        if (not bbva or 2 in values) and values.get(2) != balance:
            raise StatementError(f"El saldo de la página {page} no coincide con los movimientos.")
        description = " ".join(parts)
        reference = re.search(r"(?:Ref\.|REFERENCIA:)\s*(\S+)", description)
        party = re.search(r"DEL CLIENTE (.+?) DE LA CLABE", description)
        counterparty = party[1] if party else ""
        if (bbva and parts[0].startswith(("T17 SPEI", "T20 SPEI")) and len(parts) >= 5
                and re.fullmatch(r"[A-ZÑÁÉÍÓÚÜ][A-ZÑÁÉÍÓÚÜ .,&/-]+", parts[-1])):
            counterparty = parts[-1]
        identity = f"{bank}|{account}|{period}|{index}|{operation}|{credit-debit:.2f}"
        rows.append(dict(
            external_id=hashlib.sha256(identity.encode()).hexdigest()[:24], company=company, bank=bank,
            account_type="cuenta_debito", account_nature="activo", account=account, clabe=clabe, currency="MXN",
            operation_date=operation, settlement_date=settlement, original_description=description,
            reference=reference[1] if reference else "", counterparty=counterparty,
            debit=debit, credit=credit, net_amount=credit-debit, balance=balance, holder="",
            source_category="", source_subcategory="", recurring=False, tax=False, payroll=False,
            requires_invoice=False, invoice_uuid="", invoice_reconciliation_status="", review_status="",
            statement_period=period, source_filename="", source_page=page, source_hash=digest,
        ))
    if (balance != closing or sum(r["credit"] for r in rows) != deposits
            or sum(r["debit"] for r in rows) != charges
            or (counts and counts != (sum(bool(r["credit"]) for r in rows), sum(bool(r["debit"]) for r in rows)))):
        raise StatementError("Los movimientos no coinciden con los totales del banco. Verifica el PDF completo.")
    if not rows:
        raise StatementError("El estado no contiene movimientos para cargar.")
    return rows

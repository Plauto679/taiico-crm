"""Shared, explicitly allowlisted capabilities used by Plauto and future MCP."""
from dataclasses import dataclass

from fastapi import HTTPException
from pydantic import ValidationError

from services import plauto_drive
from . import operations
from .contracts import (
    CONTRACT_VERSION, CapabilityContext, Input, NoInput, SearchInput, ClientInput, BirthdayListInput,
    FinancePeriodInput, FinanceMovementsInput, FinanceFlowInput,
    DocumentSearchInput, DocumentInput, FolderInput, LegacyDocumentInput, ContactInput,
    PendingOptionsInput, CreatePendingInput,
    PolicyListInput, RenewalListInput, ReceivableListInput, PendingListInput,
    ReceivableFollowUpsInput, AddReceivableFollowUpInput,
)


@dataclass(frozen=True)
class Capability:
    name: str
    description: str
    input_model: type[Input]
    scope: str
    module: str | None = 'clientes'
    operation: bool = False
    internal_only: bool = False
    central_only: bool = False
    documents: bool = False


CATALOG = (
    Capability('get_finance_overview', 'Consulta ingresos, egresos, flujo neto y saldos registrados de Finanzas entre date_from y date_to inclusivas YYYY-MM-DD, por empresa y banco. Incluye frescura de fuentes. No representa saldo bancario en vivo; revisa warnings.', FinancePeriodInput, 'finance:read', module='finanzas'),
    Capability('list_finance_movements', 'Consulta ingresos y egresos históricos de Finanzas por fechas inclusivas YYYY-MM-DD, empresa, banco, texto y categoría. Devuelve moneda, cargos, abonos e importe neto. Sigue next_page; no infieras totales desde una página parcial.', FinanceMovementsInput, 'finance:read', module='finanzas'),
    Capability('get_finance_cash_flow', 'Consulta proyecciones activas de Flujo y presupuesto por empresa, escenario y próximos days días (7 a 730). Mantén separado el flujo proyectado del histórico real. Sigue next_page. No registra pagos ni modifica proyecciones.', FinanceFlowInput, 'finance:read', module='finanzas'),
    Capability('get_receivable_follow_ups', 'Consulta la bitácora completa de cobranza de una póliza autorizada. METLIFE requiere VIDA/GMM; SURA y AARCO_AXA requieren GENERAL. Devuelve fechas, usuarios y seguimientos registrados.', ReceivableFollowUpsInput, 'receivables:read', module='cobranza'),
    Capability('add_receivable_follow_up', 'Añade un seguimiento solicitado por el usuario a la bitácora de cobranza. No edita notas previas, no registra pagos ni envía correos o WhatsApp. Usa un UUID request_id nuevo por seguimiento y reutiliza exactamente el mismo UUID y contenido al reintentar. La fecha y el usuario se asignan en el servidor. METLIFE requiere VIDA/GMM; otras aseguradoras GENERAL.', AddReceivableFollowUpInput, 'receivables:write', module='cobranza', operation=True),
    Capability('list_policies', 'Lista pólizas del registro autorizado. Filtros opcionales null. insurer usa el ID del registro (metlife, sura, aarco, axa). Sigue next_cursor para más resultados.', PolicyListInput, 'policies:read', module='polizas'),
    Capability('list_renewals', 'Lista renovaciones por vencimiento inclusivo YYYY-MM-DD. insurer: METLIFE, SURA, AARCO_AXA. Ramo VIDA/GMM solo MetLife; ALL para otras fuentes. status compara el texto de la fuente.', RenewalListInput, 'renewals:read', module='renovaciones'),
    Capability('list_receivables', 'Consulta la base canónica MetLife VIDA/GMM por Pagado Hasta inclusivo YYYY-MM-DD. Primas NO equivalen a deuda. status es Estado de póliza en la base, no estado de recibo. No incluye otras aseguradoras.', ReceivableListInput, 'receivables:read', module='cobranza'),
    Capability('get_pending_options', 'Busca responsables administrativos por nombre o correo y tipos de solicitud de servicios para una póliza MetLife. Requiere permiso de creación.', PendingOptionsInput, 'pending:write', module='pendientes', operation=True),
    Capability('create_pending_item', 'Crea y asigna un pendiente de Servicios MetLife solicitado expresamente. Consulta get_pending_options y verifica duplicados antes del alta. Usa el correo exacto y un UUID request_id por tarea. Reutiliza el mismo UUID y contenido al reintentar. No modifica la póliza ni envía correos.', CreatePendingInput, 'pending:write', module='pendientes', operation=True),
    Capability('list_pending_items', 'Consulta pendientes autorizados: emision-servicios por Fecha Inicio, siniestros por fecha de registro, commercial por vencimiento. Periodo inclusivo YYYY-MM-DD. status compara texto de la fuente. No incluye adjuntos ni historial.', PendingListInput, 'pending:read', module='pendientes'),
    Capability('get_my_access', 'Describe tu alcance y las herramientas disponibles.', NoInput, 'profile:read', module=None),
    Capability('search_clients', 'Busca clientes autorizados por nombre, RFC o póliza y consulta su teléfono y correo registrados en Clientes del CRM. Devuelve hasta 12 coincidencias; si partial=true, pide una búsqueda más precisa. Ante homónimos pide identificar al cliente. Un teléfono o correo vacío significa que no está registrado; no lo sustituyas por contactos de TAIICO, firmas de correo ni datos inferidos. Solo lectura.', SearchInput, 'clients:read'),
    Capability('list_client_birthdays', 'Lista cumpleaños de clientes autorizados según RFC. period: today (hoy), week (semana actual de lunes a domingo) o month (mes actual completo), hora de Ciudad de México. Incluye días pasados del periodo. Sigue meta.next_cursor con el mismo periodo y límite hasta obtener null.', BirthdayListInput, 'clients:read', module='cumpleanos'),
    Capability('get_client_overview', 'Consulta el cliente y las secciones permitidas; revisa section_access antes de interpretar listas vacías.', ClientInput, 'clients:read'),
    Capability('propose_contact_update', 'Prepara un cambio solicitado; no lo ejecuta. null conserva el campo y vacío lo borra. Requiere confirmación humana en el CRM.', ContactInput, 'clients:propose', operation=True),
    Capability('search_documents', 'Busca documentos del expediente autorizado. query vacío lista documentos.', DocumentSearchInput, 'documents:read', internal_only=True, documents=True),
    Capability('read_document', 'Lee un documento localizado en el expediente autorizado.', DocumentInput, 'documents:read', internal_only=True, documents=True),
    Capability('search_legacy_folders', 'Administración central: busca carpetas antiguas; verifica la identidad.', SearchInput, 'legacy:read', internal_only=True, central_only=True),
    Capability('legacy_documents', 'Administración central: lista documentos de una carpeta antigua localizada.', FolderInput, 'legacy:read', internal_only=True, central_only=True),
    Capability('read_legacy_document', 'Administración central: lee un documento de una carpeta antigua localizada.', LegacyDocumentInput, 'legacy:read', internal_only=True, central_only=True),
)
ALIASES = {'client_overview': 'get_client_overview', 'propose_contact': 'propose_contact_update'}


def authorize(capability, context):
    profile = context.profile
    from services import mcp_demo
    if mcp_demo.is_reviewer(profile.username):
        mcp_demo.authorize(capability.name, context)
    if capability.name == 'list_client_birthdays' and (context.channel != 'mcp' or not profile.can_read('clientes')):
        raise HTTPException(403, 'Se requiere lectura de Clientes en el MCP.')
    if capability.scope == 'pending:write' and (context.channel != 'mcp' or not profile.can_read('polizas') or not context.allows_scope('policies:read')):
        raise HTTPException(403, 'Se requiere lectura de pólizas y autorización MCP.')
    if capability.internal_only and context.channel != 'plauto':
        raise HTTPException(403, 'Esta herramienta no está habilitada para conexiones externas.')
    if not context.allows_scope(capability.scope):
        raise HTTPException(403, 'La conexión no tiene el permiso delegado necesario.')
    if capability.module:
        if not profile.can_read(capability.module):
            raise HTTPException(403, 'No tienes permiso de lectura para este módulo.')
        if capability.operation and not profile.can_operate(capability.module):
            raise HTTPException(403, 'No tienes permiso para modificar este módulo.')
    if capability.central_only and not profile.is_central_admin:
        raise HTTPException(403, 'El archivo antiguo sin vincular requiere administración central.')
    if capability.documents and profile.is_agent:
        raise HTTPException(403, 'Los expedientes completos pueden incluir pólizas de otros agentes.')


def available(context):
    result = []
    for capability in CATALOG:
        try:
            authorize(capability, context)
        except HTTPException:
            continue
        result.append(capability)
    return result


def tool_schemas(context=None):
    """Plauto function schemas, generated from the same validated input contracts."""
    aliases = {canonical: legacy for legacy, canonical in ALIASES.items()}
    return [
        {'type': 'function', 'name': aliases.get(c.name, c.name),
         'description': c.description, 'strict': True,
         'parameters': {**c.input_model.model_json_schema(),
                        'required': list(c.input_model.model_fields)}}
        for c in (available(context) if context is not None else CATALOG) if c.scope != "pending:write" and c.name != "list_client_birthdays"
    ]


def execute(name, arguments, context):
    name = ALIASES.get(name, name)
    capability = next((c for c in CATALOG if c.name == name), None)
    if capability is None:
        raise HTTPException(400, 'Herramienta no admitida.')
    authorize(capability, context)
    try:
        args = capability.input_model.model_validate(arguments).model_dump()
    except ValidationError:
        # Do not echo passwords, injected context or sensitive input in errors.
        raise HTTPException(422, 'Argumentos inválidos para esta herramienta.') from None
    profile = context.profile
    if capability.scope == 'pending:write':
        from .pending import execute_pending
        return execute_pending(name, args, context)
    if name in {'get_finance_overview', 'list_finance_movements', 'get_finance_cash_flow'}:
        from .finance import execute_finance
        return execute_finance(name, args, context)
    if name in {'get_receivable_follow_ups', 'add_receivable_follow_up'}:
        from .receivable_follow_ups import execute_follow_up
        return execute_follow_up(name, args, context)
    from .queries import HANDLERS
    if name in HANDLERS:
        from services import mcp_demo
        if mcp_demo.is_reviewer(profile.username):
            return mcp_demo.query(name, args, context)
        return HANDLERS[name](args, context)
    if name == 'get_my_access':
        return {'contract_version': CONTRACT_VERSION, 'username': profile.username,
                'role': profile.role, 'promotorias': list(profile.promotorias),
                'aseguradoras': list(profile.aseguradoras),
                'module_permissions': dict(profile.module_permissions),
                'tools': [c.name for c in available(context)],
                'notice': ('DEMOSTRACIÓN: solo datos ficticios, sin acceso a cartera real.'
                           if profile.username == 'openai-review@demo.taiico.invalid'
                           else 'El acceso a cada registro se verifica en cada operación.')}
    if name == 'search_clients':
        return operations.search_clients(args['query'][:180], profile)
    if name == 'get_client_overview':
        return operations.client_overview(args['client_id'], profile, context=context)
    if name == 'propose_contact_update':
        return operations.propose_contact(profile=profile, **args)
    if name == 'search_legacy_folders':
        return plauto_drive.search_legacy_folders(args['query'][:180])
    if name == 'legacy_documents':
        return plauto_drive.legacy_documents(args['folder_id'])
    if name == 'read_legacy_document':
        return plauto_drive.read_legacy_document(args['folder_id'], args['file_id'])
    with operations.SessionLocal() as db:
        client = operations._client(db, args['client_id'], profile)
        if name == 'search_documents':
            return plauto_drive.search_documents(client, args['query'][:180])
        if name == 'read_document':
            return plauto_drive.read_document(client, args['file_id'])
    raise HTTPException(400, 'Herramienta no admitida.')

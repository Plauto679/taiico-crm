"""Version 1 capability inputs and server-owned authorization context."""
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.auth import AccessProfile

CONTRACT_VERSION = '1.0'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class NoInput(Input):
    pass


class SearchInput(Input):
    query: str = Field(max_length=4000)


class BirthdayListInput(Input):
    period: Literal['today', 'week', 'month']
    limit: int = Field(default=100, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=2048)


class ClientInput(Input):
    client_id: str = Field(min_length=1, max_length=256)


class DocumentSearchInput(ClientInput):
    query: str = Field(max_length=4000)


class DocumentInput(ClientInput):
    file_id: str = Field(min_length=1, max_length=256)


class FolderInput(Input):
    folder_id: str = Field(min_length=1, max_length=256)


class LegacyDocumentInput(FolderInput):
    file_id: str = Field(min_length=1, max_length=256)


class ContactInput(ClientInput):
    # Required nullable fields: null preserves the value; empty string clears it.
    correo: str | None = Field(max_length=254)
    telefono: str | None = Field(max_length=40)


@dataclass(frozen=True)
class CapabilityContext:
    """Built by a trusted adapter after authentication, never from tool arguments.

    MCP adapters must resolve a fresh profile and verified delegated scopes for
    each request. This context is not itself an authenticator or token verifier.
    """
    profile: AccessProfile
    channel: Literal['plauto', 'mcp'] = 'plauto'
    scopes: frozenset[str] = field(default_factory=frozenset)
    cursor_key: bytes | None = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if self.channel not in {'plauto', 'mcp'}:
            raise ValueError('Unknown capability channel')

    def allows_scope(self, scope: str) -> bool:
        return self.channel == 'plauto' or scope in self.scopes


class PageInput(Input):
    limit: int = Field(default=25, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=2048)
    status: str | None = Field(default=None, min_length=1, max_length=100)
    policy_number: str | None = Field(default=None, min_length=1, max_length=100)


class PolicyListInput(PageInput):
    client_id: str | None = Field(default=None, min_length=1, max_length=256)
    insurer: str | None = Field(default=None, min_length=1, max_length=50)
    status: Literal['in_force', 'lapsed', 'cancelled', 'renewed'] | None = None


class PeriodInput(PageInput):
    date_from: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    date_to: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')

    @model_validator(mode='after')
    def valid_period(self):
        start, end = date.fromisoformat(self.date_from), date.fromisoformat(self.date_to)
        if start > end:
            raise ValueError('El inicio debe ser anterior al fin.')
        return self


class RenewalListInput(PeriodInput):
    insurer: Literal['METLIFE', 'SURA', 'AARCO_AXA']
    branch: Literal['ALL', 'VIDA', 'GMM'] = 'ALL'


class ReceivableListInput(PeriodInput):
    insurer: Literal['METLIFE'] = 'METLIFE'
    branch: Literal['VIDA', 'GMM']


class PendingListInput(PeriodInput):
    source: Literal['emision-servicios', 'siniestros', 'commercial']


class ReceivableFollowUpsInput(Input):
    insurer: Literal['METLIFE', 'SURA', 'AARCO_AXA']
    branch: Literal['VIDA', 'GMM', 'GENERAL']
    policy_number: str = Field(min_length=1, max_length=255)

    @model_validator(mode='after')
    def valid_context(self):
        self.policy_number = self.policy_number.strip()
        if not self.policy_number or (self.insurer == 'METLIFE') != (self.branch in ('VIDA', 'GMM')):
            raise ValueError('Aseguradora, ramo o póliza inválidos.')
        return self


class AddReceivableFollowUpInput(ReceivableFollowUpsInput):
    request_id: str = Field(pattern=r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$', description='UUID único por seguimiento. Reutilizar el mismo UUID y contenido en reintentos.')
    channel: Literal['Correo electrónico', 'WhatsApp', 'Llamada', 'Otro']
    outcome: Literal['Contacto realizado', 'Sin respuesta', 'Aviso de cancelación', 'Promesa de pago', 'Nota interna']
    comment: str = Field(min_length=1, max_length=5000)

    @model_validator(mode='after')
    def nonempty_comment(self):
        self.comment = self.comment.strip()
        self.request_id = self.request_id.lower()
        if not self.comment:
            raise ValueError('Escribe el seguimiento.')
        return self


class FinancePeriodInput(Input):
    company: Literal['CONSOLIDADO', 'TLA', 'TS'] = 'CONSOLIDADO'
    bank: Literal['', 'AMEX', 'BBVA', 'BANORTE'] = ''
    date_from: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    date_to: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')

    @model_validator(mode='after')
    def valid_dates(self):
        if date.fromisoformat(self.date_from) > date.fromisoformat(self.date_to):
            raise ValueError('Periodo inválido.')
        return self


class FinanceMovementsInput(FinancePeriodInput):
    search: str = Field(default='', max_length=200)
    category: str = Field(default='', max_length=200)
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=50, ge=1, le=100)


class FinanceFlowInput(Input):
    company: Literal['CONSOLIDADO', 'TLA', 'TS'] = 'CONSOLIDADO'
    scenario: str = Field(default='base', min_length=1, max_length=50)
    days: int = Field(default=90, ge=7, le=730)
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=50, ge=1, le=100)


class PendingOptionsInput(Input):
    policy_number: str = Field(pattern=r'^[0-9A-Za-z][0-9A-Za-z./_-]{0,99}$')
    responsible_query: str = Field(min_length=2, max_length=254, pattern=r'\S{2}')


class CreatePendingInput(Input):
    policy_number: str = Field(pattern=r'^[0-9A-Za-z][0-9A-Za-z./_-]{0,99}$')
    responsible_email: str = Field(min_length=3, max_length=254)
    request_type: str = Field(min_length=1, max_length=150)
    request_id: str = Field(pattern=r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')

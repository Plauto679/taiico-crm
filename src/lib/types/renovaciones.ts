export interface RenovacionGMM {
    NPOLIZA: string;
    POLORIG: string;
    CONTRATANTE: string;
    RFC?: string;
    FFINVIG: string; // Date YYYY-MM-DD
    'PRIMA.1': number;
    IVA: number;
    NOMBREL: string; // Asegurado
    DEDUCIBLE: number;
    PAGADOHASTA: string | null; // Portal date YYYY-MM-DD
    PAGADO_HASTA_BASE?: string | null;
    ULTIMA_CONSULTA_PORTAL?: string | null;
    RESULTADO_AGENTE?: string | null;
    REINTENTO_AGENTE?: string | null;
    COASEGURO?: number; // Optional as it wasn't strictly in the display list but is useful
    AGENTE: string;
    NOMBRE: string;
    PROMOTORIA: string;
    PROMOTORIA_KC?: string;
    ESTATUS_DE_RENOVACION?: string;
    EXPEDIENTE?: string;
    Email?: string;
}

export interface RenovacionVida {
    POLIZA_ACTUAL: string;
    CONTRATANTE: string;
    RFC?: string;
    INI_VIG: string; // Date YYYY-MM-DD
    FIN_VIG: string; // Date YYYY-MM-DD
    FORMA_PAGO: string;
    CONDUCTO_COBRO: string;
    AGENTE: string;
    NOMBRE: string;
    PROMOTORIA: string;
    PROMOTORIA_KC?: string;
    PRIMA_ANUAL: number;
    PRIMA_MODAL: number;
    PAGADO_HASTA: string; // Date YYYY-MM-DD
    ESTATUS_DE_RENOVACION?: string;
    EXPEDIENTE?: string;
    Email?: string;
}

export interface RenovacionSura {
    POLIZA: string;
    NOMBRE: string;
    'INICIO VIGENCIA': string; // Date YYYY-MM-DD
    'FIN VIGENCIA': string; // Date YYYY-MM-DD
    RAMO: string;
    PRIMA: number;
    PERIODICIDAD_PAGO: string;
    PROSPECTADOR: string;
    ESTATUS_DE_RENOVACION: string;
    EXPEDIENTE?: string;
    Email?: string;
}

export interface RenovacionAarco {
    POLIZA: string;
    ASEGURADORA: string;
    PROMOTORIA: string;
    AGENTE: string;
    PROSPECTADOR: string;
    RAMO: string;
    PRODUCTO: string;
    CONTRATANTE: string;
    ASEGURADO: string;
    'INICIO VIGENCIA': string; // Date YYYY-MM-DD
    'FIN VIGENCIA': string; // Date YYYY-MM-DD
    'PRIMA NETA ANUAL': number;
    ESTATUS_DE_RENOVACION: string; // Mapped from ESTATUS in backend
    EXPEDIENTE?: string;
    Email?: string;
}

export interface RenovacionPromotoriaSura {
    'PÓLIZA': string;
    OFICINA: string;
    RAMO: string;
    'INICIO VIGENCIA': string; // Date YYYY-MM-DD
    'FIN VIGENCIA': string; // Date YYYY-MM-DD
    CONTRATANTE: string;
    'PRIMA ANUALIZADA': number;
    AGENTE: string;
    'NOMBRE RAMO': string;
    PROCEDENCIA: string;
    'Poliza anterior': string;
    'Llave Póliza': string;
    ESTATUS_DE_RENOVACION: string;
    EXPEDIENTE?: string;
    Email?: string;
    PROMOTOR?: string;
}

// Union type for cases where we might handle them generically, though usually we won't
export type RenewalItem = RenovacionGMM | RenovacionVida | RenovacionSura | RenovacionAarco | RenovacionPromotoriaSura;

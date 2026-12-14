import type { CollectionDates } from '@/lib/collection-filters';
import type { CollectionStatus } from '@/lib/collection-statuses';

export interface CobranzaVida {
    '# de Póliza': string | number;
    'Producto': string;
    'Conducto de Cobro': string;
    'Fecha de Pago del Recibo': string;
    'Año de Vida Póliza': number;
    'Prima Pagada': number;
    'Comisión Bruto': number;
    'Comisión Neta': number;
}

export interface CobranzaGMM {
    '# de Póliza': string | number;
    'Producto': string;
    'Conducto de Cobro': string;
    'Fecha de Pago del Recibo': string;
    'Año de Vida Póliza': number;
    'Estado': string;
    'Prima Pagada': number;
    'Comisión Bruto': number;
    'Comisión Neta': number;
    'IVA Causado': number;
}

export interface CobranzaSura extends CollectionDates {
    'Daños/Vida': string;
    'Grupo': string;
    'Oficina': string;
    'Ramo': string;
    'Póliza': string;
    'Contratante': string;
    'Clave Agente': string;
    'Tipo de Cambio': string;
    '# Recibo': string;
    'Serie de Recibo': string;
    'Prima Total': number;
    'Prima Neta': number;
    '% Comisión pagado': number;
    'Comisión de derecho': string; // Verify type
    'Monto Comisión Neta': number;
    'Total Comisión pagado': number;
    '# Liquidación': string;
    '# Comprobante': string;
    'Fecha aplicación de la póliza': string;
}

export interface CobranzaAarco extends CollectionDates {
    'CIA': string;
    'NUM_POL': string;
    'CLIENTE': string;
    'PROSPECTADOR': string;
    'F_COBRO': string;
    'PRIMA_NETA_MN': number;
    'COM_APL_MN': number;
    '% COMISION PROSPECTADOR': number;
    '$ COMISION PROSPECTADOR': number;
}

export interface CobranzaMetlifeBase extends CollectionDates {
    '# de Póliza': string;
    'Contratante': string | null;
    'RFC': string | null;
    'Producto': string;
    'Inicio Vigencia': string | null;
    'Fin Vigencia': string | null;
    'Forma de Pago': string | null;
    'Conducto de Cobro': string | null;
    'Estado': string | null;
    'Moneda': string | null;
    'Prima Anual': number | null;
    'Prima Modal': number | null;
    'Pagado Hasta': string | null;
    'Pagado Hasta (base)'?: string | null;
    'Pagado Hasta (portal)'?: string | null;
    'Última consulta al portal'?: string | null;
    'Clave Agente': string;
    'Agente': string | null;
    'Promotoría': string;
    'Promotoría KC'?: string;
}

export interface CollectionFollowUp {
    imported_from?: string | null;
    whatsapp?: { sender: string; recipient: string; message_id: string; status: string; test_mode: boolean } | null;
    email?: { sender: string; to: string; subject: string; status: string } | null;
    id: string;
    occurred_at: string;
    username: string;
    policy_number: string;
    channel: 'Correo electrónico' | 'WhatsApp' | 'Llamada' | 'Otro';
    outcome: CollectionStatus | 'Contacto realizado' | 'Sin respuesta' | 'Aviso de cancelación' | 'Promesa de pago' | 'Nota interna';
    comment: string;
}

export interface CollectionFollowUpSummary {
    count: number;
    latest: CollectionFollowUp;
    follow_up?: CollectionFollowUp;
}

export interface CollectionFollowUpContext {
    insurer: string;
    branch: 'VIDA' | 'GMM' | 'GENERAL';
}

export interface CollectionMailDraft extends CollectionFollowUpContext {
    id: string;
    policy_number: string;
    sender: string;
    to: string;
    subject: string;
    body: string;
}

export interface WhatsAppChannelStatus {
    ready: boolean;
    test_mode: boolean;
    sender: string;
    pending: string[];
}
export interface CollectionWhatsAppDraft {
    id: string;
    recipient: string;
    sender: string;
    message: string;
    channel: WhatsAppChannelStatus;
}

export interface CollectionObservations {
    text: string;
    revision: string | null;
    updated_at: string | null;
    updated_by: string | null;
}

export const COLLECTION_STATUSES = ["Pendiente por contactar al cliente", "Cliente da promesa de pago", "En espera de respuesta del cliente", "El cliente no pagará", "Hacer plan de pagos para el cliente", "El cliente solicita cambios a su póliza", "Pagado", "Otras"] as const;
export type CollectionStatus = typeof COLLECTION_STATUSES[number];

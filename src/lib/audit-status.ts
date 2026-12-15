export const auditLabels = {
  complete: 'Completo',
  review: 'Requiere revisión',
  empty: 'Carpeta vacía',
  unknown: 'Sin verificar',
} as const;

export type AuditStatus = keyof typeof auditLabels;

export function isAuditStatus(value: unknown): value is AuditStatus {
  return typeof value === 'string' && Object.hasOwn(auditLabels, value);
}

// Only carry known audit filters through sign-in, never a user-supplied redirect URL.
export function auditQuery(params: URLSearchParams): string {
  const source = params.get('source');
  const audit = params.get('audit');
  if ((source !== 'siniestros' && source !== 'emision-servicios') || !isAuditStatus(audit)) return '';
  const filters = new URLSearchParams({source,audit});
  const owner = params.get('responsable')?.trim();
  if (owner && owner.length <= 320) filters.set('responsable',owner);
  return '?' + filters.toString();
}

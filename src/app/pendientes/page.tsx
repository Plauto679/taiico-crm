import { ContactTray, ContactTasks } from '@/components/contacto/ContactTasks';
import { isAuditStatus } from '@/lib/audit-status';
import { fetchFromApi } from '@/lib/api';
import Link from 'next/link';
import { PendientesView } from '@/components/pendientes/PendientesView';
import type { CommercialPendingData, PendingAccess, PendingSourceData } from '@/lib/types/pendientes';
import { getCommercialPending, getPendingSource } from '@/modules/pendientes/service';

export const dynamic = 'force-dynamic';

export default async function PendientesPage({ searchParams }: { searchParams: Promise<{ contacto?:string; source?: string; mesa?: string; audit?: string; responsable?: string }> }) {
    const params = await searchParams;
    if(typeof params.contacto==='string'&&/^[a-f0-9-]{36}$/i.test(params.contacto)){
        return <div className="h-full overflow-auto px-4 py-8 sm:p-8"><div className="mx-auto max-w-4xl">
            <Link href="/pendientes" className="text-sm text-blue-100">← Todos los pendientes</Link>
            <h1 className="my-4 text-2xl font-bold text-white">Pendientes · Atención a Clientes</h1>
            <section className="rounded-2xl bg-white p-5"><ContactTasks key={params.contacto} taskId={params.contacto}/></section>
        </div></div>;
    }
    const initialSource = params.source === 'siniestros' || params.source === 'emision-servicios' ? params.source : undefined;
    const initialMesaId = typeof params.mesa === 'string' ? params.mesa : undefined;
    const initialAudit = initialSource && !initialMesaId && isAuditStatus(params.audit) ? params.audit : undefined;
    const initialOwner = initialSource && !initialMesaId && typeof params.responsable === 'string'
        ? params.responsable.trim().toLowerCase().slice(0,320) : undefined;
    const session = await fetchFromApi<{ mesa_access?: boolean }>('/session');
    const [emisionResult, siniestrosResult, commercialResult] = await Promise.allSettled([
        getPendingSource('emision-servicios'),
        getPendingSource('siniestros'),
        getCommercialPending(),
    ]);

    logLoadFailure('Emisión y Servicios', emisionResult);
    logLoadFailure('Siniestros', siniestrosResult);
    logLoadFailure('Comerciales', commercialResult);

    const availableAccess = emisionResult.status === 'fulfilled'
        ? emisionResult.value.access
        : siniestrosResult.status === 'fulfilled'
            ? siniestrosResult.value.access
            : EMPTY_ACCESS;
    const emisionServicios = emisionResult.status === 'fulfilled'
        ? emisionResult.value
        : unavailableSource('emision-servicios', 'Emisión y Servicios', availableAccess);
    const siniestros = siniestrosResult.status === 'fulfilled'
        ? siniestrosResult.value
        : unavailableSource('siniestros', 'Siniestros', availableAccess);
    const commercial: CommercialPendingData = commercialResult.status === 'fulfilled'
        ? commercialResult.value
        : { source: 'commercial', title: 'Comerciales', rows: [] };

    return (
        <div className="flex h-full flex-col p-3 sm:p-8">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><h1 className="text-2xl font-bold text-white">Pendientes</h1><ContactTray module="pendientes"/>{session.mesa_access && <Link href="/mesa-control" className="rounded-lg bg-white px-4 py-2 font-semibold text-slate-800">Mesa de control con Plauto</Link>}</div>
            <div className="min-h-0 flex-1">
                <PendientesView key={`${initialSource || 'default'}:${initialMesaId || ''}:${initialAudit || ''}:${initialOwner || ''}`} initialOwner={initialOwner} initialAudit={initialAudit} initialSource={initialSource} initialMesaId={initialMesaId} emisionServicios={emisionServicios} siniestros={siniestros} commercial={commercial} />
            </div>
        </div>
    );
}

const EMPTY_ACCESS: PendingAccess = {
    role: '',
    can_operate: false,
    promotorias: [],
    rfc: '',
    central_admin: false,
    agents: [],
    admins: [],
};

function unavailableSource(
    source: PendingSourceData['source'],
    title: string,
    availableAccess: PendingAccess,
): PendingSourceData {
    return {
        source,
        title,
        sheet_name: '',
        core_headers: [],
        latest_update_header: '',
        rows: [],
        access: { ...availableAccess, can_operate: false },
        inconsistencies: [],
        load_error: `La fuente de ${title} no está disponible en Google Drive. Las demás secciones continúan funcionando.`,
    };
}

function logLoadFailure(label: string, result: PromiseSettledResult<unknown>) {
    if (result.status === 'rejected') {
        console.error(`No fue posible cargar Pendientes · ${label}:`, result.reason);
    }
}

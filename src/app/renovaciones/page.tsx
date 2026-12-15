import { ContactTray } from '@/components/contacto/ContactTasks';
import { fetchFromApi } from '@/lib/api';
import { RenewalInsurerLinks } from '@/components/renovaciones/RenewalInsurerLinks';
import { getUpcomingRenewals } from '@/modules/renovaciones/service';
import { RenovacionesView } from '@/components/renovaciones/RenovacionesView';
import { RenovacionGMM, RenovacionVida, RenovacionSura, RenovacionAarco, RenovacionPromotoriaSura } from '@/lib/types/renovaciones';
import { getDefaultDateRange } from '@/lib/dateRange';
import { SuraEmissionView } from '@/components/sura/SuraEmissionView';

export const dynamic = 'force-dynamic';

export default async function RenovacionesPage({
    searchParams,
}: {
    searchParams: Promise<{ insurer?: string; startDate?: string; endDate?: string; renewalType?: string; policy?: string; ramo?: string }>;
}) {
    // Await searchParams for Next.js 15+
    const params = await searchParams;

    // `days` remains as the API fallback; this page always sends the visible range.
    const days = 30;
    const session = await fetchFromApi<{ allowed_insurers: string[]; module_permissions?: Record<string, string> }>('/session');
    const allowedInsurers = session.allowed_insurers;
    if (!allowedInsurers.length) return <p className="p-8">No tienes aseguradoras asignadas.</p>;
    const insurer = params.insurer && allowedInsurers.includes(params.insurer)
        ? params.insurer : allowedInsurers[0];
    const defaultDateRange = getDefaultDateRange();
    const startDate = params.startDate || defaultDateRange.start;
    const endDate = params.endDate || defaultDateRange.end;
    const renewalType = params.renewalType === 'GMM' ? 'GMM' : 'VIDA';

    let vidaRenewals: RenovacionVida[] = [];
    let gmmRenewals: RenovacionGMM[] = [];
    const suraRenewals: RenovacionSura[] = [];
    let aarcoRenewals: RenovacionAarco[] = [];
    let promotoriaSuraRenewals: RenovacionPromotoriaSura[] = [];

    if (insurer === 'Metlife') {
        if (renewalType === 'GMM') {
            gmmRenewals = await getUpcomingRenewals(
                days,
                'GMM',
                insurer,
                startDate,
                endDate,
            ) as RenovacionGMM[];
        } else {
            vidaRenewals = await getUpcomingRenewals(
                days,
                'VIDA',
                insurer,
                startDate,
                endDate,
            ) as RenovacionVida[];
        }
    } else if (insurer === 'AARCO_AXA') {
        aarcoRenewals = (await getUpcomingRenewals(days, 'ALL', insurer, startDate, endDate)) as RenovacionAarco[];
    } else if (insurer === 'Promotoria SURA') {
        promotoriaSuraRenewals = (await getUpcomingRenewals(days, 'ALL', insurer, startDate, endDate)) as unknown as RenovacionPromotoriaSura[];
    }

    return (
        <div className="flex flex-col h-full min-h-0">
            <div className="flex-none px-4 pb-2 pt-2 sm:px-8 sm:pt-4 sm:pb-2 space-y-2">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <h1 className="text-2xl font-bold text-white">Renovaciones</h1>
                    {insurer==='Metlife'&&<ContactTray module="renovaciones"/>}

                    <RenewalInsurerLinks allowedInsurers={allowedInsurers} insurer={insurer} startDate={startDate} endDate={endDate} renewalType={renewalType} />
                </div>

            </div>

            <div className="flex-1 min-h-0 px-4 pb-4 sm:px-8 sm:pb-8">
                {insurer === 'SURA' ? <SuraEmissionView canEditStatus={session.module_permissions?.renovaciones === 'operacion'} view="renovaciones" startDate={startDate} endDate={endDate} /> :
                <RenovacionesView
                    initialSearch={params.policy||''}
                    key={`${insurer}:${startDate}:${endDate}:${renewalType}:${params.policy||''}`}
                    vidaRenewals={vidaRenewals}
                    gmmRenewals={gmmRenewals}
                    suraRenewals={suraRenewals}
                    aarcoRenewals={aarcoRenewals}
                    promotoriaSuraRenewals={promotoriaSuraRenewals}
                    insurer={insurer}
                    allowedInsurers={allowedInsurers}
                    initialTab={renewalType}
                    initialRamo={insurer === 'AARCO_AXA' ? params.ramo || '' : ''}
                    initialStartDate={startDate}
                    initialEndDate={endDate}
                />}
            </div>
        </div>
    );
}

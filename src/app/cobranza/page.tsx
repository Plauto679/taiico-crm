import { ContactTray } from '@/components/contacto/ContactTasks';
import { fetchFromApi } from '@/lib/api';
import { getCobranzaVida, getMetlifeCollectionBase } from '@/modules/cobranza/service';
import { CobranzaView } from '@/components/cobranza/CobranzaView';
import { CobranzaMetlifeBase, CobranzaSura, CobranzaAarco } from '@/lib/types/cobranza';
import Link from 'next/link';

export const dynamic = 'force-dynamic';

export default async function CobranzaPage({
    searchParams,
}: {
    searchParams: Promise<{ insurer?: string; policy?: string; branch?: string; startDate?: string; endDate?: string }>;
}) {
    const params = await searchParams;
    const session = await fetchFromApi<{ allowed_insurers: string[] }>('/session');
    const allowedInsurers = session.allowed_insurers.filter(value => value !== 'Promotoria SURA');
    if (!allowedInsurers.length) return <p className="p-8">No tienes aseguradoras asignadas.</p>;
    const insurer = params.insurer && allowedInsurers.includes(params.insurer)
        ? params.insurer : allowedInsurers[0];
    const startDate = params.startDate;
    const endDate = params.endDate;

    let vidaData: CobranzaMetlifeBase[] = [];
    let gmmData: CobranzaMetlifeBase[] = [];
    let suraData: CobranzaSura[] = [];
    let aarcoData: CobranzaAarco[] = [];

    if (insurer === 'Metlife') {
        // Fetch Metlife Data
        [vidaData, gmmData] = await Promise.all([
            getMetlifeCollectionBase('VIDA'),
            getMetlifeCollectionBase('GMM'),
        ]);
    } else if (insurer === 'SURA') {
        // Fetch SURA Data
        suraData = await getCobranzaVida(undefined, undefined, insurer) as CobranzaSura[];
    } else if (insurer === 'AARCO_AXA') {
        // Fetch AARCO & AXA Data
        aarcoData = (await getCobranzaVida(undefined, undefined, insurer)) as unknown as CobranzaAarco[];
    }

    return (
        <div className="flex flex-col h-full">
            <div className="flex-none p-4 pt-16 sm:p-8 sm:pb-4 space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <h1 className="text-2xl font-bold text-white">Cobranza</h1>
                    {insurer==='Metlife'&&<ContactTray module="cobranza"/>}

                    {/* Insurer Selector */}
                    <div className="flex max-w-full overflow-x-auto rounded-md shadow-sm" role="group">
                        {allowedInsurers.map((ins) => {
                            const label = ins === 'AARCO_AXA' ? 'AARCO & AXA' : ins;
                            return (
                                <Link
                                    key={ins}
                                    href={`?insurer=${ins}${startDate ? `&startDate=${startDate}` : ''}${endDate ? `&endDate=${endDate}` : ''}`}
                                    className={`shrink-0 px-4 py-2 text-sm font-medium border border-gray-200 first:rounded-l-lg last:rounded-r-lg ${insurer === ins ? 'bg-blue-600 text-white' : 'bg-white text-gray-900 hover:bg-gray-100'}`}
                                >
                                    {label}
                                </Link>
                            );
                        })}
                    </div>
                </div>


            </div>
            <div className="flex-1 min-h-0 px-4 pb-4 sm:px-8 sm:pb-8">
                <CobranzaView
                    key={JSON.stringify([insurer,params.policy,params.branch])}
                    initialPolicy={params.policy}
                    initialBranch={params.branch==='GMM'?'GMM':'VIDA'}
                    initialStart={startDate}
                    initialEnd={endDate}
                    vidaData={vidaData}
                    gmmData={gmmData}
                    suraData={suraData}
                    aarcoData={aarcoData}
                    insurer={insurer}
                />
            </div>
        </div>
    );
}

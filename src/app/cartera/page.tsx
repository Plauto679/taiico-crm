import { fetchFromApi } from '@/lib/api';
import { getCarteraData } from '@/modules/cartera/service';
import { CarteraView } from '@/components/cartera/CarteraView';

export const dynamic = 'force-dynamic';

export default async function CarteraPage({
    searchParams,
}: {
    searchParams: Promise<{ insurer?: string; type?: string }>;
}) {
    const resolvedParams = await searchParams;
    const requestedInsurer = resolvedParams.insurer || 'Metlife';
    const insurer = ['axa', 'aarco', 'aarco_axa'].includes(requestedInsurer.toLowerCase())
        ? 'AARCO'
        : requestedInsurer;
    const type = resolvedParams.type || (insurer === 'Metlife' ? 'VIDA' : 'ALL');

    const [data, updates] = await Promise.all([
        getCarteraData(insurer, type),
        insurer === 'Metlife' ? fetchFromApi<Record<string, string | null>>('/cartera/metlife/updates') : null,
    ]);

    return (
        <div className="flex flex-col h-full p-8 space-y-6">
            <h1 className="text-2xl font-bold text-white">Cartera de Prospectadores</h1>
            <div className="flex-1 min-h-0">
                <CarteraView updatedAt={updates?.[type]} data={data} insurer={insurer} type={type} />
            </div>
        </div>
    );
}

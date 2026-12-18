import { CumpleanosView } from '@/components/cumpleanos/CumpleanosView';
import { getBirthdayDirectory } from '@/modules/cumpleanos/service';


export const dynamic = 'force-dynamic';

export default async function CumpleanosPage() {
    const directory = await getBirthdayDirectory();

    return (
        <div className="flex h-full min-h-0 flex-col">
            <div className="flex-none px-8 py-2 md:pb-4 md:pt-8">
                <h1 className="text-xl md:text-2xl font-bold text-white">Cumpleaños de clientes</h1>
                <p className="mt-1 hidden md:block text-sm text-blue-100">
                    Cumpleaños derivados del RFC del registro maestro de Clientes y relacionados con su agente.
                </p>
            </div>
            <div className="min-h-0 flex-1 px-8 pb-8">
                <CumpleanosView directory={directory} />
            </div>
        </div>
    );
}

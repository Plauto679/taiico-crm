import { BaseLoadsView } from '@/components/base-loads/BaseLoadsView';
import { fetchFromApi } from '@/lib/api';

export default async function BaseLoadsPage() {
    const session = await fetchFromApi<{ allowed_insurers: string[] }>('/session');
    const products = (['gmm', 'vida', 'aarco', 'sura'] as const).filter(product =>
        session.allowed_insurers.includes(product === 'sura' ? 'SURA' : product === 'aarco' ? 'AARCO_AXA' : 'Metlife'));
    if (!products.length) return <p className="p-8">No tienes aseguradoras asignadas.</p>;
    return <BaseLoadsView allowedProducts={products} />;
}

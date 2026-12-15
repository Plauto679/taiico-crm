import { fetchFromApi } from '@/lib/api';
import { ReaderStudio, type State } from '@/components/mesa-control/ReaderStudio';

export default async function ReaderPage() {
    const initial = await fetchFromApi<State>('/mesa-control/rules');
    return <ReaderStudio initial={initial}/>;
}

import { fetchFromApi } from '@/lib/api';
import { Directory, type Account } from './Directory';

export const dynamic = 'force-dynamic';

export default async function Page() {
  return <Directory users={await fetchFromApi<Account[]>('/suplantacion')} />;
}

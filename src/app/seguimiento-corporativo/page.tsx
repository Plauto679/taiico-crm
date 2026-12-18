import { fetchFromApi } from '@/lib/api';
import Board, { type Meeting } from './Board';

export default async function CorporatePage() {
  const meetings = await fetchFromApi<Meeting[]>('/seguimiento-corporativo');
  return <Board initial={meetings} />;
}

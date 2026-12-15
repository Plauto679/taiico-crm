import { fetchFromApi } from './api';

export const VIEW_CHANGE = 'taiico_view_change';

export async function switchView(selection?: {username: string; password: string}) {
  await fetchFromApi(selection ? '/suplantacion/iniciar' : '/suplantacion/salir', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'TAIICO' },
    body: JSON.stringify(selection || {}),
  });
  const destination = selection ? '/' : '/suplantacion';
  window.sessionStorage.removeItem('taiico_session_profile');
  window.localStorage.setItem(VIEW_CHANGE, JSON.stringify({ destination, at: Date.now() }));
  window.location.replace(destination);
}

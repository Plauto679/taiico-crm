'use client';

import { useEffect, useState } from 'react';
import { ControlDashboard, type DashboardConfig } from '@/components/dashboards/ControlDashboard';
import { fetchFromApi } from '@/lib/api';

export function HomeDashboard() {
  const [config, setConfig] = useState<DashboardConfig | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchFromApi<DashboardConfig>('/dashboards', { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setConfig(value); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [attempt]);

  if (config) return <ControlDashboard initial={config} embedded />;

  return <section aria-label="Mis indicadores" className="w-full max-w-6xl rounded-2xl bg-white p-6 text-slate-700">
    {error ? <div role="alert"><p>No se pudieron cargar tus indicadores.</p><button type="button" className="mt-3 rounded-lg border border-blue-200 px-4 py-2 font-semibold text-blue-700 hover:bg-blue-50" onClick={() => { setError(false); setAttempt((value) => value + 1); }}>Reintentar</button></div> : <p role="status">Cargando tus indicadores de Dashboards…</p>}
  </section>;
}

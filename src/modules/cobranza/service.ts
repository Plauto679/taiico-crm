import { fetchFromApi } from '@/lib/api';
import { CobranzaVida, CobranzaGMM, CobranzaSura } from '@/lib/types/cobranza';

export async function getCobranzaVida(startDate?: string, endDate?: string, insurer: string = 'Metlife'): Promise<CobranzaVida[] | CobranzaSura[]> {
    const params: Record<string, string> = { insurer };
    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;

    const queryString = new URLSearchParams(params).toString();

    if (insurer === 'SURA') {
        return fetchFromApi<CobranzaSura[]>(`/cobranza/vida?${queryString}`);
    }

    return fetchFromApi<CobranzaVida[]>(`/cobranza/vida?${queryString}`);
}

export async function getCobranzaGMM(startDate?: string, endDate?: string, insurer: string = 'Metlife'): Promise<CobranzaGMM[] | CobranzaSura[]> {
    const params: Record<string, string> = { insurer };
    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;

    const queryString = new URLSearchParams(params).toString();

    if (insurer === 'SURA') {
        return fetchFromApi<CobranzaSura[]>(`/cobranza/gmm?${queryString}`);
    }

    return fetchFromApi<CobranzaGMM[]>(`/cobranza/gmm?${queryString}`);
}

export async function getMetlifeCollectionBase(branch: 'VIDA' | 'GMM', startDate?: string, endDate?: string) {
    const params = new URLSearchParams({ branch });
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    return fetchFromApi<import('@/lib/types/cobranza').CobranzaMetlifeBase[]>(`/cobranza/metlife/base?${params}`);
}

export function getCollectionFollowUpSummaries(context: import('@/lib/types/cobranza').CollectionFollowUpContext) {
    return fetchFromApi<{ summaries: Record<string, import('@/lib/types/cobranza').CollectionFollowUpSummary>; observations: Record<string, import('@/lib/types/cobranza').CollectionObservations> }>(
        `/cobranza/follow-ups?${new URLSearchParams({ ...context })}`,
    );
}

export function getCollectionFollowUps(context: import('@/lib/types/cobranza').CollectionFollowUpContext, policy: string) {
    return fetchFromApi<{ entries: import('@/lib/types/cobranza').CollectionFollowUp[]; can_operate: boolean; observations: import('@/lib/types/cobranza').CollectionObservations }>(
        `/cobranza/follow-ups?${new URLSearchParams({ ...context, policy_number: policy })}`,
    );
}

export function createCollectionFollowUp(
    context: import('@/lib/types/cobranza').CollectionFollowUpContext,
    entry: Pick<import('@/lib/types/cobranza').CollectionFollowUp, 'policy_number' | 'channel' | 'outcome' | 'comment'>,
) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionFollowUp>('/cobranza/follow-ups', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...context, ...entry }),
    });
}

export function prepareCollectionMail(context: import('@/lib/types/cobranza').CollectionFollowUpContext, policy: string) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionMailDraft>('/cobranza/cancellation-mail', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...context, policy_number: policy }),
    });
}

export function sendCollectionMail(id: string, payload: { to: string; subject: string; body: string }) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionFollowUp>(`/cobranza/cancellation-mail/${encodeURIComponent(id)}/send`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
}

export function getCollectionWhatsAppStatus() {
    return fetchFromApi<import('@/lib/types/cobranza').WhatsAppChannelStatus>('/cobranza/whatsapp/status');
}
export function prepareCollectionWhatsApp(context: import('@/lib/types/cobranza').CollectionFollowUpContext, policy: string) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionWhatsAppDraft>('/cobranza/cancellation-whatsapp', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...context, policy_number: policy }),
    });
}
export function sendCollectionWhatsApp(id: string, to: string, consent: boolean) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionFollowUp>(`/cobranza/cancellation-whatsapp/${encodeURIComponent(id)}/send`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ to, consent }),
    });
}

export function saveCollectionObservations(context: import('@/lib/types/cobranza').CollectionFollowUpContext, policy: string, text: string, revision: string | null) {
    return fetchFromApi<import('@/lib/types/cobranza').CollectionObservations>('/cobranza/observations', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...context, policy_number: policy, text, revision }),
    });
}

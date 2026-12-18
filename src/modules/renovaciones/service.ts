import { fetchFromApi } from '@/lib/api';
import { RenovacionGMM, RenovacionVida, RenovacionSura, RenovacionAarco } from '@/lib/types/renovaciones';

export async function getUpcomingRenewals(
    days: number = 30,
    type: string = 'ALL',
    insurer: string = 'Metlife',
    startDate?: string,
    endDate?: string
): Promise<(RenovacionGMM | RenovacionVida | RenovacionSura | RenovacionAarco)[]> {
    const params: Record<string, string> = {
        days: days.toString(),
        type,
        insurer
    };

    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;

    const queryString = new URLSearchParams(params).toString();
    console.log(`Fetching Renovaciones: /renovaciones/upcoming?${queryString}`);

    return fetchFromApi<(RenovacionGMM | RenovacionVida | RenovacionSura | RenovacionAarco)[]>(`/renovaciones/upcoming?${queryString}`);
}

export async function updateRenewalStatus(
    insurer: string,
    type: string,
    policyNumber: string | number,
    newStatus: string | null,
    expediente: string | null,
    email?: string | null
): Promise<unknown> {
    const payload: Record<string, string | number> = {
        insurer,
        type,
        policy_number: policyNumber,
    };

    if (newStatus) payload.new_status = newStatus;
    if (expediente !== null) payload.expediente = expediente;
    if (email !== null && email !== undefined) payload.email = email;

    const response = await fetchFromApi('/renovaciones/update', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
    });

    return response;
}

export async function sendRenewalEmail(
    insurer: string,
    type: string,
    policyNumber: string | number,
    clientName: string,
    endDate: string,
    expediente?: string
): Promise<unknown> {
    return fetchFromApi('/renovaciones/send-email', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            insurer,
            type,
            policy_number: policyNumber,
            client_name: clientName,
            end_date: endDate,
            expediente: expediente
        }),
    });
}

export async function sendRenewalAgentEmail(
    insurer: string,
    type: string,
    policyNumber: string | number,
    clientName: string,
    endDate: string,
    expediente?: string
): Promise<{
    message: string;
    agent_code: string;
    agent_name?: string;
    actual_recipients: string[];
    cc_recipients: string[];
    attachment_count: number;
}> {
    return fetchFromApi('/renovaciones/send-agent-email', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            insurer,
            type,
            policy_number: policyNumber,
            client_name: clientName,
            end_date: endDate,
            expediente,
        }),
    });
}

export interface RenewalMailDraft {
    id: string;
    target: 'client' | 'agent' | 'prospector';
    policy_number: string;
    client_name: string;
    agent_name?: string;
    save_agent_email?: boolean;
    create_agent_on_send?: boolean;
    prospector_options: { id: string; name: string; email: string }[];
    prospector_id?: string | null;
    sender: string;
    to: string[];
    cc: string[];
    subject: string;
    body: string;
    internal_only: boolean;
    expires_at: number;
    attachments: { id: string; name: string; size: number; mime_type: string }[];
}

export function prepareRenewalMail(payload: {
    insurer: string; type: string; policy_number: string; target: 'client' | 'agent' | 'prospector';
    end_date: string; expediente?: string; contact_email?: string; sura_policy_id?: string; start_date?: string;
}): Promise<RenewalMailDraft> {
    return fetchFromApi('/renovaciones/mail-drafts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
}

export function sendRenewalMailDraft(id: string, payload: {
    to: string[]; cc: string[]; subject: string; body: string; attachment_ids: string[]; prospector_id?: string | null;
}): Promise<{ message: string; actual_recipients: string[]; attachment_count: number; agent_email_saved?: boolean }> {
    return fetchFromApi(`/renovaciones/mail-drafts/${id}/send`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
}

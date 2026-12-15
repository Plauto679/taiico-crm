import { fetchFromApi } from '@/lib/api';

export type AccessPermission = 'ninguno' | 'lectura' | 'operacion';
export type AccessRole = 'admin' | 'agente';

export interface AccessModuleConfig {
    key: string;
    label: string;
    column: string;
}

export interface AccessAgentOption {
    rfc: string;
    name: string;
    start_key: string;
    definitive_key: string;
    promotoria: string;
    email: string;
}

export interface AccessUser {
    username: string;
    role: AccessRole;
    promotorias: string[];
    rfc: string;
    aseguradoras: string[];
    module_permissions: Record<string, AccessPermission>;
    has_password: boolean;
}

export interface AccessUserInput {
    username: string;
    password?: string;
    role: AccessRole;
    promotorias: string[];
    rfc: string;
    aseguradoras: string[];
    module_permissions: Record<string, AccessPermission>;
}

export type ReaderPermissions = { revision: number; users: Record<string, boolean> };

export function updateReaderPermission(username: string, enabled: boolean, revision: number) {
    return fetchFromApi<ReaderPermissions>('/accesos/lector', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, enabled, revision }),
    });
}

export function getAccessConfig(): Promise<{
    gmail?: Record<string, GmailGrant>;
    reader?: ReaderPermissions;
    modules: AccessModuleConfig[];
    promotorias: string[];
    roles: AccessRole[];
    permissions: { key: AccessPermission; label: string }[];
}> {
    return fetchFromApi('/accesos/config');
}

export function getAccessAgentOptions(): Promise<{ agents: AccessAgentOption[] }> {
    return fetchFromApi('/accesos/agents');
}

export function getAccessUsers(): Promise<{ users: AccessUser[] }> {
    return fetchFromApi('/accesos/users');
}

export function createAccessUser(input: AccessUserInput): Promise<{ user: AccessUser }> {
    return fetchFromApi('/accesos/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
    });
}

export function updateAccessUser(input: AccessUserInput): Promise<{ user: AccessUser }> {
    return fetchFromApi(`/accesos/users/${encodeURIComponent(input.username)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
    });
}

export function deleteAccessUser(username: string): Promise<{ success: boolean }> {
    return fetchFromApi(`/accesos/users/${encodeURIComponent(username)}`, {
        method: 'DELETE',
    });
}

export type GmailGrant = {enabled: boolean; revision: number};
export function updateGmailPermission(username: string, enabled: boolean, revision: number) {
    return fetchFromApi<Record<string, GmailGrant>>('/accesos/gmail', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, enabled, revision }),
    });
}
